"""Searching for a reference number, and the minimum score, with a real LanceDB index."""

from types import SimpleNamespace

import pytest

from lancedb_adapter import BackendLanceDBAdapter, contains_reference, find_references


@pytest.mark.parametrize("query, references, only", [
    ("RW-2026-0203", [["rw", "2026", "0203"]], True),
    ("inv20260203", [["inv20260203"]], True),
    ("  RW-2026-0203. ", [["rw", "2026", "0203"]], True),
    ("invoice RW-2026-0203", [["rw", "2026", "0203"]], False),
    ("budget 2026", [], False),
    ("2026", [], False),
    ("4500123456", [["4500123456"]], True),
    ("COVID-19 rules", [], False),
    ("EV6 battery", [], False),
    ("", [], False),
])
def test_find_references(query, references, only):
    assert find_references(query) == (references, only)


@pytest.mark.parametrize("text, expected", [
    ("/docs/RW-2026-0203 site note.docx", True),
    ("/docs/rw_2026_0203.docx", True),
    ("see RW 2026 0203.", True),
    ("/docs/RW-2026-02031.docx", False),
    ("/docs/ARW-2026-0203.docx", False),
    ("/docs/RW-2026-0204.docx", False),
    ("/docs/RW-2026-0203-4.docx", False),
    ("/docs/RW-2026-0203-0004.docx", False),
    ("/docs/RW-2026-0203-20260105.docx", True),
    ("/docs/RW-2026-0203_0004.docx", False),
    ("/docs/RW-2026-0203_20260105.docx", True),
    ("/docs/RW-2026-0203_04.docx", False),
    ("/docs/RW-2026-0203.17.docx", False),
    ("/docs/RW-2026-0203.7z", True),
    ("/docs/RW-2026-0203/17.docx", False),
    ("/docs/RW-2026-0203-2026-01-05.docx", True),
    ("/docs/2026-01-05-RW-2026-0203.docx", True),
    ("/docs/RW-2026-0203-final.docx", True),
    ("/docs/RW-2026-0203_2.docx", True),
    ("see RW-2026-\n0203", True),
])
def test_contains_reference(text, expected):
    assert contains_reference(text, ["rw", "2026", "0203"]) is expected


def _vector(similarity):
    """A vector whose cosine similarity to the query [1, 0, ...] is given."""
    return [similarity, (1 - similarity ** 2) ** 0.5, 0.0, 0.0]


@pytest.fixture
def adapter(tmp_path):
    adapter = BackendLanceDBAdapter(str(tmp_path), embedding_dimension=4)
    documents = {
        # The other files share parts of the number, and are closer in meaning.
        "near-1": ("/docs/RW-2026-0117 letter.txt", "RW 2026 RW 2026 pages of notes 0203", 0.9),
        "near-2": ("/docs/RW-2026-0204 letter.txt", "reference RW-2026-0204, 2026", 0.8),
        "in-text": ("/docs/minutes.txt", "We discussed RW-2026-0203 at length", 0.05),
        "in-name": ("/docs/RW-2026-0203 site note.txt", "The pump was replaced", 0.1),
        "hidden": ("/private/RW-2026-0203 salaries.txt", "RW-2026-0203 salaries", 0.2),
    }
    for doc_id, (uri, text, similarity) in documents.items():
        adapter.upsert_document(
            document_id=doc_id, source_uri=uri, aggregated_text=text, doc_metadata={},
            chunks=[(0, text, _vector(similarity), {})],
        )
    adapter.rebuild_fts_index()
    return adapter


ACCESS = {"excluded_document_ids": ["hidden"]}


def _search(adapter, query, **kwargs):
    rows = adapter.search_parent_child(query, _vector(1.0), filters=ACCESS, **kwargs)
    return [row["document_id"] for row in rows]


def test_exact_reference_comes_first(adapter):
    assert _search(adapter, "RW-2026-0203")[:2] == ["in-name", "in-text"]


def test_exact_reference_among_other_words(adapter):
    assert _search(adapter, "letter about RW-2026-0203")[:2] == ["in-name", "in-text"]


def test_two_references_need_both(adapter):
    first = _search(adapter, "RW-2026-0203 RW-2026-0204")
    assert "hidden" not in first and first[0] != "in-name"


def test_hidden_documents_are_not_found_by_reference(adapter):
    assert "hidden" not in _search(adapter, "RW-2026-0203", parent_limit=10)


def test_an_index_without_word_positions_does_not_break_the_search(adapter):
    adapter.db.open_table("parent_documents").create_fts_index(
        "aggregated_text", replace=True, with_position=False
    )
    assert _search(adapter, "RW-2026-0203")[0] == "in-name"


