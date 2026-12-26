"""
Document visibility and ownership module for #3 Multi-User Support Phase 2.

Provides per-user document scoping:
- Documents can be 'shared' (visible to all) or 'private' (owner + admins only)
- Ownership is tracked via owner_id (FK to users table)
- NULL owner_id = system/shared document (backward compatible)
- Admins can see all documents regardless of visibility
- Visibility filters can be injected into search/list queries

Visibility rules:
1. shared docs: visible to everyone
2. private docs: visible to owner and admins only
3. NULL owner_id: treated as shared (backward compat for pre-existing docs)
"""

import logging
from typing import Optional, Iterable, List, Dict, Any, Set, Tuple

logger = logging.getLogger(__name__)

# Visibility constants
VISIBILITY_SHARED = "shared"
VISIBILITY_PRIVATE = "private"
VALID_VISIBILITIES = {VISIBILITY_SHARED, VISIBILITY_PRIVATE}


# ---------------------------------------------------------------------------
# DB helper
# ---------------------------------------------------------------------------


def _get_db_connection():
    """Get a pooled database connection as a context manager.

    Always use with ``with _get_db_connection() as conn:`` to ensure
    the connection is returned to the pool after use.
    """
    from database import get_db_manager
    return get_db_manager().get_connection()


# ---------------------------------------------------------------------------
# SQL filter generation
# ---------------------------------------------------------------------------


def visibility_where_clause(user_id: Optional[str] = None, is_admin: bool = False) -> Tuple[str, list]:
    """Generate a WHERE clause fragment for document visibility filtering.

    Args:
        user_id: The current user's ID (None = unauthenticated/local mode).
        is_admin: Whether the current user is an admin.

    Returns:
        Tuple of (sql_fragment, params) to AND into a query.
        Returns ("", []) if no filtering is needed (admin or no auth).
    """
    # Admins see everything
    if is_admin:
        return "", []

    # No user context (local mode / no auth) — see all shared docs
    if not user_id:
        return "(visibility = 'shared' OR visibility IS NULL OR owner_id IS NULL)", []

    # Regular user: see shared docs + own private docs
    return (
        "(visibility = 'shared' OR visibility IS NULL OR owner_id IS NULL OR owner_id = %s)",
        [user_id],
    )


def visibility_where_clause_for_document(
    document_id: str,
    user_id: Optional[str] = None,
    is_admin: bool = False,
) -> Tuple[str, list]:
    """Check if a specific document is visible to a user.

    Returns a WHERE clause that matches the document only if visible.
    """
    vis_sql, vis_params = visibility_where_clause(user_id, is_admin)
    if vis_sql:
        sql = f"document_id = %s AND {vis_sql}"
        return sql, [document_id] + vis_params
    else:
        return "document_id = %s", [document_id]


def get_hidden_document_ids(user_id: Optional[str] = None, is_admin: bool = False) -> List[str]:
    """Return document_ids the given user must NOT see in search results.

    These are private documents owned by someone else. Admins see everything
    (empty list). A caller with no user context (user_id=None but auth
    enforced) is hidden from ALL private documents.
    """
    if is_admin:
        return []
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            if user_id:
                cursor.execute(
                    """
                    SELECT DISTINCT document_id FROM document_chunks
                    WHERE visibility = 'private' AND owner_id IS NOT NULL AND owner_id != %s
                    """,
                    (user_id,),
                )
            else:
                cursor.execute(
                    """
                    SELECT DISTINCT document_id FROM document_chunks
                    WHERE visibility = 'private' AND owner_id IS NOT NULL
                    """
                )
            return [row[0] for row in cursor.fetchall()]
    except Exception as e:
        # Silently failing open would leak private docs into search results.
        # Re-raise so the search endpoint errors instead of leaking.
        logger.error("Failed to compute hidden document ids: %s", e)
        raise


def resolve_user_id_for_key_record(key_record: Optional[Dict[str, Any]]) -> Optional[str]:
    """Return the user id linked to an API key record, or None.

    None means no user context: auth disabled (local mode), an unresolved
    dependency sentinel, or a key not linked to any user.
    """
    if not isinstance(key_record, dict):
        return None
    from users import get_user_by_api_key

    user = get_user_by_api_key(key_record["id"])
    return user["id"] if user else None


def visibility_clause_for_key_record(key_record: Optional[Dict[str, Any]]) -> Tuple[str, list]:
    """Resolve the caller behind an API key record into a SQL visibility filter.

    Returns (sql_fragment, params) to AND into a document_chunks query.

    - key_record not a dict (auth disabled / local mode / test sentinel): no filter.
    - Key linked to an admin user: no filter.
    - Key linked to a regular user: shared docs + own docs.
    - Key not linked to any user: shared docs only.
    """
    if not isinstance(key_record, dict):
        return "", []
    from users import get_user_by_api_key
    from role_permissions import has_permission

    user = get_user_by_api_key(key_record["id"])
    if user is None:
        return visibility_where_clause(None, False)
    is_admin = has_permission(user.get("role", ""), "system.admin")
    return visibility_where_clause(user["id"], is_admin)


