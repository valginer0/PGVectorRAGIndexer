"""
Rebuilding text indexes after the database's operating system changed.

The integration tests use a real PostgreSQL and make it look as if the database
had been created on an older system, by changing the version it recorded.
"""

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import psycopg2
import pytest
import yaml
from fastapi.testclient import TestClient

import collation_repair
import services
from collation_repair import (
    CollationRepairError, collation_warning, repair_collation_if_needed,
)

try:
    from testcontainers.postgres import PostgresContainer
except ImportError:
    PostgresContainer = None

ROOT = Path(__file__).parent.parent
DB_IMAGE = "pgvector/pgvector:pg16-trixie"


def run(url, *statements):
    conn = psycopg2.connect(url)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            for statement in statements:
                cur.execute(statement)
            return cur.fetchall() if cur.description else None
    finally:
        conn.close()


def outdated(url):
    return [row[0] for row in run(
        url,
        "SELECT datname FROM pg_database "
        "WHERE datcollversion <> pg_database_collation_actual_version(oid) ORDER BY 1",
    )]


def index_files(url):
    return dict(run(
        url,
        "SELECT relname, relfilenode FROM pg_class WHERE relname IN "
        "('docs_pkey', 'docs_meta', 'docs_hnsw')",
    ))


@pytest.fixture(scope="module")
def container():
    if PostgresContainer is None:
        pytest.skip("testcontainers not installed")
    with PostgresContainer(
        DB_IMAGE, username="rag_user", password="pw", dbname="rag"
    ) as pg:
        yield pg


@pytest.fixture
def old_db(container):
    """A database with one text, one JSON and one vector index, marked as old."""
    url = container.get_connection_url(driver=None)
    run(
        url,
        "CREATE EXTENSION IF NOT EXISTS vector",
        "DROP TABLE IF EXISTS docs, broken",
        "CREATE TABLE docs (id text PRIMARY KEY, meta jsonb, embedding vector(3))",
        "CREATE INDEX docs_meta ON docs USING gin (meta)",
        "CREATE INDEX docs_hnsw ON docs USING hnsw (embedding vector_cosine_ops)",
        "INSERT INTO docs SELECT 'Doc-' || g, '{}', '[1,2,3]' FROM generate_series(1, 50) g",
        "UPDATE pg_database SET datcollversion = '2.36' WHERE datname <> 'template0'",
    )
    return url


@pytest.fixture
def backup(tmp_path):
    """Stands in for pg_dump, whose version may not match the server's here."""
    with patch("auto_backup.run_pg_dump_backup", return_value=tmp_path / "b.sql") as dump, \
         patch("auto_backup.rotate_backups"):
        yield dump


