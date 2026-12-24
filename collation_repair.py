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
    options = {"connect_timeout": 10}
    if dbname:
        options["dbname"] = dbname
    conn = psycopg2.connect(make_dsn(db_url, **options))
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def _wait_for_database(db_url: str, seconds: float, delay: float = 2.0) -> None:
    """After a power cut, a database can need minutes to accept connections."""
    deadline = time.monotonic() + seconds
    logged = False
    while True:
        try:
            with _connect(db_url):
                return
        except psycopg2.OperationalError as e:
            # Waiting doesn't help against a wrong password.
            if time.monotonic() >= deadline or "authentication failed" in str(e):
                raise
            if not logged:
                logger.info("[collation] Waiting for the database: %s", e)
                logged = True
            time.sleep(delay)


def _needs_repair(cur) -> bool:
    cur.execute(
        "SELECT datcollversion <> pg_database_collation_actual_version(oid) "
        "FROM pg_database WHERE datname = current_database()"
    )
    return bool(cur.fetchone()[0])


def _refresh_version(cur, name: str) -> None:
    cur.execute(
        sql.SQL("ALTER DATABASE {} REFRESH COLLATION VERSION").format(sql.Identifier(name))
    )


def _repair_maintenance_databases(db_url: str) -> None:
    """Do the same for ``postgres`` and ``template1``, as far as possible.

    With an old version recorded in ``template1``, CREATE DATABASE fails, and
    restoring a backup needs it. They hold no documents, so a failure here is
    no reason to refuse changes.
    """
    for name in ("postgres", "template1"):
        try:
            with _connect(db_url, name) as cur:
                if _needs_repair(cur):
                    _rebuild_indexes(cur)
                    _refresh_version(cur, name)
        except psycopg2.Error as e:
            logger.warning("[collation] Could not update database %s: %s", name, e)


def _rebuild_indexes(cur) -> int:
    """Rebuild every index except the vector ones, which don't sort text.

    The schema uses no named collations, so only the database's own counts.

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

    # Before the new one, so that repeated attempts don't fill the disk.
    rotate_backups(prefix=BACKUP_PREFIX, keep=1)
    backup = run_pg_dump_backup(
        db_url, prefix=BACKUP_PREFIX, timeout=BACKUP_TIMEOUT_SECONDS
    )
    if backup is None:
        raise CollationRepairError(
            "The database's text indexes must be rebuilt, but the backup before "
            "it failed, so nothing was changed. Check the free disk space, then "
            f"restart RagVault. {GUIDE}"
        )
    return backup.name


def _repair_documents_database(db_url: str) -> bool:
    with _connect(db_url) as cur:
        if not _needs_repair(cur):
            return False
        cur.execute("SELECT pg_advisory_lock(%s)", (REPAIR_LOCK_ID,))
        # Another server process may have made the repair while we waited.
        if not _needs_repair(cur):
            return False

        logger.warning(
            "[collation] The database system's text sorting rules changed. "
            "Backing up and rebuilding the text indexes. Changes to documents "
            "wait until this is done."
        )
        backup = _back_up(db_url)
        count = _rebuild_indexes(cur)
        cur.execute("SELECT current_database()")
        _refresh_version(cur, cur.fetchone()[0])
        logger.info("[collation] %d indexes rebuilt. Backup: %s", count, backup)
        return True


def repair_collation_if_needed(db_url: str) -> bool:
    """Bring the text indexes in line with the system's sorting rules.

    Returns True if a repair was made, False if none was needed.
    Raises CollationRepairError if the database still needs one.
    """
    try:
        _wait_for_database(db_url, seconds=300)
    except psycopg2.Error as e:
        logger.error("[collation] Database not reachable: %s", e)
        raise CollationRepairError(
            "The database could not be reached. Check that it is running, then "
            "restart RagVault."
        ) from e
    try:
        repaired = _repair_documents_database(db_url)
    except (psycopg2.Error, OSError) as e:
        logger.error("[collation] Repair failed: %s", e)
        raise CollationRepairError(
            "The database's text indexes could not be checked or rebuilt. Your "
            "documents were not changed, and searching still works. The server log "
            f"has the reason. {GUIDE}"
        ) from e
    _repair_maintenance_databases(db_url)
    return repaired


def collation_warning(db_url: str) -> str:
    """For a database RagVault doesn't manage: what to tell its owner, or ''."""
    try:
        _wait_for_database(db_url, seconds=30)
        with _connect(db_url) as cur:
            if not _needs_repair(cur):
                return ""
    except psycopg2.Error as e:
        logger.warning("[collation] Could not check the database: %s", e)
        return ""
    return (
        "The text sorting rules of your database server changed, so its text "
        "indexes must be rebuilt. Until then, changes to documents could create "
        f"duplicates or miss a record. {GUIDE}"
    )
