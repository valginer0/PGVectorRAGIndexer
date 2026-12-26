"""
Tests for #16 Enterprise Foundations Phase 3 — SCIM 2.0 Provisioning.

Tests cover:
- Configuration and availability
- Bearer token validation
- User ↔ SCIM schema mapping
- SCIM filter parser
- SCIM PATCH operation processor
- SCIM error builder
- Discovery endpoints (ServiceProviderConfig, Schemas, ResourceTypes)
- SCIM CRUD endpoint registration
"""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PROJECT_ROOT = Path(__file__).parent.parent


# ===========================================================================
# Test: Configuration
# ===========================================================================


class TestScimConfig:
    def test_scim_disabled_by_default(self):
        from scim import SCIM_ENABLED
        if os.environ.get("SCIM_ENABLED", "").lower() not in ("true", "1", "yes"):
            assert SCIM_ENABLED is False

    def test_is_scim_available_requires_both(self):
        from scim import is_scim_available, SCIM_ENABLED, SCIM_BEARER_TOKEN
        result = is_scim_available()
        assert result == (SCIM_ENABLED and bool(SCIM_BEARER_TOKEN))

    def test_default_role(self):
        from scim import SCIM_DEFAULT_ROLE
        if "SCIM_DEFAULT_ROLE" not in os.environ:
            assert SCIM_DEFAULT_ROLE == "user"


# ===========================================================================
# Test: Bearer token validation
# ===========================================================================


class TestBearerTokenValidation:
    def test_valid_token(self):
        from scim import validate_bearer_token, SCIM_BEARER_TOKEN
        if SCIM_BEARER_TOKEN:
            assert validate_bearer_token(f"Bearer {SCIM_BEARER_TOKEN}") is True

    def test_missing_header(self):
        from scim import validate_bearer_token
        assert validate_bearer_token(None) is False
        assert validate_bearer_token("") is False

    def test_wrong_scheme(self):
        from scim import validate_bearer_token
        assert validate_bearer_token("Basic abc123") is False

    def test_wrong_token(self):
        from scim import validate_bearer_token
        assert validate_bearer_token("Bearer wrong_token_value_xyz") is False

    def test_no_space(self):
        from scim import validate_bearer_token
        assert validate_bearer_token("Bearertoken") is False


# ===========================================================================
# Test: User → SCIM mapping
# ===========================================================================


class TestUserToScim:
    def test_basic_mapping(self):
        from scim import user_to_scim, SCIM_SCHEMA_USER, CUSTOM_SCHEMA_ROLE
        user = {
            "id": "u1",
            "email": "alice@example.com",
            "display_name": "Alice Smith",
            "role": "admin",
            "is_active": True,
            "created_at": "2026-01-01T00:00:00+00:00",
            "updated_at": "2026-01-02T00:00:00+00:00",
        }
        scim = user_to_scim(user)
        assert scim["id"] == "u1"
        assert scim["userName"] == "alice@example.com"
        assert scim["displayName"] == "Alice Smith"
        assert scim["active"] is True
        assert SCIM_SCHEMA_USER in scim["schemas"]
        assert CUSTOM_SCHEMA_ROLE in scim["schemas"]
        assert scim[CUSTOM_SCHEMA_ROLE]["role"] == "admin"
        assert len(scim["emails"]) == 1
        assert scim["emails"][0]["value"] == "alice@example.com"
        assert scim["emails"][0]["primary"] is True

    def test_no_email(self):
        from scim import user_to_scim
        user = {"id": "u2", "email": None, "display_name": None, "role": "user",
                "is_active": True, "created_at": "", "updated_at": ""}
        scim = user_to_scim(user)
        assert scim["emails"] == []
        assert scim["userName"] == ""

    def test_location_with_base_url(self):
        from scim import user_to_scim
        user = {"id": "u3", "email": "bob@example.com", "display_name": "Bob",
                "role": "user", "is_active": True, "created_at": "", "updated_at": ""}
        scim = user_to_scim(user, base_url="https://app.example.com")
        assert scim["meta"]["location"] == "https://app.example.com/scim/v2/Users/u3"

    def test_no_location_without_base_url(self):
        from scim import user_to_scim
        user = {"id": "u4", "email": "c@d.com", "display_name": "", "role": "user",
                "is_active": True, "created_at": "", "updated_at": ""}
        scim = user_to_scim(user)
        assert "location" not in scim["meta"]


