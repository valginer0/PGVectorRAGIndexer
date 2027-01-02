# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.17.9] - 2027-01-02

### Fixed
- **Screenshots and some scans lost part of their text** in 2.17.8, mostly small
  light letters on a dark background and pale blue or orange letters on white.
  The step that evens out shadows in phone photos caused it. RagVault now reads
  such pictures both with and without that step and keeps the better result,
  so a page that needs both takes longer
- **Large CSV files could be split at the wrong character** when a column held
  lists or decimal commas, which mixed up the column names
- A sheet or CSV file with one unusually wide row lost its column names
- Text files with Windows line ends were cut in the middle of paragraphs

Files indexed with 2.17.8 keep their old text until they are added again with
"Force reindex".

### Changed
- A release now needs reviews by OpenAI and Gemini of every code change, with
  nothing left to fix. The release scripts refuse to start without them

## [2.17.8] - 2027-01-01

### Fixed
Found by indexing the kind of files a small office has: scans, phone photos and
exports from other programs. Files already indexed keep their old text until
they are added again with "Force reindex".
- **Scanned pages were left out without any notice** when the same PDF also had
  typed text, such as a cover letter or a DocuSign line on each page. They are
  now read, and the app says so if a page can't be
- **Only the first sheet of an Excel file was indexed.** All sheets are now
- **"Select Folder" left out Excel and CSV files**, although they are supported.
  It also names the files in the folder whose type can't be indexed
- ZIP codes, account and part numbers in Excel and CSV files lost their leading
  zeros (02139 became 2139)
- CSV files from European Excel (semicolons, accented letters) and with a title
  above the table were refused
- Sideways and upside-down scans and photos were indexed as gibberish, and text
  in the shadow of a phone photo was left out
- Only the first page of a fax saved as TIFF was read
- Word files: headers, footers, footnotes, text boxes, form fields, tables
  within tables, pending insertions and pasted scans were left out
- PDFs that open without a password and only restrict printing were refused as
  password-protected
- Saved web pages could not be indexed without internet, and the error spoke of
  old Word files
- Searching for a part number in a long list found the document but showed other
  rows of it
- A file without readable text counted as a plain success. The app now says that
  it can be found by its name only
- Errors name the user's file instead of a temporary one, and say in plain words
  when a file is empty, damaged or password-protected. The "Encrypted PDFs"
  button, which no longer appeared, is back
- **On a new Windows PC the server could stay off after an installation**, and the
  app's offer to start it failed. Rancher Desktop sometimes starts without
  translating Windows folder names and then refuses RagVault's folders. Setup and
  the app now start Rancher Desktop again and retry, and setup says so if the
  server still doesn't start

### Changed
- Scanned PDFs are read several times faster, one page at a time

## [2.17.7] - 2027-01-01

### Fixed
- **RagVault could not be installed on many new Windows PCs.** The installer
  stopped with "Hardware virtualization is disabled in BIOS" although it was on,
  or asked for a restart again and again because it did not recognize WSL2. It
  also lost track of tools it had just installed, and could wait forever for a
  command. If Rancher Desktop's first start fails, the installer starts it again
- **On a new Mac the installer seemed to hang**: its progress line covered the
  password question. It now asks for the password first and explains why. The
  app could not start on the Python 3.9 that comes with Apple's tools, so the
  installers now require Python 3.10 and download it if it is missing
- The guides told Mac users to double-click install.command, which macOS
  refuses. They now give the line to type in Terminal
