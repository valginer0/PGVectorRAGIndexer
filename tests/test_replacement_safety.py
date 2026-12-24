"""
Replacement-safety tests (third-party review 2026-06-11).

Covers two P1 findings:
1. /index must enforce the same overwrite guard as /upload-and-index so a
   writer cannot take over another user's document by reindexing its source.
2. Replacing an existing document must not lose the old version when the
   replacement fails partway (insert failure or LanceDB upsert failure).
"""

import io
import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

BACKUP_CHUNKS = [
    ("doc-1", 0, "old chunk 0", "t.txt", [0.0, 0.0], {"file_hash": "oldhash"}),
    ("doc-1", 1, "old chunk 1", "t.txt", [0.0, 0.1], {"file_hash": "oldhash"}),
]


def _fake_processed_doc(doc_id="doc-1", source="t.txt", n_chunks=2, file_hash="newhash"):
    chunks = [SimpleNamespace(page_content=f"new chunk {i}", metadata={}) for i in range(n_chunks)]
    doc = SimpleNamespace(
        document_id=doc_id,
        source_uri=source,
        chunks=chunks,
        metadata={"file_hash": file_hash, "source_uri": source, "document_id": doc_id},
        processed_at=datetime.now(timezone.utc),
    )
    doc.get_chunk_texts = lambda: [c.page_content for c in chunks]
    return doc


def _failing_replacement(repo):
    """Make the replacement transaction fail (PostgreSQL rolls it back itself)."""
    repo.replace_document_chunks.side_effect = RuntimeError("insert blew up")


def _recording_replacements(repo):
    """Record replacement transactions."""
    replacements = []

    def replace(document_id, chunks):
        replacements.append(chunks)
        return len(chunks)

    repo.replace_document_chunks.side_effect = replace
    return replacements


def _failing_first_insert(repo):
    """Make repo.insert_chunks fail on the first (replacement) insert only."""
    inserts = []

    def insert_chunks(chunks):
        inserts.append(chunks)
        if len(inserts) == 1:
            raise RuntimeError("insert blew up")
        return len(chunks)

    repo.insert_chunks.side_effect = insert_chunks
    return inserts


def _make_indexer(repo, lancedb_enabled=False):
    from indexer_v2 import DocumentIndexer

    idx = DocumentIndexer.__new__(DocumentIndexer)
    idx.config = SimpleNamespace(retrieval=SimpleNamespace(lancedb_enabled=lancedb_enabled))
    idx.db_manager = MagicMock()
    idx.repository = repo
    idx.embedding_service = MagicMock()
    idx.embedding_service.encode_batch.side_effect = (
        lambda texts, show_progress=False: [[0.1, 0.2] for _ in texts]
    )
    idx.processor = MagicMock()
    idx.processor.process.return_value = _fake_processed_doc()
    return idx


def _repo_with_existing(file_hash="oldhash"):
    repo = MagicMock()
    repo.get_document_by_id.return_value = {"metadata": {"file_hash": file_hash}}
    repo.get_document_chunks_for_reinsert.return_value = BACKUP_CHUNKS
    return repo


# ---------------------------------------------------------------------------
# Replacement authorization on the indexer (/index path)
# ---------------------------------------------------------------------------


def test_index_guard_denies_replacement_of_existing_doc():
    from indexer_v2 import ReplacementNotAuthorizedError

    repo = _repo_with_existing()
    idx = _make_indexer(repo)

    with pytest.raises(ReplacementNotAuthorizedError):
        idx.index_document("t.txt", force_reindex=True, may_replace=lambda doc_id: False)

    repo.delete_document.assert_not_called()
    repo.insert_chunks.assert_not_called()
    repo.replace_document_chunks.assert_not_called()


def test_index_guard_allows_owner_replacement():
    repo = _repo_with_existing()
    idx = _make_indexer(repo)

    res = idx.index_document("t.txt", force_reindex=True, may_replace=lambda doc_id: True)

    assert res["status"] == "success"
    repo.get_document_chunks_for_reinsert.assert_called_once_with("doc-1")
    # One transaction, never a separate delete followed by an insert.
    repo.replace_document_chunks.assert_called_once()
    repo.delete_document.assert_not_called()
    repo.insert_chunks.assert_not_called()


