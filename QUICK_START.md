# Quick Start Guide - PGVectorRAGIndexer v2.17.9

Get up and running in 5 minutes!
> 🔒 **Network safety tip**
> When running the app on public Wi-Fi, use a secure network or a VPN.
> This helps prevent other users on the same network from accessing local services.
> For home or private networks, this is not a concern.

## 🆕 What's New in v2.17.9

- **Reads Screenshots Again**: Version 2.17.8 lost part of the text in screenshots and in some clean scans, mostly small light letters on a dark background. RagVault now reads such pictures in two ways and keeps the better result. A page that needs both takes longer.
- **Reads Large CSV Files Correctly**: Files with lists or decimal commas in a column are no longer split at the wrong character, and one unusually wide row no longer hides the column names.
- **Keeps Paragraphs Together**: Text files with Windows line ends are no longer cut in the middle of a paragraph.
- **Add Files From 2.17.8 Again**: Files indexed with version 2.17.8 keep their old text until you add them again with **Force Reindex**. This matters for screenshots, scans, and CSV, Excel and text files.

### Recent Fixes (v2.17.8)

- **Reads Scans It Used to Skip**: Scanned pages are read even when the same PDF also has typed text, such as a cover letter. Sideways scans, every page of a TIFF fax and text in the shadow of a phone photo are read too.
- **Reads Whole Excel and Word Files**: All sheets of an Excel file are indexed, ZIP codes and part numbers keep their leading zeros, and **Select Folder** no longer leaves out Excel and CSV files. In Word files, headers, footers, footnotes, text boxes and pasted scans are read.
- **Says When Something Could Not Be Read**: The app points out files without readable text, and names the files in a folder whose type it can't index.
- **Starts Reliably on a New Windows PC**: Setup repairs Rancher Desktop when it refuses RagVault's folders, which could leave the server off after an installation.
- **Add Older Files Again**: Files indexed with an earlier version keep their old text until you add them again with **Force Reindex**.

### Recent Fixes (v2.17.7)

- **Installs on a New Windows PC**: Setup no longer stops with a wrong "virtualization is disabled" message, and no longer asks for the same restart again and again.
- **Installs on a New Mac**: The installer asks for your password where you can see it, and downloads a newer Python when the Mac has only Apple's version 3.9. Start it from Terminal; the guide shows the line to type.
- **License Keys Work on Linux**: A purchased key could be refused with "Permission denied". The app now repairs the folder for it.
- **More Than One Organization License**: An administrator can add a second license key in the app, and the seats add up, also when the server runs in Docker.

### Recent Fixes (v2.17.6)

- **Search Works Right Away in the Free Edition**: The app no longer uses up the server's request limit by itself, which made searches fail with "Rate limit exceeded".
- **Quick Start Without Internet**: The first search after a start no longer waits over a minute for huggingface.co. The language model that is already on your computer is used.
- **Opens on Ubuntu**: The Linux installer adds a system library that a standard Ubuntu desktop lacks. Without it the app closed right away.
- **Clearer Setup**: The Setup Wizard shows the passage a search found, the sample documents give the current prices, and the first question about the usage log says plainly that nothing is sent to us.

### Recent Fixes (v2.17.5)

- **Restore Works Again**: **Undo Last Delete** and **Restore from Backup File** bring documents back, with their owner and visibility. In v2.17.4 they failed. Backups made with older versions can be restored too.
- **Automatic User Creation (SCIM)**: Okta and Microsoft Entra can create and deactivate users again.
- **The Activity Log Says Who**: Changes to a document's visibility, to users and to collection access name the person who made them.
- **Better Search**: Searching for a reference number, such as `RW-2026-0203`, puts the files with exactly that number first, and **Min Score** now has an effect. Update the desktop apps together with the server.
- **Private Files Are Marked**: The Documents tab shows a lock on them.

### Recent Fixes (v2.17.4)

- **Automatic Index Repair After Database Updates**: RagVault now notices when an update of the database image changed how text is sorted, which could make later changes unreliable. At the first start it makes a backup and rebuilds the affected indexes. On a large library that start can take a few minutes. If you run your own PostgreSQL server, see [`BACKUP_GUIDE.md`](BACKUP_GUIDE.md).

### Recent Fixes (v2.17.3)

- **Safe Document Replacement**: If the server stops while a new version of a document is being stored, the previous version stays in place.
- **Private Documents Stay Private**: Replacing a document keeps its owner and visibility. On older versions, replacing a private document made it visible to all users; if you use accounts, check the documents you had marked private.
- **Search While Indexing**: Uploading a large document no longer blocks searches and other requests.

### Recent Features (v2.16.x)

