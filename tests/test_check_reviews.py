import base64
import subprocess

import pytest

from scripts import check_reviews

HEAD = "a" * 40
GEMINI_ANSWER = {
    "user": {"login": check_reviews.GEMINI},
    "performed_via_github_app": None,
    "body": "**Gemini review** of 1234567890, by a model\n\n**Pull request 7: nothing left to fix.**\n\n<!-- gemini-review:1 -->\n",
}
LABEL = check_reviews.LABEL.format(7, HEAD)


@pytest.fixture
def github(monkeypatch):
    """One merged pull request, number 7, with both reviews of its last commit."""
    answers = {
        "files": "document_processor.py",
        "pulls": [{"number": 7, "merged_at": "x", "state": "open", "base": {"ref": "main"}, "created_at": "2027-01-01", "head": {"sha": HEAD}}],
        "reviews": [{"user": {"login": check_reviews.CODEX}, "commit_id": HEAD}],
        "comments": [],
        "findings": [
            {"id": 5, "user": {"login": check_reviews.CODEX}, "path": "a.py", "body": "Wrong"},
            {"id": 6, "user": {"login": "someone"}, "path": "a.py", "body": "Fixed", "in_reply_to_id": 5},
        ],
        "gemini": [GEMINI_ANSWER],
        "copy": LABEL + "\n\nthe patch\n\nOpenAI finding 5 on a.py",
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
        if path.endswith("/pulls/7"):
            return answers["pulls"][0]
        if "/pulls/7/comments" in path:
            return answers["findings"]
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


@pytest.mark.parametrize("line", [
    "Pull request 7: still to fix",
    "Pull request 17: nothing left to fix",
    "I can't say Pull request 7: nothing left to fix",
    "",
])
def test_findings_left_to_fix_are_reported(github, line):
    body = f"**Gemini review** of 1234567890, by a model\n\n{line}\n\n<!-- gemini-review:1 -->"
    github["gemini"] = [GEMINI_ANSWER, {**GEMINI_ANSWER, "body": body}]
    assert "nothing is left to fix" in missing()


def test_openai_finding_that_gemini_has_not_checked_is_reported(github):
    github["copy"] = LABEL + "\n\nthe patch"
    assert "has not checked OpenAI's findings [5]" in missing()


def test_copy_holds_findings_and_answers(github, monkeypatch, tmp_path):
    api = check_reviews.api
    monkeypatch.setattr(check_reviews, "api", lambda path: {
        "title": "A change", "head": {"sha": HEAD}, "base": {"ref": "main", "sha": "b"},
    } if path.endswith("/pulls/7") else api(path))
    check_reviews.copy(tmp_path, ["7"])
    github["copy"] = (tmp_path / "pull-7.patch").read_text(encoding="utf-8")
    assert "OpenAI finding 5 on a.py\nWrong\n\nAnswer:\nFixed" in github["copy"]
    assert missing() == ""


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
            assert check_reviews.changed_files("HEAD", tmp_path, since="HEAD~1") == expected

    # A branch with documents only, started before the last change to the code
    git("checkout", "-q", "-b", "documents", "HEAD~1")
    (tmp_path / "Übersicht.md").write_text("a")
    git("add", "-A")
    git("commit", "-q", "-m", "a")
    git("checkout", "-q", "-")
    git("merge", "-q", "--no-ff", "--no-edit", "documents")
    assert check_reviews.changed_files("HEAD", tmp_path) == ["Übersicht.md"]


def test_a_path_that_only_starts_like_the_internal_documents_is_code():
    assert check_reviews.is_code("docs/internal.py")


@pytest.mark.parametrize("script", ["release.sh", "release-lite.sh"])
def test_release_scripts_check_the_reviews_before_anything_else(script):
    with open(script, encoding="utf-8") as file:
        text = file.read()
    check = text.index("\npython3 scripts/check_reviews.py\n")
    assert "set -e" in text[:check]
    assert check < text.index("# Determine new version")


@pytest.fixture
def sent(github, monkeypatch):
    found = {}
    monkeypatch.setattr(check_reviews, "send", lambda path, **fields: found.update(fields, path=path))
    return found


@pytest.mark.parametrize("target", ["7", HEAD])
def test_lock_opens_after_both_reviews(github, sent, target):
    check_reviews.passed("7")
    github["comments"] = [{"user": {"login": check_reviews.GEMINI}, "body": sent["body"]}]
    check_reviews.lock(target)
    assert sent["path"].endswith(HEAD) and sent["state"] == "success"


@pytest.mark.parametrize("change, problem", [
    ({"reviews": []}, "No OpenAI review"),
    ({"comments": []}, "Gemini has not said"),
    ({"comments": [{"user": {"login": "someone"}, "body": check_reviews.PASSED.format(HEAD)}]}, "Gemini has not said"),
    ({"comments": [{"user": {"login": check_reviews.GEMINI}, "body": check_reviews.PASSED.format("b" * 40)}]},
     "Gemini has not said"),
    ({"comments": [{"user": None, "body": check_reviews.PASSED.format(HEAD)}]}, "Gemini has not said"),
    ({"pulls": []}, "not the last commit of an open pull request"),
])
def test_lock_stays_closed(github, sent, change, problem):
    github["comments"] = [{"user": {"login": check_reviews.GEMINI}, "body": check_reviews.PASSED.format(HEAD)}]
    github.update(change)
    check_reviews.lock(HEAD)
    assert sent["state"] == "pending" and problem in sent["description"]


def test_lock_lets_documents_through(github, sent):
    github.update(files="README.md", pulls=[], reviews=[])
    check_reviews.lock(HEAD)
    assert sent["state"] == "success"


def test_gemini_is_not_noted_while_something_is_left_to_fix(github, sent):
    github["gemini"] = [{**GEMINI_ANSWER, "body": GEMINI_ANSWER["body"].replace("nothing left", "still")}]
    with pytest.raises(SystemExit):
        check_reviews.passed("7")
    assert not sent


@pytest.mark.parametrize("change", [{"state": "closed"}, {"base": {"ref": "other"}}])
def test_lock_leaves_other_pull_requests_alone(github, sent, change):
    github["pulls"][0].update(change)
    check_reviews.lock("7")
    assert not sent


@pytest.mark.parametrize("state, branch", [("success", "main"), ("pending", "main"), ("success", "draft")])
def test_push_waits_for_the_lock(monkeypatch, state, branch):
    commands = []
    statuses = [{"context": check_reviews.STATUS, "state": "success", "description": "from before"}]

    def run(*command):
        commands.append(command[-1])
        if command[-1].startswith(":"):
            raise subprocess.CalledProcessError(1, command)  # Must not hide that main was pushed
        return branch if "--abbrev-ref" in command else HEAD + "\n"

    def send(path, **fields):
        statuses.insert(0, {"context": check_reviews.STATUS, "state": state, "description": "a"})

    monkeypatch.setattr(check_reviews.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(check_reviews, "run", run)
    monkeypatch.setattr(check_reviews, "send", send)
    monkeypatch.setattr(check_reviews, "api", lambda path: statuses)
    if state == "success" and branch == "main":
        check_reviews.push()
        assert commands[-2] == f"{HEAD}:refs/heads/main"
    else:
        with pytest.raises(SystemExit):
            check_reviews.push()
        assert f"{HEAD}:refs/heads/main" not in commands
    if branch == "main":
        assert commands[-1].startswith(":refs/heads/to-main-")


def test_the_lock_runs_the_files_of_main():
    with open(".github/workflows/outside-reviews.yml", encoding="utf-8") as file:
        text = file.read()
    assert "ref: main\n" in text and "pull_request:\n" not in text
