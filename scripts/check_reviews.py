"""Refuse a release if any code in it was not reviewed by OpenAI and by Gemini.

    python3 scripts/check_reviews.py             # everything since the last release
    python3 scripts/check_reviews.py FROM TO     # the same for another range
    python3 scripts/check_reviews.py --copy DIR PR...   # copies of pull requests for Gemini

release.sh and release-lite.sh run this first, and there is no option to skip it.
2.17.8 went out without any outside review and read some files worse than 2.17.7;
Gemini, asked afterwards, found the fault at once. A written rule can be forgotten.

OpenAI reviews the pull request itself (comment `@codex review`). Gemini can only
review in PivaroFoundry: put the copies in a draft pull request there and comment
the request that --copy prints. Both must have seen the last commit of the pull request.

A review alone does not show that its findings were dealt with. So each copy also
holds all findings by OpenAI with the answers to them, and Gemini has to say for each
pull request that nothing is left to fix.
"""

import base64
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = "repos/valginer0/PGVectorRAGIndexer"
GEMINI_REPO = "repos/valginer0/PivaroFoundry"
CODEX = "chatgpt-codex-connector[bot]"
GEMINI = "valginer0"
LABEL = "PGVectorRAGIndexer pull request {} at {}"
FINDING = "OpenAI finding {}"
DONE = "Pull request {}: nothing left to fix"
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


def is_code(path):
    return not path.endswith(".md") and path != "VERSION" and not path.startswith("docs/internal")


def changed_files(commit, folder="."):
    """All files it changes, except those with nothing but a new version number.

    For a merge: what it brings in, not what the main branch gained meanwhile.
    """
    lines = run("git", "-C", str(folder), "-c", "core.quotepath=false", "diff-tree", "--root", "--no-commit-id", "--numstat", "-r",
                "--diff-merges=first-parent", "-I", '^__version__ = "[0-9.]+"$', commit).splitlines()
    return [line.split("\t")[2] for line in lines]


def seen_by_codex(number, head):
    if any(r["user"]["login"] == CODEX and r["commit_id"] == head
           for r in pages(f"{REPO}/pulls/{number}/reviews")):
        return True
    # Without findings it only leaves a comment
    return any(c["user"]["login"] == CODEX and f"**Reviewed commit:** `{head[:10]}`" in c["body"]
               for c in pages(f"{REPO}/issues/{number}/comments"))


def openai_findings(number):
    """All comments on the lines of the pull request, by the finding that they answer."""
    findings = {}
    for comment in pages(f"{REPO}/pulls/{number}/comments"):
        if comment.get("in_reply_to_id") in findings:
            findings[comment["in_reply_to_id"]].append(comment)
        elif comment["user"]["login"] == CODEX:
            findings[comment["id"]] = [comment]
    return findings


def gemini_answers(since):
    """For the label of each copy that Gemini has answered on: the copy and its last answer."""
    answers = {}
    for comment in pages(f"{GEMINI_REPO}/issues/comments?since={since}"):
        done = re.match(r"\*\*Gemini review\*\* of ([0-9a-f]{7,40})", comment["body"])
        # Gemini's tool answers under this account. So does Claude, but through its app.
        # The mark at the end is missing when the review was cut off.
        if (not done or comment["user"]["login"] != GEMINI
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
        head = pull["head"]["sha"]
        if not seen_by_codex(number, head):
            problems.append(f"Pull request {number}: no OpenAI review of its last commit {head[:10]}.")
        if LABEL.format(number, head) not in answers:
            problems.append(f"Pull request {number}: no Gemini review of its last commit {head[:10]}.")
            continue
        text, answer = answers[LABEL.format(number, head)]
        unseen = [f for f in openai_findings(number) if FINDING.format(f) not in text]
        if unseen:
            problems.append(f"Pull request {number}: Gemini has not checked OpenAI's findings {unseen}.")
        if not says_done(answer, number):
            problems.append(f"Pull request {number}: Gemini does not say that nothing is left to fix.")
    return problems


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
