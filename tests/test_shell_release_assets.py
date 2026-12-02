"""Exercise release validation on the bytes that would be uploaded."""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


VALIDATOR = Path(__file__).resolve().parents[1] / "scripts" / "validate_shell_assets.py"
LF_SCRIPT = b"#!/bin/bash\nif true; then\n    echo valid\nfi\n"


@unittest.skipUnless(shutil.which("bash"), "Bash required for release asset validation")
class TestShellReleaseAssets(unittest.TestCase):
    def check_assets(self, linux: bytes, macos: bytes | None):
        with tempfile.TemporaryDirectory() as directory:
            assets = Path(directory)
            linux_path = assets / "install-linux.sh"
            macos_path = assets / "install.command"
            linux_path.write_bytes(linux)
            if macos is not None:
                macos_path.write_bytes(macos)
            return subprocess.run(
                [sys.executable, str(VALIDATOR), str(linux_path), str(macos_path)],
                capture_output=True,
                text=True,
            )

    def test_accepts_valid_lf_assets(self):
        result = self.check_assets(LF_SCRIPT, LF_SCRIPT)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_crlf_asset(self):
        result = self.check_assets(LF_SCRIPT, LF_SCRIPT.replace(b"\n", b"\r\n"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("install.command: carriage returns found", result.stderr)

    def test_rejects_bare_carriage_return(self):
        result = self.check_assets(b"#!/bin/bash\necho hidden\rcharacter\n", LF_SCRIPT)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("install-linux.sh: carriage returns found", result.stderr)

    def test_rejects_invalid_shell_syntax(self):
        result = self.check_assets(LF_SCRIPT, b"#!/bin/bash\nif true; then\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("install.command: invalid Bash syntax", result.stderr)

    def test_rejects_missing_asset(self):
        result = self.check_assets(LF_SCRIPT, None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("install.command: cannot read shell asset", result.stderr)

    def test_rejects_empty_asset(self):
        result = self.check_assets(LF_SCRIPT, b"")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("install.command: shell asset is empty", result.stderr)
