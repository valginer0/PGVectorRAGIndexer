"""Refuse a release if any code in it was not reviewed by OpenAI and by Gemini.

    python3 scripts/check_reviews.py             # everything since the last release
    python3 scripts/check_reviews.py FROM TO     # the same for another range
    python3 scripts/check_reviews.py --copy DIR PR...   # copies of pull requests for Gemini
    python3 scripts/check_reviews.py --passed PR        # tell the lock that Gemini is satisfied
    python3 scripts/check_reviews.py --push             # push documents or a release to main

release.sh and release-lite.sh run this first, and there is no option to skip it.
2.17.8 went out without any outside review and read some files worse than 2.17.7;
Gemini, asked afterwards, found the fault at once. A written rule can be forgotten.

OpenAI reviews the pull request itself (comment `@codex review`). Gemini can only
review in PivaroFoundry: put the copies in a draft pull request there and comment
the request that --copy prints. Both must have seen the last commit of the pull request.

A review alone does not show that its findings were dealt with. So each copy also
holds all findings by OpenAI with the answers to them, and Gemini has to say for each
pull request that nothing is left to fix.

The lock: GitHub takes a commit into main only with the status "Outside reviews" on it.
.github/workflows/outside-reviews.yml sets it, always with the files of main, so a change
that weakens or removes the check has to pass the check first. The lock can't read
PivaroFoundry; --passed looks at Gemini's answer there and notes the result on the pull request.
"""

import base64
import json
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = "repos/valginer0/PGVectorRAGIndexer"
GEMINI_REPO = "repos/valginer0/PivaroFoundry"
CODEX = "chatgpt-codex-connector[bot]"
GEMINI = "valginer0"
LABEL = "PGVectorRAGIndexer pull request {} at {}"
FINDING = "OpenAI finding {}"
DONE = "Pull request {}: nothing left to fix"
PASSED = "<!-- gemini-passed:{} -->"
STATUS = "Outside reviews"
WORKFLOW = "outside-reviews.yml"
REQUEST = f"""/gemini review
Each file in `review/` is a pull request of PGVectorRAGIndexer: first the patch, then every
finding by OpenAI with the answer to it. Check in the patch, not in the answers, that each
finding is fixed or needs no fix, and look for faults of your own, above all anything that
worked before the patch and no longer does. Close with one line for each pull request, alone on
its line. Write exactly "{DONE.format("N")}" with its number, or
"Pull request N: still to fix" if a finding, OpenAI's or yours, needs a change before the release."""


def run(*command):
    return subprocess.run(command, check=True, stdout=subprocess.PIPE).stdout.decode("utf-8")


def api(path):
    return json.loads(run("gh", "api", path))


def pages(path):
    found, page = [], 1
    while True:
        part = api(f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}")
        found += part
        if len(part) < 100:
            return found
        page += 1


def login(item):
    return (item["user"] or {}).get("login")  # A deleted account leaves no user


def is_code(path):
    return not path.endswith(".md") and path not in ("VERSION", "docs/internal") and not path.startswith("docs/internal/")


def send(path, **fields):
    run("gh", "api", path, *[part for name, value in fields.items() for part in ("-f", f"{name}={value}")])


def changed_files(commit, folder=".", since=None):
    """All files it changes, except those with nothing but a new version number.

    For a merge: what it brings in, not what the main branch gained meanwhile.
    """
    commits = [since, commit] if since else [commit]
    lines = run("git", "-C", str(folder), "-c", "core.quotepath=false", "diff-tree", "--root", "--no-commit-id", "--numstat", "-r",
                "--diff-merges=first-parent", "-I", '^__version__ = "[0-9.]+"$', *commits).splitlines()
    return [line.split("\t")[2] for line in lines]


def seen_by_codex(number, head):
    if any(login(r) == CODEX and r["commit_id"] == head
           for r in pages(f"{REPO}/pulls/{number}/reviews")):
        return True
    # Without findings it only leaves a comment
    return any(login(c) == CODEX and f"**Reviewed commit:** `{head[:10]}`" in c["body"]
               for c in pages(f"{REPO}/issues/{number}/comments"))


def openai_findings(number):
    """All comments on the lines of the pull request, by the finding that they answer."""
    findings = {}
    for comment in pages(f"{REPO}/pulls/{number}/comments"):
        if comment.get("in_reply_to_id") in findings:
            findings[comment["in_reply_to_id"]].append(comment)
        elif login(comment) == CODEX:
            findings[comment["id"]] = [comment]
    return findings


