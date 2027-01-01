# PGVectorRAGIndexer — Team & Organization Deployment Guide

> **For teams and organizations: deploy one shared server and connect desktop clients from any machine on your network. Your data stays on your infrastructure.**
>
> **Which deployment guide is this?**
> This `docs/DEPLOYMENT.md` guide is the team/organization overview for shared
> server mode, desktop client remote setup, server-first automation, and
> platform support. For the deeper production operations runbook covering
> Docker/Kubernetes, reverse proxies, security, backups, monitoring, and
> troubleshooting, see the top-level [DEPLOYMENT.md](../DEPLOYMENT.md).

## Architecture Overview

PGVectorRAGIndexer supports two deployment modes:

1. **Local (default)** — Desktop app runs Docker containers on the same machine
2. **Remote Server Deployment** — Server (Docker) runs on a shared machine, desktop clients connect from anywhere on your network

```
┌─────────────────┐         ┌─────────────────────────────────┐
│  Desktop Client  │  HTTP   │         Server (Docker)          │
│  (Windows/macOS/ │ ──────► │  ┌─────────┐  ┌──────────────┐ │
│   Linux)         │  :8000  │  │ API      │  │ PostgreSQL   │ │
│                  │ ◄────── │  │ (uvicorn)│  │ + pgvector   │ │
│  No Docker req'd │         │  └─────────┘  └──────────────┘ │
└─────────────────┘         └─────────────────────────────────┘
```

---

## Platform Support Matrix

### Server Platforms

| Platform | Support Level | Notes |
|----------|:------------:|-------|
| **Linux** (Docker) | ✅ Supported | Primary target. Use `server-setup.sh`. |
| **macOS** (Docker Desktop) | ✅ Supported | Works, but Docker Desktop licensing applies for commercial use. |
| **Windows** (WSL2 + Docker) | ✅ Supported | Use `server-setup-wsl.sh`. Requires WSL2 + Docker Desktop. |
| **Windows** (bare Python) | ❌ Not supported | pgvector native build on Windows is fragile. Do not attempt. |
| **NAS** (Synology/QNAP) | ⚠️ Best-effort | Community-tested via Docker. Not officially supported. |

### Desktop Client Platforms

| Platform | Support Level | Docker Required? |
|----------|:------------:|:----------------:|
| **Windows** | ✅ Supported | No (remote mode) |
| **macOS** | ✅ Supported | No (remote mode) |
| **Linux** | ✅ Supported | No (remote mode) |

---

## Quick Start: Server Setup

### Linux / macOS

```bash
# One-line install. Prints the API key that the desktop apps need: save it.
curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/server-setup.sh | bash -s -- --generate-key

# Or from a clone, with options
bash server-setup.sh --port 8000 --generate-key
```

### Windows (WSL2)

```bash
# From inside WSL2
git clone https://github.com/valginer0/PGVectorRAGIndexer.git
cd PGVectorRAGIndexer
bash server-setup-wsl.sh --port 8000 --generate-key
```

### Manual Setup

```bash
git clone https://github.com/valginer0/PGVectorRAGIndexer.git
cd PGVectorRAGIndexer
docker compose up -d
```

### Add your license key

Users, roles, the activity log and the other team features start working when
the server has a Team or Organization license key. Paste the key from your
license email in the desktop app, connected with an administrator's API key:
**Settings → License → Enter License Key**. Add further Organization keys under
**Organization → Licenses → Add License Key**; their seats add up.

Without the desktop app, run on the server:

```bash
curl -X POST http://localhost:8000/api/v1/license/install \
  -H "X-API-Key: YOUR_ADMIN_KEY" -H "Content-Type: application/json" \
  -d '{"license_key": "YOUR_LICENSE_KEY"}'
```

Then create the users: see the
[Access Control Guide](ACCESS_CONTROL_GUIDE.md#3-bootstrap-the-admin-key-and-create-users).

---

## Quick Start: Desktop Client (Remote Mode)

### macOS / Linux

```bash
# One-line install with remote backend
curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/bootstrap_desktop_app.sh \
  | bash -s -- --remote-backend http://your-server:8000
```

### Windows (PowerShell)

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/bootstrap_desktop_app.ps1))) -RemoteBackend "http://your-server:8000"
```

### Manual Configuration

1. Install the desktop app normally
2. Open **Settings** tab
3. Switch to **Remote Server** mode
4. Enter the server URL (e.g., `http://192.168.1.100:8000`)
5. Enter your API key

---

## Server-Side CLI

The server includes CLI tools for headless indexing — no desktop GUI required:

```bash
# Index a document (run inside the app container or with venv activated)
docker exec -it vector_rag_app python indexer_v2.py index /app/documents/report.pdf

# List indexed documents
docker exec -it vector_rag_app python indexer_v2.py list

# Search from command line
docker exec -it vector_rag_app python retriever_v2.py "your query"

# Batch reindex all documents
docker exec -it vector_rag_app python scripts/reindex_all.py

# MCP server for AI agent integration
docker exec -it \
  -e PGVECTOR_MCP_BASE_URL=http://localhost:8000 \
  -e PGVECTOR_MCP_API_KEY=pgv_sk_your_key_here \
  vector_rag_app python mcp_server.py
```

The MCP server talks to the public REST API, so it follows the same
authentication, permissions, visibility filtering, and LanceDB readiness checks
as the desktop app.

---

## Server-First Automation Profile (#6b, optional)

For deployments where source folders live on server disks/NAS mounts, scheduled indexing can run server-side.