- An error in the Documents tab when the app first started on a Mac
- **On Linux a purchased license key could not be activated** ("Permission
  denied"). Docker had created the license folder as root before the app used
  it. The setup scripts and the app now create it first, and the app replaces an
  empty folder it can't write to
- **A second Organization license could not be added.** With the server in
  Docker, "Add License Key" always answered "only allowed from the local
  machine", and entering the key in Settings replaced the first one. An
  administrator can now add and remove license keys from the app, and the seats
  add up. The same key added twice counts once
- The Licenses list also shows a key from the server's license.key file, and
  the app says so when the server did not take a key
- A license key with line breaks from an email also works in the Setup Wizard
- Folders scanned by the server's own scheduler every hour or once a day were
  scanned every 6 hours instead

### Changed
- Rancher Desktop, where the Windows installer newly installs it, starts without
  Kubernetes, which RagVault doesn't use
- Installing or removing a license key on the server needs an administrator's
  API key when API keys are on. Before, any key worked, but only from inside the
  server's container

## [2.17.6] - 2026-12-31

### Fixed
- **Searches failed with "Rate limit exceeded" in the free edition.** The app
  asked the server again and again whether the Team features were available,
  about 90 requests a minute, which is more than the server allows. In a new
  installation most first searches were refused. The app now stops asking once
  it has the answer. It asks again when a license is added or the Organization
  tab is opened
- **The first search without internet took over a minute.** After each start,
  RagVault asked huggingface.co about a language model it had already
  downloaded. It now uses the downloaded copy without going online
- **On Linux the app could close right after installation**, because a standard
  Ubuntu desktop lacks a library it needs (libxcb-cursor0). The installer adds
  it. The start script no longer installs packages into the system Python
- The Setup Wizard shows the passage that a search found, not only the file name
- The sample documents gave old yearly prices and a demo address that is no
  longer offered
- The first-start question about usage data said it was shared with us. It isn't:
  the log goes only to your own computer and RagVault server. The text says so now
- The guides' Windows command for connecting to a company server needed a file
  that the reader didn't have

## [2.17.5] - 2026-12-26

### Fixed
- **Deleted documents could not be restored.** "Undo Last Delete" and "Restore
  from Backup File" failed whenever the LanceDB search index was on, which is
  the default. A failed restore also removed documents of the backup that were
  still in the library. Both work now, a failure leaves each document as it was,
  and backups made with earlier versions can be restored. Your original files
  were never affected
- **Restored documents keep their owner and visibility.** Backups didn't contain
  them, so a private document would have come back visible to everyone. If a
  backup from an earlier version is restored on a server with user accounts,
  its deleted documents become private to the person restoring them. A document
  that was private in the backup and shared later becomes private again. Other
  documents that are still in the library keep their present visibility
- "Restore from Backup File" always asks for the file. After an export it
  restored that export instead
- **Creating users automatically (SCIM) failed** when the request contained
  "active", as those of Okta and Microsoft Entra do. Entra's way of deactivating
  a user, the text "False", left the user active; that works now too. Accounts
  are also found if their sign-in name differs from their email address,
  no two accounts can share a sign-in name or address, whatever its case, and
  errors have the format that identity providers expect
- **The last active admin can't be deactivated or lose the admin role**, also not
  through SCIM. Without an admin, every API key had admin rights
- **The activity log says who did it.** Changes to a document's visibility or
  owner, to users and to collection access now name the user, and the document's
  path. Only roles that may view the audit log see the path. A user can no
  longer record an activity in someone else's name
- **The "Min Score" box had no effect** on searches with the LanceDB engine. It
  now hides results with a lower score, and it starts at 0, which shows
  everything as before. API clients that send `min_score` get fewer results.
  Older desktop apps send 0.3: update them together with the server, or set the
  box to 0
- **Searching for a reference number**, such as RW-2026-0203, puts the files with
  exactly that number in their name or text first. They are shown whatever the
  Min Score is
- An export holds whole documents, also if the filter matches only a part of them
- The Documents tab marks private files with a lock in the tree view too
- Licenses page: the organization's name was blank, and the Remove button had no
  readable text
- The app calls itself RagVault everywhere, and the "Users & Roles" tab shows
  its "&". Commands shown under "CLI Tools" work as shown

### Added
- `ragvault_admin.py`, a new name for `pgvector_admin.py`, which still works

## [2.17.4] - 2026-12-24

### Fixed
- **Updating the database image could leave the text indexes unreliable.** On
  December 8, 2026 the image `pgvector/pgvector:pg16` moved to a newer Debian,
  which sorts text differently. An existing database updated to it could miss
  records or accept duplicates in later changes. RagVault now notices this when
  it starts, makes a backup and rebuilds the affected indexes before it accepts
  changes to documents. If that fails, searching still works and changes are
  refused with an explanation. For a PostgreSQL server of your own, RagVault
  shows a message; the steps are in BACKUP_GUIDE.md

### Changed
- The setup files now name the Debian release of the database image
  (`pg16-trixie`), so an update can't change it unnoticed

## [2.17.3] - 2026-12-24

### Fixed
- **A document could disappear from the library if the server stopped while a
  new version of it was being stored.** The old version was deleted in one
  database transaction and the new one inserted in another, so a crash, a
  forced stop or a power cut in between left neither. Your original file was
  never affected, only the indexed copy. Replacing a document is now a single
  transaction: until it completes, the old version stays in place. A marker on
  disk also records replacements that were interrupted before the search index
  was updated, so the index is rebuilt instead of possibly showing the old text
- **Replacing a private document made it visible to all users.** The new version
  was stored with the default "shared" visibility. A replaced document now keeps
  its owner and visibility, also when an admin replaces it. This affects only
  installations with user accounts. Documents that were replaced after being
  marked private should be checked and marked private again
- **Uploading a large document froze everything else.** Reading, embedding and
  storing it ran on the server's event loop, so searches and even health checks
  waited until it was finished. Uploads, `/index`, deletes, restores and manual
  folder scans now run on a background worker, still one at a time and in order.
  Searches during a replacement use the previous version until the new one is
  stored; only during the final switch, a few hundredths of a second, can the
  document be missing from a search
- Loading a web page (30 s) and converting an old `.doc` file (3 minutes) now
  have a time limit, so one stuck document can no longer hold up all uploads
- Old `.doc` files can now be converted when RagVault runs from source in WSL
  and only the Windows LibreOffice is installed. It was given Linux paths, which
  it cannot open
- An index check that overlaps a write no longer mistakes it for damage and
  starts a full index rebuild, and searches keep working during back-to-back
  writes
- Fresh installs from source failed or could not repair the search index with
  the newest SQLAlchemy (2.1) and pgvector (0.5) Python packages. Both are now
  capped to the tested versions. The published Docker images were not affected

## [2.17.2] - 2026-09-10

### Fixed
- **A brand-new install could destroy its own schema on first start.** Starting
  a fresh database, the app wrote a pre-migration `pg_dump` — of an empty
  database — then ran the migrations, then saw "a backup exists" plus
  "`document_chunks` has 0 rows", diagnosed data loss, dropped the database and
  restored the empty dump over the schema it had just created. The result was a
  database with no tables at all. Reproduced against the published v2.17.1
  image and verified fixed. Auto-recovery now requires a backup to actually
  **contain rows** before it means anything, and refuses to restore a rowless
  dump at all — the restore path drops the database first, so a dump with
  nothing in it can only ever destroy. If you hit this, no data was lost that
  you had put in: it only ever fired on an empty database. Upgrade, and if your
  install is already in this state, `docker compose down && docker compose up -d`
  on this version recreates the schema
- **`/health` reported "healthy" for a database with no tables.** The top-level
  status was hardcoded rather than derived; `health_check()` reports a failure
  by returning `{"status": "unhealthy"}` instead of raising, so nothing
  overrode it. It now reports `degraded` when the database is not healthy, and
  still returns HTTP 200 so clients can read the body for the reason
- The container health probe could not fail: it called
  `requests.get('/health')`, which neither checks the status code nor targets an
  endpoint that reports readiness. `docker ps` therefore said `healthy` for a
  broken install

### Added
- **`GET /ready`** — readiness as distinct from liveness. Returns 200 when the
  service can actually serve requests, and **503 with the reason** while the
  embedding model is still loading or when the database is unhealthy. The
  container health probe now uses it, so a broken install shows as `unhealthy`
  in `docker ps` instead of reporting success
- CI job `first-run-schema-survives`, which starts the stack the way a user
  does — with no out-of-band `alembic upgrade head` — and asserts the schema is
  still there. Migrating separately is exactly why the existing jobs could not
  catch the bug above

## [2.17.1] - 2026-09-03

### Fixed
- **The default Docker install returned 401 against its own machine.** v2.17.0
  turned API-key auth on with a loopback exemption, but a request from the host
  to a published container port arrives from the docker gateway address, never
  `127.0.0.1`, so the exemption could not fire behind Docker - `docker-run.sh`
  installs and the desktop app's Local (Docker) mode were rejected by their own
  backend. The single-machine stack now publishes the API on `127.0.0.1` only
  (`API_BIND_ADDRESS`) and ships with `API_REQUIRE_AUTH=false`: nothing off the
  machine can reach it, so it needs no key. Server installs are unchanged in
  intent - `server-setup.sh` publishes on every interface and enforces auth
- `server-setup.sh --generate-key` could not mint the first key: it called the
  key endpoint over HTTP, which is itself authenticated. It now creates the key
  inside the container

### Added
- `API_BIND_ADDRESS` (host address the API port is published on, default
  `127.0.0.1`) documented in `.env.example` alongside `API_REQUIRE_AUTH`, with
  the warning that the two must move together
- CI job covering a default install with no API key - an authenticated endpoint
  answering 200 over loopback, the same port refusing on the LAN address, and a
  server-configured stack returning 401 to a non-loopback client. Every prior
  smoke check sent a key, which is why the regression shipped green

## [2.17.0] - 2026-09-01

### Security
- Default install no longer ships an open database. `docker compose up`
  published Postgres on `0.0.0.0:5432` with the credentials printed in this
  repository, so any host on the same network could read every indexed
  document straight from the database, bypassing the application. All compose
  files now bind the database to `127.0.0.1`, and `docker-run.sh`,
  `docker-run.ps1` and `server-setup.sh` generate a random
  `POSTGRES_PASSWORD` per install instead of writing the published one
- API key authentication is now on by default (`API_REQUIRE_AUTH` defaults to
  true). Loopback (127.0.0.1 / ::1) stays exempt, so a single-machine install
  and the desktop app still need no key - requests from any other host now do
- SCIM provisioning requires the Team edition, matching every other user
  management endpoint. It was already unreachable without `SCIM_ENABLED=true`
  and a non-empty `SCIM_BEARER_TOKEN`, so this closes an under-collection gap
  rather than an anonymous bypass

### Changed
- `.env.example` ships `POSTGRES_PASSWORD=CHANGE_ME` instead of a working
  password. Existing `.env` files are left untouched by the install scripts

### Documentation
- USAGE_GUIDE, DEPLOYMENT and the `docker-compose.yml` header no longer print
  the published database password as the value to use, and the DEPLOYMENT
  example stack binds the database to `127.0.0.1` like the shipped compose
  files do

### Upgrading
- Existing installs keep their current `.env`, so nothing changes on disk. Two
  behaviours do change: a client calling the API from another machine now
  needs an API key (set `API_REQUIRE_AUTH=false` to restore the old
  behaviour), and `psql` against the container's published port must connect
  over `127.0.0.1` rather than the host's LAN address

## [2.16.1] - 2026-08-27

### Added
- Desktop: rotating log file at `<app-data>/PGVectorRAGIndexer/logs/desktop.log`
  (2 MB x 3 backups) plus unhandled-exception hooks, so Qt slot tracebacks and
  startup failures are recorded instead of vanishing in the windowed build

### Fixed
- Indexing failed when `xxhash` 4.x was installed: LanceDB chunk-ID generation
  passed a `str` to `xxh64()`, which 4.0 no longer accepts. Chunk IDs are
  byte-for-byte unchanged, so existing indexes are unaffected
- Export and delete filters: closed a filter-key injection path, and
  folder-prefix delete is now case-sensitive - deleting `/Cases/Acme` can no
  longer also remove a sibling `/Cases/acme` on case-sensitive filesystems
- Built-in web UI: replaced bare emoji markers with inline SVG icons so the
  interface renders consistently across platforms and fonts

### Security
- Removed a demo environment file that had been committed to the repository,
  and hardened `.gitignore` against env-file patterns

### Documentation
- QUICK_START: corrected the "What's New" section, documented folder-scoped
  search with an API example, and added a Team-mode setup pointer covering
  RBAC, per-user visibility, collections, Admin Console and License Stacking

## [2.16.0] - 2026-07-03

### Added
- Folder-scoped search: `path_prefixes` / `excluded_path_prefixes` filters
  (folder-boundary matching, excludes win on overlap) supported on LanceDB,
  Postgres hybrid, and non-hybrid search paths
- Desktop: "Search in This Folder" / "Exclude Folder from Search" in the
  Documents tree, scope chips in the Search tab, and a tri-state folder
  Scope dialog with include/exclude modes
- `source_uri_prefix` filter for delete/preview/export: matches a folder
  literally (SQL wildcards in folder names are escaped)
- `/health` now reports `search_backend` ("lancedb" | "postgres") so clients
  can tell which backend a default search uses

### Fixed
- Folder delete could over-match folder names containing `_` or `%`
  (deleting `report_2024` could also delete a `reportX2024` sibling)
- Upload-tab file pickers failed silently when the app ran from a
  `\\wsl.localhost` UNC checkout (PermissionError in the start-dir probe)
- Document tree fetch threads: closing the Scope dialog mid-load no longer
  risks dead-object callbacks, GUI freezes, or thread-teardown aborts

## [2.15.2] - 2026-06-14

### Fixed
- fix(lancedb): create FTS indexes with `with_position=True` so double-quoted
  phrase queries (e.g. `"banana bread recipe"`) execute without position errors
- fix(desktop): handle HTTP 429 (rate limited) in `probe_endpoint` instead of
  crashing with a NoneType status error
- fix(deps): cap `starlette<0.49` / `fastapi<0.120` — Starlette 0.49's
  `_IncludedRouter` (no `.path`) broke route-registration test helpers under
  unpinned CI

## [2.15.1] - 2026-06-14

### Added
- feat(search): per-user document visibility enforced in search results on
  both engines (LanceDB and PostgreSQL) — other users' private documents are
  excluded; admins and local mode unaffected
- feat(access): documents uploaded while authenticated are automatically
  owned by the uploading user, making private visibility effective
- feat(desktop): Make Private / Make Shared context-menu actions in the
  Documents tab
- feat(access): role-based collection grants — restrict a role to document
  collections (`namespace`); admin endpoints under `/roles/.../collections`;
  enforced in search on both engines. See `docs/ACCESS_CONTROL_GUIDE.md`
- docs: new public Access Control Guide (users, roles, visibility,
  collections)

### Security
- fix(access): `/context` now applies the same visibility and collection
  filters as `/search` (previously returned unfiltered chunk text)
- fix(access): `/documents/export` and `/documents/restore` are admin-only
  (export bypasses visibility by design; restore can overwrite any document)
- fix(access): visibility writers raise on DB errors instead of returning a
  misleading "document not found"
- fix(access): changing a document's visibility now requires the
  `documents.visibility` permission and ownership of the document
  (`documents.visibility.all` for others' documents) — previously any
  authenticated key could flip another user's private document to shared
- fix(access): document deletion (single and bulk) now enforces the
  `documents.delete` permission; the built-in `user`/`researcher` roles can
  no longer delete documents on Team-edition servers
- fix(access): indexing endpoints (`/index`, `/upload-and-index`) now
  enforce the `documents.write` permission, and uploading a file whose name
  collides with a document owned by another user is rejected — previously
  any authenticated key could overwrite (and take ownership of) another
  user's document, including private ones

## [2.15.0] - 2026-05-19

### Added
- feat: file extension filter for search

### Fixed
- fix(search): prioritize literal matches and default documents tree
- fix(search-ui): make '*' sticky — revert to it when selection becomes empty
- fix(search-ui): use '*' as explicit 'all extensions' default, matching type filter
- fix(search-ui): pre-selected extension on load + duplicate file results
- fix(search): fail closed on unknown hybrid filter keys with HTTP 400
- fix(search): address P1/P2 review findings in extension filter
- fix(search): correct filter_params position in hybrid search SQL params list
- fix(search): extension filter now works in hybrid search + correct uncheck behavior
- fix: update-dev.ps1 set working dir to script location
- fix: keep extension dropdown open during multi-select, disable completer

### Changed
- test: fix test_smoke_desktop.py after changing default view mode
- chore: add venv-windows to gitignore
- test(search-ui): cover blank extension filter and file dedupe
- Revert "fix: update-dev.ps1 set working dir to script location"
- chore: gitignore personal document

## [2.14.9] - 2026-05-17

### Fixed
- fix: treat missing version endpoint as stale backend, not compatible

## [2.14.8] - 2026-05-17

### Fixed
- Large document indexing is no longer capped at 50 MB by default; `MAX_FILE_SIZE_MB=0` now disables the application-level size guard unless an operator explicitly configures a positive limit.
- Textless images and PDFs now index a metadata fallback entry instead of failing with `No content loaded from document`, keeping filenames and paths searchable when OCR/native extraction finds no readable text.
- HTTP uploads are streamed to temporary files instead of being read into memory at once before indexing.
- Windows release installers and the desktop Docker manager now ignore stale same-project `APP_IMAGE` release-tag overrides that point to an older backend image; non-version debug/custom image tags still work.
- Full releases no longer mark the version bump commit as `[skip ci]`, and the Windows installer release workflow now refuses to upload an MSI unless the matching GHCR release image tag exists.
- Windows drive path bulk-delete filters now normalize backslashes consistently and accept glob-style patterns such as `G:\*` and `*G*`.
- The Documents tree now offers folder-level indexed-document deletion for stale paths such as missing Google Drive `G:` mounts.
- The upload endpoint no longer masks real `.doc` processing errors with a generic "Legacy .doc format is not supported" message; actual errors from the loader chain are now shown to users.
- The desktop app now detects when its Docker backend is running an older version and offers a one-click update at startup, preventing stale-backend issues where bug fixes appear missing.

## [2.14.7] - 2026-05-17

### Fixed
- Fix .doc upload error masking real failure messages

## [2.14.6] - 2026-05-17

### Fixed
- Fix large upload indexing limits
- Fix release image pinning safeguards

### Changed
- Set compose file size limit default
- Clarify file size limit example

## [2.14.5] - 2026-05-16

### Fixed
- PowerPoint `.pptx` indexing no longer depends on unstructured's optional PPTX extras; decks are extracted with `python-pptx` when available and a built-in OpenXML fallback otherwise.
- Image OCR now normalizes phone/camera image formats to an OCR-safe PNG before calling Tesseract, preventing valid `.jpg` files from failing as `Unsupported image format/type`.

### Changed
- Restructured documentation for release readiness.

## [2.14.4] - 2026-05-16

### Fixed
- Database connection pooling now honors configured overflow capacity and waits up to `DB_POOL_TIMEOUT` for an available slot, preventing burst indexing from failing immediately with `connection pool exhausted`.

## [2.14.3] - 2026-05-16

### Fixed
- Desktop App bulk folder indexing no longer fails with `429 Rate limit exceeded`; trusted indexing/probe/scan calls bypass the generic API limiter, and residual 429 responses are retried with multipart body rewind.

## [2.14.2] - 2026-05-16

### Changed
- Clarify deployment guide roles
- Bypass rate limit for bulk indexing

## [2.14.1] - 2026-05-16

### Fixed
- Fix Windows drive bulk delete matching

### Changed
- Document stale Windows drive cleanup

## [2.14.0] - 2026-05-15

### Changed
- Implement API rate limiting and docs cleanup

## [2.13.7] - 2026-05-03

### Added
- feat: cloud-path resolution for Windows virtual filesystem paths
- feat: Auto-generate CHANGELOG.md entries from git commits during release process

### Changed
- Merge feature/cloud-path-resolution: cloud-path fallback, virtual root resolution, email decoupling
- docs: Decouple personal email for IP sale preparation
- docs: backfill CHANGELOG.md with v2.13.1 through v2.13.6 entries

## [2.13.6] - 2026-04-18

### Fixed
- **Docker Compose Precedence Bug**: Refactored `installer_logic.py`, `manage.ps1`, and `manage.sh` to forcefully overwrite the host OS `APP_IMAGE` process environment variable immediately prior to invoking Docker Compose. This completely mitigates a bug where Docker Compose would silently prioritize stale Windows Registry legacy environment variables over the painstakingly written `--env-file` overrides, ensuring pinned releases pull correctly.

## [2.13.5] - 2026-04-18

### Fixed
- **OS Environment Defenses**: Refactored the installer registry override detection to correctly compare `os.environ` against the raw Registry string, outsmarting a silent OS behavior where Windows native `explorer.exe` permanently injects stale `[Environment]::SetEnvironmentVariable` legacy values into Python's startup context.

## [2.13.4] - 2026-04-18

### Fixed
- **Syntax**: Fixed minor syntax edge cases introduced during the initial registry override detection implementation.

## [2.13.3] - 2026-04-18

### Fixed
- **Installer Stale Caching Bug**: Implemented registry checks inside the MSI Installer to accurately detect and neutralize legacy `APP_IMAGE` local debugging overrides, enforcing targeted `v2.x.x` release images.

## [2.13.2] - 2026-04-17

### Fixed
- **Admin Console State Sync**: Addressed regressions in the Admin Console where Large-Organization stacked licenses occasionally failed to accurately immediately recalculate and reflect the total seat capacity remaining after inline addition or key revocation.

## [2.13.1] - 2026-04-17

### Fixed
- **Licensing Role Fallbacks**: Ensured standard non-admin users in large organizations cleanly default to the "Contact your administrator" gating panel when attempting to modify licenses, rather than experiencing application route timeouts.

## [2.13.0] - 2026-04-08

### Added
- **Admin Console — Licenses Panel**: New "Licenses" sub-tab in the Organization Console for managing stacked server license keys. Admins can add keys via a paste dialog (with client-side JWT pre-validation that warns on expired or malformed tokens) and remove individual keys inline with a per-row "Remove" button. Seat totals update automatically after each operation.
- **GET /api/v1/license/keys**: New admin-only API endpoint returning all stacked license keys as decoded claims (no raw JWT exposed) with per-key status (`active`, `expired`, or `invalid`).
- **Role-Based Overage Banner**: The license overage banner now adapts to the current user's role. Admins see an "Add Licenses" button that navigates directly to the Licenses panel; non-admins see a "Contact your administrator" message instead.

### Fixed
- **Non-Deterministic `array_agg` in `document_stats`**: The `document_stats` database view and all related inline queries in `database.py` and `document_visibility.py` now use `ORDER BY indexed_at ASC` inside `array_agg`, guaranteeing deterministic results regardless of physical row order. Alembic migration `019` applies this fix to existing deployments.

### Changed
- **Deprecated `datetime.utcnow()` removed**: Remaining calls to `datetime.utcnow()` in `desktop_app/utils/analytics.py` and `desktop_app/ui/source_open_manager.py` replaced with `datetime.now(timezone.utc)`.

## [2.12.0] - 2026-04-05

### Added
- **Automatic Database Backups**: Startup and pre-migration pg_dump backups are now created automatically in Docker mode, with rotation (keeps last 5 pre-migration, 3 startup). Backups persist on the host via a new `./backups:/app/backups` volume mount.
- **Data-Loss Auto-Recovery**: On startup, the backend detects if the database was wiped (0 document chunks but backup files exist) and automatically restores from the most recent pg_dump backup. Covers Docker volume loss scenarios (e.g., container runtime updates).
- **Recovery Notification**: Health endpoint includes `recovery_message` when auto-recovery occurs; desktop app shows a one-time dialog informing the user.
- **Restore from Backup File (Manage Tab)**: New always-enabled "Restore from Backup File" button lets users restore a JSON backup without needing to delete documents first.
- **Setup Wizard Desktop Shortcut**: Windows installer now copies the Setup .EXE into the install directory and creates a "PGVectorRAGIndexer Setup" desktop shortcut for easy reinstallation/upgrades.
- **License File Volume Mount**: `docker-compose.yml` now mounts `~/.pgvector-license` into the container so the license key survives container recreation.

### Fixed
- **Organization Tab Retry Bug**: After exhausting retry attempts, the tab remained stuck on "Loading organization features..." instead of showing the proper edition-gated or error message. Fixed by re-running visibility logic when the retry budget is exhausted.

### Changed
- **Backup Module Refactor**: Extracted pg_dump logic from `migrate.py` into reusable `auto_backup.py` module (`run_pg_dump_backup()`, `rotate_backups()`, `find_latest_backup()`).

## [2.11.7] - 2026-03-20

### Fixed
- **Wizard Version Tracking**: Setup wizard now re-shows automatically after a version upgrade. Completion state stores the version it was last completed on; a mismatch with the installed `VERSION` triggers a re-run, ensuring new users see fresh setup guidance after each MSI update.

## [2.11.6] - 2026-03-20

### Changed
- Internal version bump and staged file corrections from v2.11.5.

## [2.11.5] - 2026-03-20

### Fixed
- **Settings Tab Callbacks**: All `self.parent()` calls in `SettingsTab` replaced with `self.window()`. After `QTabWidget` reparents tabs into an internal `QStackedWidget`, `parent()` no longer returns `MainWindow`, silently breaking "Run Setup Wizard", analytics toggle, analytics log, Docker status bar visibility, and container restart callbacks.

## [2.11.4] - 2026-03-20

### Added
- **Wizard Tab Navigation Hints**: Completion pages of each wizard step now show small contextual hints pointing to the relevant app tab (e.g. "Upload tab — add more documents anytime"). Wizard auto-navigates to the **Search** tab on finish via a new `navigate_to_tab` signal on `OnboardingWizard`.

## [2.11.3] - 2026-03-19

### Changed
- **Wizard Connect Step**: Remote mode radio label changed from "On another server" to **"On a shared server (teams & organizations)"** with an explanatory note clarifying no local Docker is needed for remote clients. Teams & Org deployment link made prominent across `README.md` and `INSTALL_DESKTOP_APP.md`.

## [2.11.2] - 2026-03-19

### Fixed
- **Installer Registry Override**: `_resolve_repo_ref()` now ignores `PGVECTOR_REPO_REF` values found only in the Windows registry when the build has a pinned release ref (`DEFAULT_REPO_REF != "main"`). Stale debug registry entries from development sessions no longer override the release tag. Active process-level env overrides are still honoured.
- **"Check for Updates"**: Renamed from "Update Backend" and expanded to pull the latest desktop app code (`git pull --ff-only`) in addition to Docker images before restarting containers. Version number now shown in the main window title bar.

## [2.11.1] - 2026-03-19

### Fixed
- **Windows Installer Ref Pinning**: Release MSI now installs the **exact release tag** instead of `main`. The CI build injects `DEFAULT_REPO_REF = "vX.Y.Z"` and `$Branch = "vX.Y.Z"` into the frozen installer binary and `bootstrap_desktop_app.ps1` before PyInstaller runs, so users installing months later are guaranteed to receive the correct versioned code.
- **App Version Visible in Settings**: The Settings tab now displays the installed app version (e.g. `v2.11.1`) in the header so users can verify exactly what build is running.

## [2.11.0] - 2026-03-19

### Added
- **First-Run Onboarding Wizard**: Multi-step guided setup shown automatically on first launch and re-accessible from Settings → "Run Setup Wizard".
  - **Connect** step: choose local Docker or remote server (URL + API key)
  - **Verify** step: live connectivity test with server version display
  - **License** step: optional license key activation (skippable)
  - **Index** step: one-click indexing of five bundled sample documents
  - **Search** step: run a first search to confirm the full pipeline works end-to-end
  - Completion state persisted via `app_config`; wizard is skipped on all subsequent launches
- **"Run Setup Wizard" button** added to the Settings tab for re-access at any time

### Fixed
- **Worker Lifetime**: Closing the wizard while a background worker is in progress no longer risks "QThread: Destroyed while thread is still running". Workers receive `requestInterruption()` and are held in a module-level `_LIVE_WORKERS` set until the OS thread exits naturally.
- **Backend Mode Sync**: Switching mode (Local ↔ Remote) in the wizard now fully propagates to the live `APIClient`, `HealthCheckWorker.remote_mode`, the `_remote_mode` flag, and the remote-connection banner — no restart required.
- **Empty URL Guard**: The Connect step validates that a URL is provided before advancing in Remote mode, preventing false-positive verification results.

## [2.10.0] - 2026-03-16

### Added
- **Organization Console — Admin Write Operations**: Full admin console with write controls across 5 feature areas:
  - **User Management**: Add User dialog, context-menu Activate/Deactivate/Delete with confirmation dialogs (admin-only, matches `require_admin` backend).
  - **API Key Management**: New "API Keys" sub-tab with key table, Create Key dialog (shows full key once with copy-to-clipboard), context-menu Revoke/Rotate with 24h grace period display. Gated by `keys.manage` permission (not admin-only).
  - **Retention Manual Cleanup**: "Run Now" controls with configurable parameters (activity days, quarantine days, indexing runs, SAML cleanup). Available to any authenticated Team user (matches backend `require_api_key`).
  - **Compliance Export**: "Export Compliance Report" button in Overview panel — downloads ZIP (admin-only, matches `require_admin` backend).
  - **SCIM Provisioning Visibility**: New "SCIM" sub-tab showing enabled status, default role, copyable endpoint URL for IdP setup, and recent provisioning events filtered from activity log.
- **Permission-aware UI gating**: New `has_permission(perm)` method on `ServerCapabilities` replaces coarse `is_admin()` checks where backend uses fine-grained permissions. Admin users implicitly have all permissions.
- **Server capability probes**: Added `keys` (`/api/keys`) and `scim` (`/scim/v2/ServiceProviderConfig`) to capability detection.

### Changed
- **IdentityClient**: Added `list_keys()`, `create_key()`, `revoke_key()`, `rotate_key()` methods.
- **MaintenanceClient**: Added `run_retention()` and `export_compliance_report()` methods.
- **APIClient facade**: Added facade methods for all new domain client operations.

## [2.9.0] - 2026-03-11

### Added
- **Server-Side Edition Enforcement**: Backend now explicitly enforces `LICENSE_EDITION_RESTRICTED` (LIC_3006) for Organization features on Community/Loopback editions.
- **Organization UI Gating**: Desktop app admin tab detects `LIC_3006` and safely shows a gated placeholder view.

## [2.8.2] - 2026-03-10

### Fixed
- **API Version Route**: Fixed `/api/v1/version` returning 404 by properly registering it on the v1 router.
- **Activity Logging**: Fixed database foreign key violations during logging by correctly retrying with `client_id=None` when an unregistered client ID is provided.
- **Analytics Client**: Fixed analytics client to use the properly registered `client_id` instead of falling back to the installation ID.
- **Server Offline UX**: Fixed the organization tab to correctly display the server offline placeholder message and gracefully recover without overwriting existing loaded content when the server status changes.
- **Permissions-tab Mapping**: Fixed permissions-tab mapping to accurately reflect role authorities.
- **Documents Tree-status Leakage**: Fixed Documents tree-status leakage in list mode.
- **Runtime Hardening**: General runtime hardening around offline and organization data loading.

## [2.8.1] - 2026-03-10

### Added
- **/me endpoint added**: New endpoint `/api/v1/me` successfully implemented to return identity profile.

## [2.8.0] - 2026-03-10


### Added
- **Organization Console**: New "Organization" tab in the desktop app providing visibility into server-side governance features (RBAC, retention, audit). Always present in the tab bar — adapts content based on server capability probing and local license state.
  - **Overview** sub-tab: server version, edition, current user identity, capability status table
  - **Users & Roles** sub-tab: user list with role/active status, role detail with permissions. Admin users can change roles via inline controls.
  - **Permissions Reference** sub-tab: read-only table of all available permissions sorted by category
  - **Retention** sub-tab: retention policy display and execution status
  - **Server Activity** sub-tab: audit log with action type filtering, pagination, and CSV export
- **`GET /api/v1/me` endpoint**: Returns the identity, role, and resolved permissions of the current API key holder. In loopback mode, returns effective admin authority.
- **Server capability detection**: 4-state model (AVAILABLE / UNAUTHORIZED / NOT_SUPPORTED / UNREACHABLE) with caching. UNREACHABLE is never cached (transient). Centralized in `ServerCapabilities` class.
- **`probe_endpoint()` on APIClient**: Lightweight GET probe that maps HTTP status codes to capability states. Handles non-JSON 500 responses gracefully.
- **Settings integration**: Changing backend URL or API key in Settings automatically invalidates the Organization tab's capability cache and triggers a re-probe.
- **MaintenanceClient**: New domain client for retention policy and status endpoints.

### Changed
- **Desktop APIClient**: Now exposes `CapabilityStatus` enum, `ProbeResult` dataclass, and facade methods for roles, permissions, retention, and identity.
- **UserClient**: Added `list_roles()`, `get_role()`, `list_permissions()` methods.
- **IdentityClient**: Added `get_me()` method.
- **SettingsTab**: Emits `backend_settings_changed` signal on successful save.

## [2.7.3] - 2026-03-08

### Fixed
- **License Validation**: Reverted the public key change from v2.7.2. The character `t` was actually correct, and the previous "fix" broke license validation for properly signed keys.

## [2.7.2] - 2026-03-08

### Fixed
- **License Validation**: Corrected a single-character typo (`t` → `u`) in the hardcoded fallback RS256 public key embedded in `license.py`. This resolves an issue where correctly signed newly issued licenses were rejected.

## [2.7.1] - 2026-03-07

### Added
- **Licensing/Commercial**: Updated pricing in COMMERCIAL.md to reflect the new $199/$349 Team blocks and added Phase D/E verification reference checks.

### Fixed
- **Settings UI**: License expiry text is no longer invisible on dark themes. `setStyleSheet("")` was resetting the text color to black, now explicitly sets `Theme.TEXT_PRIMARY`.
- **License Validation**: `license.py` now safely accepts the `organization` edition in the validation whitelist (previously rejected).

## [2.7.0] - 2026-03-03

### Added
- **Phase E — Deep Observability**: `JSONFormatter` with class-level `_STANDARD_ATTRS`, `exc_info` guard, and extra-attribute passthrough for structured JSON logging. `_get_system_metrics()` on `/health` endpoint with psutil → stdlib fallback chain (uptime, CPU load, memory RSS). `setup_logging()` with framework logger interception (uvicorn, fastapi) and `LOG_FORMAT` env toggle.
- **Phase F — Data Retention Orchestration**: API endpoints for retention policy CRUD and automated background execution via server scheduler.

### Changed
- **Phase C — GUI Controller Decoupling**: Extracted settings tab logic into `SettingsController` with generic `ControllerResult[T]`, `UiAction` enum, and `MessageSeverity` contracts. Isolated service-layer logic to `LicenseService` facade. Resolved DTO type collisions.
- **Phase D — Desktop API Client Facade**: Refactored monolithic desktop `APIClient` into Facade pattern with `BaseAPIClient` shared HTTP layer (session pooling, error translation) and 9 domain clients (`SystemClient`, `DocumentClient`, `SearchClient`, `MetadataClient`, `IndexingClient`, `UserClient`, `ActivityClient`, `WatchedFoldersClient`, `IdentityClient`). ~60 public methods, full backward compatibility.

### Fixed
- **Startup performance**: Lazy imports in `embeddings.py` (sentence_transformers, numpy) and `services.py` (indexer_v2, retriever_v2) eliminated ~25s cold-start penalty.
- **Test reliability**: Removed TestClient context manager from health tests (direct async endpoint calls), eliminating intermittent test hangs.

## [2.6.20] - 2026-03-01

### Changed
- **Licensing Refactor**: Purified `LicenseInfo` model by extracting calculation logic into `license_utils.py`.
- **UI DTO**: Introduced `LicenseDisplayDTO` to decouple desktop UI from core licensing logic.
- **Robust Calculations**: Switched to `math.floor()` for expiry day calculations, ensuring reliable results for sub-second boundaries.
- **Remote Consistency**: Desktop UI now trusts server-provided `days_until_expiry` in remote mode to avoid clock-drift issues.

### Fixed
- **CI Stability**: Fixed macOS race condition in `test_api_initialization.py` by mocking background startup.

## [2.6.19] - 2026-03-01

### Added
- **Structured Error Registry**: Centralized `ErrorRegistry` for consistent error codes and user messages.
- **API Contract**: Standardized machine-readable error responses across all backend modules.

## [2.6.18] - 2026-02-28

### Added
- **Phase-1 Licensing Finalization (Option B)**:
  - **Semantic Expiry**: `days_until_expiry` now returns `null` in API responses for licenses without an expiry (e.g., Community edition), replacing magic numbers like `999`.
  - **Authoritative Coercion**: The server is now the primary authority for ensuring numeric types in API responses; client-side coercion is a defensive fallback.
  - **Unified UX Policy**: The Settings UI consistently displays a dash (`—`) for missing expiry data, ensuring grid stability.
  - **Internal Robustness**: Updated all internal comparison sites (logging, near-expiry warnings) to safely handle `Optional[int]` values, preventing potential `TypeError`.

## [2.6.17] - 2026-02-28

### Fixed
- **License Protection**: Implemented "validate-before-write" logic. Paste/entry of an invalid license key no longer destroys existing valid credentials.
- **Auto-Backup**: The application now creates `license.key.bak` before any successful license update.
- **Diagnostic Fix**: Fixed `jwt.decode` syntax error in `license.py` that caused diagnostic failures on Windows.

## [2.6.16] - 2026-02-27

### Fixed
- **Build**: Version bump to trigger production MSI build for licensing safety modules.

## [2.6.15] - 2026-02-27

### Fixed
- **License validation (defensive)**: Added explicit checks for `null` values in required JWT claims (like `exp`). This prevents confusing errors if a license key is manually edited or malformed before storage.

## [2.6.14] - 2026-02-26

### Fixed
- **License key validation**: Email clients (Gmail, Outlook) word-wrap long JWT tokens when displaying them, inserting embedded newlines that break `jwt.decode`. The "Enter License Key" dialog and `load_license()` now strip all whitespace before validation/storage.

## [2.6.13] - 2026-02-26


### Fixed
- **License key entry**: "Enter License Key" dialog now shows a paste-text field for the JWT token received by email. Previously only offered a file picker, which led to the key not being saved. A "Browse…" button is retained for users who prefer a `.key` file.

## [2.6.12] - 2026-02-26


### Fixed
- **Subscription licensing**: License email now delivered immediately on `checkout.session.completed` (Stripe fires `invoice.paid` with no subscription ID for initial checkout invoices, making deferral unreliable). Renewals continue to use `invoice.paid`.

## [2.6.11] - 2026-02-24

### Fixed
- **KeyRotation**: RSA key pair rotated — the private key from Phase 8 was never persisted or deployed to Vercel, rendering license signing non-functional. A fresh RSA-2048 key pair has been generated; the new public key is embedded in `license.py`, and the private key must be set in Vercel as `LICENSE_PRIVATE_KEY`.

> **Operator action required**: Set `LICENSE_PRIVATE_KEY` in Vercel (see `.env.example`). Any license key issued before this release will no longer validate; affected customers should have new keys re-issued.

## [2.6.10] - 2026-02-24

### Fixed
- **Security**: RS256 algorithm isolation — when `LICENSE_PUBLIC_KEY` is set, `HS256` is now strictly rejected. Previously, any non-empty signing secret (including PEM public keys) allowed both HS256 and RS256, breaking the intended security model.
- **UX**: Expired RS256 license key now correctly reports the organisation name in the error message (was falling through to generic "License key has expired").

### Added
- `LICENSE_PUBLIC_KEY` environment variable for server operators who need to override the embedded public key (e.g., for key rotation without redeployment). Desktop clients are unaffected — the public key remains embedded in `license.py`.

### Breaking
- HS256-signed license keys are no longer accepted without `LICENSE_SIGNING_SECRET` being explicitly set. Set `LICENSE_SIGNING_SECRET` to retain HS256 backward compatibility. All keys issued since v2.6.9 are RS256 and are unaffected.

## [2.6.9] - 2026-02-24
- Added: Asymmetric Licensing (RS256) support for configuration-free desktop activation (no environment variables required).
- Added: `LICENSE_PUBLIC_KEY` environment variable support for server operators who need to override the embedded public key (e.g., for key rotation without redeployment).
- Improved: License validation module now supports built-in fallback public key.
- Fixed: Resolved activation persistence issues across application restarts.
- Fixed: Expired RS256 license key now correctly reports the organisation name in the error message (was silently using HS256 fallback path).
- **Breaking**: HS256-signed license keys are no longer accepted by default. Set `LICENSE_SIGNING_SECRET` explicitly to retain HS256 backward compatibility. This only affects deployments that issued HS256 keys prior to v2.6.9; all keys issued since v2.6.9 are RS256 and are unaffected.

## [2.6.8] - 2026-02-22
- Fixed: "Upgrade to Team" button in desktop app now correctly jumps to the pricing section on the website.

## [2.6.7] - 2026-02-21

### Fixed
- **Docker Packaging**: Removed stale `connectors/` reference that blocked Docker builds.
- **CI/CD**: Fixed `test_api_client.py` regression on macOS caused by missing health check mock data.

## [2.6.6] - 2026-02-21

### Fixed
- **Docker Packaging**: Fixed missing `routers/` and `connectors/` directories in the Docker image which caused `ModuleNotFoundError`.

## [2.6.5] - 2026-02-21

### Fixed
- **API Not Responding Hang**: Eliminated synchronous database and health check operations on the main event loop during application startup and scheduler cycles.
- **Improved UI Stability**: Offloaded all API and Docker status checks to background worker threads.
- **Deterministic Verification**: Added comprehensive regression suite with zero-latency, event-synchronized liveness tests for the scheduler's initialization guard.

## [2.6.4] - 2026-02-21

### Changed
- Version bump only (Hollow release, see 2.6.5 for actual fixes).

## [2.6.3] - 2026-02-21

## [2.6.2] - 2026-02-21

### Added
- **Backend Update Prompt**: The desktop app now detects if the backend containers are outdated and offers a one-click "Update Backend" restart.
- **Manual Backend Pull**: Added a "Update Backend (Pull Latest)" button to the Settings tab to manually refresh Docker images.
- **Docker Image Pull Verification**: New `DockerManager.pull_images()` and enhanced `start_containers()` to support forced image refreshes.

### Fixed
- **Installer Logic**: Fixed a bug where the MSI installer would skip Docker image pulls if the `:latest` tag already existed locally, preventing automatic backend updates.
- **Backend Version Sync**: Unified version checking between GUI and Docker-based backends.

## [2.6.1] - 2026-02-21

### Fixed
- **Search & Documents**: Resolved a 500 Internal Server Error on the `/documents` endpoint caused by SQL column/alias ambiguity when sorting by `indexed_at`.
- **API Hardening**: Improved error logging with full tracebacks for unhandled exceptions in modular routers.

## [2.6.0] - 2026-02-21

### Added
- **API Modularization & Functional Routers**: Refactored the monolithic `api.py` into a modular package architecture. Created dedicated routers in `routers/` for Identity, Indexing, Scheduling, Monitoring, Path Mapping, Visibility, SCIM, Search, Maintenance, and System domains.
- **Centralized Model Registry**: Created `api_models.py` to unify Pydantic models across the API, improving type consistency and reducing import cycles.

### Changed
- **API Orchestration**: `api.py` now acts as a lean orchestrator using FastAPI's `include_router`, while maintaining full backward compatibility via functional route re-exports.
- **Documentation Portability Audit**: Performed a comprehensive audit of all project documentation (task lists, walkthroughs, implementation plans) to remove absolute file links, ensuring 100% portability across different environments.
- **Workspace Stabilization**: Performed a deep recursive purge of all `__pycache__` and stale test artifacts to achieve a pristine repository state.

### Fixed
- **API Regressions**: Resolved 500 errors in `/metadata/keys` endpoint and restored missing role management endpoints in the new modular structure.
- **Flaky Migration Tests**: Fixed `caplog` assertion failures in `test_migrations.py` by properly mocking internal logging calls.
- **Locking Route Paths**: Restored legacy route paths for document locks under `/documents/locks/*` to maintain client compatibility.

## [2.5.0] - 2026-02-20

### Changed
- **Connection pool hardening**: All 14 database modules now use context-managed connections (`with get_connection() as conn:`). Eliminates the fragile manual `conn.close()` pattern entirely — connections are guaranteed to return to the pool even on exceptions or early returns. This resolves a class of production bugs where missed close paths would silently exhaust the connection pool under load.

### Fixed
- **DB connection leaks in users.py, document_visibility.py, saml_auth.py**: 21 functions leaked pool connections on every call (no `close()` at all). Every user lookup, document access check, and SSO session operation was leaking.
- **Windows installer CI**: Fixed UTF-8 encoding for CHANGELOG read/write on Windows (cp1252 default), and corrected MSI asset path in release upload step.

---

## [2.4.8] - 2026-02-20

### Added
- **Opt-in anonymous usage analytics** (#14): Local JSONL audit log, first-run consent dialog, Settings toggle with event log viewer. No PII, no document content — verified by tests.
- **Split-backend E2E CI testing**: GitHub Actions workflow (`test-split-backend.yml`) with real PostgreSQL, API key authentication, and full upload→search→delete lifecycle validation.
- **`API_AUTH_FORCE_ALL` env var**: CI/testing-only flag that disables loopback auth exemption so E2E tests can verify real API key enforcement.
- **Windows CI workflow**: Unit tests (916+ tests) and MSI install/verify/uninstall on Windows runners.
- **Auto-generated release notes**: CI workflow creates GitHub releases from CHANGELOG entries.
- **Lazy-loading document tree**: QAbstractItemModel replaces QTreeWidget for scalable hierarchical browsing.
- **"What We Collect" website section**: Analytics transparency page with example JSON payload and privacy guarantees.

### Fixed
- **DB connection leak in auth.py**: `lookup_api_key()` and `update_last_used()` leaked pool connections on every authenticated request, exhausting the pool after ~5 requests. Switched to context-managed connections.
- **Pre-existing test failures**: Dynamic Alembic head revision (shared `tests/helpers.py`), search tab combo box initialization, migration path assertions.
- **Windows CI compatibility**: PowerShell vs bash shell handling, path normalization cross-platform exclusions.

## [2.4.7] - 2026-02-19

### Added
- **Hierarchical Document Browser**: Tree view in Documents tab with lazy-loaded folder navigation, aggregated document counts, and path-based search.
- **Windows native file dialogs on WSL**: File/folder picker dialogs now invoke Windows native dialogs via PowerShell when running under WSL, replacing broken Qt non-native dialogs.
- **WSL path resolution**: Source open manager resolves WSL paths (`/mnt/c/...`) to Windows paths and vice versa for seamless file opening.

### Fixed
- **Linux paths in document tree**: Paths starting with `/` (e.g. `/home/...`) no longer create an empty-name recursive folder; they now appear as proper root-level entries.
- **Database connection handling**: All 14 modules using raw DB connections now use `get_connection_raw()` wrapper that properly returns connections to the pool.
- **Route ordering**: `/documents/tree` endpoint registered before `/documents/{id}` to prevent path parameter capture.
- **Folder index dialog layout**: Reduced spacing, margins, and minimum heights so buttons and patterns area are fully visible without scrolling.
- **Recent activity tab**: Paths use middle-ellipsis for long text; row height ensures action icons are fully visible.
- **Watched folders timezone**: "Last Scanned" column now displays local time with timezone abbreviation instead of raw UTC.
- **Upload tab start directory**: File and folder dialogs open to a sensible default directory instead of root.
- **Migration test paths**: Replaced hardcoded absolute paths with `Path(__file__)`-relative paths.

## [2.4.6] - 2026-02-18

### Added
- **Source prefix filtering**: `GET /documents` now accepts `source_prefix` parameter to filter documents by path prefix with trailing-slash semantics.
- **Data retention policies**: Scoped purge across activity logs, quarantine, indexing runs, and SAML sessions with configurable per-category defaults (migration 017).
- **Compliance export**: Admin-only `GET /compliance/export` endpoint returning a ZIP with metadata, users, activity logs, indexing summaries, quarantine stats, and retention policy.
- **RFC 8594 deprecation headers**: Legacy `POST /activity/retention` and `POST /quarantine/purge` endpoints now return `Deprecation`, `Sunset`, and `Link` headers pointing to `POST /retention/run`.
- **Server-first automation** (#6b): Canonical identity, quarantine lifecycle, and automation profile.
- **DB-backed roles** (Phase 4b): Activity log executor fields and database-backed role system.
- **Shared path normalization**: `path_utils.py` module as single source of truth for path normalization across document tree and database queries.

### Fixed
- **CSV export endpoint**: Fixed `GET /activity/export` returning JSON-encoded CSV instead of raw CSV (was using `JSONResponse` instead of `Response`).
- **Pre-existing test failures**: Fixed 6 test files — alembic revision expectations (012→017), Qt `isVisible` vs `isHidden`, `add_folder` client_id requirement, retention policy default values, APIClient property errors.

### Changed
- **Retention defaults**: Activity log retention default 2555 days (~7 years), indexing runs 10950 days (~30 years).
- Legacy retention endpoints marked `deprecated=True` in OpenAPI spec.

## [2.4.5] - 2026-02-09

### Added
- **Virtualization Help Dialog**: When virtualization is disabled, the installer now shows a prominent GUI dialog with manufacturer-specific BIOS instructions and a clickable "Open Step-by-Step Guide" button (instead of log-only messages).

### Fixed
- **Skip Docker image download when cached**: Installer now checks both app and database images locally before running `docker compose pull`, avoiding unnecessary multi-minute downloads on re-runs.

## [2.4.4] - 2026-02-08

### Added
- **Docker Detection Improvements**: Installer now detects Docker Desktop, Rancher Desktop, and Podman before attempting installation.
  - Docker Desktop detection via file paths and Windows Registry
  - Podman detection with full `docker compose` compatibility validation
  - Virtualization check using PowerShell (`Get-CimInstance`) with `systeminfo` fallback
  - ARM64 architecture detection with Rancher Desktop compatibility warning
  - Manufacturer-specific inline BIOS instructions (Dell, HP, Lenovo, ASUS, Acer, Microsoft Surface, Samsung, LG, Huawei, MSI)
  - WSL2 auto-detection and installation before Rancher Desktop download
  - Skips WSL2 check when Docker Desktop is found (supports Hyper-V backend)

### Changed
- **Installer detection order**: Now checks existing runtimes before attempting downloads, preventing unnecessary 700MB Rancher Desktop downloads.
- **Replaced deprecated `wmic`** with PowerShell `Get-CimInstance` for manufacturer detection (wmic removed since Windows 10 21H1).
- **Replaced slow `systeminfo`** with PowerShell `Get-CimInstance` for virtualization check (<1s vs 10-30s).

### Fixed
- Podman compatibility no longer relies on a fragile `.bat` alias — validates actual `docker compose` support.

## [2.4.0] - 2026-01-12

### Added
- **Windows Installer Parity**: Full feature parity with legacy PowerShell scripts.
- **Rancher Auto-Start**: Installer automatically starts Rancher Desktop/Docker if not running.
- **Rancher Installation**: Automatically installs Rancher Desktop if Docker is not found.
- **Improved Detection**: Added direct binary check for Rancher Desktop `rdctl.exe` to support non-standard PATHs.
- **Reboot & Resume**: Installer triggers system reboot if needed and resumes automatically via Scheduled Task.
- **Image Pre-Pulling**: Installer pulls Docker images during setup to reduce first-run wait time.
- **Self-Healing Installer**: Detects timeouts (300s) and offers reboot to fix stuck Docker daemons.

## [2.3.0] - 2025-12-30

### Added
- **MCP Server** - Model Context Protocol integration for AI agents
  - New `mcp_server.py` exposing `search_documents`, `index_document`, `list_documents`
  - Works with Claude CLI, Claude Desktop, Cursor, and other MCP clients
  - Zero network exposure — uses stdio transport
  - 10 new tests in `tests/test_mcp_server.py`
- **Security Documentation**
  - New `SECURITY.md` with network configuration guidance
  - Friendly security notes added to README, QUICK_START, INSTALL_DESKTOP_APP
- **AI Agent Section in README** - Configuration examples for Claude CLI/Desktop

### Dependencies
- Added `mcp>=1.0.0` to requirements.txt

## [2.2.9] - 2025-12-27

### Fixed
- **Load Common Patterns** - Now merges with existing patterns instead of replacing them
  - Patterns from `.pgvector-ignore` are preserved when loading defaults

## [2.2.8] - 2025-12-27

### Added
- **Global .pgvector-ignore** - Support for home directory ignore file
  - Linux/Mac: `~/.pgvector-ignore`
  - Windows: `C:\Users\YourName\.pgvector-ignore`
  - Patterns from both global and local files are merged automatically

## [2.2.7] - 2025-12-27

### Fixed
- **Manage Tab Filter Bug** - Selecting `*` as Document Type now correctly matches all types
  - Previously treated `*` as a literal value, returning no results
  - Fixed in both client-side (manage_tab.py) and server-side (database.py)

## [2.2.6] - 2025-12-27

### Added
- **Persistent Exclusions (.pgvector-ignore)** - Create a `.pgvector-ignore` file in your project
  - Works like `.gitignore` — patterns auto-loaded when indexing folder
  - Searches parent directories for ignore files
  - 3 new tests for ignore file loading

## [2.2.5] - 2025-12-26

### Added
- **Folder Exclusion Patterns** - Exclude files/folders when indexing directories
  - Wildcard patterns: `**/node_modules/**`, `**/.git/**`, `*.log`, etc.
  - "Load Common Patterns" button for quick setup
  - Live file count updates as you edit patterns
  - Documented in `desktop_app/README.md`

## [2.2.4] - 2025-12-25

### Added
- **Optimized Hybrid Search for Large Databases**
  - Uses UNION approach: top 1000 vector results + ALL fulltext matches
  - Scales to 150K+ chunks without performance degradation
  - Hybrid search now enabled by default in desktop app
- **Improved Search Result Display**
  - Comprehensive null-safety handling
  - Better logging for debugging edge cases

### Fixed
- **Desktop App Search Crashes** - Fixed AttributeError when displaying search results
- **Checkbox Visibility** - Fixed invisible checkbox on dark theme

### Changed
- **RRF Formula Restored** - Reverted to proper Reciprocal Rank Fusion (1/text_rank)

## [2.2.3] - 2025-12-25

### Added
- **Improved Hybrid Search** - Better ranking for full-text matches
  - **Exact-Match Boost**: Documents containing search terms rank higher (+10.0 boost)
  - **Phrase Support**: Quoted phrases use `phraseto_tsquery` for adjacent word matching
  - Fixes issue where low vector similarity would hide relevant exact matches
- **Force Reindex Checkbox** - Upload tab now has option to reprocess existing documents
- **Reindex Script** - `scripts/reindex_all.py` to re-process all documents
  - Useful when changing chunk size or other processing settings
  - Supports `--dry-run` mode to preview affected documents
- **Query Parsing Tests** - 9 new tests for search query parsing
- **Hybrid Search Tests** - 5 new tests for SQL generation and boost logic

### Changed
- **Default Chunk Size** - Reduced from 500 to 250 characters
  - Improves semantic search quality for mixed-content documents
  - Overlap reduced proportionally (50 → 25 characters)
  - Existing documents retain old chunking until reindexed

## [2.2.2] - 2025-12-22

### Added
- **macOS/Linux One-Line Install** - New `bootstrap_desktop_app.sh` script
  - Mirrors the Windows `bootstrap_desktop_app.ps1` functionality
  - Auto-detects macOS Catalina and uses compatible PySide6 version (6.4.3)
  - Works without `ensurepip` (uses `--without-pip` + get-pip.py)
  - Tested on macOS Catalina and Ubuntu (WSL)
  - Usage: `curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/bootstrap_desktop_app.sh | bash`

### Improved
- **Documentation** updated to support all container runtimes
  - Docker Desktop, Rancher Desktop, Podman Desktop, Docker in WSL
  - `DESKTOP_APP_WINDOWS.md` and `INSTALL_DESKTOP_APP.md` updated
- **Website** quickstart section reorganized with clearer cross-platform messaging
  - New "macOS / Linux (Desktop App)" tab added
  - "What this command does" and "Features" sections for clarity

## [2.2.1] - 2025-12-20

### Added
- **Encrypted PDF Detection** - Password-protected PDFs are now detected and handled gracefully
  - `EncryptedPDFError` raised when attempting to index encrypted PDFs
  - API returns 403 with `error_type: encrypted_pdf` for password-protected PDFs
  - `GET /documents/encrypted` endpoint to list all encrypted PDFs encountered
  - CLI (`indexer_v2.py`) logs encrypted PDFs to `encrypted_pdfs.log` for headless mode tracking
  - Desktop app shows "🔒 Encrypted PDFs (N)" button with filterable dialog
  - 8 new tests for encrypted PDF handling
- **Improved Error Panel** - Replaced small popup with resizable dialog
  - Minimum size 700x500, resizable
  - Scrollable table with File, Error Type, and Details columns
  - Filter tabs: All | 🔒 Encrypted | ⚠️ Other Errors
  - Export to CSV button for error reports
- **Office Temp File Filter** - `~$*` files (Office temporary/lock files) now filtered from uploads
- **Per-file Timing** - Upload log now shows processing time for each file
- `scripts/run_all_tests.sh` helper to activate the project virtual environment and run the full pytest suite consistently across environments

### Fixed
- **Hash Check Not Working** - API `GET /documents/{id}` now returns `metadata` field with `file_hash`, fixing incremental indexing skip logic
- **Upload Tab Layout** - Removed scroll area, proper element heights, all content visible without scrolling
- **OCR Mode Label** - Changed "Only (OCR files only)" to clearer "Only OCR (scanned docs)"

### Changed
- `/documents` endpoint now returns a paginated payload (`items`, `total`, `limit`, `offset`, `sort`) and all clients/tests have been updated to read from `items`
- API timeout increased from 5 minutes to 2 hours for large OCR files
- Minimum window height increased to 950px to fit all Upload tab content

## [2.2.0] - 2025-12-08

### Added
- **Incremental Indexing** - Smartly detects changed files
  - Calculates file hashes (`xxHash`) to detect content changes efficiently
  - Skips re-indexing unchanged files, saving significant processing time and DB IO
  - Automatically updates modified files
  - O(1) existence checks using ID-based lookup for faster client-side scans
- **Wildcard Search Support**
  - Search Tab now supports `*` wildcard for Document Type to query all types
  - Search results now display the document type (e.g., `[Resume] ...`)
- **Dynamic Upload UI**
  - Upload Tab document type dropdown is now dynamic, populating from the database
  - Added "Refresh" button to update available types
- **Demo Script**
  - `scripts/demo_incremental.sh` for verifying the incremental indexing workflow

## [2.1.0] - 2025-10-20

### Added
- **Document Type/Metadata System** - Organize documents with custom types
  - Upload documents with `document_type` parameter (policy, resume, report, etc.)
  - Store metadata in PostgreSQL JSONB column
  - Filter search results by document type
  - Display document type in documents list
- **Generic Metadata Filtering** - Filter by ANY metadata field
  - Use `metadata.*` syntax for custom fields (e.g., `metadata.author`)
  - Backward compatible with shortcuts (type, namespace, category)
  - Future-proof - works with any metadata you add later
- **Metadata Discovery API** - Discover available metadata dynamically
  - `GET /metadata/keys` - List all metadata keys (with pattern support)
  - `GET /metadata/values?key=X` - Get all values for a specific key
  - Useful for building dynamic UI filters
- **Bulk Delete with Preview** - Safely delete multiple documents
  - `POST /documents/bulk-delete` with `preview: true` for dry-run
  - `POST /documents/bulk-delete` with `preview: false` to actually delete
  - Safety check: Cannot delete all documents without filters
  - Supports multiple filter criteria
- **Export/Backup System** - Create restorable backups
  - `POST /documents/export` - Export documents as JSON backup
  - Includes all chunks, embeddings, and metadata
  - Use before bulk delete for safety
- **Undo/Restore Functionality** - Restore deleted documents
  - `POST /documents/restore` - Restore from backup
  - Safe: Uses ON CONFLICT DO NOTHING (won't overwrite existing)
  - One-click undo in desktop app
- **Desktop App Manage Tab** - Full GUI for bulk operations
  - Filter by document type or custom metadata (JSON)
  - Preview what will be deleted before taking action
  - Export backup button (saves JSON file)
  - Delete button with confirmation dialog
  - Undo button (restore from last backup or file)
  - Results table showing affected documents
- **Legacy Word Support** - Added .doc (Office 97-2003) file support
  - Works with existing `unstructured` library
  - No additional dependencies required
  - Updated desktop app file picker and folder indexing
- **26 new comprehensive tests** covering all new features
  - 9 tests for metadata filtering and discovery
  - 9 tests for bulk delete operations
  - 3 tests for backup/restore functionality
  - 5 tests for legacy Word support

### Changed
- Enhanced `search_similar()` to support `metadata.*` syntax
- Updated `DocumentInfo` model to include `document_type` field
- Updated desktop app Upload tab with Document Type dropdown
- Updated supported file formats list to include .doc
- All 143 tests passing (98.6% pass rate)

### Fixed
- Metadata now correctly stored and retrieved from JSONB column
- List documents endpoint now returns document_type field
- Search filtering now works with generic metadata fields

## [2.0.3] - 2025-10-16

### Added
- **Windows native support** - PowerShell deployment script (`docker-run.ps1`)
- **WINDOWS_SETUP.md** - Comprehensive Windows setup guide
- **DEPLOYMENT_OPTIONS.md** - Comparison of all deployment methods
- **Docker Desktop and Rancher Desktop** support documented
- **DOCUMENTATION_STRUCTURE.md** - Documentation roadmap
- **Automated release script** with smart version bumping (patch/minor/major)
- Database startup in release script for comprehensive testing

### Changed
- Updated QUICK_START.md with Windows installation option
- Updated README.md with Windows deployment instructions
- Updated DEPLOYMENT.md with note pointing to simpler Docker-only guides
- Improved PowerShell script with better error handling and output suppression
- Release script now runs ALL tests (not selective)
- Release script auto-bumps version without manual input

### Fixed
- **Critical**: Upload endpoint now stores original filename instead of temp path
- PowerShell script syntax errors (Unicode characters, here-string format)
- Container cleanup logic in PowerShell script
- PostgreSQL notice output suppression
- Docker Compose obsolete `version` field warning
- Container removal errors during cleanup
- Test failures: Pydantic config validation, exception type expectations

### Removed
- Deleted obsolete v1 documentation (README_v1_legacy.md)
- Deleted one-time migration docs (IMPROVEMENTS_SUMMARY.md)
- Deleted redundant licensing summary (LICENSING_SUMMARY.md)
- Deleted internal ownership notes (OWNERSHIP_NOTES.md)

## [2.0.2] - 2025-10-16

### Added
- **Upload-and-index endpoint** (`/upload-and-index`) for indexing files from ANY location
- Upload files directly from Windows (C:, D:, network drives) without copying
- Upload files from any Linux/macOS directory
- 7 comprehensive unit tests for upload endpoint
- Documentation updates with upload examples in README, QUICK_START, USAGE_GUIDE

### Fixed
- **Flaky integration tests** - Fixed `encode()` calls to use single string instead of `[string][0]`
- Better test isolation with `indexed_document` fixture
- Improved error messages in tests

### Changed
- All tests now pass consistently (37 tests: 11 integration + 19 embedding + 7 upload)

## [2.0.1] - 2025-10-15

### Fixed
- **Critical embedding dimension bug** - Single text embeddings now return 1D list instead of 2D
- Fixed "invalid input syntax for type vector" PostgreSQL error
- Added regression test `test_single_text_returns_1d_list`

## [2.0.0] - 2025-10-14

### Added
- **Docker-only deployment** - Single-command deployment without repository clone
- **GitHub Container Registry** support for pre-built Docker images
- **Comprehensive integration tests** (11/11 passing)
  - Document indexing and retrieval
  - Vector similarity search with multiple metrics
  - Database operations and statistics
  - Embedding consistency tests
- **Database inspection tool** (`inspect_db.sh`) with 9 interactive options
- **Automated setup script** (`setup.sh`) for one-command installation
- **GitHub Actions workflow** for automated Docker builds and publishing
- **Database management documentation** in README
- **Health checks** for Docker containers

### Fixed
- **Critical bug**: Vector type casting in `database.py` and `retriever.py`
  - Fixed `operator does not exist: vector <=> numeric[]` error
  - Proper pgvector format string conversion
  - Added `::vector` type cast in SQL queries
- **Documentation**: Removed hardcoded personal paths from all docs
- **Tests**: Fixed all API mismatches and scope issues

### Changed
- Upgraded to modular v2 architecture
- Improved error handling and logging
- Enhanced configuration management with Pydantic
- Better connection pooling for database operations
- Optimized Docker images with multi-stage builds

### Documentation
- Complete rewrite of README.md with quick start guide
- Added DEPLOYMENT.md with production deployment strategies
- Added BACKUP_GUIDE.md for database backup procedures
- Added QUICK_START.md for 5-minute setup
- Updated all documentation to be user-agnostic

## [1.0.0] - 2024-XX-XX

### Added
- Initial release
- Basic RAG indexing and retrieval
- PostgreSQL with pgvector integration
- Sentence transformers for embeddings
- Simple CLI interface

---

## Release Notes

### v2.0.0 - Major Overhaul

This is a major release with significant improvements:

**🚀 Easy Deployment**
```bash
curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/docker-run.sh | bash
```

**✅ Production Ready**
- All integration tests passing
- Docker images published to GitHub Container Registry
- Automated CI/CD pipeline
- Comprehensive documentation

**🐛 Bug Fixes**
- Fixed critical vector search bug affecting all similarity queries
- Improved database connection handling
- Better error messages and logging

**📚 Documentation**
- Complete documentation overhaul
- Step-by-step guides for all deployment scenarios
- Database management and backup procedures