def gemini_answers(since):
    """For the label of each copy that Gemini has answered on: the copy and its last answer."""
    answers = {}
    for comment in pages(f"{GEMINI_REPO}/issues/comments?since={since}"):
        done = re.match(r"\*\*Gemini review\*\* of ([0-9a-f]{7,40})", comment["body"])
        # Gemini's tool answers under this account. So does Claude, but through its app.
        # The mark at the end is missing when the review was cut off.
        if (not done or login(comment) != GEMINI
                or not re.search(r"<!-- gemini-review:\d+ -->\s*$", comment["body"])
                or comment["performed_via_github_app"]):
            continue
        try:
            files = api(f"{GEMINI_REPO}/contents/review?ref={done[1]}")
        except subprocess.CalledProcessError:
            continue  # A review of something else
        for file in files:
            if file["type"] != "file":
                continue
            blob = api(f"{GEMINI_REPO}/git/blobs/{file['sha']}")
            text = base64.b64decode(blob["content"]).decode("utf-8", "replace")
            answers[text.split("\n")[0].rstrip("\r")] = text, comment["body"]
    return answers


def says_done(answer, number):
    """Whether the line is there by itself, in bold or as a list item too."""
    return bool(re.search(rf"^[\W_]*{re.escape(DONE.format(number))}[\W_]*$", answer, re.M | re.I))


def problems_of(number, head, answers):
    """What keeps the last commit of a pull request from counting as reviewed."""
    problems = []
    if not seen_by_codex(number, head):
        problems.append(f"Pull request {number}: no OpenAI review of its last commit {head[:10]}.")
    if LABEL.format(number, head) not in answers:
        problems.append(f"Pull request {number}: no Gemini review of its last commit {head[:10]}.")
        return problems
    text, answer = answers[LABEL.format(number, head)]
    unseen = [f for f in openai_findings(number) if FINDING.format(f) not in text]
    if unseen:
        problems.append(f"Pull request {number}: Gemini has not checked OpenAI's findings {unseen}.")
    if not says_done(answer, number):
        problems.append(f"Pull request {number}: Gemini does not say that nothing is left to fix.")
    return problems


def missing_reviews(start, end):
    pulls, problems = {}, []
    for commit in run("git", "rev-list", "--first-parent", f"{start}..{end}").split():
        if not any(is_code(f) for f in changed_files(commit)):
            continue
        merged = [p for p in api(f"{REPO}/commits/{commit}/pulls") if p["merged_at"]]
        if not merged:
            problems.append(f"Commit {commit[:10]} changes code and belongs to no pull request.")
        for pull in merged:
            pulls[pull["number"]] = pull
    if not pulls:
        return problems
    answers = gemini_answers(min(p["created_at"] for p in pulls.values()))
    for number, pull in sorted(pulls.items()):
        problems += problems_of(number, pull["head"]["sha"], answers)
    return problems


def passed(number):
    """Note on the pull request that Gemini found nothing left to fix in its last commit."""
    pull = api(f"{REPO}/pulls/{number}")
    head = pull["head"]["sha"]
    problems = problems_of(int(number), head, gemini_answers(pull["created_at"]))
    if problems:
        sys.exit("\n".join(problems))
    send(f"{REPO}/issues/{number}/comments",
         body=f"Gemini reviewed the last commit {head[:10]} and found nothing left to fix.\n\n{PASSED.format(head)}")


