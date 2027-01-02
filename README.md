# PGVectorRAGIndexer v2.17.9
![MCP Compatible](https://img.shields.io/badge/MCP-compatible-blue)

**RagVault** — Self-hosted, privacy-first document search for individuals and organizations. Index PDFs, Word and Excel documents, presentations, text files, web content, and scanned documents. Find information using keywords or natural-language semantic search. Your documents stay on your own infrastructure.

> **Start here:**
> - 🟢 **Most Users (Desktop App)**: [INSTALL_DESKTOP_APP.md](INSTALL_DESKTOP_APP.md)
> - 🏢 **Teams & Organizations**: [DEPLOYMENT.md](docs/DEPLOYMENT.md) — one shared server, many desktop clients
> - 🔐 **Access Control**: [ACCESS_CONTROL_GUIDE.md](docs/ACCESS_CONTROL_GUIDE.md) — roles, private documents & collections
> - ⚡ **Quick 5-Minute Setup (Docker)**: [QUICK_START.md](QUICK_START.md)
> - 🔵 **Usage & API Reference**: [USAGE_GUIDE.md](USAGE_GUIDE.md)
> - **Developer example**: [Run the scanned-PDF OCR and REST retrieval demo](docs/examples/ragvault-ocr/README.md)

> **Commercial use?**  
> PGVectorRAGIndexer is free for personal use, education, research, and evaluation.  
> Production, CI/CD, or ongoing internal company use requires a commercial license.  
> [Current Self-Service pricing](https://www.ragvault.net/#pricing) · [Terms](https://www.ragvault.net/self-service-terms-2026-11-18.html) · [Commercial licensing details](./COMMERCIAL.md).

---

### What it looks like

**[▶ Watch the walkthrough](https://www.ragvault.net/demo.html)** — every tab of
the desktop app, plus short clips of single features. Also
[on YouTube](https://youtu.be/mkApaBOb7OQ).

Ask a question in plain language; get the passage that answers it. This query
shares no keywords with the document that answers it — the retention policy
never says "how long" or "destroying":

![Semantic search over a document set](docs/images/search-example.png)

Everything indexed stays on your machine, listed and deletable:

![Document library](docs/images/document-library.png)

*Screenshots use a synthetic corpus for a fictional firm ([`demo_corpus/`](demo_corpus/)) — no real documents.*

---

### 🤔 In Plain English (What does this actually do?)

> **Imagine a magic bookshelf** that reads and understands every book, document, and note you put on it. When you have a question, you don't have to search for keywords yourself—you just ask the bookshelf in plain English (like "How do I fix the printer?" or "What was our revenue last year?"), and it instantly hands you the exact page with the answer.
>
> **Best of all? It lives 100% on your own hardware.** Your documents never get sent to the "cloud" or some stranger's server. Whether on your laptop or your company's server, your data stays yours.

Most search bars are dumb—they only find exact word matches. If you search for **"dog"**, they won't find **"puppy"**.

**This system is smart.** It reads your documents, understands the _meaning_ behind the text, and lets you search using natural language.

---

### 🔒 Designed for Trust, Not the Cloud

What this system does **not** do is just as important as what it does.

PGVectorRAGIndexer does **not** upload your documents to external services or rely on any external AI service.
Everything runs on your own infrastructure — your laptop for personal use, or your company's server for teams.

This design is intentional. It means:
- Your files never leave your infrastructure
- The application runtime requires no mandatory accounts, cloud subscriptions, or hidden data flows
- You can use it safely with personal, private, or sensitive documents

**Policy:** PGVectorRAGIndexer is local-only by design — your data stays on your hardware, and we do not offer hosted indexing or storage.

Unlike chat-based tools, this app focuses on **search and discovery**, not conversation.  
It helps you *find and rediscover* documents by meaning — even when you don’t remember the exact words.

---

### 🖥️ Choose Your Deployment

> **For teams and organizations, run PGVectorRAGIndexer on a shared server and connect Windows/macOS/Linux desktop clients remotely. No Docker needed on client machines.**

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  Desktop     │     │  Desktop     │     │  Desktop     │
│  (Windows)   │     │  (macOS)     │     │  (Linux)     │
└──────┬───────┘     └──────┬───────┘     └──────┬───────┘
       │                    │                    │
       └────────────────────┼────────────────────┘
                            │ HTTP
                   ┌────────▼────────┐
                   │  Shared Server  │
                   │  (Docker)       │
                   │  Centralized    │
                   │  indexing,      │
                   │  search, audit  │
                   └─────────────────┘
```

| | **Personal / Desktop** | **Team / Organization Server** |
|-------|------------------------|-------------------------------|
| **Best For** | Individual use | Teams, departments, companies |
| **Architecture** | Everything on one machine | Shared server + desktop clients |
| **Setup** | One-click installer | Deploy server, install desktop clients |
| **Docker** | Required locally | Server only — clients need no Docker |
| **Admin Controls** | Single user | Users, roles, audit logs, retention |
| **Data** | Your machine only | Centralized — IT-managed, backed up |
| **Guide** | [INSTALL_DESKTOP_APP.md](INSTALL_DESKTOP_APP.md) | [DEPLOYMENT.md](docs/DEPLOYMENT.md) |

Both modes run **entirely on your hardware** — no cloud, no external services, your data never leaves your network.

> **💡 CLI is also available** in both modes for power users:
> - Batch processing
> - Scripting and automation
> - Headless usage
>
> CLI requires the backend running (via Docker or Desktop App).

---

## 🋹 What's New in v2.17.9

### 🆕 Latest Fixes (v2.17.9)

- **✅ Reads Screenshots Again**: Version 2.17.8 lost part of the text in screenshots and in some clean scans, mostly small light letters on a dark background. RagVault now reads such pictures in two ways and keeps the better result. A page that needs both takes longer.
- **✅ Reads Large CSV Files Correctly**: Files with lists or decimal commas in a column are no longer split at the wrong character, and one unusually wide row no longer hides the column names.
- **✅ Keeps Paragraphs Together**: Text files with Windows line ends are no longer cut in the middle of a paragraph.
- **✅ Add Files From 2.17.8 Again**: Files indexed with version 2.17.8 keep their old text until you add them again with **Force Reindex**. This matters for screenshots, scans, and CSV, Excel and text files.

### Recent Fixes (v2.17.8)

- **✅ Reads Scans It Used to Skip**: Scanned pages are read even when the same PDF also has typed text, such as a cover letter. Sideways scans, every page of a TIFF fax and text in the shadow of a phone photo are read too.
- **✅ Reads Whole Excel and Word Files**: All sheets of an Excel file are indexed, ZIP codes and part numbers keep their leading zeros, and **Select Folder** no longer leaves out Excel and CSV files. In Word files, headers, footers, footnotes, text boxes and pasted scans are read.
- **✅ Says When Something Could Not Be Read**: The app points out files without readable text, and names the files in a folder whose type it can't index.
- **✅ Starts Reliably on a New Windows PC**: Setup repairs Rancher Desktop when it refuses RagVault's folders, which could leave the server off after an installation.
- **✅ Add Older Files Again**: Files indexed with an earlier version keep their old text until you add them again with **Force Reindex**.

### Recent Fixes (v2.17.7)

- **✅ Installs on a New Windows PC**: Setup no longer stops with a wrong "virtualization is disabled" message, and no longer asks for the same restart again and again.
- **✅ Installs on a New Mac**: The installer asks for your password where you can see it, and downloads a newer Python when the Mac has only Apple's version 3.9. Start it from Terminal; the guide shows the line to type.
- **✅ License Keys Work on Linux**: A purchased key could be refused with "Permission denied". The app now repairs the folder for it.
- **✅ More Than One Organization License**: An administrator can add a second license key in the app, and the seats add up, also when the server runs in Docker.

### Recent Fixes (v2.17.6)

- **✅ Search Works Right Away in the Free Edition**: The app no longer uses up the server's request limit by itself, which made searches fail with "Rate limit exceeded".
- **✅ Quick Start Without Internet**: The first search after a start no longer waits over a minute for huggingface.co. The language model that is already on your computer is used.
- **✅ Opens on Ubuntu**: The Linux installer adds a system library that a standard Ubuntu desktop lacks. Without it the app closed right away.
- **✅ Clearer Setup**: The Setup Wizard shows the passage a search found, the sample documents give the current prices, and the first question about the usage log says plainly that nothing is sent to us.

### Recent Fixes (v2.17.5)

- **✅ Restore Works Again**: **Undo Last Delete** and **Restore from Backup File** bring documents back, with their owner and visibility. In v2.17.4 they failed. Backups made with older versions can be restored too.
- **✅ Automatic User Creation (SCIM)**: Okta and Microsoft Entra can create and deactivate users again.
- **✅ The Activity Log Says Who**: Changes to a document's visibility, to users and to collection access name the person who made them.
- **✅ Better Search**: Searching for a reference number, such as `RW-2026-0203`, puts the files with exactly that number first, and **Min Score** now has an effect. Update the desktop apps together with the server.
- **✅ Private Files Are Marked**: The Documents tab shows a lock on them.

### Recent Fixes (v2.17.4)

- **✅ Automatic Index Repair After Database Updates**: RagVault now notices when an update of the database image changed how text is sorted, which could make later changes unreliable. At the first start it makes a backup and rebuilds the affected indexes. On a large library that start can take a few minutes. If you run your own PostgreSQL server, see [`BACKUP_GUIDE.md`](BACKUP_GUIDE.md).

### Recent Fixes (v2.17.3)

- **✅ Safe Document Replacement**: A new version of a document is stored in one step. If the server stops in the middle, the previous version stays in place.
- **✅ Private Documents Stay Private**: Replacing a document keeps its owner and visibility. On older versions, replacing a private document made it visible to all users; if you use accounts, check the documents you had marked private.
- **✅ Search While Indexing**: Uploading a large document no longer blocks searches and other requests.

### Recent Fixes (v2.17.2)

- **✅ Reliable First Start**: A brand-new install no longer mistakes its empty database for data loss.
- **✅ Readiness Check (`GET /ready`)**: Reports whether the service can actually serve requests, with the reason when it cannot.

### Recent Fixes (v2.14.8)

- **✅ Accurate `.doc` Error Reporting**: Legacy `.doc` upload failures now show the real error from the loader chain instead of a generic "not supported" message that masked actual issues.
- **✅ Stale Docker Backend Detection**: The desktop app now detects when its Docker backend is running an older version and offers a one-click update at startup.

### Recent Fixes (v2.14.4)

- **✅ Database Pool Backpressure**: Burst indexing now waits for available PostgreSQL pool capacity and uses configured overflow slots instead of failing immediately with connection pool exhaustion.

### Recent Features (v2.14.3)

- **✅ Large-Organization License Stacking**: Organizations with more than 25 users can now stack multiple Organization license keys on a single server to combine seat limits automatically — no enterprise negotiations, no configuration changes. Each key adds seats independently.
- **✅ Admin Console — Licenses Panel**: New "Licenses" tab in the Organization Console lets admins add, inspect, and remove stacked license keys with client-side validation and clear per-key status (active / expired / invalid).
- **✅ Role-Based Overage Banner**: When seat count exceeds licensed capacity, admins see an "Add Licenses" button navigating directly to the Licenses panel; non-admins see a contact-your-administrator message. Session-dismissible.
- **✅ Deterministic Database Views**: Fixed non-deterministic `array_agg` ordering in `document_stats` view — consistent results across all queries and migrations.

### Recent Features (v2.12)

- **✅ Automatic Database Backups**: Startup and pre-migration pg_dump backups run automatically in Docker mode with rotation. Backups persist on the host via `./backups:/app/backups` volume mount.
- **✅ Data-Loss Auto-Recovery**: Detects empty databases with existing backups (e.g., after Docker volume wipe) and auto-restores from the most recent pg_dump backup on startup.
- **✅ Restore from Backup File**: New always-enabled button in the Manage tab to restore documents from a JSON backup file at any time.
- **✅ Setup Wizard Desktop Shortcut**: Windows installer now creates a second desktop icon for easy reinstallation/upgrades.

### Recent Features (v2.11)

- **✅ First-Run Onboarding Wizard**: Guided 5-step setup shown automatically on first launch — connect, verify, license, index sample docs, and run a first search. Re-accessible at any time from **Settings → Run Setup Wizard**. Re-shown automatically after each version upgrade.
- **✅ Organization Console**: Full admin console for server-side governance — users, roles, permissions, retention, audit logs, API keys, and SCIM provisioning. Adapts to server capabilities with 4-state detection. Admin write operations: user CRUD, API key lifecycle (create/revoke/rotate), retention manual cleanup, and compliance export. Permission-aware gating matches backend authorization.
- **✅ Identity Endpoint (`GET /me`)**: Server returns the current user's identity, role, and resolved permissions. Loopback mode returns effective admin authority.
- **✅ Check for Updates**: Pulls latest app code (`git pull`) **and** Docker images in one click from the Settings tab.

### Recent Features (v2.7)

- **✅ License Validation Fixed**: Reverted incorrect public key update that caused valid RSA license signatures to be rejected.
- **✅ Deep Observability**: `JSONFormatter` for structured JSON logging, system metrics on `/health`.
- **✅ Desktop API Client Facade**: Decoupled monolithic `APIClient` into domain clients (`SystemClient`, `DocumentClient`, etc.).
- **✅ Data Retention Orchestration**: Automated background execution of retention policies.

### Recent Milestones (v2.6)

- **✅ Windows Installer Parity**: Full feature parity with legacy PowerShell scripts, including auto-installation of Rancher/Docker environments.
- **✅ API Modularization**: Refactored monolithic backend into a scalable, domain-driven package architecture.
- **✅ Asymmetric Licensing (RS256)**: Zero-config desktop activation using embedded public keys.
- **✅ Installer Self-Healing**: Automated detection and recovery from stuck Docker daemons and system reboots.

### Architecture & Scale (v2.4 - v2.5)

- **✅ Hierarchical Document Tree**: Scalable, lazy-loaded tree view replacing the legacy list for 100k+ document navigation, with folder-level indexed-document deletion for stale paths.
- **✅ Privacy-First Analytics**: Opt-in anonymous usage tracking with a local audit log and transparency dashboard.
- **✅ Split-Backend Testing**: E2E validation suite for multi-server production deployments.
- **✅ WSL Native Dialogs**: Seamless integration of Windows native file pickers when running under WSL/Linux.
- **✅ Database Hardening**: Context-managed connection pooling across all 14 backend modules to eliminate leaks.

### Intelligence & Integration (v2.1 - v2.3)

- **✅ MCP Server**: AI agents (Claude CLI, Claude Desktop, Cursor) can connect directly to your local database
  - Uses `stdio` transport — zero network exposure, no open ports
  - Exposes `search_documents`, `index_document`, `list_documents` tools
  - See [AI Agent Integration (MCP)](#-ai-agent-integration-mcp) for setup
- **✅ Security Documentation**: New `SECURITY.md` with network config guidance + friendly notes in docs
- **✅ Encrypted PDF Detection**: Password-protected PDFs are gracefully detected and skipped
  - Returns 403 with `error_type: encrypted_pdf` for clear error handling
  - `GET /documents/encrypted` endpoint to list all skipped encrypted PDFs
  - CLI logs encrypted PDFs to `encrypted_pdfs.log` for headless mode tracking
- **✅ Improved Error Panel**: Desktop app now shows a resizable dialog with filter tabs (All/Encrypted/Other) and CSV export
- **✅ Incremental Indexing**: Smart content change detection using `xxHash`. Skips unchanged files, saving bandwidth and processing time.
- **✅ Wildcard Search**: Document type filter now supports `*` for "All Types".
- **✅ Dynamic UI**: Upload tab automatically fetches available document types from the database.

- **✅ Document Type System**: Organize documents with custom types (policy, resume, report, etc.)
- **✅ Bulk Delete with Preview**: Safely delete multiple documents with preview before action, including wildcard path filters such as `G:\*` or `*G*`
- **✅ Export/Backup System**: Export documents as JSON backup before deletion
- **✅ Undo/Restore Functionality**: Restore deleted documents from backup
- **✅ Desktop App Manage Tab**: Full GUI for bulk operations with backup/restore
- **✅ Legacy Word Support**: Added .doc (Office 97-2003) file support

> ℹ️ **Legacy .doc conversion**: Automatic conversion relies on LibreOffice. **Docker users (recommended) have this pre-installed.** Manual/Local developers must install it and expose the `soffice` binary (e.g., `export LIBREOFFICE_PATH` in `.env`).

### Major Improvements (v2.0)

- **✅ Modern Web UI**: User-friendly web interface for search, upload, and document management
- **✅ Modular Architecture**: Clean separation of concerns with dedicated modules for config, database, embeddings, and processing
- **✅ Configuration Management**: Pydantic-based configuration with validation and environment variable support
- **✅ Connection Pooling**: Efficient database connection management with automatic retry and health checks
- **✅ Comprehensive Testing**: Full test suite with unit, integration, and end-to-end tests (143 tests!)
- **✅ Document Deduplication**: Automatic detection and prevention of duplicate documents
- **✅ Metadata Support**: Rich metadata storage and filtering capabilities
- **✅ Hybrid Search**: Combine vector similarity with full-text search for better results
- **✅ REST API**: FastAPI-based HTTP API for easy integration
- **✅ Embedding Cache**: In-memory caching for faster repeated queries
- **✅ Batch Processing**: Efficient batch operations for indexing and retrieval
- **✅ Enhanced Schema**: Improved database schema with indexes, triggers, and views
- **✅ Better Error Handling**: Comprehensive error handling with detailed logging
- **✅ CLI Improvements**: Enhanced command-line interface with subcommands

## 📋 Features

### Core Capabilities

- **Multi-Format Support**: PDF, DOC, DOCX, XLSX, TXT, HTML, PPTX, CSV, and web URLs
- **OCR Support**: Extract text from scanned PDFs and images (PNG, JPG, TIFF, BMP) using Tesseract
- **Meaning-Based Search**: Finds documents by concept, not just keywords — precise matches surface first, with automatic semantic fallback for natural language queries
- **Document Management**: Full CRUD operations for indexed documents
- **Bulk Operations**: Preview, export, delete, and restore multiple documents
- **Backup/Restore**: Automatic pg_dump backups on startup with auto-recovery; export/restore documents as JSON via Manage tab
- **Connection Pooling**: Efficient database connection management
- **Embedding Cache**: Speed up repeated queries with in-memory cache
- **Health Monitoring**: Built-in health checks and statistics

### User Interface

- **Search Interface**: Intuitive search — precise matches first, automatic semantic fallback
- **Drag & Drop Upload**: Easy file upload with progress tracking
- **Document Browser**: View and manage all indexed documents
- **Statistics Dashboard**: Real-time system health and metrics
- **Organization Console**: Server-side governance console — users, roles, permissions, retention, audit log, API keys, and SCIM visibility with permission-aware write controls

### API Features

- **RESTful API**: FastAPI-based HTTP API with automatic OpenAPI documentation
- **CORS Support**: Configurable CORS for web applications
- **Rate Limiting**: Built-in per-minute API rate limiting with `X-RateLimit-*` and `Retry-After` headers; Desktop App bulk indexing is not throttled
- **Error Handling**: Comprehensive error responses with detailed messages
- **Async Support**: Asynchronous operations for better performance

### Enterprise Capabilities

- **RBAC and Users**: Server-side users, admin/user roles, and permission-checked endpoints
- **SSO/SAML**: Optional SAML login flow for enterprise deployments (Okta-oriented configuration)
- **SCIM Provisioning**: SCIM 2.0 user provisioning endpoints for enterprise identity workflows
- **Audit and Compliance Controls**: Audit events, data retention orchestration, and compliance export support
- **Large-Organization License Stacking**: Combine multiple Organization licenses on one server to support 50, 75, or 100+ users without additional configuration
- **Per-User Document Visibility**: Fine-grained access control — restrict which documents each user can see and search
- **API Key Management**: Create, revoke, and rotate API keys with per-key last-used tracking and grace-period rotation

### 🔐 Encrypted PDF Handling

Password-protected PDFs cannot be indexed without decryption. Instead of crashing or failing silently, PGVectorRAGIndexer handles them gracefully:

**How it works:**
1. When a password-protected PDF is encountered during upload, it's detected immediately
2. The file is skipped (not indexed) and added to a special "encrypted PDFs" list
3. Processing continues with the remaining files — one encrypted file won't stop your batch
4. You can review all encrypted PDFs after the upload completes

**Desktop App:**
- After upload, an **"🔒 Encrypted PDFs (N)"** button appears if any were detected
- Click to see a filterable list of all encrypted files with their paths
- You can copy paths or open the folder to manually decrypt files
- Re-upload the decrypted versions when ready

**API:**
- `GET /documents/encrypted` — List all encrypted PDFs encountered
- Upload returns `403` with `error_type: encrypted_pdf` for individual encrypted files

**CLI (Headless Mode):**
- Encrypted PDFs are logged to `encrypted_pdfs.log` for later review
- Processing continues without interruption

> **Note:** The app cannot decrypt PDFs for you — you'll need the password and a PDF tool to unlock them first.

## 🚀 Getting Started (Desktop App)
**This is the recommended way to use the app.** It gives you the full experience with the native interface.

> 🛡️ **Security note (public Wi-Fi)**
> If you use the app on public or shared Wi-Fi (cafés, airports, hotels), we recommend using a trusted network or a VPN.
> On a private home network, no special setup is needed.

> **Most users only need this guide.** The additional documents are for advanced deployment, customization, or maintenance scenarios.

### 📘 [Read the Full Installation Guide](INSTALL_DESKTOP_APP.md)
*(Includes detailed steps for Windows, macOS, and Linux)*

**Windows Quick Install:**
1. Download [`PGVectorRAGIndexer.msi`](https://github.com/valginer0/PGVectorRAGIndexer/releases/latest/download/PGVectorRAGIndexer.msi)
2. Double-click to install
3. Done!

---

### 🤖 AI Agent Integration (MCP)
**New in v2.3+**: You can connect desktop AI agents (Claude Desktop, Cursor, etc.) directly to your local database using the Model Context Protocol (MCP).

PGVectorRAGIndexer acts as a **local MCP tool provider** — it does not run an LLM,
but exposes your indexed documents as searchable tools to compatible AI agents.

**Why use this?**
- 🔒 **Zero network exposure**: Uses `stdio` pipes, so no ports are opened.
- 🧠 **Context-aware AI**: Your AI assistant can fuzzy-search your private documents to answer questions.

**Other compatible clients**
- Cursor (agent mode)
- Claude CLI
- Custom MCP-compatible agents

**Exposed MCP tools**
- `search_documents` — search visible indexed files through the public API
- `index_document` — upload and index a local file through the public API
- `list_documents` — enumerate visible indexed sources

The MCP server uses the same REST API as the desktop app. Start the backend
first, then configure:

- `PGVECTOR_MCP_BASE_URL` — backend URL, default `http://localhost:8000`
- `PGVECTOR_MCP_API_KEY` — API key for Team/remote/authenticated deployments

**Setup for Claude Desktop:**
1.  Add this to your `claude_desktop_config.json`:
    ```json
    {
      "mcpServers": {
        "local-rag": {
          "command": "/path/to/your/venv/bin/python",
          "args": ["/path/to/PGVectorRAGIndexer/mcp_server.py"],
          "env": {
            "PGVECTOR_MCP_BASE_URL": "http://localhost:8000",
            "PGVECTOR_MCP_API_KEY": "pgv_sk_your_key_here"
          }
        }
      }
    }
    ```
2.  Restart Claude. You will see a 🔌 icon indicating the connection.
3.  Ask: *"Search my documents for 'financial report' and summarize the key points."*

---

### 🛠️ Technical Capability: Web Server Mode (Advanced)
**NOTE**: Use this ONLY if you want to run the application as a headless server or strictly use the Web UI. For the normal desktop experience, see the section above.

### Prerequisites
- **Docker** (required)

### One-line Command (Linux/macOS/WSL)
```bash
curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/docker-run.sh | bash
```

**Services will be available at:**
- 🌐 **Web UI**: `http://localhost:8000`
- 📚 **API Docs**: `http://localhost:8000/docs`

### Basic Usage

**1. Check system health:**
```bash
curl http://localhost:8000/health
```

**2. Index a document:**
```bash
# Create a text document in the documents directory
cat > ~/pgvector-rag/documents/sample.txt << 'EOF'
Artificial Intelligence and Machine Learning

Machine learning is a subset of AI that enables computers to learn from data.
Deep learning uses neural networks to process complex patterns.
EOF

# Index it via API
curl -X POST "http://localhost:8000/index" \
  -H "Content-Type: application/json" \
  -d '{"source_uri": "/app/documents/sample.txt"}'
```

**3. Or upload from ANY location:**
```bash
# Index files from any Windows directory - no copying needed!
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@C:\Users\YourName\Documents\report.pdf"
```

**4. Search for similar content:**
```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "your search query",
    "top_k": 5
  }'
```

**5. View logs and manage:**
```bash
cd ~/pgvector-rag

# View logs
docker compose logs -f

# Stop services
docker compose down

# Restart services
docker compose restart

# Update to latest version
docker compose pull && docker compose up -d
```

See [USAGE_GUIDE.md](USAGE_GUIDE.md) for more examples and [QUICK_START.md](QUICK_START.md) for detailed setup.

---

### Alternative: Developer Setup (For Contributing)

**If you want to modify the code:**
```bash
git clone https://github.com/valginer0/PGVectorRAGIndexer.git
cd PGVectorRAGIndexer
./setup.sh
```

This sets up a local development environment with Python virtual environment.

**Benefits of Docker-only:**
- ✅ No repository clone needed
- ✅ No Python environment setup
- ✅ Everything in containers
- ✅ Easy updates: `docker compose pull && docker compose up -d`

#### Manual Setup (Advanced)

<details>
<summary>Click to expand manual installation steps</summary>

1. **Clone and navigate to project**:
```bash
git clone https://github.com/valginer0/PGVectorRAGIndexer.git
cd PGVectorRAGIndexer
```

2. **Configure environment**:
```bash
cp .env.example .env
$EDITOR .env  # Update PROJECT_DIR with your absolute path
```

3. **Create virtual environment**:
```bash
python3 -m venv venv
source venv/bin/activate
```

4. **Install dependencies**:
```bash
pip install -r requirements.txt
```

5. **Start database**:
```bash
./start_database.sh  # Auto-initializes pgvector
```

6. **Verify setup**:
```bash
docker ps
docker logs vector_rag_db
```

</details>

## 📖 Usage

### Command-Line Interface

#### Indexing Documents

```bash
# Index a single document
python indexer_v2.py index document.pdf

# Index with Windows path (auto-converted)
python indexer_v2.py index "C:\Users\Name\document.pdf"

# Index a web URL
python indexer_v2.py index https://example.com/article

# Force reindex existing document
python indexer_v2.py index document.pdf --force

# Index with OCR mode (for scanned documents)
python indexer_v2.py index scanned_doc.pdf --ocr-mode auto  # Smart fallback (default)
python indexer_v2.py index native_doc.pdf --ocr-mode skip   # Skip OCR (fastest)
python indexer_v2.py index image.jpg --ocr-mode only        # OCR-only files

# List indexed documents
python indexer_v2.py list

# Show statistics
python indexer_v2.py stats

# Delete a document
python indexer_v2.py delete <document_id>
```

#### Searching Documents

```bash
# Basic search
python retriever_v2.py "What is machine learning?"

# Search with custom parameters
python retriever_v2.py "Python programming" --top-k 10 --min-score 0.8

# Hybrid search (vector + full-text)
python retriever_v2.py "database optimization" --hybrid

# Verbose output (show full text)
python retriever_v2.py "data science" --verbose

# Get context for RAG
python retriever_v2.py "explain transformers" --context

# Filter by document
python retriever_v2.py "query" --filter-doc doc_id_here
```

### REST API

#### Start API Server

```bash
python api.py
```

Or with uvicorn:
```bash
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

#### API Documentation

Once running, access:
- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

#### Example API Calls

**Index a document**:
```bash
curl -X POST "http://localhost:8000/index" \
  -H "Content-Type: application/json" \
  -d '{
    "source_uri": "/path/to/document.pdf",
    "force_reindex": false
  }'
```

**Search documents**:
```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "machine learning",
    "top_k": 5,
    "use_hybrid": false
  }'
```

**List documents**:
```bash
curl "http://localhost:8000/documents?limit=10"
```

**Get statistics**:
```bash
curl "http://localhost:8000/stats"
```

**Health check**:
```bash
curl "http://localhost:8000/health"
```

#### New Metadata & Bulk Operations API (v2.1)

**Upload with document type**:
```bash
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@document.pdf" \
  -F "document_type=policy"
```

**Upload with OCR mode** (for scanned documents/images):
```bash
# Auto mode (default) - reads typed text directly and uses OCR for scanned pages and pictures
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@scanned_contract.pdf" \
  -F "ocr_mode=auto"

# Skip mode - faster, never uses OCR (skips scanned docs)
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@native_doc.pdf" \
  -F "ocr_mode=skip"

# Only mode - process only files that require OCR
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@photo_of_text.jpg" \
  -F "ocr_mode=only"
```

**Discover metadata keys**:
```bash
curl "http://localhost:8000/metadata/keys"
# Returns: ["type", "author", "file_type", "upload_method", ...]
```

**Get values for a metadata key**:
```bash
curl "http://localhost:8000/metadata/values?key=type"
# Returns: ["policy", "resume", "report", ...]
```

**Search with metadata filter**:
```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "security requirements",
    "top_k": 5,
    "filters": {"type": "policy"}
  }'
```

**Preview bulk delete**:
```bash
curl -X POST "http://localhost:8000/documents/bulk-delete" \
  -H "Content-Type: application/json" \
  -d '{
    "filters": {"type": "draft"},
    "preview": true
}'
```

Path filters accept SQL LIKE or glob-style wildcards and normalize Windows
backslashes. For example, `{"source_uri_like": "G:\\*"}` previews all indexed
documents under a stale `G:` drive, while `{"source_uri_like": "*G*"}` finds
paths containing `G`.

**Export backup before delete**:
```bash
curl -X POST "http://localhost:8000/documents/export" \
  -H "Content-Type: application/json" \
  -d '{"filters": {"type": "draft"}}' > backup.json
