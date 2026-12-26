"""
Document Tree module (#7).

Builds a hierarchical folder tree from document source_uri paths.
Supports lazy loading (one level at a time) and aggregated counts
per folder for the Hierarchical Document Browser.
"""

import logging
import posixpath
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple, Union

from path_utils import folder_prefix_like_pattern, normalize_path, NORMALIZED_URI_SQL

logger = logging.getLogger(__name__)


def _get_db_connection():
    """Get a pooled database connection as a context manager.

    Always use with ``with _get_db_connection() as conn:`` to ensure
    the connection is returned to the pool after use.
    """
    from database import get_db_manager
    return get_db_manager().get_connection()


def _normalize_path(path: str) -> str:
    """Normalize a path to forward slashes for consistent tree building.

    Delegates to :func:`path_utils.normalize_path` (single source of truth).
    Kept as a thin wrapper for backward compatibility with tests.
    """
    return normalize_path(path)


def _visibility_sql(visibility: Optional[Tuple[str, list]]) -> Tuple[str, list]:
    """Return ("AND <fragment>", params) for a visibility filter, or ("", [])."""
    if visibility and visibility[0]:
        return f"AND {visibility[0]}", list(visibility[1])
    return "", []


# A private document without an owner is visible like a shared one.
_IS_PRIVATE_SQL = "BOOL_OR(visibility = 'private' AND owner_id IS NOT NULL)"


def _private_document_ids() -> set:
    """Ids of private documents (LanceDB doesn't store the visibility).

    Only for the marker in the tree, so a failure must not leave the tree empty.
    """
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT DISTINCT document_id FROM document_chunks "
                "WHERE visibility = 'private' AND owner_id IS NOT NULL"
            )
            return {row[0] for row in cur.fetchall()}
    except Exception as e:
        logger.warning("Could not look up which documents are private: %s", e)
        return set()


# The ids, or a function that picks them from the given ids. The function is called
# after the documents were read, so that one made private or deleted meanwhile
# doesn't get through.
HiddenIds = Union[None, List[str], Callable[[Set[str]], Iterable[str]]]


def _filter_hidden_docs(
    docs: List[Dict[str, Any]],
    hidden_document_ids: HiddenIds,
) -> List[Dict[str, Any]]:
    """Drop LanceDB-sourced docs the caller must not see (private, other owner)."""
    if callable(hidden_document_ids):
        hidden_document_ids = hidden_document_ids({doc["document_id"] for doc in docs})
    if not hidden_document_ids:
        return docs
    hidden = set(hidden_document_ids)
    return [doc for doc in docs if doc.get("document_id") not in hidden]


