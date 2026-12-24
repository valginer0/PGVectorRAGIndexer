"""
Shared service instances and helpers for the PGVectorRAGIndexer API.
"""

import os
import logging
from typing import Optional, List, Dict, Any, TYPE_CHECKING

from fastapi import Response

if TYPE_CHECKING:
    from indexer_v2 import DocumentIndexer
    from retriever_v2 import DocumentRetriever
    from lancedb_adapter import BackendLanceDBAdapter

logger = logging.getLogger(__name__)

def _add_deprecation_headers(response: Response) -> None:
    """Add RFC 8594 deprecation headers to a response."""
    response.headers["Deprecation"] = "true"
    response.headers["Sunset"] = "Sat, 01 Nov 2026 00:00:00 GMT"
    response.headers["Link"] = '</api/v1/retention/run>; rel="successor-version"'

# Singletons for services
indexer: Optional["DocumentIndexer"] = None
retriever: Optional["DocumentRetriever"] = None
lancedb_adapter: Optional["BackendLanceDBAdapter"] = None

# Track encrypted PDFs encountered (in-memory, cleared on restart)
encrypted_pdfs_encountered: List[Dict[str, Any]] = []

# Initialization state
init_complete = False
init_error = None
recovery_message: Optional[str] = None
# While set, the API refuses changes and answers with this text (see
# collation_repair.py). Searching stays possible.
changes_blocked: Optional[str] = None


def get_indexer() -> "DocumentIndexer":
    """Get or create singleton indexer instance."""
    global indexer
    if indexer is None:
        from indexer_v2 import DocumentIndexer
        indexer = DocumentIndexer()
    return indexer


def get_retriever() -> "DocumentRetriever":
    """Get or create singleton retriever instance."""
    global retriever
    if retriever is None:
        from retriever_v2 import DocumentRetriever
        retriever = DocumentRetriever()
    return retriever


def get_lancedb_adapter() -> "BackendLanceDBAdapter":
    """Get or create singleton LanceDB adapter instance."""
    global lancedb_adapter
    if lancedb_adapter is None:
        from lancedb_adapter import BackendLanceDBAdapter
        from config import get_config
        config = get_config()
        lancedb_adapter = BackendLanceDBAdapter(
            db_path=config.retrieval.lancedb_storage_path,
            embedding_dimension=config.embedding.dimension
        )
    return lancedb_adapter


def reset_services():
    """Reset service singletons (primarily for testing)."""
    global indexer, retriever, lancedb_adapter
    indexer = None
    retriever = None
    lancedb_adapter = None


def set_init_failed(error_msg: str):
    """Force an initialization failure state (primarily for testing)."""
    global init_complete, init_error
    init_complete = False
    init_error = error_msg
