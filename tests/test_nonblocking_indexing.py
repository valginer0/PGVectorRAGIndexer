"""
Requests that change the index run on a background worker.

Covers:
1. The event loop keeps serving other requests while a document is indexed.
2. Index-changing jobs still run one at a time, in arrival order.
3. An upload's temporary file is always removed, also after an error or a
   cancelled request.
4. Searches keep working during back-to-back writes, and a readiness check that
   overlaps a write does not report drift.
"""

import asyncio
import io
import os
import threading
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import retriever_v2
from indexing_worker import run_in_indexing_worker


# ---------------------------------------------------------------------------
# The worker
# ---------------------------------------------------------------------------


async def test_worker_runs_jobs_one_at_a_time_in_order():
    active = 0
    most_active = 0
    order = []

    def job(n):
        nonlocal active, most_active
        active += 1
        most_active = max(most_active, active)
        threading.Event().wait(0.01)
        order.append(n)
        active -= 1

    await asyncio.gather(*(run_in_indexing_worker(job, n) for n in range(10)))

    assert most_active == 1
    assert order == list(range(10))


async def test_worker_passes_exceptions_through():
    def fail():
        raise ValueError("bad file")

    with pytest.raises(ValueError, match="bad file"):
        await run_in_indexing_worker(fail)


async def test_queued_job_still_runs_when_its_request_is_cancelled():
    release = threading.Event()
    done = threading.Event()

    first = asyncio.create_task(run_in_indexing_worker(release.wait, 5))
    queued = asyncio.create_task(run_in_indexing_worker(done.set))
    await asyncio.sleep(0)
    queued.cancel()
    with pytest.raises(asyncio.CancelledError):
        await queued
    release.set()
    await first
    await run_in_indexing_worker(lambda: None)

    assert done.is_set()


# ---------------------------------------------------------------------------
# /upload-and-index
# ---------------------------------------------------------------------------


@pytest.fixture
def upload_env(monkeypatch):
    """The upload route with a fake indexer whose processing step can be held."""
    import routers.indexing_api as mod

    env = SimpleNamespace(
        started=threading.Event(), release=threading.Event(), temp_paths=[], error=None
    )

    def process(source_uri, custom_metadata, ocr_mode):
        env.temp_paths.append(source_uri)
        assert os.path.exists(source_uri)
        env.started.set()
        assert env.release.wait(5)
        if env.error:
            raise env.error
        chunks = [SimpleNamespace(page_content="text", metadata={})]
        return SimpleNamespace(
            document_id="", source_uri="", chunks=chunks, metadata=dict(custom_metadata),
            processed_at=datetime.now(timezone.utc),
            get_chunk_texts=lambda: ["text"],
        )

    idx = MagicMock()
    idx.repository.get_document_by_id.return_value = None
    idx.processor.process.side_effect = process
    idx.embedding_service.encode_batch.side_effect = lambda texts, show_progress: [[0.1]]
    monkeypatch.setattr(mod, "get_indexer", lambda: idx)
    monkeypatch.setattr("indexing_runs.start_run", lambda **kw: 1)
    monkeypatch.setattr("indexing_runs.complete_run", lambda run_id, **kw: None)
    monkeypatch.setattr(
        "config.get_config",
        lambda: SimpleNamespace(retrieval=SimpleNamespace(lancedb_enabled=False)),
    )

    async def upload():
        from starlette.datastructures import UploadFile

        return await mod.upload_and_index(
            file=UploadFile(file=io.BytesIO(b"content"), filename="t.txt"),
            force_reindex=False, custom_source_uri=None, document_type=None,
            metadata_json=None, ocr_mode=None, key_record=None,
        )

    env.upload = upload
    yield env
    env.release.set()


async def _wait_for(event):
    for _ in range(500):
        if event.is_set():
            return
        await asyncio.sleep(0.01)
    pytest.fail("timed out")


async def test_event_loop_stays_free_during_upload(upload_env):
    task = asyncio.create_task(upload_env.upload())
    # On the event loop, process() would block here until its own timeout.
    await _wait_for(upload_env.started)
    assert not task.done()
    upload_env.release.set()

    assert (await task).status == "success"
    assert not os.path.exists(upload_env.temp_paths[0])


async def test_temp_file_is_removed_after_a_processing_error(upload_env):
    from fastapi import HTTPException

    upload_env.error = RuntimeError("cannot read")
    upload_env.release.set()

    with pytest.raises(HTTPException):
        await upload_env.upload()

    assert not os.path.exists(upload_env.temp_paths[0])


async def test_cancelled_upload_finishes_and_removes_its_temp_file(upload_env):
    task = asyncio.create_task(upload_env.upload())
    await _wait_for(upload_env.started)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # The job is still reading the file, so it must not disappear yet.
    assert os.path.exists(upload_env.temp_paths[0])

    upload_env.release.set()
    await run_in_indexing_worker(lambda: None)
    assert not os.path.exists(upload_env.temp_paths[0])


# ---------------------------------------------------------------------------
# Search readiness while writes are running
# ---------------------------------------------------------------------------


@pytest.fixture
def readiness(monkeypatch):
    for name, value in {
        "_lancedb_cache_dirty": True,
        "_lancedb_cached_ready": False,
        "_lancedb_cached_status": None,
        "_lancedb_current_drift_signature": None,
        "_lancedb_failed_sync_signature": None,
        "_lancedb_sync_failure_message": None,
        "_lancedb_mutation_count": 0,
        "_lancedb_last_known_good": False,
    }.items():
        monkeypatch.setattr(retriever_v2, name, value)

    in_sync = {"total_documents": 1, "total_chunks": 5}
    adapter = MagicMock()
    adapter.get_statistics.return_value = dict(in_sync)
    adapter.interrupted_replacements.return_value = []
    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)
    retriever = retriever_v2.DocumentRetriever.__new__(retriever_v2.DocumentRetriever)
    retriever.repository = MagicMock()
    retriever.repository.get_statistics.return_value = dict(in_sync)
    return SimpleNamespace(retriever=retriever, adapter=adapter)


