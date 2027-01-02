# Release validation record

Automated CI proves the code. This file records the check that CI *cannot*
perform: that the artifact a customer downloads and installs actually works.

## Why this file exists

Two properties of the build make "the tests passed" insufficient:

1. **The MSI is built from its tag, not from `main`.** The installer workflow
   rewrites `DEFAULT_REPO_REF = "main"` to the tag before packaging, so a
   released installer checks out its own tag's tree. A fix on `main` does not
   reach MSI users until a new tag is cut.
2. **The MSI is built by the tag-triggered workflow**, which by definition runs
   after the release commit's CI has passed. The gate in `release.sh` blocks a
   tag until every workflow on the release commit is green, but no automated
   job exercises the installer that tag then produces.

v2.17.0 shipped past both: a default install returned `401` to its own machine,
and the desktop app's Local (Docker) mode — where the API-key field is disabled
— had no way to connect at all.

## The check

Run it against the **downloaded release MSI**, never a local build (a local
build carries the unpatched `main` ref and exercises a different path).

| # | Condition | How to evidence it |
|---|---|---|
| 1 | The install runs the release's own image, published on loopback | `docker ps` shows `<image>:<version>` and `127.0.0.1:8000->8000/tcp`, not `0.0.0.0:8000` |
| 2 | An authenticated endpoint answers **without** a key | `curl http://127.0.0.1:8000/documents` returns `200`, not `401` |
| 3 | The desktop app connects in Local (Docker) mode | `netstat -ano \| findstr 127.0.0.1:8000` shows an ESTABLISHED connection from a `python.exe` in the Console session |

Conditions 1 and 2 are a pair: the install needs no API key precisely because
nothing off the machine can reach it. Either one alone is a defect — condition 2
without condition 1 is an unauthenticated API on the network.

## Results

### v2.17.9 — PASSED, 2027-01-02

**Fresh installations and an update**, on clean GitHub machines, from the signed MSI
of the release page (12,349,440 bytes, SHA-256
`d46091c4a137be209bcf87d02dde8cd7ab9bf01530b2aaaa29a704ab282196b9`, signature valid and
timestamped) and the published `install.command` and `2.17.9` image.

| | Observed |
|---|---|
| Fresh Windows, 3 started | **2 of 2 finished runs worked**: server healthy, desktop app opened with "API: Ready". The third gave no result: GitHub lost contact with the machine, cause unknown |
| Windows update from v2.17.8 | The sample document and its 10 chunks were kept; server on 2.17.9; desktop app v2.17.9 opened with "API: Ready" |
| Fresh Mac (Apple silicon) | Installation completed; the app's code loads. These machines cannot run Docker, so no server |
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.9`, published on loopback |
| 2 | Uploads and searches worked with no `X-API-Key` header |
| 3 | Desktop app v2.17.9 connected |

**Reading files**, the reason for this release: in the published image all 23 kinds of
pictures of the reading test and all 93 tests with messy documents pass. In each finished
Windows run, a search found text in a dark screenshot, a scanned page behind a typed cover,
the second sheet of an Excel file and a CSV file with lists in a column.

**Reviews:** OpenAI and Gemini reviewed the last commit of pull requests 23 to 27, with
nothing left to fix. The release script checked this before it started.

**Update of a large library**, v2.17.8 to v2.17.9 on a Windows PC in daily use: 2,401
documents, 131,221 chunks and the fingerprint of every document unchanged, license still
active, all six comparison searches the same.

The restart during the Windows setup was simulated by starting the setup again.

**Not tested:** a real restart, the Windows SmartScreen warning, and the server on a Mac.

### v2.17.8 — PASSED, 2027-01-01

**Fresh installations and an update**, on clean GitHub machines, from the signed MSI
of the release page (12,349,440 bytes, SHA-256
`00c762f050f9c1809bf9644033dc3180dca03ea62beee1daf10e69ce4c07afaa`, signature valid and
timestamped) and the published `install.command` and `2.17.8` image.

| | Observed |
|---|---|
| Fresh Windows, 3 started | **2 of 2 finished runs worked**: server healthy, desktop app opened. The third gave no result: GitHub lost contact with the machine, cause unknown |
| Windows update from v2.17.7 | The sample document and its 13 chunks were kept; server on 2.17.8; desktop app v2.17.8 opened with "API: Ready". In a first run the test script itself stopped before opening the app |
| Fresh Mac (Apple silicon) | Installation completed; the app's code loads. These machines cannot run Docker, so no server |
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.8`, bound to `127.0.0.1:8000` only |
| 2 | Uploads and searches worked with no `X-API-Key` header |
| 3 | Desktop app v2.17.8 connected |

