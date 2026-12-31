"""
Automated content verification for client-facing documentation.

Replaces the manual visual-inspection checklist from the release plan.
No database, no network — pure filesystem reads.  Runs in < 1s.

Checks:
  - COMMERCIAL.md : pricing tiers, contact email, license stacking
  - QUICK_START.md : correct installer filename, What's New section
  - Pricing consistency: dollar figures in price-bearing docs must not
    contradict COMMERCIAL.md
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ── COMMERCIAL.md ─────────────────────────────────────────────────────────────

class TestCommercialMd:
    """Verify COMMERCIAL.md reflects current pricing and contact details."""

    def test_new_team_and_organization_self_service_prices(self):
        content = _read("COMMERCIAL.md")
        assert "| Team | $499 one-time | Up to 5 |" in content
        assert "| Organization | $1,299 one-time | 25 per license |" in content

    def test_fixed_term_and_major_version_updates(self):
        content = _read("COMMERCIAL.md")
        assert "3,650 days from checkout-session creation" in content
        assert "including major-version updates" in content
        assert "no automatic renewal" in content.lower()
        assert "not a perpetual license" in content.lower()

    def test_refund_and_self_service_exclusions(self):
        content = _read("COMMERCIAL.md").lower()
        assert "full refund" in content and "within 14 days" in content
        for exclusion in ("technical support", "setup assistance", "onboarding",
                          "deployment services", "guaranteed response times"):
            assert exclusion in content

    def test_preserve_prior_purchases_and_versioned_terms(self):
        content = _read("COMMERCIAL.md")
        assert "Existing customers retain the terms of their original purchases" in content
        assert "https://www.ragvault.net/self-service-terms-2026-11-18.html" in content

    def test_contact_email_correct(self):
        content = _read("COMMERCIAL.md")
        assert "hello@ragvault.net" in content, "Contact email must be hello@ragvault.net"

    def test_old_email_gone(self):
        assert "valginer0@gmail.com" not in _read("COMMERCIAL.md"), \
            "Old personal email must not appear in COMMERCIAL.md"

    def test_community_license_contact_is_generic(self):
        content = _read("LICENSE_COMMUNITY.txt")
        assert "hello@ragvault.net" in content
        assert "valginer0@gmail.com" not in content

    def test_license_stacking_documented(self):
        content = _read("COMMERCIAL.md").lower()
        assert "multiple organization licenses" in content or "license stacking" in content, \
            "License stacking must be described in COMMERCIAL.md"

    def test_no_old_team_price(self):
        content = _read("COMMERCIAL.md")
        assert "$199/yr" not in content, "Old Team price $199/yr must not appear"

    def test_no_old_org_price(self):
        content = _read("COMMERCIAL.md")
        assert "$599/yr" not in content, "Old Org price $599/yr must not appear"


# ── Pricing consistency across docs ──────────────────────────────────────────

class TestPricingConsistencyAcrossDocs:
    """Check active new-purchase claims against the versioned Self-Service terms.

    Earlier offers in CHANGELOG.md and docs/IMPLEMENTATION_TRACKER.md are
    historical and intentionally excluded from active-offer assertions.
    """

    ACTIVE_DOCS = [
        "COMMERCIAL.md", "README.md", "COMMERCIAL_FAQ.md",
        "COMMERCIAL_LICENSE_REQUEST_TEMPLATE.md", "LICENSE_COMMERCIAL.txt",
        "docs/LARGE_ORG_LICENSING.md",
    ]
    PRICE_BEARING_DOCS = ["COMMERCIAL.md", "docs/LARGE_ORG_LICENSING.md"]
    ALLOWED_FIGURES = {"$499", "$1,299", "$2,598", "$5,196"}
    SUPERSEDED_PRICES = ("$199/yr", "$299/yr", "$599/yr", "$799/yr",
                         "$1,598/yr", "$3,196/yr")

    @pytest.mark.parametrize("doc", ACTIVE_DOCS)
    def test_no_obsolete_annual_prices_or_renewal_offers(self, doc):
        content = _read(doc)
        for old in self.SUPERSEDED_PRICES:
            assert old not in content, f"{doc} still advertises {old}"
        assert "One-time (perpetual)" not in content
        assert "Term preference: monthly / annual / perpetual" not in content

    @pytest.mark.parametrize("doc", PRICE_BEARING_DOCS)
    def test_no_other_current_offer_prices(self, doc):
        amounts = set(re.findall(r"\$[\d,]+", _read(doc)))
        assert not (amounts - self.ALLOWED_FIGURES), (
            f"{doc} has unexpected current price(s): {sorted(amounts - self.ALLOWED_FIGURES)}")

    @pytest.mark.parametrize("doc", [
        "COMMERCIAL.md", "README.md", "COMMERCIAL_FAQ.md",
        "COMMERCIAL_LICENSE_REQUEST_TEMPLATE.md", "LICENSE_COMMERCIAL.txt",
        "docs/LARGE_ORG_LICENSING.md",
    ])
    def test_versioned_terms_link_present(self, doc):
        assert "https://www.ragvault.net/self-service-terms-2026-11-18.html" in _read(doc)

    def test_sample_documents_quote_current_prices(self):
        """The Setup Wizard puts these into every new customer's first search."""
        for path in sorted((ROOT / "desktop_app" / "sample_data").glob("*.txt")):
            text = path.read_text(encoding="utf-8")
            assert set(re.findall(r"\$[\d,]*\d", text)) <= {"$499", "$1,299"}, path.name
            assert "/year" not in text and "onrender.com" not in text, path.name

    def test_old_pricing_tracker_is_explicitly_historical(self):
        doc = _read("docs/IMPLEMENTATION_TRACKER.md")
        assert "Commercial offer history" in doc
        assert "Stripe Automation (Historical Phase)" in doc