def test_index_guard_not_consulted_for_new_document():
    repo = MagicMock()
    repo.get_document_by_id.return_value = None
    idx = _make_indexer(repo)
    guard = MagicMock(return_value=False)

    res = idx.index_document("t.txt", may_replace=guard)

    assert res["status"] == "success"
    guard.assert_not_called()


def test_index_guard_not_consulted_for_identical_hash_skip():
    # Existing hash matches the new file hash -> skip path, no replacement.
    repo = _repo_with_existing(file_hash="newhash")
    idx = _make_indexer(repo)
    guard = MagicMock(return_value=False)

    res = idx.index_document("t.txt", may_replace=guard)

    assert res["status"] == "skipped"
    guard.assert_not_called()
    repo.delete_document.assert_not_called()


# ---------------------------------------------------------------------------
# Replacement-safe rollback in the indexer (/index path)
# ---------------------------------------------------------------------------


def test_index_replacement_keeps_old_doc_on_insert_failure():
    repo = _repo_with_existing()
    _failing_replacement(repo)
    idx = _make_indexer(repo)

    res = idx.index_document("t.txt", force_reindex=True)

    assert res["status"] == "error"
    # The database rolled back to the old version, so nothing may touch it again.
    repo.replace_document_chunks.assert_called_once()
    repo.delete_document.assert_not_called()
    repo.insert_chunks.assert_not_called()


def test_index_replacement_restores_old_doc_on_lancedb_failure(monkeypatch):
    repo = _repo_with_existing()
    replacements = _recording_replacements(repo)

    adapter = MagicMock()
    adapter.upsert_document.side_effect = RuntimeError("LanceDB disk full")
    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)

    idx = _make_indexer(repo, lancedb_enabled=True)

    res = idx.index_document("t.txt", force_reindex=True)

    assert res["status"] == "error"
    assert "disk full" in res["message"]
    # New chunks stored, then the backup restored after the LanceDB failure.
    assert len(replacements) == 2
    assert replacements[-1] == BACKUP_CHUNKS
    # Partial LanceDB replacement removed so drift repair resyncs from PostgreSQL.
    adapter.delete_document.assert_called_with("doc-1")


def test_index_no_rollback_inserts_for_brand_new_doc_failure():
    repo = MagicMock()
    repo.get_document_by_id.return_value = None
    inserts = _failing_first_insert(repo)
    idx = _make_indexer(repo)

    res = idx.index_document("t.txt")

    assert res["status"] == "error"
    # Nothing to restore, and nothing was committed that would need cleaning up.
    assert len(inserts) == 1
    repo.delete_document.assert_not_called()
    repo.get_document_chunks_for_reinsert.assert_not_called()


# ---------------------------------------------------------------------------
# /index route wiring
# ---------------------------------------------------------------------------


def _patch_runs(monkeypatch, completed):
    monkeypatch.setattr("indexing_runs.start_run", lambda **kw: 1)
    monkeypatch.setattr(
        "indexing_runs.complete_run", lambda run_id, **kw: completed.update(kw)
    )


async def test_index_route_maps_replacement_denied_to_403(monkeypatch):
    import routers.indexing_api as mod
    from indexer_v2 import ReplacementNotAuthorizedError
    from api_models import IndexRequest
    from fastapi import HTTPException

    fake_idx = MagicMock()
    fake_idx.index_document.side_effect = ReplacementNotAuthorizedError("doc-1")
    monkeypatch.setattr(mod, "get_indexer", lambda: fake_idx)
    completed = {}
    _patch_runs(monkeypatch, completed)

    with pytest.raises(HTTPException) as exc:
        await mod.index_document(IndexRequest(source_uri="x.txt"), key_record={"id": 2})

    assert exc.value.status_code == 403
    assert completed.get("status") == "failed"


