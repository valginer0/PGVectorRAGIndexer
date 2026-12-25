"""
Users module for RBAC and enterprise auth (#16).

Manages user accounts with role-based access control.
Built-in roles: 'admin' (full access) and 'user' (index + search).
Custom roles (e.g. 'researcher', 'sre', 'support') are defined in
role_permissions.json — see role_permissions.py for details.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Built-in role constants (kept for backward compat)
ROLE_ADMIN = "admin"
ROLE_USER = "user"


def _get_valid_roles():
    """Get valid roles from role_permissions config (dynamic)."""
    try:
        from role_permissions import get_valid_roles
        return get_valid_roles()
    except Exception:
        # Fallback if role_permissions not available
        return {ROLE_ADMIN, ROLE_USER}


# Legacy constant — now delegates to config. Code that checks
# `role in VALID_ROLES` should use `_get_valid_roles()` instead.
VALID_ROLES = {ROLE_ADMIN, ROLE_USER}

# Valid auth providers
AUTH_PROVIDER_API_KEY = "api_key"
AUTH_PROVIDER_SAML = "saml"
VALID_AUTH_PROVIDERS = {AUTH_PROVIDER_API_KEY, AUTH_PROVIDER_SAML}

_COLUMNS = (
    "id", "email", "display_name", "role", "auth_provider",
    "api_key_id", "client_id", "created_at", "updated_at",
    "last_login_at", "is_active", "scim_user_name",
)


class LastAdminError(ValueError):
    """The change would leave no active admin.

    Without one, every API key gets admin rights, as during the first setup.
    """


def _get_db_connection():
    """Get a pooled database connection as a context manager.

    Always use with ``with _get_db_connection() as conn:`` to ensure
    the connection is returned to the pool after use.
    """
    from database import get_db_manager
    return get_db_manager().get_connection()


def _row_to_dict(row) -> Dict[str, Any]:
    """Convert a DB row tuple to a dict with ISO timestamps."""
    d = dict(zip(_COLUMNS, row))
    for ts_key in ("created_at", "updated_at", "last_login_at"):
        val = d.get(ts_key)
        if isinstance(val, datetime):
            d[ts_key] = val.isoformat()
    return d


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


def create_user(
    *,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    role: str = ROLE_USER,
    auth_provider: str = AUTH_PROVIDER_API_KEY,
    api_key_id: Optional[int] = None,
    client_id: Optional[str] = None,
    is_active: bool = True,
    scim_user_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Create a new user.

    Returns the created user dict, or None on failure.
    """
    if role not in _get_valid_roles():
        logger.error("Invalid role: %s", role)
        return None
    if auth_provider not in VALID_AUTH_PROVIDERS:
        logger.error("Invalid auth_provider: %s", auth_provider)
        return None

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            taken = _find_taken_name(cursor, [name for name in (email, scim_user_name) if name])
            if taken:
                logger.error("Failed to create user: %s is the name of another user", taken)
                return None
            cursor.execute(
                """
                INSERT INTO users (email, display_name, role, auth_provider, api_key_id, client_id, is_active, scim_user_name)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id, email, display_name, role, auth_provider,
                          api_key_id, client_id, created_at, updated_at,
                          last_login_at, is_active, scim_user_name
                """,
                (email, display_name, role, auth_provider, api_key_id, client_id, is_active, scim_user_name),
            )
            row = cursor.fetchone()
            conn.commit()
            return _row_to_dict(row) if row else None
    except Exception as e:
        logger.error("Failed to create user: %s", e)
        return None


def get_user(user_id: str) -> Optional[Dict[str, Any]]:
    """Get a user by ID."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM users WHERE id = %s",
                (user_id,),
            )
            row = cursor.fetchone()
            return _row_to_dict(row) if row else None
    except Exception as e:
        logger.error("Failed to get user %s: %s", user_id, e)
        return None


def get_user_by_email(email: str) -> Optional[Dict[str, Any]]:
    """Get a user by email address."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM users WHERE email = %s",
                (email,),
            )
            row = cursor.fetchone()
            return _row_to_dict(row) if row else None
    except Exception as e:
        logger.error("Failed to get user by email %s: %s", email, e)
        return None


