"""
Restoring documents from a backup made by /documents/export.

Each document is written like an upload: PostgreSQL and the LanceDB index change
together, and a failure leaves that document as it was before.
"""

import json
import logging
from typing import Any, Dict, List, NamedTuple, Optional

from document_visibility import (
    VALID_VISIBILITIES,
    VISIBILITY_PRIVATE,
    VISIBILITY_SHARED,
    resolve_user_id_for_key_record,
)
from indexing_write_transaction import write_indexed_document

logger = logging.getLogger(__name__)


class InvalidBackupError(ValueError):
    """The backup can't be read. Nothing was changed."""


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


def parse_backup(backup_data: List[Dict[str, Any]], dimension: Optional[int] = None) -> List[BackupDocument]:
    """Read and check the whole backup, before anything is written."""
    rows: Dict[str, List[Dict[str, Any]]] = {}
    documents = []
    try:
        for row in backup_data:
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


def _fallback_owner(key_record: Any) -> Optional[str]:
    """Who gets a private document that has no owner any more.

    The visibility rules treat private documents without an owner as shared, so
    they need one: the person restoring, or else an admin. None if there are no
    accounts, because then there is nobody to hide a document from.
    """
    from users import ROLE_ADMIN, list_users

    owner = resolve_user_id_for_key_record(key_record)
    if owner:
        return owner
    admins = list_users(role=ROLE_ADMIN)
    return admins[-1]["id"] if admins else None


def restore_backup(
    repository: Any,
    backup_data: List[Dict[str, Any]],
    *,
    key_record: Any = None,
    lancedb_enabled: bool,
    dimension: Optional[int] = None,
) -> Dict[str, Any]:
    """Restore every document in the backup and return the counts.

    A document that still exists goes back to the backed-up content, and keeps
    its present owner and visibility. One that was deleted gets those from the
    backup. If the backup doesn't have them, and there are user accounts, the
    document becomes private to the person restoring it, because it may have been
    private before.

    Raises InvalidBackupError before anything is changed. Any other failure
    leaves the failing document as it was, and the ones before it restored, so
    the restore can simply be repeated.
    """
    from users import get_user

    documents = parse_backup(backup_data, dimension)
    chunks_restored = 0
    made_private = 0
    known_owners: Dict[str, bool] = {}
    fallback_owner = _fallback_owner(key_record) if documents else None

    for done, document in enumerate(documents):
        exists = repository.document_exists(document.document_id)
        access = None
        if not exists:
            owner_id, visibility = document.owner_id, document.visibility
            if owner_id and owner_id not in known_owners:
                known_owners[owner_id] = get_user(owner_id) is not None
            if owner_id and not known_owners[owner_id]:
                owner_id = None
            if visibility is None:
                visibility = VISIBILITY_PRIVATE if fallback_owner else VISIBILITY_SHARED
                made_private += bool(fallback_owner)
            if visibility == VISIBILITY_PRIVATE:
                owner_id = owner_id or fallback_owner
            access = (owner_id, visibility)
        try:
            write_indexed_document(
                repository=repository,
                document_id=document.document_id,
                source_uri=document.source_uri,
                chunks_data=document.chunks,
                doc_metadata=document.chunks[0][5],
                replace_existing=exists,
                lancedb_enabled=lancedb_enabled,
                rebuild_fts=False,
                operation_label="restored document",
                access=access,
            )
        except Exception as e:
            raise RuntimeError(
                f"{done} of {len(documents)} documents were restored, then "
                f"{document.source_uri} failed: {e}. You can repeat the restore."
            ) from e
        chunks_restored += len(document.chunks)

    if documents and lancedb_enabled:
        # Once for all documents. Without it, keyword search doesn't find them.
        from services import get_lancedb_adapter
        get_lancedb_adapter().rebuild_fts_index(parent_only=True)

    logger.info("Restored %s documents (%s chunks) from a backup", len(documents), chunks_restored)
    return {
        "chunks_restored": chunks_restored,
        "document_count": len(documents),
        "made_private_count": made_private,
    }
