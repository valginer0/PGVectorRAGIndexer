"""
Restoring documents from a backup made by /documents/export.

Each document is written like an upload: PostgreSQL and the LanceDB index change
together, and a failure leaves that document as it was before.
"""

import json
import logging
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from document_visibility import (
    VALID_VISIBILITIES,
    VISIBILITY_PRIVATE,
    VISIBILITY_SHARED,
)
from indexing_write_transaction import write_indexed_document

logger = logging.getLogger(__name__)


class InvalidBackupError(ValueError):
    """The backup can't be read or restored. Nothing was changed."""


class BackupDocument(NamedTuple):
    document_id: str
    source_uri: str
    chunks: list
    owner_id: Optional[str]
    visibility: Optional[str]  # None: made before 2.17.5, which didn't store it


def _parse_embedding(value: Any) -> List[float]:
    """The export writes embeddings as pgvector text, for example "[0.1,0.2]"."""
    if isinstance(value, str):
        value = json.loads(value)
    if not isinstance(value, list) or not value:
        raise ValueError("embedding is not a list of numbers")
    return [float(number) for number in value]


def _check_row(row: Dict[str, Any]) -> None:
    for field in ("document_id", "source_uri", "text_content"):
        if not isinstance(row[field], str) or not (row[field] or field == "text_content"):
            raise ValueError(f"{field} is not a text")
    index = row["chunk_index"]
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError(f"chunk_index {index!r} is not a number")


def parse_backup(backup_data: List[Dict[str, Any]], dimension: Optional[int] = None) -> List[BackupDocument]:
    """Read and check the whole backup, before anything is written."""
    rows: Dict[str, List[Dict[str, Any]]] = {}
    documents = []
    try:
        for row in backup_data:
            _check_row(row)
            rows.setdefault(row["document_id"], []).append(row)

        for document_id, doc_rows in rows.items():
            doc_rows.sort(key=lambda row: row["chunk_index"])
            chunks = []
            for row in doc_rows:
                embedding = _parse_embedding(row["embedding"])
                if dimension and len(embedding) != dimension:
                    raise ValueError(
                        f"it was made with a different embedding model "
                        f"({len(embedding)} dimensions instead of {dimension})"
                    )
                metadata = row.get("metadata") or {}
                if isinstance(metadata, str):
                    metadata = json.loads(metadata)
                if not isinstance(metadata, dict):
                    raise ValueError(f"document {document_id} has unreadable metadata")
                chunks.append((
                    document_id, row["chunk_index"], row["text_content"],
                    row["source_uri"], embedding, metadata,
                ))
            if len({chunk[1] for chunk in chunks}) != len(chunks):
                raise ValueError(f"document {document_id} has the same chunk twice")

            visibilities = {row.get("visibility") for row in doc_rows}
            if visibilities - VALID_VISIBILITIES - {None}:
                raise ValueError(f"document {document_id} has an unknown visibility")
            if VISIBILITY_PRIVATE in visibilities:
                visibility = VISIBILITY_PRIVATE
            else:
                visibility = None if None in visibilities else VISIBILITY_SHARED
            documents.append(BackupDocument(
                document_id=document_id,
                source_uri=doc_rows[0]["source_uri"],
                chunks=chunks,
                owner_id=next((row["owner_id"] for row in doc_rows if row.get("owner_id")), None),
                visibility=visibility,
            ))
    except KeyError as e:
        raise InvalidBackupError(f"The backup can't be read: {e} is missing") from e
    except (TypeError, ValueError, AttributeError) as e:
        raise InvalidBackupError(f"The backup can't be read: {e}") from e
    return documents


class _Accounts(NamedTuple):
    user_ids: set
    fallback_owner: Optional[str]  # who gets private documents without an owner


def _load_accounts(key_record: Any) -> _Accounts:
    """The user accounts, and who gets a private document that has no owner any more.

    The visibility rules treat private documents without an owner as shared, so
    they need one: the person restoring, or else an admin. A database error is
    raised: taken for "no accounts", it would make private documents visible.
    """
    from database import get_db_manager
    from role_permissions import has_permission

    with get_db_manager().get_cursor() as cursor:
        cursor.execute("SELECT id, role, api_key_id, is_active FROM users ORDER BY created_at, id")
        users = cursor.fetchall()

    key_id = key_record["id"] if isinstance(key_record, dict) else None
    active = [user for user in users if user[3]]
    owner = next((user[0] for user in active if key_id is not None and user[2] == key_id), None)
    if owner is None:
        owner = next((user[0] for user in active if has_permission(user[1], "system.admin")), None)
    return _Accounts({user[0] for user in users}, owner)