async def test_index_route_wires_overwrite_guard(monkeypatch):
    import routers.indexing_api as mod
    from api_models import IndexRequest

    captured = {}

    def fake_index_document(**kwargs):
        captured.update(kwargs)
        return {
            "status": "success",
            "document_id": "doc-1",
            "source_uri": "x.txt",
            "chunks_indexed": 1,
        }

    fake_idx = MagicMock()
    fake_idx.index_document.side_effect = fake_index_document
    monkeypatch.setattr(mod, "get_indexer", lambda: fake_idx)
    monkeypatch.setattr(mod, "_assign_owner_if_authenticated", lambda *a: None)

    guard_calls = []

    def fake_guard(key_record, doc_id):
        guard_calls.append((key_record, doc_id))
        return False

    monkeypatch.setattr(mod, "_may_replace_document", fake_guard)
    _patch_runs(monkeypatch, {})

    await mod.index_document(IndexRequest(source_uri="x.txt"), key_record={"id": 7})

    may_replace = captured["may_replace"]
    assert may_replace("doc-9") is False
    assert guard_calls == [({"id": 7}, "doc-9")]


# ---------------------------------------------------------------------------
# /upload-and-index replacement-safe rollback
# ---------------------------------------------------------------------------


async def test_upload_replacement_keeps_old_doc_on_failure(monkeypatch):
    import routers.indexing_api as mod
    from fastapi import HTTPException
    from starlette.datastructures import UploadFile as StarletteUploadFile

    repo = _repo_with_existing(file_hash="different-from-upload")
    _failing_replacement(repo)

    fake_idx = MagicMock()
    fake_idx.repository = repo
    fake_idx.processor.process.return_value = _fake_processed_doc()
    fake_idx.embedding_service.encode_batch.side_effect = (
        lambda texts, show_progress=False: [[0.1, 0.2] for _ in texts]
    )

    monkeypatch.setattr(mod, "get_indexer", lambda: fake_idx)
    monkeypatch.setattr(
        "config.get_config",
        lambda: SimpleNamespace(retrieval=SimpleNamespace(lancedb_enabled=False)),
    )
    _patch_runs(monkeypatch, {})

    upload = StarletteUploadFile(file=io.BytesIO(b"new content"), filename="t.txt")

    with pytest.raises(HTTPException):
        await mod.upload_and_index(
            file=upload,
            force_reindex=True,
            custom_source_uri=None,
            document_type=None,
            metadata_json=None,
            ocr_mode=None,
            key_record=None,
        )

    # The database rolled back to the old version, so nothing may touch it again.
    repo.replace_document_chunks.assert_called_once()
    repo.delete_document.assert_not_called()
    repo.insert_chunks.assert_not_called()


async def test_upload_replacement_restores_old_doc_on_lancedb_failure(monkeypatch):
    import routers.indexing_api as mod
    from fastapi import HTTPException
    from starlette.datastructures import UploadFile as StarletteUploadFile

    repo = _repo_with_existing(file_hash="different-from-upload")
    replacements = _recording_replacements(repo)

    fake_idx = MagicMock()
    fake_idx.repository = repo
    fake_idx.processor.process.return_value = _fake_processed_doc()
    fake_idx.embedding_service.encode_batch.side_effect = (
        lambda texts, show_progress=False: [[0.1, 0.2] for _ in texts]
    )

    adapter = MagicMock()
    adapter.upsert_document.side_effect = RuntimeError("LanceDB disk full")

    monkeypatch.setattr(mod, "get_indexer", lambda: fake_idx)
    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)
    monkeypatch.setattr(
        "config.get_config",
        lambda: SimpleNamespace(retrieval=SimpleNamespace(lancedb_enabled=True)),
    )
    _patch_runs(monkeypatch, {})

    upload = StarletteUploadFile(file=io.BytesIO(b"new content"), filename="t.txt")

    with pytest.raises(HTTPException):
        await mod.upload_and_index(
            file=upload,
            force_reindex=True,
            custom_source_uri=None,
            document_type=None,
            metadata_json=None,
            ocr_mode=None,
            key_record=None,
        )

    document_id = hashlib.sha256(b"t.txt").hexdigest()[:16]
    assert len(replacements) == 2
    assert replacements[-1] == BACKUP_CHUNKS
    adapter.delete_document.assert_called_with(document_id)


# ---------------------------------------------------------------------------
# Order of the two stores during a replacement
# ---------------------------------------------------------------------------