```

**Bulk delete documents**:
```bash
curl -X POST "http://localhost:8000/documents/bulk-delete" \
  -H "Content-Type: application/json" \
  -d '{
    "filters": {"type": "draft"},
    "preview": false
  }'
```

**Restore from backup (undo)**:
```bash
curl -X POST "http://localhost:8000/documents/restore" \
  -H "Content-Type: application/json" \
  -d @backup.json
```

### Database Management

#### Manual Database Inspection

Use the interactive database inspection tool:
```bash
./inspect_db.sh
```

Options include:
- List all documents
- Count chunks per document
- Show recent chunks
- Search for text in chunks
- Show database statistics
- List extensions
- Show table schema
- Interactive psql session
- Custom SQL query

#### Direct Database Access

```bash
# View all documents
docker exec vector_rag_db psql -U rag_user -d rag_vector_db -c \
  "SELECT DISTINCT document_id, source_uri, COUNT(*) as chunks 
   FROM document_chunks GROUP BY document_id, source_uri;"

# Search for text
docker exec vector_rag_db psql -U rag_user -d rag_vector_db -c \
  "SELECT document_id, LEFT(text_content, 100) 
   FROM document_chunks WHERE text_content ILIKE '%search_term%';"

# Get statistics
docker exec vector_rag_db psql -U rag_user -d rag_vector_db -c \
  "SELECT COUNT(DISTINCT document_id) as docs, COUNT(*) as chunks 
   FROM document_chunks;"