**Update of a large library**, v2.17.6 to v2.17.8 on a Windows PC in daily use: 2,401
documents, 131,221 chunks, the fingerprint of all document text, database migration 021
and all six comparison searches unchanged; license still active; no restart asked.

**Messy documents**, which 2.17.7 read only in part: on Windows, the scanned page of a
PDF with a typed cover and the second sheet of an Excel file were both found by search.
In a cloud container, the published image found all the checked text in every invented
file except the `.rtf` one, which is not a supported type.

The restart during the Windows setup was simulated by starting the setup again.

**Not tested:** a real restart, the Windows SmartScreen warning, and the server on a Mac.
Files indexed before 2.17.8 need Force Reindex to
gain text that older versions left out.

### v2.17.6 — PASSED, 2026-12-31

**On Windows, tested on an UPGRADED install, not a fresh one.** Installed over
v2.17.5 from the signed MSI of the release page (12,345,344 bytes, SHA-256
`07622a9264dcc899c4d6f5edac577066f87e722d5a1278d56f9d08ebfbceabae`, signature valid).

| # | Observed |
|---|---|
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.6`, bound to `127.0.0.1:8000` only |
| 2 | `GET /documents` → **200** with no `X-API-Key` header |
| 3 | Desktop app v2.17.6 connected and loaded the document tree |

| | Before | After upgrade |
|---|---|---|
| Documents | 2,401 | **2,401** |
| Chunks | 131,221 | **131,221** |
| Fingerprint of all document text | recorded | **identical** |
| Database migration | 021 | 021 (none in this release) |

All six comparison searches returned identical results. The app opened 3 min 11 s
after the installer. The server was ready 76 s after it started, including its
automatic backup, so the app was open for about a minute before the server could
answer. The server log of the first two minutes has no 429 responses. Docker
showed the server as unhealthy for a short time, then healthy. One health check
timed out after the start, probably while the test was reading the whole
database; that cause was not confirmed.

**Fresh Linux installation**, in a clean cloud container, with the published
`install-linux.sh` and the published `2.17.6` image:

| | Observed |
|---|---|
| Installation | 46 seconds with Docker present; `VERSION` 2.17.6; the installer added the missing `libxcb-cursor0` |
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.6`, bound to loopback only |
| 2 | Document endpoints → **200** for the desktop app, with no API key set |
| 3 | Desktop app "RagVault v2.17.6" connected; Setup Wizard completed up to its last page |
| Sample documents | 5 of 5 indexed in 17 seconds, including loading the language model |
| Searches | **8 of 8** in a row returned 200 with the right passage first; no "Rate limit exceeded" (v2.17.5 refused 7 of 8) |

The container's network blocked the language model's download, so its files were
copied in. The download itself was not tested.

**Not tested:** a fresh installation with the MSI on a clean Windows computer, and
a Mac by hand.

### v2.17.5 — PASSED, 2026-12-26

**Tested on an UPGRADED install, not a fresh one.** Installed from the signed MSI
of the v2.17.5 release page (12,345,344 bytes, SHA-256
`28e72157b86c32cedd39589e4a39f7b094591ceb92af45d2b6fe7fc6689b8aa5`).

