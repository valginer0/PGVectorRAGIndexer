"""Compare how two RagVault images read the same real files. Changes nothing.

    python scripts/compare_reading.py OLD_IMAGE NEW_IMAGE FOLDER

Lists files where the new image finds over 5% fewer words, and then exits with 1.
A word counts only if another file or the other image has it too, so OCR noise
doesn't. Files run without network, and nothing is saved.
"""

import json
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def read_files(folder):
    """Runs inside the container: one line of JSON for each file."""
    sys.path.insert(0, "/app")
    from document_processor import DocumentProcessor

    processor = DocumentProcessor()

    def read(path):
        name = str(path.relative_to(folder))
        loader = processor._get_loader(str(path))
        if loader is None:
            return None
        try:
            text = " ".join(d.page_content for d in loader.load(str(path)))
        except Exception as error:
            return {"file": name, "error": type(error).__name__, "words": {}}
        return {"file": name, "words": Counter(re.findall(r"[^\W\d_]{3,}", text.lower()))}

    paths = sorted(p for p in Path(folder).rglob("*") if p.is_file())
    with ThreadPoolExecutor(4) as pool:
        for result in filter(None, pool.map(read, paths)):
            print("FILE " + json.dumps(result), flush=True)


def read_with(image, folder):
    command = ["docker", "run", "--rm", "--network", "none", "-e", "OMP_THREAD_LIMIT=1",
               "-v", f"{Path(__file__).resolve()}:/compare_reading.py:ro",
               "-v", f"{Path(folder).resolve()}:/files:ro",
               "--entrypoint", "python", image, "/compare_reading.py", "--inside", "/files"]
    output = subprocess.run(command, stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
    results = [json.loads(line[5:]) for line in output.splitlines() if line.startswith("FILE ")]
    return {r["file"]: r for r in results}


def real_word_counts(old, new):
    """{file: (words in old, words in new)}, without words that only one reading has."""
    seen_in = Counter(
        word for name in old for word in {*old[name], *new.get(name, {})}
    )

    def count(words, other):
        return sum(n for word, n in words.items() if word in other or seen_in[word] > 1)

    return {name: (count(old[name], new.get(name, {})), count(new.get(name, {}), old[name]))
            for name in old}


def main(old_image, new_image, folder):
    with ThreadPoolExecutor(2) as pool:
        old, new = pool.map(lambda image: read_with(image, folder), (old_image, new_image))
    if not old:
        sys.exit("No readable files found.")
    counts = real_word_counts(
        {name: r["words"] for name, r in old.items()}, {name: r["words"] for name, r in new.items()}
    )
    worse = [name for name, (before, after) in counts.items() if after < 0.95 * before]
    failed = [name for name in old if "error" not in old[name] and "error" in new.get(name, {"error": 1})]
    print(f"{len(old)} files: {sum(c[0] for c in counts.values())} words before, "
          f"{sum(c[1] for c in counts.values())} after. {len(worse)} files read worse.")
    for name in worse:
        print(f"  {counts[name][0]:6} -> {counts[name][1]:6}  {name}")
    for name in failed:
        print(f"  can no longer be read: {name}")
    return 1 if worse or failed else 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--inside"]:
        read_files(sys.argv[2])
    elif len(sys.argv) == 4:
        sys.exit(main(*sys.argv[1:]))
    else:
        sys.exit(__doc__)