```

## 🔍 Advanced Features

### Search

The search engine automatically picks the best strategy per query:
- **Exact / keyword matches** are boosted to the top of results
- **Semantic fallback** kicks in for conceptual or natural-language queries where no exact match exists
- **Scales to 150K+ chunks** efficiently using HNSW vector indexes and GIN full-text indexes

**Phrase support:** Mix quoted and unquoted terms in a single query:
```
Master Card "Simplicity 9112"
```
Quoted subphrases (`"Simplicity 9112"`) must appear as adjacent words; other terms are matched individually.

### Metadata Filtering

Add and filter by custom metadata:

```python
# Index with metadata
{
  "source_uri": "/path/to/doc.pdf",
  "metadata": {
    "author": "John Doe",
    "category": "research",
    "year": 2024
  }
}

# Search with filters
{
  "query": "neural networks",
  "filters": {
    "document_id": "abc123"
  }
}
```

### Batch Processing

Process multiple documents efficiently:

```python
from indexer_v2 import DocumentIndexer

indexer = DocumentIndexer()
results = indexer.index_batch([
    "/path/to/doc1.pdf",
    "/path/to/doc2.pdf",
    "https://example.com/article"
])
```

## 📊 Performance Optimization

### Database Tuning

For production, consider these PostgreSQL settings:

```sql
-- Increase work memory for vector operations
SET work_mem = '256MB';

