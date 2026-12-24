"""
Rebuild text indexes after the database's operating system changed.

PostgreSQL sorts text with the operating system's rules and records their
version in every database. When the database image moves to a newer Debian, the
rules can change, and an index built with the old order may then miss rows or
accept duplicates. PostgreSQL only warns about it.

The tag ``pgvector/pgvector:pg16`` moved from Debian 12 to Debian 13 in
December 2026, so any installation that pulled the newer image is affected.

``repair_collation_if_needed`` runs at startup, before anything writes to the
database. It backs up, rebuilds the indexes, and only then records the new
version, so an interrupted repair is started again on the next start.
"""

import logging
import time
from contextlib import contextmanager
from typing import List

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import make_dsn

logger = logging.getLogger(__name__)

BACKUP_PREFIX = "pre_reindex"
BACKUP_TIMEOUT_SECONDS = 3600
LOCK_TIMEOUT = "5min"
# Arbitrary, but fixed: two server processes must not repair at the same time.
REPAIR_LOCK_ID = 7_216_241_300

GUIDE = "See 'Database sorting version changed' in BACKUP_GUIDE.md."


class CollationRepairError(Exception):
    """The indexes could not be rebuilt. The text is meant for the user."""


@contextmanager
def _connect(db_url: str, dbname: str = None):
    conn = psycopg2.connect(make_dsn(db_url, dbname=dbname) if dbname else db_url)
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def _wait_for_database(db_url: str, attempts: int = 15, delay: float = 2.0) -> None:
    """A new database container accepts connections a little after it starts."""
    for attempt in range(1, attempts + 1):
        try:
            with _connect(db_url):
                return
        except psycopg2.OperationalError:
            if attempt == attempts:
                raise
            time.sleep(delay)


def _mismatched_databases(cur) -> List[str]:
    """This database and the two maintenance databases, if their version is old.

    ``template1`` matters too: with an old version recorded there, CREATE
    DATABASE fails, and restoring a backup needs it. The current database comes
    last, so its version is recorded only when everything else is done.
    """
    cur.execute(
        """
        SELECT datname FROM pg_database
        WHERE datname IN (current_database(), 'postgres', 'template1')
          AND datallowconn
          AND datcollversion <> pg_database_collation_actual_version(oid)
        ORDER BY datname = current_database(), datname
        """
    )
    return [row[0] for row in cur.fetchall()]


def _rebuild_indexes(cur) -> int:
    """Rebuild every index except the vector ones, which don't sort text.

    System catalogs are left out because they don't use the system's rules.
    """
    cur.execute(sql.SQL("SET lock_timeout = {}").format(sql.Literal(LOCK_TIMEOUT)))
    # Parallel builds need more shared memory than Docker gives a container.
    cur.execute("SET max_parallel_maintenance_workers = 0")
    cur.execute(
        """
        SELECT n.nspname, c.relname
        FROM pg_index i
        JOIN pg_class c ON c.oid = i.indexrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_am a ON a.oid = c.relam
        WHERE c.relkind = 'i'
          AND n.nspname <> 'information_schema'
          AND n.nspname !~ '^pg_'
          AND a.amname NOT IN ('hnsw', 'ivfflat')
        ORDER BY 1, 2
        """
    )
    indexes = cur.fetchall()
    for schema, name in indexes:
        cur.execute(sql.SQL("REINDEX INDEX {}").format(sql.Identifier(schema, name)))
    return len(indexes)


def _back_up(db_url: str) -> str:
    from auto_backup import rotate_backups, run_pg_dump_backup

    backup = run_pg_dump_backup(
        db_url, prefix=BACKUP_PREFIX, timeout=BACKUP_TIMEOUT_SECONDS
    )
    if backup is None:
        raise CollationRepairError(
            "The database's text indexes must be rebuilt, but the backup before "
            "it failed, so nothing was changed. Check the free disk space, then "
            f"restart RagVault. {GUIDE}"
        )
    rotate_backups(prefix=BACKUP_PREFIX, keep=2)
    return backup.name


def repair_collation_if_needed(db_url: str) -> bool:
    """Bring the text indexes in line with the system's sorting rules.

    Returns True if a repair was made, False if none was needed.
    Raises CollationRepairError if the database still needs one.
    """
    try:
        _wait_for_database(db_url)
        with _connect(db_url) as cur:
            if not _mismatched_databases(cur):
                return False
            cur.execute("SELECT pg_advisory_lock(%s)", (REPAIR_LOCK_ID,))
            # Another server process may have made the repair while we waited.
            databases = _mismatched_databases(cur)
            if not databases:
                return False

            logger.warning(
                "[collation] The database system's text sorting rules changed. "
                "Backing up and rebuilding the text indexes. Changes to documents "
                "wait until this is done."
            )
            backup = _back_up(db_url)
            for name in databases:
                with _connect(db_url, name) as work:
                    count = _rebuild_indexes(work)
                    work.execute(
                        sql.SQL("ALTER DATABASE {} REFRESH COLLATION VERSION").format(
                            sql.Identifier(name)
                        )
                    )
                logger.info("[collation] %s: %d indexes rebuilt", name, count)
            logger.info("[collation] Repair complete. Backup: %s", backup)
            return True
    except (psycopg2.Error, OSError) as e:
        logger.error("[collation] Repair failed: %s", e)
        raise CollationRepairError(
            "The database's text indexes could not be checked or rebuilt. Your "
            "documents were not changed, and searching still works. The server log "
            f"has the reason. Restart RagVault to try again. {GUIDE}"
        ) from e


def collation_warning(db_url: str) -> str:
    """For a database RagVault doesn't manage: what to tell its owner, or ''."""
    try:
        with _connect(db_url) as cur:
            databases = _mismatched_databases(cur)
    except psycopg2.Error as e:
        logger.warning("[collation] Could not check the database: %s", e)
        return ""
    if not databases:
        return ""
    return (
        "The text sorting rules of your database server changed, so its text "
        "indexes must be rebuilt. Until then, changes to documents could create "
        f"duplicates or miss a record. {GUIDE}"
    )