- **Folder-Scoped Search**: Scope a search to just one folder, or exclude a folder, on either search backend. In the Desktop App: right-click a folder in the Documents tree → **Search in This Folder** / **Exclude Folder from Search**, or use the scope chips in the Search tab. See [Folder-Scoped Search](#folder-scoped-search) below for the API form.
- **`/health` reports the active search backend** (`"lancedb"` or `"postgres"`) so clients can tell which engine a default search uses.

### Recent Features (v2.15.x)

- **Team Mode — Per-User Document Visibility & Collections**: Documents can be marked private (visible only to their owner) or shared, and roles can be restricted to specific document collections. This is opt-in — see [Setting Up for a Team](#setting-up-for-a-team-optional) below.

See the full [`CHANGELOG.md`](CHANGELOG.md) or [Releases page](https://github.com/valginer0/PGVectorRAGIndexer/releases) for all changes.

## ⚡ Desktop App Installation (Recommended)

### For Windows (Easiest):
**One-Click Install:**
1. Download [`PGVectorRAGIndexer.msi`](https://github.com/valginer0/PGVectorRAGIndexer/releases/latest/download/PGVectorRAGIndexer.msi)
2. Double-click the downloaded file
3. Wait for the installer to complete
4. On first launch, a **5-step Setup Wizard** guides you through connection, licensing, and indexing sample documents

### For macOS:
1. Download [`install.command`](https://github.com/valginer0/PGVectorRAGIndexer/releases/latest/download/install.command)
2. Open Terminal and run: `bash ~/Downloads/install.command`
3. Follow the prompts

### For Linux (Ubuntu/Fedora):
1. Download [`install-linux.sh`](https://github.com/valginer0/PGVectorRAGIndexer/releases/latest/download/install-linux.sh)
2. Run: `chmod +x install-linux.sh && ./install-linux.sh`

📖 **See [INSTALL_DESKTOP_APP.md](INSTALL_DESKTOP_APP.md) for detailed instructions**

---

That's it! The script will:
- ✅ Pull pre-built Docker image
- ✅ Set up PostgreSQL with pgvector
- ✅ Initialize database schema
- ✅ Start API server
- ✅ Configure everything automatically

**Services available at:**
- 🌐 **Web UI**: http://localhost:8000 (Start here!)
- 📚 **API Docs**: http://localhost:8000/docs
- 🔧 **API**: http://localhost:8000/api
- 🗄️ **Database**: localhost:5432

## ✅ Verify Installation (30 seconds)

**Option 1: Use the Web UI (Easiest)**

Open http://localhost:8000 in your browser - you'll see a modern interface where you can:
- 🔍 Search documents
- 📤 Upload files (drag & drop)
- 📚 Browse indexed documents
- 📊 View system statistics

**Option 2: Use the API**

```bash
# Check system health
curl http://localhost:8000/health

# Should show: "status": "healthy"
```

For API integration, visit http://localhost:8000/docs for interactive documentation!

## 📝 Basic Usage (3 minutes)

### 1. Index Your First Document

**Create a sample document:**
```bash
cat > ~/pgvector-rag/documents/sample.txt << 'EOF'
Machine Learning Basics

Machine learning is a method of data analysis that automates 
analytical model building. It uses algorithms that iteratively 
learn from data, allowing computers to find hidden insights.
EOF
```

**Index it via API:**
```bash
curl -X POST "http://localhost:8000/index" \
  -H "Content-Type: application/json" \
  -d '{"source_uri": "/app/documents/sample.txt"}'
```

**Or index from URL:**
```bash
curl -X POST "http://localhost:8000/index" \
  -H "Content-Type: application/json" \
  -d '{"source_uri": "https://en.wikipedia.org/wiki/Machine_learning"}'
```

**Or upload from ANY location (Windows/Linux):**
```bash
# From any Windows directory
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@C:\Users\YourName\Documents\myfile.pdf"

# From any WSL/Linux directory
curl -X POST "http://localhost:8000/upload-and-index" \
  -F "file=@/home/user/documents/file.txt"
```

### 2. Search Your Documents

```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What is machine learning?",
    "top_k": 5
  }'
```

**Response:**
```json
{
  "results": [
    {
      "text_content": "Machine learning is a method of data analysis...",
      "distance": 0.234,
      "source_uri": "/app/documents/sample.txt"
    }
  ]
}
```

### 3. Manage Documents

```bash
# List all documents
curl http://localhost:8000/documents

# Get statistics
curl http://localhost:8000/stats

# Delete a document
curl -X DELETE "http://localhost:8000/documents/<document_id>"
```

In the Desktop App, use **Documents → Tree**, right-click a folder, and choose
**Delete Folder Documents...** to remove all indexed entries below a stale path
such as a missing Google Drive `G:`. The Manage tab path filter also accepts
wildcards such as `G:\*` and `*G*`.

## 🎯 Common Tasks

### Index Multiple Documents

```bash
# Create multiple documents
for i in {1..5}; do
  echo "Document $i about topic $i" > ~/pgvector-rag/documents/doc$i.txt
done

# Index them all
for i in {1..5}; do
  curl -X POST "http://localhost:8000/index" \
    -H "Content-Type: application/json" \
    -d "{\"source_uri\": \"/app/documents/doc$i.txt\"}"
done
```

### Search with Filters

```bash
# Search only in specific document
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "machine learning",
    "top_k": 3,
    "filters": {"document_id": "abc123..."}
  }'
```

### Folder-Scoped Search

Scope a search to one or more folders, or exclude folders — matched at
folder boundaries, case-sensitive. If a folder appears in both lists,
the exclusion wins.

```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "deployment guide",
    "filters": {
      "path_prefixes": ["/app/documents/engineering"],
      "excluded_path_prefixes": ["/app/documents/engineering/archive"]
    }
  }'
```

In the Desktop App, right-click any folder in the **Documents** tree for
the same thing without writing JSON.

### Supported File Types

The system supports these file formats:
- `.txt` - Plain text
- `.pdf` - PDF documents
- `.docx` - Word documents
- `.xlsx`, `.csv` - Spreadsheets
- `.html` - HTML files
- `.pptx` - PowerPoint presentations

### Use Interactive API Docs

Open http://localhost:8000/docs and try the API interactively!

## 🔧 Configuration

Edit `~/pgvector-rag/.env` to customize:

```bash
# Database — the install script generates POSTGRES_PASSWORD for you.
# Don't replace it with a value copied from the docs; if you change it after
# the database has been created, the existing volume keeps the old password
# and the app will fail to connect.
POSTGRES_USER=rag_user
POSTGRES_PASSWORD=<generated at install>
POSTGRES_DB=rag_vector_db

# Embedding Model
EMBEDDING_MODEL_NAME=all-MiniLM-L6-v2
EMBEDDING_DIMENSION=384

# API
API_PORT=8000
```

**Restart after changes:**
```bash
cd ~/pgvector-rag
docker compose restart
```

## 🔍 Database Inspector

```bash
cd ~/pgvector-rag

# Download inspector
curl -fsSL https://raw.githubusercontent.com/valginer0/PGVectorRAGIndexer/main/inspect_db.sh -o inspect_db.sh
chmod +x inspect_db.sh

# Run it
./inspect_db.sh
```

**Available options:**
1. List all documents
2. Count chunks per document
3. Show recent chunks
4. Search for text
5. Show statistics
6. List extensions
7. Show table schema
8. Interactive psql session
9. Custom SQL query

## 👥 Setting Up for a Team (Optional)

Everything above is single-user by default: the Docker install publishes the
API on `127.0.0.1` and ships with `API_REQUIRE_AUTH=false`, so nothing off
this machine can reach it and no key is needed. Deploying on a shared server
for multiple people? `server-setup.sh` publishes on every interface and turns
auth on, which unlocks:

- **RBAC** — admin/user roles and permission-checked endpoints
- **Per-user document visibility** — documents can be private (owner
  only) or shared
- **Collections** — restrict a role to specific document sets
- **SSO/SAML and SCIM provisioning** — for enterprise identity workflows
- **API key management** — create, revoke, and rotate keys per user
- **Admin Console — Licenses Panel** — add, view, and remove license keys
  in the Organization Console, with per-key status
- **License Stacking** — stack multiple Organization licenses on one
  server to combine seat limits for 50, 75, or 100+ users

This isn't a quick-start-sized setup — see the full
[**Access Control Guide**](docs/ACCESS_CONTROL_GUIDE.md) for the staging
checklist and enforcement details, and the
[Enterprise Capabilities](README.md#enterprise-capabilities) section of
the README for the full feature list.

## 📚 Next Steps

- Read [README.md](README.md) for detailed documentation
- Check [DEPLOYMENT.md](DEPLOYMENT.md) for production deployment
- Explore API docs at http://localhost:8000/docs

## 🆘 Troubleshooting

### Check Logs
```bash
cd ~/pgvector-rag

# All logs
docker compose logs -f

# Just API logs
docker compose logs -f app

# Just database logs
docker compose logs -f db
```

### Common Issues

**1. "Connection refused":**
```bash
# Check containers
docker ps | grep vector_rag

# Restart
cd ~/pgvector-rag
docker compose restart
```

**2. "Port already in use":**
```bash
# Change port in .env
echo "API_PORT=8001" >> ~/pgvector-rag/.env

# Restart
cd ~/pgvector-rag
docker compose down
docker compose up -d
```

**3. Update to latest version:**
```bash
cd ~/pgvector-rag
docker compose pull
docker compose up -d
```

## 💡 Tips

1. **Use Interactive Docs**: http://localhost:8000/docs - Try all endpoints visually
2. **Check Health**: `curl http://localhost:8000/health` - Verify system status
3. **Monitor Logs**: `docker compose logs -f` - See what's happening
4. **Inspect Database**: Use `./inspect_db.sh` - View indexed content
5. **Backup Data**: Database persists in Docker volumes - Safe across restarts

## 📖 More Resources

- 📘 [USAGE_GUIDE.md](USAGE_GUIDE.md) - Complete usage examples
- 🚀 [README.md](README.md) - Full documentation
- 🏗️ [DEPLOYMENT.md](DEPLOYMENT.md) - Production deployment
- 🐛 [GitHub Issues](https://github.com/valginer0/PGVectorRAGIndexer/issues) - Get help

## 🎉 You're Ready!

Start indexing and searching your documents powered by PostgreSQL and pgvector!

**Your deployment directory:** `~/pgvector-rag/`
**API endpoint:** http://localhost:8000
**Interactive docs:** http://localhost:8000/docs

---

**Happy Searching! 🚀**
