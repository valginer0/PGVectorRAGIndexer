# Database Backup Guide

## Built-in Automatic Backups (v2.12.0+)

PGVectorRAGIndexer now includes **automatic database backups** that require no setup:

- **Startup backups**: A pg_dump backup is created every time the Docker containers start (keeps last 3).
- **Pre-migration backups**: A backup is created before any schema migration runs (keeps last 5).
- **Pre-reindex backups**: A backup is created before the text indexes are rebuilt (keeps last 2). See [Database sorting version changed](#database-sorting-version-changed).
- **Auto-recovery**: If the database is empty but backups exist (e.g., after a Docker volume wipe), the system automatically restores from the most recent backup on startup.
- **Backup location**: `./backups/` in your project directory (host-mounted via Docker volume).

**No configuration needed** — this works out of the box with the default `docker-compose.yml`.

### Desktop App Restore

You can also restore from a JSON backup file (created via the Manage tab's "Export Backup" button):

1. Go to the **Manage** tab
2. Click **"Restore from Backup File"**
3. Select your `.json` backup file
4. Confirm the restore

---

## External Backup & Google Drive Sync (Optional)

> [!NOTE]
> The section below is for users who want **additional** backups beyond the built-in automatic system — e.g., cloud sync to Google Drive or S3.

## 🎯 Quick Start

### One-Time Setup

1. **Make scripts executable**:
```bash
chmod +x backup_database.sh restore_database.sh sync_to_gdrive.sh
```

2. **Install rclone** (for Google Drive sync):
```bash
sudo apt update
sudo apt install rclone
```

3. **Configure Google Drive**:
```bash
rclone config
```

Follow the prompts:
- Choose `n` for new remote
- Name it `gdrive`
- Choose `drive` for Google Drive
- Follow authentication steps
- Choose `1` for full access

### Daily Usage

**Backup and sync to Google Drive**:
```bash
./backup_database.sh && ./sync_to_gdrive.sh
```

That's it! Your database is backed up locally and synced to Google Drive.

---

## 📋 Detailed Instructions

### 1. Local Backup

**Create a backup**:
```bash
./backup_database.sh
```

This will:
- ✅ Create timestamped SQL backup in `./backups/`
- ✅ Update `latest_backup.sql` symlink
- ✅ Clean up backups older than 30 days
- ✅ Show backup size and statistics

**Backup location**:
```
./backups/
├── pgvector_backup_20250112_143022.sql
├── pgvector_backup_20250113_090015.sql
├── pgvector_backup_20250114_120530.sql
└── latest_backup.sql -> pgvector_backup_20250114_120530.sql
```

### 2. Sync to Google Drive

**First-time setup**:
```bash
# Install rclone
sudo apt install rclone

# Configure Google Drive
rclone config
```

**Sync backups**:
```bash
./sync_to_gdrive.sh
```

This will:
- ✅ Upload all backups to Google Drive
- ✅ Show progress and statistics
- ✅ Only upload changed files (efficient)
- ✅ Verify sync completed successfully

**Google Drive location**:
```
Google Drive/
└── PGVectorRAGIndexer/
    └── backups/
        ├── pgvector_backup_20250112_143022.sql
        ├── pgvector_backup_20250113_090015.sql
        └── pgvector_backup_20250114_120530.sql
```

### 3. Restore from Backup

**Restore latest backup**:
```bash
./restore_database.sh ./backups/latest_backup.sql
```

**Restore specific backup**:
```bash
./restore_database.sh ./backups/pgvector_backup_20250112_143022.sql
```

**Restore from Google Drive**:
```bash
# Download backups from Google Drive
rclone copy gdrive:PGVectorRAGIndexer/backups ./backups

# Restore
./restore_database.sh ./backups/latest_backup.sql
```

⚠️ **Warning**: Restore will replace ALL current data!

---

## 🤖 Automated Backups

### Option 1: Cron Job (Linux/WSL)

**Edit crontab**:
```bash
crontab -e
```

**Add daily backup at 2 AM**:
```bash
0 2 * * * cd ~/projects/PGVectorRAGIndexer && ./backup_database.sh >> ./backups/backup.log 2>&1
```

**Add sync to Google Drive at 2:30 AM**:
```bash
30 2 * * * cd ~/projects/PGVectorRAGIndexer && ./sync_to_gdrive.sh >> ./backups/sync.log 2>&1
```

**Common schedules**:
```bash
# Every day at 2 AM
0 2 * * * /path/to/backup_database.sh

# Every 6 hours
0 */6 * * * /path/to/backup_database.sh

# Every Sunday at 3 AM
0 3 * * 0 /path/to/backup_database.sh

# Every hour
0 * * * * /path/to/backup_database.sh
```

### Option 2: Windows Task Scheduler

1. Open **Task Scheduler**
2. Create **New Task**
3. **Trigger**: Daily at 2:00 AM
4. **Action**: Start a program
   - Program: `wsl`
   - Arguments: `wsl bash -c "cd ~/projects/PGVectorRAGIndexer && ./backup_database.sh && ./sync_to_gdrive.sh"`

### Option 3: Manual Script

Create `auto_backup.sh`:
```bash
#!/bin/bash
cd ~/projects/PGVectorRAGIndexer
./backup_database.sh && ./sync_to_gdrive.sh
```

Run whenever needed:
```bash
./auto_backup.sh
```

---

## 🔧 Advanced Configuration

### Change Backup Retention

Edit `backup_database.sh`:
```bash
# Keep backups for 60 days instead of 30
RETENTION_DAYS=60
```

### Change Google Drive Path

Edit `sync_to_gdrive.sh`:
```bash
# Use different folder in Google Drive
GDRIVE_PATH="MyBackups/Database"
```

### Compress Backups

Add compression to save space:
```bash
# In backup_database.sh, change:
docker exec "$CONTAINER_NAME" pg_dump -U "$DB_USER" "$DB_NAME" | gzip > "$BACKUP_FILE.gz"
```

### Encrypt Backups

Add encryption for security:
```bash
# Backup with encryption
docker exec "$CONTAINER_NAME" pg_dump -U "$DB_USER" "$DB_NAME" | \
    gpg --symmetric --cipher-algo AES256 > "$BACKUP_FILE.gpg"

# Restore encrypted backup
gpg --decrypt "$BACKUP_FILE.gpg" | \
    docker exec -i "$CONTAINER_NAME" psql -U "$DB_USER" -d "$DB_NAME"
```

---

## 📊 Monitoring Backups

### Check Backup Status

**List all backups**:
```bash
ls -lh ./backups/
```

**Check backup size**:
```bash
du -sh ./backups/
```

**Verify latest backup**:
```bash
ls -lh ./backups/latest_backup.sql
```

### Check Google Drive Sync

**List files in Google Drive**:
```bash
rclone ls gdrive:PGVectorRAGIndexer/backups
```

**Check sync status**:
```bash
rclone check ./backups gdrive:PGVectorRAGIndexer/backups
```

**Show Google Drive usage**:
```bash
rclone about gdrive:
```

---

## 🆘 Troubleshooting

### Container Not Running

**Error**: "Container 'vector_rag_db' is not running!"

**Solution**:
```bash
docker-compose up -d
```

### rclone Not Found

**Error**: "rclone is not installed!"

**Solution**:
```bash
sudo apt update
sudo apt install rclone
```

### Google Drive Not Configured

**Error**: "Google Drive remote 'gdrive' not configured!"

**Solution**:
```bash
rclone config
# Follow prompts to add Google Drive
```

### Permission Denied

**Error**: "Permission denied: ./backup_database.sh"

**Solution**:
```bash
chmod +x backup_database.sh restore_database.sh sync_to_gdrive.sh
```

### Backup Failed

**Check container logs**:
```bash
docker logs vector_rag_db
```

**Check disk space**:
```bash
df -h
```

### Database sorting version changed

PostgreSQL sorts text with the rules of its operating system. When the database
moves to a newer system, indexes built with the old rules can miss records or
allow duplicates. PostgreSQL then warns that a database "has a collation version
mismatch". This happened to installations that updated the database image
`pgvector/pgvector:pg16` after December 8, 2026, when it moved from Debian 12 to
Debian 13.

**With the database that comes with RagVault**, nothing needs to be done.
Version 2.17.4 and later notice this when they start, make a backup
(`backups/pre_reindex_*.sql`) and rebuild the indexes. Changes to documents are
refused until that is finished. If it fails, they stay refused, searching still
works, and `docker logs vector_rag_app` shows the reason. After solving it, for
example by freeing disk space, restart RagVault. If the log mentions duplicate
keys, records were already duplicated; ask for help before deleting anything.

**With your own PostgreSQL server**, RagVault only shows a message. Stop
RagVault, back up the database, connect to it as its owner, for example with
`psql`, and run these two commands in one session, with your database's name:

```sql
SET max_parallel_maintenance_workers = 0;
REINDEX DATABASE rag_vector_db;
```

The first one saves shared memory, which is scarce in a Docker container. The
second also rebuilds the vector index, which can take a while and need more
memory with many documents. If it reports duplicate keys, records were already
duplicated: keep the backup and ask for help before deleting anything.

**Only if `REINDEX` finished without an error**, run this too. It switches off
the warning, so running it after an error would hide the problem:

```sql
ALTER DATABASE rag_vector_db REFRESH COLLATION VERSION;
```

### Restore Failed

**Check backup file**:
```bash
head -n 20 ./backups/latest_backup.sql
```

**Verify database connection**:
```bash
docker exec vector_rag_db psql -U rag_user -d rag_vector_db -c "SELECT version();"
```

---

## 📁 Backup File Structure

### Backup Contains

- ✅ All document chunks and embeddings
- ✅ Document metadata
- ✅ Database schema and indexes
- ✅ pgvector extension configuration
- ✅ All custom views and triggers

### Backup Does NOT Contain

- ❌ Docker container configuration
- ❌ Application code
- ❌ Python dependencies
- ❌ Environment variables (.env file)

**Important**: Also backup your `.env` file separately!

---

## 🔐 Security Best Practices

1. **Encrypt sensitive backups**:
   ```bash
   gpg --symmetric backup.sql
   ```

2. **Secure Google Drive access**:
   - Use service account for automation
   - Enable 2FA on Google account
   - Limit rclone permissions

3. **Protect backup files**:
   ```bash
   chmod 600 ./backups/*.sql
   ```

4. **Regular testing**:
   - Test restore monthly
   - Verify backup integrity
   - Document restore procedures

5. **Multiple backup locations**:
   - Local backups
   - Google Drive
   - External hard drive
   - Cloud storage (S3, Azure, etc.)

---

## 📞 Support

For backup issues:
- Check logs in `./backups/backup.log`
- Review Docker container logs
- Verify disk space and permissions
- Contact: hello@ragvault.net

---

**Last Updated**: 2025  
**Status**: Production Ready ✅