# ===========================================================================
# Test: SCIM → User mapping
# ===========================================================================


class TestScimToUserParams:
    def test_username_maps_to_email(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({"userName": "alice@example.com"})
        assert params["email"] == "alice@example.com"

    def test_display_name(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({"displayName": "Alice Smith"})
        assert params["display_name"] == "Alice Smith"

    def test_emails_primary(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({
            "userName": "old@example.com",
            "emails": [
                {"value": "primary@example.com", "primary": True, "type": "work"},
                {"value": "secondary@example.com", "type": "home"},
            ],
        })
        # emails[0].primary takes precedence over userName
        assert params["email"] == "primary@example.com"

    def test_emails_first_fallback(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({
            "emails": [{"value": "first@example.com", "type": "work"}],
        })
        assert params["email"] == "first@example.com"

    def test_active_mapping(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({"active": False})
        assert params["is_active"] is False

    def test_custom_role_extension(self):
        from scim import scim_to_user_params, CUSTOM_SCHEMA_ROLE
        params = scim_to_user_params({CUSTOM_SCHEMA_ROLE: {"role": "admin"}})
        assert params["role"] == "admin"

    def test_name_formatted(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({"name": {"formatted": "Dr. Alice Smith"}})
        assert params["display_name"] == "Dr. Alice Smith"

    def test_name_given_family(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({"name": {"givenName": "Alice", "familyName": "Smith"}})
        assert params["display_name"] == "Alice Smith"

    def test_empty_input(self):
        from scim import scim_to_user_params
        params = scim_to_user_params({})
        assert params == {}


# ===========================================================================
# Test: SCIM error builder
# ===========================================================================


class TestScimError:
    def test_basic_error(self):
        from scim import scim_error, SCIM_SCHEMA_ERROR
        err = scim_error(404, "Not found")
        assert err["status"] == "404"
        assert err["detail"] == "Not found"
        assert SCIM_SCHEMA_ERROR in err["schemas"]
        assert "scimType" not in err

    def test_error_with_type(self):
        from scim import scim_error
        err = scim_error(409, "Duplicate", "uniqueness")
        assert err["scimType"] == "uniqueness"


# ===========================================================================
# Test: SCIM filter parser
# ===========================================================================


class TestScimFilterParser:
    def test_simple_eq(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('userName eq "alice@example.com"')
        assert result is not None
        sql, params = result
        assert "lower(COALESCE(scim_user_name, email)) = lower(%s)" in sql
        assert "alice@example.com" in params

    def test_display_name_eq(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('displayName eq "Alice"')
        assert result is not None
        sql, params = result
        assert "display_name = %s" in sql

    def test_contains(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('userName co "example"')
        assert result is not None
        sql, params = result
        assert "ILIKE" in sql
        assert "%example%" in params

    def test_starts_with(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('userName sw "alice"')
        assert result is not None
        sql, params = result
        assert "ILIKE" in sql
        assert "alice%" in params

    def test_ends_with(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('userName ew "example.com"')
        assert result is not None
        sql, params = result
        assert "%example.com" in params

    def test_and_filter(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('userName eq "alice@example.com" and active eq "true"')
        assert result is not None
        sql, params = result
        assert "AND" in sql
        assert len(params) == 2

    def test_active_boolean_conversion(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('active eq "true"')
        assert result is not None
        sql, params = result
        assert params[0] is True

    def test_emails_value(self):
        from scim import parse_scim_filter
        result = parse_scim_filter('emails.value eq "test@example.com"')
        assert result is not None
        sql, params = result
        assert "email = %s" in sql

    def test_empty_filter(self):
        from scim import parse_scim_filter
        assert parse_scim_filter("") is None
        assert parse_scim_filter(None) is None

    def test_unknown_attribute(self):
        from scim import parse_scim_filter
        assert parse_scim_filter('unknownAttr eq "value"') is None


# ===========================================================================
# Test: SCIM list/query DB access
# ===========================================================================


class TestScimListUsers:
    def test_list_users_uses_db_connection_context_manager(self):
        from scim import list_scim_users

        class ConnContext:
            entered = False
            exited = False

            def __init__(self, conn):
                self._conn = conn

            def __enter__(self):
                self.entered = True
                return self._conn

            def __exit__(self, exc_type, exc, tb):
                self.exited = True
                return False

        cursor = MagicMock()
        cursor.fetchone.return_value = (1,)
        cursor.fetchall.return_value = [
            (
                "u1", "alice@example.com", "Alice", "user", "api_key",
                None, None, "2026-01-01", "2026-01-02", None, True,
            )
        ]
        conn = MagicMock()
        conn.cursor.return_value = cursor
        ctx = ConnContext(conn)

        with patch("users._get_db_connection", return_value=ctx):
            result = list_scim_users(start_index=1, count=10, base_url="https://app.example.com")

        assert ctx.entered is True
        assert ctx.exited is True
        assert result["totalResults"] == 1
        assert result["Resources"][0]["id"] == "u1"


# ===========================================================================
# Test: SCIM PATCH operations
# ===========================================================================


class TestScimPatchOperations:
    @patch("users.get_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "A", "role": "user", "is_active": True})
    @patch("users.update_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "New Name", "role": "user", "is_active": True})
    def test_replace_display_name(self, mock_update, mock_get):
        from scim import apply_patch_operations
        result = apply_patch_operations("u1", [
            {"op": "replace", "path": "displayName", "value": "New Name"}
        ])
        assert result is not None
        mock_update.assert_called_once()
        call_kwargs = mock_update.call_args
        assert call_kwargs[1].get("display_name") == "New Name" or \
               (len(call_kwargs[0]) > 1 and "display_name" in str(call_kwargs))

    @patch("users.get_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "A", "role": "user", "is_active": True})
    @patch("users.update_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "A", "role": "user", "is_active": False})
    def test_replace_active(self, mock_update, mock_get):
        from scim import apply_patch_operations
        result = apply_patch_operations("u1", [
            {"op": "replace", "path": "active", "value": False}
        ])
        assert result is not None

    @patch("users.get_user", return_value=None)
    def test_patch_nonexistent_user(self, mock_get):
        from scim import apply_patch_operations
        result = apply_patch_operations("nonexistent", [
            {"op": "replace", "path": "active", "value": False}
        ])
        assert result is None

    @patch("users.get_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "A", "role": "user", "is_active": True})
    def test_empty_operations_returns_current(self, mock_get):
        from scim import apply_patch_operations
        result = apply_patch_operations("u1", [])
        assert result is not None
        assert result["id"] == "u1"

    @patch("users.get_user", return_value={"id": "u1", "email": "a@b.com", "display_name": "A", "role": "user", "is_active": True})
    @patch("users.update_user", return_value={"id": "u1", "email": "new@b.com", "display_name": "A", "role": "user", "is_active": True})
    def test_replace_no_path_with_dict(self, mock_update, mock_get):
        from scim import apply_patch_operations
        result = apply_patch_operations("u1", [
            {"op": "replace", "value": {"userName": "new@b.com"}}
        ])
        assert result is not None


# ===========================================================================
# Test: Discovery endpoints (static)
# ===========================================================================


class TestScimDiscovery:
    def test_service_provider_config(self):
        from scim import get_service_provider_config, SCIM_SCHEMA_SP_CONFIG
        config = get_service_provider_config()
        assert SCIM_SCHEMA_SP_CONFIG in config["schemas"]
        assert config["patch"]["supported"] is True
        assert config["filter"]["supported"] is True
        assert config["bulk"]["supported"] is False

    def test_resource_types(self):
        from scim import get_resource_types
        types = get_resource_types()
        assert len(types) == 2
        names = {t["name"] for t in types}
        assert "User" in names
        assert "Group" in names

    def test_schemas(self):
        from scim import get_schemas, SCIM_SCHEMA_USER, CUSTOM_SCHEMA_ROLE, SCIM_SCHEMA_GROUP, CUSTOM_SCHEMA_GROUP_ROLE
        schemas = get_schemas()
        assert len(schemas) == 4
        ids = [s["id"] for s in schemas]
        assert SCIM_SCHEMA_USER in ids
        assert CUSTOM_SCHEMA_ROLE in ids
        assert SCIM_SCHEMA_GROUP in ids
        assert CUSTOM_SCHEMA_GROUP_ROLE in ids

    def test_user_schema_attributes(self):
        from scim import get_schemas, SCIM_SCHEMA_USER
        schemas = get_schemas()
        user_schema = next(s for s in schemas if s["id"] == SCIM_SCHEMA_USER)
        attr_names = [a["name"] for a in user_schema["attributes"]]
        assert "userName" in attr_names
        assert "displayName" in attr_names
        assert "emails" in attr_names
        assert "active" in attr_names


# ===========================================================================
# Test: SCIM constants
# ===========================================================================


class TestScimConstants:
    def test_schema_uris(self):
        from scim import (
            SCIM_SCHEMA_USER, SCIM_SCHEMA_LIST, SCIM_SCHEMA_ERROR,
            SCIM_SCHEMA_PATCH, SCIM_SCHEMA_SP_CONFIG, CUSTOM_SCHEMA_ROLE,
        )
        assert "urn:ietf:params:scim" in SCIM_SCHEMA_USER
        assert "ListResponse" in SCIM_SCHEMA_LIST
        assert "Error" in SCIM_SCHEMA_ERROR
        assert "PatchOp" in SCIM_SCHEMA_PATCH
        assert "ServiceProviderConfig" in SCIM_SCHEMA_SP_CONFIG
        assert "pgvector" in CUSTOM_SCHEMA_ROLE


# ===========================================================================
# Test: API endpoint registration
# ===========================================================================


class TestScimEndpoints:
    @pytest.fixture(autouse=True)
    def _setup(self):
        from api import app
        self.routes = {r.path for r in app.routes if hasattr(r, "path")}

    def test_service_provider_config_endpoint(self):
        assert "/scim/v2/ServiceProviderConfig" in self.routes

    def test_schemas_endpoint(self):
        assert "/scim/v2/Schemas" in self.routes

    def test_resource_types_endpoint(self):
        assert "/scim/v2/ResourceTypes" in self.routes

    def test_list_users_endpoint(self):
        assert "/scim/v2/Users" in self.routes

    def test_get_user_endpoint(self):
        assert "/scim/v2/Users/{user_id}" in self.routes

    def test_create_user_endpoint(self):
        # POST /scim/v2/Users — same path as GET list
        assert "/scim/v2/Users" in self.routes

    def test_delete_user_endpoint(self):
        # DELETE /scim/v2/Users/{user_id} — same path as GET
        assert "/scim/v2/Users/{user_id}" in self.routes

    def test_list_groups_endpoint(self):
        assert "/scim/v2/Groups" in self.routes

    def test_get_group_endpoint(self):
        assert "/scim/v2/Groups/{group_id}" in self.routes

    def test_create_group_endpoint(self):
        # POST /scim/v2/Groups — same path as GET list
        assert "/scim/v2/Groups" in self.routes

    def test_delete_group_endpoint(self):
        # DELETE /scim/v2/Groups/{group_id} — same path as GET
        assert "/scim/v2/Groups/{group_id}" in self.routes


class TestScimEditionGate:
    """SCIM provisions users, so it must require the same edition as user management.

    ``identity_api`` guards every user endpoint with ``require_team_edition``.
    SCIM reached the same capability with no edition check, which both
    under-collected and contradicted the website's "Single user" line on the
    Community tier.
    """

    def _auth_status(self, is_team):
        from fastapi import HTTPException
        from routers.scim_api import _scim_auth

        request = MagicMock()
        request.headers = {"Authorization": "Bearer test_token"}

        with patch("scim.is_scim_available", return_value=True), \
             patch("scim.validate_bearer_token", return_value=True), \
             patch("license.get_current_license") as mock_lic:
            mock_lic.return_value.is_team = is_team
            try:
                _scim_auth(request)
                return None
            except HTTPException as e:
                return e.status_code

    def test_community_edition_is_refused(self):
        assert self._auth_status(is_team=False) == 403

    def test_team_edition_is_allowed(self):
        assert self._auth_status(is_team=True) is None


# ---------------------------------------------------------------------------
# Creating and deactivating users with a real database
# ---------------------------------------------------------------------------


@pytest.mark.database
class TestScimUserLifecycle:
    """2.17.4 answered HTTP 500 when "active" was sent, as Okta and Entra do."""

    @pytest.fixture
    def client(self, db_manager, monkeypatch):
        from types import SimpleNamespace
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from routers.scim_api import scim_router

        monkeypatch.setattr("scim.SCIM_ENABLED", True)
        monkeypatch.setattr("scim.SCIM_BEARER_TOKEN", "test-token")
        monkeypatch.setattr("license.get_current_license", lambda: SimpleNamespace(is_team=True))
        app = FastAPI()
        app.include_router(scim_router, prefix="/scim/v2")
        yield TestClient(app, headers={"Authorization": "Bearer test-token"})
        with db_manager.get_cursor() as cursor:
            cursor.execute("DELETE FROM users WHERE email LIKE %s", ("%@scim.test",))

    @pytest.mark.parametrize("sent, stored", [
        (True, True), (False, False), ("True", True), ("False", False), (None, True),
    ])
    def test_create(self, client, sent, stored):
        body = {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "userName": "new@scim.test",
            "name": {"givenName": "New", "familyName": "Person"},
            "emails": [{"primary": True, "value": "new@scim.test", "type": "work"}],
        }
        if sent is not None:
            body["active"] = sent
        response = client.post("/scim/v2/Users", json=body)
        assert response.status_code == 201, response.text
        assert response.json()["active"] is stored
        user = client.get(f"/scim/v2/Users/{response.json()['id']}").json()
        assert user["active"] is stored and user["userName"] == "new@scim.test"

    def _patch(self, client, user_id, operation):
        return client.patch(f"/scim/v2/Users/{user_id}", json={
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": [operation],
        })

    @pytest.mark.parametrize("operation", [
        {"op": "Replace", "path": "active", "value": "False"},
        {"op": "replace", "value": {"active": False}},
    ])
    def test_deactivate(self, client, operation):
        """Entra sends "False" as a string, which used to keep the user active."""
        user_id = client.post(
            "/scim/v2/Users", json={"userName": "leaver@scim.test", "active": True}
        ).json()["id"]
        response = self._patch(client, user_id, operation)
        assert response.status_code == 200, response.text
        assert client.get(f"/scim/v2/Users/{user_id}").json()["active"] is False

    def test_a_value_that_is_not_a_boolean_is_refused(self, client):
        response = client.post(
            "/scim/v2/Users", json={"userName": "odd@scim.test", "active": "maybe"}
        )
        assert response.status_code == 400

    def test_user_name_that_differs_from_the_email(self, client):
        """In Entra, the sign-in name and the mail address can differ."""
        body = {
            "userName": "jd@corp.scim.test", "active": True,
            "emails": [{"value": "jane.doe@scim.test", "type": "work", "primary": True}],
        }
        created = client.post("/scim/v2/Users", json=body).json()
        assert created["userName"] == "jd@corp.scim.test"
        assert created["emails"][0]["value"] == "jane.doe@scim.test"

        found = client.get("/scim/v2/Users", params={"filter": 'userName eq "jd@corp.scim.test"'})
        assert [user["id"] for user in found.json()["Resources"]] == [created["id"]]
        assert client.post(
            "/scim/v2/Users", json={"userName": "JD@corp.scim.test"}
        ).status_code == 409

        patched = client.patch(f"/scim/v2/Users/{created['id']}", json={
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": [{"op": "Replace", "path": "userName", "value": "jane@corp.scim.test"}],
        }).json()
        assert patched["userName"] == "jane@corp.scim.test"
        assert patched["emails"][0]["value"] == "jane.doe@scim.test"

        from saml_auth import provision_or_get_user
        assert provision_or_get_user("jane@corp.scim.test")["id"] == created["id"]

    def test_the_last_admin_cannot_be_deactivated(self, client):
        """Without an active admin, every API key would get admin rights."""
        ids = [
            client.post("/scim/v2/Users", json={
                "userName": f"{name}@scim.test", "active": True,
                "urn:ietf:params:scim:schemas:extension:pgvector:2.0:User": {"role": "admin"},
            }).json()["id"]
            for name in ("one", "two")
        ]
        deactivate = {
            "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
            "Operations": [{"op": "Replace", "path": "active", "value": "False"}],
        }
        assert client.patch(f"/scim/v2/Users/{ids[0]}", json=deactivate).status_code == 200
        assert client.patch(f"/scim/v2/Users/{ids[1]}", json=deactivate).status_code == 400
        assert client.delete(f"/scim/v2/Users/{ids[1]}").status_code == 400

        import users
        with pytest.raises(users.LastAdminError):
            users.change_role(ids[1], "user")
        with pytest.raises(ValueError):
            users.update_user(ids[1], is_active="false")
        assert users.count_admins() == 1

    def test_a_refused_group_change_changes_nobody(self, client):
        import users
        admins = [users.create_user(email=f"{name}@scim.test", role="admin")["id"] for name in "ab"]
        with pytest.raises(users.LastAdminError):
            users.change_roles(dict.fromkeys(admins, "user"))
        assert users.count_admins() == 2
        users.change_roles({admins[0]: "user", "unknown": "user"})
        assert users.count_admins() == 1

    def test_an_existing_account_is_found_and_not_created_twice(self, client):
        import users
        existing = users.create_user(email="Alex@scim.test")
        found = client.get("/scim/v2/Users", params={"filter": 'userName eq "alex@scim.test"'})
        assert [user["id"] for user in found.json()["Resources"]] == [existing["id"]]
        assert client.post("/scim/v2/Users", json={
            "userName": "alex@scim.test", "emails": [{"value": "other@scim.test"}],
        }).status_code == 409
        second = client.post("/scim/v2/Users", json={"userName": "second@scim.test"}).json()
        assert client.put(f"/scim/v2/Users/{second['id']}", json={
            "userName": "ALEX@scim.test", "emails": [{"value": "other@scim.test"}],
        }).status_code == 400

    def test_one_name_never_stands_for_two_accounts(self, client, db_manager):
        """A SAML sign-in gives only a name: it must not open someone else's account."""
        import users
        from saml_auth import provision_or_get_user
        alice = client.post("/scim/v2/Users", json={
            "userName": "alice.upn@scim.test", "emails": [{"value": "alice@scim.test"}],
        }).json()["id"]
        bob = client.post("/scim/v2/Users", json={
            "userName": "bob.upn@scim.test", "emails": [{"value": "bob@scim.test"}],
        }).json()["id"]

        assert users.create_user(email="Alice.UPN@scim.test") is None
        assert client.post(
            "/scim/v2/Users", json={"emails": [{"value": "alice.upn@scim.test"}]}
        ).status_code == 409
        for change in ({"email": "alice.upn@scim.test"}, {"scim_user_name": "ALICE@scim.test"}):
            with pytest.raises(ValueError, match="another user"):
                users.update_user(bob, **change)
        assert users.update_user(bob, email="robert@scim.test")["email"] == "robert@scim.test"
        for name in ("alice@scim.test", "alice.upn@scim.test", "Alice@SCIM.test"):
            assert provision_or_get_user(name)["id"] == alice

        # A name that was shared before the check existed doesn't block a deactivation.
        with db_manager.get_cursor() as cursor:
            cursor.execute("UPDATE users SET email = 'alice.upn@scim.test' WHERE id = %s", (bob,))
        assert users.update_user(bob, email="alice.upn@scim.test", is_active=False)["is_active"] is False

    def test_an_empty_group_role_is_refused_before_members_change(self, client):
        import users
        from scim import create_scim_group, delete_scim_group
        member = users.create_user(email="member@scim.test", role="admin")["id"]
        users.create_user(email="other-admin@scim.test", role="admin")
        group = create_scim_group("scim-test-empty", "admin")
        role = "urn:ietf:params:scim:schemas:extension:pgvector:2.0:Group:roleName"
        try:
            assert client.patch(f"/scim/v2/Groups/{group['id']}", json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                "Operations": [
                    {"op": "remove", "path": "members", "value": [{"value": member}]},
                    {"op": "replace", "path": role, "value": ""},
                ],
            }).status_code == 400
            assert users.get_user(member)["role"] == "admin"
        finally:
            delete_scim_group(group["id"])

    def test_a_refused_group_change_leaves_the_group_too(self, client):
        import users
        from scim import create_scim_group, delete_scim_group, get_scim_group
        admin = users.create_user(email="boss@scim.test", role="admin")
        group = create_scim_group("scim-test-admins", "admin")
        try:
            assert client.put(f"/scim/v2/Groups/{group['id']}", json={
                "displayName": "scim-test-renamed", "externalId": "new", "members": [],
            }).status_code == 400
            after = get_scim_group(group["id"])
            assert (after["display_name"], after["external_id"]) == ("scim-test-admins", None)
            assert users.get_user(admin["id"])["role"] == "admin"
        finally:
            delete_scim_group(group["id"])


def test_the_app_keeps_the_scim_error_format():
    """The error handler of the whole app used to replace it."""
    import asyncio
    import json
    from fastapi import HTTPException
    from api import http_exception_handler
    from scim import scim_error

    error = scim_error(409, "User exists", "uniqueness")
    response = asyncio.run(http_exception_handler(None, HTTPException(409, detail=error)))
    assert response.media_type == "application/scim+json"
    assert json.loads(response.body) == error
