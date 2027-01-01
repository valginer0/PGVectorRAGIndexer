"""
Indexing and Document Locking routes for PGVectorRAGIndexer.
"""

import logging
import os
import tempfile
import hashlib
import json
from datetime import datetime, timezone
from typing import Optional, Any
import xxhash
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status, Request, Query

from api_models import IndexRequest, IndexResponse
from services import get_indexer, encrypted_pdfs_encountered
from auth import require_api_key, require_permission
from indexing_worker import index_write_lock, run_in_indexing_worker
from document_processor import (
    UnsupportedFormatError,
    DocumentProcessingError,
    EncryptedPDFError,
)

logger = logging.getLogger(__name__)

indexing_router = APIRouter(tags=["Indexing"])


def _may_replace_document(key_record: Optional[dict], document_id: str) -> bool:
    """Overwrite guard: may this caller replace an existing document?

    Without this, any user could overwrite (and take ownership of) another
    user's document — including a private one — by uploading a file with the
    same name, since document_id derives from the display name.

    - Local mode / no auth context: allowed.
    - Unowned documents: allowed (shared corpus behavior).
    - Owned documents: only the owner or an admin (system.admin).
    """
    if not isinstance(key_record, dict):
        return True
    from document_visibility import get_document_visibility
    info = get_document_visibility(document_id) or {}
    existing_owner = info.get("owner_id")
    if not existing_owner:
        return True
    from users import get_user_by_api_key
    from role_permissions import has_permission
    user = get_user_by_api_key(key_record["id"])
    if user is None:
        return False
    return user["id"] == existing_owner or has_permission(user.get("role", ""), "system.admin")


def _assign_owner_if_authenticated(key_record: Optional[dict], document_id: Optional[str]) -> None:
    """Auto-assign document ownership to the uploading user (auth mode only).

    A document that already has an owner keeps it: an admin who replaces
    someone's private document must not lock them out of it.

    Best-effort: a failure leaves the document with the default shared
    visibility (same as before this feature) and must not fail the indexing
    that already succeeded.
    """
    if not document_id:
        return
    try:
        from document_visibility import (
            get_document_visibility,
            resolve_user_id_for_key_record,
            set_document_owner,
        )
        # A scheduled scan could otherwise replace the rows during the update.
        with index_write_lock:
            user_id = resolve_user_id_for_key_record(key_record)
            if user_id and not (get_document_visibility(document_id) or {}).get("owner_id"):
                set_document_owner(document_id, user_id)
                logger.info(f"Assigned owner {user_id} to document {document_id}")
    except Exception as e:
        logger.warning(f"Could not auto-assign owner for document {document_id}: {e}")


@indexing_router.post("/index", response_model=IndexResponse)
async def index_document(
    request: IndexRequest,
    key_record: Optional[dict] = Depends(require_permission("documents.write")),
):
    """Index a document from URI. Requires the documents.write permission."""
    from indexing_runs import start_run, complete_run
    from indexer_v2 import ReplacementNotAuthorizedError
    run_id = start_run(trigger="api", source_uri=request.source_uri)
    try:
        idx = get_indexer()
        # Same overwrite guard as /upload-and-index: replacing an existing
        # owned document (and taking ownership afterwards) is restricted to
        # its owner or an admin. Checked via callback so identical-hash
        # re-index requests still skip cleanly for everyone.
        def index_and_assign_owner() -> dict:
            outcome = idx.index_document(
                source_uri=request.source_uri,
                force_reindex=request.force_reindex,
                custom_metadata=request.metadata,
                may_replace=lambda doc_id: _may_replace_document(key_record, doc_id)
            )
            # In the same job, so the next queued request already sees the owner.
            if outcome['status'] == 'success':
                _assign_owner_if_authenticated(key_record, outcome.get('document_id'))
            return outcome

        result = await run_in_indexing_worker(index_and_assign_owner)

        if result['status'] == 'error':
            complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                         errors=[{"source_uri": request.source_uri, "error": result.get('message', '')}])
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=result['message']
            )

        added = 1 if result.get('status') == 'success' else 0
        skipped = 1 if result.get('status') == 'skipped' else 0
        complete_run(run_id, status="success", files_scanned=1,
                     files_added=added, files_skipped=skipped)
        return IndexResponse(**result)
    except HTTPException:
        raise
    except ReplacementNotAuthorizedError:
        complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                     errors=[{"source_uri": request.source_uri, "error": "replacement_not_authorized"}])
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A document with this source belongs to another user; "
                   "only its owner or an admin can replace it.",
        )
    except Exception as e:
        complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                     errors=[{"source_uri": request.source_uri, "error": str(e)}])
        logger.error(f"Indexing failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Indexing failed: {str(e)}"
        )


