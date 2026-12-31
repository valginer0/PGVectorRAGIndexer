"""Run the generated shell wrappers with an offline Git fixture and fake prerequisites."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
REPO_URL = "https://github.com/valginer0/PGVectorRAGIndexer.git"
WRAPPERS = ("install-linux.sh", "install.command")
TAG = "v9.8.7"
IMAGE = "ghcr.io/valginer0/pgvectorragindexer:9.8.7"
pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("bash") or not shutil.which("git"),
    reason="requires a Unix shell with Git",
)


def run(*args, cwd, env=None, check=True):
    return subprocess.run(
        args, cwd=cwd, env=env, check=check, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30,
    )


def executable(path, script):
    path.write_text(script, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def installer_case(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": f"url.{repo.as_uri()}.insteadOf",
        "GIT_CONFIG_VALUE_0": REPO_URL,
        "TMPDIR": str(tmp_path),
        "APP_IMAGE": "ghcr.io/valginer0/pgvectorragindexer:latest",
        "INSTALLER_FIXTURE": str(ROOT / "installer.sh"),
        "INSTALLER_TRACE": str(tmp_path / "trace"),
    }
    run("git", "init", "-b", "main", cwd=repo, env=env)
    run("git", "config", "user.name", "Fixture", cwd=repo, env=env)
    run("git", "config", "user.email", "fixture@example.invalid", cwd=repo, env=env)

    shutil.copy2(ROOT / "manage.sh", repo / "manage.sh")
    (repo / "VERSION").write_text("9.8.7\n")
    run("git", "add", ".", cwd=repo, env=env)
    run("git", "commit", "-m", "versioned tree", cwd=repo, env=env)
    run("git", "tag", "-a", TAG, "-m", TAG, cwd=repo, env=env)
    tagged = run("git", "rev-parse", "HEAD", cwd=repo, env=env).stdout.strip()

    (repo / "VERSION").write_text("9.9.0\n")
    run("git", "commit", "-am", "newer main tree", cwd=repo, env=env)
    run("git", "branch", "preview", cwd=repo, env=env)
    run("git", "switch", "preview", cwd=repo, env=env)
    (repo / "VERSION").write_text("9.9.1\n")
    run("git", "commit", "-am", "different preview tree", cwd=repo, env=env)
    run("git", "switch", "main", cwd=repo, env=env)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    env["PATH"] = str(bin_dir) + os.pathsep + env["PATH"]
    executable(bin_dir / "curl", """#!/bin/bash
set -euo pipefail
if [[ "$1" == "-fs" ]]; then
    exit 0
