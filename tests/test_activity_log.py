"""
Tests for Activity and Audit Log (#10).

Tests cover:
- Migration 008 file structure
- _row_to_dict conversion
- DB-resilient functions (log, query, count, action types, export, retention)
- CSV export format
- API endpoint registration
"""

import importlib.util
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ===========================================================================
# Test: Migration 008
# ===========================================================================


class TestMigration008:
    @pytest.fixture(autouse=True)
    def _load_migration(self):
        migration_path = Path(__file__).parent.parent / "alembic" / "versions" / "008_activity_log.py"
        spec = importlib.util.spec_from_file_location("migration_008", migration_path)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)

    def test_migration_file_exists(self):
        path = Path(__file__).parent.parent / "alembic" / "versions" / "008_activity_log.py"
        assert path.exists()

    def test_migration_has_correct_revision(self):
        assert self.mod.revision == "008"
        assert self.mod.down_revision == "007"

    def test_migration_has_upgrade_and_downgrade(self):
        assert callable(getattr(self.mod, "upgrade", None))
        assert callable(getattr(self.mod, "downgrade", None))


# ===========================================================================
# Test: _row_to_dict
# ===========================================================================


class TestRowToDict:
    def test_basic_conversion(self):
        from activity_log import _row_to_dict
        uid = uuid.uuid4()
        now = datetime(2026, 2, 10, 15, 0, 0, tzinfo=timezone.utc)
        row = (uid, now, "client-1", None, "index_start", {"file": "test.pdf"})
        d = _row_to_dict(row)
        assert d["id"] == str(uid)
        assert "2026-02-10" in d["ts"]
        assert d["client_id"] == "client-1"
        assert d["user_id"] is None
        assert d["action"] == "index_start"
        assert d["details"]["file"] == "test.pdf"

    def test_none_timestamp(self):
        from activity_log import _row_to_dict
        uid = uuid.uuid4()
        row = (uid, None, None, None, "search", {})
        d = _row_to_dict(row)
        assert d["ts"] is None


# ===========================================================================
# Test: DB-resilient functions
# ===========================================================================


class TestLogActivity:
    @patch("activity_log._get_db_connection", side_effect=Exception("DB down"))
    def test_returns_none_on_db_failure(self, _mock):
        from activity_log import log_activity
        assert log_activity("test_action") is None

    @patch("activity_log._get_db_connection")
    def test_fk_violation_retries_without_client_id(self, mock_conn):
        """When client_id is not registered, FK violation should retry with client_id=None."""
        from activity_log import log_activity

        mock_cur = MagicMock()
        mock_ctx = MagicMock()
        mock_ctx.__enter__ = MagicMock(return_value=mock_ctx)
        mock_ctx.__exit__ = MagicMock(return_value=False)
        mock_ctx.cursor.return_value = mock_cur

        call_count = 0

        def conn_side_effect():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                # First call: simulate FK violation
                mock_cur.execute.side_effect = Exception(
                    'insert or update on table "activity_log" violates foreign key '
                    'constraint "activity_log_client_id_fkey"'
                )
            else:
                # Retry: succeed
                mock_cur.execute.side_effect = None
            return mock_ctx

        mock_conn.side_effect = conn_side_effect

        result = log_activity("test_action", client_id="unregistered-id")
        assert result is not None  # Should succeed on retry

        # Verify retry was called with client_id=None (second param)
        retry_call_args = mock_cur.execute.call_args_list[-1]
        params = retry_call_args[0][1]
        assert params[1] is None  # client_id should be None on retry

    @patch("activity_log._get_db_connection")
    def test_fk_violation_without_client_id_does_not_retry(self, mock_conn):
        """FK violation without client_id should not attempt retry."""
        from activity_log import log_activity

        mock_ctx = MagicMock()
        mock_ctx.__enter__ = MagicMock(return_value=mock_ctx)
        mock_ctx.__exit__ = MagicMock(return_value=False)
        mock_cur = MagicMock()
        mock_cur.execute.side_effect = Exception(
            'violates foreign key constraint "activity_log_client_id_fkey"'
        )
        mock_ctx.cursor.return_value = mock_cur
        mock_conn.return_value = mock_ctx

        result = log_activity("test_action", client_id=None)
        assert result is None
        # Should only be called once (no retry when client_id is already None)
        assert mock_cur.execute.call_count == 1

    @patch("activity_log._get_db_connection")
    def test_non_fk_error_does_not_retry(self, mock_conn):
        """Non-FK errors should not trigger the retry path."""
        from activity_log import log_activity

        mock_ctx = MagicMock()
        mock_ctx.__enter__ = MagicMock(return_value=mock_ctx)
        mock_ctx.__exit__ = MagicMock(return_value=False)
        mock_cur = MagicMock()
        mock_cur.execute.side_effect = Exception("some other DB error")
        mock_ctx.cursor.return_value = mock_cur
        mock_conn.return_value = mock_ctx

        result = log_activity("test_action", client_id="some-client")
        assert result is None
        assert mock_cur.execute.call_count == 1