def test_searches_keep_working_during_back_to_back_writes(readiness):
    assert readiness.retriever.check_readiness() == "READY"
    for _ in range(2):  # no search (and so no new check) between the two writes
        retriever_v2.begin_lancedb_mutation()
        assert readiness.retriever.check_readiness() == "READY"
        retriever_v2.end_lancedb_mutation()


def test_index_is_not_trusted_after_a_failed_write(readiness):
    assert readiness.retriever.check_readiness() == "READY"
    retriever_v2.begin_lancedb_mutation()
    retriever_v2.distrust_lancedb_index()
    retriever_v2.end_lancedb_mutation()

    retriever_v2.begin_lancedb_mutation()
    assert readiness.retriever.check_readiness() == "MUTATING"
    retriever_v2.end_lancedb_mutation()


@pytest.mark.parametrize("check_fails", [False, True])
def test_check_that_overlaps_a_write_does_not_report_drift(readiness, check_fails):
    assert readiness.retriever.check_readiness() == "READY"
    retriever_v2.invalidate_lancedb_cache()

    def counts_change_midway(*args, **kwargs):
        retriever_v2.begin_lancedb_mutation()
        retriever_v2.end_lancedb_mutation()
        if check_fails:
            raise RuntimeError("table changed")
        return {"total_documents": 1, "total_chunks": 9}

    readiness.retriever.repository.get_statistics.side_effect = counts_change_midway
    assert readiness.retriever.check_readiness() == "READY"

    # Once writes have stopped, a real difference is still found.
    readiness.retriever.repository.get_statistics.side_effect = None
    readiness.retriever.repository.get_statistics.return_value = {
        "total_documents": 1, "total_chunks": 9,
    }
    assert readiness.retriever.check_readiness() == "NOT_READY"


def test_interrupted_replacement_is_drift_even_if_the_counts_match(readiness):
    readiness.adapter.interrupted_replacements.return_value = ["marker"]
    assert readiness.retriever.check_readiness() == "NOT_READY"


def _patch_sync(monkeypatch, sync):
    import scripts.sync_lancedb

    monkeypatch.setattr(scripts.sync_lancedb, "sync_postgres_to_lancedb", sync)


def test_rebuild_waits_for_a_running_write(readiness, monkeypatch):
    from indexing_worker import index_write_lock

    synced = threading.Event()
    _patch_sync(monkeypatch, lambda force: synced.set())

    with index_write_lock:
        rebuild = threading.Thread(target=readiness.retriever._run_background_sync)
        rebuild.start()
        assert not synced.wait(0.2)
    rebuild.join(5)
    assert synced.is_set()


def test_index_is_not_used_during_a_rebuild(readiness, monkeypatch):
    """The counts match here, as they do once all rows are copied."""
    seen = []
    _patch_sync(monkeypatch, lambda force: seen.append(readiness.retriever.check_readiness()))
    readiness.retriever._run_background_sync()

    assert seen == ["MUTATING"]
    assert readiness.retriever.check_readiness() == "READY"


@pytest.mark.parametrize("sync_fails", [False, True])
def test_rebuild_clears_markers_only_if_it_succeeds(readiness, monkeypatch, sync_fails):
    def sync(force):
        if sync_fails:
            raise RuntimeError("did not converge")

    _patch_sync(monkeypatch, sync)
    readiness.adapter.interrupted_replacements.return_value = ["marker"]
    readiness.retriever._run_background_sync((1, 5, 1, 5))

    if sync_fails:
        readiness.adapter.clear_markers.assert_not_called()
    else:
        readiness.adapter.clear_markers.assert_called_once_with(["marker"])


def test_index_is_not_trusted_after_a_postgres_delete_fails(readiness, monkeypatch):
    from indexer_v2 import DocumentIndexer

    assert readiness.retriever.check_readiness() == "READY"
    indexer = DocumentIndexer.__new__(DocumentIndexer)
    indexer.config = SimpleNamespace(retrieval=SimpleNamespace(lancedb_enabled=True))
    indexer.repository = MagicMock()
    indexer.repository.delete_document.side_effect = RuntimeError("statement timeout")

    with pytest.raises(RuntimeError):
        indexer.delete_document("doc-1")

    readiness.adapter.delete_document.assert_called_once_with("doc-1")
    assert retriever_v2._lancedb_last_known_good is False


# ---------------------------------------------------------------------------
# Ownership changes
# ---------------------------------------------------------------------------


async def test_ownership_transfer_waits_for_a_running_replacement(monkeypatch):
    """Otherwise a replacement that was allowed earlier could undo the transfer."""
    import routers.visibility_api as mod

    order = []
    release = threading.Event()
    monkeypatch.setattr(
        "document_visibility.transfer_ownership", lambda *a: order.append("transfer") or 1
    )
    monkeypatch.setattr("activity_log.log_activity", lambda *a, **kw: None)

    async def body():
        return {"new_owner_id": "u2"}

    def replacement():
        assert release.wait(5)
        order.append("replacement")

    running = asyncio.create_task(run_in_indexing_worker(replacement))
    await asyncio.sleep(0)
    transfer = asyncio.create_task(
        mod.transfer_document_ownership_endpoint("doc-1", SimpleNamespace(json=body))
    )
    await asyncio.sleep(0.05)
    release.set()
    await asyncio.gather(running, transfer)

    assert order == ["replacement", "transfer"]