def _remove_temp_file(temp_path: Optional[str]) -> None:
    """Best-effort removal of an upload's temporary file."""
    if temp_path and os.path.exists(temp_path):
        try:
            os.remove(temp_path)
            logger.debug(f"Cleaned up temp file: {temp_path}")
        except Exception as e:
            logger.warning(f"Failed to clean up temp file {temp_path}: {e}")


def _without_temp_name(message: str, temp_path: Optional[str], name: str) -> str:
    """Name the user's own file in an error message, not our temporary copy."""
    if not temp_path:
        return message
    return message.replace(temp_path, name).replace(os.path.basename(temp_path), name)


def _index_uploaded_file(
    *,
    idx: Any,
    run_id: Any,
    temp_path: str,
    document_id: str,
    display_name: str,
    file_hash: str,
    metadata: dict[str, Any],
    force_reindex: bool,
    custom_source_uri: Optional[str],
    ocr_mode: Optional[str],
    key_record: Optional[dict],
) -> IndexResponse:
    """Parse, embed and store an uploaded file (runs on the indexing worker).

    Removes the temporary file when done. Errors propagate to the route, which
    maps them to HTTP responses.
    """
    from indexing_runs import complete_run

    try:
        existing_doc = idx.repository.get_document_by_id(document_id)
        if not force_reindex and existing_doc:
            existing_hash = (existing_doc.get('metadata') or {}).get('file_hash')
            if existing_hash and existing_hash == file_hash:
                complete_run(run_id, status="success", files_scanned=1, files_skipped=1)
                return IndexResponse(
                    status='skipped',
                    document_id=document_id,
                    source_uri=display_name,
                    chunks_indexed=0,
                    message='Document already indexed with matching file hash'
                )
            logger.info(
                "Existing upload %s will be reindexed because file hash changed or is missing",
                document_id,
            )

        # Past this point an existing document would be deleted and replaced —
        # identical-hash re-uploads skipped above and never hit this guard.
        if existing_doc and not _may_replace_document(key_record, document_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="A document with this name belongs to another user; "
                       "only its owner or an admin can replace it.",
            )

        # Process document from temp file
        processed_doc = idx.processor.process(
            source_uri=temp_path,
            custom_metadata=metadata,
            ocr_mode=ocr_mode  # Pass OCR mode to processor
        )

        # Regenerate document_id based on the display name (not temp path)
        processed_doc.document_id = document_id
        processed_doc.source_uri = display_name
        processed_doc.metadata['source_uri'] = display_name
        processed_doc.metadata['document_id'] = processed_doc.document_id
        if custom_source_uri:
            processed_doc.metadata['custom_source_uri'] = custom_source_uri

        # Generate embeddings
        logger.info(f"Generating embeddings for {len(processed_doc.chunks)} chunks...")
        chunk_texts = processed_doc.get_chunk_texts()
        embeddings = idx.embedding_service.encode_batch(chunk_texts, show_progress=False)

        # Prepare chunks for insertion
        chunks_data = []
        for i, (chunk, embedding) in enumerate(zip(processed_doc.chunks, embeddings)):
            chunks_data.append((
                processed_doc.document_id,
                i,
                chunk.page_content,
                processed_doc.source_uri,  # This is now the original filename
                embedding,
                processed_doc.metadata  # Include metadata
            ))

        from config import get_config
        config = get_config()
        from indexing_write_transaction import write_indexed_document
        write_indexed_document(
            repository=idx.repository,
            document_id=processed_doc.document_id,
            source_uri=processed_doc.source_uri,
            chunks_data=chunks_data,
            doc_metadata=processed_doc.metadata,
            replace_existing=bool(existing_doc),
            lancedb_enabled=bool(getattr(config.retrieval, "lancedb_enabled", False)),
            rebuild_fts=True,
            operation_label="uploaded document",
        )

        logger.info(f"✓ Successfully indexed document: {processed_doc.document_id}")

        _assign_owner_if_authenticated(key_record, processed_doc.document_id)
        complete_run(run_id, status="success", files_scanned=1,
                     files_added=1 if not force_reindex else 0,
                     files_updated=1 if force_reindex else 0)
        return IndexResponse(
            status='success',
            document_id=processed_doc.document_id,
            source_uri=processed_doc.source_uri,
            chunks_indexed=len(chunks_data),
            message=processed_doc.metadata.get('extraction_warning')
        )
    finally:
        _remove_temp_file(temp_path)