class TestGetRecent:
    @patch("activity_log._get_db_connection", side_effect=Exception("DB down"))
    def test_returns_empty_on_db_failure(self, _mock):
        from activity_log import get_recent
        assert get_recent() == []


class TestGetActivityCount:
    @patch("activity_log._get_db_connection", side_effect=Exception("DB down"))
    def test_returns_zero_on_db_failure(self, _mock):
        from activity_log import get_activity_count
        assert get_activity_count() == 0


class TestGetActionTypes:
    @patch("activity_log._get_db_connection", side_effect=Exception("DB down"))
    def test_returns_empty_on_db_failure(self, _mock):
        from activity_log import get_action_types
        assert get_action_types() == []


class TestApplyRetention:
    @patch("activity_log._get_db_connection", side_effect=Exception("DB down"))
    def test_returns_zero_on_db_failure(self, _mock):
        from activity_log import apply_retention
        assert apply_retention(90) == 0


# ===========================================================================
# Test: CSV export
# ===========================================================================


class TestExportCsv:
    @patch("activity_log.get_recent")
    def test_empty_export(self, mock_recent):
        mock_recent.return_value = []
        from activity_log import export_csv
        csv_data = export_csv()
        assert "id,ts,client_id,user_id,action,details" in csv_data

    @patch("activity_log.get_recent")
    def test_export_with_entries(self, mock_recent):
        mock_recent.return_value = [
            {
                "id": "abc-123",
                "ts": "2026-02-10T15:00:00+00:00",
                "client_id": "c1",
                "user_id": None,
                "action": "upload",
                "details": {"file": "test.pdf"},
            }
        ]
        from activity_log import export_csv
        csv_data = export_csv()
        assert "abc-123" in csv_data
        assert "upload" in csv_data
        assert "test.pdf" in csv_data


# ===========================================================================
# Test: API endpoint registration
# ===========================================================================


class TestActivityLogEndpoints:
    @pytest.fixture(autouse=True)
    def _load_app(self):
        from api import v1_router
        self.routes = {r.path for r in v1_router.routes}

    def test_get_activity_endpoint(self):
        assert "/activity" in self.routes

    def test_post_activity_endpoint(self):
        assert "/activity" in self.routes

    def test_actions_endpoint(self):
        assert "/activity/actions" in self.routes

    def test_export_endpoint(self):
        assert "/activity/export" in self.routes

    def test_retention_endpoint(self):
        assert "/activity/retention" in self.routes

    def test_version_endpoint_on_v1_router(self):
        """Verify /version is registered on v1_router (fixes /api/v1/version 404)."""
        assert "/version" in self.routes


# ---------------------------------------------------------------------------
# Who did it
# ---------------------------------------------------------------------------


