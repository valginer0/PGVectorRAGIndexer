import base64
import subprocess

import pytest

from scripts import check_reviews

HEAD = "a" * 40
GEMINI_ANSWER = {
    "user": {"login": check_reviews.GEMINI},
    "performed_via_github_app": None,
    "body": "**Gemini review** of 1234567890, by a model\n\n<!-- gemini-review:1 -->\n",
}
LABEL = check_reviews.LABEL.format(7, HEAD)


@pytest.fixture
def github(monkeypatch):
    """One merged pull request, number 7, with both reviews of its last commit."""
    answers = {
        "files": "document_processor.py",
        "pulls": [{"number": 7, "merged_at": "x", "created_at": "2027-01-01", "head": {"sha": HEAD}}],
        "reviews": [{"user": {"login": check_reviews.CODEX}, "commit_id": HEAD}],
        "comments": [],
        "gemini": [GEMINI_ANSWER],
        "copy": LABEL + "\n\nthe patch",
    }

    def api(path):
        if "/git/blobs/" in path:
            return {"content": base64.b64encode(answers["copy"].encode()).decode()}
        if "/contents/review" in path:
            return [{"sha": "1", "type": "file"}, {"sha": "2", "type": "dir"}]
        if "/commits/" in path:
            return answers["pulls"]
        if path.startswith(check_reviews.GEMINI_REPO):
            return answers["gemini"]
        return answers["reviews" if "/reviews" in path else "comments"]

    monkeypatch.setattr(check_reviews, "api", api)
    monkeypatch.setattr(
        check_reviews, "run", lambda *c: "c1\n" if "rev-list" in c else "1\t1\t" + answers["files"] + "\n"
    )
    return answers


def missing():
    return " ".join(check_reviews.missing_reviews("v1", "HEAD"))


def test_both_reviews_of_the_last_commit_are_enough(github):
    assert missing() == ""


def test_codex_comment_without_findings_counts(github):
    github["reviews"] = []
    github["comments"] = [
        {"user": {"login": check_reviews.CODEX}, "body": f"**Reviewed commit:** `{HEAD[:10]}`"}
    ]
    assert missing() == ""


@pytest.mark.parametrize("change", [
    {"reviews": []},
    {"reviews": [{"user": {"login": check_reviews.CODEX}, "commit_id": "b" * 40}]},  # an older commit
    {"reviews": [{"user": {"login": "someone"}, "commit_id": HEAD}]},
])
def test_missing_openai_review_is_reported(github, change):
    github.update(change)
    assert "no OpenAI review" in missing() and "Gemini" not in missing()


@pytest.mark.parametrize("change", [
    {"gemini": []},
    {"gemini": [{**GEMINI_ANSWER, "body": "**Gemini review: not done**"}]},
    {"gemini": [{**GEMINI_ANSWER, "body": "**Gemini review** of 1234567890, cut off"}]},
    {"gemini": [{**GEMINI_ANSWER, "user": {"login": "someone"}}]},
    {"gemini": [{**GEMINI_ANSWER, "performed_via_github_app": {"slug": "claude"}}]},
    {"copy": check_reviews.LABEL.format(7, "b" * 40)},  # an older commit
])
def test_missing_gemini_review_is_reported(github, change):
    github.update(change)
    assert "no Gemini review" in missing() and "OpenAI" not in missing()


def test_code_without_a_pull_request_is_reported(github):
    github["pulls"] = []
    assert "belongs to no pull request" in missing()


@pytest.mark.parametrize("path", ["README.md", "VERSION", "docs/internal", "docs/internal/plan.png"])
def test_documents_need_no_review(github, path):
    github.update(files=path, reviews=[], gemini=[])
    assert missing() == ""


def test_a_new_version_number_needs_no_review(tmp_path):
    """A release can be started again after its version commit."""
    def git(*command):
        return subprocess.run(
            ["git", "-C", str(tmp_path), "-c", "user.name=a", "-c", "user.email=a", *command],
            check=True, stdout=subprocess.PIPE,
        )

    git("init", "-q")
    for text, expected in [
        ('__version__ = "1.0"\n', None),
        ('__version__ = "1.1"\n', []),
        ('__version__ = "1.2"\nprint()\n', ["app.py"]),
    ]:
        (tmp_path / "app.py").write_text(text)
        git("add", "-A")
        git("commit", "-q", "-m", "a")
        if expected is not None:
            assert check_reviews.changed_files("HEAD", tmp_path) == expected

    # A branch with documents only, started before the last change to the code
    git("checkout", "-q", "-b", "documents", "HEAD~1")
    (tmp_path / "Übersicht.md").write_text("a")
    git("add", "-A")
    git("commit", "-q", "-m", "a")
    git("checkout", "-q", "-")
    git("merge", "-q", "--no-ff", "--no-edit", "documents")
    assert check_reviews.changed_files("HEAD", tmp_path) == ["Übersicht.md"]


@pytest.mark.parametrize("script", ["release.sh", "release-lite.sh"])
def test_release_scripts_check_the_reviews_before_anything_else(script):
    with open(script, encoding="utf-8") as file:
        text = file.read()
    check = text.index("\npython3 scripts/check_reviews.py\n")
    assert "set -e" in text[:check]
    assert check < text.index("# Determine new version")