fi
[[ "$1" == "-fsSL" && "$3" == "-o" ]]
[[ "$2" == https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/*/installer.sh ]]
printf 'download %s\n' "$2" >> "$INSTALLER_TRACE"
cp "$INSTALLER_FIXTURE" "$4"
""")
    executable(bin_dir / "docker", """#!/bin/bash
set -euo pipefail
case $1 in
    ps|--version) exit 0 ;;
    compose)
        printf 'compose %s %s\n' "$APP_IMAGE" "$*" >> "$INSTALLER_TRACE"
        ;;
    *) exit 1 ;;
esac
""")
    executable(bin_dir / "uv", """#!/bin/bash
set -euo pipefail
case $1 in
    venv) mkdir -p venv/bin; touch venv/bin/activate ;;
    pip) exit 0 ;;
    *) exit 1 ;;
esac
""")
    executable(bin_dir / "python3", '''#!/bin/bash
set -euo pipefail
case $1 in
    --version) printf 'Python 3.11\n' ;;
    -m)
        [[ "$2" == desktop_app.main ]]
        printf 'launch %s\n' "$APP_IMAGE" >> "$INSTALLER_TRACE"
        ;;
    *) exit 1 ;;
esac
''')
    executable(bin_dir / "brew", "#!/bin/bash\nexit 1\n")
    return repo, env, tagged


def copy_wrappers(directory):
    for name in WRAPPERS:
        shutil.copy2(ROOT / name, directory / name)


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_generated_wrapper_installs_its_tag_and_image(tmp_path, installer_case, wrapper):
    _, env, tagged = installer_case
    copy_wrappers(tmp_path)
    run(sys.executable, str(ROOT / "scripts/pin_shell_installers.py"), TAG, cwd=tmp_path)
    install = tmp_path / "install"
    run(
        "bash", wrapper, "--install-dir", str(install), "--branch", "preview",
        cwd=tmp_path, env=env,
    )

    assert run("git", "rev-parse", "HEAD", cwd=install, env=env).stdout.strip() == tagged
    assert run("git", "branch", "--show-current", cwd=install, env=env).stdout.strip() == ""
    trace = Path(env["INSTALLER_TRACE"]).read_text().splitlines()
    assert trace[0] == f"download https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/{TAG}/installer.sh"
    assert [line.split()[-1] for line in trace[1:-1]] == ["pull", "down", "-d"]
    assert all(line.startswith(f"compose {IMAGE} ") for line in trace[1:-1])
    assert trace[-1] == f"launch {IMAGE}"
    assert not list(tmp_path.glob("pgvector-installer.*"))


def test_pinned_existing_checkout_uses_remote_tag_without_discarding_edits(tmp_path, installer_case):
    _, env, tagged = installer_case
    install = tmp_path / "install"
    run("git", "clone", REPO_URL, str(install), cwd=tmp_path, env=env)
    run("git", "tag", "-f", TAG, "HEAD", cwd=install, env=env)
    (install / "VERSION").write_text("local edits\n")
    args = (
        "bash", str(ROOT / "installer.sh"), "--release-tag", TAG,
        "--install-dir", str(install), "--no-run",
    )

    failed = run(*args, cwd=tmp_path, env=env, check=False)
    assert failed.returncode != 0
    assert "existing checkout has tracked changes" in failed.stdout
    assert (install / "VERSION").read_text() == "local edits\n"
    assert not Path(env["INSTALLER_TRACE"]).exists()

    run("git", "checkout", "--", "VERSION", cwd=install, env=env)
    run(*args, cwd=tmp_path, env=env)
    assert run("git", "rev-parse", "HEAD", cwd=install, env=env).stdout.strip() == tagged
    assert all(
        line.startswith(f"compose {IMAGE} ")
        for line in Path(env["INSTALLER_TRACE"]).read_text().splitlines()
    )


def test_unstamped_wrapper_honors_branch_and_retains_latest_image(tmp_path, installer_case):
    _, env, _ = installer_case
    copy_wrappers(tmp_path)
    install = tmp_path / "install"
    env["APP_IMAGE"] = "ghcr.io/valginer0/pgvectorragindexer:0.0.1"
    run(
        "bash", "install-linux.sh", "--install-dir", str(install), "--branch", "preview", "--no-run",
        cwd=tmp_path, env=env,
    )
    assert (install / "VERSION").read_text() == "9.9.1\n"
    trace = Path(env["INSTALLER_TRACE"]).read_text().splitlines()
    assert trace[0] == "download https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/installer.sh"
    assert all(line.startswith("compose ghcr.io/valginer0/pgvectorragindexer:latest ") for line in trace[1:])


def test_release_stamping_fails_if_either_marker_is_missing(tmp_path):
    copy_wrappers(tmp_path)
    (tmp_path / "install.command").write_text("#!/bin/bash\n")
    linux = tmp_path / "install-linux.sh"
    original = linux.read_bytes()
    result = run(
        sys.executable, str(ROOT / "scripts/pin_shell_installers.py"), TAG,
        cwd=tmp_path, check=False,
    )
    assert result.returncode != 0
    assert "install.command: expected exactly one DEFAULT_REPO_REF marker" in result.stdout
    assert linux.read_bytes() == original


@pytest.mark.parametrize("script", ["installer.sh", "bootstrap_desktop_app.sh"])
def test_branch_install_updates_after_history_rewrite(tmp_path, installer_case, script):
    repo, env, _ = installer_case
    install = tmp_path / "install"
    run("git", "clone", REPO_URL, str(install), cwd=tmp_path, env=env)
    (install / "my-notes.txt").write_text("keep me\n")
    (repo / "VERSION").write_text("9.9.5\n")
    run("git", "commit", "-a", "--amend", "-m", "rewritten main tree", cwd=repo, env=env)
    rewritten = run("git", "rev-parse", "HEAD", cwd=repo, env=env).stdout.strip()

    source = (ROOT / script).read_text()
    if script == "installer.sh":
        run("bash", str(ROOT / script), "--install-dir", str(install), "--no-run", cwd=tmp_path, env=env)
    else:
        start = source.index("# Clone or update repository")
        end = source.index("\nfi\n", source.index("Pull failed, removing")) + 4
        update = 'set -e\nBRANCH=main GITHUB_REPO=valginer0/PGVectorRAGIndexer\n' + source[start:end]
        run("bash", "-c", update, cwd=tmp_path, env={**env, "INSTALL_DIR": str(install)})

    assert run("git", "rev-parse", "HEAD", cwd=install, env=env).stdout.strip() == rewritten
    assert (install / "my-notes.txt").read_text() == "keep me\n"
