"""
Docker container management for the desktop application.
"""

import subprocess
import logging
import time
import platform
import re
from typing import Optional, Tuple
from pathlib import Path
import os
import tempfile

logger = logging.getLogger(__name__)


class DockerManager:
    """Manages Docker containers for the application."""
    _IMAGE_REPO = "ghcr.io/valginer0/pgvectorragindexer"

    @staticmethod
    def _default_app_image() -> str:
        from desktop_app import __version__
        return f"{DockerManager._IMAGE_REPO}:{__version__}"
    
    def __init__(self, project_path: Path):
        """
        Initialize Docker manager.
        
        Args:
            project_path: Path to the project directory containing docker-compose.yml
        """
        self.project_path = project_path
        self.docker_compose_file = project_path / "docker-compose.yml"
        
        # Detect if running on Windows
        self.is_windows = platform.system() == "Windows"
        
        # Convert Windows path to WSL format for docker commands
        if self.is_windows:
            path_str = str(project_path)
            
            if path_str.startswith("\\\\wsl"):
                # Already a WSL path: \\wsl.localhost\Ubuntu\home\user\...
                # Convert to /home/user/...
                if "\\wsl.localhost\\Ubuntu\\" in path_str:
                    # Remove the \\wsl.localhost\Ubuntu\ prefix completely
                    wsl_part = path_str.replace("\\wsl.localhost\\Ubuntu\\", "")
                    # Convert backslashes and ensure single leading slash
                    self.wsl_project_path = "/" + wsl_part.replace("\\", "/").lstrip("/")
                else:
                    self.wsl_project_path = path_str.replace("\\", "/")
            else:
                # Windows path: C:\Users\... → /mnt/c/Users/...
                # Convert drive letter and backslashes
                if len(path_str) >= 2 and path_str[1] == ':':
                    drive = path_str[0].lower()
                    rest = path_str[2:].replace("\\", "/")
                    self.wsl_project_path = f"/mnt/{drive}{rest}"
                else:
                    self.wsl_project_path = path_str.replace("\\", "/")
        else:
            self.wsl_project_path = str(project_path)

    def _read_windows_user_env(self, name: str) -> str:
        if not self.is_windows:
            return ""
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

    @classmethod
    def _split_project_image(cls, image: str) -> Tuple[str, str]:
        image = image.strip()
        if ":" not in image:
            return image, ""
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

    def _resolve_app_image(self) -> str:
        default = self._default_app_image()
        env_val = os.environ.get("APP_IMAGE", "").strip()
        reg_val = self._read_windows_user_env("APP_IMAGE")

        if self._should_prefer_user_app_image(env_val, reg_val):
            logger.warning(
                "Ignoring inherited APP_IMAGE process value %s; using Windows user APP_IMAGE %s",
                env_val,
                reg_val,
            )
            env_val = ""

        if env_val:
            if self._is_stale_release_image_override(env_val, default):
                logger.warning(
                    "Ignoring stale APP_IMAGE environment value %s; using %s",
                    env_val,
                    default,
                )
                return default
            return env_val

        if reg_val:
            if self._is_stale_release_image_override(reg_val, default):
                logger.warning(
                    "Ignoring stale APP_IMAGE Windows user environment value %s; using %s",
                    reg_val,
                    default,
                )
                return default
            return reg_val

        return default

    def _run_compose_command(self, compose_args: list, timeout: int) -> subprocess.CompletedProcess:
        env_file_path = None
        try:
            app_image = self._resolve_app_image()
            logger.info("Backend image: %s", app_image)
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", prefix="pgvector-app-image-", suffix=".env", dir=str(self.project_path), delete=False) as handle:
                handle.write(f"APP_IMAGE={app_image}\n")
                env_file_path = handle.name

            cmd = ["docker", "compose", "--env-file", env_file_path] + compose_args
            return subprocess.run(
                cmd,
                cwd=str(self.project_path),
                capture_output=True,
                text=True,
                timeout=timeout
            )
        finally:
            if env_file_path:
                try:
                    os.remove(env_file_path)
                except OSError:
                    pass

    def _run_docker_command(self, cmd: list, **kwargs) -> subprocess.CompletedProcess:
        """
        Run a docker command, using WSL only for docker compose with path conversion.
        
        Args:
            cmd: Command list
            **kwargs: Additional arguments for subprocess.run
            
        Returns:
            CompletedProcess result
        """
        # Try to run docker directly first (works with Docker Desktop and Rancher Desktop on Windows)
        # Only use WSL for docker compose commands that need path conversion
        return subprocess.run(cmd, **kwargs)
    
    def is_docker_available(self) -> bool:
        """Check if Docker is installed and running."""
        try:
            result = self._run_docker_command(
                ["docker", "ps"],
                capture_output=True,
                text=True,
                timeout=5
            )
            return result.returncode == 0
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return False
    
    def get_container_status(self) -> Tuple[bool, bool]:
        """
        Get status of database and app containers.
        
        Returns:
            Tuple of (db_running, app_running)
        """
        try:
            result = self._run_docker_command(
                ["docker", "ps", "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                timeout=5
            )
            
            if result.returncode != 0:
                logger.warning(f"Docker ps failed: {result.stderr}")
                return False, False
            
            containers = result.stdout.strip().split('\n')
            logger.debug(f"Found containers: {containers}")
            
            db_running = 'vector_rag_db' in containers
            app_running = 'vector_rag_app' in containers
            
            logger.debug(f"Container status - DB: {db_running}, App: {app_running}")
            return db_running, app_running
            
        except subprocess.TimeoutExpired:
            logger.error("Timeout checking container status")
            return False, False
        except FileNotFoundError:
            logger.error("Docker command not found")
            return False, False
        except Exception as e:
            logger.error(f"Error checking container status: {e}")
            return False, False
    
    def check_daemon_connection(self) -> Tuple[bool, str]:
        """
        Check if we can actually talk to the Docker daemon.
        
        Returns:
            Tuple of (connected, error_message)
        """
        try:
            # Check for Docker info (requires active daemon)
            result = self._run_docker_command(
                ["docker", "info"],
                capture_output=True,
                text=True,
                timeout=30  # It can be slow just after an installation
            )
            
            if result.returncode == 0:
                return True, ""
            
            # Diagnose specific Windows pipe error
            error_output = result.stderr or ""
            
            # "The system cannot find the file specified" = Daemon not listening on pipe
            if "system cannot find the file" in error_output:
                return False, "Container runtime is not running.\n\nPlease start Rancher Desktop (or Docker Desktop) and wait for it to initialize."
            
            # Only report privilege error if it's actually "Access is denied"
            if "Access is denied" in error_output:
                return False, "Permission denied connecting to Docker daemon.\n\nPlease ensure your user is in the 'docker-users' group."
            
            return False, f"Docker daemon is not responsive: {error_output}"
            
        except FileNotFoundError:
            return False, "Docker executable not found. Please install Docker Desktop or Rancher Desktop."
        except subprocess.TimeoutExpired:
            return False, "The container runtime is busy and did not answer.\n\nPlease wait a minute and try again."
        except Exception as e:
            return False, f"Error checking Docker daemon: {str(e)}"

    def _rdctl_path(self) -> str:
        """Rancher Desktop's command line tool on Windows, or "" if it isn't installed."""
        if self.is_windows:
            for path in (
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
                os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\resources\resources\win32\bin\rdctl.exe"),
            ):
                if os.path.exists(path):
                    return path
        return ""

    def _restart_rancher(self) -> None:
        """Restart Rancher Desktop and wait until Docker answers again."""
        try:
            self._run_docker_command([self._rdctl_path(), "shutdown"], capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            logger.warning("Rancher Desktop did not shut down in time")
        time.sleep(5)
        self.start_runtime()
        for _ in range(30):
            time.sleep(10)
            if self.check_daemon_connection()[0]:
                return

    def start_runtime(self) -> Tuple[bool, str]:
        """
        Attempt to start the container runtime (Rancher Desktop or Docker Desktop).
        Uses logic from legacy installer.ps1.
        """
        logger.info("Attempting to start container runtime...")
        
        # 1. Try rdctl (Rancher Desktop CLI)
        # Check standard Windows paths for rdctl first (as per installer.ps1)
        rdctl_path = self._rdctl_path() or "rdctl" # Default to PATH
        
        try:
            # 'rdctl start' starts the app in the background
            # Match legacy script behavior: explicitly set engine to moby (docker)
            cmd = [rdctl_path, "start", "--container-engine", "moby"]
            
            # Use DETACHED process if on Windows to avoid blocking
            if self.is_windows:
                 subprocess.Popen(
                    cmd,
                    close_fds=True,
                    creationflags=subprocess.DETACHED_PROCESS if hasattr(subprocess, 'DETACHED_PROCESS') else 0x00000008, 
                    shell=False
                )
                 logger.info(f"Triggered Rancher Desktop start via {rdctl_path}")
                 return True, "Starting Rancher Desktop..."
            else:
                # Non-Windows fallback (e.g. Linux)
                result = self._run_docker_command(cmd, capture_output=True, text=True, timeout=10)
                if result.returncode == 0:
                     return True, "Starting Rancher Desktop..."

        except FileNotFoundError:
             logger.debug(f"rdctl not found at {rdctl_path}")
        except Exception as e:
            logger.warning(f"Failed to run rdctl: {e}")

        # 2. Try locating executables directly (Windows Legacy Fallback)
        if self.is_windows:
            search_paths = [
                # Rancher Desktop Main Executable
                os.path.expandvars(r"%LOCALAPPDATA%\Programs\Rancher Desktop\Rancher Desktop.exe"),
                os.path.expandvars(r"%PROGRAMFILES%\Rancher Desktop\Rancher Desktop.exe"),
                # Docker Desktop
                os.path.expandvars(r"%PROGRAMFILES%\Docker\Docker\Docker Desktop.exe"),
            ]
            
            for exe_path in search_paths:
                if os.path.exists(exe_path):
                    try:
                        logger.info(f"Found runtime at {exe_path}, launching...")
                        # Use Popen to launch DETACHED so we don't block
                        subprocess.Popen(
                            [exe_path],
                            close_fds=True,
                            creationflags=subprocess.DETACHED_PROCESS if hasattr(subprocess, 'DETACHED_PROCESS') else 0x00000008, 
                            shell=False
                        )
                        return True, f"Launching {Path(exe_path).stem}..."
                    except Exception as e:
                        logger.error(f"Failed to launch {exe_path}: {e}")
        
        return False, "Could not find Rancher Desktop or Docker Desktop executable."

    def pull_images(self, retries: int = 3, retry_delay: int = 10) -> Tuple[bool, str]:
        """
        Pull latest Docker images from the registry.
        Retries up to `retries` times with `retry_delay` seconds between attempts.

        Returns:
            Tuple of (success, message)
        """
        last_error = "Unknown error"
        for attempt in range(1, retries + 1):
            try:
                logger.info(f"Pulling latest Docker images (attempt {attempt}/{retries})...")
                result = self._run_compose_command(["pull"], timeout=300)

                if result.returncode == 0:
                    logger.info("Images pulled successfully")
                    return True, "Docker images updated successfully."

                last_error = (result.stderr or result.stdout or "Unknown error").strip()
                logger.warning(f"Pull attempt {attempt} failed: {last_error}")

            except subprocess.TimeoutExpired:
                last_error = "Timed out waiting for image download"
                logger.warning(f"Pull attempt {attempt} timed out")
            except Exception as e:
                last_error = str(e)
                logger.warning(f"Pull attempt {attempt} raised: {e}")

            if attempt < retries:
                logger.info(f"Retrying in {retry_delay}s...")
                time.sleep(retry_delay)

        logger.error(f"All {retries} pull attempts failed. Last error: {last_error}")
        return False, last_error

    def start_containers(self, force_pull: bool = False) -> Tuple[bool, str]:
        """
        Start Docker containers using docker-compose.
        
        Args:
            force_pull: If True, run 'docker compose pull' before starting.
            
        Returns:
            Tuple of (success, message)
        """
        try:
            # First, verify daemon connection
            connected, daemon_error = self.check_daemon_connection()
            
            if not connected:
                # If daemon is missing, try to start it automatically
                if "Container runtime is not running" in daemon_error:
                    logger.info("Daemon not running, attempting to start runtime...")
                    runtime_started, runtime_msg = self.start_runtime()
                    
                    if runtime_started:
                        # Wait for daemon to become ready
                        logger.info("Runtime launched, waiting for socket/pipe...")
                        daemon_ready = False
                        for i in range(20): # Wait up to 100s for backend to start
                            connected, _ = self.check_daemon_connection()
                            if connected:
                                daemon_ready = True
                                logger.info("Daemon connection established!")
                                break
                            time.sleep(5)
                            logger.info(f"Waiting for runtime... {(i+1)*5}s")
                        
                        if not daemon_ready:
                            return False, "Launched container runtime, but it is not responding yet.\n\nPlease wait for it to finish starting and try again."
                    else:
                        # Failed to auto-start
                        return False, "Container runtime is not running and could not be started automatically.\n\nPlease start Rancher Desktop manually."
                else:
                    return False, daemon_error

            # Optional: Pull latest images
            _pull_warning = ""
            if force_pull:
                logger.info("Forcing image pull before start...")
                pull_success, pull_msg = self.pull_images()
                if not pull_success:
                    logger.warning(f"Forced pull failed: {pull_msg}. Attempting to start with local images.")
                    _pull_warning = (
                        f"⚠ Could not download the latest image:\n{pull_msg}\n\n"
                        "Containers restarted on the locally cached image.\n"
                        "Please check your internet connection and try again.\n\n"
                    )

            # Check if containers are already running
            db_running, app_running = self.get_container_status()
            if db_running and app_running and not force_pull:
                logger.info("Containers are already running")
                return True, "Containers are already running and healthy!"
            
            logger.info("Starting Docker containers...")
            
            # Create the license folder first: on Linux, Docker would create it
            # owned by root, and then a license key could not be saved in it.
            try:
                (Path.home() / ".pgvector-license").mkdir(exist_ok=True)
            except OSError as e:
                logger.warning("Could not create the license folder: %s", e)

            # If force_pull, we should recreate them to pick up new images
            cmd = ["up", "-d"]
            if force_pull:
                cmd.append("--force-recreate")
            
            result = self._run_compose_command(cmd, timeout=120)
            for _ in range(2):
                # Rancher Desktop sometimes starts without translating the paths
                # of shared folders. That lasts until it is started again.
                if (result.returncode == 0 or not self._rdctl_path()
                        or "invalid volume specification" not in (result.stderr or "")):
                    break
                logger.warning(f"Docker refused a shared folder, restarting Rancher Desktop: {result.stderr}")
                self._restart_rancher()
                result = self._run_compose_command(cmd, timeout=120)
            
            if result.returncode == 0:
                # Wait for containers to be healthy (with retries)
                logger.info("Waiting for containers to become healthy...")
                max_retries = 18  # 18 * 5 = 90 seconds max (API needs time to start)
                for i in range(max_retries):
                    time.sleep(5)
                    db_running, app_running = self.get_container_status()
                    
                    if db_running and app_running:
                        logger.info("Containers are running, waiting for API...")
                        # Give API a bit more time to be ready
                        if i >= 3:  # After 15+ seconds, containers should be stable
                            logger.info("Containers started successfully")
                            return True, _pull_warning + "Containers started successfully!\n\nThe API should be ready shortly.\n\nIf the API status doesn't turn green, please wait another moment and click 'Refresh Status'."
                    
                    logger.info(f"Waiting... ({(i+1)*5}s)")
                
                # Final check
                db_running, app_running = self.get_container_status()
                if db_running and app_running:
                    return True, _pull_warning + "Containers are running!\n\nThe API may still be initializing.\nPlease wait a moment and click 'Refresh Status' in the main window."
                elif db_running:
                    return True, _pull_warning + "Database started. Application is still starting up.\n\nPlease wait a moment and click 'Refresh Status'."
                else:
                    return False, "Containers started but not healthy after 90 seconds.\n\nTry running: docker ps\nAnd check logs with: docker logs vector_rag_app"
            else:
                error_msg = result.stderr or "Unknown error"
                logger.error(f"Failed to start containers: {error_msg}")
                # Re-check daemon just in case it crashed during start
                connected, daemon_err_retry = self.check_daemon_connection()
                if not connected:
                     return False, daemon_err_retry
                
                return False, f"Failed to start containers: {error_msg}"
                
        except subprocess.TimeoutExpired:
            return False, "Timeout starting containers"
        except FileNotFoundError:
            return False, "Docker not found. Please install Docker Desktop."
        except Exception as e:
            logger.error(f"Error starting containers: {e}")
            return False, str(e)
    
    def stop_containers(self) -> Tuple[bool, str]:
        """
        Stop Docker containers.
        
        Returns:
            Tuple of (success, message)
        """
        try:
            logger.info("Stopping Docker containers...")
            
            result = self._run_compose_command(["down"], timeout=60)
            
            if result.returncode == 0:
                logger.info("Containers stopped successfully")
                return True, "Containers stopped successfully"
            else:
                error_msg = result.stderr or "Unknown error"
                logger.error(f"Failed to stop containers: {error_msg}")
                return False, f"Failed to stop containers: {error_msg}"
                
        except subprocess.TimeoutExpired:
            return False, "Timeout stopping containers"
        except Exception as e:
            logger.error(f"Error stopping containers: {e}")
            return False, str(e)
    
    def restart_containers(self) -> Tuple[bool, str]:
        """
        Restart Docker containers.
        
        Returns:
            Tuple of (success, message)
        """
        success, msg = self.stop_containers()
        if not success:
            return False, f"Failed to stop: {msg}"
        
        time.sleep(2)
        return self.start_containers()
    
    def get_logs(self, container_name: str = "vector_rag_app", lines: int = 100) -> str:
        """
        Get logs from a container.
        
        Args:
            container_name: Name of the container
            lines: Number of lines to retrieve
            
        Returns:
            Log output as string
        """
        try:
            result = self._run_docker_command(
                ["docker", "logs", "--tail", str(lines), container_name],
                capture_output=True,
                text=True,
                timeout=10
            )
            
            if result.returncode == 0:
                return result.stdout
            else:
                return f"Error getting logs: {result.stderr}"
                
        except subprocess.TimeoutExpired:
            return "Timeout getting logs"
        except Exception as e:
            return f"Error: {e}"