def _write_replacement(repo, adapter, monkeypatch):
    from indexing_write_transaction import write_indexed_document

    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)
    write_indexed_document(
        repository=repo,
        document_id="doc-1",
        source_uri="t.txt",
        chunks_data=[("doc-1", 0, "new", "t.txt", [0.1], {})],
        doc_metadata={},
        replace_existing=True,
        lancedb_enabled=True,
    )


@pytest.fixture
def marker_adapter(tmp_path):
    """The real marker functions, with the LanceDB tables mocked away."""
    from lancedb_adapter import BackendLanceDBAdapter

    adapter = BackendLanceDBAdapter.__new__(BackendLanceDBAdapter)
    adapter.db_path = tmp_path
    adapter.upsert_document = MagicMock()
    adapter.delete_document = MagicMock()
    adapter.rebuild_fts_index = MagicMock()
    return adapter


def test_marker_covers_the_time_between_the_two_stores(marker_adapter, monkeypatch):
    """A crash anywhere between the commit and the LanceDB write leaves a marker."""
    seen = {}
    repo = _repo_with_existing()
    repo.replace_document_chunks.side_effect = lambda *a: seen.update(
        commit=len(marker_adapter.interrupted_replacements())
    )
    marker_adapter.upsert_document.side_effect = lambda **kw: seen.update(
        upsert=len(marker_adapter.interrupted_replacements())
    )

    _write_replacement(repo, marker_adapter, monkeypatch)

    assert seen == {"commit": 1, "upsert": 1}
    assert marker_adapter.interrupted_replacements() == []
    # The old version stays searchable until the new one is stored.
    marker_adapter.delete_document.assert_not_called()


def test_failed_postgres_write_leaves_no_marker(marker_adapter, monkeypatch):
    repo = _repo_with_existing()
    _failing_replacement(repo)

    with pytest.raises(RuntimeError):
        _write_replacement(repo, marker_adapter, monkeypatch)

    # Nothing changed in either store, so no index rebuild is needed.
    assert marker_adapter.interrupted_replacements() == []
    marker_adapter.upsert_document.assert_not_called()


def test_lost_connection_during_commit_leaves_the_marker(marker_adapter, monkeypatch):
    """The write reports a failure, but PostgreSQL has stored the new version."""
    repo = _repo_with_existing()
    _failing_replacement(repo)
    repo.get_document_chunks_for_reinsert.side_effect = [
        BACKUP_CHUNKS, [("doc-1", 0, "new", "t.txt", [0.1], {})],
    ]

    with pytest.raises(RuntimeError):
        _write_replacement(repo, marker_adapter, monkeypatch)

    assert len(marker_adapter.interrupted_replacements()) == 1


def test_metadata_only_change_is_noticed_after_a_lost_connection(marker_adapter, monkeypatch):
    repo = _repo_with_existing()
    _failing_replacement(repo)
    changed = [row[:5] + ({"file_hash": "oldhash", "type": "contract"},) for row in BACKUP_CHUNKS]
    repo.get_document_chunks_for_reinsert.side_effect = [BACKUP_CHUNKS, changed]

    with pytest.raises(RuntimeError):
        _write_replacement(repo, marker_adapter, monkeypatch)

    assert len(marker_adapter.interrupted_replacements()) == 1


@pytest.mark.parametrize("failing_step", ["upsert_document", "rebuild_fts_index"])
def test_failed_lancedb_write_leaves_the_marker(marker_adapter, monkeypatch, failing_step):
    repo = _repo_with_existing()
    getattr(marker_adapter, failing_step).side_effect = RuntimeError("LanceDB disk full")

    with pytest.raises(RuntimeError):
        _write_replacement(repo, marker_adapter, monkeypatch)

    assert len(marker_adapter.interrupted_replacements()) == 1


# ---------------------------------------------------------------------------
# Replacement transaction against a real database
# ---------------------------------------------------------------------------


def _db_chunks(text, n, doc_id="doc-1"):
    return [(doc_id, i, f"{text} {i}", "t.txt", [0.1] * 384, {"v": text}) for i in range(n)]


def _db_texts(repo, doc_id="doc-1"):
    return [row[2] for row in repo.get_document_chunks_for_reinsert(doc_id)]