-- Tune HNSW index parameters
CREATE INDEX ON document_chunks USING hnsw (embedding vector_cosine_ops)
WITH (m = 32, ef_construction = 128);  -- Higher values = better recall, slower build
```

### Embedding Cache

The system caches embeddings in memory. Monitor cache size:

```python
from embeddings import get_embedding_service

service = get_embedding_service()
print(f"Cache size: {service.get_cache_size()}")
service.clear_cache()  # Clear if needed
```

### Connection Pooling

Adjust pool size based on workload:

```bash
DB_POOL_SIZE=20
DB_MAX_OVERFLOW=40
DB_POOL_TIMEOUT=30
```

### Search Retrieval Tuning

LanceDB parent-child search uses a "semantic rescue" pool — a global vector
scan that surfaces relevant documents keyword search would miss. By default the
pool **auto-sizes from the live corpus** as `sqrt(chunk_count)`, clamped to a
floor/cap, so recall keeps pace as the index grows without manual tuning. You
normally don't need to touch this; the knobs exist for large-corpus tuning:

```bash
# Pin a fixed pool (disables auto-sizing); leave unset for auto.
RETRIEVAL_LANCEDB_SEMANTIC_CANDIDATE_POOL=500
# Bounds for the auto-sized pool (defaults shown).
RETRIEVAL_LANCEDB_SEMANTIC_POOL_FLOOR=100   # never scan shallower than this
RETRIEVAL_LANCEDB_SEMANTIC_POOL_CAP=1000    # latency ceiling on huge corpora
```

Raising the cap improves recall on very large (10M+ chunk) indexes at the cost
of higher search latency. See `experiments/semantic_pool_sizing/` for the
measurements behind these defaults.

##  Monitoring

### Health Checks

```bash
# API
curl http://localhost:8000/health