def get_user_by_login_name(name: str) -> Optional[Dict[str, Any]]:
    """Get the user whose email address or SCIM userName this is.

    Upper and lower case are the same. _find_taken_name() keeps these names
    unique across all accounts.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM users WHERE lower(scim_user_name) = lower(%s) OR lower(email) = lower(%s) "
                "ORDER BY scim_user_name IS NULL, created_at LIMIT 1",
                (name, name),
            )
            row = cursor.fetchone()
            return _row_to_dict(row) if row else None
    except Exception as e:
        logger.error("Failed to get user by login name %s: %s", name, e)
        return None


def _find_taken_name(cursor: Any, names: List[str], user_id: Optional[str] = None) -> Optional[str]:
    """The first of the names that is the email or SCIM userName of another account.

    A sign-in may give either of them, so one name must never stand for two
    accounts. The lock lasts until the transaction ends, so that two requests
    can't take the same name at the same moment.
    """
    cursor.execute("SELECT pg_advisory_xact_lock(hashtext('users.login_names'))")
    for name in names:
        cursor.execute(
            "SELECT COUNT(*) FROM users WHERE (lower(email) = lower(%s) OR lower(scim_user_name) = lower(%s)) "
            "AND id IS DISTINCT FROM %s",
            (name, name, user_id),
        )
        if cursor.fetchone()[0]:
            return name
    return None


def get_user_by_api_key(api_key_id: int) -> Optional[Dict[str, Any]]:
    """Get a user linked to a specific API key."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM users WHERE api_key_id = %s AND is_active = true",
                (api_key_id,),
            )
            row = cursor.fetchone()
            return _row_to_dict(row) if row else None
    except Exception as e:
        logger.error("Failed to get user by api_key_id %s: %s", api_key_id, e)
        return None


def list_users(
    *,
    role: Optional[str] = None,
    active_only: bool = True,
) -> List[Dict[str, Any]]:
    """List users, optionally filtered by role and active status."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            conditions = []
            params: list = []
            if role:
                conditions.append("role = %s")
                params.append(role)
            if active_only:
                conditions.append("is_active = true")
            where = " AND ".join(conditions)
            sql = "SELECT * FROM users"
            if where:
                sql += f" WHERE {where}"
            sql += " ORDER BY created_at DESC"
            cursor.execute(sql, params)
            return [_row_to_dict(row) for row in cursor.fetchall()]
    except Exception as e:
        logger.error("Failed to list users: %s", e)
        return []


def update_user(
    user_id: str,
    *,
    email: Optional[str] = None,
    display_name: Optional[str] = None,
    role: Optional[str] = None,
    is_active: Optional[bool] = None,
    scim_user_name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Update a user's fields. Only non-None values are updated.

    Raises LastAdminError if no active admin would be left, and ValueError if
    another account has the new email or userName.
    """
    if is_active is not None and not isinstance(is_active, bool):
        raise ValueError("is_active must be true or false")
    sets = []
    params: list = []
    if email is not None:
        sets.append("email = %s")
        params.append(email)
    if display_name is not None:
        sets.append("display_name = %s")
        params.append(display_name)
    if role is not None:
        if role not in _get_valid_roles():
            logger.error("Invalid role: %s", role)
            return None
        sets.append("role = %s")
        params.append(role)
    if is_active is not None:
        sets.append("is_active = %s")
        params.append(is_active)
    if scim_user_name is not None:
        sets.append("scim_user_name = %s")
        params.append(scim_user_name)

    if not sets:
        return get_user(user_id)

    sets.append("updated_at = now()")
    params.append(user_id)

    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            may_remove_admin = is_active is False or role not in (None, ROLE_ADMIN)
            last_admin = may_remove_admin and _is_only_admin(cursor, user_id)
            new_names = _changed_names(cursor, user_id, [email, scim_user_name])
            taken = _find_taken_name(cursor, new_names, user_id) if new_names else None
            row = None
            if not last_admin and not taken:
                cursor.execute(
                    f"UPDATE users SET {', '.join(sets)} WHERE id = %s "
                    "RETURNING id, email, display_name, role, auth_provider, "
                    "api_key_id, client_id, created_at, updated_at, last_login_at, is_active, scim_user_name",
                    params,
                )
                row = cursor.fetchone()
                conn.commit()
    except Exception as e:
        logger.error("Failed to update user %s: %s", user_id, e)
        return None
    if last_admin:
        raise LastAdminError("This is the last active admin. Make another user an admin first.")
    if taken:
        raise ValueError(f"{taken} is the name of another user")
    return _row_to_dict(row) if row else None


