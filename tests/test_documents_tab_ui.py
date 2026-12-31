import pytest

# Mark all tests in this file as slow and ui
pytestmark = [pytest.mark.slow, pytest.mark.ui]

import sys
if sys.platform == "darwin":
    pytest.skip("Skipping UI tests on macOS", allow_module_level=True)

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from desktop_app.ui.documents_tab import DocumentsTab


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def _paginated_payload(items, *, total=None, limit=100, offset=0, sort_by="indexed_at", sort_dir="desc"):
    calculated_total = total if total is not None else len(items)
    return {
        "items": items,
        "total": calculated_total,
        "limit": limit,
        "offset": offset,
        "sort": {"by": sort_by, "direction": sort_dir},
    }


def test_documents_tab_displays_document_type(qapp, monkeypatch):
    class FakeApi:
        def is_api_available(self):
            return True

        def list_documents(self, **_kwargs):
            return _paginated_payload([
                {
                    "document_id": "doc-1",
                    "source_uri": "C:/tmp/doc-1.txt",
                    "chunk_count": 3,
                    "indexed_at": "2025-01-01T12:00:00Z",
                    "last_updated": "2025-01-01T12:00:00Z",
                    "metadata": {"type": "resume"},
                }
            ])

    monkeypatch.setattr(DocumentsTab, "load_documents", lambda self: None)
    api = FakeApi()
    tab = DocumentsTab(api_client=api)

    response = api.list_documents()
    tab.documents_loaded(True, response)

    assert tab.documents_table.rowCount() == 1
    assert tab.documents_table.item(0, 1).text() == "resume"


def test_documents_tab_updates_status_with_pagination(qapp, monkeypatch):
    class FakeApi:
        def is_api_available(self):
            return True

        def list_documents(self, **_kwargs):
            return _paginated_payload(
                [
                    {
                        "document_id": "doc-3",
                        "source_uri": "C:/tmp/doc-3.txt",
                        "chunk_count": 1,
                        "indexed_at": "2025-01-03T12:00:00Z",
                        "last_updated": "2025-01-03T12:00:00Z",
                        "metadata": {"type": "report"},
                    },
                    {
                        "document_id": "doc-4",
                        "source_uri": "C:/tmp/doc-4.txt",
                        "chunk_count": 2,
                        "indexed_at": "2025-01-04T12:00:00Z",
                        "last_updated": "2025-01-04T12:00:00Z",
                        "metadata": {"type": "memo"},
                    },
                ],
                total=5,
                limit=2,
                offset=2,
            )

    monkeypatch.setattr(DocumentsTab, "load_documents", lambda self: None)
    api = FakeApi()
    tab = DocumentsTab(api_client=api)

    response = api.list_documents()
    tab.current_offset = response["offset"]
    tab._pending_offset = response["offset"]
    tab.documents_loaded(True, response)

    assert tab.documents_table.rowCount() == 2
    assert tab.status_label.text() == "Showing 3-4 of 5 documents (Page 2 of 3)"


def test_change_page_requests_next_when_total_missing(qapp, monkeypatch):
    class FakeApi:
        def is_api_available(self):
            return True

        def list_documents(self, **_kwargs):
            return []

    # Prevent auto-loading during widget construction
    monkeypatch.setattr(DocumentsTab, "load_documents", lambda self, reset_offset=False: None)

    api = FakeApi()
    tab = DocumentsTab(api_client=api)

    # Simulate a full page response without total metadata
    page_size = tab.page_size
    items = [
        {
            "document_id": f"doc-{i}",
            "source_uri": f"C:/tmp/doc-{i}.txt",
            "chunk_count": 1,
            "indexed_at": "2025-10-01T12:00:00Z",
        }
        for i in range(page_size)
    ]

    tab._pending_offset = tab.current_offset
    tab.documents_loaded(True, items)

    load_calls = []

    def capture_load(self, *, reset_offset=False):
        load_calls.append({
            "offset": self.current_offset,
            "limit": self.page_size,
            "reset": reset_offset,
        })

    monkeypatch.setattr(DocumentsTab, "load_documents", capture_load)

    tab.change_page(1)

    assert load_calls, "Expected next-page navigation to trigger a reload"
    assert load_calls[-1]["offset"] == page_size
    assert tab.current_offset == page_size