# CLI
python indexer_v2.py stats
```

### Database Statistics

```sql
-- View document statistics
SELECT * FROM document_stats;

-- Database size
SELECT pg_size_pretty(pg_database_size(current_database()));

-- Index usage
SELECT * FROM pg_stat_user_indexes WHERE schemaname = 'public';
```

## 🧪 Testing

### Run All Tests

```bash
bash scripts/run_all_tests.sh
```

### Run Specific Test Categories

```bash
# Unit tests only
pytest -m unit

# Integration tests
pytest -m integration

# With coverage
pytest --cov=. --cov-report=html
```

### Testing Rules

- **Write tests first**: For each bug or feature, add or update tests before changing code.
- **Separate test database**: Tests run against `rag_vector_db_test` to avoid polluting development data. This is configured in `tests/conftest.py`.
- **No manual installs**: Do not run `pip install <pkg>`. Always add dependencies to `requirements.txt` and install via `pip install -r requirements.txt` for reproducibility.

### Test Structure

```
tests/
├── conftest.py                    # Shared fixtures and test database setup
├── test_api_*.py                  # API endpoint tests (auth, search, upload, license, ...)
├── test_large_org_licensing.py    # License stacking and overage tests
├── test_document_stats_db.py      # Database view correctness
├── test_organization_tab.py       # Admin Console UI tests
└── ...                            # 1500+ tests total
```

## 🏗️ Architecture

### Module Overview

```
PGVectorRAGIndexer/
├── config.py              # Configuration management
├── database.py            # Database operations & pooling
├── embeddings.py          # Embedding service
├── document_processor.py  # Document loading & chunking
├── indexer_v2.py         # Indexing CLI
├── retriever_v2.py       # Search CLI
├── api.py                # REST API (Orchestrator)
├── api_models.py         # Pydantic models for API
├── routers/              # Modular API router package
├── services.py           # API service layer / factories
├── init-db.sql           # Database schema
├── requirements.txt      # Dependencies
└── tests/                # Test suite
```

### Database Schema

```sql
-- Main table with enhanced features
CREATE TABLE document_chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    document_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    text_content TEXT NOT NULL,
    source_uri TEXT NOT NULL,
    embedding VECTOR(384),
    metadata JSONB DEFAULT '{}',
    indexed_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(document_id, chunk_index)
);