@indexing_router.post("/upload-and-index", response_model=IndexResponse)
async def upload_and_index(
    file: UploadFile = File(...),
    force_reindex: Any = Form(default=False),
    custom_source_uri: Optional[str] = Form(default=None),
    document_type: Optional[str] = Form(default=None),
    metadata_json: Optional[str] = Form(default=None, alias="metadata"),
    ocr_mode: Optional[str] = Form(default=None),
    key_record: Optional[dict] = Depends(require_permission("documents.write")),
):
    """
    Upload a file and index it immediately.
    """
    from indexing_runs import start_run, complete_run

    # Robust bool conversion for Form data
    if isinstance(force_reindex, str):
        force_reindex = force_reindex.lower() in ("true", "1", "t", "y", "yes")

    source = custom_source_uri or file.filename or "upload"
    run_id = start_run(trigger="upload", source_uri=source)
    temp_path = None
    parsed_path = None
    shown_name = os.path.basename(file.filename or "upload")
    try:
        # Create temporary file with original extension
        suffix = os.path.splitext(file.filename)[1] if file.filename else '.tmp'
        bytes_written = 0
        hasher = xxhash.xxh64()
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_path = temp_file.name
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                bytes_written += len(chunk)
                hasher.update(chunk)
                temp_file.write(chunk)
        uploaded_file_hash = hasher.hexdigest()

        logger.info(f"Uploaded file: {file.filename} ({bytes_written} bytes) -> {temp_path}")

        # Determine the source URI to use (custom path or filename)
        display_name = custom_source_uri or file.filename or "upload"
        logger.info(f"upload_and_index: force_reindex={force_reindex} (type={type(force_reindex)})")

        # Process the file using temp path, but with custom source_uri for document_id
        idx = get_indexer()
        document_id = hashlib.sha256(display_name.encode()).hexdigest()[:16]

        user_metadata: dict[str, Any] = {}
        if metadata_json:
            try:
                parsed_metadata = json.loads(metadata_json)
                if not isinstance(parsed_metadata, dict):
                    raise ValueError("metadata must be a JSON object")
                user_metadata = parsed_metadata
            except (TypeError, ValueError, json.JSONDecodeError) as e:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid metadata JSON: {e}",
                )
        if (
            document_type
            and user_metadata.get("type") is not None
            and user_metadata.get("type") != document_type
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="document_type conflicts with metadata.type",
            )

        metadata = dict(user_metadata)
        metadata.update({
            'upload_method': 'http_upload',
            'original_filename': file.filename,
            'display_name': display_name,
            'file_hash': uploaded_file_hash,
            'temp_path': temp_path
        })
        if custom_source_uri:
            metadata['custom_source_uri'] = custom_source_uri

        # document_type is the explicit form-field override for metadata.type.
        if document_type:
            metadata['type'] = document_type

        # From here on the work is synchronous and slow, and the background job
        # owns the temporary file.
        job_temp_path, temp_path = temp_path, None
        parsed_path = job_temp_path
        return await run_in_indexing_worker(
            _index_uploaded_file,
            idx=idx,
            run_id=run_id,
            temp_path=job_temp_path,
            document_id=document_id,
            display_name=display_name,
            file_hash=uploaded_file_hash,
            metadata=metadata,
            force_reindex=force_reindex,
            custom_source_uri=custom_source_uri,
            ocr_mode=ocr_mode,
            key_record=key_record,
        )

    except HTTPException:
        raise
    except EncryptedPDFError as e:
        from errors import raise_api_error, ErrorCode
        # Return 403 with specific error type for encrypted PDFs
        source = custom_source_uri or file.filename
        logger.warning(f"Encrypted PDF detected: {source}")

        # Record for later querying (uploader recorded so the listing can be
        # scoped to the caller's own entries in team mode)
        encrypted_pdfs_encountered.append({
            "source_uri": source,
            "filename": file.filename,
            "detected_at": datetime.now(timezone.utc).isoformat(),
            "uploader_key_id": key_record["id"] if isinstance(key_record, dict) else None,
        })

        complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                     errors=[{"source_uri": source, "error": "encrypted_pdf"}])

        raise_api_error(
            ErrorCode.ENCRYPTED_PDF,
            message=_without_temp_name(str(e), parsed_path, shown_name),
            details={"source_uri": source}
        )
    except (UnsupportedFormatError, DocumentProcessingError) as e:
        from errors import raise_api_error, ErrorCode
        error_message = _without_temp_name(str(e), parsed_path, shown_name)

        # Check if this is an OCR mode "only" skip (not an error, just skipped)
        if error_message.startswith("Skipped:"):
            logger.info(f"File skipped due to OCR mode: {file.filename}")
            # Return success with 0 chunks to indicate skip
            complete_run(run_id, status="success", files_scanned=1, files_skipped=1)
            return IndexResponse(
                status='skipped',
                document_id='',
                source_uri=custom_source_uri if custom_source_uri else (file.filename or ''),
                chunks_indexed=0,
                message=error_message
            )

        complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                     errors=[{"source_uri": source, "error": error_message}])
        logger.error(f"Upload and index failed: {e}")

        raise_api_error(
            ErrorCode.UNSUPPORTED_FORMAT if isinstance(e, UnsupportedFormatError) else ErrorCode.DOCUMENT_PROCESSING_FAILED,
            message=error_message,
            details={"source_uri": source}
        )
    except Exception as e:
        from errors import raise_api_error, ErrorCode
        complete_run(run_id, status="failed", files_scanned=1, files_failed=1,
                     errors=[{"source_uri": source, "error": str(e)}])
        logger.error(f"Upload and index failed: {e}")
        raise_api_error(
            ErrorCode.DOCUMENT_PROCESSING_FAILED,
            message=f"Upload and index failed: {_without_temp_name(str(e), parsed_path, shown_name)}",
            details={"source_uri": source}
        )
    finally:
        # Only set if the upload failed before the background job took it over
        _remove_temp_file(temp_path)


