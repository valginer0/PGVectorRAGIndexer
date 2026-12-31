"""
System, Health, and Version information routes for PGVectorRAGIndexer.
"""

import asyncio
import logging
import os
import time
import sys
import jwt
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel


_START_TIME = time.time()

def _get_system_metrics() -> dict:
    """Collect non-blocking system metrics with safe fallbacks."""
    metrics = {
        "uptime_seconds": round(time.time() - _START_TIME, 2),
        "cpu_load_1m": None,
        "memory_rss_bytes": None
    }
    
    try:
        import psutil
        process = psutil.Process()
        metrics["memory_rss_bytes"] = process.memory_info().rss
        # Use os.getloadavg() for consistent 1-minute load average semantics
        if hasattr(os, "getloadavg"):
            metrics["cpu_load_1m"] = os.getloadavg()[0]
    except Exception:
        # Fallback to standard library
        try:
            if hasattr(os, "getloadavg"):
                metrics["cpu_load_1m"] = os.getloadavg()[0]
        except Exception:
            pass
            
        try:
            import resource
            # Note: ru_maxrss reports *peak* RSS (not current). This is a best-effort
            # fallback when psutil is unavailable. On Linux it is in KB, on macOS in bytes.
            mem = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform == "darwin":
                metrics["memory_rss_bytes"] = mem
            else:
                metrics["memory_rss_bytes"] = mem * 1024
        except Exception:
            pass
            
    return metrics

from version import __version__
from api_models import (
    API_VERSION, MIN_CLIENT_VERSION, MAX_CLIENT_VERSION,
    HealthResponse, StatsResponse, APIErrorResponse
)
from services import get_indexer, init_complete, init_error
from database import get_db_manager
from embeddings import get_embedding_service
from auth import require_api_key, require_admin
from license import get_current_license

logger = logging.getLogger(__name__)

# Router for unversioned app-level routes
system_app_router = APIRouter(tags=["General"])

# Router for versioned v1 routes
system_v1_router = APIRouter(tags=["General"])


@system_app_router.get("/api")
async def api_info():
    """API information endpoint."""
    license_info = get_current_license()
    info = {
        "name": "PGVectorRAGIndexer API",
        "version": __version__,
        "api_version": API_VERSION,
        "description": "Semantic document search using PostgreSQL and pgvector",
        "edition": license_info.edition.value,
        "docs": "/docs",
        "health": "/health",
    }
    # DEMO_MODE check would need to be passed in or imported
    if os.environ.get("DEMO_MODE", "").lower() in ("1", "true", "yes"):
        info["demo"] = True
    return info


@system_app_router.get("/api/version")
async def api_version():
    """Get detailed version and compatibility information."""
    info = {
        "server_version": __version__,
        "api_version": API_VERSION,
        "min_client_version": MIN_CLIENT_VERSION,
        "max_client_version": MAX_CLIENT_VERSION,
    }
    if os.environ.get("DEMO_MODE", "").lower() in ("1", "true", "yes"):
        info["demo"] = True
    return info


# Also serve at /api/v1/version so the desktop client (which uses api_base)
# can reach it without a 404.
@system_v1_router.get("/version")
async def api_version_v1():
    """Get version info (v1-prefixed alias)."""
    return await api_version()


@system_app_router.get("/license")
async def license_info():
    """Get current license information."""
    return get_current_license().to_dict()


@system_v1_router.post("/license/install", dependencies=[Depends(require_admin)])
async def install_server_license(request: Request):
    """Persist a backend license token so server-managed endpoints can use it.

    ``action`` field (optional, default ``"add"``):
    - ``"add"``     — append to the stack (deduplicates by kid)
    - ``"replace"`` — remove all existing keys and set only this one

    Admins only. This used to be limited to loopback callers, but the published
    server runs in Docker, where every request comes from the gateway address,
    so nobody could install a license this way.
    """
    from license import LicenseError, validate_license_key, resolve_verification_context, load_all_licenses, reset_license, set_current_license
    from server_settings_store import add_server_license_key, set_server_license_key, get_server_license_keys

    body = await request.json()
    license_key = (body.get("license_key") or "").strip() if isinstance(body, dict) else ""
    action = (body.get("action") or "add").strip().lower() if isinstance(body, dict) else "add"
    if not license_key:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="license_key is required")
    if action not in ("add", "replace"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="action must be 'add' or 'replace'")

    signing_secret, algorithms = resolve_verification_context()
    try:
        validate_license_key(license_key, signing_secret, algorithms)
    except LicenseError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    if action == "replace":
        set_server_license_key(license_key)
    else:
        add_server_license_key(license_key)

    # Reload aggregated license cache
    reset_license()
    new_agg = load_all_licenses()
    set_current_license(new_agg)

    # Immediately reflect new seat count in the overage middleware
    from license_overage import invalidate_overage_cache
    invalidate_overage_cache()

    active_keys = get_server_license_keys()
    return {
        "status": "stored",
        "action": action,
        "total_licensed_seats": new_agg.seats,
        "active_keys": len(active_keys),
    }


