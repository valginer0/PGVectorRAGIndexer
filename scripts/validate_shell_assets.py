"""Check the exact shell installer files about to be uploaded."""

import argparse
from pathlib import Path
import shutil
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assets", nargs="+", type=Path)
    args = parser.parse_args()

    bash = shutil.which("bash")
    if bash is None:
        parser.exit(1, "Bash is required to check shell asset syntax.\n")

    for asset in args.assets:
        try:
            data = asset.read_bytes()
        except OSError as exc:
            parser.exit(1, f"{asset}: cannot read shell asset: {exc}\n")
        if not data:
            parser.exit(1, f"{asset}: shell asset is empty\n")
        if b"\r" in data:
            parser.exit(1, f"{asset}: carriage returns found; release shell assets require LF\n")
        if subprocess.run([bash, "-n", "--", str(asset)]).returncode:
            parser.exit(1, f"{asset}: invalid Bash syntax\n")
        print(f"{asset}: verified LF bytes and Bash syntax")


if __name__ == "__main__":
    main()
