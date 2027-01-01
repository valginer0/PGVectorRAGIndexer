from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch

from desktop_app.utils.docker_manager import DockerManager


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_docker_manager_resolves_app_image_from_process_env(monkeypatch):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")
    manager = DockerManager(PROJECT_ROOT)

    assert manager._resolve_app_image() == "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"


def test_docker_manager_resolves_app_image_from_windows_user_env(monkeypatch):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    manager = DockerManager(PROJECT_ROOT)

    with patch.object(manager, "_read_windows_user_env", return_value="ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"):
        assert manager._resolve_app_image() == "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab"


def test_docker_manager_prefers_user_dev_image_over_stale_inherited_process_image(monkeypatch):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:feat-admin-console-write-ops")
    monkeypatch.delenv("PGVECTOR_REPO_REF", raising=False)
    manager = DockerManager(PROJECT_ROOT)

    def read_user_env(name):
        values = {
            "APP_IMAGE": "ghcr.io/valginer0/pgvectorragindexer:dev",
            "PGVECTOR_REPO_REF": "dev/v2",
        }
        return values.get(name, "")

    with patch.object(manager, "_read_windows_user_env", side_effect=read_user_env):
        assert manager._resolve_app_image() == "ghcr.io/valginer0/pgvectorragindexer:dev"


def test_docker_manager_keeps_explicit_process_image_when_process_ref_is_set(monkeypatch):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:feature-image")
    monkeypatch.setenv("PGVECTOR_REPO_REF", "feature/ref")
    manager = DockerManager(PROJECT_ROOT)

    def read_user_env(name):
        values = {
            "APP_IMAGE": "ghcr.io/valginer0/pgvectorragindexer:dev",
            "PGVECTOR_REPO_REF": "dev/v2",
        }
        return values.get(name, "")

    with patch.object(manager, "_read_windows_user_env", side_effect=read_user_env):
        assert manager._resolve_app_image() == "ghcr.io/valginer0/pgvectorragindexer:feature-image"


def test_docker_manager_ignores_stale_release_image_from_windows_user_env(monkeypatch):
    monkeypatch.delenv("APP_IMAGE", raising=False)
    manager = DockerManager(PROJECT_ROOT)

    with patch.object(manager, "_read_windows_user_env", return_value="ghcr.io/valginer0/pgvectorragindexer:2.14.4"):
        assert manager._resolve_app_image() == DockerManager._default_app_image()


def test_docker_manager_ignores_stale_release_image_inherited_from_windows_user_env(monkeypatch):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:2.14.4")
    manager = DockerManager(PROJECT_ROOT)

    with patch.object(manager, "_read_windows_user_env", return_value="ghcr.io/valginer0/pgvectorragindexer:2.14.4"):
        assert manager._resolve_app_image() == DockerManager._default_app_image()


def test_docker_manager_ignores_stale_release_image_from_process_env(monkeypatch):
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:2.14.4")
    manager = DockerManager(PROJECT_ROOT)

    with patch.object(manager, "_read_windows_user_env", return_value=""):
        assert manager._resolve_app_image() == DockerManager._default_app_image()


def test_run_compose_command_uses_env_file_and_cleans_up(monkeypatch, tmp_path):
    manager = DockerManager(tmp_path)
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")

    captured = {}

    def fake_run(cmd, cwd, capture_output, text, timeout):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["timeout"] = timeout
        env_file = Path(cmd[3])
        captured["env_file_exists_during_run"] = env_file.exists()
        captured["env_file_contents"] = env_file.read_text(encoding="utf-8")
        return CompletedProcess(cmd, 0, stdout="ok", stderr="")

    with patch("desktop_app.utils.docker_manager.subprocess.run", side_effect=fake_run):
        result = manager._run_compose_command(["pull"], timeout=300)

    assert result.returncode == 0
    assert captured["cmd"][:3] == ["docker", "compose", "--env-file"]
    assert captured["cmd"][4:] == ["pull"]
    assert captured["cwd"] == str(tmp_path)
    assert captured["timeout"] == 300
    assert captured["env_file_exists_during_run"] is True
    assert captured["env_file_contents"] == "APP_IMAGE=ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab\n"
    assert not Path(captured["cmd"][3]).exists()