@pytest.mark.integration
@pytest.mark.database
class TestRepair:
    def test_rebuilds_text_indexes_and_records_the_version(self, old_db, backup):
        assert outdated(old_db) == ["postgres", "rag", "template1"]
        before = index_files(old_db)

        assert repair_collation_if_needed(old_db) is True

        after = index_files(old_db)
        assert after["docs_pkey"] != before["docs_pkey"]
        assert after["docs_meta"] != before["docs_meta"]
        assert after["docs_hnsw"] == before["docs_hnsw"], "vector index needs no rebuild"
        assert outdated(old_db) == []
        assert run(old_db, "SELECT count(*) FROM docs") == [(50,)]
        backup.assert_called_once()

    def test_does_nothing_the_second_time(self, old_db, backup):
        repair_collation_if_needed(old_db)
        before = index_files(old_db)
        backup.reset_mock()

        assert repair_collation_if_needed(old_db) is False
        assert index_files(old_db) == before
        backup.assert_not_called()

    def test_without_a_backup_nothing_is_changed(self, old_db, backup):
        backup.return_value = None
        before = index_files(old_db)

        with pytest.raises(CollationRepairError, match="backup"):
            repair_collation_if_needed(old_db)

        assert index_files(old_db) == before
        assert "rag" in outdated(old_db)

    def test_a_failed_rebuild_does_not_record_the_version(self, old_db, backup):
        # Two equal values under a unique index: what a wrong order can lead to.
        run(
            old_db,
            "CREATE TABLE broken (id text)",
            "CREATE INDEX broken_id ON broken (id)",
            "INSERT INTO broken VALUES ('same'), ('same')",
            "UPDATE pg_index SET indisunique = true "
            "WHERE indexrelid = 'broken_id'::regclass",
        )
        with pytest.raises(CollationRepairError, match="could not be"):
            repair_collation_if_needed(old_db)
        assert "rag" in outdated(old_db)

        run(old_db, "DROP TABLE broken")
        assert repair_collation_if_needed(old_db) is True

    def test_trouble_with_maintenance_databases_blocks_nothing(self, old_db, backup):
        run(old_db, "DROP ROLE IF EXISTS plain", "CREATE ROLE plain LOGIN PASSWORD 'pw'",
            "ALTER DATABASE rag OWNER TO plain", "ALTER TABLE docs OWNER TO plain")
        try:
            assert repair_collation_if_needed(old_db.replace("rag_user:", "plain:")) is True
            assert outdated(old_db) == ["postgres", "template1"]

            backup.reset_mock()
            assert repair_collation_if_needed(old_db) is False
            assert outdated(old_db) == []
            backup.assert_not_called()
        finally:
            run(old_db, "ALTER DATABASE rag OWNER TO rag_user")

    def test_other_databases_only_get_a_message(self, old_db, backup):
        assert "must be rebuilt" in collation_warning(old_db)
        assert "rag" in outdated(old_db)
        repair_collation_if_needed(old_db)
        assert collation_warning(old_db) == ""


def test_unreachable_database_is_reported(monkeypatch):
    monkeypatch.setattr(collation_repair, "_wait_for_database",
                        lambda url, seconds: (_ for _ in ()).throw(psycopg2.OperationalError("down")))
    with pytest.raises(CollationRepairError, match="could not be reached"):
        repair_collation_if_needed("postgresql://u:p@localhost:1/x")


class TestStartup:
    @pytest.fixture(autouse=True)
    def clean_state(self, monkeypatch):
        monkeypatch.setattr(services, "changes_blocked", None)
        monkeypatch.setattr(services, "recovery_message", None)

    def test_failure_blocks_changes_and_is_shown(self, monkeypatch):
        import api
        monkeypatch.setenv("DB_HOST", "db")
        with patch("collation_repair.repair_collation_if_needed",
                   side_effect=CollationRepairError("Reason.")):
            api._check_database_collation()
        assert "Reason." in services.changes_blocked
        assert services.recovery_message == services.changes_blocked

    def test_an_unexpected_error_does_not_stop_the_start(self, monkeypatch):
        import api
        monkeypatch.setenv("DB_HOST", "db")
        with patch("collation_repair.repair_collation_if_needed", side_effect=ValueError("x")):
            api._check_database_collation()
        assert "check failed" in services.changes_blocked

    def test_an_unexpected_error_with_a_foreign_database_is_only_logged(self, monkeypatch):
        import api
        monkeypatch.setenv("DB_HOST", "pg.example.com")
        with patch("collation_repair.collation_warning", side_effect=ValueError("x")):
            api._check_database_collation()
        assert services.changes_blocked is None

    def test_success_allows_changes(self, monkeypatch):
        import api
        monkeypatch.setenv("DB_HOST", "db")
        services.changes_blocked = "checking"
        with patch("collation_repair.repair_collation_if_needed", return_value=True):
            api._check_database_collation()
        assert services.changes_blocked is None

    def test_foreign_database_is_not_repaired(self, monkeypatch):
        import api
        monkeypatch.setenv("DB_HOST", "pg.example.com")
        with patch("collation_repair.repair_collation_if_needed") as repair, \
             patch("collation_repair.collation_warning", return_value="Rebuild."):
            api._check_database_collation()
        repair.assert_not_called()
        assert services.changes_blocked is None
        assert services.recovery_message == "Rebuild."