@system_v1_router.delete("/license/{kid}", dependencies=[Depends(require_admin)])
async def remove_server_license(kid: str):
    """Remove a stacked license key by its id. Admins only."""
    from license import reset_license, load_all_licenses, set_current_license
    from server_settings_store import remove_server_license_key

    removed = remove_server_license_key(kid)
    if not removed and kid in getattr(get_current_license(), "active_key_ids", []):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This key comes from the license.key file on the server. Delete that file and restart RagVault to remove it.",
        )
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No key with kid '{kid}' found")

    reset_license()
    new_agg = load_all_licenses()
    set_current_license(new_agg)

    # Immediately reflect seat reduction in the overage middleware
    from license_overage import invalidate_overage_cache
    invalidate_overage_cache()

    return {
        "status": "removed",
        "kid": kid,
        "total_licensed_seats": new_agg.seats,
        # The server also reads its license.key file; a key left there still counts.
        "still_active_from_file": kid in new_agg.active_key_ids,
    }


@system_v1_router.get("/license/usage", dependencies=[Depends(require_api_key)])
async def get_license_usage():
    """Return licensed seats, active named users, and overage count.

    ``overage = max(0, active_seats - licensed_seats)``.
    Community edition always returns ``overage: 0`` (no seat concept).
    """
    from license import get_current_license, Edition
    from users import count_active_users

    lic = get_current_license()
    licensed_seats: int = lic.seats if lic.is_team else 0
    active_seats: int = count_active_users() if lic.is_team else 0
    overage: int = max(0, active_seats - licensed_seats) if lic.is_team else 0

    return {
        "licensed_seats": licensed_seats,
        "active_seats": active_seats,
        "overage": overage,
        "edition": lic.edition.value,
    }


@system_v1_router.get("/license/keys", dependencies=[Depends(require_admin)])
async def get_server_license_keys_endpoint():
    """List all stacked license keys, decoded, with status."""
    from server_settings_store import get_server_license_keys, license_key_id
    from license import get_license_file_path, validate_license_key, resolve_verification_context, LicenseExpiredError, LicenseInvalidError, LicenseError

    keys = [(key, "server") for key in get_server_license_keys()]
    # The server also counts the key in its license.key file, so show that one.
    try:
        file_key = "".join(get_license_file_path().read_text(encoding="utf-8").split())
        if file_key and all(license_key_id(key) != license_key_id(file_key) for key, _ in keys):
            keys.append((file_key, "file"))
    except OSError:
        pass
    signing_secret, algorithms = resolve_verification_context()

    results = []
    for key_string, source in keys:
        try:
            # Decode payload without verification to get claims
            header = jwt.get_unverified_header(key_string)
            claims = jwt.decode(key_string, options={"verify_signature": False})

            # Run validation to determine status
            status_val = "active"
            try:
                validate_license_key(key_string, signing_secret, algorithms)
            except LicenseExpiredError:
                status_val = "expired"
            except (LicenseInvalidError, LicenseError, Exception):
                status_val = "invalid"

            # Reconstruct the expected response
            kid = header.get("kid") or claims.get("kid") or claims.get("jti", "unknown")
            results.append({
                "kid": kid,
                "edition": claims.get("edition", "community"),
                "org_name": claims.get("org", ""),
                "seats": claims.get("seats", 0),
                "expiry": claims.get("exp"),
                "status": status_val,
                "source": source,
            })
        except Exception as e:
            logger.warning(f"Failed to parse a stacked license key: {e}")
            results.append({
                "kid": "unknown",
                "status": "invalid"
            })

    return {"keys": results}


@system_v1_router.post("/license/reload", dependencies=[Depends(require_api_key)])
async def reload_license():
    """Force the server to reload the license from disk."""
    from license import reset_license, load_all_licenses, set_current_license
    reset_license()
    new_lic = load_all_licenses()
    set_current_license(new_lic)
    return {"status": "reloaded", "license": new_lic.to_dict()}


def _search_backend_from_config() -> str:
    """Which backend a default (source=None) search will use.

    Mirrors DocumentRetriever._should_use_lancedb's enabled check so clients
    (e.g. the desktop scope picker) can show the tree that search queries.
    """
    from config import get_config
    try:
        enabled = bool(getattr(get_config().retrieval, "lancedb_enabled", False))
    except Exception:
        enabled = False
    return "lancedb" if enabled else "postgres"