| # | Observed |
|---|---|
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.5`, healthy, bound to loopback only |
| 2 | `GET /documents` → **200** with no `X-API-Key` header |
| 3 | Desktop app v2.17.5 connected and loaded the document list |

| | Before | After upgrade |
|---|---|---|
| Documents | 2,401 | **2,401** |
| Chunks | 131,218 | **131,218** |
| Fingerprint of all document text | recorded | **identical** |
| Database migration | 020 | **021** |

All six comparison searches returned identical results. The first start took about
2.5 minutes to become ready, about one minute of it for the automatic backup made
before the migration.

**Restore**, which failed with HTTP 500 in 2.17.4, was checked on the released
version through the server's API, not by clicking the desktop app's Undo button:

| Where | Result |
|---|---|
| This install, one invented file: export, delete, restore | Back with the same path and visibility, found by both search indexes; removed again, counts as before |
| Published 2.17.5 image on a throwaway stack, 6 invented documents: export, bulk delete, restore | All 6 back and searchable |

### v2.17.4 — PASSED, 2026-12-25

**Tested on an UPGRADED install, not a fresh one.** Installed from the signed MSI
of the v2.17.4 release page.

| # | Observed |
|---|---|
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.4`, healthy, bound to loopback only |
| 2 | `GET /documents` → **200** with no `X-API-Key` header |
| 3 | Desktop app v2.17.4 connected, loaded the document tree and showed both search indexes in sync |

| | Before | After upgrade |
|---|---|---|
| Documents | 2,401 | **2,401** |
| Chunks | 131,218 | **131,218** |

All six comparison searches returned identical results. No migration was needed, and
the start log shows no errors.

**The automatic index repair was not exercised by this upgrade**, because this
database had been repaired by hand the day before (see v2.17.3). It was checked
separately with the published 2.17.4 image on a throwaway stack:

| Database | Result |
|---|---|
| Created by 2.17.3 on Debian 12 (collation 2.36), 31 documents | Backup made, indexes rebuilt, all databases at 2.41, all documents present, search and replacement work |
| New | No repair, no false data-loss message, upload and search work |

### v2.17.3 — PASSED, 2026-12-24, with one finding outside the application

**Tested on an UPGRADED install, not a fresh one.** Installed from the signed MSI
of the v2.17.3 release page.

| # | Observed |
|---|---|
| 1 | App on `ghcr.io/valginer0/pgvectorragindexer:2.17.3`, healthy, bound to loopback only |
| 2 | `GET /documents` → **200** with no `X-API-Key` header |
| 3 | **Not checked.** The desktop app was not used for this check |

| | Before | After upgrade |
|---|---|---|
| Documents | 2,401 | **2,401** |
| Chunks | 131,218 | **131,218** |

Five of six comparison searches returned identical results. In the sixth, results
with equal scores changed places. Upload, replacement and deletion were tested on a
separate, empty copy, not on the real library.

**The finding.** The upgrade also pulled a newer database image, which moved from
Debian 12 to Debian 13 (collation version 2.36 to 2.41). PostgreSQL reported the
mismatch. After a backup, 62 indexes were rebuilt in 14 seconds, `amcheck` found no
errors in the 60 indexes it can check, and the counts above were unchanged. This can
happen with any RagVault version. v2.17.4 does the repair automatically.

### v2.17.2 — PASSED, 2026-09-10

**Tested on an UPGRADED install, not a fresh one.** Read that caveat with the
result: it is stronger evidence in one direction and no evidence in another.
This release fixes a bug that only fires on a *new* database, so a machine that
already has data cannot reproduce the condition being fixed. What this row
proves is that the migration path preserved a real 2,367-document database and
that the normal install still works. The fresh-install half is evidenced
separately, below.

#### The three standard conditions — observed, not inferred

Installed from the **signed MSI downloaded from the v2.17.2 release page**.

| # | Observed |
|---|---|
| 1 | Both services bound loopback-only; app on `ghcr.io/valginer0/pgvectorragindexer:2.17.2` |
| 2 | `GET /documents` → **200** with no `X-API-Key` header, returning **2,376 documents** |
| 3 | Desktop app connected in Local (Docker) mode; a reindex ran to completion against the upgraded stack |

#### The upgrade preserved real data

Measured on the author's own stack before and after the upgrade to 2.17.2:

