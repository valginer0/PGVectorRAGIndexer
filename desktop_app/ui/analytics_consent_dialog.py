"""
First-run opt-in dialog for anonymous usage analytics.

Shown once when analytics_consent_shown is not yet set in config.
The user's choice is persisted and can be changed any time in Settings.
"""

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
)
from PySide6.QtCore import Qt
import qtawesome as qta

from .styles.theme import Theme


class AnalyticsConsentDialog(QDialog):
    """One-time opt-in dialog for usage analytics."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Usage Log")
        self.setMinimumWidth(460)
        self.setModal(True)
        self._accepted = False
        self._build_ui()

    @property
    def user_accepted(self) -> bool:
        return self._accepted

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(16)
        layout.setContentsMargins(24, 20, 24, 20)

        # Icon + title
        title = QLabel("Keep a usage log?")
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        layout.addWidget(title)

        # Explanation
        explanation = QLabel(
            "RagVault can record how the app is used, such as "
            "'search completed'. The record stays on this computer and on "
            "the RagVault server you connect to. Nothing is sent to us or "
            "to anyone else.\n\n"
            "It never contains document content, file names or search "
            "queries.\n\n"
            "The log is off unless you turn it on here. You can read it or "
            "change your choice at any time in Settings."
        )
        explanation.setWordWrap(True)
        explanation.setStyleSheet(f"color: {Theme.TEXT_SECONDARY}; line-height: 1.5;")
        layout.addWidget(explanation)

        # What we collect summary
        summary = QLabel(
            "<b>What is recorded:</b><br>"
            "- Event types (app started, search completed, upload completed)<br>"
            "- Result counts and durations (no content)<br>"
            "- OS version and app version<br>"
            "- Anonymous install ID (random, not tied to you)"
        )
        summary.setWordWrap(True)
        summary.setStyleSheet(
            f"background-color: {Theme.SURFACE}; padding: 12px; "
            f"border-radius: 6px; color: {Theme.TEXT_SECONDARY};"
        )
        layout.addWidget(summary)

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        no_btn = QPushButton("Keep It Off")
        no_btn.setMinimumHeight(36)
        no_btn.clicked.connect(self._on_decline)
        btn_layout.addWidget(no_btn)

        btn_layout.addStretch()

        yes_btn = QPushButton("Turn It On")
        yes_btn.setMinimumHeight(36)
        yes_btn.setProperty("class", "primary")
        yes_btn.setIcon(qta.icon("fa5s.chart-bar", color="white"))
        yes_btn.clicked.connect(self._on_accept)
        btn_layout.addWidget(yes_btn)

        layout.addLayout(btn_layout)

    def _on_accept(self):
        self._accepted = True
        self.accept()

    def _on_decline(self):
        self._accepted = False
        self.reject()