-- Indexes for performance
CREATE INDEX idx_chunks_embedding_hnsw ON document_chunks 
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_chunks_text_search ON document_chunks 
    USING gin(to_tsvector('english', text_content));
CREATE INDEX idx_chunks_metadata ON document_chunks 
    USING gin(metadata);
```

### Key Design Patterns

- **Repository Pattern**: Clean data access layer
- **Service Layer**: Business logic separation
- **Factory Pattern**: Service instantiation
- **Singleton Pattern**: Global configuration and services
- **Strategy Pattern**: Pluggable document loaders

## 🔄 Migration from v1

The v2 system is backward compatible with v1 data. To migrate:

1. **Backup existing data**:
```bash
docker exec vector_rag_db pg_dump -U rag_user rag_vector_db > backup.sql
```

2. **Update schema**:
```bash
docker exec -i vector_rag_db psql -U rag_user -d rag_vector_db < init-db.sql
```

3. **Use new CLI**:
```bash
# Old: python indexer.py document.pdf
# New: python indexer_v2.py index document.pdf
```

## 📝 Development

### Code Style

```bash
# Format code
black .

# Lint code
ruff check .

# Type checking
mypy .
```

### Adding New Document Loaders

Extend `DocumentLoader` class in `document_processor.py`:

```python
class CustomLoader(DocumentLoader):
    def can_load(self, source_uri: str) -> bool:
        return source_uri.endswith('.custom')
    
    def load(self, source_uri: str) -> List[Document]:
        # Your loading logic
        pass
