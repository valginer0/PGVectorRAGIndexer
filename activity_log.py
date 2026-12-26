"""
Activity and Audit Log module (#10).

Tracks who indexed what and when for trust and debugging.
Provides logging, querying, CSV export, and retention policy functions.
"""

import csv
import io
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def _get_db_connection():
    """Get a pooled database connection as a context manager.

    Always use with ``with _get_db_connection() as conn:`` to ensure
    the connection is returned to the pool after use.
    """
    from database import get_db_manager
    return get_db_manager().get_connection()


_COLUMNS = ("id", "ts", "client_id", "user_id", "action", "details",
            "executor_scope", "executor_id", "root_id", "run_id")


def _row_to_dict(row) -> Dict[str, Any]:
    """Convert a DB row tuple to a dict with ISO timestamps."""
    d = dict(zip(_COLUMNS, row))
    if d.get("id") is not None:
        d["id"] = str(d["id"])
    ts = d.get("ts")
    if isinstance(ts, datetime):
        d["ts"] = ts.isoformat()
    return d


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------


def log_activity(
    action: str,
    *,
    client_id: Optional[str] = None,
    user_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    executor_scope: Optional[str] = None,
    executor_id: Optional[str] = None,
    root_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> Optional[str]:
    """Record an activity log entry.

    Args:
        action: Action type (e.g. 'index_start', 'index_complete',
                'delete', 'upload', 'search', 'client_register').
        client_id: Optional client that performed the action.
        user_id: Optional user (for future multi-user #3).
        details: Optional extra details as a JSON-serializable dict.
        executor_scope: Optional 'client' or 'server' (#6b).
        executor_id: Optional executor identity (#6b).
        root_id: Optional watched folder root_id (#6b).
        run_id: Optional indexing run ID (#6b).

    Returns:
        The UUID of the log entry, or None on failure.
    """
    entry_id = str(uuid.uuid4())
    params = (entry_id, client_id, user_id, action, json.dumps(details or {}),
              executor_scope, executor_id, root_id, run_id)
    sql = """
        INSERT INTO activity_log
            (id, client_id, user_id, action, details,
             executor_scope, executor_id, root_id, run_id)
        VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)
    """
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(sql, params)
            conn.commit()
            return entry_id
    except Exception as e:
        err_str = str(e)
        # FK violation on client_id — the client was never registered.
        # Retry without client_id so the activity event is not lost.
        if "activity_log_client_id_fkey" in err_str and client_id is not None:
            logger.warning(
                "Activity log: client_id %s not registered, retrying without it",
                client_id[:8] if client_id else "?",
            )
            try:
                retry_params = (entry_id, None, user_id, action,
                                json.dumps(details or {}),
                                executor_scope, executor_id, root_id, run_id)
                with _get_db_connection() as conn:
                    cur = conn.cursor()
                    cur.execute(sql, retry_params)
                    conn.commit()
                    return entry_id
            except Exception as retry_e:
                logger.warning("Failed to log activity '%s' on retry: %s", action, retry_e)
                return None
        logger.warning("Failed to log activity '%s': %s", action, e)
        return None


def actor_fields(key_record: Any, details: Dict[str, Any]) -> Dict[str, Any]:
    """The user_id and details arguments that say who made an API request.

    The name is stored next to the id, so that the entry still says who it was
    after the account is deleted. Without accounts (local mode) there is nobody
    to name.
    """
    if not isinstance(key_record, dict):
        return {"details": details}
    user = None
    try:
        from users import get_user_by_api_key
        user = get_user_by_api_key(key_record["id"])
    except Exception as e:
        logger.warning("Activity log: could not look up the user of an API key: %s", e)
    if user:
        name = user.get("email") or user.get("display_name") or user["id"]
        return {"user_id": user["id"], "details": {"by": name, **details}}
    return {"details": {"by": f"API key '{key_record.get('name')}'", **details}}


# Details that only callers with the audit.view permission may read: a path can
# give away what a private document is about.
_AUDIT_ONLY_DETAILS = ("source_uri", "source_uris")


def redact_for_key_record(
    entries: List[Dict[str, Any]], key_record: Any
) -> List[Dict[str, Any]]:
    """Remove document paths unless the caller may view the audit log in full."""
    if not isinstance(key_record, dict):
        return entries
    from users import get_user_by_api_key
    from role_permissions import has_permission

    user = get_user_by_api_key(key_record["id"])
    if user and has_permission(user.get("role", ""), "audit.view"):
        return entries
    return [
        {**entry, "details": {
            key: value for key, value in entry["details"].items()
            if key not in _AUDIT_ONLY_DETAILS
        }} if isinstance(entry.get("details"), dict) else entry
        for entry in entries
    ]


# ---------------------------------------------------------------------------
# Querying
# ---------------------------------------------------------------------------


def get_recent(
    limit: int = 50,
    offset: int = 0,
    client_id: Optional[str] = None,
    action: Optional[str] = None,
    root_id: Optional[str] = None,
    run_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Query recent activity log entries.

    Args:
        limit: Max entries to return.
        offset: Pagination offset.
        client_id: Optional filter by client.
        action: Optional filter by action type.
        root_id: Optional filter by watched folder root_id.
        run_id: Optional filter by indexing run ID.

    Returns:
        List of activity dicts, newest first.
    """
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            sql = "SELECT {cols} FROM activity_log".format(cols=", ".join(_COLUMNS))
            conditions = []
            params: list = []
            if client_id:
                conditions.append("client_id = %s")
                params.append(client_id)
            if action:
                conditions.append("action = %s")
                params.append(action)
            if root_id:
                conditions.append("root_id = %s")
                params.append(root_id)
            if run_id:
                conditions.append("run_id = %s")
                params.append(run_id)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            sql += " ORDER BY ts DESC LIMIT %s OFFSET %s"
            params.extend([limit, offset])
            cur.execute(sql, params)
            rows = cur.fetchall()
            return [_row_to_dict(r) for r in rows]
    except Exception as e:
        logger.warning("Failed to query activity log: %s", e)
        return []


def get_activity_count(
    client_id: Optional[str] = None,
    action: Optional[str] = None,
) -> int:
    """Get total count of activity log entries (for pagination)."""
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            sql = "SELECT COUNT(*) FROM activity_log"
            conditions = []
            params: list = []
            if client_id:
                conditions.append("client_id = %s")
                params.append(client_id)
            if action:
                conditions.append("action = %s")
                params.append(action)
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)
            cur.execute(sql, params)
            count = cur.fetchone()[0]
            return count
    except Exception as e:
        logger.warning("Failed to count activity log: %s", e)
        return 0


def get_action_types() -> List[str]:
    """Get distinct action types in the log."""
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT DISTINCT action FROM activity_log ORDER BY action")
            types = [row[0] for row in cur.fetchall()]
            return types
    except Exception as e:
        logger.warning("Failed to get action types: %s", e)
        return []


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


def export_csv(
    client_id: Optional[str] = None,
    action: Optional[str] = None,
    limit: int = 10000,
    key_record: Any = None,
) -> str:
    """Export activity log entries as a CSV string.

    Args:
        key_record: The caller; see redact_for_key_record().

    Returns:
        CSV-formatted string.
    """
    entries = redact_for_key_record(
        get_recent(limit=limit, client_id=client_id, action=action), key_record
    )
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["id", "ts", "client_id", "user_id", "action", "details",
                    "executor_scope", "executor_id", "root_id", "run_id"],
    )
    writer.writeheader()
    for entry in entries:
        row = dict(entry)
        if isinstance(row.get("details"), dict):
            row["details"] = json.dumps(row["details"])
        writer.writerow(row)
    return output.getvalue()


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------


def apply_retention(days: int) -> int:
    """Delete activity log entries older than N days.

    Returns:
        Number of entries deleted.
    """
    try:
        with _get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "DELETE FROM activity_log WHERE ts < now() - interval '%s days'",
                (days,),
            )
            deleted = cur.rowcount
            conn.commit()
            logger.info("Retention: deleted %d activity log entries older than %d days", deleted, days)
            return deleted
    except Exception as e:
        logger.warning("Failed to apply retention: %s", e)
        return 0