def lock(target):
    """Set the status of a commit, or of the last one of a pull request. GitHub runs this on main."""
    if re.fullmatch(r"[0-9a-f]{40}", target):
        head = target
        pulls = [p for p in api(f"{REPO}/commits/{head}/pulls")
                 if p["state"] == "open" and p["head"]["sha"] == head and p["base"]["ref"] == "main"]
        run("git", "fetch", "-q", "origin", head)
    else:
        pulls = [api(f"{REPO}/pulls/{int(target)}")]
        if pulls[0]["state"] != "open" or pulls[0]["base"]["ref"] != "main":
            return
        head = pulls[0]["head"]["sha"]
        run("git", "fetch", "-q", "origin", f"refs/pull/{int(target)}/head")
    base = run("git", "merge-base", "HEAD", head).strip()
    files = changed_files(head, since=base)
    if head == target:
        # Pushed as they are, so the check before a release will look at each commit
        for commit in run("git", "rev-list", "--first-parent", f"{base}..{head}").split():
            files += changed_files(commit)
    problem = ""
    if any(is_code(f) for f in files):
        problem = "It changes code and is not the last commit of an open pull request"
        for pull in pulls:
            comments = pages(f"{REPO}/issues/{pull['number']}/comments")
            problem = ""
            if not seen_by_codex(pull["number"], head):
                problem = "No OpenAI review of the last commit"
            elif not any(login(c) == GEMINI and PASSED.format(head) in c["body"] for c in comments):
                problem = "Gemini has not said yet that nothing is left to fix"
            if not problem:
                break
    # "pending" closes the lock just like "failure", without reporting a fault
    send(f"{REPO}/statuses/{head}", context=STATUS, state="pending" if problem else "success",
         description=problem or "Reviewed by OpenAI and Gemini, or no code in it")
    print(head, problem or "passed")


def push():
    """Push HEAD to main once the lock has let it through. Only for commits without code."""
    if run("git", "rev-parse", "--abbrev-ref", "HEAD").strip() not in ("main", "HEAD"):
        sys.exit("Not pushed: another branch than main is checked out.")
    head = run("git", "rev-parse", "HEAD").strip()

    def states():  # The newest comes first
        return [s for s in api(f"{REPO}/commits/{head}/statuses") if s["context"] == STATUS]

    branch = f"to-main-{head[:10]}"
    run("git", "push", "-q", "origin", f"{head}:refs/heads/{branch}")
    try:
        before = states()[:1]
        send(f"{REPO}/actions/workflows/{WORKFLOW}/dispatches", ref="main", **{"inputs[commit]": head})
        for _ in range(60):
            time.sleep(5)
            found = states()
            if found[:1] != before:
                break
        else:
            sys.exit("Not pushed: GitHub did not check the commit within 5 minutes.")
        if found[0]["state"] != "success":
            sys.exit(f"Not pushed: {found[0]['description']}.")
        run("git", "push", "-q", "origin", f"{head}:refs/heads/main")
    finally:
        try:
            run("git", "push", "-q", "origin", f":refs/heads/{branch}")
        except subprocess.CalledProcessError:
            print(f"Could not delete the temporary branch {branch}. It does no harm.")
    print(f"Pushed {head[:10]} to main.")


def copy(folder, numbers):
    """Write one patch for each pull request, labelled so that the check finds it."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    for number in numbers:
        pull = api(f"{REPO}/pulls/{number}")
        head = pull["head"]["sha"]
        run("git", "fetch", "-q", "origin", pull["base"]["ref"], f"refs/pull/{number}/head")
        patch = run("git", "diff", "-U12", f"{pull['base']['sha']}...{head}")
        text = f"{pull['title']}\n\n{patch}"
        for finding, comments in openai_findings(number).items():
            text += f"\n\n{FINDING.format(finding)} on {comments[0]['path']}\n"
            text += "\n\nAnswer:\n".join(c["body"] for c in comments)
        # Gemini's tool takes Python decorators for email addresses
        text = re.sub(r"@(?=[A-Za-z])", "(at)", text)
        path = Path(folder) / f"pull-{number}.patch"
        path.write_bytes(f"{LABEL.format(number, head)}\n\n{text}".encode("utf-8"))
        print(path)
    print(f"\nThe comment for Gemini:\n\n{REQUEST}")


def main(arguments):
    if arguments[:1] == ["--copy"]:
        return copy(arguments[1], arguments[2:])
    if arguments[:1] == ["--passed"]:
        return passed(arguments[1])
    if arguments[:1] == ["--lock"]:
        return lock(arguments[1])
    if arguments == ["--push"]:
        return push()
    if arguments:
        start, end = arguments
    else:
        # Not the last tag: a release that stopped halfway leaves one on this computer
        start, end = api(f"{REPO}/releases/latest")["tag_name"], "HEAD"
        run("git", "fetch", "-q", "origin", f"refs/tags/{start}:refs/tags/{start}")
    problems = missing_reviews(start, end)
    if problems:
        sys.exit("No release: reviews are missing.\n  " + "\n  ".join(problems))
    print(f"All code since {start} was reviewed by OpenAI and Gemini, with nothing left to fix.")


if __name__ == "__main__":
    main(sys.argv[1:])
