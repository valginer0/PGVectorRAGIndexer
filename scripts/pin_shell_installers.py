"""Freeze the shell wrappers to the release tag in the upload workspace."""

import argparse
from pathlib import Path
import re


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    args = parser.parse_args()
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", args.tag):
        parser.error("expected a release tag in the form vX.Y.Z")

    updates = {}
    for name in ("install-linux.sh", "install.command"):
        path = Path(name)
        patched, matches = re.subn(
            rb'^DEFAULT_REPO_REF="main"(?=\r?$)',
            f'DEFAULT_REPO_REF="{args.tag}"'.encode("ascii"),
            path.read_bytes(),
            flags=re.MULTILINE,
        )
        if matches != 1:
            parser.exit(1, f"{path}: expected exactly one DEFAULT_REPO_REF marker\n")
        updates[path] = patched

    for path, patched in updates.items():
        path.write_bytes(patched)
        print(f"{path}: pinned to {args.tag}")


if __name__ == "__main__":
    main()
