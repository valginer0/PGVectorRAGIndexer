"""
Backend-side LanceDB adapter for PGVectorRAGIndexer.

Manages embedded LanceDB parent-child tables, indexing operations with 
process-safe file locking, and parent-stratified hybrid search.
"""

import logging
import math
import os
import json
import re
import uuid
import xxhash
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Sequence, Iterable
import pyarrow as pa
import lancedb
from lancedb.query import PhraseQuery
from filelock import FileLock

logger = logging.getLogger(__name__)

PARENT_TABLE = "parent_documents"
CHUNK_TABLE = "document_chunks"
# Folder, next to the tables, holding one marker file per running replacement
PENDING_DIR = "pending_replacements"
VECTOR_METRIC = "cosine"

# Defaults for the auto-sized semantic rescue pool (see auto_semantic_pool).
SEMANTIC_POOL_FLOOR_DEFAULT = 100
SEMANTIC_POOL_CAP_DEFAULT = 1000


def auto_semantic_pool(
    chunk_count: int,
    floor: int = SEMANTIC_POOL_FLOOR_DEFAULT,
    cap: int = SEMANTIC_POOL_CAP_DEFAULT,
) -> int:
    """Auto-size the semantic rescue pool from the live corpus size.

    A frozen pool (e.g. 100) covers a shrinking fraction of the corpus as it
    grows, silently degrading semantic recall on lexically-weak documents. We
    scale the scan depth as sqrt(chunk_count) -- a sub-linear compromise that
    grows enough to keep pace, yet slow enough to bound latency -- and clamp it
    to [floor, cap] so search has a guaranteed speed ceiling on huge corpora.
    """
    if chunk_count <= 0:
        return floor
    return max(floor, min(cap, round(math.sqrt(chunk_count))))


# A reference number, such as RW-2026-0203, 12/345678 or INV20260203
_REFERENCE_CANDIDATE = re.compile(r"[A-Za-z0-9]+(?:[-_./][A-Za-z0-9]+)*")
# Among other words, a reference decides the order only if so few documents have it
MAX_DOCUMENTS_PER_REFERENCE = 3
# How many documents to check for a reference in their text
REFERENCE_TEXT_CANDIDATES = 100
# How many passages of such a document to check for the reference
REFERENCE_PASSAGE_CANDIDATES = 2000


def find_references(query_text: str) -> Tuple[List[List[str]], bool]:
    """Find the reference numbers in a query.

    A reference has at least four digits, and also letters or separators, or at
    least five digits alone. That leaves out years (2026) and names such as EV6
    or COVID-19.

    Returns:
        The references, each as its lower-case parts (["rw", "2026", "0203"]),
        and whether the query holds nothing else.
    """
    tokens = _REFERENCE_CANDIDATE.findall(query_text)
    references = [
        re.split(r"[-_./]", token.lower())
        for token in tokens
        if sum(char.isdigit() for char in token) >= (5 if token.isdigit() else 4)
    ]
    return references, bool(references) and len(references) == len(tokens)


def contains_reference(text: str, parts: List[str]) -> bool:
    """Whether the text has the whole reference, with any separators in it.

    RW-2026-0203-4 and RW-2026-0203_04 are other references than RW-2026-0203.
    But a date can follow, as in RW-2026-0203-2026-01-05, and so can words and a
    single digit after an underscore, as in a copy of a file.
    """
    pattern = r"[-_./\s]{0,2}".join(re.escape(part) for part in parts)
    return re.search(
        rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"
        # No further number, unless it starts a date: 2026-01 or 20260105
        r"(?:(?![-/][0-9]|_[0-9]{2}|\.[0-9]+(?![a-z0-9]))"
        r"|(?=[-_./](?:19|20)[0-9]{2}[-_./]?[0-9]{2}))",
        text.lower(),
    ) is not None


def generate_chunk_id(document_id: str, chunk_index: int) -> int:
    """Generate a deterministic, unique positive int64 ID for a chunk."""
    h = xxhash.xxh64(f"{document_id}:{chunk_index}".encode())
    return h.intdigest() & 0x7fffffffffffffff