class TestInternalSalesDocsPricing:
    """Active sales docs in docs/internal must not quote superseded prices —
    a stale quote email underquotes real customers.

    docs/internal is a separate private repo, gitignored here and absent in CI
    checkouts, so these tests skip there; they run on dev machines, which is
    where quote emails get sent from. Historical strategy docs (V2/V3/V4,
    COMMERCIAL_PROCESS) legitimately keep old prices and are excluded.
    """

    ACTIVE_INTERNAL_DOCS = [
        "docs/internal/MONETIZATION_STRATEGY_V5.md",
        "docs/internal/default_email_reply_deployment.md",
        "docs/internal/default_email_reply_smallteam.md",
    ]

    SUPERSEDED_FIGURES = ["$199", "$299/yr", "$349", "$599", "$799/yr", "$999"]

    @pytest.mark.parametrize("doc", ACTIVE_INTERNAL_DOCS)
    def test_no_superseded_prices(self, doc):
        path = ROOT / doc
        if not path.exists():
            pytest.skip("docs/internal not checked out (separate private repo)")
        content = path.read_text(encoding="utf-8")
        found = [stale for stale in self.SUPERSEDED_FIGURES if stale in content]
        assert not found, (
            f"{doc} contains superseded price(s) {found} — current pricing is "
            "Team $499 one-time, Organization $1,299 one-time (COMMERCIAL.md)"
        )


# ── QUICK_START.md ────────────────────────────────────────────────────────────

class TestQuickStartMd:
    """Verify QUICK_START.md has the correct installer and current feature list."""

    def test_windows_installer_is_msi(self):
        content = _read("QUICK_START.md")
        assert "PGVectorRAGIndexer.msi" in content, \
            "Windows installer must be referenced as .msi"

    def test_old_exe_installer_gone(self):
        assert "PGVectorRAGIndexer-Setup.exe" not in _read("QUICK_START.md"), \
            "Old .exe installer reference must be removed"

    def test_current_version_in_whats_new(self):
        from version import __version__
        assert f"v{__version__}" in _read("QUICK_START.md"), \
            f"What's New section must reference v{__version__}"

    def test_license_stacking_documented(self):
        assert "License Stacking" in _read("QUICK_START.md"), \
            "License Stacking must be documented somewhere in QUICK_START.md"

    def test_setup_wizard_mentioned(self):
        content = _read("QUICK_START.md")
        assert "Wizard" in content or "wizard" in content, \
            "First-run Setup Wizard must be mentioned"

    def test_admin_console_documented(self):
        assert "Admin Console" in _read("QUICK_START.md"), \
            "Admin Console must be documented somewhere in QUICK_START.md"


# ── Version stamping ──────────────────────────────────────────────────────────

class TestVersionStamps:
    """Guard every declared version string against the VERSION file.

    The README footer silently claimed 2.13.0 for three releases because
    ``scripts/update_version_docs.py`` had no pattern for it and nothing
    checked.  An external reviewer found it before we did.
    """

    def test_readme_footer_version(self):
        from version import __version__
        m = re.search(r"^\*\*Version\*\*: ([\d.]+)", _read("README.md"), re.M)
        assert m, "README.md must carry a '**Version**: x.y.z' footer"
        assert m.group(1) == __version__, (
            f"README footer says {m.group(1)}, VERSION says {__version__} — "
            "run scripts/update_version_docs.py"
        )

    def test_readme_title_version(self):
        from version import __version__
        assert f"# PGVectorRAGIndexer v{__version__}" in _read("README.md"), \
            f"README title must reference v{__version__}"

    def test_deployment_title_version(self):
        from version import __version__
        title = _read("DEPLOYMENT.md").splitlines()[0]
        assert title.endswith(f"PGVectorRAGIndexer v{__version__}"), (
            f"DEPLOYMENT.md title is {title!r}, VERSION says {__version__} — "
            "run scripts/update_version_docs.py"
        )

    def test_update_script_patterns_all_match(self):
        """A pattern that matches nothing means that text silently goes stale."""
        import importlib.util
        path = ROOT / "scripts" / "update_version_docs.py"
        spec = importlib.util.spec_from_file_location("update_version_docs", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        unmatched = [
            (doc, pattern)
            for doc, patterns in module.MAIN_DOC_PATTERNS
            for pattern, _ in patterns
            if not re.search(pattern, _read(doc), re.M)
        ]
        assert not unmatched, f"Version patterns that match nothing: {unmatched}"


class TestInstallDesktopAppMd:
    def test_windows_installer_link_matches_release_asset(self):
        content = _read("INSTALL_DESKTOP_APP.md")
        assert "[`PGVectorRAGIndexer.msi`](https://github.com/valginer0/PGVectorRAGIndexer/releases/latest/download/PGVectorRAGIndexer.msi)" in content
        assert "PGVectorRAGIndexer-Setup.exe" not in content
