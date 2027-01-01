"""
PGVectorRAGIndexer Windows Installer - Logic
Contains all installation functions: prerequisite checking, downloads, setup.
"""

import locale
import os
import sys
import re
import subprocess
import shutil
import urllib.request
import json
import time
from dataclasses import dataclass
from typing import Callable, Optional, List
from pathlib import Path

# Import version from central source
try:
    from version import INSTALLER_VERSION
except ImportError:
    # Fallback if module not found (e.g., during testing)
    INSTALLER_VERSION = "2.4.1"


@dataclass
class InstallStep:
    """Represents an installation step."""
    number: int
    name: str
    time_estimate: str


class Installer:
    """Main installer logic."""
    
    INSTALL_DIR = os.path.join(os.environ.get('USERPROFILE', ''), 'PGVectorRAGIndexer')
    GITHUB_REPO = "valginer0/PGVectorRAGIndexer"
    DEFAULT_REPO_REF = "main"
    _IMAGE_REPO = "ghcr.io/valginer0/pgvectorragindexer"
    INSTALLER_VERSION = INSTALLER_VERSION  # From version module
    STATE_MAX_AGE_HOURS = 24  # Ignore state files older than this

    # Manufacturer -> (BIOS key, menu path) for inline virtualization help
    BIOS_HELP = {
        'Dell':      ('F2', 'Virtualization Support > Virtualization'),
        'HP':        ('F10', 'Configuration > Virtualization Technology'),
        'Lenovo':    ('F1 or F2', 'Security > Virtualization (ThinkPad=F1, IdeaPad=F2)'),
        'ASUS':      ('DEL or F2', 'Advanced > CPU Configuration'),
        'Acer':      ('F2 or DEL', 'Advanced > Virtualization'),
        'Microsoft': ('Volume Up + Power', 'UEFI > Virtualization'),
        'Samsung':   ('F2', 'Advanced > Virtualization'),
        'LG':        ('F2', 'Advanced > Virtualization'),
        'Huawei':    ('F2', 'Advanced > Virtualization'),
        'MSI':       ('DEL', 'OC > CPU Features > SVM/VT'),
    }
    
    steps = [
        InstallStep(1, "Checking System", "~10 seconds"),
        InstallStep(2, "Installing Python", "~2 minutes"),
        InstallStep(3, "Installing Git", "~1 minute"),
        InstallStep(4, "Installing Docker", "~3 minutes"),
        InstallStep(5, "Starting Container Runtime", "~2 minutes"),
        InstallStep(6, "Setting Up Application", "~3 minutes"),
        InstallStep(7, "Pulling Docker Images", "~3 minutes"),
        InstallStep(8, "Finalizing", "~30 seconds"),
    ]
    
    def __init__(self, install_dir: Optional[str] = None):
        if install_dir:
            self.INSTALL_DIR = install_dir
        self.repo_ref = self._resolve_repo_ref()
        self.app_image = self._resolve_app_image()
        
        # Ensure install dir exists or parent exists
        try:
            os.makedirs(self.INSTALL_DIR, exist_ok=True)
        except:
            pass
            
        self.is_running = False
        self.cancelled = False
        self._progress_callback: Optional[Callable] = None
        self._log_callback: Optional[Callable] = None
        
        # State persistence file - use mapped folder if available (for Sandbox support)
        self.state_file = self._get_state_file_path()
        self.reboot_required = False
        self.resumed_from_step = None  # Step this run continued from after a restart
        self.virtualization_failed = None  # Set to dict with manufacturer/bios info if VT check fails

    def _read_windows_user_env(self, name: str) -> str:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_READ) as key:
                value, _ = winreg.QueryValueEx(key, name)
                return str(value).strip()
        except Exception:
            return ""

    def _resolve_override(self, name: str, default: str) -> str:
        value = os.environ.get(name, "").strip()
        if value:
            return value

        value = self._read_windows_user_env(name)
        if value:
            return value

        return default

    @staticmethod
    def _version_from_ref(repo_ref: str) -> str:
        match = re.fullmatch(r"v?(\d+\.\d+\.\d+)", (repo_ref or "").strip())
        return match.group(1) if match else ""

    @classmethod
    def _split_project_image(cls, image: str) -> tuple[str, str]:
        image = image.strip()
        if ":" not in image:
            return image.lower(), ""
        repo, tag = image.rsplit(":", 1)
        return repo.lower(), tag

    @classmethod
    def _is_project_image(cls, image: str) -> bool:
        repo, _ = cls._split_project_image(image)
        return repo == cls._IMAGE_REPO

    def _should_prefer_user_app_image(self, process_image: str, user_image: str) -> bool:
        if not process_image or not user_image or process_image == user_image:
            return False
        if not self._is_project_image(process_image) or not self._is_project_image(user_image):
            return False

        process_ref = os.environ.get("PGVECTOR_REPO_REF", "").strip()
        user_ref = self._read_windows_user_env("PGVECTOR_REPO_REF")
        return not process_ref and bool(user_ref)

    @classmethod
    def _is_stale_release_image_override(cls, override: str, default: str) -> bool:
        override_repo, override_tag = cls._split_project_image(override)
        default_repo, default_tag = cls._split_project_image(default)
        if override_repo != default_repo or override_repo != cls._IMAGE_REPO:
            return False
        if not re.fullmatch(r"\d+\.\d+\.\d+", override_tag):
            return False
        if not re.fullmatch(r"\d+\.\d+\.\d+", default_tag):
            return False
        return override_tag != default_tag

    def _resolve_repo_ref(self) -> str:
        env_val = os.environ.get("PGVECTOR_REPO_REF", "").strip()
        reg_val = self._read_windows_user_env("PGVECTOR_REPO_REF")
        default = "main" if self.DEFAULT_REPO_REF == "main" else self.DEFAULT_REPO_REF
        
        override = env_val if env_val else reg_val
        if override:
            if self.DEFAULT_REPO_REF != "main" and override == reg_val:
                # Persistent registry override (or propagated) -> ignore in pinned releases
                return default
            return override
        return default



    def _default_app_image(self) -> str:
        """Return the Docker image tag that matches the selected backend ref."""
        repo_version = self._version_from_ref(getattr(self, "repo_ref", ""))
        if repo_version:
            return f"{self._IMAGE_REPO}:{repo_version}"

        try:
            version_file = Path(self.INSTALL_DIR) / "VERSION"
            if version_file.exists():
                ver = version_file.read_text(encoding="utf-8").strip()
                if ver:
                    return f"{self._IMAGE_REPO}:{ver}"
        except Exception:
            pass
        return f"{self._IMAGE_REPO}:latest"

    def _resolve_app_image(self) -> str:
        env_val = os.environ.get("APP_IMAGE", "").strip()
        reg_val = self._read_windows_user_env("APP_IMAGE")
        default = self._default_app_image()

        if self._should_prefer_user_app_image(env_val, reg_val):
            env_val = ""
        
        override = env_val if env_val else reg_val
        if override:
            if self._version_from_ref(self.DEFAULT_REPO_REF) and override == reg_val:
                # Persistent registry override (or propagated) -> ignore in pinned releases
                return default
            if self._version_from_ref(self.DEFAULT_REPO_REF) and self._is_stale_release_image_override(override, default):
                # Stale user, machine, or inherited APP_IMAGE should not move a release installer
                # back to a previous project release image. Non-version debug/custom tags still work.
                return default
            return override
            
        return default

    def _log_repo_ref(self):
        self._log(f"Backend source ref: {self.repo_ref}", "info")
        if self.repo_ref != self.DEFAULT_REPO_REF:
            self._log(
                f"WARNING: Using override ref '{self.repo_ref}' "
                f"(default is '{self.DEFAULT_REPO_REF}'). "
                f"Clear PGVECTOR_REPO_REF env/registry to use the release version.",
                "warning",
            )

    def _log_app_image(self):
        self._log(f"Backend image: {self.app_image}", "info")

    def _write_compose_env_file(self) -> str:
        env_file = os.path.join(self.INSTALL_DIR, ".env.installer.tmp")
        
        # CRUCIAL FIX: Docker Compose strongly prefers host environment variables over --env-file.
        # If the user's OS has a stale APP_IMAGE globally (e.g. from Windows Registry),
        # docker compose will silently ignore our env_file and forcefully pull the old image!
        # We MUST manually overwrite the local Python process environment before spawning the subprocess.
        os.environ["APP_IMAGE"] = self.app_image
        
        with open(env_file, "w", encoding="utf-8") as handle:
            handle.write(f"APP_IMAGE={self.app_image}\n")
        return env_file

    def _is_remote_branch_ref(self, repo_ref: str) -> bool:
        success, _ = self._run_command(f'git show-ref --verify --quiet refs/remotes/origin/{repo_ref}')
        return success

    def _checkout_repo_ref(self) -> bool:
        self._log_repo_ref()
        success, _ = self._run_command("git fetch origin")
        if not success:
            return False

        success, _ = self._run_command(f'git checkout "{self.repo_ref}"')
        if not success:
            return False

        if self._is_remote_branch_ref(self.repo_ref):
            success, _ = self._run_command(f'git pull origin "{self.repo_ref}"')
            return success

        self._log(f"Using detached/tag/SHA ref without pull: {self.repo_ref}", "info")
        return True
    
    def _get_state_file_path(self) -> str:
        """
        Determine where to store state file.
        For Windows Sandbox support, use the folder where the installer is running from
        (which is the mapped folder that persists across Sandbox reboots).
        """
        # Get the directory where the installer executable is running from
        if getattr(sys, 'frozen', False):
            # Running as compiled executable
            installer_dir = os.path.dirname(sys.executable)
            self._log(f"[State] Running as frozen exe from: {installer_dir}", "info")
        else:
            # Running as script
            installer_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
            self._log(f"[State] Running as script from: {installer_dir}", "info")
        
        # Check if this looks like a Desktop/mapped folder
        # (Desktop path or any folder that's likely to persist)
        if 'Desktop' in installer_dir or 'ToSign' in installer_dir:
            # Use the installer's folder for state (Sandbox-friendly)
            state_path = os.path.join(installer_dir, "install_state.json")
            self._log(f"[State] Using Sandbox-friendly state path: {state_path}", "info")
            return state_path
        else:
            # Default: use INSTALL_DIR
            state_path = os.path.join(self.INSTALL_DIR, "install_state.json")
            self._log(f"[State] Using default state path: {state_path}", "info")
            return state_path
    
    def cancel(self):
        """Cancel the installation."""
        self.cancelled = True
    
    def _log(self, message: str, level: str = "info"):
        """Log a message."""
        if self._log_callback:
            self._log_callback(message, level)
    
    def _update_progress(self, step: InstallStep, status: str):
        """Update progress."""
        if self._progress_callback:
            self._progress_callback(step, status)
    
    @staticmethod
    def _decode(data: bytes) -> str:
        """Decode a command's output. wsl.exe writes UTF-16, everything else
        the console code page. Never raises: a byte outside the code page (as
        in winget's progress bar) must not turn a success into a failure.
        """
        if b'\x00' in data:
            return data.decode('utf-16-le', errors='replace').lstrip('\ufeff')
        return data.decode(locale.getpreferredencoding(False), errors='replace')

    def _run_command(self, cmd: str, shell: bool = True, timeout: int = 300) -> tuple:
        """Run a command and return (success, output)."""
        try:
            # No keyboard: a command that asks a question must not wait for an
            # answer nobody can give (this window has no console).
            process = subprocess.Popen(
                cmd,
                shell=shell,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Stop the programs the command started as well. While one of
                # them lives, it holds the pipes and the wait never ends.
                if sys.platform == 'win32':
                    subprocess.run(f'taskkill /T /F /PID {process.pid}', shell=True,
                                   stdin=subprocess.DEVNULL, capture_output=True)
                process.kill()
                return False, "Command timed out"
            return process.returncode == 0, self._decode(stdout) + self._decode(stderr)
        except Exception as e:
            return False, str(e)
    
    def _check_command(self, cmd: str) -> bool:
        """Check if a command exists."""
        try:
            result = subprocess.run(
                f"where {cmd}",
                shell=True,
                capture_output=True,
                timeout=10
            )
            return result.returncode == 0
        except:
            return False
    
    def _check_winget(self) -> bool:
        """Check if winget is available and functional."""
        try:
            # Not just check if command exists, but verify it actually works
            result = subprocess.run(
                'winget --version',
                shell=True, capture_output=True, text=True, timeout=10
            )
            # WinGet returns version like "v1.x.xxxxx"
            return result.returncode == 0 and result.stdout.strip().startswith('v')
        except:
            return False

    # =========================================================================
    # Docker / Virtualization Detection Helpers
    # =========================================================================

    def _check_virtualization_enabled(self) -> bool:
        """Check if hardware virtualization is enabled.

        A running hypervisor (Hyper-V, WSL2, or the memory protection that many
        Windows 11 computers have on from the factory) hides the processor's
        virtualization support from Windows, so VirtualizationFirmwareEnabled
        is then False. The hypervisor itself is the proof that it is enabled.

        Uses PowerShell Get-CimInstance (<1s) instead of 'systeminfo' (10-30s).
        Falls back to systeminfo if PowerShell fails.
        """
        success, output = self._run_command(
            'powershell -Command "(Get-CimInstance Win32_ComputerSystem).HypervisorPresent; '
            '(Get-CimInstance Win32_Processor).VirtualizationFirmwareEnabled"'
        )
        if success and output.strip():
            # One line for the hypervisor and one for each processor
            return 'true' in output.lower().split()

        # Fallback: try systeminfo if PowerShell fails (e.g., restricted policy)
        success, output = self._run_command("systeminfo")
        if success:
            if 'a hypervisor has been detected' in output.lower():
                return True
            for line in output.split('\n'):
                if 'virtualization' in line.lower() and 'firmware' in line.lower():
                    return 'yes' in line.lower()

        return False  # Assume disabled if can't determine

    def _check_architecture(self) -> str:
        """Detect CPU architecture. Returns 'x64', 'ARM64', or 'Unknown'.

        Rancher Desktop may not work well on ARM64 (Surface Pro X, Snapdragon).
        """
        success, output = self._run_command(
            'powershell -Command "$env:PROCESSOR_ARCHITECTURE"'
        )
        if success:
            arch = output.strip().upper()
            if 'ARM' in arch:
                return 'ARM64'
            if 'AMD64' in arch or 'X86' in arch:
                return 'x64'
        return 'Unknown'

    def _get_computer_manufacturer(self) -> str:
        """Detect computer manufacturer for personalized BIOS help.

        Uses PowerShell Get-CimInstance instead of deprecated 'wmic' command
        (wmic removed since Windows 10 21H1).
        """
        success, output = self._run_command(
            'powershell -Command "(Get-CimInstance Win32_ComputerSystem).Manufacturer"'
        )
        if success:
            manufacturer = output.strip().lower()
            if 'dell' in manufacturer: return 'Dell'
            if 'hp' in manufacturer or 'hewlett' in manufacturer: return 'HP'
            if 'lenovo' in manufacturer: return 'Lenovo'
            if 'asus' in manufacturer: return 'ASUS'
            if 'acer' in manufacturer: return 'Acer'
            if 'microsoft' in manufacturer: return 'Microsoft'
            if 'samsung' in manufacturer: return 'Samsung'
            if 'lg' in manufacturer: return 'LG'
            if 'huawei' in manufacturer: return 'Huawei'
            if 'msi' in manufacturer: return 'MSI'
        return 'Unknown'

    def _check_wsl2_enabled(self) -> bool:
        """Check if WSL2 is installed and enabled."""
        if not self._check_command("wsl"):
            return False
        success, output = self._run_command("wsl --status")
        # The words are translated on a non-English Windows, the number isn't
        return success and re.search(r'[:\uff1a]\s*2\s*$', output, re.MULTILINE) is not None

    def _install_wsl2(self) -> bool:
        """Install WSL2 without a Linux distribution: Rancher Desktop brings its own."""
        for cmd in ("wsl --install --no-distribution",
                    "wsl --install --no-launch"):  # Older Windows 10 lacks the first option
            success, output = self._run_command(cmd, timeout=900)
            if success:
                return True
        self._log(f"WSL2 installation reported: {output.strip()[-300:]}", "warning")
        return False

    def _check_docker_desktop_installed(self) -> bool:
        """Check if Docker Desktop is installed via file paths and registry.

        File paths alone miss non-standard installs, so we also check the registry.
        """
        paths = [
            os.path.expandvars(r"%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Docker\Docker Desktop.exe"),
        ]
        if any(os.path.exists(p) for p in paths):
            return True

        # Check Windows Registry for non-standard install locations
        try:
            success, output = self._run_command(
                r'reg query "HKLM\SOFTWARE\Docker Inc.\Docker" /v Version 2>nul'
            )
            if success and 'Version' in output:
                return True
            success, output = self._run_command(
                r'reg query "HKCU\SOFTWARE\Docker Inc.\Docker Desktop" 2>nul'
            )
            if success:
                return True
        except Exception:
            pass

        return False

    def _check_podman_installed(self) -> bool:
        """Check if Podman is installed and working."""
        success, _ = self._run_command("podman ps")
        if success:
            return True
        return self._check_command("podman")

    def _setup_podman_docker_compat(self) -> bool:
        """Ensure Podman works with 'docker compose' commands.

        A simple batch alias is NOT enough — Podman does not natively support
        the 'docker compose' CLI plugin syntax. We validate actual compose support.
        """
        # Check if 'docker' command points to podman (podman-docker package)
        success, output = self._run_command("docker --version")
        if success and 'podman' in output.lower():
            compose_ok, _ = self._run_command("docker compose version")
            if compose_ok:
                self._log("Podman-docker compatibility configured (with compose)", "success")
                return True
            else:
                self._log("Podman-docker alias found but 'docker compose' not working", "warning")

        # Check if docker command exists independently (user has both)
        if self._check_command("docker"):
            compose_ok, _ = self._run_command("docker compose version")
            if compose_ok:
                self._log("Docker command available with compose support", "success")
                return True

        # Check if podman-compose is installed (insufficient for our needs)
        if self._check_command("podman-compose"):
            self._log("podman-compose found, but app requires 'docker compose' syntax", "warning")
            self._log("Install podman-docker package for full compatibility", "info")
            return False

        self._log("Podman found but docker-compose compatibility not available", "warning")
        self._log("Install 'podman-docker' package for full Docker API compatibility", "info")
        self._log("Or install Docker Desktop / Rancher Desktop instead", "info")
        return False

    def _download_file(self, url: str, dest: str) -> bool:
        """Download a file from URL with progress feedback."""
        try:
            self._log(f"Downloading {url}...")
            # Create SSL context that doesn't verify certificates
            import ssl
            ssl_context = ssl.create_default_context()
            ssl_context.check_hostname = False
            ssl_context.verify_mode = ssl.CERT_NONE
            
            # Download with custom SSL context and chunked reading
            import urllib.request
            
            # Set a socket timeout (60s read timeout)
            import socket
            socket.setdefaulttimeout(60)
            
            with urllib.request.urlopen(url, context=ssl_context) as response:
                total_size = int(response.info().get('Content-Length', 0))
                block_size = 8192  # 8KB buffer
                downloaded = 0
                last_log_time = time.time()
                
                with open(dest, 'wb') as out_file:
                    while True:
                        buffer = response.read(block_size)
                        if not buffer:
                            break
                        
                        out_file.write(buffer)
                        downloaded += len(buffer)
                        
                        # Log progress every 5 seconds or 10MB
                        current_time = time.time()
                        if current_time - last_log_time > 5:
                            mb_downloaded = downloaded / (1024 * 1024)
                            if total_size > 0:
                                mb_total = total_size / (1024 * 1024)
                                pct = int((downloaded / total_size) * 100)
                                self._log(f"Downloading... {pct}% ({mb_downloaded:.1f} / {mb_total:.1f} MB)", "info")
                            else:
                                self._log(f"Downloading... {mb_downloaded:.1f} MB", "info")
                            last_log_time = current_time
                            
            self._log("Download complete", "success")
            return True
        except Exception as e:
            self._log(f"Download failed: {e}", "error")
            return False
    
    def _bootstrap_winget(self) -> bool:
        """
        Install WinGet if not available.
        For Windows Sandbox or clean Windows installs where WinGet is missing.
        Uses official dependencies bundle from WinGet GitHub releases.
        """
        # Check first - if already installed, skip
        if self._check_winget():
            self._log("WinGet already available", "success")
            return True
        
        self._log("WinGet not found, bootstrapping...", "info")
        temp_dir = os.path.join(os.environ.get('TEMP', 'C:\\Temp'), 'winget_bootstrap')
        os.makedirs(temp_dir, exist_ok=True)
        
        try:
            import zipfile
            
            # Step 1: Download official WinGet dependencies bundle
            # This contains VCLibs, VCLibs.UWPDesktop, and WindowsAppRuntime
            self._log("Downloading WinGet dependencies bundle...", "info")
            deps_url = "https://github.com/microsoft/winget-cli/releases/download/v1.12.460/DesktopAppInstaller_Dependencies.zip"
            deps_zip_path = os.path.join(temp_dir, "Dependencies.zip")
            
            if not self._download_file(deps_url, deps_zip_path):
                self._log("Failed to download dependencies bundle", "error")
                return False
            
            # Step 2: Extract and install all x64 appx files from the bundle
            deps_extract_dir = os.path.join(temp_dir, "deps")
            with zipfile.ZipFile(deps_zip_path, 'r') as z:
                z.extractall(deps_extract_dir)
            
            # Find and install all x64 appx files
            x64_dir = os.path.join(deps_extract_dir, "x64")
            if os.path.exists(x64_dir):
                for appx_file in os.listdir(x64_dir):
                    if appx_file.endswith('.appx'):
                        appx_path = os.path.join(x64_dir, appx_file)
                        self._log(f"Installing {appx_file}...", "info")
                        result = subprocess.run(
                            f'powershell -Command "Add-AppxPackage -Path \'{appx_path}\'"',
                            shell=True, capture_output=True, text=True, timeout=120
                        )
                        if result.returncode == 0:
                            self._log(f"Installed {appx_file}", "success")
                        else:
                            # Log but continue - some may already exist
                            self._log(f"Warning for {appx_file}: {result.stderr[:100]}", "warning")
            
            # Wait for Windows to register packages
            time.sleep(3)
            
            # Step 3: Download and install WinGet itself
            self._log("Installing WinGet...", "info")
            winget_url = "https://github.com/microsoft/winget-cli/releases/download/v1.12.460/Microsoft.DesktopAppInstaller_8wekyb3d8bbwe.msixbundle"
            winget_path = os.path.join(temp_dir, "Microsoft.DesktopAppInstaller.msixbundle")
            
            if self._download_file(winget_url, winget_path):
                result = subprocess.run(
                    f'powershell -Command "Add-AppxPackage -Path \'{winget_path}\'"',
                    shell=True, capture_output=True, text=True, timeout=180
                )
                if result.returncode != 0:
                    self._log(f"WinGet install error: {result.stderr}", "warning")
                else:
                    self._log("WinGet package installed", "success")
            
            # Refresh PATH
            self._refresh_path()
            
            # Give Windows time to register
            time.sleep(3)
            
            # Verify installation
            if self._check_winget():
                self._log("WinGet bootstrapped successfully!", "success")
                return True
            else:
                self._log("WinGet bootstrap completed but verification failed", "warning")
                return False
                
        except Exception as e:
            self._log(f"WinGet bootstrap failed: {e}", "error")
            return False
        finally:
            # Cleanup temp files
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except:
                pass
    
    def _install_with_winget(self, package_id: str, name: str) -> bool:
        """Install a package with winget."""
        self._log(f"Installing {name}...")
        
        cmd = f'winget install {package_id} --silent --accept-package-agreements --accept-source-agreements'
        success, output = self._run_command(cmd)
        
        if success or "already installed" in output.lower():
            self._log(f"{name} installed successfully", "success")
            return True
        else:
            self._log(f"Failed to install {name}", "error")
            return False
    
    def _refresh_path(self):
        """Refresh PATH environment variable."""
        # Get updated PATH from registry
        try:
            import winreg

            paths = []
            for root, key_name in (
                (winreg.HKEY_CURRENT_USER, r"Environment"),
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            ):
                try:
                    with winreg.OpenKey(root, key_name, 0, winreg.KEY_READ) as key:
                        value, _ = winreg.QueryValueEx(key, "Path")
                except FileNotFoundError:
                    continue  # A new user can have no PATH of their own
                # The registry holds %SystemRoot%\system32 and the like. Left as
                # they are, Windows finds neither its own tools nor winget.
                paths.append(os.path.expandvars(value))

            if paths:
                os.environ['PATH'] = ";".join(paths)
        except Exception as e:
            self._log(f"Could not refresh PATH: {e}", "warning")

    # =========================================================================
    # State Management & Reboot Handling
    # =========================================================================

    def _save_state(self, stage: str, resume_from_step: Optional[int] = None):
        """Save installation state to JSON with version and timestamp."""
        state = {
            "Stage": stage,
            "InstallDir": self.INSTALL_DIR,
            "Timestamp": time.time(),
            "InstallerVersion": self.INSTALLER_VERSION
        }
        if resume_from_step is not None:
            state["ResumeFromStep"] = resume_from_step
        try:
            with open(self.state_file, 'w') as f:
                json.dump(state, f, indent=2)
            resume_msg = f", ResumeFromStep={resume_from_step}" if resume_from_step is not None else ""
            self._log(f"[State] Saved state: Stage={stage}, Version={self.INSTALLER_VERSION}{resume_msg}", "info")
            self._log(f"[State] State file: {self.state_file}", "info")
        except Exception as e:
            self._log(f"[State] Failed to save state: {e}", "warning")

    def _load_state(self) -> dict:
        """
        Load installation state with validation.
        Returns empty dict if:
        - No state file exists
        - State file is too old (> STATE_MAX_AGE_HOURS)
        - State file was created by different installer version
        """
        self._log(f"[State] Looking for state file at: {self.state_file}", "info")
        
        if not os.path.exists(self.state_file):
            self._log("[State] No state file found - fresh install", "info")
            return {}
        
        try:
            with open(self.state_file, 'r') as f:
                state = json.load(f)
            
            self._log(f"[State] Found state file: {state}", "info")
            
            # Check timestamp - ignore stale state files
            timestamp = state.get("Timestamp", 0)
            age_hours = (time.time() - timestamp) / 3600
            if age_hours > self.STATE_MAX_AGE_HOURS:
                self._log(f"[State] State file is {age_hours:.1f} hours old (max {self.STATE_MAX_AGE_HOURS}h) - ignoring", "warning")
                self._clear_state()
                return {}
            
            # Check version - only resume if versions match
            state_version = state.get("InstallerVersion", "unknown")
            if state_version != self.INSTALLER_VERSION:
                self._log(f"[State] State file from different installer version ({state_version} != {self.INSTALLER_VERSION}) - ignoring", "warning")
                self._clear_state()
                return {}
            
            self._log(f"[State] Valid state file found: Stage={state.get('Stage')}, Age={age_hours:.1f}h", "success")
            return state
            
        except Exception as e:
            self._log(f"[State] Failed to load state file: {e}", "warning")
            return {}
    
    def check_resume_state(self) -> Optional[dict]:
        """
        Check if a valid resume state exists. For GUI to call on startup.
        Returns state dict if valid resume is available, None otherwise.
        """
        state = self._load_state()
        if state and state.get("Stage") == "PostReboot":
            return state
        return None

    def _clear_state(self):
        """Clear state and remove scheduled task."""
        if os.path.exists(self.state_file):
            try:
                os.remove(self.state_file)
            except:
                pass
        
        # Remove scheduled task
        subprocess.run(
            'C:\\Windows\\System32\\schtasks.exe /delete /tn "PGVectorRAGIndexer_Resume" /f',
            shell=True,
            capture_output=True
        )

    def request_reboot(self, resume_from_step: int = 5):
        """Register resume task and signal reboot requirement."""
        self._log("Scheduling resume after reboot...", "info")
        
        # 1. Save state
        self._save_state("PostReboot", resume_from_step=resume_from_step)
        
        # 2. Register Scheduled Task (Legacy Parity)
        # We need to find where the current python/installer is running from
        # If running from compiled .exe, sys.executable is the exe.
        # If running from script, it's python.exe
        
        executable = sys.executable
        script_args = ""
        
        if not getattr(sys, 'frozen', False):
            # We are running as script
            script_path = os.path.abspath(sys.argv[0])
            executable = sys.executable
            # We assume we are in venv or global python
            script_args = f'"{script_path}"'
        
        # Construct command: Run the installer with --resume flag (handled by GUI wrapper logic mostly, 
        # but logic class just prepares the environment)
        # Actually, the legacy script used arguments.
        # Here, we just want to run the installer executable again.
        
        cmd = f'"{executable}" {script_args}'
        
        # Create scheduled task "PGVectorRAGIndexer_Resume"
        # /sc onlogon /rl highest (if admin) - but installer might be user mode.
        # Legacy used Register-ScheduledTask. schtasks is the cli equivalent.
        
        schtasks_cmd = (
            f'C:\\Windows\\System32\\schtasks.exe /create /tn "PGVectorRAGIndexer_Resume" '
            f'/tr "\\"{executable}\\" {script_args}" '
            f'/sc onlogon /f'
        )
        
        res = subprocess.run(schtasks_cmd, shell=True, capture_output=True, text=True)
        if res.returncode != 0:
            self._log(f"Warning: Could not schedule resume task: {res.stderr}", "warning")
            # Fallback: Registry Run key (User scope)
            try:
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE)
                winreg.SetValueEx(key, "PGVectorRAGIndexer_Resume", 0, winreg.REG_SZ, cmd)
                winreg.CloseKey(key)
                self._log("Added to Registry Run key instead.", "info")
            except Exception as e:
                self._log(f"Failed to set registry run key: {e}", "error")

        self.reboot_required = True

    @staticmethod
    def _rdctl_path() -> str:
        """Rancher Desktop's command line tool, or just its name if it isn't in the usual places."""
        for path in (
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
        ):
            if os.path.exists(path):
                return path
        return "rdctl"

    def _rancher_start_failed(self) -> bool:
        """True if Rancher Desktop runs but reports that its Linux part failed to start."""
        success, output = self._run_command(f'"{self._rdctl_path()}" api /v1/backend_state', timeout=30)
        return success and re.search(r'"vmState"\s*:\s*"ERROR"', output) is not None

    def _start_runtime_helper(self) -> bool:
        """
        Helper to start Rancher Desktop or Docker Desktop.
        Ported from parity with legacy installer.ps1
        """
        # 1. Try rdctl (Rancher Desktop CLI)
        rdctl_path = self._rdctl_path()

        # The app doesn't use Kubernetes, and downloading it makes the first
        # start much longer. Leave it alone where Rancher Desktop was already
        # in use: its owner may need it.
        options = ""
        # (Older versions keep their settings in APPDATA.)
        settings = (r"%LOCALAPPDATA%\rancher-desktop\settings.json", r"%APPDATA%\rancher-desktop\settings.json")
        if not any(os.path.exists(os.path.expandvars(path)) for path in settings):
            options = " --kubernetes.enabled=false"

        try:
            # Match legacy script behavior: explicitly set engine to moby
            self._log(f"Attempting to start Rancher Desktop via {rdctl_path}...")
            # Use Popen to launch DETACHED so we don't block main thread forever
            # But we need to use 'start' command
            cmd = f'"{rdctl_path}" start --container-engine.name moby{options}'
            subprocess.Popen(
                cmd, 
                shell=True,
                creationflags=subprocess.DETACHED_PROCESS if hasattr(subprocess, 'DETACHED_PROCESS') else 0x00000008
            )
            return True
        except Exception as e:
            self._log(f"Failed to run rdctl: {e}", "warning")

        # 2. Try locating executables directly (Windows Legacy Fallback)
        search_paths = [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\Rancher Desktop.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\Rancher Desktop.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe"),
        ]
        
        for exe_path in search_paths:
            if os.path.exists(exe_path):
                try:
                    self._log(f"Found runtime at {exe_path}, launching...")
                    subprocess.Popen(
                        f'"{exe_path}"',
                        shell=True,
                        creationflags=subprocess.DETACHED_PROCESS if hasattr(subprocess, 'DETACHED_PROCESS') else 0x00000008
                    )
                    return True
                except Exception as e:
                    self._log(f"Failed to launch {exe_path}: {e}", "error")
        
        return False
    
    # =========================================================================
    # Step 1: Check System
    # =========================================================================
    
    def _step_check_system(self) -> bool:
        """Check system requirements."""
        step = self.steps[0]
        self._update_progress(step, "Checking system requirements...")
        
        # Check Windows version
        import platform
        version = platform.version()
        self._log(f"Windows version: {version}")
        
        # Ensure WinGet is available (bootstrap if needed)
        self._update_progress(step, "Checking WinGet availability...")
        if not self._bootstrap_winget():
            self._log("WinGet unavailable - installation may fail", "warning")
        
        # Check available disk space
        try:
            import ctypes
            free_bytes = ctypes.c_ulonglong(0)
            ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                ctypes.c_wchar_p(os.environ.get('USERPROFILE', 'C:\\')),
                None, None, ctypes.pointer(free_bytes)
            )
            free_gb = free_bytes.value / (1024**3)
            self._log(f"Free disk space: {free_gb:.1f} GB")
            
            if free_gb < 5:
                self._log("Warning: Less than 5GB free space", "warning")
        except:
            pass
        
        return True
    
    # =========================================================================
    # Step 2: Install Python
    # =========================================================================
    
    def _step_install_python(self) -> bool:
        """Check/install Python."""
        step = self.steps[1]
        self._update_progress(step, "Checking Python installation...")
        
        # Check if Python is already installed
        if self._check_command("python"):
            success, output = self._run_command("python --version")
            if success and self._is_supported_python(output):
                self._log(f"Python already installed: {output.strip()}", "success")
                return True
            if success:
                self._log(f"{output.strip()} is too old for the app, installing a newer one", "info")
        
        # Try winget first
        if self._check_winget():
            self._update_progress(step, "Installing Python 3.11 via WinGet...")
            if self._install_with_winget("Python.Python.3.11", "Python 3.11"):
                self._refresh_path()
                return True
        
        # Fallback: Direct download
        self._log("WinGet unavailable, trying direct download...", "info")
        self._update_progress(step, "Installing Python 3.11 via direct download...")
        if self._install_python_direct():
            self._refresh_path()
            return True
        
        self._log("Python installation failed", "error")
        return False
    
    @staticmethod
    def _is_supported_python(version_output: str) -> bool:
        """The desktop app needs Python 3.10 or newer."""
        match = re.search(r'Python (\d+)\.(\d+)', version_output)
        return bool(match) and (int(match.group(1)), int(match.group(2))) >= (3, 10)

    def _install_python_direct(self) -> bool:
        """Install Python via direct download (fallback when WinGet unavailable)."""
        try:
            python_url = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe"
            temp_dir = os.path.join(os.environ.get('TEMP', 'C:\\Temp'), 'python_install')
            os.makedirs(temp_dir, exist_ok=True)
            installer_path = os.path.join(temp_dir, "python-3.11.9-amd64.exe")
            
            if not self._download_file(python_url, installer_path):
                return False
            
            # Silent install: user scope, add to PATH, include pip
            # IMPORTANT: Must include InstallLauncherAllUsers=0 to prevent hanging in quiet mode
            self._log("Running Python installer...", "info")
            cmd = f'"{installer_path}" /quiet InstallAllUsers=0 InstallLauncherAllUsers=0 PrependPath=1 Include_pip=1'
            
            # Run with progress feedback
            process = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
            # Wait with periodic progress updates (max 10 minutes)
            max_wait_seconds = 1800  # 30 min for Sandbox compatibility
            elapsed = 0
            while elapsed < max_wait_seconds:
                try:
                    process.wait(timeout=15)
                    break  # Process completed
                except subprocess.TimeoutExpired:
                    elapsed += 15
                    remaining = max_wait_seconds - elapsed
                    if remaining > 0:
                        self._log(f"Still installing Python... ({elapsed}s elapsed)", "info")
            
            if process.poll() is None:
                # Still running after timeout - kill it but check if Python installed anyway
                process.kill()
                self._log("Python installer timed out after 30 minutes", "warning")
                
                # Check if Python was actually installed despite timeout
                self._refresh_path()
                if self._check_command("python"):
                    self._log("Python appears to be installed despite timeout - continuing", "success")
                    try:
                        shutil.rmtree(temp_dir, ignore_errors=True)
                    except:
                        pass
                    return True
                else:
                    self._log("Python installation failed", "error")
                    return False
            
            # Cleanup
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except:
                pass
            
            # Refresh PATH and verify
            self._refresh_path()
            if self._check_command("python"):
                self._log("Python installed successfully via direct download", "success")
                return True
            else:
                self._log("Python installed but not found in PATH yet", "warning")
                return True  # May still work after PATH refresh
        except Exception as e:
            self._log(f"Python direct install failed: {e}", "error")
            return False
    
    # =========================================================================
    # Step 3: Install Git
    # =========================================================================
    
    def _step_install_git(self) -> bool:
        """Check/install Git."""
        step = self.steps[2]
        self._update_progress(step, "Checking Git installation...")
        
        # Check if Git is already installed
        if self._check_command("git"):
            success, output = self._run_command("git --version")
            if success:
                self._log(f"Git already installed: {output.strip()}", "success")
                return True
        
        # Try winget first
        if self._check_winget():
            self._update_progress(step, "Installing Git via WinGet...")
            if self._install_with_winget("Git.Git --scope user", "Git"):
                self._refresh_path()
                return True
        
        # Fallback: Direct download
        self._log("WinGet unavailable, trying direct download...", "info")
        self._update_progress(step, "Installing Git via direct download...")
        if self._install_git_direct():
            self._refresh_path()
            return True
        
        self._log("Git installation failed", "error")
        return False
    
    def _install_git_direct(self) -> bool:
        """Install Git via direct download (fallback when WinGet unavailable)."""
        try:
            # Git for Windows - silent installer
            git_url = "https://github.com/git-for-windows/git/releases/download/v2.47.1.windows.2/Git-2.47.1.2-64-bit.exe"
            temp_dir = os.path.join(os.environ.get('TEMP', 'C:\\Temp'), 'git_install')
            os.makedirs(temp_dir, exist_ok=True)
            installer_path = os.path.join(temp_dir, "Git-installer.exe")
            
            if not self._download_file(git_url, installer_path):
                return False
            
            # Silent install with PATH option
            self._log("Running Git installer...", "info")
            cmd = f'"{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /NOCANCEL /SP- /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS /COMPONENTS="icons,ext\\reg\\shellhere,assoc,assoc_sh"'
            
            # Run with progress feedback
            process = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
            # Wait with periodic progress updates (max 10 minutes)
            max_wait_seconds = 1800  # 30 min for Sandbox compatibility
            elapsed = 0
            while elapsed < max_wait_seconds:
                try:
                    process.wait(timeout=15)
                    break  # Process completed
                except subprocess.TimeoutExpired:
                    elapsed += 15
                    remaining = max_wait_seconds - elapsed
                    if remaining > 0:
                        self._log(f"Still installing Git... ({elapsed}s elapsed)", "info")
            
            if process.poll() is None:
                # Still running after timeout
                process.kill()
                self._log("Git installer timed out after 30 minutes", "error")
                return False
            
            # Cleanup
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except:
                pass
            
            # Refresh PATH and verify
            self._refresh_path()
            if self._check_command("git"):
                self._log("Git installed successfully via direct download", "success")
                return True
            else:
                self._log("Git installed but not found in PATH yet", "warning")
                return True  # May still work after PATH refresh
        except Exception as e:
            self._log(f"Git direct install failed: {e}", "error")
            return False
    
    # =========================================================================
    # Step 4: Install Docker
    # =========================================================================
    
    def _step_install_docker(self) -> bool:
        """Check/install Docker runtime (Docker Desktop, Rancher Desktop, or Podman).

        Detection order:
        1. docker ps works        -> already running, done
        2. Docker Desktop installed -> skip WSL2 check (supports Hyper-V backend)
        3. docker command exists   -> installed but not running, Step 5 will start it
        4. Rancher Desktop rdctl   -> installed, Step 5 will start it
        5. Podman + compose works  -> use Podman
        6. Nothing found -> pre-install checks (arch, virtualization, WSL2) -> install Rancher
        """
        step = self.steps[3]
        self._update_progress(step, "Checking Docker installation...")

        # 1. Docker already running?
        success, _ = self._run_command("docker ps")
        if success:
            self._log("Docker is already running", "success")
            return True

        # 2. Docker Desktop installed? (doesn't require WSL2 — can use Hyper-V)
        if self._check_docker_desktop_installed():
            self._log("Docker Desktop found (will be started in next step)", "success")
            return True  # Step 5 will start it

        # 3. Docker command exists but service not running
        if self._check_command("docker"):
            self._log("Docker installed (service not active)", "warning")
            self._log("Runtime will be started automatically in the next step.", "info")
            return True  # Continue, Step 5 will start it

        # 4. Rancher Desktop binary present (parity with legacy)
        rdctl_paths = [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
        ]
        for path in rdctl_paths:
            if os.path.exists(path):
                self._log(f"Rancher Desktop found at {path}", "success")
                return True

        # 5. Podman installed with working compose?
        if self._check_podman_installed():
            self._log("Podman found! Checking compose compatibility...", "info")
            if self._setup_podman_docker_compat():
                self._log("Podman is ready to use with docker commands", "success")
                return True
            else:
                self._log("Falling back to Rancher Desktop install...", "info")

        # 6. Nothing usable found — pre-install checks before downloading

        # 6a. Check CPU architecture (warn on ARM64)
        arch = self._check_architecture()
        if arch == 'ARM64':
            self._log("ARM64 (Windows on ARM) detected", "warning")
            self._log("Rancher Desktop has limited ARM64 support.", "warning")
            self._log("Consider installing Docker Desktop (ARM64 build) instead.", "info")

        # 6b. Check virtualization before attempting 700MB download
        if not self._check_virtualization_enabled():
            manufacturer = self._get_computer_manufacturer()
            bios_key, menu_path = self.BIOS_HELP.get(
                manufacturer, ('DEL or F2', 'look for Virtualization')
            )
            self._log("Hardware virtualization is disabled in BIOS", "warning")
            self._log(f"Your computer ({manufacturer}) needs a one-time BIOS change.", "warning")
            self._log(f"  1. Restart and press {bios_key} to enter BIOS", "info")
            self._log(f"  2. Navigate to: {menu_path}", "info")
            self._log(f"  3. Set to 'Enabled', then Save & Exit", "info")
            self._log(f"Full guide: www.ragvault.net/enable-virtualization.html#{manufacturer.lower()}", "info")
            # Store info for GUI dialog
            self.virtualization_failed = {
                'manufacturer': manufacturer,
                'bios_key': bios_key,
                'menu_path': menu_path,
            }
            return False

        # 6c. Check/install WSL2 (needed for Rancher Desktop)
        if not self._check_wsl2_enabled():
            if self.resumed_from_step == 4:
                # This restart was for WSL2. Asking for another one would go
                # round in circles, so go on and let Rancher Desktop try.
                self._log("Could not confirm that WSL2 is ready, continuing", "warning")
            else:
                self._log("Installing WSL2 (required for Docker)...", "info")
                self._install_wsl2()
                self.request_reboot(resume_from_step=4)
                return True  # State machine resumes after reboot

        # 7. Install Rancher Desktop via winget
        if self._check_winget():
            self._update_progress(step, "Installing Rancher Desktop (Docker)...")
            if self._install_with_winget("suse.RancherDesktop", "Rancher Desktop"):
                self._log("Rancher Desktop installed - restart required", "success")
                self._log("A system restart is required before Docker can start.", "warning")
                self.request_reboot()
                return True  # Will trigger reboot dialog

        # 8. WinGet failed or unavailable - try direct download
        self._log("WinGet unavailable or failed, trying direct download...", "warning")
        self._update_progress(step, "Installing Rancher Desktop via direct download...")
        if self._install_rancher_direct():
            self._log("Rancher Desktop installed via direct download", "success")
            self._log("A system restart is required before Docker can start.", "warning")
            self.request_reboot()
            return True  # Will trigger reboot dialog

        self._log("Failed to install Rancher Desktop", "error")
        self._log("Please install Docker Desktop or Rancher Desktop manually", "warning")
        return False
    
    def _install_rancher_direct(self) -> bool:
        """Install Rancher Desktop via direct download from GitHub."""
        try:
            # Download MSI from GitHub releases
            # Using a stable version URL (update version as needed)
            rancher_url = "https://github.com/rancher-sandbox/rancher-desktop/releases/download/v1.22.0/Rancher.Desktop.Setup.1.22.0.msi"
            
            temp_dir = os.path.join(os.environ.get('TEMP', 'C:\\Temp'), 'rancher_install')
            os.makedirs(temp_dir, exist_ok=True)
            installer_path = os.path.join(temp_dir, "Rancher.Desktop.Setup.msi")
            
            self._log("Downloading Rancher Desktop (~700MB, please wait)...", "info")
            if not self._download_file(rancher_url, installer_path):
                return False
            
            # Silent install MSI
            self._log("Running Rancher Desktop installer...", "info")
            cmd = f'msiexec /i "{installer_path}" /quiet /norestart'
            
            # Run with progress feedback (may take several minutes)
            process = subprocess.Popen(cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            
            # Wait with periodic progress updates (max 15 minutes for large install)
            max_wait_seconds = 900
            elapsed = 0
            while elapsed < max_wait_seconds:
                try:
                    process.wait(timeout=15)
                    break  # Process completed
                except subprocess.TimeoutExpired:
                    elapsed += 15
                    if elapsed < max_wait_seconds:
                        self._log(f"Still installing Rancher Desktop... ({elapsed}s elapsed)", "info")
            
            if process.poll() is None:
                # Still running after timeout
                process.kill()
                self._log("Rancher Desktop installer timed out after 15 minutes", "error")
                return False
            
            # Cleanup
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except:
                pass
            
            # Verify installation by checking for rdctl
            rdctl_paths = [
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
                os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
            ]
            for path in rdctl_paths:
                if os.path.exists(path):
                    self._log("Rancher Desktop installed successfully via direct download", "success")
                    return True
            
            self._log("Rancher Desktop installed but not found at expected path", "warning")
            return True  # May still work, installation location might differ
            
        except Exception as e:
            self._log(f"Direct Rancher Desktop installation failed: {e}", "error")
            return False
    
    # =========================================================================
    # Step 5: Start Container Runtime
    # =========================================================================
    
    def _step_start_runtime(self) -> bool:
        """Start Docker/Rancher Desktop."""
        step = self.steps[4]
        self._update_progress(step, "Starting container runtime...")

        # Rancher Desktop puts docker in PATH, but not for programs already running
        self._refresh_path()
        
        # Check if already running
        success, _ = self._run_command("docker ps")
        if success:
            self._log("Container runtime already active", "success")
            return True
            
        # Attempt to start
        if self._start_runtime_helper():
            self._update_progress(step, "Waiting for Docker to initialize...")
            
            # Wait up to 300 seconds (parity with legacy)
            start_time = time.time()
            last_log_time = start_time
            retries = 2
            while time.time() - start_time < 300:
                success, _ = self._run_command("docker ps")
                if success:
                    self._log("Docker is ready!", "success")
                    return True

                # The very first start can fail while Windows still sets up its
                # Linux part. Starting again helps; waiting doesn't.
                if retries and self._rancher_start_failed():
                    retries -= 1
                    self._log("Rancher Desktop didn't start correctly, starting it again...", "warning")
                    self._run_command(f'"{self._rdctl_path()}" shutdown', timeout=60)
                    self._start_runtime_helper()
                    start_time = time.time()
                
                # Log progress every 15 seconds
                current_time = time.time()
                if current_time - last_log_time >= 15:
                    elapsed = int(current_time - start_time)
                    self._log(f"Still waiting for Docker... ({elapsed}s elapsed)", "info")
                    last_log_time = current_time
                    
                time.sleep(5)
            
            self._log("Docker failed to become ready in time", "error")
            if self.resumed_from_step == 5:
                # Restarting didn't help, so don't ask for the same thing forever
                self._log("Open Rancher Desktop and wait until it says it is running. "
                          "The first start downloads files and can take several minutes. "
                          "Then click Retry.", "warning")
                return False
            self._log("Taking too long? A system restart might fix this.", "warning")
            self.request_reboot()
            return False
        else:
            # Runtime start failed -> Likely needs reboot (fresh install of Rancher)
            self._log("Could not start container runtime automatically.", "warning")
            self._log("A system restart is required to complete Docker setup.", "warning")
            self.request_reboot()
            return False

    # =========================================================================
    # Step 6: Setup Application
    # =========================================================================
    
    def _step_setup_application(self) -> bool:
        """Clone repo and setup application."""
        step = self.steps[5]
        self._update_progress(step, "Setting up application...")
        self._log_repo_ref()
        
        # Clone or update repository
        if os.path.exists(os.path.join(self.INSTALL_DIR, '.git')):
            self._log("Updating existing installation...")
            os.chdir(self.INSTALL_DIR)
            self._run_command("git reset --hard HEAD")
            success = self._checkout_repo_ref()
        else:
            if os.path.exists(self.INSTALL_DIR):
                self._log("Removing incomplete installation...")
                shutil.rmtree(self.INSTALL_DIR, ignore_errors=True)
            
            self._log("Cloning repository...")
            success, output = self._run_command(
                f'git clone https://github.com/{self.GITHUB_REPO}.git "{self.INSTALL_DIR}"'
            )
            if success:
                os.chdir(self.INSTALL_DIR)
                success = self._checkout_repo_ref()
        
        if not os.path.exists(self.INSTALL_DIR):
            self._log("Failed to clone repository", "error")
            return False

        if not success:
            self._log(f"Failed to prepare repository ref: {self.repo_ref}", "error")
            return False
        
        self._log("Repository ready", "success")
        os.chdir(self.INSTALL_DIR)
        
        # Create virtual environment
        venv_dir = os.path.join(self.INSTALL_DIR, "venv-windows")
        if not os.path.exists(venv_dir):
            self._update_progress(step, "Creating virtual environment...")
            success, _ = self._run_command(f"python -m venv venv-windows")
            if not success:
                self._log("Failed to create virtual environment", "error")
                return False
        
        self._log("Virtual environment ready", "success")
        
        # Install dependencies
        self._update_progress(step, "Installing Python dependencies...")
        pip_path = os.path.join(venv_dir, "Scripts", "pip.exe")
        success, _ = self._run_command(f'"{pip_path}" install -q -r requirements-desktop.txt')

        if not success:
            self._log("Warning: Some dependencies may have failed", "warning")
        else:
            self._log("Dependencies installed", "success")



        return True

    # =========================================================================
    # Step 7: Pull Docker Images
    # =========================================================================

    def _run_command_stream(self, cmd: str, shell: bool = True, output: Optional[list] = None) -> bool:
        """Run command and stream output to log (real-time feedback)."""
        try:
            process = subprocess.Popen(
                cmd,
                shell=shell,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
                encoding='utf-8', 
                errors='replace'
            )
            
            # Read line by line
            for line in process.stdout:
                cleaned_line = line.strip()
                if cleaned_line:
                    # Filter out purely progress bars if they look messy, 
                    # but typically docker output is fine.
                    self._log(cleaned_line, "info")
                    if output is not None:
                        output.append(cleaned_line)
            
            process.wait()
            return process.returncode == 0
        except Exception as e:
            self._log(f"Stream error: {e}", "error")
            return False

    # =========================================================================
    # Step 7: Pull Docker Images
    # =========================================================================

    def _step_pull_images(self) -> bool:
        """Pull Docker images to ensure they are up to date."""
        step = self.steps[6]
        self._update_progress(step, "Updating Docker images...")

        os.chdir(self.INSTALL_DIR)
        self._log_app_image()
        env_file = self._write_compose_env_file()
        compose_base = f'docker compose --file "docker-compose.yml" --env-file "{env_file}"'

        # We always run 'docker compose pull' now. 
        # Docker's internal logic will handle skipping if the digest matches, 
        # so this is efficient while ensuring we never skip a version update.
        self._log("Running 'docker compose pull' to ensure backend is up to date...", "info")
        self._log("(This will only download new data if an update is available)", "info")

        try:
            pulled = self._run_command_stream(f"{compose_base} pull")
            if not pulled:
                # Check if we at least have local images as a fallback
                app_ok, app_out = self._run_command(f"docker images -q {self.app_image}")
                db_ok, db_out = self._run_command("docker images -q pgvector/pgvector:pg16-trixie")
                if not (app_ok and app_out.strip() and db_ok and db_out.strip()):
                    self._log("Error: Could not pull images and no local images found.", "error")
                    return False
                self._log("Pull failed (offline?), but local images found. Proceeding...", "warning")

            self._log("Starting RagVault's server...", "info")
            if self._start_containers(compose_base):
                self._log("RagVault's server is running", "success")
            else:
                self._log("RagVault's server did not start. Restart the computer, open the app "
                          "and answer Yes when it asks to start the containers.", "warning")
            return True
        finally:
            try:
                os.remove(env_file)
            except OSError:
                pass

    def _restart_rancher(self) -> bool:
        """Restart Rancher Desktop and wait until Docker answers again."""
        self._run_command(f'"{self._rdctl_path()}" shutdown', timeout=120)
        time.sleep(5)
        self._start_runtime_helper()
        deadline = time.time() + 300
        while time.time() < deadline:
            time.sleep(10)
            if self._run_command("docker ps", timeout=30)[0]:
                return True
        return False

    def _start_containers(self, compose_base: str, attempts: int = 4) -> bool:
        """
        Start the containers, trying again when it fails.

        Rancher Desktop sometimes starts without translating the paths of shared
        folders. Docker then refuses them ("invalid volume specification"). That
        lasts until Rancher Desktop is started again.
        """
        for attempt in range(1, attempts + 1):
            output = []
            if self._run_command_stream(f"{compose_base} up -d", output=output):
                return True
            if attempt == attempts:
                break
            if "invalid volume specification" in "\n".join(output) and os.path.exists(self._rdctl_path()):
                self._log("Rancher Desktop can't share folders yet. Starting it again (about a minute)...", "info")
                self._restart_rancher()
            else:
                self._log("Not started yet. Trying again in 15 seconds...", "info")
                time.sleep(15)
        return False

    # =========================================================================
    # Step 8: Finalize
    # =========================================================================
    
    def _step_finalize(self) -> bool:
        """Create shortcuts and finalize installation."""
        step = self.steps[7]
        self._update_progress(step, "Creating desktop shortcuts...")

        # Create desktop shortcut for the app
        try:
            self._create_shortcut()
            self._log("Desktop shortcut created", "success")
        except Exception as e:
            self._log(f"Could not create shortcut: {e}", "warning")

        # Copy Setup .EXE into install dir and create shortcut for reinstallation
        try:
            self._install_setup_shortcut()
            self._log("Setup Wizard shortcut created", "success")
        except Exception as e:
            self._log(f"Could not create Setup Wizard shortcut: {e}", "warning")

        self._log("Installation complete!", "success")
        return True
    
    def _create_shortcut(self):
        """Create a desktop shortcut for the application."""
        try:
            from pathlib import Path

            desktop = Path.home() / "Desktop"
            if not desktop.exists():
                # Try OneDrive Desktop
                desktop = Path.home() / "OneDrive" / "Desktop"

            shortcut_path = desktop / "PGVectorRAGIndexer.lnk"
            target = os.path.join(self.INSTALL_DIR, "run_desktop_app.bat")

            # Use PowerShell to create shortcut
            ps_command = f'''
            $WshShell = New-Object -comObject WScript.Shell
            $Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
            $Shortcut.TargetPath = "{target}"
            $Shortcut.WorkingDirectory = "{self.INSTALL_DIR}"
            $Shortcut.Description = "PGVectorRAGIndexer - Semantic Document Search"
            $Shortcut.Save()
            '''

            subprocess.run(
                ["powershell", "-Command", ps_command],
                capture_output=True,
                timeout=30
            )
        except Exception as e:
            raise e

    def _install_setup_shortcut(self):
        """Copy the Setup .EXE into the install directory and create a desktop shortcut.

        This allows users to re-run the installer for upgrades or repairs
        without needing to re-download it.
        """
        from pathlib import Path

        # Locate the running Setup .EXE
        if getattr(sys, 'frozen', False):
            src_exe = sys.executable
        else:
            # Running as script — no .EXE to copy
            return

        dest_exe = os.path.join(self.INSTALL_DIR, "PGVectorRAGIndexer-Setup.exe")

        # Copy .EXE into install dir (skip if already there)
        src_path = os.path.abspath(src_exe)
        dest_path = os.path.abspath(dest_exe)
        if os.path.normcase(src_path) != os.path.normcase(dest_path):
            import shutil
            shutil.copy2(src_path, dest_path)
            self._log(f"Setup .EXE copied to {dest_exe}", "info")

        # Create desktop shortcut
        desktop = Path.home() / "Desktop"
        if not desktop.exists():
            desktop = Path.home() / "OneDrive" / "Desktop"

        shortcut_path = desktop / "PGVectorRAGIndexer Setup.lnk"
        ps_command = f'''
        $WshShell = New-Object -comObject WScript.Shell
        $Shortcut = $WshShell.CreateShortcut("{shortcut_path}")
        $Shortcut.TargetPath = "{dest_exe}"
        $Shortcut.WorkingDirectory = "{self.INSTALL_DIR}"
        $Shortcut.Description = "PGVectorRAGIndexer - Setup Wizard (Reinstall / Upgrade)"
        $Shortcut.Save()
        '''

        subprocess.run(
            ["powershell", "-Command", ps_command],
            capture_output=True,
            timeout=30
        )
    
    # =========================================================================
    # Main Run
    # =========================================================================
    
    # =========================================================================
    # Main Run
    # =========================================================================
    
    def run(self, progress_callback: Callable = None, log_callback: Callable = None) -> bool:
        """Run the full installation."""
        self.is_running = True
        self.cancelled = False
        self._progress_callback = progress_callback
        self._log_callback = log_callback
        
        # Define full sequence of steps
        steps_functions = [
            self._step_check_system,       # Step 1
            self._step_install_python,     # Step 2
            self._step_install_git,        # Step 3
            self._step_install_docker,     # Step 4 (Install binaries)
            self._step_start_runtime,      # Step 5 (Start & Wait)
            self._step_setup_application,  # Step 6
            self._step_pull_images,        # Step 7
            self._step_finalize,           # Step 8
        ]
        
        # Check for resume state
        state = self._load_state()
        start_index = 0
        
        if state and state.get("Stage") == "PostReboot":
            self._log("=" * 50, "info")
            self._log("RESUMING INSTALLATION AFTER RESTART", "success")
            self._log("=" * 50, "info")
            self._log(f"Previous install dir: {state.get('InstallDir')}", "info")
            resume_from_step = state.get("ResumeFromStep", 5)
            try:
                resume_from_step = int(resume_from_step)
            except (TypeError, ValueError):
                resume_from_step = 5
            resume_from_step = max(1, min(resume_from_step, len(steps_functions)))
            start_index = resume_from_step - 1
            self.resumed_from_step = resume_from_step
            if start_index > 0:
                self._log(f"Skipping Steps 1-{start_index}", "info")
            self._log(f"Starting from Step {resume_from_step}: {self.steps[start_index].name}", "info")
            # We'll clear state at end after success
        
        try:
            for i, step_func in enumerate(steps_functions):
                if i < start_index:
                    continue
                    
                if self.cancelled:
                    self._log("Installation cancelled by user", "warning")
                    return False
                
                # Check if reboot was requested by previous step
                if self.reboot_required:
                    # GUI will handle the actual dialog/exit
                    # We just stop processing steps here
                    return True 
                
                success = step_func()
                if not success:
                    # If step failed because it requested reboot, that's handled above next loop
                    if self.reboot_required:
                        return True
                    return False
            
            # If we got here, all steps finished
            self._clear_state()
            return True
            
        except Exception as e:
            self._log(f"Unexpected error: {e}", "error")
            return False
        finally:
            self.is_running = False
    
    def launch_app(self):
        """Launch the installed application."""
        run_script = os.path.join(self.INSTALL_DIR, "run_desktop_app.bat")
        if os.path.exists(run_script):
            subprocess.Popen(
                run_script,
                shell=True,
                cwd=self.INSTALL_DIR,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
        else:
            # Fallback: run directly
            python_path = os.path.join(self.INSTALL_DIR, "venv-windows", "Scripts", "python.exe")
            subprocess.Popen(
                [python_path, "-m", "desktop_app.main"],
                cwd=self.INSTALL_DIR,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )
