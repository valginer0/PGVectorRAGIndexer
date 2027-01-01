"""
Upload tab for selecting and uploading documents with full path preservation.
"""

import logging
import time
from collections import Counter
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
    QLabel, QFileDialog, QCheckBox, QTextEdit,
    QProgressBar, QMessageBox, QGroupBox, QLineEdit, QComboBox,
    QScrollArea
)
import qtawesome as qta
from PySide6.QtCore import Qt, QThread, Signal, QSize
from PySide6.QtWidgets import QSizePolicy
from .workers import UploadWorker
from .shared import populate_document_type_combo
from .upload_results_dialog import UploadResultsDialog
from .encrypted_pdfs_dialog import EncryptedPDFsDialog
from .folder_index_dialog import FolderIndexDialog

# ... imports ...

class UploadTab(QWidget):
    """Tab for uploading documents."""
    SUPPORTED_EXTENSIONS = {
        '.txt', '.md', '.markdown', '.pdf', '.doc', '.docx', '.pptx', '.html',
        '.xlsx', '.csv', '.yaml', '.yml',
        '.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp'  # OCR-enabled image formats
    }

    def __init__(self, api_client, parent=None):
        super().__init__(parent)
        self.api_client = api_client
        self.selected_files: list[Path] = []  # Changed to list for multi-file support
        self.upload_worker: Optional[UploadWorker] = None
        self.current_upload_index = 0
        self.upload_started_at: Optional[float] = None
        self.success_count = 0
        self.failure_count = 0
        self.warning_count = 0
        self.failed_uploads: list[dict] = []
        self.encrypted_pdfs: list[str] = []  # Track encrypted PDFs for display
        
        self.setup_ui()
    
    def setup_ui(self):
        """Setup the user interface."""
        # Simple direct layout - no scroll area needed since window min height is sufficient
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(15, 15, 15, 15)
        
        # Title
        title = QLabel("Upload Documents")
        title.setProperty("class", "header")
        layout.addWidget(title)
        
        # Instructions (simple text, no wrapper)
        info_text = QLabel(
            "<b>How It Works:</b> Select Files/Folder → Upload to index with full paths preserved.<br>"
            "<span style='color: #6b7280;'>Formats: TXT, MD, PDF, DOC, DOCX, PPTX, HTML, PNG, JPG, TIFF (OCR)</span>"
        )
        info_text.setWordWrap(True)
        info_text.setStyleSheet("color: #9ca3af; padding: 8px; margin-bottom: 5px;")
        layout.addWidget(info_text)
        
        # File selection — folder-first layout (#5 Upload Streamlining)
        file_group = QGroupBox("Select Documents")
        file_layout = QVBoxLayout(file_group)
        
        # Primary action: Index Folder (prominent)
        self.select_folder_btn = QPushButton("  Index Folder")
        self.select_folder_btn.setIcon(qta.icon('fa5s.folder-open', color='white'))
        self.select_folder_btn.clicked.connect(self.select_folder)
        self.select_folder_btn.setMinimumHeight(48)
        self.select_folder_btn.setProperty("class", "primary")
        file_layout.addWidget(self.select_folder_btn)
        
        # Secondary action: Select Files (smaller, subdued)
        self.select_files_btn = QPushButton("Select Individual Files")
        self.select_files_btn.setIcon(qta.icon('fa5s.file-alt', color='#9ca3af'))
        self.select_files_btn.clicked.connect(self.select_files)
        self.select_files_btn.setMinimumHeight(32)
        self.select_files_btn.setStyleSheet("font-size: 12px; color: #9ca3af;")
        file_layout.addWidget(self.select_files_btn)
        
        self.file_path_label = QLabel("No files selected")
        self.file_path_label.setStyleSheet("color: #9ca3af; padding: 10px; background: #1f2937; border-radius: 5px; border: 1px dashed #374151;")
        self.file_path_label.setWordWrap(True)
        self.file_path_label.setAlignment(Qt.AlignCenter)
        self.file_path_label.setMinimumHeight(40)  # Ensure visibility
        file_layout.addWidget(self.file_path_label)
        
        # Last Indexed timestamp (#5)
        self.last_indexed_label = QLabel("")
        self.last_indexed_label.setStyleSheet("color: #6b7280; font-size: 11px; padding: 2px 10px;")
        self.last_indexed_label.setVisible(False)
        file_layout.addWidget(self.last_indexed_label)
        
        layout.addWidget(file_group)
        
        # Options
        options_group = QGroupBox("Options")
        options_layout = QVBoxLayout(options_group)
        
        # Document Type
        type_layout = QHBoxLayout()
        type_label = QLabel("Document Type:")
        type_label.setMinimumWidth(100)
        type_layout.addWidget(type_label)
        
        self.document_type_combo = QComboBox()
        self.document_type_combo.setEditable(True)
        self.document_type_combo.setToolTip("Arbitrary tag (e.g. 'Invoice', 'Memo'). Leave empty to ignore.")
        self.document_type_combo.setPlaceholderText("Type or select tag (optional)")
        self.document_type_combo.setMinimumHeight(35)  # Ensure visibility
        type_layout.addWidget(self.document_type_combo, 1)  # Stretch factor 1 to expand
        
        refresh_types_btn = QPushButton()
        refresh_types_btn.setIcon(qta.icon('fa5s.sync-alt', color='#9ca3af'))
        refresh_types_btn.clicked.connect(self.load_document_types)
        refresh_types_btn.setToolTip("Refresh available document types")
        refresh_types_btn.setFixedSize(30, 30)
        type_layout.addWidget(refresh_types_btn)
        
        # Load initial types - DEFERRED to MainWindow
        # self.load_document_types()
        
        options_layout.addLayout(type_layout)
        
        # OCR Mode
        ocr_layout = QHBoxLayout()
        ocr_label = QLabel("OCR Mode:")
        ocr_label.setMinimumWidth(100)
        ocr_layout.addWidget(ocr_label)
        
        self.ocr_mode_combo = QComboBox()
        self.ocr_mode_combo.addItem("Auto (smart fallback)", "auto")
        self.ocr_mode_combo.addItem("Skip (fast, no OCR)", "skip")
        self.ocr_mode_combo.addItem("Only OCR (scanned docs)", "only")
        self.ocr_mode_combo.setToolTip(
            "Auto: Use OCR only when native text extraction fails\n"
            "Skip: Never use OCR (fastest, skips scanned docs)\n"
            "Only: Only process files that require OCR"
        )
        self.ocr_mode_combo.setMinimumHeight(35)  # Prevent crushing at min window height
        ocr_layout.addWidget(self.ocr_mode_combo, 1)  # Stretch factor 1 to expand
        ocr_layout.addSpacing(30)  # Match the refresh button width
        
        options_layout.addLayout(ocr_layout)
        
        # Force Reindex checkbox
        self.force_reindex_checkbox = QCheckBox("Force Reindex (reprocess existing documents)")
        self.force_reindex_checkbox.setToolTip(
            "When checked, documents will be reprocessed even if already indexed.\n"
            "Useful after changing chunking settings or to refresh embeddings."
        )
        options_layout.addWidget(self.force_reindex_checkbox)
        
        layout.addWidget(options_group)
        
        # Upload button
        self.upload_btn = QPushButton("Upload and Index")
        self.upload_btn.setIcon(qta.icon('fa5s.cloud-upload-alt', color='white'))
        self.upload_btn.clicked.connect(self.upload_file)
        self.upload_btn.setEnabled(False)
        self.upload_btn.setMinimumHeight(50)
        self.upload_btn.setProperty("class", "primary")
        layout.addWidget(self.upload_btn)
        
        # Cancel button (shown during upload)
        self.cancel_btn = QPushButton("Cancel Upload")
        self.cancel_btn.setIcon(qta.icon('fa5s.stop-circle', color='white'))
        self.cancel_btn.clicked.connect(self.cancel_upload)
        self.cancel_btn.setMinimumHeight(40)
        self.cancel_btn.setProperty("class", "danger")
        self.cancel_btn.setVisible(False)
        layout.addWidget(self.cancel_btn)
        
        # Progress
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        layout.addWidget(self.progress_bar)

        # Stats Label
        self.stats_label = QLabel("")
        self.stats_label.setAlignment(Qt.AlignCenter)
        self.stats_label.setStyleSheet("font-weight: bold; margin-top: 5px;")
        self.stats_label.setVisible(False)
        layout.addWidget(self.stats_label)
        
        # View Errors Button
        self.view_errors_btn = QPushButton("View Failures")
        self.view_errors_btn.setIcon(qta.icon('fa5s.exclamation-triangle', color='white'))
        self.view_errors_btn.setProperty("class", "danger")
        self.view_errors_btn.clicked.connect(self.show_errors_dialog)
        self.view_errors_btn.setVisible(False)
        layout.addWidget(self.view_errors_btn)
        
        # Status log
        log_group = QGroupBox("Upload Log")
        log_layout = QVBoxLayout(log_group)
        
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(80)   # ~3-4 lines visible
        self.log_text.setMaximumHeight(100)  # Cap height to leave room for button
        log_layout.addWidget(self.log_text)
        
        layout.addWidget(log_group)
        
        # Encrypted PDFs button (visible when encrypted PDFs are detected)
        self.view_encrypted_btn = QPushButton("🔒 Encrypted PDFs (0)")
        self.view_encrypted_btn.setIcon(qta.icon('fa5s.lock', color='#f59e0b'))
        self.view_encrypted_btn.clicked.connect(self.show_encrypted_dialog)
        self.view_encrypted_btn.setVisible(False)
        self.view_encrypted_btn.setMinimumHeight(40)
        layout.addWidget(self.view_encrypted_btn)
    
    def select_files(self):
        """Open file dialog to select multiple files."""
        documents_filter = self._build_documents_filter()
        from .shared import pick_open_files
        file_paths = pick_open_files(
            self,
            "Select Documents to Upload",
            f"{documents_filter};;All Files (*)"
        )

        if file_paths:
            # Filter out Office temp files (~$*)
            filtered_paths = [
                Path(fp) for fp in file_paths 
                if not Path(fp).name.startswith('~$')
            ]
            
            skipped = len(file_paths) - len(filtered_paths)
            if skipped > 0:
                self.log(f"⚠️ Skipped {skipped} Office temp file(s) (~$*)")
            
            if not filtered_paths:
                self.log("No valid files selected (all were temp files)")
                return
                
            self.selected_files = filtered_paths
            count = len(self.selected_files)
            # Display the FULL paths
            if count == 1:
                self.file_path_label.setText(f"✓ Selected: {str(filtered_paths[0])}")
            else:
                preview = "\n".join(str(p) for p in filtered_paths[:5])
                if count > 5:
                    preview += f"\n... and {count - 5} more files"
                self.file_path_label.setText(f"✓ Selected {count} files:\n{preview}")
            self.file_path_label.setStyleSheet("color: #10b981; padding: 10px; background: #1f2937; border-radius: 5px; border: 1px solid #10b981; font-weight: bold;")
            self.upload_btn.setEnabled(True)
            self.log(f"{count} file(s) selected")
            self.stats_label.setVisible(False)
            self.view_errors_btn.setVisible(False)
    
    def select_folder(self):
        """Open folder dialog to select a directory and index all supported files."""
        from .shared import pick_directory

        folder_path = pick_directory(self, "Select Folder to Index (Recursive)")
        if not folder_path:
            return
        folder = Path(folder_path)
        found_files = self._find_supported_files(folder)

        if not found_files:
            QMessageBox.warning(
                self,
                "No Files Found",
                f"No supported files found in:\n{folder_path}\n\nSupported: TXT, MD, YAML, PDF, DOC, DOCX, PPTX, XLSX, CSV, HTML and images"
            )
            return
        
        # Show folder indexing dialog with exclusion patterns support
        dialog = FolderIndexDialog(folder, found_files, self.SUPPORTED_EXTENSIONS, self)
        
        if dialog.exec():
            # Get filtered files (with exclusions applied)
            filtered_files = dialog.get_filtered_files()
            count = len(filtered_files)
            
            if count == 0:
                QMessageBox.warning(
                    self,
                    "No Files",
                    "All files were excluded by the exclusion patterns."
                )
                return
            
            self.selected_files = filtered_files
            self.file_path_label.setText(f"✓ Selected {count} files from folder:\n{folder_path}")
            self.file_path_label.setStyleSheet("color: #10b981; padding: 10px; background: #1f2937; border-radius: 5px; border: 1px solid #10b981; font-weight: bold;")
            self.upload_btn.setEnabled(True)
            self.log(f"Folder selected: {count} files found in {folder_path}")
            self._log_left_out_files(folder)
            self.stats_label.setVisible(False)
            self.view_errors_btn.setVisible(False)
            self._update_last_indexed(folder_path)
    
    def upload_file(self):
        """Upload the selected files."""
        if not self.selected_files:
            QMessageBox.warning(self, "No Files", "Please select file(s) first.")
            return
        
        health = self.api_client.get_health()
        if health.get("status") == "initializing":
            QMessageBox.information(
                self,
                "Backend Initializing",
                "The backend is currently loading AI models and migrations.\n\n"
                "Please wait a few moments for the status bar to show 'Ready' before uploading."
            )
            return
            
        if health.get("status") == "unreachable":
            QMessageBox.critical(
                self,
                "API Not Available",
                "The API is not reachable. Please make sure Docker containers are running."
            )
            return
        
        # Disable buttons during upload
        self.select_files_btn.setEnabled(False)
        self.select_folder_btn.setEnabled(False)
        self.upload_btn.setVisible(False)  # Hide upload button
        self.cancel_btn.setVisible(True)   # Show cancel button
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, len(self.selected_files))
        self.progress_bar.setValue(0)
        self.upload_started_at = time.perf_counter()
        
        # Reset stats
        self.success_count = 0
        self.failure_count = 0
        self.warning_count = 0
        self.failed_uploads = []
        self.stats_label.setText("Starting upload...")
        self.stats_label.setStyleSheet("color: #6366f1; font-weight: bold;")
        self.stats_label.setVisible(True)
        self.view_errors_btn.setVisible(False)
        
        # Prepare files data
        files_data = []
        document_type = self.document_type_combo.currentText().strip() or None
        ocr_mode = self.ocr_mode_combo.currentData()  # Get 'auto', 'skip', or 'only'
        force_reindex = self.force_reindex_checkbox.isChecked()
        
        for file_path in self.selected_files:
            files_data.append({
                'path': file_path,
                'full_path': str(file_path.resolve()),
                'force_reindex': force_reindex,
                'document_type': document_type,
                'ocr_mode': ocr_mode
            })
            
        self.log(f"Starting upload of {len(files_data)} files...")
        
        # Start upload worker
        self.upload_worker = UploadWorker(self.api_client, files_data)
        self.upload_worker.progress.connect(self.log)
        self.upload_worker.file_finished.connect(self.on_file_finished)
        self.upload_worker.all_finished.connect(self.on_all_finished)
        self.upload_worker.start()
    
    def on_file_finished(self, index: int, success: bool, message: str):
        """Handle single file upload completion."""
        self.progress_bar.setValue(index + 1)
        
        if success:
            self.success_count += 1
            if message.startswith("[WARNING]"):
                name = Path(self.selected_files[index]).name
                self.warning_count += 1
                self.log(f"⚠️ {name}: {message[len('[WARNING]'):]}")
            else:
                self.log(f"✓ File {index + 1} uploaded successfully")
        else:
            self.failure_count += 1
            
            # Check for encrypted PDF error (prefixed by worker)
            encrypted_file_path = None
            if message.startswith("[ENCRYPTED_PDF]"):
                # Extract: [ENCRYPTED_PDF]path|original_message
                parts = message[len("[ENCRYPTED_PDF]"):].split("|", 1)
                if len(parts) == 2:
                    encrypted_file_path = parts[0]
                    message = parts[1]  # Use original message for display
            
            # Enhance error message
            enhanced_msg = message
            if encrypted_file_path:
                enhanced_msg = "🔒 Password-protected PDF (cannot be indexed)"
                self.add_encrypted_pdf(encrypted_file_path)
            elif "timed out" in message.lower():
                enhanced_msg += "\n   ➜ Hint: File might be too large or server is busy."
            elif "413" in message:
                enhanced_msg += "\n   ➜ Hint: File exceeds server size limit."
            elif "400" in message:
                enhanced_msg += "\n   ➜ Hint: File might be empty or corrupted."
            elif "connection" in message.lower():
                enhanced_msg += "\n   ➜ Hint: Check your network or Docker status."
                
            self.log(f"✗ File {index + 1} failed: {enhanced_msg[:100]}...")
            
            # Store failure details with full path
            file_path = str(self.selected_files[index])
            self.failed_uploads.append({
                "file": file_path,
                "error": enhanced_msg
            })
        
        # Update stats label
        self.stats_label.setText(f"Success: {self.success_count} | Failed: {self.failure_count}{self._warning_note()}")
        if self.failure_count > 0:
            self.stats_label.setStyleSheet("color: #ef4444; font-weight: bold;") # Red if any failures
            self.view_errors_btn.setVisible(True)
        else:
            self.stats_label.setStyleSheet("color: #10b981; font-weight: bold;") # Green if all good
            
    def on_all_finished(self, ):
        """Handle completion of all uploads."""
        self.progress_bar.setVisible(False)
        self.select_files_btn.setEnabled(True)
        self.select_folder_btn.setEnabled(True)
        self.upload_btn.setEnabled(True)
        
        total = len(self.selected_files)
        
        # Check if was cancelled
        was_cancelled = self.upload_worker and self.upload_worker.is_cancelled
        
        self.log(f"\n{'='*50}")
        if was_cancelled:
            self.log(f"⚠️ Upload CANCELLED (processed {self.success_count} of {total} files)")
        else:
            self.log(f"✓ All uploads completed! (Success: {self.success_count}, Failed: {self.failure_count}{self._warning_note()})")
        if self.upload_started_at is not None:
            elapsed = time.perf_counter() - self.upload_started_at
            self.log(f"Total time: {self._format_elapsed(elapsed)}")
            self.upload_started_at = None
        self.log(f"{'='*50}")
        
        # Restore buttons
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(True)
        self.cancel_btn.setText("Cancel Upload")
        self.upload_btn.setVisible(True)
        
        # Clear selection
        self.selected_files = []
        self.file_path_label.setText("No files selected")
        self.file_path_label.setStyleSheet("color: #9ca3af; padding: 10px; background: #1f2937; border-radius: 5px; border: 1px dashed #374151;")
        self.upload_btn.setEnabled(False)
        
        # Cleanup worker
        if self.upload_worker:
            self.upload_worker.deleteLater()
            self.upload_worker = None
            
    def show_errors_dialog(self):
        """Show a resizable dialog with details of failed uploads."""
        if not self.failed_uploads:
            return
        
        # Use the new resizable dialog with table and filters
        dialog = UploadResultsDialog(self.failed_uploads, self)
        dialog.exec()
    
    def log(self, message: str):
        """Add a message to the log."""
        self.log_text.append(message)
        # Auto-scroll to bottom
        self.log_text.verticalScrollBar().setValue(
            self.log_text.verticalScrollBar().maximum()
        )

    def _update_last_indexed(self, folder_path: str) -> None:
        """Query the API for the last indexed timestamp of a folder and display it."""
        try:
            if not self.api_client or not self.api_client.is_api_available():
                self.last_indexed_label.setVisible(False)
                return
            result = self.api_client.search_document_tree(query=folder_path, limit=1)
            results = result.get("results", [])
            if results:
                ts = results[0].get("indexed_at") or results[0].get("updated_at", "")
                if ts:
                    # Format the timestamp for display
                    display_ts = ts.replace("T", " ").split(".")[0] if "T" in ts else ts
                    self.last_indexed_label.setText(f"Last indexed: {display_ts}")
                    self.last_indexed_label.setVisible(True)
                    return
            self.last_indexed_label.setText("Not previously indexed")
            self.last_indexed_label.setVisible(True)
        except Exception:
            self.last_indexed_label.setVisible(False)

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        total_seconds = int(seconds)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, secs = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d} ({seconds:.2f}s)"

    @classmethod
    def _build_documents_filter(cls) -> str:
        patterns = " ".join(sorted(f"*{ext}" for ext in cls.SUPPORTED_EXTENSIONS))
        return f"Documents ({patterns})"

    @classmethod
    def _find_supported_files(cls, folder: Path) -> list[Path]:
        files: list[Path] = []
        for path in folder.rglob('*'):
            if path.is_file() and path.suffix.lower() in cls.SUPPORTED_EXTENSIONS:
                if not path.name.startswith('~$'):
                    files.append(path)
        return files

    def _warning_note(self) -> str:
        if not self.warning_count:
            return ""
        return f" | Without all their text: {self.warning_count} (see the log)"

    def _log_left_out_files(self, folder: Path) -> None:
        """Say which files in the folder can't be indexed, so none is missed unnoticed."""
        left_out = Counter(
            path.suffix.lower() or "no extension"
            for path in folder.rglob('*')
            if path.is_file()
            and path.suffix.lower() not in self.SUPPORTED_EXTENSIONS
            and not path.name.startswith(('~$', '.'))
        )
        if left_out:
            types = ", ".join(f"{ext} ({count})" for ext, count in left_out.most_common(8))
            if len(left_out) > 8:
                types += " and others"
            self.log(f"⚠️ {sum(left_out.values())} file(s) of types that can't be indexed are left out: {types}")

    def load_document_types(self) -> None:
        """Populate the document type combo from the API."""
        if not hasattr(self, "document_type_combo"):
            return

        populate_document_type_combo(
            self.document_type_combo,
            self.api_client,
            logging.getLogger(__name__),
            blank_option="",
            log_context="Upload tab"
        )

    def add_encrypted_pdf(self, file_path: str):
        """Add an encrypted PDF to the tracking list."""
        if file_path not in self.encrypted_pdfs:
            self.encrypted_pdfs.append(file_path)
            
            # Update button text and show it
            count = len(self.encrypted_pdfs)
            self.view_encrypted_btn.setText(f"🔒 Encrypted PDFs ({count})")
            self.view_encrypted_btn.setVisible(True)
    
    def show_encrypted_dialog(self):
        """Show dialog with encrypted PDFs."""
        if self.encrypted_pdfs:
            dialog = EncryptedPDFsDialog(self.encrypted_pdfs, self)
            dialog.exec()
    
    def clear_encrypted_list(self):
        """Clear the encrypted PDFs list."""
        self.encrypted_pdfs.clear()
        self.view_encrypted_btn.setText("🔒 Encrypted PDFs (0)")
        self.view_encrypted_btn.setVisible(False)
        self.log("Cleared encrypted PDFs list")
    
    def cancel_upload(self):
        """Cancel the ongoing upload."""
        if self.upload_worker:
            self.upload_worker.is_cancelled = True
            self.log("⚠️ Cancelling upload... (waiting for current file to finish)")
            self.cancel_btn.setEnabled(False)
            self.cancel_btn.setText("Cancelling...")
