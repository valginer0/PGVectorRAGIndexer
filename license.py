"""
License key validation for PGVectorRAGIndexer.

Determines the edition (Community vs Team) at runtime by reading
and validating a signed JWT license key from a platform-specific path.

This module is intentionally separate from config.py — the edition
is never stored in config or .env, it is always computed from the
license key.
"""

import enum
import json as _json
import logging
import os
import platform
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import jwt  # PyJWT
except ImportError:
    jwt = None  # Graceful fallback — Community edition if PyJWT not installed

from license_utils import compute_days_until_expiry, is_expired

logger = logging.getLogger(__name__)

# Environment variable for the HMAC signing secret
LICENSE_SECRET_ENV = "LICENSE_SIGNING_SECRET"

# Environment variable for optional online revocation endpoint
# When set, load_license() pings this URL on startup to check revocation.
# Example: https://api.ragvault.net/license/check
LICENSE_REVOCATION_URL_ENV = "LICENSE_REVOCATION_URL"

# Default license key file name
LICENSE_FILENAME = "license.key"

# Default Public Key for RS256 verification (Desktop Distribution)
# This allows distributed clients to validate licenses without a private secret.
PUBLIC_KEY_DEFAULT = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAyD/JF2GcDga2usTBFKQs
nvyD/B4pA5NIrk5VxGR3xJqMUavUoUhvMaKG5pS4k7hxSBW7El7pO16rKx4uNwi
IX9EshqDl16i0+p3a8s/ZJGt257NdOxfrp+lCYMA6m9VFrXsigthx26b+sM1OgE4
v5DVF6hEUkx1BC7VF9/eEnt4M4a7GSXBsGIiFh2qea8RkMsciscqVgpSZU96mdMb
rjQeLZTBhmAVywIHsrjALMzfAeWpWsx05dhbV3PlTG5NJPhxDUZjZaYC6/eK8DZ+e
F9d3uteMoQd2F1dMU8FgBm6uaO7zY/gOxT9jU/xmwwpCoILEKa0ZeU7BYNZvTQW7
IQIDAQAB
-----END PUBLIC KEY-----"""


# ---------------------------------------------------------------------------
# Edition enum
# ---------------------------------------------------------------------------


class Edition(str, enum.Enum):
    """Product edition, determined by license key."""
    COMMUNITY = "community"
    TEAM = "team"
    ORGANIZATION = "organization"


# ---------------------------------------------------------------------------
# Error classes
# ---------------------------------------------------------------------------


class LicenseError(Exception):
    """Base class for license validation errors."""
    pass


class LicenseExpiredError(LicenseError):
    """License key has expired."""
    pass


class LicenseInvalidError(LicenseError):
    """License key is invalid (bad signature, malformed, etc.)."""
    pass


# ---------------------------------------------------------------------------
# LicenseInfo dataclass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LicenseInfo:
    """Information extracted from a validated license key."""

    edition: Edition = Edition.COMMUNITY
    org_name: str = ""
    seats: int = 0
    expiry_timestamp: float = 0.0
    issued_at: float = 0.0
    key_id: str = ""
    warning: str = ""

    @property
    def is_team(self) -> bool:
        """Check if this is a Team or Organization edition license."""
        return self.edition in (Edition.TEAM, Edition.ORGANIZATION)

    def to_dict(self) -> dict:
        """Convert to a safe dict for API responses (no secrets)."""
        days_left = compute_days_until_expiry(self.expiry_timestamp)
        result = {
            "edition": self.edition.value,
            "org_name": self.org_name,
            "seats": int(self.seats or 0),
            "days_until_expiry": days_left,
            "expired": is_expired(self.expiry_timestamp),
            "key_id": self.key_id,
        }
        if self.warning:
            result["warning"] = self.warning
        return result


# Community edition singleton
COMMUNITY_LICENSE = LicenseInfo()


# ---------------------------------------------------------------------------
# Platform-specific paths
# ---------------------------------------------------------------------------


def get_license_file_path() -> Path:
    """Get the platform-specific license key file path.

    - Linux/macOS: ~/.pgvector-license/license.key
    - Windows: %APPDATA%/PGVectorRAGIndexer/license.key
    """
    system = platform.system()

    if system == "Windows":
        # Windows: %APPDATA%\PGVectorRAGIndexer\license.key
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            return Path(appdata) / "PGVectorRAGIndexer" / LICENSE_FILENAME
        # Fallback if APPDATA not set
        return Path.home() / "AppData" / "Roaming" / "PGVectorRAGIndexer" / LICENSE_FILENAME
    else:
        # Linux and macOS
        return Path.home() / ".pgvector-license" / LICENSE_FILENAME


def get_license_dir() -> Path:
    """Get the directory containing the license key file."""
    return get_license_file_path().parent


def secure_license_file(key_path: Optional[Path] = None) -> bool:
    """Set restrictive file permissions on the license key file.

    - Linux/macOS: chmod 600 (owner read/write only)
    - Windows: best-effort — relies on user-profile ACLs

    Args:
        key_path: Path to the license file. Defaults to platform path.

    Returns:
        True if permissions were set successfully, False otherwise.
    """
    if key_path is None:
        key_path = get_license_file_path()

    if not key_path.exists():
        return False

    system = platform.system()
    if system == "Windows":
        # Windows: the file lives under %APPDATA% which is already
        # user-only by default. No extra action needed.
        logger.debug("Windows: relying on APPDATA ACLs for %s", key_path)
        return True

    # Linux / macOS: set 600
    try:
        import stat
        key_path.chmod(stat.S_IRUSR | stat.S_IWUSR)  # 0o600
        # Also secure the directory (700)
        key_path.parent.chmod(stat.S_IRWXU)  # 0o700
        logger.debug("Set permissions 600 on %s", key_path)
        return True
    except OSError as e:
        logger.warning("Could not set permissions on %s: %s", key_path, e)
        return False


# ---------------------------------------------------------------------------
# Online revocation check
# ---------------------------------------------------------------------------


def check_license_revocation(
    key_id: str,
    revocation_url: str,
    timeout: float = 5.0,
) -> Optional[str]:
    """Check if a license key has been revoked via an online endpoint.

    This is an optional, best-effort check. On any failure (timeout,
    DNS error, HTTP error, malformed response), it returns None
    (treat as not revoked) so the app never blocks on network issues.

    Args:
        key_id: The license key ID (jti/kid claim from the JWT).
        revocation_url: Base URL of the revocation endpoint.
        timeout: HTTP timeout in seconds (default 5).

    Returns:
        None if not revoked or check failed/skipped.
        A revocation reason string if the key is revoked.
    """
    if not key_id or not revocation_url:
        return None

    # Build the check URL
    separator = "&" if "?" in revocation_url else "?"
    url = f"{revocation_url}{separator}kid={urllib.request.quote(key_id)}"

    try:
        req = urllib.request.Request(url, method="GET")
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", "PGVectorRAGIndexer-LicenseCheck/1.0")

        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(4096)  # Cap read size
            data = _json.loads(body)

            if data.get("revoked") is True:
                reason = data.get("reason", "License revoked")
                return str(reason)

        return None

    except (urllib.error.URLError, urllib.error.HTTPError) as e:
        logger.debug("Revocation check failed (network): %s", e)
        return None
    except (ValueError, KeyError, _json.JSONDecodeError) as e:
        logger.debug("Revocation check failed (parse): %s", e)
        return None
    except Exception as e:
        logger.debug("Revocation check failed (unexpected): %s", e)
        return None


# ---------------------------------------------------------------------------
# JWT validation
# ---------------------------------------------------------------------------

# Required claims in a valid license JWT
REQUIRED_CLAIMS = {"edition", "org", "exp"}


def validate_license_key(
    key_string: str,
    signing_secret: str,
    allowed_algorithms: Optional[List[str]] = None,
) -> LicenseInfo:
    """Validate a license key string and return LicenseInfo.

    Args:
        key_string: The JWT license key string.
        signing_secret: Verification key — either an HMAC-SHA256 secret string
            or an RSA public key PEM. Should be pre-resolved by load_license();
            this function never reads os.environ directly.
        allowed_algorithms: Explicit list of JWT algorithms to accept. When None,
            the function falls back to legacy auto-detection (empty secret → RS256
            only; non-empty → HS256+RS256). Callers should always pass this
            explicitly — the auto-detection path is kept only for backward compat
            with direct callers of validate_license_key().

    Returns:
        LicenseInfo with the validated license details.

    Raises:
        LicenseInvalidError: If the key is malformed or signature is invalid.
        LicenseExpiredError: If the key has expired.
        LicenseError: For other validation failures.
    """
    if jwt is None:
        raise LicenseError(
            "PyJWT is not installed. Install with: pip install PyJWT"
        )

    if not key_string or not key_string.strip():
        raise LicenseInvalidError("License key is empty")

    if allowed_algorithms is not None:
        # Caller (load_license) has explicitly determined the correct algorithm
        # set based on which key source was used. Trust it.
        if not signing_secret:
            signing_secret = PUBLIC_KEY_DEFAULT
    else:
        # Legacy fallback: infer algorithm from whether a secret was supplied.
        # This path is kept for backward compat with direct callers only.
        if not signing_secret:
            signing_secret = PUBLIC_KEY_DEFAULT
            allowed_algorithms = ["RS256"]
        else:
            allowed_algorithms = ["HS256", "RS256"]

    try:
        # Decode and verify the JWT
        payload = jwt.decode(
            key_string.strip(),
            signing_secret,
            algorithms=allowed_algorithms,
            options={"require": list(REQUIRED_CLAIMS)},
        )
    except jwt.ExpiredSignatureError:
        # Try decoding without expiry check to extract org name for a better message.
        # Use allowed_algorithms (not hardcoded HS256) so RS256 tokens also work.
        try:
            payload = jwt.decode(
                key_string.strip(),
                signing_secret,
                algorithms=allowed_algorithms,
                options={"verify_exp": False},
            )
            raise LicenseExpiredError(
                f"License for '{payload.get('org', 'unknown')}' expired"
            )
        except jwt.InvalidTokenError:
            raise LicenseExpiredError("License key has expired")
    except jwt.InvalidSignatureError:
        raise LicenseInvalidError("License key signature is invalid (tampered or wrong secret)")
    except jwt.DecodeError:
        raise LicenseInvalidError("License key is malformed (not a valid JWT)")
    except jwt.InvalidTokenError as e:
        # Diagnostic: Try to extract as much as possible even on error
        try:
            # Decode without verification to see the actual content for debugging
            # Pass key="" and specify algorithms to satisfy PyJWT's signature
            raw = jwt.decode(
                key_string.strip(),
                key="",
                algorithms=["HS256", "RS256"],
                options={"verify_signature": False, "verify_exp": False},
            )
            
            # Specifically check for missing/null required claims
            null_claims = [c for c in REQUIRED_CLAIMS if c not in raw or raw[c] is None]
            if null_claims:
                error_msg = f"License key is missing or has null value for required claim(s): {', '.join(sorted(null_claims))}"
                logger.error(error_msg)
                raise LicenseInvalidError(error_msg)
                
            logger.debug("Token failed verification but has valid claims: %s", raw)
        except Exception as diag_err:
            logger.debug("Could not perform diagnostic decode: %s", diag_err)
            
        raise LicenseInvalidError(f"License key is invalid: {e}")

    # Validate required fields
    edition_str = payload.get("edition", "").lower()
    if edition_str not in ("community", "team", "organization"):
        raise LicenseInvalidError(
            f"Invalid edition in license key: '{edition_str}'"
        )

    org_name = payload.get("org", "")
    if not org_name and edition_str in ("team", "organization"):
        raise LicenseInvalidError("Team/Organization license must include 'org' claim")

    # Build LicenseInfo
    return LicenseInfo(
        edition=Edition(edition_str),
        org_name=org_name,
        seats=int(payload.get("seats", 1)),
        expiry_timestamp=float(payload.get("exp", 0)),
        issued_at=float(payload.get("iat", 0)),
        key_id=str(payload.get("kid", payload.get("jti", ""))),
    )


# ---------------------------------------------------------------------------
# License loading
# ---------------------------------------------------------------------------


def resolve_verification_context(
    signing_secret: Optional[str] = None,
) -> tuple[str, Optional[List[str]]]:
    """Resolve the signing secret and allowed algorithms based on environment.

    Key resolution priority:
      1. LICENSE_PUBLIC_KEY env set → RS256 only (server operator override)
      2. LICENSE_SIGNING_SECRET env set → HS256 + RS256 (backward compat)
      3. Neither set → PUBLIC_KEY_DEFAULT hardcoded PEM → RS256 only (desktop clients)

    Args:
        signing_secret: Optional override. If provided, returns (secret, None)
            to trigger legacy inference in validate_license_key.

    Returns:
        tuple of (signing_secret, allowed_algorithms)
    """
    if signing_secret is not None:
        return signing_secret, None

    public_key_env = os.environ.get("LICENSE_PUBLIC_KEY", "")
    hmac_secret_env = os.environ.get(LICENSE_SECRET_ENV, "")

    if public_key_env:
        # Tier 1: explicit public key override (RS256 ONLY)
        return public_key_env, ["RS256"]
    elif hmac_secret_env:
        # Tier 2: legacy HMAC secret (HS256 + RS256)
        return hmac_secret_env, ["HS256", "RS256"]
    else:
        # Tier 3: default (RS256 ONLY)
        return "", ["RS256"]


def load_license(
    signing_secret: Optional[str] = None,
    key_path: Optional[Path] = None,
    allow_db_fallback: bool = False,
) -> LicenseInfo:
    """Load and validate the license key from disk.

    This function never raises — it always returns a LicenseInfo.
    On any error, it returns Community edition with a warning.

    Key resolution priority (all env reads happen here, not in validate_license_key):
      1. LICENSE_PUBLIC_KEY env set → RS256 only (server operator override)
      2. LICENSE_SIGNING_SECRET env set → HS256 + RS256 (backward compat)
      3. Neither set → PUBLIC_KEY_DEFAULT hardcoded PEM → RS256 only (desktop clients)

    Args:
        signing_secret: Override the resolved key directly (used in tests). If None,
            the priority logic above applies.
        key_path: Override the license file path. If None, uses platform default.
        allow_db_fallback: If True, and no local key file exists, also try the
            server_settings table for a persisted backend license token.

    Returns:
        LicenseInfo with edition and details.
    """
    # Resolve signing secret and algorithm set via three-tier priority
    signing_secret, resolved_algorithms = resolve_verification_context(signing_secret)

    # Resolve key file path
    if key_path is None:
        key_path = get_license_file_path()

    # Check if key file exists
    if not key_path.exists():
        if allow_db_fallback:
            try:
                from server_settings_store import get_server_license_key
                server_key = get_server_license_key()
                if server_key:
                    logger.info("No local license key file found at %s — trying server_settings fallback", key_path)
                    try:
                        return validate_license_key(server_key, signing_secret, resolved_algorithms)
                    except LicenseExpiredError as e:
                        logger.warning("Server-stored license expired: %s", e)
                        return LicenseInfo(warning=f"Server-stored license expired: {e}")
                    except LicenseInvalidError as e:
                        logger.warning("Server-stored license invalid: %s", e)
                        return LicenseInfo(warning=f"Server-stored license invalid: {e}")
                    except LicenseError as e:
                        logger.warning("Server-stored license error: %s", e)
                        return LicenseInfo(warning=f"Server-stored license error: {e}")
            except Exception as e:
                logger.debug("Server license fallback unavailable: %s", e)
        logger.info(
            "No license key found at %s — running as Community Edition",
            key_path,
        )
        return COMMUNITY_LICENSE

    # Read the key file
    try:
        key_string = "".join(key_path.read_text(encoding="utf-8").split())  # strip all whitespace incl. email word-wrap
    except (OSError, IOError) as e:
        logger.warning("Could not read license key at %s: %s", key_path, e)
        return LicenseInfo(
            warning=f"Could not read license file: {e}"
        )

    # Secure file permissions (best-effort, non-blocking)
    secure_license_file(key_path)

    if not key_string:
        logger.warning("License key file at %s is empty", key_path)
        return LicenseInfo(warning="License key file is empty")

    # Optional validation with signing secret or fallback to public key
    # If signing_secret is None, validate_license_key will use PUBLIC_KEY_DEFAULT.

    # Validate
    try:
        license_info = validate_license_key(key_string, signing_secret, resolved_algorithms)

        # Check expiry (should already be caught by PyJWT, but double-check)
        if is_expired(license_info.expiry_timestamp):
            logger.warning(
                "License for '%s' has expired. Running as Community Edition.",
                license_info.org_name,
            )
            return LicenseInfo(
                warning=f"Team license for '{license_info.org_name}' expired. "
                        f"Renew at https://ragvault.net/pricing"
            )

        days_left = compute_days_until_expiry(license_info.expiry_timestamp)
        days_remaining_str = f"{days_left} days remaining" if days_left is not None else "no expiry"
        logger.info(
            "License validated: %s Edition for '%s' (%d seats, %s)",
            license_info.edition.value.title(),
            license_info.org_name,
            license_info.seats,
            days_remaining_str,
        )

        # Optional online revocation check
        revocation_url = os.environ.get(LICENSE_REVOCATION_URL_ENV, "")
        if revocation_url and license_info.is_team and license_info.key_id:
            reason = check_license_revocation(
                license_info.key_id, revocation_url
            )
            if reason:
                logger.warning(
                    "License %s revoked: %s",
                    license_info.key_id, reason,
                )
                return LicenseInfo(
                    warning=f"License revoked: {reason}"
                )

        # Warn if expiring soon (< 14 days)
        days_rem = compute_days_until_expiry(license_info.expiry_timestamp)
        if days_rem is not None and 0 < days_rem <= 14:
            return LicenseInfo(
                edition=license_info.edition,
                org_name=license_info.org_name,
                seats=license_info.seats,
                expiry_timestamp=license_info.expiry_timestamp,
                issued_at=license_info.issued_at,
                key_id=license_info.key_id,
                warning=f"License expires in {days_rem} days. "
                        f"Renew at https://ragvault.net/pricing",
            )

        return license_info

    except LicenseExpiredError as e:
        logger.warning("License expired: %s", e)
        return LicenseInfo(warning=str(e))

    except LicenseInvalidError as e:
        # Diagnostic logging for troubleshooting
        try:
            # Try to decode without verification to see what's inside
            header = jwt.get_unverified_header(key_string)
            payload = jwt.decode(key_string, options={"verify_signature": False})
            logger.info("DIAGNOSTIC - Failed license details: Header=%s, Payload=%s", header, payload)
        except Exception:
            pass
        logger.warning("Invalid license key: %s", e)
        return LicenseInfo(warning=str(e))

    except LicenseError as e:
        logger.warning("License error: %s", e)
        return LicenseInfo(warning=str(e))

    except Exception as e:
        logger.error("Unexpected error validating license: %s", e)
        return LicenseInfo(warning=f"Unexpected error: {e}")


# ---------------------------------------------------------------------------
# Aggregated (stacked) license
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AggregatedLicense:
    """Result of validating and summing all stacked license keys.

    Exposes the same interface as ``LicenseInfo`` for drop-in compatibility
    with all existing call sites that use ``.edition``, ``.seats``,
    ``.is_team``, and ``.to_dict()``.
    """

    edition: Edition = Edition.COMMUNITY
    org_name: str = ""
    seats: int = 0
    active_key_ids: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    expiry_timestamp: float = 0.0  # earliest non-zero expiry among valid keys
    issued_at: float = 0.0
    key_id: str = ""  # first valid key's id (compat with LicenseInfo.key_id)
    warning: str = ""  # joined warnings (compat with LicenseInfo.warning)

    @property
    def is_team(self) -> bool:
        return self.edition in (Edition.TEAM, Edition.ORGANIZATION)

    def to_dict(self) -> dict:
        days_left = compute_days_until_expiry(self.expiry_timestamp) if self.expiry_timestamp else None
        result = {
            "edition": self.edition.value,
            "org_name": self.org_name,
            "seats": self.seats,
            "days_until_expiry": days_left,
            "expired": is_expired(self.expiry_timestamp) if self.expiry_timestamp else False,
            "key_id": self.key_id,
            "stacked_keys": len(self.active_key_ids),
        }
        if self.warning:
            result["warning"] = self.warning
        return result


def load_all_licenses(
    signing_secret: Optional[str] = None,
) -> AggregatedLicense:
    """Load and aggregate all stacked license keys.

    Reads keys from:
      1. Server DB (``get_server_license_keys()`` — all stacked keys)
      2. Filesystem license file (platform-specific path)

    Each key is validated independently. Invalid or expired keys are skipped
    with a warning but never raise.  The returned ``AggregatedLicense`` has:
      - ``seats`` = SUM of valid-key seats
      - ``edition`` = highest edition across valid keys
      - ``org_name`` = from the first valid key

    Falls back to Community edition if no valid keys are found.
    """
    signing_secret_resolved, resolved_algorithms = resolve_verification_context(signing_secret)

    raw_keys: List[str] = []

    # Source 1: DB-stored stacked keys
    try:
        from server_settings_store import get_server_license_keys
        raw_keys.extend(get_server_license_keys())
    except Exception as e:
        logger.debug("Could not read server license keys: %s", e)

    # Source 2: filesystem key (may duplicate Source 1 — deduplicate by token string)
    fs_path = get_license_file_path()
    if fs_path.exists():
        try:
            fs_key = "".join(fs_path.read_text(encoding="utf-8").split())
            if fs_key and fs_key not in raw_keys:
                raw_keys.append(fs_key)
        except Exception as e:
            logger.debug("Could not read filesystem license key: %s", e)

    if not raw_keys:
        return AggregatedLicense()  # Community

    total_seats = 0
    highest_edition = Edition.COMMUNITY
    first_org = ""
    first_kid = ""
    earliest_expiry = 0.0
    active_kids: List[str] = []
    agg_warnings: List[str] = []

    _edition_rank = {Edition.COMMUNITY: 0, Edition.TEAM: 1, Edition.ORGANIZATION: 2}

    for raw_key in raw_keys:
        try:
            info = validate_license_key(raw_key, signing_secret_resolved, resolved_algorithms)
            if is_expired(info.expiry_timestamp):
                agg_warnings.append(f"Key {info.key_id or '?'}: expired")
                continue
            if info.key_id and info.key_id in active_kids:
                continue  # the same key stored twice counts once

            # Optional online revocation check (mirrors load_license behaviour)
            revocation_url = os.environ.get(LICENSE_REVOCATION_URL_ENV, "")
            if revocation_url and info.is_team and info.key_id:
                reason = check_license_revocation(info.key_id, revocation_url)
                if reason:
                    logger.warning("License key %s revoked: %s", info.key_id, reason)
                    agg_warnings.append(f"Key {info.key_id}: revoked — {reason}")
                    continue

            total_seats += int(info.seats or 0)
            if _edition_rank.get(info.edition, 0) > _edition_rank.get(highest_edition, 0):
                highest_edition = info.edition
            if not first_org:
                first_org = info.org_name
                first_kid = info.key_id
            if info.expiry_timestamp:
                if earliest_expiry == 0.0 or info.expiry_timestamp < earliest_expiry:
                    earliest_expiry = info.expiry_timestamp
            if info.key_id:
                active_kids.append(info.key_id)
        except LicenseExpiredError as e:
            agg_warnings.append(str(e))
        except (LicenseInvalidError, LicenseError) as e:
            agg_warnings.append(str(e))

    if not active_kids:
        # All keys were expired or invalid
        return AggregatedLicense(warnings=agg_warnings, warning="; ".join(agg_warnings))

    return AggregatedLicense(
        edition=highest_edition,
        org_name=first_org,
        seats=total_seats,
        active_key_ids=active_kids,
        warnings=agg_warnings,
        expiry_timestamp=earliest_expiry,
        key_id=first_kid,
        warning="; ".join(agg_warnings) if agg_warnings else "",
    )


# ---------------------------------------------------------------------------
# Global license state
# ---------------------------------------------------------------------------

_current_license = None  # LicenseInfo | AggregatedLicense | None


def get_current_license():
    """Get the current (aggregated) license, loading on first call.

    Returns an ``AggregatedLicense`` which exposes the same ``.edition``,
    ``.seats``, ``.is_team``, and ``.to_dict()`` interface as the old
    ``LicenseInfo`` so all existing call sites work without changes.
    """
    global _current_license
    if _current_license is None:
        _current_license = load_all_licenses()
    return _current_license


def set_current_license(license_info) -> None:
    """Set the current license (used by startup and tests)."""
    global _current_license
    _current_license = license_info


def reset_license() -> None:
    """Reset cached license (forces reload on next access)."""
    global _current_license
    _current_license = None


def is_team_edition() -> bool:
    """Convenience check: is the current edition Team or Organization?"""
    return get_current_license().is_team
