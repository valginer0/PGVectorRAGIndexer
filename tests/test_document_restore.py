"""
Export, delete and restore of documents, with a real PostgreSQL database and a
real LanceDB index. In 2.17.4 restoring failed as soon as LanceDB was on, and
the tests used stand-ins for both stores.
"""

import json
from types import SimpleNamespace

import pytest

from document_restore import InvalidBackupError, parse_backup, restore_backup

pytestmark = pytest.mark.database

OWNER = "restore-owner"
ADMIN = "restore-admin"


@pytest.fixture
def stores(db_manager, tmp_path, monkeypatch):
    """Both stores, holding a two-chunk document and a one-chunk document."""
    from database import DocumentRepository
    from lancedb_adapter import BackendLanceDBAdapter
    from indexing_write_transaction import write_indexed_document

    adapter = BackendLanceDBAdapter(str(tmp_path / "lancedb"))
    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)
    repo = DocumentRepository(db_manager)

    def write(document_id, uri, texts):
        write_indexed_document(
            repository=repo, document_id=document_id, source_uri=uri,
            chunks_data=[
                (document_id, i, text, uri, [0.1 + i] * 384, {"type": "note"})
                for i, text in enumerate(texts)
            ],
            doc_metadata={"type": "note"}, replace_existing=repo.document_exists(document_id),
            lancedb_enabled=True,
        )

    write("doc-1", "/docs/one.txt", ["alpha first", "alpha second"])
    write("doc-2", "/docs/two.txt", ["beta only"])
    yield SimpleNamespace(repo=repo, adapter=adapter, db=db_manager, write=write)

    with db_manager.get_cursor() as cursor:
        cursor.execute("DELETE FROM users WHERE id = ANY(%s)", ([OWNER, ADMIN],))


def _export(stores, filters=None):
    """As the desktop app does it: through JSON."""
    return json.loads(json.dumps(stores.repo.export_documents(filters or {})))


def _delete(stores, document_id):
    stores.repo.delete_document(document_id)
    stores.adapter.delete_document(document_id)


def _restore(stores, backup, **kwargs):
    return restore_backup(stores.repo, backup, lancedb_enabled=True, dimension=384, **kwargs)


def _add_user(stores, user_id, role="user"):
    with stores.db.get_cursor() as cursor:
        cursor.execute(
            "INSERT INTO users (id, email, role) VALUES (%s, %s, %s)",
            (user_id, f"{user_id}@test.local", role),
        )


def _access(stores, document_id):
    with stores.db.get_cursor() as cursor:
        cursor.execute(
            "SELECT DISTINCT owner_id, visibility FROM document_chunks WHERE document_id = %s",
            (document_id,),
        )
        return cursor.fetchall()


def _set_access(stores, document_id, owner_id, visibility):
    from document_visibility import set_document_owner_and_visibility
    set_document_owner_and_visibility(document_id, owner_id, visibility)


def _counts(stores):
    pg = stores.repo.get_statistics()
    lance = stores.adapter.get_statistics()
    return [(s["total_documents"], s["total_chunks"]) for s in (pg, lance)]


def _found_by_words(stores, words):
    rows = stores.adapter.search_parent_child(words, [0.1] * 384, child_parent_spill_ratio=1.0)
    return rows[0]["document_id"] if rows else None


def test_deleted_documents_come_back_in_both_stores(stores):
    backup = _export(stores)
    _delete(stores, "doc-1")
    _delete(stores, "doc-2")
    assert _counts(stores) == [(0, 0), (0, 0)]

    result = _restore(stores, backup)

    assert result == {"chunks_restored": 3, "document_count": 2, "made_private_count": 0}
    assert _counts(stores) == [(2, 3), (2, 3)]
    assert _found_by_words(stores, "beta") == "doc-2"
    assert _export(stores)[0]["embedding"] == backup[0]["embedding"]