def _changed_names(cursor: Any, user_id: str, names: List[Optional[str]]) -> List[str]:
    """Those names that the user doesn't have yet.

    Only these are checked. An account that shared a name before the check
    existed can still be changed, above all deactivated.
    """
    names = [name for name in names if name]
    if not names:
        return []
    cursor.execute("SELECT email, scim_user_name FROM users WHERE id = %s", (user_id,))
    present = {name.lower() for name in cursor.fetchone() or () if name}
    return [name for name in names if name.lower() not in present]


def _is_only_admin(cursor: Any, user_id: str) -> bool:
    """Whether this user is the only active admin.

    The rows stay locked until the transaction ends, so that two admins can't
    be removed at the same moment.
    """
    cursor.execute(
        "SELECT id FROM users WHERE role = %s AND is_active = true ORDER BY id FOR UPDATE",
        (ROLE_ADMIN,),
    )
    return [row[0] for row in cursor.fetchall()] == [user_id]


def delete_user(user_id: str) -> bool:
    """Delete a user (hard delete)."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()
            return cursor.rowcount > 0
    except Exception as e:
        logger.error("Failed to delete user %s: %s", user_id, e)
        return False


def deactivate_user(user_id: str) -> Optional[Dict[str, Any]]:
    """Soft-deactivate a user (set is_active = false)."""
    return update_user(user_id, is_active=False)


# ---------------------------------------------------------------------------
# Role checks
# ---------------------------------------------------------------------------


def is_admin(user_id: str) -> bool:
    """Check if a user has the admin role."""
    user = get_user(user_id)
    return user is not None and user.get("role") == ROLE_ADMIN


def record_login(user_id: str) -> None:
    """Update last_login_at for a user."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE users SET last_login_at = now(), updated_at = now() WHERE id = %s",
                (user_id,),
            )
            conn.commit()
    except Exception as e:
        logger.error("Failed to record login for user %s: %s", user_id, e)


def change_role(user_id: str, new_role: str) -> Optional[Dict[str, Any]]:
    """Change a user's role. Returns updated user or None."""
    return update_user(user_id, role=new_role)


def change_roles(new_roles: Dict[str, str]) -> None:
    """Change the roles of several users, or of none if that fails.

    Unknown users are skipped. Raises LastAdminError if no active admin would
    be left.
    """
    unknown = set(new_roles.values()) - set(_get_valid_roles())
    if unknown:
        raise ValueError(f"Invalid role: {', '.join(sorted(unknown))}")
    if not new_roles:
        return
    with _get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, role FROM users WHERE is_active = true AND (role = %s OR id = ANY(%s)) "
            "ORDER BY id FOR UPDATE",
            (ROLE_ADMIN, list(new_roles)),
        )
        active = dict(cursor.fetchall())
        had_admin = ROLE_ADMIN in active.values()
        last_admin = had_admin and ROLE_ADMIN not in {
            new_roles.get(user_id, role) for user_id, role in active.items()
        }
        if not last_admin:
            for user_id, role in sorted(new_roles.items()):
                cursor.execute(
                    "UPDATE users SET role = %s, updated_at = now() WHERE id = %s", (role, user_id)
                )
            conn.commit()
    if last_admin:
        raise LastAdminError("This would leave no active admin. Make another user an admin first.")


def count_admins() -> int:
    """Count the number of active admin users."""
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM users WHERE role = %s AND is_active = true",
                (ROLE_ADMIN,),
            )
            row = cursor.fetchone()
            return row[0] if row else 0
    except Exception as e:
        logger.error("Failed to count admins: %s", e)
        return 0


def count_active_users() -> int:
    """Count the number of active (named) users for seat-limit enforcement.

    Returns the number of rows in the ``users`` table with ``is_active = true``.
    Unauthenticated desktop clients are not counted — only provisioned identities.
    """
    try:
        with _get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users WHERE is_active = true")
            row = cursor.fetchone()
            return row[0] if row else 0
    except Exception as e:
        logger.error("Failed to count active users: %s", e)
        return 0