| | Before | After upgrade | After reindex |
|---|---|---|---|
| Documents | 2,367 | **2,367** | 2,376 |
| Chunks | 129,918 | **129,918** | 130,182 |

No recovery was attempted and no backup was restored — the correct behaviour for
a database that is fine, and the single most important check for a release that
changes the recovery path.

`/ready`, new in this release, returned **503** while the embedding model loaded
and **200** once ready; `docker ps` reported `healthy` via the new probe
`requests.get('/ready').raise_for_status()`.

#### Folder pass, 2026-09-10 — an INCREMENTAL reindex of 2,399 files

**Corrected 2026-09-10 after reading the desktop log.** An earlier version of
this row said "287 files scanned". That was wrong, and wrong in the direction
that undersells the product: 287 is what reached the *server*. The pass covered
**2,399 files**, and 2,112 of them never left the machine.

| | |
|---|---|
| Files in the folder pass | **2,399** |
| Skipped, unchanged (client-side hash) | **2,112** |
| Uploaded and indexed | 14 (9 added, 5 updated, 264 chunks) |
| Uploaded, no content extracted | 273 |

The client compares a local file hash against the stored one **before
uploading** (`desktop_app/ui/workers.py:186-200`) and skips on a match, so an
unchanged file costs one metadata call plus one local hash and is never sent.

| Measured | |
|---|---|
| Verify one unchanged file | **15.5 ms** (8.9 ms metadata + 5.4 ms hash) |
| Verify all 2,112 unchanged files | **32.7 s** |
| Index one document | **7.08 s** (client, n=14) / **7.04 s** (server, n=14) |

The two indexing figures are independent — one from the desktop worker's upload
timer, one from `indexing_runs` durations — and they agree to 0.5%.

**What this establishes: incremental reindex cost scales with what changed, not
with corpus size.** Re-checking 2,112 unchanged documents took half a minute.

The 273 that produced no content are extraction outcomes, not code failures,
and all three classes are expected for this corpus:

| Class | Files |
|---|---|
| `encrypted_pdf` (password-protected) | 261 |
| `no_content_loaded` (empty file) | 8 |
| `no_text_in_word_doc` (scanned/image-only) | 4 |

**Still missing: cold-start throughput.** Every figure above is from a corpus
already indexed. Nothing here measures indexing *N* new documents at scale, and
n=14 is small with a 1.4-41.0 s spread. Peak RAM is also still unmeasured.

#### The fresh-install half, evidenced separately

Run before release against a throwaway stack with an empty backups directory:

| | v2.17.1 (published image) | v2.17.2 |
|---|---|---|
| Tables in `public` after first start | **0** | **17** |
| `DATA LOSS DETECTED` in the log | yes, falsely | no |

Now covered on every commit by the `first-run-schema-survives` CI job, which
starts the stack with no out-of-band `alembic upgrade head` — the step that made
every other job blind to this.

**Fresh-install schema creation has now been observed three independent ways**,
which is worth stating because the whole release turns on it:

| # | Where | Result |
|---|---|---|
| 1 | Local throwaway stack, empty backups dir | 17 tables, no false data-loss |
| 2 | `first-run-schema-survives` CI job, clean runner | 17 tables, all four assertions green |
| 3 | Separate throwaway stack built later for throughput measurement | 17 tables, zero `DATA LOSS DETECTED` |

Three different machines-or-runners, three fresh databases, same result. The
published v2.17.1 image produces 0 tables on the same test.

### v2.17.1 — PASSED, 2026-09-03

Installed from the signed MSI downloaded from the v2.17.1 release page.

| # | Observed |
|---|---|
| 1 | `vector_rag_app \| ghcr.io/valginer0/pgvectorragindexer:2.17.1 \| 127.0.0.1:8000->8000/tcp` |
| 2 | `GET /documents -> 200` with no `X-API-Key` header sent |
| 3 | `TCP 127.0.0.1:8000 127.0.0.1:53754 ESTABLISHED 38972` — PID 38972 is `python.exe` in the Console session, the desktop app |