def test_status_label_uses_requested_offset_when_payload_resets(qapp, monkeypatch):
    class FakeApi:
        def is_api_available(self):
            return True

        def list_documents(self, **_kwargs):
            return []

    monkeypatch.setattr(DocumentsTab, "load_documents", lambda self, reset_offset=False: None)

    api = FakeApi()
    tab = DocumentsTab(api_client=api)

    # Simulate a request for the second page where backend responds with offset=0
    tab.page_size = 25
    tab.current_offset = 25
    tab._pending_offset = 25

    payload = {
        "items": [
            {
                "document_id": f"doc-{i}",
                "source_uri": f"C:/tmp/doc-{i}.txt",
                "chunk_count": 1,
                "indexed_at": "2025-10-01T12:00:00Z",
            }
            for i in range(25)
        ],
        "total": 100,
        "limit": 25,
        "offset": 0,  # Backend incorrectly echoes zero
        "sort": {"by": "indexed_at", "direction": "desc"},
    }

    tab._pending_offset = tab.current_offset
    tab.documents_loaded(True, payload)

    assert tab.current_offset == 25
    assert tab.status_label.text().startswith("Showing 26-50")


def test_resorting_replaces_entire_rows(qapp, monkeypatch):
    class FakeApi:
        def is_api_available(self):
            return True

        def list_documents(self, **_kwargs):
            return []

    monkeypatch.setattr(DocumentsTab, "load_documents", lambda self, reset_offset=False: None)

    tab = DocumentsTab(api_client=FakeApi())

    first_payload = _paginated_payload(
        [
            {
                "document_id": "doc-alpha",
                "source_uri": "C:/tmp/alpha.txt",
                "chunk_count": 1,
                "indexed_at": "2025-10-01T12:00:00Z",
                "last_updated": "2025-10-01T12:00:00Z",
                "metadata": {"type": "alpha"},
            },
            {
                "document_id": "doc-bravo",
                "source_uri": "C:/tmp/bravo.txt",
                "chunk_count": 2,
                "indexed_at": "2025-10-02T12:00:00Z",
                "last_updated": "2025-10-02T12:00:00Z",
                "metadata": {"type": "bravo"},
            },
        ],
        total=2,
        limit=2,
        offset=0,
    )

    tab._pending_offset = tab.current_offset
    tab.documents_loaded(True, first_payload)

    initial_rows = {
        tab.documents_table.item(row, 0).text(): tab.documents_table.item(row, 1).text()
        for row in range(tab.documents_table.rowCount())
    }
    assert initial_rows == {
        "C:/tmp/alpha.txt": "alpha",
        "C:/tmp/bravo.txt": "bravo",
    }

    sorted_payload = _paginated_payload(
        list(reversed(first_payload["items"])),
        total=2,
        limit=2,
        offset=0,
    )

    tab._pending_offset = tab.current_offset
    tab.documents_loaded(True, sorted_payload)

    reloaded_rows = {
        tab.documents_table.item(row, 0).text(): tab.documents_table.item(row, 1).text()
        for row in range(tab.documents_table.rowCount())
    }
    assert reloaded_rows == {
        "C:/tmp/alpha.txt": "alpha",
        "C:/tmp/bravo.txt": "bravo",
    }


def test_tree_marks_private_files(qapp):
    from unittest.mock import MagicMock
    from desktop_app.ui.document_tree_model import COL_NAME, COL_TYPE, DocumentTreeModel

    model = DocumentTreeModel(MagicMock())
    model._on_children_loaded(True, {"children": [
        {"name": "a.txt", "path": "a.txt", "type": "file", "private": True},
        {"name": "b.txt", "path": "b.txt", "type": "file", "private": False},
        {"name": "c.txt", "path": "c.txt", "type": "file"},  # an older server
    ]}, model._root)

    def cell(row, column, role=Qt.DisplayRole):
        return model.data(model.index(row, column), role)

    assert [cell(row, COL_TYPE) for row in range(3)] == ["File (private)", "File", "File"]
    assert "Private" in cell(0, COL_NAME, Qt.ToolTipRole)
    assert cell(1, COL_NAME, Qt.ToolTipRole) == "b.txt"
    icons = [cell(row, COL_NAME, Qt.DecorationRole).cacheKey() for row in range(3)]
    assert icons[0] != icons[1] == icons[2]


def test_tree_can_start_loading_while_the_tab_is_built(qapp, monkeypatch):
    """On macOS, attaching the model starts a load at once, before the constructor ends."""
    from PySide6.QtWidgets import QTreeView

    seen = []
    set_model = QTreeView.setModel

    def set_model_and_load(self, model):
        set_model(self, model)
        model.loading.emit("")

    handler = DocumentsTab._on_tree_loading
    monkeypatch.setattr(QTreeView, "setModel", set_model_and_load)
    monkeypatch.setattr(
        DocumentsTab, "_on_tree_loading",
        lambda self, path: (handler(self, path), seen.append(self.status_label.text())),
    )

    class FakeApi:
        def is_api_available(self):
            return False

    DocumentsTab(api_client=FakeApi())
    assert "Loading tree..." in seen