def get_tree_children(
    parent_path: str = "",
    limit: int = 200,
    offset: int = 0,
    source: str = "postgres",
    visibility: Optional[Tuple[str, list]] = None,
    hidden_document_ids: HiddenIds = None,
) -> Dict[str, Any]:
    """Get one level of the document tree under parent_path.

    Returns folders and files at the immediate next level.
    Each folder includes aggregated document count and latest indexed_at.
    Each file includes document_id, chunk_count, and indexed_at.

    Args:
        parent_path: The parent folder path (empty string for root).
                     Uses forward slashes, no trailing slash.
        limit: Max items to return.
        offset: Pagination offset.
        source: The database source ('postgres' or 'lancedb').
        visibility: Optional (sql_fragment, params) visibility filter for the
            Postgres source.
        hidden_document_ids: Document ids the caller must not see; used to
            filter the LanceDB source (which has no visibility columns).

    Returns:
        Dict with 'folders', 'files', 'total_folders', 'total_files'.
    """
    try:
        # Normalize parent
        parent = _normalize_path(parent_path).rstrip("/")

        if source == "lancedb":
            from services import get_lancedb_adapter
            from datetime import datetime

            adapter = get_lancedb_adapter()
            docs = _filter_hidden_docs(adapter.list_documents(prefix=parent), hidden_document_ids)

            
            private_ids = _private_document_ids()

            # Format rows: (norm_uri, document_id, chunk_count, indexed_at, last_updated, is_private)
            all_rows = []
            for doc in docs:
                norm_uri = _normalize_path(doc["source_uri"])
                
                # Parse datetime if present
                indexed_at = None
                if doc.get("indexed_at"):
                    try:
                        indexed_at = datetime.fromisoformat(doc["indexed_at"])
                    except Exception:
                        pass
                
                all_rows.append((
                    norm_uri, doc["document_id"], doc["chunk_count"], indexed_at, indexed_at,
                    doc["document_id"] in private_ids,
                ))
                
            # Filter in Python if parent is set
            rows = []
            for row in all_rows:
                norm_uri = row[0]
                if parent:
                    if norm_uri.startswith(parent + "/"):
                        rows.append(row)
                else:
                    rows.append(row)
        else:
            with _get_db_connection() as conn:
                cur = conn.cursor()
                if parent:
                    # Escaped so folder names containing %/_ match literally;
                    # the Python-side startswith() below stays the exact gate.
                    like_prefix = folder_prefix_like_pattern(parent) or "%"
                else:
                    like_prefix = "%"

                vis_sql, vis_params = _visibility_sql(visibility)

                # Get all distinct normalized source_uri paths under this parent
                cur.execute(
                    f"""
                    SELECT
                        {NORMALIZED_URI_SQL} AS norm_uri,
                        document_id,
                        COUNT(*) AS chunk_count,
                        MIN(indexed_at) AS indexed_at,
                        MAX(indexed_at) AS last_updated,
                        {_IS_PRIVATE_SQL} AS is_private
                    FROM document_chunks
                    WHERE {NORMALIZED_URI_SQL} LIKE %s {vis_sql}
                    GROUP BY norm_uri, document_id
                    ORDER BY norm_uri
                    """,
                    (like_prefix, *vis_params),
                )
                rows = cur.fetchall()

        # Build tree level
        folders: Dict[str, Dict[str, Any]] = {}
        files: List[Dict[str, Any]] = []

        parent_depth = len(parent.split("/")) if parent else 0

        for norm_uri, document_id, chunk_count, indexed_at, last_updated, is_private in rows:
            # Strip the parent prefix to get relative path
            if parent:
                if not norm_uri.startswith(parent + "/"):
                    continue
                relative = norm_uri[len(parent) + 1:]
            else:
                relative = norm_uri

            # Handle absolute Linux paths: /home/... → treat "/" as a root folder
            # so the first split component isn't an empty string.
            if not parent and relative.startswith("/"):
                relative = relative.lstrip("/")
                # Reconstruct with "/" prefix for folder_path below
                _linux_root = True
            else:
                _linux_root = False

            parts = relative.split("/")

            if len(parts) == 1:
                # Direct child file
                files.append({
                    "name": parts[0],
                    "path": norm_uri,
                    "type": "file",
                    "document_id": document_id,
                    "chunk_count": chunk_count,
                    "indexed_at": indexed_at.isoformat() if indexed_at else None,
                    "last_updated": last_updated.isoformat() if last_updated else None,
                    "private": bool(is_private),
                })
            else:
                # Child is inside a subfolder
                folder_name = parts[0]
                if _linux_root:
                    # Use "/" prefix so expanding this folder fetches the right children
                    folder_path = "/" + folder_name
                elif parent:
                    folder_path = parent + "/" + folder_name
                else:
                    folder_path = folder_name

                if folder_name not in folders:
                    folders[folder_name] = {
                        "name": folder_name,
                        "path": folder_path,
                        "type": "folder",
                        "document_count": 0,
                        "latest_indexed_at": None,
                    }

                folders[folder_name]["document_count"] += 1
                if indexed_at:
                    ts = indexed_at.isoformat()
                    prev = folders[folder_name]["latest_indexed_at"]
                    if prev is None or ts > prev:
                        folders[folder_name]["latest_indexed_at"] = ts

        # Sort folders alphabetically, files alphabetically
        sorted_folders = sorted(folders.values(), key=lambda f: f["name"].lower())
        sorted_files = sorted(files, key=lambda f: f["name"].lower())

        total_folders = len(sorted_folders)
        total_files = len(sorted_files)

        # Combine and paginate
        all_items = sorted_folders + sorted_files
        paginated = all_items[offset:offset + limit]

        return {
            "parent_path": parent,
            "children": paginated,
            "total_folders": total_folders,
            "total_files": total_files,
            "total": total_folders + total_files,
            "limit": limit,
            "offset": offset,
        }
    except Exception as e:
        logger.warning("Failed to get tree children for '%s': %s", parent_path, e)
        return {
            "parent_path": parent_path,
            "children": [],
            "total_folders": 0,
            "total_files": 0,
            "total": 0,
            "limit": limit,
            "offset": offset,
        }


