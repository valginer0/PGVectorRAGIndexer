"""
Shared document write transaction for PostgreSQL + LanceDB indexing.

This module keeps the replacement/rollback sequence in one place so the
URI indexer and HTTP upload route cannot drift on safety-critical behavior.
"""

import logging
from typing import Any, Iterable, Optional

from indexing_worker import index_write_lock

logger = logging.getLogger(__name__)


ChunkTuple = tuple[str, int, str, str, Any, Optional[dict[str, Any]]]


def write_indexed_document(
    *,
    repository: Any,
    document_id: str,
    source_uri: str,
    chunks_data: Iterable[ChunkTuple],
    doc_metadata: dict[str, Any],
    replace_existing: bool,
    lancedb_enabled: bool,
    rebuild_fts: bool = True,
    operation_label: str = "document",
    access: Optional[tuple[Optional[str], str]] = None,
) -> None:
    """
    Store indexed chunks in PostgreSQL and the derived LanceDB index.

    An existing document is replaced in one PostgreSQL transaction, so a crash
    or a failed insert leaves the old version in place. LanceDB keeps serving the
    old version until PostgreSQL has the new one. A marker on disk covers the
    time in between: if the process dies there, the marker is still present after
    the restart and the repair sync rebuilds LanceDB from PostgreSQL.

    ``access`` is the (owner_id, visibility) to store. Without it, an existing
    document keeps its own and a new one is shared.

    If LanceDB fails after the commit, the old PostgreSQL chunks are restored
    from a backup, and the marker stays so that the index is rebuilt.
    """
    with index_write_lock:
        _write_indexed_document(
            repository=repository,
            document_id=document_id,
            source_uri=source_uri,
            chunks=list(chunks_data),
            doc_metadata=doc_metadata,
            replace_existing=replace_existing,
            lancedb_enabled=lancedb_enabled,
            rebuild_fts=rebuild_fts,
            operation_label=operation_label,
            access=access,
        )


def _write_indexed_document(
    *,
    repository: Any,
    document_id: str,
    source_uri: str,
    chunks: list[ChunkTuple],
    doc_metadata: dict[str, Any],
    replace_existing: bool,
    lancedb_enabled: bool,
    rebuild_fts: bool,
    operation_label: str,
    access: Optional[tuple[Optional[str], str]],
) -> None:
    """Body of write_indexed_document(), run while holding the write lock."""
    mutation_active = bool(lancedb_enabled)
    if mutation_active:
        from retriever_v2 import begin_lancedb_mutation
        begin_lancedb_mutation()

    postgres_committed = False
    old_chunks_backup: list[Any] = []
    old_state: dict[str, Any] = {}
    markers: list[Any] = []
    try:
        logger.info("Storing %s chunks in database...", len(chunks))
        if replace_existing:
            logger.info("Replacing existing document: %s", document_id)
            old_chunks_backup = repository.get_document_chunks_for_reinsert(document_id)
            old_state = repository.get_document_state(document_id) or {}
            if lancedb_enabled:
                from services import get_lancedb_adapter
                markers.append(get_lancedb_adapter().mark_replacement_started())
            if access is not None:
                repository.replace_document_chunks(document_id, chunks, access=access)
            else:
                repository.replace_document_chunks(document_id, chunks)
        elif access is not None:
            repository.insert_chunks(chunks, access=access)
        else:
            repository.insert_chunks(chunks)
        postgres_committed = True

        if lancedb_enabled:
            from services import get_lancedb_adapter
            lancedb_adapter = get_lancedb_adapter()

            lancedb_chunks = [
                (chunk_index, text_content, embedding, chunk_metadata)
                for (
                    _doc_id,
                    chunk_index,
                    text_content,
                    _chunk_source_uri,
                    embedding,
                    chunk_metadata,
                ) in chunks
            ]
            aggregated_text = "\n\n".join(item[2] for item in chunks)

            lancedb_adapter.upsert_document(
                document_id=document_id,
                source_uri=source_uri,
                chunks=lancedb_chunks,
                aggregated_text=aggregated_text,
                doc_metadata=doc_metadata,
            )
            if rebuild_fts:
                lancedb_adapter.rebuild_fts_index(parent_only=True)
            # Last, because a failure above rolls PostgreSQL back to the old version.
            lancedb_adapter.clear_markers(markers)

        from retriever_v2 import invalidate_lancedb_cache
        invalidate_lancedb_cache()
    except Exception as e:
        logger.error(
            "Failed to index %s into LanceDB-backed stores: %s. "
            "Rolling back PostgreSQL if needed...",
            operation_label,
            e,
            exc_info=True,
        )
        from retriever_v2 import distrust_lancedb_index
        distrust_lancedb_index()
        if postgres_committed:
            try:
                if not old_chunks_backup:
                    repository.delete_document(document_id)
                else:
                    if access is None:
                        # Not changed. The owner may have been deleted meanwhile.
                        old_state.pop("access", None)
                    try:
                        repository.replace_document_chunks(
                            document_id, old_chunks_backup, **old_state
                        )
                    except Exception:
                        if "access" not in old_state:
                            raise
                        # Its owner may have been deleted meanwhile. The new access
                        # is at least as strict as the old one.
                        old_state["access"] = access
                        repository.replace_document_chunks(
                            document_id, old_chunks_backup, **old_state
                        )
                    logger.info(
                        "Restored previous version of document %s (%s chunks) "
                        "after failed replacement",
                        document_id,
                        len(old_chunks_backup),
                    )
            except Exception as rollback_err:
                logger.critical(
                    "PostgreSQL rollback failed for document %s: %s",
                    document_id,
                    rollback_err,
                    exc_info=True,
                )
            if old_chunks_backup and lancedb_enabled:
                try:
                    from services import get_lancedb_adapter
                    get_lancedb_adapter().delete_document(document_id)
                except Exception as lancedb_err:
                    logger.warning(
                        "Could not remove partial LanceDB replacement for %s: %s",
                        document_id,
                        lancedb_err,
                    )
        elif markers:
            _clear_markers_if_unchanged(repository, document_id, old_chunks_backup, markers)
        raise
    finally:
        if mutation_active:
            from retriever_v2 import end_lancedb_mutation
            end_lancedb_mutation()


def _comparable(row: Any) -> tuple:
    """A stored chunk with its embedding as a list (arrays don't compare to one bool)."""
    document_id, chunk_index, text, source_uri, embedding, metadata = row
    return document_id, chunk_index, text, source_uri, list(embedding), metadata


def _clear_markers_if_unchanged(
    repository: Any, document_id: str, old_chunks: list[Any], markers: list[Any]
) -> None:
    """Drop the markers of a failed replacement if PostgreSQL has the old version.

    Usually it was rolled back, and LanceDB was not touched. But if the connection
    broke during the commit, the new version may be stored. Then, or if that can't
    be checked, the markers stay and the index is rebuilt.
    """
    try:
        current = repository.get_document_chunks_for_reinsert(document_id)
        if [_comparable(row) for row in current] == [_comparable(row) for row in old_chunks]:
            from services import get_lancedb_adapter
            get_lancedb_adapter().clear_markers(markers)
    except Exception as e:
        logger.warning("Could not check document %s after a failed write: %s", document_id, e)