def test_pull_images_uses_compose_env_file(monkeypatch, tmp_path):
    manager = DockerManager(tmp_path)
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")

    with patch.object(manager, "_run_compose_command", return_value=CompletedProcess(["docker"], 0, stdout="", stderr="")) as mock_run:
        success, message = manager.pull_images()

    assert success is True
    assert "updated successfully" in message
    mock_run.assert_called_once_with(["pull"], timeout=300)


def test_start_containers_force_pull_uses_compose_env_file(monkeypatch, tmp_path):
    manager = DockerManager(tmp_path)
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")

    statuses = [(False, False), (True, True), (True, True), (True, True), (True, True)]

    with patch.object(manager, "check_daemon_connection", return_value=(True, "")), \
         patch.object(manager, "pull_images", return_value=(True, "ok")) as mock_pull, \
         patch.object(manager, "get_container_status", side_effect=statuses), \
         patch.object(manager, "_run_compose_command", return_value=CompletedProcess(["docker"], 0, stdout="", stderr="")) as mock_run, \
         patch("desktop_app.utils.docker_manager.time.sleep", return_value=None):
        success, message = manager.start_containers(force_pull=True)

    assert success is True
    assert "Containers started successfully" in message
    mock_pull.assert_called_once_with()
    mock_run.assert_called_once_with(["up", "-d", "--force-recreate"], timeout=120)


def test_stop_containers_uses_compose_env_file(monkeypatch, tmp_path):
    manager = DockerManager(tmp_path)
    monkeypatch.setenv("APP_IMAGE", "ghcr.io/valginer0/pgvectorragindexer:debug-windows-license-org-tab")

    with patch.object(manager, "_run_compose_command", return_value=CompletedProcess(["docker"], 0, stdout="", stderr="")) as mock_run:
        success, message = manager.stop_containers()

    assert success is True
    assert message == "Containers stopped successfully"
    mock_run.assert_called_once_with(["down"], timeout=60)


def _start_with(manager, results, rdctl="rdctl.exe"):
    statuses = [(False, False)] + [(True, True)] * 10
    with patch.object(manager, "check_daemon_connection", return_value=(True, "")), \
         patch.object(manager, "get_container_status", side_effect=statuses), \
         patch.object(manager, "_rdctl_path", return_value=rdctl), \
         patch.object(manager, "start_runtime", return_value=(True, "")) as mock_start, \
         patch.object(manager, "_run_docker_command") as mock_docker, \
         patch.object(manager, "_run_compose_command", side_effect=results) as mock_run, \
         patch("desktop_app.utils.docker_manager.time.sleep", return_value=None):
        result = manager.start_containers()
    shutdowns = [call.args[0] for call in mock_docker.call_args_list]
    return result, mock_run.call_count, shutdowns, mock_start.call_count


REFUSED = CompletedProcess(["docker"], 1, stdout="", stderr="Error response from daemon: invalid volume specification: 'C:\\Users\\x'")
STARTED = CompletedProcess(["docker"], 0, stdout="", stderr="")


def test_rancher_is_restarted_when_a_folder_path_is_refused(tmp_path):
    (success, _), calls, shutdowns, starts = _start_with(DockerManager(tmp_path), [REFUSED, STARTED])

    assert success is True
    assert calls == 2
    assert shutdowns == [["rdctl.exe", "shutdown"]]
    assert starts == 1


def test_refused_folder_path_without_rancher_is_reported(tmp_path):
    (success, message), calls, shutdowns, _ = _start_with(DockerManager(tmp_path), [REFUSED], rdctl="")

    assert success is False
    assert "invalid volume specification" in message
    assert calls == 1
    assert shutdowns == []


def test_start_containers_reports_other_errors_at_once(tmp_path):
    failed = CompletedProcess(["docker"], 1, stdout="", stderr="port is already allocated")

    (success, message), calls, shutdowns, _ = _start_with(DockerManager(tmp_path), [failed])

    assert success is False
    assert "port is already allocated" in message
    assert calls == 1
    assert shutdowns == []


def test_slow_docker_is_explained(tmp_path):
    manager = DockerManager(tmp_path)
    with patch.object(manager, "_run_docker_command", side_effect=TimeoutExpired(["docker", "info"], 30)):
        connected, message = manager.check_daemon_connection()

    assert connected is False
    assert "wait a minute" in message