def test_spill_ratio_does_not_drop_the_other_results(adapter):
    assert set(_search(adapter, "RW-2026-0203", parent_limit=10, child_parent_spill_ratio=0.0)) \
        == {"in-name", "in-text", "near-1", "near-2"}


def test_a_reference_that_many_documents_have_does_not_decide_the_order(adapter):
    for i in range(3):
        adapter.upsert_document(
            document_id=f"many-{i}", source_uri=f"/docs/{i}.txt", doc_metadata={},
            aggregated_text="form RW-2026-0203", chunks=[(0, "form RW-2026-0203", _vector(0.0), {})],
        )
    adapter.rebuild_fts_index()
    assert _search(adapter, "pages of notes RW-2026-0203")[0] == "near-1"
    assert _search(adapter, "RW-2026-0203")[0] == "in-name"


def test_a_longer_reference_in_the_text_is_not_an_exact_match(adapter):
    adapter.upsert_document(
        document_id="longer", source_uri="/docs/a.txt", doc_metadata={},
        aggregated_text="RW-2026-0203-4", chunks=[(0, "RW-2026-0203-4", _vector(0.95), {})],
    )
    adapter.rebuild_fts_index()
    assert _search(adapter, "RW-2026-0203")[:2] == ["in-name", "in-text"]


def test_min_score_is_applied_before_the_results_are_cut(adapter):
    query = "minutes of what we discussed at length"
    assert _search(adapter, query, child_limit=1, child_parent_spill_ratio=0.0) == ["in-text"]
    assert _search(
        adapter, query, child_limit=1, child_parent_spill_ratio=0.0, min_score=0.85
    ) == ["near-1"]


# ---------------------------------------------------------------------------
# Through the search endpoint, as the desktop app uses it
# ---------------------------------------------------------------------------


@pytest.fixture
def search(adapter, monkeypatch):
    from api_models import SearchRequest
    from retriever_v2 import DocumentRetriever
    from routers import search_api

    retriever = DocumentRetriever.__new__(DocumentRetriever)
    retriever.config = SimpleNamespace(
        retrieval=SimpleNamespace(top_k=5, lancedb_child_parent_spill_ratio=0.0)
    )
    retriever.embedding_service = SimpleNamespace(encode=lambda _query: _vector(1.0))
    monkeypatch.setattr(retriever, "_should_use_lancedb", lambda source=None: True)
    monkeypatch.setattr("services.get_lancedb_adapter", lambda: adapter)
    monkeypatch.setattr(search_api, "get_retriever", lambda: retriever)
    monkeypatch.setattr(search_api, "_apply_access_filters", lambda *_args: ACCESS)

    async def run(query, **kwargs):
        response = await search_api.search_documents(
            SearchRequest(query=query, top_k=10, group_by_document=True, **kwargs), key_record=None
        )
        return [row.document_id for row in response.results]

    return run


async def test_grouping_by_file_keeps_the_exact_reference_first(search):
    assert (await search("RW-2026-0203"))[:2] == ["in-name", "in-text"]


async def test_a_document_hidden_during_the_search_is_left_out(search, monkeypatch):
    monkeypatch.setattr(
        "document_visibility.visible_document_ids", lambda ids, _key: ids - {"near-1"}
    )
    assert "near-1" not in await search("letter")


async def test_min_score_hides_weaker_results(search):
    assert set(await search("letter")) == {"near-1", "near-2", "in-name", "in-text"}
    assert set(await search("letter", min_score=0.0)) == {"near-1", "near-2", "in-name", "in-text"}
    assert await search("letter", min_score=0.85) == ["near-1"]
    assert await search("letter", min_score=0.95) == []


async def test_min_score_keeps_the_exact_reference(search):
    assert await search("RW-2026-0203", min_score=0.85) == ["in-name", "in-text", "near-1"]


def test_shows_the_passage_with_the_number(tmp_path):
    """In a long price list, the other rows are closer in meaning."""
    adapter = BackendLanceDBAdapter(str(tmp_path / "prices"), embedding_dimension=4)
    rows = [(f"HX-{4000 + i}-B gasket", 0.9) for i in range(20)] + [("ZK-77/409-R impeller", 0.1)]
    adapter.upsert_document(
        document_id="prices", source_uri="/docs/prices.pdf", doc_metadata={},
        aggregated_text="\n".join(text for text, _ in rows),
        chunks=[(i, text, _vector(similarity), {}) for i, (text, similarity) in enumerate(rows)],
    )
    adapter.rebuild_fts_index()

    found = adapter.search_parent_child("ZK-77/409-R", _vector(1.0))

    assert found[0]["text_content"] == "ZK-77/409-R impeller"
    assert [row["has_reference"] for row in found] == [True, False, False]
