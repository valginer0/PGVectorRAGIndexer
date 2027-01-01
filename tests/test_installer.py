import unittest
from unittest.mock import MagicMock, patch, mock_open
import os
import sys
import json
import tempfile
import shutil
import time
from pathlib import Path

# Add parent dir to path to import installer_logic
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'windows_installer')))

from installer_logic import Installer, InstallStep
sys.modules.pop("version", None)

PROJECT_ROOT = Path(__file__).parent.parent

@unittest.skipUnless(sys.platform == 'win32', "Windows-specific installer tests")
class TestInstallerLogic(unittest.TestCase):

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.installer = Installer(install_dir=self.test_dir)
        # Mock logging to avoid clutter
        self.installer._log = MagicMock()
        self.installer._update_progress = MagicMock()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    @patch('subprocess.Popen')
    @patch('os.path.exists')
    def test_start_runtime_rdctl_success(self, mock_exists, mock_popen):
        """Test that start_runtime uses rdctl correctly."""
        # Setup mocks
        # partial side effect to allow temp dir checks but force rdctl existence
        def side_effect(path):
            if "rdctl.exe" in path:
                return True
            return os.path.exists(path) if not "rdctl.exe" in str(path) else True
        
        mock_exists.side_effect = side_effect
        
        # Test helper directly
        result = self.installer._start_runtime_helper()
        
        self.assertTrue(result)
        # Verify Popen called with correct args
        args, kwargs = mock_popen.call_args
        command = args[0]
        self.assertIn("rdctl.exe", command)
        self.assertIn("start", command)
        self.assertIn("--container-engine.name moby", command)

    @patch('installer_logic.Installer._run_command')
    @patch('installer_logic.Installer._start_runtime_helper')
    def test_step_start_runtime_already_running(self, mock_helper, mock_run):
        """Test that we skip starting if docker ps succeeds."""
        mock_run.return_value = (True, "CONTAINER ID...") # docker ps succeeds
        
        result = self.installer._step_start_runtime()
        
        self.assertTrue(result)
        mock_helper.assert_not_called()

    @patch('installer_logic.Installer.request_reboot')
    @patch('installer_logic.Installer._run_command')
    @patch('installer_logic.Installer._start_runtime_helper')
    @patch('time.sleep') # Don't actually sleep
    @patch('time.time')
    def test_step_start_runtime_failure_triggers_reboot(self, mock_time, mock_sleep, mock_helper, mock_run, mock_reboot):
        """Test that if runtime fails to start, we trigger reboot."""
        # 1. docker ps fails initially
        # 2. start_runtime_helper returns False (failed to launch) OR True but docker ps never succeeds
        
        # Scenario: Start helper says "I launched it", but docker ps keeps failing
        mock_run.return_value = (False, "error")
        mock_helper.return_value = True
        
        # Control time loop
        mock_time.side_effect = [0, 0, 0, 301] # Start, loop check, progress check, timeout
        
        result = self.installer._step_start_runtime()
        
        self.assertFalse(result)
        mock_reboot.assert_called_once()


    @patch('subprocess.run')
    def test_request_reboot_state_and_task(self, mock_subprocess):
        """Test request_reboot saves state and schedules task."""
        # Mock checking for file existence to return False initially
        
        self.installer.request_reboot()
        
        # 1. Check State File Created
        self.assertTrue(os.path.exists(self.installer.state_file))
        with open(self.installer.state_file, 'r') as f:
            state = json.load(f)
            self.assertEqual(state['Stage'], "PostReboot")
            self.assertEqual(state['InstallDir'], self.test_dir)
            self.assertEqual(state['ResumeFromStep'], 5)
            
        # 2. Check Scheduled Task Command
        mock_subprocess.assert_called()
        cmd_arg = mock_subprocess.call_args[0][0]
        self.assertIn('/create', cmd_arg)
        self.assertIn('PGVectorRAGIndexer_Resume', cmd_arg)
        self.assertIn('/sc onlogon', cmd_arg)

    @patch('subprocess.run')
    def test_request_reboot_can_resume_from_step_4(self, mock_subprocess):
        """Test request_reboot can save a Step 4 resume point."""
        self.installer.request_reboot(resume_from_step=4)

        with open(self.installer.state_file, 'r') as f:
            state = json.load(f)
            self.assertEqual(state['Stage'], "PostReboot")
            self.assertEqual(state['ResumeFromStep'], 4)

    def test_resume_logic_skips_steps(self):
        """Test that run() skips steps if state file exists."""
        # Manually create state file
        with open(self.installer.state_file, 'w') as f:
            json.dump({
                "Stage": "PostReboot",
                "Timestamp": time.time(),
                "InstallerVersion": self.installer.INSTALLER_VERSION,
                "ResumeFromStep": 5,
            }, f)
            
        # Mock step functions
        self.installer._step_check_system = MagicMock()
        self.installer._step_install_python = MagicMock()
        self.installer._step_install_git = MagicMock()
        self.installer._step_install_docker = MagicMock() # Step 4
        self.installer._step_start_runtime = MagicMock(return_value=True) # Step 5
        self.installer._step_setup_application = MagicMock(return_value=True)
        self.installer._step_pull_images = MagicMock(return_value=True)
        self.installer._step_finalize = MagicMock(return_value=True)
        
        # Don't actually run real logic
        with patch.object(self.installer, '_load_state', wraps=self.installer._load_state) as mock_load:
            self.installer.run()
            
            # Check System (Step 1) should NOT be called
            self.installer._step_check_system.assert_not_called()
            
            # Start Runtime (Step 5) SHOULD be called
            self.installer._step_start_runtime.assert_called()
            
            # State should be cleared
            self.assertFalse(os.path.exists(self.installer.state_file))

    def test_resume_logic_can_resume_from_step_4(self):
        """Test that WSL2-triggered reboot can resume container setup."""
        with open(self.installer.state_file, 'w') as f:
            json.dump({
                "Stage": "PostReboot",
                "Timestamp": time.time(),
                "InstallerVersion": self.installer.INSTALLER_VERSION,
                "ResumeFromStep": 4,
            }, f)

        self.installer._step_check_system = MagicMock()
        self.installer._step_install_python = MagicMock()
        self.installer._step_install_git = MagicMock()
        self.installer._step_install_docker = MagicMock(return_value=True)
        self.installer._step_start_runtime = MagicMock(return_value=True)
        self.installer._step_setup_application = MagicMock(return_value=True)
        self.installer._step_pull_images = MagicMock(return_value=True)
        self.installer._step_finalize = MagicMock(return_value=True)

        self.installer.run()

        self.installer._step_check_system.assert_not_called()
        self.installer._step_install_python.assert_not_called()
        self.installer._step_install_git.assert_not_called()
        self.installer._step_install_docker.assert_called_once()
        self.installer._step_start_runtime.assert_called_once()

    @patch('installer_logic.os.path.exists')
    def test_step_install_docker_wsl2_reboot_resumes_step_4(self, mock_exists):
        """Test WSL2 installation reboots back into container setup."""
        mock_exists.return_value = False
        self.installer._run_command = MagicMock(return_value=(False, ""))
        self.installer._check_docker_desktop_installed = MagicMock(return_value=False)
        self.installer._check_command = MagicMock(return_value=False)
        self.installer._check_podman_installed = MagicMock(return_value=False)
        self.installer._check_architecture = MagicMock(return_value="x64")
        self.installer._check_virtualization_enabled = MagicMock(return_value=True)
        self.installer._check_wsl2_enabled = MagicMock(return_value=False)
        self.installer.request_reboot = MagicMock()

        result = self.installer._step_install_docker()

        self.assertTrue(result)
        self.installer.request_reboot.assert_called_once_with(resume_from_step=4)

    @patch('installer_logic.Installer._run_command_stream')
    @patch('installer_logic.Installer._run_command')
    @patch('installer_logic.os.remove')
    @patch.object(Installer, '_write_compose_env_file')
    def test_step_pull_images_needs_download(self, mock_env_file, mock_remove, mock_run, mock_stream):
        """Test image pulling when images are NOT cached locally."""
        # First call: app image not found, second call: db image not found
        mock_env_file.return_value = os.path.join(self.test_dir, '.env.installer.tmp')
        mock_run.side_effect = [
            (True, ""),   # docker images -q app → empty = not found
            (True, ""),   # docker images -q db  → empty = not found
        ]
        mock_stream.side_effect = [True, True]

        result = self.installer._step_pull_images()

        self.assertTrue(result)
        compose_base = f'docker compose --file "docker-compose.yml" --env-file "{mock_env_file.return_value}"'
        self.assertEqual(
            [call.args[0] for call in mock_stream.call_args_list],
            [f"{compose_base} pull", f"{compose_base} up -d"]
        )
        mock_remove.assert_called_once_with(mock_env_file.return_value)

    @patch('installer_logic.Installer._run_command_stream')
    @patch('installer_logic.Installer._run_command')
    @patch('installer_logic.os.remove')
    @patch.object(Installer, '_write_compose_env_file')
    def test_step_pull_images_uses_cached_images_after_pull_failure(self, mock_env_file, mock_remove, mock_run, mock_stream):
        """Test image pulling falls back to local images when pull fails."""
        mock_env_file.return_value = os.path.join(self.test_dir, '.env.installer.tmp')
        mock_run.side_effect = [
            (True, "sha256:abc123\n"),  # app image exists
            (True, "sha256:def456\n"),  # db image exists
        ]
        mock_stream.side_effect = [False, True]

        result = self.installer._step_pull_images()

        self.assertTrue(result)
        compose_base = f'docker compose --file "docker-compose.yml" --env-file "{mock_env_file.return_value}"'
        self.assertEqual(
            [call.args[0] for call in mock_stream.call_args_list],
            [f"{compose_base} pull", f"{compose_base} up -d"]
        )
        mock_run.assert_any_call(f"docker images -q {self.installer.app_image}")
        mock_remove.assert_called_once_with(mock_env_file.return_value)

    def _start_containers_with(self, errors, rdctl_exists=True):
        """Run _start_containers; each item of errors is one failed start's output."""
        pending = list(errors)

        def stream(cmd, output=None):
            if not pending:
                return True
            output.append(pending.pop(0))
            return False

        with patch.object(self.installer, '_run_command_stream', side_effect=stream), \
             patch.object(self.installer, '_restart_rancher') as restart, \
             patch('installer_logic.os.path.exists', return_value=rdctl_exists), \
             patch('installer_logic.time.sleep'):
            return self.installer._start_containers("docker compose"), restart.call_count

    def test_rancher_is_restarted_when_it_refuses_a_folder(self):
        refused = "Error response from daemon: invalid volume specification: 'C:\\Users\\x'"
        self.assertEqual(self._start_containers_with([refused]), (True, 1))
        self.assertEqual(self._start_containers_with([refused] * 4), (False, 3))
        self.assertEqual(self._start_containers_with([refused], rdctl_exists=False), (True, 0))

    def test_containers_are_started_again_after_another_failure(self):
        self.assertEqual(self._start_containers_with(["dependency failed to start"]), (True, 0))

    @patch('installer_logic.time.sleep')
    def test_server_that_never_starts_is_reported(self, mock_sleep):
        """The installation ends, but says that the server is not running."""
        messages = []
        self.installer._log = lambda message, level="info": messages.append((level, message))
        with patch.object(self.installer, '_run_command_stream', side_effect=lambda cmd, output=None: cmd.endswith("pull")), \
             patch.object(self.installer, '_write_compose_env_file', return_value='missing.env'), \
             patch('installer_logic.os.chdir'):
            self.assertTrue(self.installer._step_pull_images())
        self.assertTrue(any(level == "warning" and "did not start" in text for level, text in messages))

    # =======================================================================
    # Docker Detection Improvement Tests
    # =======================================================================

    @patch('installer_logic.Installer._run_command')
    def test_check_virtualization_enabled_powershell_true(self, mock_run):
        """Test virtualization check returns True when PowerShell reports enabled."""
        mock_run.return_value = (True, "True\n")
        result = self.installer._check_virtualization_enabled()
        self.assertTrue(result)
        # Verify PowerShell was used (not systeminfo)
        cmd = mock_run.call_args[0][0]
        self.assertIn("Get-CimInstance", cmd)

    @patch('installer_logic.Installer._run_command')
    def test_check_virtualization_enabled_powershell_false(self, mock_run):
        """Test virtualization check returns False when PowerShell reports disabled."""
        mock_run.return_value = (True, "False\n")
        result = self.installer._check_virtualization_enabled()
        self.assertFalse(result)

    @patch('installer_logic.Installer._run_command')
    def test_check_virtualization_enabled_when_hypervisor_hides_it(self, mock_run):
        """A running hypervisor means virtualization is on, whatever the firmware flag says."""
        mock_run.return_value = (True, "True\nFalse\nFalse\n")
        self.assertTrue(self.installer._check_virtualization_enabled())

    def test_run_command_reads_utf16_output_of_wsl(self):
        """wsl.exe writes UTF-16; other output with odd bytes must not count as a failure."""
        text = "Default Distribution: Ubuntu\r\nDefault Version: 2\r\n"
        self.assertEqual(self.installer._decode(text.encode('utf-16-le')), text)
        ok, _ = self.installer._run_command(
            f'"{sys.executable}" -c "import sys; sys.stdout.buffer.write(bytes([0x8f, 0x81, 0x41]))"')
        self.assertTrue(ok)

    def test_refresh_path_expands_registry_variables(self):
        """A new Windows keeps %SystemRoot% in PATH; unexpanded, no Windows tool is found."""
        import winreg
        with patch.dict(os.environ), \
             patch.object(winreg, 'OpenKey', MagicMock()), \
             patch.object(winreg, 'QueryValueEx', side_effect=[
                 (r'%USERPROFILE%\AppData\Local\Microsoft\WindowsApps', 2),
                 (r'%SystemRoot%\system32;%SystemRoot%', 2)]):
            self.installer._refresh_path()
            path = os.environ['PATH']
            self.assertNotIn('%', path)
            self.assertIn(os.path.join(os.environ['SystemRoot'], 'system32').lower(), path.lower())

    @patch('installer_logic.Installer._start_runtime_helper', return_value=True)
    @patch('time.sleep')
    @patch('time.time', side_effect=[0, 0, 0, 301])
    def test_no_endless_restarts_when_docker_does_not_start(self, *_):
        """After one restart, explain what to do instead of restarting again."""
        i = self.installer
        i.resumed_from_step = 5
        i._run_command = MagicMock(return_value=(False, "error"))
        i.request_reboot = MagicMock()
        self.assertFalse(i._step_start_runtime())
        i.request_reboot.assert_not_called()

    @patch('installer_logic.Installer._start_runtime_helper', return_value=True)
    @patch('time.sleep')
    def test_failed_rancher_start_is_repeated(self, _, mock_helper):
        """Rancher Desktop's first start can fail; start it again instead of waiting."""
        i = self.installer
        docker = iter([False, False, False, True])

        def run(cmd, **kwargs):
            if cmd == "docker ps":
                return next(docker), ""
            if "backend_state" in cmd:
                return True, '{"vmState":"ERROR","locked":false}' if mock_helper.call_count == 1 else '{"vmState":"STARTING"}'
            return True, ""
        i._run_command = MagicMock(side_effect=run)
        self.assertTrue(i._step_start_runtime())
        self.assertEqual(mock_helper.call_count, 2)

    def test_run_command_timeout_ends_child_programs(self):
        """A program started by the command must not keep the installer waiting."""
        start = time.monotonic()
        ok, output = self.installer._run_command(
            f'"{sys.executable}" -c "import time; time.sleep(60)" & echo done', timeout=2)
        self.assertFalse(ok)
        self.assertEqual(output, "Command timed out")
        self.assertLess(time.monotonic() - start, 30)

    @patch('installer_logic.Installer._check_command', return_value=True)
    @patch('installer_logic.Installer._run_command')
    def test_check_wsl2_enabled(self, mock_run, _):
        for ok, output, expected in (
            (True, "Default Version: 2\r\n", True),
            (True, "Version par d\u00e9faut\u00a0: 2\r\n", True),
            (True, "Default Version: 1\r\n", False),
            (False, "The Windows Subsystem for Linux is not installed.", False),
        ):
            mock_run.return_value = (ok, output)
            self.assertEqual(self.installer._check_wsl2_enabled(), expected, output)

    @patch('installer_logic.os.path.exists', return_value=False)
    def test_no_second_restart_for_wsl2(self, _):
        """After the restart for WSL2, go on to Rancher Desktop instead of asking again."""
        i = self.installer
        i.resumed_from_step = 4
        i._run_command = MagicMock(return_value=(False, ""))
        i._check_docker_desktop_installed = MagicMock(return_value=False)
        i._check_command = MagicMock(return_value=False)
        i._check_podman_installed = MagicMock(return_value=False)
        i._check_architecture = MagicMock(return_value="x64")
        i._check_virtualization_enabled = MagicMock(return_value=True)
        i._check_wsl2_enabled = MagicMock(return_value=False)
        i._check_winget = MagicMock(return_value=True)
        i._install_with_winget = MagicMock(return_value=True)
        i.request_reboot = MagicMock()
        self.assertTrue(i._step_install_docker())
        i._install_with_winget.assert_called_once()
        i.request_reboot.assert_called_once_with()

    def test_supported_python(self):
        for version, expected in (("Python 3.9.13", False), ("Python 3.10.0", True),
                                  ("Python 3.15.3", True), ("Python 2.7.18", False), ("", False)):
            self.assertEqual(self.installer._is_supported_python(version), expected, version)

    @patch('installer_logic.Installer._run_command')
    def test_check_virtualization_enabled_fallback_systeminfo(self, mock_run):
        """Test fallback to systeminfo when PowerShell fails."""
        def side_effect(cmd, **kwargs):
            if 'Get-CimInstance' in cmd:
                return (False, "error")  # PowerShell fails
            if cmd == 'systeminfo':
                return (True, "Virtualization Enabled In Firmware: Yes\n")
            return (False, "")
        mock_run.side_effect = side_effect
        result = self.installer._check_virtualization_enabled()
        self.assertTrue(result)

    @patch('installer_logic.Installer._run_command')
    def test_check_architecture_x64(self, mock_run):
        """Test x64 architecture detection."""
        mock_run.return_value = (True, "AMD64\n")
        result = self.installer._check_architecture()
        self.assertEqual(result, 'x64')

    @patch('installer_logic.Installer._run_command')
    def test_check_architecture_arm64(self, mock_run):
        """Test ARM64 architecture detection."""
        mock_run.return_value = (True, "ARM64\n")
        result = self.installer._check_architecture()
        self.assertEqual(result, 'ARM64')

    @patch('installer_logic.Installer._run_command')
    def test_get_computer_manufacturer_dell(self, mock_run):
        """Test Dell manufacturer detection."""
        mock_run.return_value = (True, "Dell Inc.\n")
        result = self.installer._get_computer_manufacturer()
        self.assertEqual(result, 'Dell')

    @patch('installer_logic.Installer._run_command')
    def test_get_computer_manufacturer_hp(self, mock_run):
        """Test HP manufacturer detection."""
        mock_run.return_value = (True, "Hewlett-Packard\n")
        result = self.installer._get_computer_manufacturer()
        self.assertEqual(result, 'HP')

    @patch('installer_logic.Installer._run_command')
    def test_get_computer_manufacturer_unknown(self, mock_run):
        """Test unknown manufacturer fallback."""
        mock_run.return_value = (False, "")
        result = self.installer._get_computer_manufacturer()
        self.assertEqual(result, 'Unknown')

    @patch('os.path.exists')
    def test_check_docker_desktop_installed_by_path(self, mock_exists):
        """Test Docker Desktop detection via file path."""
        original_exists = os.path.exists
        def side_effect(path):
            if 'Docker Desktop.exe' in str(path):
                return True
            return original_exists(path)
        mock_exists.side_effect = side_effect
        result = self.installer._check_docker_desktop_installed()
        self.assertTrue(result)

    @patch('os.path.exists', return_value=False)
    @patch('installer_logic.Installer._run_command')
    def test_check_docker_desktop_installed_by_registry(self, mock_run, mock_exists):
        """Test Docker Desktop detection via registry when file paths don't exist."""
        def side_effect(cmd, **kwargs):
            if 'HKLM' in cmd and 'Docker' in cmd:
                return (True, "Version    REG_SZ    4.30.0\n")
            return (False, "")
        mock_run.side_effect = side_effect
        result = self.installer._check_docker_desktop_installed()
        self.assertTrue(result)

    @patch('installer_logic.Installer._run_command')
    def test_check_podman_installed_running(self, mock_run):
        """Test Podman detection when podman ps succeeds."""
        mock_run.return_value = (True, "CONTAINER ID...")
        result = self.installer._check_podman_installed()
        self.assertTrue(result)

    @patch('installer_logic.Installer._check_command')
    @patch('installer_logic.Installer._run_command')
    def test_check_podman_installed_not_running(self, mock_run, mock_check):
        """Test Podman detection when podman ps fails but binary exists."""
        mock_run.return_value = (False, "error")
        mock_check.return_value = True
        result = self.installer._check_podman_installed()
        self.assertTrue(result)

    @patch('installer_logic.Installer._check_command')
    @patch('installer_logic.Installer._run_command')
    def test_setup_podman_docker_compat_with_podman_docker(self, mock_run, mock_check):
        """Test Podman-Docker compat when podman-docker package provides compose."""
        def side_effect(cmd, **kwargs):
            if cmd == "docker --version":
                return (True, "podman version 4.9.0")
            if cmd == "docker compose version":
                return (True, "Docker Compose version v2.24.0")
            return (False, "")
        mock_run.side_effect = side_effect
        mock_check.return_value = False
        result = self.installer._setup_podman_docker_compat()
        self.assertTrue(result)

    @patch('installer_logic.Installer._check_command')
    @patch('installer_logic.Installer._run_command')
    def test_setup_podman_docker_compat_no_compose(self, mock_run, mock_check):
        """Test Podman-Docker compat fails when compose is not available."""
        mock_run.return_value = (False, "error")
        mock_check.return_value = False  # No podman-compose either
        result = self.installer._setup_podman_docker_compat()
        self.assertFalse(result)