class BackendLanceDBAdapter:
    """Manages backend-side LanceDB tables and search query routing."""

    # Cap of chunks per parent document to prevent a single document from monopolizing search results.
    # Preserves precision-first ordering while ensuring diversity across documents.
    MAX_CHUNKS_PER_PARENT = 3

    def __init__(self, db_path: str, embedding_dimension: int = 384):
        self.db_path = Path(db_path)
        self.embedding_dimension = embedding_dimension
        self.db_path.mkdir(parents=True, exist_ok=True)
        
        # Initialize connection and file lock
        self.db = lancedb.connect(str(self.db_path))
        self.lock_path = self.db_path / "lancedb_write.lock"
        self.write_lock = FileLock(str(self.lock_path))
        
        # Define schemas
        self.parent_schema = pa.schema([
            pa.field("document_id", pa.string(), nullable=False),
            pa.field("source_uri", pa.string(), nullable=False),
            pa.field("aggregated_text", pa.string(), nullable=False),
            pa.field("chunk_count", pa.int32(), nullable=False),
            pa.field("document_type", pa.string(), nullable=True),
            pa.field("namespace", pa.string(), nullable=True),
            pa.field("category", pa.string(), nullable=True),
            pa.field("metadata", pa.string(), nullable=False)  # JSON-serialized metadata
        ])

        self.chunk_schema = pa.schema([
            pa.field("chunk_id", pa.int64(), nullable=False),
            pa.field("document_id", pa.string(), nullable=False),
            pa.field("chunk_index", pa.int32(), nullable=False),
            pa.field("text_content", pa.string(), nullable=False),
            pa.field("source_uri", pa.string(), nullable=False),
            pa.field("embedding", pa.list_(pa.float32(), self.embedding_dimension), nullable=False),
            pa.field("document_type", pa.string(), nullable=True),
            pa.field("namespace", pa.string(), nullable=True),
            pa.field("category", pa.string(), nullable=True),
            pa.field("metadata", pa.string(), nullable=False)  # JSON-serialized metadata
        ])

        # Auto-create tables on init
        self._ensure_tables_exist()

    def _ensure_tables_exist(self) -> None:
        """Create tables and FTS indexes if they do not exist. Thread/Process safe."""
        with self.write_lock:
            if not self._table_exists(PARENT_TABLE):
                logger.info(f"Creating LanceDB table: {PARENT_TABLE}")
                parent_table = self.db.create_table(PARENT_TABLE, schema=self.parent_schema)
                parent_table.create_fts_index("aggregated_text", with_position=True)
                
            if not self._table_exists(CHUNK_TABLE):
                logger.info(f"Creating LanceDB table: {CHUNK_TABLE}")
                chunk_table = self.db.create_table(CHUNK_TABLE, schema=self.chunk_schema)
                chunk_table.create_fts_index("text_content", with_position=True)

            # Create scalar indexes to speed up pre-filtered queries
            try:
                self.db.open_table(PARENT_TABLE).create_scalar_index("document_id")
            except Exception as e:
                logger.warning(f"Failed to create scalar index on parent table document_id: {e}")

            try:
                self.db.open_table(CHUNK_TABLE).create_scalar_index("document_id")
            except Exception as e:
                logger.warning(f"Failed to create scalar index on chunk table document_id: {e}")

    def _table_exists(self, table_name: str) -> bool:
        """Return True when a LanceDB table is listed or can be opened from disk."""
        try:
            if table_name in set(self.db.table_names()):
                return True
        except Exception as e:
            logger.warning("Failed to list LanceDB tables: %s", e)

        table_path = self.db_path / f"{table_name}.lance"
        if not table_path.exists():
            return False

        try:
            self.db.open_table(table_name)
            logger.warning(
                "LanceDB table %s was not listed but opened from existing directory %s.",
                table_name,
                table_path,
            )
            return True
        except Exception as e:
            raise RuntimeError(
                f"LanceDB table directory exists but could not be opened: {table_path} ({e})"
            ) from e

    def _build_doc_rows(
        self,
        document_id: str,
        source_uri: str,
        chunks: List[Tuple[int, str, List[float], Dict[str, Any]]],
        aggregated_text: str,
        doc_metadata: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """Build pyarrow parent and chunk row dictionaries for a document."""
        doc_type = doc_metadata.get("type") or doc_metadata.get("document_type")
        namespace = doc_metadata.get("namespace")
        category = doc_metadata.get("category")
        
        # Prepare parent row
        parent_row = {
            "document_id": document_id,
            "source_uri": source_uri,
            "aggregated_text": aggregated_text,
            "chunk_count": len(chunks),
            "document_type": doc_type,
            "namespace": namespace,
            "category": category,
            "metadata": json.dumps(doc_metadata)
        }
        
        # Prepare chunk rows
        chunk_rows = []
        for chunk_index, text, embedding, chunk_meta in chunks:
            chunk_id = generate_chunk_id(document_id, chunk_index)
            
            # Inherit core metadata if not specified in chunk
            c_type = chunk_meta.get("type") or chunk_meta.get("document_type") or doc_type
            c_namespace = chunk_meta.get("namespace") or namespace
            c_category = chunk_meta.get("category") or category
            
            # Merge document-level and chunk-level metadata
            merged_meta = {**doc_metadata, **chunk_meta}
            
            chunk_rows.append({
                "chunk_id": chunk_id,
                "document_id": document_id,
                "chunk_index": chunk_index,
                "text_content": text,
                "source_uri": source_uri,
                "embedding": embedding,
                "document_type": c_type,
                "namespace": c_namespace,
                "category": c_category,
                "metadata": json.dumps(merged_meta)
            })
            
        return parent_row, chunk_rows

    def upsert_document(
        self,
        document_id: str,
        source_uri: str,
        chunks: List[Tuple[int, str, List[float], Dict[str, Any]]],
        aggregated_text: str,
        doc_metadata: Dict[str, Any]
    ) -> None:
        """
        Insert or update a document in LanceDB.
        
        Deletes any pre-existing rows for the document_id before inserting.
        Acquires a write lock to prevent concurrent modifications from multiple workers.
        """
        with self.write_lock:
            parent_table = self.db.open_table(PARENT_TABLE)
            chunk_table = self.db.open_table(CHUNK_TABLE)
            
            # Clean up existing records to avoid duplicates
            safe_doc_id = document_id.replace("'", "''")
            parent_table.delete(f"document_id = '{safe_doc_id}'")
            chunk_table.delete(f"document_id = '{safe_doc_id}'")
            
            if not chunks:
                return

            parent_row, chunk_rows = self._build_doc_rows(
                document_id, source_uri, chunks, aggregated_text, doc_metadata
            )
            
            # Append new records to tables
            parent_arrow = pa.Table.from_pylist([parent_row], schema=self.parent_schema)
            chunk_arrow = pa.Table.from_pylist(chunk_rows, schema=self.chunk_schema)
            
            parent_table.add(parent_arrow)
            chunk_table.add(chunk_arrow)
            
            logger.info(f"Upserted document {document_id} with {len(chunks)} chunks to LanceDB.")

    def add_documents_bulk(
        self, 
        documents: Iterable[Tuple[str, str, List[Tuple[int, str, List[float], Dict[str, Any]]], str, Dict[str, Any]]]
    ) -> None:
        """Bulk-append many documents to EMPTY/fresh tables (no per-doc delete).
        `documents` is an iterable of
        (document_id, source_uri, chunks, aggregated_text, doc_metadata).
        Caller guarantees no pre-existing rows for these ids (used for from-empty
        rebuild) — duplicates are NOT prevented here."""
        with self.write_lock:
            parent_table = self.db.open_table(PARENT_TABLE)
            chunk_table = self.db.open_table(CHUNK_TABLE)
            
            parent_rows = []
            chunk_rows = []
            
            for doc_id, source_uri, chunks, aggregated_text, doc_metadata in documents:
                if not chunks:
                    continue
                parent_row, doc_chunks = self._build_doc_rows(
                    doc_id, source_uri, chunks, aggregated_text, doc_metadata
                )
                parent_rows.append(parent_row)
                chunk_rows.extend(doc_chunks)
                
                # Flush chunks in batches of 25000 to keep memory consumption low
                if len(chunk_rows) >= 25000:
                    chunk_arrow = pa.Table.from_pylist(chunk_rows, schema=self.chunk_schema)
                    chunk_table.add(chunk_arrow)
                    chunk_rows = []
            
            # Flush remaining chunks
            if chunk_rows:
                chunk_arrow = pa.Table.from_pylist(chunk_rows, schema=self.chunk_schema)
                chunk_table.add(chunk_arrow)
            
            # Flush parents once at the end
            if parent_rows:
                parent_arrow = pa.Table.from_pylist(parent_rows, schema=self.parent_schema)
                parent_table.add(parent_arrow)
                
            logger.info(f"Bulk-added {len(parent_rows)} documents to LanceDB.")

    # ------------------------------------------------------------------
    # Interrupted-replacement markers
    # ------------------------------------------------------------------
    # PostgreSQL and LanceDB cannot commit together, and comparing row counts
    # does not notice a replacement with the same number of chunks. A marker file
    # exists from before PostgreSQL commits until LanceDB has the same version.
    # One that is left behind means the index must be rebuilt.

    def mark_replacement_started(self) -> Path:
        """Durably record that a replacement is in progress. Returns its marker."""
        folder = self.db_path / PENDING_DIR
        folder.mkdir(exist_ok=True)
        marker = folder / uuid.uuid4().hex
        with open(marker, "w") as handle:
            os.fsync(handle.fileno())
        self._sync_directory(folder)
        self._sync_directory(self.db_path)
        return marker

    @staticmethod
    def _sync_directory(folder: Path) -> None:
        """Make a new directory entry survive a power cut (not supported on Windows)."""
        if os.name == "nt":
            return
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def interrupted_replacements(self) -> List[Path]:
        """Markers of replacements that have not finished."""
        folder = self.db_path / PENDING_DIR
        return list(folder.iterdir()) if folder.is_dir() else []

    @staticmethod
    def clear_markers(markers: Iterable[Path]) -> None:
        """Remove markers once LanceDB is known to match PostgreSQL."""
        for marker in markers:
            marker.unlink(missing_ok=True)

    def delete_document(self, document_id: str) -> int:
        """
        Delete a document by document_id.
        
        Acquires a write lock to prevent concurrent modifications.
        Returns the number of deleted chunk records.
        """
        with self.write_lock:
            parent_table = self.db.open_table(PARENT_TABLE)
            chunk_table = self.db.open_table(CHUNK_TABLE)
            
            safe_doc_id = document_id.replace("'", "''")
            
            # Count chunks before deletion to return count (estimate based on parent metadata)
            chunk_count = 0
            parent_rows = parent_table.search().where(f"document_id = '{safe_doc_id}'").to_arrow().to_pylist()
            if parent_rows:
                chunk_count = int(parent_rows[0].get("chunk_count") or 0)
            
            parent_table.delete(f"document_id = '{safe_doc_id}'")
            chunk_table.delete(f"document_id = '{safe_doc_id}'")
            
            logger.info(f"Deleted document {document_id} from LanceDB.")
            return chunk_count

    def list_documents(self, prefix: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        List all parent documents in LanceDB, projecting only necessary columns.
        
        Args:
            prefix: Optional path prefix filter to reduce scan size.
            
        Returns a list of dicts with document_id, source_uri, chunk_count, 
        and indexed_at (parsed from metadata).
        """
        parent_table = self.db.open_table(PARENT_TABLE)
        query = parent_table.search().select(["document_id", "source_uri", "chunk_count", "metadata"])
        
        if prefix:
            safe_prefix_forward = prefix.replace('\\', '/').replace("'", "''")
            safe_prefix_backward = prefix.replace('/', '\\').replace("'", "''")
            query = query.where(
                f"starts_with(source_uri, '{safe_prefix_forward}') OR starts_with(source_uri, '{safe_prefix_backward}')"
            )

        rows = query.to_arrow().to_pylist()
        
        results = []
        for row in rows:
            doc_meta_str = row.get("metadata", "{}")
            doc_meta = {}
            if doc_meta_str:
                try:
                    doc_meta = json.loads(doc_meta_str) if isinstance(doc_meta_str, str) else doc_meta_str
                except Exception:
                    pass
            
            indexed_at = doc_meta.get("processed_at") or doc_meta.get("indexed_at")
            
            results.append({
                "document_id": row["document_id"],
                "source_uri": row["source_uri"],
                "chunk_count": int(row["chunk_count"]),
                "indexed_at": indexed_at
            })
            
        return results


    def bulk_delete(self, filters: Dict[str, Any]) -> int:
        """
        Delete documents matching the filters.
        
        Acquires a write lock to prevent concurrent modifications.
        Returns the number of deleted parent records.
        """
        with self.write_lock:
            parent_table = self.db.open_table(PARENT_TABLE)
            chunk_table = self.db.open_table(CHUNK_TABLE)
            
            where_clause = self._build_lancedb_filter_clause(filters)
            if not where_clause:
                raise ValueError("Filters are required for bulk delete")
                
            # Count parents before deleting
            parent_rows = parent_table.search().where(where_clause).to_arrow().to_pylist()
            deleted_count = len(parent_rows)
            
            parent_table.delete(where_clause)
            chunk_table.delete(where_clause)
            
            logger.info(f"Bulk deleted {deleted_count} documents matching filters from LanceDB.")
            return deleted_count

    def _documents_with_references(
        self, references: List[List[str]], filters: Optional[Dict[str, Any]]
    ) -> Dict[str, int]:
        """Documents that have every reference in the path (2) or the text (1).

        ``filters`` apply here as
        everywhere: they also hide documents the caller may not see.
        """
        parents = self.db.open_table(PARENT_TABLE)
        base_filter = self._build_lancedb_filter_clause(filters) if filters else None
        in_path: Dict[str, None] = {}
        matches: Optional[set] = None
        for parts in references:
            # Narrowed down in the database, then checked exactly.
            like = f"lower(source_uri) LIKE '%{'%'.join(parts)}%'"
            rows = (
                parents.search()
                .where(f"{base_filter} AND {like}" if base_filter else like)
                .select(["document_id", "source_uri"])
                .to_arrow().to_pylist()
            )
            path_ids = [
                row["document_id"] for row in rows if contains_reference(row["source_uri"], parts)
            ]
            in_path.update(dict.fromkeys(path_ids))

            try:
                text_search = parents.search(
                    PhraseQuery(" ".join(parts), "aggregated_text"), query_type="fts"
                )
                if base_filter:
                    text_search = text_search.where(base_filter, prefilter=True)
                rows = (
                    text_search.select(["document_id", "aggregated_text"])
                    .limit(REFERENCE_TEXT_CANDIDATES).to_arrow().to_pylist()
                )
            except Exception as e:
                # For example an index without word positions. The ordinary search
                # must still answer.
                logger.warning("Could not look up a reference number in the text: %s", e)
                rows = []
            found = set(path_ids) | {
                row["document_id"] for row in rows
                if contains_reference(row["aggregated_text"], parts)
            }
            matches = found if matches is None else matches & found
        return {doc_id: 2 if doc_id in in_path else 1 for doc_id in matches or ()}

    def search_parent_child(
        self,
        query_text: str,
        query_vector: List[float],
        parent_limit: int = 5,
        child_limit: int = 10,
        child_parent_spill_ratio: float = 1.0,
        semantic_candidate_pool: Optional[int] = None,
        semantic_pool_floor: int = SEMANTIC_POOL_FLOOR_DEFAULT,
        semantic_pool_cap: int = SEMANTIC_POOL_CAP_DEFAULT,
        filters: Optional[Dict[str, Any]] = None,
        min_score: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """
        Perform a parent-stratified child chunk vector retrieval with parallel hybrid parent selection.
        
        1. FTS search on parent aggregated text (lexical path).
        2. Global vector search on chunk embeddings to select candidate parent documents (semantic path).
        3. Fuse lexical and semantic parent candidates using Reciprocal Rank Fusion (RRF).
           Documents that have the reference number asked for come before all others.
        4. Local vector search per qualified parent, capped to MAX_CHUNKS_PER_PARENT.
        5. Interleave and sort results.

        ``min_score`` leaves out chunks with a lower similarity before the results
        are cut to ``child_limit``, except in documents with the reference number.
        """
        parents = self.db.open_table(PARENT_TABLE)
        chunks = self.db.open_table(CHUNK_TABLE)

        # Auto-size the semantic rescue pool from the live corpus when not pinned,
        # so recall keeps pace as the corpus grows (count_rows is a cheap metadata read).
        if semantic_candidate_pool is None:
            semantic_candidate_pool = auto_semantic_pool(
                chunks.count_rows(), semantic_pool_floor, semantic_pool_cap
            )
            logger.debug(
                "Auto-sized semantic_candidate_pool=%d (chunks=%d, floor=%d, cap=%d)",
                semantic_candidate_pool, chunks.count_rows(), semantic_pool_floor, semantic_pool_cap,
            )

        # 1. Lexical Path: Search parent documents using FTS
        parent_search = parents.search(query_text, query_type="fts")
        if filters:
            parent_where = self._build_lancedb_filter_clause(filters)
            if parent_where:
                parent_search = parent_search.where(parent_where)
                
        parent_rows = parent_search.limit(parent_limit).to_arrow().to_pylist()
        
        # Determine allowed parent document_ids from FTS branch using FTS rank
        fts_parent_ranks = {}
        for rank, row in enumerate(parent_rows, 1):
            fts_parent_ranks[row["document_id"]] = rank
                    
        # 2. Semantic Path: Search globally for candidate chunks and extract parent IDs
        global_chunk_search = chunks.search(query_vector, vector_column_name="embedding").metric("cosine")
        if filters:
            chunk_filter = self._build_lancedb_filter_clause(filters)
            if chunk_filter:
                global_chunk_search = global_chunk_search.where(chunk_filter, prefilter=True)
                
        # Retrieve global candidate chunks to allow semantic rescue of lexically-weak docs.
        # This stage only needs the parent document_id (+ implicit _distance for rank), so we
        # select just that column -- skipping embedding/text payload makes deep scans much cheaper.
        global_chunk_rows = (
            global_chunk_search.limit(semantic_candidate_pool)
            .select(["document_id"])
            .to_arrow().to_pylist()
        )
        
        vector_parent_ranks = {}
        vector_rank_counter = 1
        for row in global_chunk_rows:
            doc_id = row["document_id"]
            if doc_id not in vector_parent_ranks:
                vector_parent_ranks[doc_id] = vector_rank_counter
                vector_rank_counter += 1
                
        # 3. Hybrid Fusion: Merge FTS and Vector parent candidate lists using RRF
        # A reference number is split into words by the lexical path and means
        # nothing to the semantic path, so documents that have all of it are looked
        # up separately and placed first.
        reference_matches: Dict[str, int] = {}
        references, only_references = find_references(query_text)
        if references:
            reference_matches = self._documents_with_references(references, filters)
            if not only_references and len(reference_matches) > MAX_DOCUMENTS_PER_REFERENCE:
                reference_matches = {}

        all_parent_ids = (
            set(fts_parent_ranks.keys()) | set(vector_parent_ranks.keys()) | set(reference_matches)
        )
        if not all_parent_ids:
            return []
            
        parent_scores = []
        for doc_id in all_parent_ids:
            fts_rank = fts_parent_ranks.get(doc_id)
            vector_rank = vector_parent_ranks.get(doc_id)
            
            fts_score = 1.0 / (60.0 + fts_rank) if fts_rank is not None else 0.0
            vector_score = 1.0 / (60.0 + vector_rank) if vector_rank is not None else 0.0
            rrf_score = fts_score + vector_score
            parent_scores.append((doc_id, rrf_score))
            
        # Sort parents by unified RRF score descending
        parent_scores.sort(key=lambda x: -x[1])
        with_reference = sorted(
            (p for p in parent_scores if p[0] in reference_matches),
            key=lambda p: (-reference_matches[p[0]], -p[1], p[0]),
        )[:parent_limit]
        others = [p for p in parent_scores if p[0] not in reference_matches]
        selected_parents = others[:parent_limit - len(with_reference)]
        
        # Apply child_parent_spill_ratio to filter the fused RRF scores
        top_rrf = selected_parents[0][1] if selected_parents else 0.0
        allowed_parents = with_reference + [
            p for p in selected_parents
            if p[1] >= top_rrf * child_parent_spill_ratio
        ]
        
        allowed_parent_ids = [p[0] for p in allowed_parents]
        parent_ranks = {doc_id: rank for rank, (doc_id, _) in enumerate(allowed_parents, 1)}
                
        # 4. Vector search per qualified parent
        stratified_rows = []
        for doc_id in allowed_parent_ids:
            chunk_search = chunks.search(query_vector, vector_column_name="embedding").metric("cosine")
            
            # Formulate the filter: document_id must match doc_id AND any additional chunk-level filters
            safe_doc_id = str(doc_id).replace("'", "''")
            filter_clauses = [f"document_id = '{safe_doc_id}'"]
            if filters:
                chunk_filter = self._build_lancedb_filter_clause(filters)
                if chunk_filter:
                    filter_clauses.append(chunk_filter)
                    
            chunk_search = chunk_search.where(" AND ".join(filter_clauses), prefilter=True)
            
            # Cap child retrieval per parent to prevent a single document from dominating results
            limit_val = min(child_limit, self.MAX_CHUNKS_PER_PARENT)
            if doc_id in reference_matches:
                # The passage with the number, not just the document: a number means
                # nothing to the embedding, so in a long price list the passages
                # closest to it were other rows.
                chunk_search = chunk_search.limit(REFERENCE_PASSAGE_CANDIDATES)
                per_parent_rows = chunk_search.to_arrow().to_pylist()
                for row in per_parent_rows:
                    row["has_reference"] = any(
                        contains_reference(row["text_content"], parts) for parts in references
                    )
                per_parent_rows.sort(key=lambda row: not row["has_reference"])
                per_parent_rows = per_parent_rows[:limit_val]
            else:
                per_parent_rows = chunk_search.limit(limit_val).to_arrow().to_pylist()
            stratified_rows.extend(per_parent_rows)
            
        if min_score is not None:
            stratified_rows = [
                row for row in stratified_rows
                if row["document_id"] in reference_matches
                or max(0.0, 1.0 - float(row.get("_distance", 1.0))) >= min_score
            ]

        # 5. Sort aggregated chunks: precision-first (first by parent_rank, then by vector distance)
        stratified_rows.sort(
            key=lambda row: (
                parent_ranks.get(row["document_id"], len(parent_ranks) + 1),
                not row.get("has_reference", False),
                float(row.get("_distance", 1.0))
            )
        )
        
        # Take the top child_limit chunks
        final_rows = stratified_rows[:child_limit]
        
        # 6. Format results to match search API model
        formatted_results = []
        for row in final_rows:
            meta_str = row.get("metadata", "{}")
            try:
                metadata = json.loads(meta_str) if isinstance(meta_str, str) else meta_str
            except Exception:
                metadata = {}
                
            formatted_results.append({
                "chunk_id": int(row["chunk_id"]),
                "document_id": str(row["document_id"]),
                "chunk_index": int(row["chunk_index"]),
                "text_content": str(row["text_content"]),
                "source_uri": str(row["source_uri"]),
                "distance": float(row.get("_distance", 1.0)),
                "metadata": metadata,
                "parent_rank": parent_ranks.get(row["document_id"]),
                "reference_match": reference_matches.get(row["document_id"], 0),
                "has_reference": row.get("has_reference", False),
            })
            
        return formatted_results

    @staticmethod
    def _path_prefix_clause(prefix: Any) -> Optional[str]:
        """DataFusion clause matching documents under a literal folder prefix.

        source_uri is stored raw (may use either slash style), so match both
        directions with a folder-boundary separator — same convention as
        list_documents(prefix=...). Uses starts_with, so no LIKE-wildcard
        escaping is needed. Returns None for empty/root prefixes.
        """
        # '//' runs preserved on purpose: a UNC prefix '\\server\share'
        # normalizes to '//server/share', and the backward variant below then
        # reproduces the raw stored form '\\server\share\' exactly.
        norm = (
            str(prefix)
            .replace('\\', '/')
            .replace('\t', '/')
            .replace('\n', '/')
            .replace('\r', '/')
        ).rstrip('/')
        if not norm:
            return None
        safe_fwd = (norm + '/').replace("'", "''")
        safe_bwd = (norm + '/').replace('/', '\\').replace("'", "''")
        return (
            f"(starts_with(source_uri, '{safe_fwd}') OR "
            f"starts_with(source_uri, '{safe_bwd}'))"
        )

    def _build_lancedb_filter_clause(self, filters: Dict[str, Any]) -> Optional[str]:
        """Convert standard filters to a SQL-like string compatible with LanceDB/DataFusion."""
        clauses = []
        for key, value in filters.items():
            if key == 'extensions' and isinstance(value, list) and value:
                ext_clauses = []
                for ext in value:
                    normalized = ext if ext.startswith('.') else f'.{ext}'
                    # Defensive comparison using lower() to prevent ILIKE variations.
                    # Note: LIKE wildcards (%/_) in the value are not escaped —
                    # extensions come from the indexed-extensions dropdown, not
                    # free text, so only quotes need escaping here.
                    safe_ext = normalized.lower().replace("'", "''")
                    ext_clauses.append(f"lower(source_uri) LIKE '%{safe_ext}'")
                clauses.append(f"({' OR '.join(ext_clauses)})")
            elif key in ['type', 'namespace', 'category']:
                col_name = "document_type" if key == "type" else key
                safe_val = str(value).replace("'", "''")
                clauses.append(f"{col_name} = '{safe_val}'")
            elif key.startswith('metadata.'):
                meta_key = key[9:]
                safe_val = str(value).replace("'", "''")
                if meta_key in ['type', 'namespace', 'category']:
                    col_name = "document_type" if meta_key == "type" else meta_key
                    clauses.append(f"{col_name} = '{safe_val}'")
                else:
                    # Fallback to wildcard search inside JSON metadata string
                    safe_key = meta_key.replace("'", "''")
                    # Substring match over serialized JSON — can false-positive
                    # when the key/value pair appears inside a nested value.
                    # Acceptable for this fallback; exact filtering belongs on
                    # real columns (type/namespace/category) handled above.
                    clauses.append(
                        f"(metadata LIKE '%\"{safe_key}\": \"{safe_val}\"%' OR "
                        f"metadata LIKE '%\"{safe_key}\":\"{safe_val}\"%')"
                    )
            elif key in ['document_id', 'source_uri']:
                safe_val = str(value).replace("'", "''")
                clauses.append(f"{key} = '{safe_val}'")
            elif key == 'source_uri_like':
                normalized = (
                    str(value)
                    .replace('\\', '/')
                    .replace('\t', '/')
                    .replace('\n', '/')
                    .replace('\r', '/')
                )
                while '//' in normalized:
                    normalized = normalized.replace('//', '/')
                normalized = normalized.replace('*', '%').replace('?', '_')
                if '%' not in normalized and '_' not in normalized:
                    normalized = f"%{normalized}%"
                safe_pattern = normalized.lower().replace("'", "''")
                clauses.append(f"lower(source_uri) LIKE '{safe_pattern}'")
            elif key == 'excluded_document_ids':
                if isinstance(value, list) and value:
                    safe_ids = ", ".join(
                        "'{}'".format(str(doc_id).replace("'", "''")) for doc_id in value
                    )
                    clauses.append(f"document_id NOT IN ({safe_ids})")
            elif key in ('path_prefixes', 'excluded_path_prefixes'):
                if isinstance(value, list) and value:
                    prefix_clauses = [
                        c for c in (
                            self._path_prefix_clause(prefix) for prefix in value
                        ) if c is not None
                    ]
                    if prefix_clauses:
                        joined = " OR ".join(prefix_clauses)
                        if key == 'path_prefixes':
                            clauses.append(f"({joined})")
                        else:
                            clauses.append(f"NOT ({joined})")
            elif key == 'source_uri_prefix':
                prefix_clause = self._path_prefix_clause(value)
                if prefix_clause is not None:
                    clauses.append(prefix_clause)
            elif key == 'allowed_namespaces':
                if isinstance(value, list):
                    if value:
                        safe_ns = ", ".join(
                            "'{}'".format(str(ns).replace("'", "''")) for ns in value
                        )
                        clauses.append(f"namespace IN ({safe_ns})")
                    else:
                        # Empty allowlist = access to nothing (fail closed);
                        # document_id is non-nullable so this matches no rows.
                        clauses.append("document_id IS NULL")
            else:
                raise ValueError(f"Unsupported filter key: {key}")

        return " AND ".join(clauses) if clauses else None

    def rebuild_fts_index(self, parent_only: bool = False) -> bool:
        """
        Rebuild FTS index on parent and optionally chunk tables.
        
        Since LanceDB FTS indexes are static and do not dynamically index newly 
        appended rows, a freshness lag exists where live-indexed documents are not 
        searchable until rebuild_fts_index() or optimize_vector_index() is run.
        Rebuilding the parent index only is fast and suitable for single document
        or batch indexing freshness.

        Returns False if a rebuild failed. Keyword search then misses new documents.
        """
        succeeded = True
        with self.write_lock:
            logger.info("Rebuilding FTS index on LanceDB parent table...")
            try:
                self.db.open_table(PARENT_TABLE).create_fts_index("aggregated_text", replace=True, with_position=True)
            except Exception as e:
                logger.warning(f"Failed to rebuild FTS index on parent table: {e}")
                succeeded = False

            if not parent_only:
                logger.info("Rebuilding FTS index on LanceDB chunk table...")
                try:
                    self.db.open_table(CHUNK_TABLE).create_fts_index("text_content", replace=True, with_position=True)
                except Exception as e:
                    logger.warning(f"Failed to rebuild FTS index on chunk table: {e}")
                    succeeded = False
        return succeeded

    def optimize_vector_index(self) -> bool:
        """
        Compact files and optimize tables to reclaim space and improve performance.
        Also explicitly rebuilds the FTS indexes to refresh search freshness.

        Returns False if an FTS index could not be rebuilt.
        """
        with self.write_lock:
            logger.info("Optimizing LanceDB parent table...")
            parent_table = self.db.open_table(PARENT_TABLE)
            try:
                parent_table.compact_files()
                parent_table.cleanup_old_versions()
            except Exception as e:
                logger.warning(f"Parent table optimization failed: {e}")
                
            logger.info("Optimizing LanceDB chunk table...")
            chunk_table = self.db.open_table(CHUNK_TABLE)
            try:
                chunk_table.compact_files()
                chunk_table.cleanup_old_versions()
            except Exception as e:
                logger.warning(f"Chunk table optimization failed: {e}")

        # Explicitly rebuild FTS indexes to restore query freshness
        return self.rebuild_fts_index()

    def get_statistics(self) -> Dict[str, Any]:
        """Get statistics of the LanceDB index."""
        parents = self.db.open_table(PARENT_TABLE)
        chunks = self.db.open_table(CHUNK_TABLE)
        
        total_documents = parents.count_rows()
        total_chunks = chunks.count_rows()
        avg_chunks = int(total_chunks / total_documents) if total_documents > 0 else 0
        
        return {
            "total_documents": total_documents,
            "total_chunks": total_chunks,
            "avg_chunks_per_document": avg_chunks
        }