```

## 💬 Feedback & Suggestions

**This project does not accept pull requests or code contributions.**

We welcome:
- 🐛 **Bug reports** - Create an issue with details
- 💡 **Feature suggestions** - Share your ideas via issues
- 📝 **Feedback** - Let us know what could be better
- 📧 **Direct contact** - hello@ragvault.net for specific inquiries

See [CONTRIBUTING.md](CONTRIBUTING.md) for details on how to provide feedback.

All development is maintained exclusively by PIVARO LLC to ensure code quality and full ownership.

## 🙏 Acknowledgments

- PostgreSQL and pgvector teams
- Sentence Transformers library
- LangChain community
- FastAPI framework

## 📞 Support

- 🌐 **Website & pricing**: [ragvault.net](https://www.ragvault.net)
- 📧 **Email**: hello@ragvault.net
- 📖 **API docs**: `http://localhost:8000/docs` (when server is running)
- 📋 **Logs**: Check Docker logs (`docker compose logs -f`) for runtime errors



**Version**: 2.17.9  
**Last Updated**: 2027-01-02  
**Status**: Production Ready ✅


---

## License

PGVectorRAGIndexer is **dual-licensed**.
Commercial licenses are issued by PIVARO LLC.

### Community License
Free for personal use, education, research, and non-commercial evaluation.  
Evaluation within a company is permitted for testing and assessment purposes.

### Commercial License
A commercial license is required for:
- production use
- CI/CD or automated workflows
- ongoing internal company use
- use as part of a paid, hosted, or client-facing service

See [COMMERCIAL.md](./COMMERCIAL.md) for commercial-use scope, and the
[current Self-Service pricing](https://www.ragvault.net/#pricing) and
[versioned terms](https://www.ragvault.net/self-service-terms-2026-11-18.html) for currently available offers.

If you are unsure whether your use case requires a commercial license, feel free to reach out.

---

## Supporting the project

If you use PGVectorRAGIndexer personally or for learning and would like to support
ongoing development, you can sponsor the project via GitHub Sponsors.

Sponsorships are optional and **do not grant commercial usage rights**.

- ⭐ Star the repository
- ❤️ Sponsor on GitHub
- 📢 Share it with others who may find it useful

Thank you for supporting independent open-source development.