class TestBlockedChanges:
    @pytest.fixture
    def client(self, monkeypatch):
        import api
        monkeypatch.setattr(services, "changes_blocked", "Changes are blocked.")
        return TestClient(api.app, raise_server_exceptions=False)

    @pytest.mark.parametrize("method,path", [
        ("POST", "/index"),
        ("POST", "/api/v1/upload-and-index"),
        ("DELETE", "/api/v1/documents/abc"),
        ("POST", "/api/v1/documents/restore"),
        ("DELETE", "/search"),
        ("POST", "/api/v1/license/install"),
    ])
    def test_changes_are_refused(self, client, method, path):
        response = client.request(method, path)
        assert response.status_code == 503
        assert response.json() == {"detail": "Changes are blocked."}

    def test_key_use_is_not_recorded(self, client):
        import auth
        with patch("auth._get_db_connection") as connection:
            auth.update_last_used(1)
        connection.assert_not_called()

    @pytest.mark.parametrize("method,path", [
        ("GET", "/api"),
        ("POST", "/search"),
        ("POST", "/api/v1/search"),
    ])
    def test_reading_goes_through(self, client, method, path):
        # An empty search is refused by its own checks, not by the block.
        assert "blocked" not in client.request(method, path).text


@pytest.mark.parametrize("name", [
    "docker-compose.yml", "docker-compose.dev.yml", "docker-compose.full.yml",
])
def test_compose_files_name_the_debian_release(name):
    compose = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
    assert compose["services"]["db"]["image"] == DB_IMAGE


@pytest.mark.parametrize("name", [
    "docker-run.sh", "docker-run.ps1", "windows_installer/installer_logic.py",
])
def test_scripts_name_the_debian_release(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert text.count("pgvector/pgvector:") == text.count(DB_IMAGE) > 0


def test_the_backup_can_be_used_for_automatic_recovery(tmp_path):
    from auto_backup import find_latest_backup
    backup = tmp_path / f"{collation_repair.BACKUP_PREFIX}_20261224_120000.sql"
    backup.write_text("x")
    assert find_latest_backup(tmp_path) == backup


@pytest.mark.parametrize("returncode", [0, 1])
def test_only_a_complete_dump_becomes_a_backup(tmp_path, returncode):
    from auto_backup import run_pg_dump_backup
    abandoned = tmp_path / "auto_backup_20261224_120000.sql.partial"
    running = tmp_path / "auto_backup_20261224_180000.sql.partial"
    for partial in (abandoned, running):
        partial.write_text("half")
    os.utime(abandoned, (0, 0))

    def dump(command, **kwargs):
        target = Path(command[command.index("-f") + 1])
        target.write_text("half")
        assert not list(tmp_path.glob("*.sql")), "unfinished dump looks like a backup"
        return MagicMock(returncode=returncode, stderr="")

    with patch("auto_backup.subprocess.run", side_effect=dump):
        result = run_pg_dump_backup("postgresql://localhost/x", tmp_path)
    assert (result is not None) == (returncode == 0)
    assert set(tmp_path.iterdir()) == ({result, running} if result else {running})


def test_waiting_for_the_database_ends_by_the_clock():
    clock = iter([0, 12, 24, 36])
    with patch("collation_repair.psycopg2.connect", side_effect=psycopg2.OperationalError("x")) as connect, \
         patch("collation_repair.time.monotonic", side_effect=clock), \
         patch("collation_repair.time.sleep"):
        with pytest.raises(psycopg2.OperationalError):
            collation_repair._wait_for_database("postgresql://localhost/x", seconds=30)
    assert connect.call_count == 3