@pytest.mark.database
def test_replace_document_chunks_replaces_only_that_document(db_manager):
    from database import DocumentRepository

    repo = DocumentRepository(db_manager)
    repo.insert_chunks(_db_chunks("old", 3))
    repo.insert_chunks(_db_chunks("other", 2, doc_id="doc-2"))

    assert repo.replace_document_chunks("doc-1", _db_chunks("new", 2)) == 2

    assert _db_texts(repo) == ["new 0", "new 1"]
    assert _db_texts(repo, "doc-2") == ["other 0", "other 1"]


@pytest.mark.database
def test_replace_document_chunks_is_invisible_until_commit(db_manager, monkeypatch):
    """Another connection sees the complete old version until the commit.

    A process killed at this point leaves the same state behind.
    """
    import database

    repo = database.DocumentRepository(db_manager)
    repo.insert_chunks(_db_chunks("old", 3))
    seen = []
    real_execute_values = database.execute_values

    def insert_then_look(*args, **kwargs):
        real_execute_values(*args, **kwargs)
        seen.append(_db_texts(repo))

    monkeypatch.setattr(database, "execute_values", insert_then_look)
    repo.replace_document_chunks("doc-1", _db_chunks("new", 2))

    assert seen == [["old 0", "old 1", "old 2"]]
    assert _db_texts(repo) == ["new 0", "new 1"]


@pytest.mark.database
def test_replace_document_chunks_rolls_back_on_failure(db_manager):
    from database import DatabaseError, DocumentRepository

    repo = DocumentRepository(db_manager)
    repo.insert_chunks(_db_chunks("old", 3))

    duplicate_index = _db_chunks("new", 1) + _db_chunks("new", 1)
    with pytest.raises(DatabaseError):
        repo.replace_document_chunks("doc-1", duplicate_index)

    assert _db_texts(repo) == ["old 0", "old 1", "old 2"]


@pytest.mark.database
def test_document_deleted_meanwhile_is_not_brought_back(db_manager):
    from database import DatabaseError, DocumentRepository

    repo = DocumentRepository(db_manager)
    with pytest.raises(DatabaseError, match="no longer exists"):
        repo.replace_document_chunks("doc-1", _db_chunks("new", 2))

    assert _db_texts(repo) == []


@pytest.mark.database
def test_replacing_a_private_document_keeps_it_private(db_manager):
    from database import DocumentRepository

    repo = DocumentRepository(db_manager)
    repo.insert_chunks(_db_chunks("old", 3))
    with db_manager.get_cursor() as cursor:
        cursor.execute(
            "INSERT INTO users (id, display_name) VALUES ('replace-u1', 'Owner') "
            "ON CONFLICT (id) DO NOTHING"
        )
        cursor.execute(
            "UPDATE document_chunks SET owner_id = 'replace-u1', visibility = 'private'"
        )

    repo.replace_document_chunks("doc-1", _db_chunks("new", 2))

    with db_manager.get_cursor() as cursor:
        cursor.execute("SELECT text_content, owner_id, visibility FROM document_chunks ORDER BY 1")
        assert cursor.fetchall() == [
            ("new 0", "replace-u1", "private"),
            ("new 1", "replace-u1", "private"),
        ]


@pytest.mark.database
def test_failed_analyze_does_not_fail_a_stored_replacement(db_manager, monkeypatch):
    from database import ConnectionPoolError, DocumentRepository

    repo = DocumentRepository(db_manager)
    repo.insert_chunks(_db_chunks("old", 3))

    def fail(*args, **kwargs):
        raise ConnectionPoolError("connection lost")

    monkeypatch.setattr(db_manager, "execute_query", fail)
    assert repo.replace_document_chunks("doc-1", _db_chunks("new", 2)) == 2


# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------


def test_replacing_a_document_keeps_its_owner(monkeypatch):
    import routers.indexing_api as mod

    set_owner = MagicMock()
    monkeypatch.setattr("document_visibility.resolve_user_id_for_key_record", lambda key: "admin")
    monkeypatch.setattr("document_visibility.set_document_owner", set_owner)
    monkeypatch.setattr(
        "document_visibility.get_document_visibility", lambda doc_id: {"owner_id": "someone"}
    )
    mod._assign_owner_if_authenticated({"id": 1}, "doc-1")
    set_owner.assert_not_called()