@indexing_router.post("/documents/locks/acquire", tags=["Document Locks"], dependencies=[Depends(require_api_key)])
async def acquire_document_lock(request: Request):
    """Acquire a lock on a document for indexing."""
    from document_locks import acquire_lock
    try:
        body = await request.json()
        source_uri = body.get("source_uri")
        client_id = body.get("client_id")
        if not source_uri or not client_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_uri and client_id are required",
            )
        result = acquire_lock(
            source_uri=source_uri,
            client_id=client_id,
            ttl_minutes=body.get("ttl_minutes", 10),
            lock_reason=body.get("lock_reason", "indexing"),
        )
        if result["ok"]:
            return result
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=result,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to acquire lock: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to acquire lock: {str(e)}",
        )


@indexing_router.post("/documents/locks/release", tags=["Document Locks"], dependencies=[Depends(require_api_key)])
async def release_document_lock(request: Request):
    """Release a lock on a document."""
    from document_locks import release_lock
    try:
        body = await request.json()
        source_uri = body.get("source_uri")
        client_id = body.get("client_id")
        if not source_uri or not client_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_uri and client_id are required",
            )
        if release_lock(source_uri, client_id):
            return {"ok": True}
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No lock found for {source_uri} by client {client_id}",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to release lock: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to release lock: {str(e)}",
        )


@indexing_router.post("/documents/locks/force-release", tags=["Document Locks"], dependencies=[Depends(require_api_key)])
async def force_release_document_lock(request: Request):
    """Force-release a lock regardless of holder."""
    from document_locks import force_release_lock
    try:
        body = await request.json()
        source_uri = body.get("source_uri")
        if not source_uri:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="source_uri is required",
            )
        success = force_release_lock(source_uri=source_uri)
        return {"ok": success}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to force-release lock: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to force-release lock: {str(e)}",
        )


@indexing_router.get("/documents/locks", tags=["Document Locks"])
async def list_document_locks(
    client_id: Optional[str] = Query(default=None),
    key_record: Optional[dict] = Depends(require_api_key),
):
    """List active document locks (locks on documents hidden from the caller are omitted)."""
    from document_locks import list_locks
    from document_visibility import filter_entries_by_hidden_source
    try:
        locks = filter_entries_by_hidden_source(list_locks(client_id=client_id), key_record)
        return {"locks": locks, "count": len(locks)}
    except Exception as e:
        logger.error(f"Failed to list locks: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list locks: {str(e)}",
        )


@indexing_router.get("/documents/locks/check", tags=["Document Locks"], dependencies=[Depends(require_api_key)])
async def check_document_lock(
    source_uri: str = Query(...),
):
    """Check if a specific document is locked."""
    from document_locks import check_lock
    try:
        lock = check_lock(source_uri=source_uri)
        return {"locked": lock is not None, "lock": lock}
    except Exception as e:
        logger.error(f"Failed to check lock: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to check lock: {str(e)}",
        )


@indexing_router.post("/documents/locks/cleanup", tags=["Document Locks"], dependencies=[Depends(require_api_key)])
async def cleanup_expired_document_locks():
    """Remove all expired locks."""
    from document_locks import cleanup_expired_locks
    try:
        deleted = cleanup_expired_locks()
        return {"deleted": deleted, "ok": True}
    except Exception as e:
        logger.error(f"Failed to cleanup locks: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to cleanup locks: {str(e)}",
        )