def get_tree_stats(
    source: str = "postgres",
    visibility: Optional[Tuple[str, list]] = None,
    hidden_document_ids: HiddenIds = None,
) -> Dict[str, Any]:
    """Get overall tree statistics.

    Returns:
        Dict with total_documents, total_folders (top-level), total_chunks.
    """
    try:
        if source == "lancedb":
            from services import get_lancedb_adapter
            adapter = get_lancedb_adapter()
            docs = _filter_hidden_docs(adapter.list_documents(), hidden_document_ids)

            # Count distinct top-level folders/files
            top_levels = set()
            for doc in docs:
                norm_uri = _normalize_path(doc["source_uri"]).lstrip("/")
                parts = norm_uri.split("/")
                if parts:
                    top_levels.add(parts[0])
            top_level_count = len(top_levels)

            if hidden_document_ids:
                # Compute counts from the filtered listing so hidden documents
                # are not reflected in the caller's totals.
                total_documents = len(docs)
                total_chunks = sum(doc.get("chunk_count") or 0 for doc in docs)
            else:
                stats = adapter.get_statistics()
                total_documents = stats["total_documents"]
                total_chunks = stats["total_chunks"]

            return {
                "total_documents": total_documents,
                "total_chunks": total_chunks,
                "top_level_items": top_level_count,
            }
        else:
            vis_sql, vis_params = _visibility_sql(visibility)
            vis_where = f"WHERE TRUE {vis_sql}" if vis_sql else ""

            with _get_db_connection() as conn:
                cur = conn.cursor()

                cur.execute(
                    f"SELECT COUNT(DISTINCT document_id) FROM document_chunks {vis_where}",
                    tuple(vis_params) or None,
                )
                total_docs = cur.fetchone()[0]

                cur.execute(
                    f"SELECT COUNT(*) FROM document_chunks {vis_where}",
                    tuple(vis_params) or None,
                )
                total_chunks = cur.fetchone()[0]

                # Count distinct top-level folders
                cur.execute(f"""
                    SELECT COUNT(DISTINCT
                        SPLIT_PART(
                            {NORMALIZED_URI_SQL},
                            '/', 1
                        )
                    )
                    FROM document_chunks
                    {vis_where}
                """, tuple(vis_params) or None)
                top_level_count = cur.fetchone()[0]

                return {
                    "total_documents": total_docs,
                    "total_chunks": total_chunks,
                    "top_level_items": top_level_count,
                }
    except Exception as e:
        logger.warning("Failed to get tree stats: %s", e)
        return {
            "total_documents": 0,
            "total_chunks": 0,
            "top_level_items": 0,
        }


def search_tree(
    query: str,
    limit: int = 50,
    source: str = "postgres",
    visibility: Optional[Tuple[str, list]] = None,
    hidden_document_ids: HiddenIds = None,
) -> List[Dict[str, Any]]:
    """Search for documents matching a path pattern.

    Returns matching documents with their full paths.
    """
    try:
        if source == "lancedb":
            from services import get_lancedb_adapter
            from datetime import datetime
            adapter = get_lancedb_adapter()
            docs = _filter_hidden_docs(adapter.list_documents(), hidden_document_ids)
            
            pattern = _normalize_path(query).lower()
            results = []
            for doc in docs:
                norm_uri = _normalize_path(doc["source_uri"])
                if pattern in norm_uri.lower():
                    indexed_at = None
                    if doc.get("indexed_at"):
                        try:
                            indexed_at = datetime.fromisoformat(doc["indexed_at"])
                        except Exception:
                            pass
                    results.append({
                        "path": norm_uri,
                        "document_id": doc["document_id"],
                        "chunk_count": doc["chunk_count"],
                        "indexed_at": indexed_at.isoformat() if indexed_at else None,
                    })
            
            results.sort(key=lambda x: x["path"])
            return results[:limit]
        else:
            with _get_db_connection() as conn:
                cur = conn.cursor()

                vis_sql, vis_params = _visibility_sql(visibility)
                pattern = f"%{_normalize_path(query)}%"
                cur.execute(
                    f"""
                    SELECT
                        {NORMALIZED_URI_SQL} AS norm_uri,
                        document_id,
                        COUNT(*) AS chunk_count,
                        MIN(indexed_at) AS indexed_at
                    FROM document_chunks
                    WHERE {NORMALIZED_URI_SQL} ILIKE %s {vis_sql}
                    GROUP BY norm_uri, document_id
                    ORDER BY norm_uri
                    LIMIT %s
                    """,
                    (pattern, *vis_params, limit),
                )
                rows = cur.fetchall()

                return [
                    {
                        "path": norm_uri,
                        "document_id": doc_id,
                        "chunk_count": chunk_count,
                        "indexed_at": indexed_at.isoformat() if indexed_at else None,
                    }
                    for norm_uri, doc_id, chunk_count, indexed_at in rows
                ]
    except Exception as e:
        logger.warning("Failed to search tree for '%s': %s", query, e)
        return []