def _backup_access(document: BackupDocument, accounts: _Accounts) -> Tuple[Optional[str], str]:
    """The (owner_id, visibility) that a backed-up document should have."""
    owner_id = document.owner_id if document.owner_id in accounts.user_ids else None
    visibility = document.visibility
    if visibility is None:
        # An older backup: the document may have been private.
        visibility = VISIBILITY_PRIVATE if accounts.user_ids else VISIBILITY_SHARED
    if visibility == VISIBILITY_PRIVATE and owner_id is None:
        owner_id = accounts.fallback_owner
        if owner_id is None and accounts.user_ids:
            raise InvalidBackupError(
                f"{document.source_uri} is or may be private, and there is no active admin "
                f"to own it. Everyone could see it. Create an admin user first."
            )
    return owner_id, visibility


class _Plan(NamedTuple):
    exists: bool
    access: Optional[Tuple[Optional[str], str]]  # None: keep the present one
    made_private: bool  # others lose sight of it, or may have been able to see it


def _plan(repository: Any, document: BackupDocument, accounts: _Accounts) -> _Plan:
    """How to restore one document. See restore_backup() for the rules."""
    state = repository.get_document_state(document.document_id)
    if state is None:
        access = _backup_access(document, accounts)
        made_private = document.visibility is None and access[1] == VISIBILITY_PRIVATE
        return _Plan(False, access, made_private)
    owner_id, visibility = state["access"]
    is_private = visibility == VISIBILITY_PRIVATE and owner_id is not None
    if document.visibility != VISIBILITY_PRIVATE or (is_private and owner_id == document.owner_id):
        return _Plan(True, None, False)
    if is_private and accounts.fallback_owner:
        # It has changed hands. Neither owner may see what the other one wrote,
        # so an admin decides who gets it.
        return _Plan(True, (accounts.fallback_owner, VISIBILITY_PRIVATE), True)
    if is_private:
        return _Plan(True, None, False)

    access = _backup_access(document, accounts)
    return _Plan(True, access, access[0] is not None)


def restore_backup(
    repository: Any,
    backup_data: List[Dict[str, Any]],
    *,
    key_record: Any = None,
    lancedb_enabled: bool,
    dimension: Optional[int] = None,
) -> Dict[str, Any]:
    """Restore every document in the backup and return the counts.

    A document that was deleted gets its owner and visibility from the backup.
    If the backup doesn't have them, and there are user accounts, the document
    becomes private to the person restoring it, because it may have been private
    before.

    A document that still exists goes back to the backed-up content, and keeps
    its present owner and visibility. Only if it is shared now and was private
    in the backup, it becomes private to that owner again: the old text may hold what was taken out
    before the document was shared. If it is private to another owner now, it goes
    to the admin who restores it.

    Raises InvalidBackupError before anything is changed. Any other failure
    leaves the failing document as it was, and the ones before it restored, so
    the restore can simply be repeated.
    """
    documents = parse_backup(backup_data, dimension)
    chunks_restored = 0
    made_private = 0
    if not documents:
        return {
            "chunks_restored": 0, "document_count": 0,
            "made_private_count": 0, "keyword_search_ready": True,
        }

    accounts = _load_accounts(key_record)
    # Decided for all documents before the first one is written.
    plans = [_plan(repository, document, accounts) for document in documents]

    adapter = None
    markers = []
    if lancedb_enabled:
        # The keyword index is updated once, at the end. If that doesn't happen,
        # the marker makes RagVault rebuild the whole index.
        from services import get_lancedb_adapter
        adapter = get_lancedb_adapter()
        markers.append(adapter.mark_replacement_started())
    keyword_search_ready = True

    try:
        for done, (document, plan) in enumerate(zip(documents, plans)):
            try:
                write_indexed_document(
                    repository=repository,
                    document_id=document.document_id,
                    source_uri=document.source_uri,
                    chunks_data=document.chunks,
                    doc_metadata=document.chunks[0][5],
                    replace_existing=plan.exists,
                    lancedb_enabled=lancedb_enabled,
                    rebuild_fts=False,
                    operation_label="restored document",
                    access=plan.access,
                )
            except Exception as e:
                raise RuntimeError(
                    f"{done} of {len(documents)} documents were restored, then "
                    f"{document.source_uri} failed: {e}. You can repeat the restore."
                ) from e
            chunks_restored += len(document.chunks)
            made_private += plan.made_private
    finally:
        if adapter is not None:
            # Also after a failure, for the documents that were restored before it.
            keyword_search_ready = _rebuild_keyword_index(adapter)
            if keyword_search_ready:
                adapter.clear_markers(markers)

    logger.info("Restored %s documents (%s chunks) from a backup", len(documents), chunks_restored)
    return {
        "chunks_restored": chunks_restored,
        "document_count": len(documents),
        "made_private_count": made_private,
        "keyword_search_ready": keyword_search_ready,
    }


def _rebuild_keyword_index(adapter: Any) -> bool:
    from retriever_v2 import invalidate_lancedb_cache

    try:
        succeeded = adapter.rebuild_fts_index(parent_only=True)
    except Exception as e:
        logger.error("Could not rebuild the keyword index after a restore: %s", e)
        succeeded = False
    # The next search checks the markers again.
    invalidate_lancedb_cache()
    return succeeded