- Default behavior remains desktop-compatible (`client` scope watched roots).
- Server scheduler is opt-in (`SERVER_SCHEDULER_ENABLED=false` by default).
- Mixed-mode is supported via explicit execution scope per watched root:
  - `client` scope: desktop scheduler for that client
  - `server` scope: server scheduler
- Server-scope scheduled scans run inside the backend scheduler, not through the
  HTTP API rate limiter, so nightly organization indexing is not constrained by
  `API_RATE_LIMIT_PER_MINUTE`.
- Local, uploaded, and server-scheduled indexing have no application-level file
  size cap by default (`MAX_FILE_SIZE_MB=0`). Set a positive value only when an
  organization deliberately wants to reject larger documents.
- Desktop-client bulk imports and client-scope scan requests are marked as
  trusted bulk indexing operations and retry residual 429 responses, so large
  imports do not fail file-by-file under normal rate-limit settings.
- Root path uniqueness is scoped (not global):
  - client scope: unique on `(executor_id, normalized_folder_path)`
  - server scope: unique on `(normalized_folder_path)`
- `execution_scope` changes must use explicit transition API (`POST /watched-folders/{id}/transition-scope`).
- Scope transition is an in-place update (same root row / `root_id`) with preflight conflict checks.
- Wrong-scope scan attempts should be rejected with HTTP 409 (conflict) to prevent duplicate ownership.

Rollout recommendation:
1. Upgrade and migrate database schema.
2. Keep all existing roots client-scoped first (no behavior change).
3. Move selected roots to server scope.
4. Enable server scheduler after validating status endpoints.

See: `docs/RFC_6B_SERVER_FIRST_AUTOMATION.md`.

---

## Version Compatibility

The desktop client checks version compatibility on connect via `GET /api/version`:

```json
{
  "server_version": "2.5.0",
  "api_version": "1",
  "min_client_version": "2.4.0",
  "max_client_version": "99.99.99"
}
```

- Client warns if its version is below `min_client_version`
- Client warns if its version is above `max_client_version`
- API version `"1"` is the current stable API

---

## API Key Management

### Generate a Key (Server-Side)

```bash
# Via API, with an existing administrator's key
curl -X POST "http://localhost:8000/api/v1/keys?name=alice-laptop" \
  -H "X-API-Key: YOUR_ADMIN_KEY"

# Via server-setup.sh
bash server-setup.sh --generate-key
```

### Use a Key (Client-Side)

1. Copy the key from the server output
2. In the desktop app: **Settings** → **API Key** → paste
3. Or via bootstrap: `--remote-backend http://server:8000` (key entered in Settings)

---

## Security Considerations

- **API keys** are required for all data endpoints when connecting remotely
- Keys are hashed (SHA-256) before storage — the raw key is shown only once
- Use HTTPS (via reverse proxy like nginx/Caddy) for production deployments
- The API binds to `0.0.0.0` by default — restrict with firewall rules if needed
- Consider a reverse proxy for TLS termination:

```nginx
# Example nginx config
server {
    listen 443 ssl;
    server_name rag.example.com;

    ssl_certificate /etc/letsencrypt/live/rag.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/rag.example.com/privkey.pem;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

---

## Server-Scope Filesystem Access

When using server-scope watched roots (#6b), the API container must be able to read the source directories. This requires either Docker bind-mounts or bare-metal filesystem access.

### Docker: Bind-Mount Volumes

Add volume entries for every directory that will be registered as a server-scope watched root:

```yaml
# docker-compose.yml
services:
  app:
    image: ghcr.io/valginer0/pgvectorragindexer:latest
    volumes:
      - /srv/shared-docs:/data/shared-docs:ro     # read-only is sufficient
      - /home/team/reports:/data/reports:ro
      - ./backups:/app/backups                     # persist automatic backups on host
    environment:
      - SERVER_SCHEDULER_ENABLED=true
```

> **Important**: The `folder_path` registered via `POST /watched-folders` must be the **container-side** path (e.g., `/data/shared-docs`), not the host-side path.

### Bare-Metal Deployments

When running without Docker, the process user must have read access to all server-scope root paths:

```bash
# Verify the process user can read the directory
sudo -u pgvector ls /srv/shared-docs

# If needed, grant read access
sudo chmod -R o+rX /srv/shared-docs
# Or add the user to the owning group
sudo usermod -aG docs-team pgvector
```

### Permission Troubleshooting

If a server-scope scan fails with "Directory not found" or permission errors:

1. **Docker**: Verify the volume is mounted: `docker exec -it vector_rag_app ls /data/shared-docs`
2. **Docker**: Check mount is not empty (common if host path doesn't exist)
3. **Bare-metal**: Verify `os.access(path, os.R_OK)` returns True for the process user
4. Server-scope root creation validates path existence upfront (`POST /watched-folders` returns 422 if path is missing)

---

## Troubleshooting

### Server won't start
```bash
docker logs vector_rag_app    # Check app logs
docker logs vector_rag_db     # Check database logs
docker compose ps              # Check container status
```

### Client can't connect
1. Verify server URL is correct (include port, e.g., `http://192.168.1.100:8000`)
2. Check firewall allows the port
3. Test with: `curl http://server:8000/api`
4. Verify API key is correct

### WSL2: Port not accessible from network
```powershell
# In PowerShell as admin — allow port through Windows Firewall
netsh advfirewall firewall add rule name="PGVectorRAG" dir=in action=allow protocol=TCP localport=8000
```