def document_visible_for_key_record(document_id: str, key_record: Optional[Dict[str, Any]]) -> bool:
    """Return True if document_id is visible to the caller represented by key_record."""
    if not isinstance(key_record, dict):
        return True
    from users import get_user_by_api_key
    from role_permissions import has_permission

    user = get_user_by_api_key(key_record["id"])
    if user is None:
        sql, params = visibility_where_clause_for_document(document_id, None, False)
    else:
        is_admin = has_permission(user.get("role", ""), "system.admin")
        sql, params = visibility_where_clause_for_document(document_id, user["id"], is_admin)

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT EXISTS(SELECT 1 FROM document_chunks WHERE {sql})",
                params,
            )
            row = cursor.fetchone()
            return bool(row and row[0])
    except Exception as e:
        logger.error("Failed to check document visibility for caller: %s", e)
        raise


def visible_document_ids(document_ids: Iterable[str], key_record: Optional[Dict[str, Any]]) -> Set[str]:
    """Those of the documents that exist and that the caller may see.

    Raises an error if that can't be checked. For callers who see everything
    (local mode, admins) nothing is checked.
    """
    ids = set(document_ids)
    sql, params = visibility_clause_for_key_record(key_record)
    if not ids or not sql:
        return ids
    with _get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT document_id FROM document_chunks WHERE document_id = ANY(%s) "
            f"GROUP BY document_id HAVING BOOL_AND({sql})",
            [list(ids), *params],
        )
        return {row[0] for row in cursor.fetchall()}


def is_admin_key_record(key_record: Optional[Dict[str, Any]]) -> bool:
    """True if the caller is local mode (no auth context) or an admin user.

    Used by read surfaces that show all entries to admins but only a
    caller's own entries otherwise.
    """
    if not isinstance(key_record, dict):
        return True
    from users import get_user_by_api_key
    from role_permissions import has_permission

    user = get_user_by_api_key(key_record["id"])
    if user is None:
        return False
    return has_permission(user.get("role", ""), "system.admin")


def search_exclusions_for_key_record(key_record: Optional[Dict[str, Any]]) -> List[str]:
    """Resolve the searching identity from an API key record and return the
    document_ids that must be excluded from their search results.

    - key_record None (auth disabled / local single-user mode): no filtering.
    - Key linked to an admin user: no filtering.
    - Key linked to a regular user: hide other users' private docs.
    - Key not linked to any user: hide all private docs.

    Anything that is not a dict (e.g. an unresolved FastAPI ``Depends``
    sentinel when the endpoint is invoked directly in tests) is treated as
    no auth context.
    """
    if not isinstance(key_record, dict):
        return []
    from users import get_user_by_api_key
    from role_permissions import has_permission

    user = get_user_by_api_key(key_record["id"])
    if user is None:
        return get_hidden_document_ids(user_id=None, is_admin=False)
    is_admin = has_permission(user.get("role", ""), "system.admin")
    return get_hidden_document_ids(user_id=user["id"], is_admin=is_admin)


def filter_entries_by_hidden_source(
    entries: List[Dict[str, Any]],
    key_record: Optional[Dict[str, Any]],
    uri_key: str = "source_uri",
) -> List[Dict[str, Any]]:
    """Drop entries whose source path maps to a document hidden from the caller.

    Document ids derive from sha256(source_uri / display name)[:16], so
    auxiliary records keyed by path (locks, indexing runs) can be matched
    against the caller's hidden-document list. Best-effort: entries whose
    path doesn't map to any indexed document pass through.
    """
    hidden = search_exclusions_for_key_record(key_record)
    if not hidden:
        return list(entries)
    import hashlib

    hidden_set = set(hidden)
    return [
        entry for entry in entries
        if hashlib.sha256(str(entry.get(uri_key, "")).encode()).hexdigest()[:16] not in hidden_set
    ]


# ---------------------------------------------------------------------------
# Ownership management
# ---------------------------------------------------------------------------