Condition 3 is the one that matters most for this release: it is the exact path
that was dead in v2.17.0.

### v2.17.0 — FAILED (retrospective)

Not run at the time; the defect was found afterwards. Recorded here because the
absence of this check is why it shipped.

| # | Would have observed |
|---|---|
| 1 | `0.0.0.0:8000->8000/tcp` — published to every interface |
| 2 | `GET /documents -> 401 AUTH_2001` |
| 3 | No connection possible; the desktop app's Local mode disables the API-key field |

The release page for v2.17.0 carries a known-issue callout pointing at v2.17.1.

## v2.17.2 Linux and macOS shell installer repair evidence

The [v2.17.2 release](https://github.com/valginer0/PGVectorRAGIndexer/releases/tag/v2.17.2)
served both wrappers with CRLF line endings. Removing the carriage return from
each CRLF pair reproduces the corresponding blob at release commit
`12599c5e0b90af454656437f043a947adf4ab52c` exactly. The Linux wrapper had 52
CRLF pairs and the macOS wrapper had 49. `file` reported CRLF on both published
files. `bash -n` failed with `unexpected end of file` on both.

The [tag-triggered Windows run](https://github.com/valginer0/PGVectorRAGIndexer/actions/runs/34524775885)
logged checkout of that commit and uploads of both wrappers from the checkout.
The [upload action at its recorded SHA](https://github.com/softprops/action-gh-release/blob/de2c0eb89ae2a093876385947365aca7b0e5f844/src/github.ts#L125-L132)
reads file bytes directly. A clean checkout of the tag using
`git -c core.autocrlf=true checkout v2.17.2` reproduced both published files
byte-for-byte. Windows Git checkout conversion explains the evidence. The
historical job did not log its effective `core.autocrlf` value.

The release scripts push the version tag. The Windows release workflow handles
the shell upload. It now runs the same byte and syntax validator used by the
existing installer verification workflow immediately before the release upload.

### Preserved originals and proposed LF replacements

[Evidence archive](release-evidence/v2.17.2-shell-installers.zip) contains the
downloaded bytes under `original/` and the exact Git blobs under `replacement/`.
The original hashes matched GitHub's release metadata. The replacement files
contain no carriage returns and passed `file` and `bash -n`.

| Asset | Original bytes | Original SHA-256 | Replacement bytes | Replacement SHA-256 |
|---|---:|---|---:|---|
| `install-linux.sh` | 1640 | `a0f64f8da6ae3e2ed8d962e6d43b029550a46dfdc3a02668120a92a231d711fb` | 1588 | `aa7beefd5fadfb8c5b7875ca3539d86ecd1d7fb7a45dfb828afa871961f14c21` |
| `install.command` | 1512 | `458987ce2174e6f86661866747197701ebc328dfa7215eab856df3b27bfea8c5` | 1463 | `909fc711e11b8b21f608f6117d71667e0ecf12f6e34087087565d0f5d43ae931` |

Reproduce the byte checks from the repository root:

```bash
proof_dir=$(mktemp -d)
tag_commit=12599c5e0b90af454656437f043a947adf4ab52c
python3 -m zipfile -e docs/release-evidence/v2.17.2-shell-installers.zip "$proof_dir"
for asset in install-linux.sh install.command; do
  git show "$tag_commit:$asset" | cmp - "$proof_dir/replacement/$asset" || exit 1
  file "$proof_dir/original/$asset" "$proof_dir/replacement/$asset"
  bash -n -- "$proof_dir/replacement/$asset" || exit 1
done
python3 scripts/validate_shell_assets.py "$proof_dir/replacement/install-linux.sh" "$proof_dir/replacement/install.command"
sha256sum "$proof_dir"/{original,replacement}/*
```

The Linux candidate forwarded `--dry-run --install-dir /tmp/installer-dry-run`
to the inspected downstream `installer.sh` from the same release commit. The
test used a read-only Linux container with `--network none` and a private
`/tmp`. A `curl` stub required the wrapper's exact URL and copied in the
inspected installer. The downstream script printed the dry-run banner and
target path, exited 0, and created no target directory. The wrapper removed
its temporary installer. The macOS candidate calls the downstream script
without forwarding arguments, so passing it `--dry-run` would not be a safe
probe. Its validation here covers bytes and Bash syntax.

To reproduce the isolated Linux probe after extracting the archive:

```bash
git show "$tag_commit:installer.sh" > "$proof_dir/installer.sh"
mkdir "$proof_dir/bin"
cat > "$proof_dir/bin/curl" <<'CURL'
#!/bin/bash
set -euo pipefail
[[ $# == 4 && $1 == -fsSL && $2 == https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/installer.sh && $3 == -o && $4 == /tmp/pgvector_installer.sh ]]
cp /evidence/installer.sh "$4"
CURL
chmod +x "$proof_dir/bin/curl"
docker run --rm --pull never --network none --read-only --no-healthcheck --tmpfs /tmp \
  --mount "type=bind,src=$proof_dir/bin,dst=/evidence/bin,readonly" \
  --mount "type=bind,src=$proof_dir/installer.sh,dst=/evidence/installer.sh,readonly" \
  --mount "type=bind,src=$proof_dir/replacement,dst=/evidence/replacement,readonly" \
  --entrypoint /bin/bash \
  ghcr.io/valginer0/pgvectorragindexer@sha256:05c0f24cba04db52665e5d3d124b768eae7772233de781481d2b2551a8b5f462 \
  -ec 'export PATH=/evidence/bin:/usr/local/bin:/usr/bin:/bin; bash /evidence/replacement/install-linux.sh --dry-run --install-dir /tmp/installer-dry-run; test ! -e /tmp/installer-dry-run; test ! -e /tmp/pgvector_installer.sh'
```

These candidates repair the LF defect. Both still fetch the installer from
`main`. This evidence does not establish version-pinned installation.

### Proposed replacement and recovery after owner approval

Extract the evidence archive, pass the checks above, and confirm the live
release still lists the two original SHA-256 values and the signed MSI. If any
asset has changed in the meantime, resolve the discrepancy before replacing it.
The GitHub CLI deletes each existing asset before uploading its replacement.
Use one asset per operation and verify the download before proceeding to the
second. [GitHub CLI upload behavior](https://cli.github.com/manual/gh_release_upload)

```bash
repo=valginer0/PGVectorRAGIndexer
tag=v2.17.2
gh release view "$tag" --repo "$repo" --json assets --jq '.assets[] | [.name,.size,.digest] | @tsv'
for asset in install-linux.sh install.command; do
  gh release upload "$tag" "$proof_dir/replacement/$asset" --repo "$repo" --clobber || break
  curl -fLsS "https://github.com/$repo/releases/download/$tag/$asset" -o "$proof_dir/live-$asset" || break
  cmp "$proof_dir/live-$asset" "$proof_dir/replacement/$asset" || break
done
gh release view "$tag" --repo "$repo" --json assets --jq '.assets[] | [.name,.size,.digest] | @tsv'
```

If an upload or download check fails, stop before replacing the next asset.
List the release assets using
`gh api "repos/$repo/releases/tags/$tag" --jq '.assets[] | [.name,.state,.size,.digest] | @tsv'`.
If GitHub has an empty `starter` entry for the failed asset, remove only that
entry with `gh release delete-asset "$tag" "$asset" --repo "$repo" --yes`.
Restore a missing asset with
`gh release upload "$tag" "$proof_dir/original/$asset" --repo "$repo"`.
If an incorrect upload occupies its name, restore using the same command with
`--clobber`. Download the restored URL and compare it with the archived
original before resuming. If the CLI reported an error but the downloaded
asset matches the candidate exactly, the asset is already verified and needs
no restore. Check the MSI digest remains
`sha256:d726952fbb92c5c63ac9147431a04c3222e78243d2a4608016e77f4f9c975bc8`.
[GitHub release-asset recovery behavior](https://docs.github.com/en/rest/releases/assets?apiVersion=2022-11-28#upload-a-release-asset)