if __name__ == '__main__':
    unittest.main()


def test_resolve_repo_ref_defaults_to_main(monkeypatch, tmp_path):
    monkeypatch.delenv("PGVECTOR_REPO_REF", raising=False)
    installer = Installer(install_dir=str(tmp_path / "install-default"))
    installer._log = MagicMock()
    assert installer.repo_ref == "main"


def test_resolve_repo_ref_uses_override(monkeypatch, tmp_path):
    monkeypatch.setenv("PGVECTOR_REPO_REF", "debug/windows-license-org-tab")
    installer = Installer(install_dir=str(tmp_path / "install-override"))
    installer._log = MagicMock()
    assert installer.repo_ref == "debug/windows-license-org-tab"


def test_resolve_repo_ref_uses_windows_user_env_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("PGVECTOR_REPO_REF", raising=False)
    with patch.object(Installer, "_read_windows_user_env", return_value="debug/windows-license-org-tab"):
        installer = Installer(install_dir=str(tmp_path / "install-override-user-env"))
    installer._log = MagicMock()
    assert installer.repo_ref == "debug/windows-license-org-tab"


def test_resolve_app_image_defaults_to_latest(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    installer = Installer(install_dir=str(tmp_path / "install-image-default"))
    installer._log = MagicMock()
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:latest"


def test_resolve_app_image_prefers_release_ref_over_old_install_version(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    monkeypatch.delenv("PGVECTOR_REPO_REF", raising=False)
    monkeypatch.setattr(Installer, "DEFAULT_REPO_REF", "v2.14.5")
    install_dir = tmp_path / "install-image-pinned-release"
    install_dir.mkdir()
    (install_dir / "VERSION").write_text("2.14.4", encoding="utf-8")

    installer = Installer(install_dir=str(install_dir))
    installer._log = MagicMock()

    assert installer.repo_ref == "v2.14.5"
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:2.14.5"


def test_resolve_app_image_tracks_explicit_tag_ref_override(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    monkeypatch.setenv("PGVECTOR_REPO_REF", "v2.14.4")
    install_dir = tmp_path / "install-image-ref-override"
    install_dir.mkdir()
    (install_dir / "VERSION").write_text("2.14.5", encoding="utf-8")

    installer = Installer(install_dir=str(install_dir))
    installer._log = MagicMock()

    assert installer.repo_ref == "v2.14.4"
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:2.14.4"


def test_resolve_app_image_uses_override(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")
    installer = Installer(install_dir=str(tmp_path / "install-image-override"))
    installer._log = MagicMock()
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"


def test_resolve_app_image_prefers_user_dev_image_over_stale_inherited_process_image(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:feat-admin-console-write-ops")
    monkeypatch.delenv("PGVECTOR_REPO_REF", raising=False)

    def read_user_env(self, name):
        values = {
            "APP_IMAGE": "ghcr.io/valginer0/pgvectorragindexer:dev",
            "PGVECTOR_REPO_REF": "dev/v2",
        }
        return values.get(name, "")

    with patch.object(Installer, "_read_windows_user_env", read_user_env):
        installer = Installer(install_dir=str(tmp_path / "install-image-user-dev-wins"))

    installer._log = MagicMock()
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:dev"


def test_resolve_app_image_keeps_explicit_process_image_when_process_ref_is_set(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:feature-image")
    monkeypatch.setenv("PGVECTOR_REPO_REF", "feature/ref")

    def read_user_env(self, name):
        values = {
            "APP_IMAGE": "ghcr.io/valginer0/pgvectorragindexer:dev",
            "PGVECTOR_REPO_REF": "dev/v2",
        }
        return values.get(name, "")

    with patch.object(Installer, "_read_windows_user_env", read_user_env):
        installer = Installer(install_dir=str(tmp_path / "install-image-process-ref-wins"))

    installer._log = MagicMock()
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:feature-image"


def test_resolve_app_image_ignores_stale_project_release_override_for_pinned_release(monkeypatch, tmp_path):
    monkeypatch.setattr(Installer, "DEFAULT_REPO_REF", "v2.14.5")
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:2.14.4")

    installer = Installer(install_dir=str(tmp_path / "install-image-stale-override"))
    installer._log = MagicMock()

    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:2.14.5"


def test_resolve_app_image_allows_debug_override_for_pinned_release(monkeypatch, tmp_path):
    monkeypatch.setattr(Installer, "DEFAULT_REPO_REF", "v2.14.5")
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")

    installer = Installer(install_dir=str(tmp_path / "install-image-debug-override"))
    installer._log = MagicMock()

    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"


def test_resolve_app_image_uses_windows_user_env_fallback(monkeypatch, tmp_path):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    with patch.object(Installer, "_read_windows_user_env", return_value="ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"):
        installer = Installer(install_dir=str(tmp_path / "install-image-user-env"))
    installer._log = MagicMock()
    assert installer.app_image == "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"


def test_checkout_repo_ref_pulls_remote_branch(monkeypatch, tmp_path):
    monkeypatch.setenv("PGVECTOR_REPO_REF", "debug/windows-license-org-tab")
    installer = Installer(install_dir=str(tmp_path / "install-branch"))
    installer._log = MagicMock()

    commands = []

    def side_effect(cmd, shell=True):
        commands.append(cmd)
        if cmd == "git fetch origin":
            return True, ""
        if cmd == 'git checkout "debug/windows-license-org-tab"':
            return True, ""
        if cmd == 'git show-ref --verify --quiet refs/remotes/origin/debug/windows-license-org-tab':
            return True, ""
        if cmd == 'git pull origin "debug/windows-license-org-tab"':
            return True, ""
        return False, cmd

    installer._run_command = MagicMock(side_effect=side_effect)

    assert installer._checkout_repo_ref() is True
    assert commands == [
        "git fetch origin",
        'git checkout "debug/windows-license-org-tab"',
        'git show-ref --verify --quiet refs/remotes/origin/debug/windows-license-org-tab',
        'git pull origin "debug/windows-license-org-tab"',
    ]
    installer._log.assert_any_call("Backend source ref: debug/windows-license-org-tab", "info")


def test_checkout_repo_ref_skips_pull_for_detached_ref(monkeypatch, tmp_path):
    monkeypatch.setenv("PGVECTOR_REPO_REF", "b7ea414")
    installer = Installer(install_dir=str(tmp_path / "install-detached"))
    installer._log = MagicMock()

    commands = []

    def side_effect(cmd, shell=True):
        commands.append(cmd)
        if cmd == "git fetch origin":
            return True, ""
        if cmd == 'git checkout "b7ea414"':
            return True, ""
        if cmd == 'git show-ref --verify --quiet refs/remotes/origin/b7ea414':
            return False, ""
        return False, cmd

    installer._run_command = MagicMock(side_effect=side_effect)

    assert installer._checkout_repo_ref() is True
    assert 'git pull origin "b7ea414"' not in commands
    installer._log.assert_any_call("Using detached/tag/SHA ref without pull: b7ea414", "info")


def test_step_setup_application_logs_and_prepares_override_ref(monkeypatch, tmp_path):
    monkeypatch.setenv("PGVECTOR_REPO_REF", "debug/windows-license-org-tab")
    install_dir = tmp_path / "installer-app"
    installer = Installer(install_dir=str(install_dir))
    installer._log = MagicMock()
    installer._update_progress = MagicMock()

    original_exists = os.path.exists
    clone_state = {"cloned": False, "venv": False}

    def exists_side_effect(path):
        path_str = str(path)
        if path_str == str(install_dir):
            return clone_state["cloned"]
        if path_str == str(install_dir / ".git"):
            return False
        if path_str == str(install_dir / "venv-windows"):
            return clone_state["venv"]
        return original_exists(path)

    commands = []

    def run_side_effect(cmd, shell=True):
        commands.append(cmd)
        if cmd == f'git clone https://github.com/{installer.GITHUB_REPO}.git "{install_dir}"':
            clone_state["cloned"] = True
            return True, ""
        if cmd == "git fetch origin":
            return True, ""
        if cmd == 'git checkout "debug/windows-license-org-tab"':
            return True, ""
        if cmd == 'git show-ref --verify --quiet refs/remotes/origin/debug/windows-license-org-tab':
            return True, ""
        if cmd == 'git pull origin "debug/windows-license-org-tab"':
            return True, ""
        if cmd == "python -m venv venv-windows":
            clone_state["venv"] = True
            return True, ""
        if cmd == f'"{install_dir / "venv-windows" / "Scripts" / "pip.exe"}" install -q -r requirements-desktop.txt':
            return True, ""
        return False, cmd

    installer._run_command = MagicMock(side_effect=run_side_effect)

    with patch("installer_logic.os.path.exists", side_effect=exists_side_effect), \
         patch("installer_logic.os.makedirs"), \
         patch("installer_logic.os.chdir") as mock_chdir, \
         patch("installer_logic.shutil.rmtree"):
        assert installer._step_setup_application() is True

    assert commands[:4] == [
        f'git clone https://github.com/{installer.GITHUB_REPO}.git "{install_dir}"',
        "git fetch origin",
        'git checkout "debug/windows-license-org-tab"',
        'git show-ref --verify --quiet refs/remotes/origin/debug/windows-license-org-tab',
    ]
    installer._log.assert_any_call("Backend source ref: debug/windows-license-org-tab", "info")
    mock_chdir.assert_called()


def test_bootstrap_desktop_app_honors_repo_ref_override_textually():
    content = (PROJECT_ROOT / "bootstrap_desktop_app.ps1").read_text()
    assert "PGVECTOR_REPO_REF" in content
    assert "function Get-EffectiveOverride" in content
    assert "function Update-RepoRef" in content
    assert '$RepoRef = Get-EffectiveOverride -Name "PGVECTOR_REPO_REF" -DefaultValue $Branch' in content
    assert 'git show-ref --verify --quiet "refs/remotes/origin/$Ref"' in content
    assert 'Write-Host "Backend source ref: $Ref"' in content


def test_manage_ps1_honors_app_image_override_textually():
    content = (PROJECT_ROOT / "manage.ps1").read_text()
    assert "APP_IMAGE" in content
    assert "function Get-EffectiveOverride" in content
    assert "function Resolve-AppImageOverride" in content
    assert "function Assert-ComposeWorkdirSupported" in content
    assert '$image = Resolve-AppImageOverride -DefaultValue $defaultImage' in content
    assert 'Write-Host "Backend image: $image" -ForegroundColor Cyan' in content
    assert 'docker compose --file "docker-compose.yml" --env-file $envFile pull' in content


def test_installer_ps1_honors_repo_ref_override_textually():
    content = (PROJECT_ROOT / "installer.ps1").read_text()
    assert "PGVECTOR_REPO_REF" in content
    assert "function Get-EffectiveOverride" in content
    assert "function Update-RepoRef" in content
    assert '$RepoRef = Get-EffectiveOverride -Name "PGVECTOR_REPO_REF" -DefaultValue "main"' in content
    assert 'Write-Host "  Backend source ref: $RepoRef" -ForegroundColor Cyan' in content
    assert 'git fetch origin 2>&1 | Out-Null' in content
    assert 'git show-ref --verify --quiet "refs/remotes/origin/$Ref"' in content
    assert 'git pull --ff-only origin $Ref 2>&1 | Out-Null' in content


def test_installer_logic_logs_backend_image_textually():
    content = (PROJECT_ROOT / "windows_installer" / "installer_logic.py").read_text()
    assert '_IMAGE_REPO = "ghcr.io/valginer0/pgvectorragindexer"' in content
    assert 'with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_READ) as key:' in content
    assert 'def _resolve_app_image(self) -> str:' in content
    assert 'self._log(f"Backend image: {self.app_image}", "info")' in content
    assert 'compose_base = f\'docker compose --file "docker-compose.yml" --env-file "{env_file}"\'' in content