@system_app_router.get(
    "/health",
    response_model=HealthResponse,
    responses={
        500: {
            "model": APIErrorResponse,
            "description": "Service initialization failed",
            "content": {
                "application/json": {
                    "example": {
                        "error_code": "SYS_1004",
                        "message": "Initialization failed: Database connection refused",
                        "details": {"context": "startup"}
                    }
                }
            }
        },
        503: {"model": APIErrorResponse, "description": "Service unavailable"}
    }
)
async def health_check():
    """Check API and database health."""
    from services import init_complete, init_error, recovery_message # Re-import to ensure latest value
    
    if not init_complete:
        from errors import raise_api_error, ErrorCode
        if init_error:
            raise_api_error(
                ErrorCode.SERVICE_INITIALIZATION_FAILED, 
                message=f"Initialization failed: {init_error}"
            )
        return HealthResponse(
            status="initializing",
            timestamp=datetime.now(timezone.utc).isoformat(),
            database={"status": "initializing"},
            embedding_model={"status": "loading"},
            system=_get_system_metrics(),
            search_backend=_search_backend_from_config(),
        )
    try:
        db_manager = get_db_manager()
        db_health = await asyncio.to_thread(db_manager.health_check)
        
        embedding_service = get_embedding_service()
        model_info = embedding_service.get_model_info()

        # Derive the top-level status from the database rather than asserting
        # it. db_manager.health_check() REPORTS failure by returning
        # {"status": "unhealthy", ...}; it does not raise, so the except below
        # never fires for a broken database. Hardcoding "healthy" here meant a
        # database with no tables at all was announced as healthy — the exact
        # situation the first-run recovery bug produced, and the reason nobody
        # hitting it had any signal that something was wrong.
        db_status = (db_health or {}).get("status", "unknown")
        overall = "healthy" if db_status == "healthy" else "degraded"

        response = HealthResponse(
            status=overall,
            timestamp=datetime.now(timezone.utc).isoformat(),
            database=db_health,
            embedding_model=model_info,
            system=_get_system_metrics(),
            search_backend=_search_backend_from_config(),
        )
        if recovery_message:
            response.recovery_message = recovery_message
        return response
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Service unhealthy: {str(e)}"
        )


@system_app_router.get(
    "/ready",
    responses={
        200: {"description": "The service can serve requests"},
        503: {"description": "The service is alive but cannot serve requests yet"},
    },
)
async def readiness_check():
    """Readiness, as distinct from liveness.

    ``/health`` answers "is this process up?" and returns 200 whenever it can
    reply at all — which is what the desktop client wants, because it reads the
    body to tell the user *why* something is wrong.

    This endpoint answers "can it do its job?", and says so in the HTTP status
    so that Docker, Compose and any orchestrator can act on it. That signal did
    not exist before: a container whose database had been wiped, or whose model
    was still loading, reported healthy to everything that asked, and the
    person running it had no indication anything was wrong until a search
    failed.
    """
    from services import init_complete, init_error

    if not init_complete:
        reason = f"initialization failed: {init_error}" if init_error else "still initializing"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Not ready — {reason}",
        )

    try:
        db_manager = get_db_manager()
        db_health = await asyncio.to_thread(db_manager.health_check)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Not ready — database check failed: {e}",
        )

    db_status = (db_health or {}).get("status", "unknown")
    if db_status != "healthy":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Not ready — database is {db_status}: {(db_health or {}).get('error', 'no detail')}",
        )

    return {
        "status": "ready",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def _format_bytes(num_bytes: int) -> str:
    """Render a byte count as a short human-readable string (e.g. '12.3 MB')."""
    size = float(num_bytes or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


@system_v1_router.get("/stats", response_model=StatsResponse)
async def get_statistics(key_record: Optional[dict] = Depends(require_api_key)):
    """Get system statistics. Document/chunk counts cover visible documents only."""
    from document_visibility import visibility_clause_for_key_record
    try:
        idx = get_indexer()
        stats = idx.get_statistics(visibility=visibility_clause_for_key_record(key_record))
        db_stats = stats['database']

        return StatsResponse(
            total_documents=db_stats['total_documents'],
            total_chunks=db_stats['total_chunks'],
            avg_chunks_per_document=db_stats['avg_chunks_per_document'],
            # repository.get_statistics returns database_size_bytes; format it
            # for the string field (the old 'database_size' key never existed).
            database_size=_format_bytes(db_stats.get('database_size_bytes', 0)),
            embedding_model=stats['embedding_model']['model_name'],
            embedding_dimension=stats['embedding_model']['dimension']
        )
    except Exception as e:
        logger.error(f"Failed to get statistics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get statistics: {str(e)}"
        )