def set_document_owner(document_id: str, owner_id: str) -> int:
    """Set the owner of all chunks for a document.

    Args:
        document_id: The document to update.
        owner_id: The user ID to set as owner.

    Returns:
        Number of chunks updated.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE document_chunks SET owner_id = %s WHERE document_id = %s",
                (owner_id, document_id),
            )
            conn.commit()
            return cursor.rowcount
    except Exception as e:
        # Re-raise: returning 0 here made a DB failure indistinguishable from
        # "document not found" (the API maps 0 to 404). Endpoints return 500.
        logger.error("Failed to set document owner: %s", e)
        raise


def set_document_visibility(document_id: str, visibility: str) -> int:
    """Set the visibility of all chunks for a document.

    Args:
        document_id: The document to update.
        visibility: 'shared' or 'private'.

    Returns:
        Number of chunks updated, or -1 if invalid visibility.
    """
    if visibility not in VALID_VISIBILITIES:
        logger.error("Invalid visibility: %s", visibility)
        return -1

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE document_chunks SET visibility = %s WHERE document_id = %s",
                (visibility, document_id),
            )
            conn.commit()
            return cursor.rowcount
    except Exception as e:
        # Re-raise: returning 0 here made a DB failure indistinguishable from
        # "document not found" (the API maps 0 to 404). Endpoints return 500.
        logger.error("Failed to set document visibility: %s", e)
        raise


def set_document_owner_and_visibility(
    document_id: str, owner_id: str, visibility: str
) -> int:
    """Set both owner and visibility for a document in one operation.

    Returns:
        Number of chunks updated, or -1 if invalid visibility.
    """
    if visibility not in VALID_VISIBILITIES:
        logger.error("Invalid visibility: %s", visibility)
        return -1

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE document_chunks SET owner_id = %s, visibility = %s WHERE document_id = %s",
                (owner_id, visibility, document_id),
            )
            conn.commit()
            return cursor.rowcount
    except Exception as e:
        # Re-raise: returning 0 here made a DB failure indistinguishable from
        # "document not found" (the API maps 0 to 404). Endpoints return 500.
        logger.error("Failed to set document owner and visibility: %s", e)
        raise


def get_document_visibility(document_id: str) -> Optional[Dict[str, Any]]:
    """Get the visibility info for a document.

    Returns:
        Dict with owner_id, visibility, chunk_count, or None if not found.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT
                    (array_agg(owner_id ORDER BY indexed_at ASC))[1] as owner_id,
                    (array_agg(visibility ORDER BY indexed_at ASC))[1] as visibility,
                    COUNT(*) as chunk_count
                FROM document_chunks
                WHERE document_id = %s
                GROUP BY document_id
                """,
                (document_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "document_id": document_id,
                "owner_id": row[0],
                "visibility": row[1],
                "chunk_count": row[2],
            }
    except Exception as e:
        logger.error("Failed to get document visibility: %s", e)
        return None


def get_source_uris(document_ids: List[str]) -> Dict[str, str]:
    """Map document ids to their paths, for the activity log.

    Best-effort: an activity entry without the path is better than none.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT DISTINCT ON (document_id) document_id, source_uri "
                "FROM document_chunks WHERE document_id = ANY(%s) ORDER BY document_id",
                (list(document_ids),),
            )
            return dict(cursor.fetchall())
    except Exception as e:
        logger.warning("Could not look up document paths for the activity log: %s", e)
        return {}


def list_user_documents(
    user_id: str,
    visibility: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """List documents owned by a specific user.

    Args:
        user_id: Owner user ID.
        visibility: Optional filter ('shared' or 'private').
        limit: Max results.
        offset: Pagination offset.

    Returns:
        List of document dicts.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()

            where = "WHERE owner_id = %s"
            params: list = [user_id]

            if visibility and visibility in VALID_VISIBILITIES:
                where += " AND visibility = %s"
                params.append(visibility)

            params.extend([limit, offset])

            cursor.execute(
                f"""
                SELECT
                    document_id,
                    source_uri,
                    COUNT(*) as chunk_count,
                    MIN(indexed_at) as indexed_at,
                    MAX(updated_at) as last_updated,
                    (array_agg(visibility ORDER BY indexed_at ASC))[1] as visibility
                FROM document_chunks
                {where}
                GROUP BY document_id, source_uri
                ORDER BY MAX(updated_at) DESC
                LIMIT %s OFFSET %s
                """,
                params,
            )
            rows = cursor.fetchall()
            return [
                {
                    "document_id": r[0],
                    "source_uri": r[1],
                    "chunk_count": r[2],
                    "indexed_at": r[3].isoformat() if r[3] and hasattr(r[3], "isoformat") else r[3],
                    "last_updated": r[4].isoformat() if r[4] and hasattr(r[4], "isoformat") else r[4],
                    "visibility": r[5],
                }
                for r in rows
            ]
    except Exception as e:
        logger.error("Failed to list user documents: %s", e)
        return []


def bulk_set_visibility(document_ids: List[str], visibility: str) -> int:
    """Set visibility for multiple documents at once.

    Returns:
        Total number of chunks updated, or -1 if invalid visibility.
    """
    if visibility not in VALID_VISIBILITIES:
        return -1
    if not document_ids:
        return 0

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE document_chunks SET visibility = %s WHERE document_id = ANY(%s)",
                (visibility, document_ids),
            )
            conn.commit()
            return cursor.rowcount
    except Exception as e:
        # Re-raise: returning 0 here made a DB failure indistinguishable from
        # "document not found" (the API maps 0 to 404). Endpoints return 500.
        logger.error("Failed to bulk set visibility: %s", e)
        raise


def transfer_ownership(document_id: str, new_owner_id: str) -> int:
    """Transfer document ownership to a different user.

    Returns:
        Number of chunks updated.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE document_chunks SET owner_id = %s WHERE document_id = %s",
                (new_owner_id, document_id),
            )
            conn.commit()
            return cursor.rowcount
    except Exception as e:
        logger.error("Failed to transfer ownership: %s", e)
        return 0