@pytest.mark.database
class TestActivityNamesTheUser:
    """In 2.17.4 a visibility change was logged without the user or the file."""

    USERS = {"act-admin": "admin", "act-user": "user"}

    @pytest.fixture
    def api(self, db_manager):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from auth import require_admin, require_api_key, require_team_edition
        from auth import create_api_key_record
        from database import DocumentRepository
        from routers.identity_api import identity_router
        from routers.maintenance_api import maintenance_router
        from routers.visibility_api import visibility_router

        DocumentRepository(db_manager).insert_chunks([
            ("act-doc", 0, "text", "/hr/salaries.xlsx", [0.1] * 384, {}),
        ])
        keys = {}
        with db_manager.get_cursor() as cursor:
            for user_id, role in self.USERS.items():
                record = create_api_key_record(f"key of {user_id}")
                keys[user_id] = record
                cursor.execute(
                    "INSERT INTO users (id, email, role, api_key_id) VALUES (%s, %s, %s, %s)",
                    (user_id, f"{user_id}@test.local", role, record["id"]),
                )
            cursor.execute("UPDATE document_chunks SET owner_id = 'act-user'")

        app = FastAPI()
        for router in (identity_router, maintenance_router, visibility_router):
            app.include_router(router)
        app.dependency_overrides[require_team_edition] = lambda: None
        client = TestClient(app)

        def call(user_id, method, path, **kwargs):
            response = client.request(
                method, path, headers={"X-API-Key": keys[user_id]["key"]}, **kwargs
            )
            assert response.status_code < 300, response.text
            return response

        with patch("auth.is_auth_required", return_value=True):
            yield call

        with db_manager.get_cursor() as cursor:
            cursor.execute("DELETE FROM users WHERE email LIKE %s", ("%@test.local",))
            cursor.execute(
                "DELETE FROM api_keys WHERE id = ANY(%s)", ([k["id"] for k in keys.values()],)
            )
            cursor.execute("DELETE FROM activity_log")

    def _latest(self, api, reader="act-admin"):
        return api(reader, "GET", "/activity?limit=1").json()["entries"][0]

    def test_visibility_change(self, api):
        api("act-user", "PUT", "/documents/act-doc/visibility", json={"visibility": "private"})
        entry = self._latest(api)
        assert entry["action"] == "document.visibility_changed"
        assert entry["user_id"] == "act-user"
        assert entry["details"]["by"] == "act-user@test.local"
        assert entry["details"]["source_uri"] == "/hr/salaries.xlsx"
        assert entry["details"]["visibility"] == "private"

    def test_only_auditors_see_the_path(self, api):
        """Any key may read the log, and a path can give a private document away."""
        api("act-admin", "POST", "/documents/bulk-visibility",
            json={"document_ids": ["act-doc"], "visibility": "private"})
        assert self._latest(api)["details"]["source_uris"] == ["/hr/salaries.xlsx"]
        details = self._latest(api, reader="act-user")["details"]
        assert details["by"] == "act-admin@test.local"
        assert "source_uris" not in details
        assert "salaries" in api("act-admin", "GET", "/activity/export").text
        assert "salaries" not in api("act-user", "GET", "/activity/export").text

    def test_admin_actions(self, api):
        api("act-admin", "POST", "/documents/act-doc/transfer", json={"new_owner_id": "act-admin"})
        assert self._latest(api)["user_id"] == "act-admin"
        new = api("act-admin", "POST", "/users", json={"email": "new@test.local"}).json()
        assert self._latest(api)["user_id"] == "act-admin"
        api("act-admin", "PUT", f"/users/{new['id']}", json={"display_name": "New"})
        assert self._latest(api)["user_id"] == "act-admin"
        api("act-admin", "POST", f"/users/{new['id']}/role", json={"role": "admin"})
        assert self._latest(api)["user_id"] == "act-admin"
        api("act-admin", "DELETE", f"/users/{new['id']}")
        entry = self._latest(api)
        assert (entry["user_id"], entry["details"]["email"]) == ("act-admin", "new@test.local")

    def test_nobody_can_log_in_another_users_name(self, api):
        api("act-user", "POST", "/activity", json={
            "action": "document.visibility_changed", "user_id": "act-admin",
            "details": {"by": "act-admin@test.local", "note": 1},
        })
        entry = self._latest(api)
        assert entry["user_id"] == "act-user"
        assert entry["details"] == {"by": "act-user@test.local", "note": 1}

    def test_without_accounts_nobody_is_named(self):
        from activity_log import actor_fields
        assert actor_fields(None, {"a": 1}) == {"details": {"a": 1}}