def test_the_api_restores_what_it_exported(stores, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from auth import require_admin, require_api_key
    from routers import search_api

    config = SimpleNamespace(
        retrieval=SimpleNamespace(lancedb_enabled=True), embedding=SimpleNamespace(dimension=384)
    )
    monkeypatch.setattr("config.get_config", lambda: config)
    app = FastAPI()
    app.include_router(search_api.search_router)
    app.dependency_overrides[require_admin] = lambda: None
    app.dependency_overrides[require_api_key] = lambda: None
    client = TestClient(app)

    backup = client.post("/documents/export", json={"filters": {"type": "*"}}).json()
    _delete(stores, "doc-1")
    response = client.post("/documents/restore", json={"backup_data": backup["backup_data"]})

    assert response.status_code == 200, response.text
    assert response.json()["document_count"] == 2
    assert _counts(stores) == [(2, 3), (2, 3)]

    broken = [{**backup["backup_data"][0], "embedding": "nonsense"}]
    assert client.post("/documents/restore", json={"backup_data": broken}).status_code == 400


def test_restoring_over_a_changed_document_brings_back_the_backup(stores):
    backup = _export(stores)
    stores.write("doc-1", "/docs/one.txt", ["gamma changed"])

    _restore(stores, backup)

    texts = [row[2] for row in stores.repo.get_document_chunks_for_reinsert("doc-1")]
    assert texts == ["alpha first", "alpha second"]
    assert _counts(stores) == [(2, 3), (2, 3)]


def test_a_failed_restore_never_deletes_existing_documents(stores, monkeypatch):
    backup = _export(stores)

    def fail(**_kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(stores.adapter, "upsert_document", fail)
    with pytest.raises(RuntimeError, match="0 of 2 documents were restored"):
        _restore(stores, backup)

    assert _export(stores) and _counts(stores)[0] == (2, 3)


def test_an_unreadable_backup_changes_nothing(stores):
    backup = _export(stores)
    _delete(stores, "doc-1")
    backup[-1]["embedding"] = "[0.1, 0.2]"

    with pytest.raises(InvalidBackupError, match="different embedding model"):
        _restore(stores, backup)
    assert _counts(stores) == [(1, 1), (1, 1)]


def test_a_private_document_stays_private_with_its_owner(stores):
    _add_user(stores, OWNER)
    _set_access(stores, "doc-1", OWNER, "private")
    backup = _export(stores)
    _delete(stores, "doc-1")

    result = _restore(stores, backup)

    assert _access(stores, "doc-1") == [(OWNER, "private")]
    assert _access(stores, "doc-2") == [(None, "shared")]
    assert result["made_private_count"] == 0


def test_a_document_made_private_after_the_backup_stays_private(stores):
    backup = _export(stores)
    _add_user(stores, OWNER)
    _set_access(stores, "doc-1", OWNER, "private")

    _restore(stores, backup)

    assert _access(stores, "doc-1") == [(OWNER, "private")]


def test_a_private_document_of_a_deleted_user_goes_to_an_admin(stores):
    """Without an owner, everyone could see it."""
    _add_user(stores, OWNER)
    _add_user(stores, ADMIN, role="admin")
    _set_access(stores, "doc-1", OWNER, "private")
    backup = _export(stores)
    _delete(stores, "doc-1")
    with stores.db.get_cursor() as cursor:
        cursor.execute("DELETE FROM users WHERE id = %s", (OWNER,))

    _restore(stores, backup)

    assert _access(stores, "doc-1") == [(ADMIN, "private")]


@pytest.mark.parametrize("accounts", [True, False])
def test_a_backup_from_an_older_version(stores, accounts):
    """It doesn't say who could see its documents."""
    backup = [
        {k: v for k, v in row.items() if k not in ("owner_id", "visibility")}
        for row in _export(stores)
    ]
    if accounts:
        _add_user(stores, ADMIN, role="admin")
    _delete(stores, "doc-1")

    result = _restore(stores, backup)

    assert _access(stores, "doc-1") == ([(ADMIN, "private")] if accounts else [(None, "shared")])
    assert _access(stores, "doc-2") == [(None, "shared")]  # was not deleted
    assert result["made_private_count"] == (1 if accounts else 0)


@pytest.mark.parametrize("change", [
    {"chunk_index": None}, {"visibility": "secret"}, {"embedding": None}, {"embedding": "[]"},
])
def test_parse_backup_rejects_damaged_rows(change):
    row = {
        "document_id": "d", "chunk_index": 0, "text_content": "x", "source_uri": "x.txt",
        "embedding": "[0.1,0.2]", "metadata": {}, "owner_id": None, "visibility": "shared",
    }
    assert parse_backup([row])[0].chunks[0][4] == [0.1, 0.2]
    with pytest.raises(InvalidBackupError):
        parse_backup([row, {**row, "chunk_index": 1, **change}])
    with pytest.raises(InvalidBackupError):
        parse_backup([row, row])
    del row["embedding"]
    with pytest.raises(InvalidBackupError, match="embedding"):
        parse_backup([row])
