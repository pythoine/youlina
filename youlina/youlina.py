#!/usr/bin/env python3
"""Standalone YouTube downloader application shell for Youlina."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from threading import Event, Thread
from typing import TextIO
import faulthandler
import html
import os
import re
import sys
import tempfile
import threading
import time
import traceback

from PyQt6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QDesktopServices, QIcon, QKeySequence, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QBoxLayout,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QStatusBar,
    QSplitter,
    QStyle,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from .config_migration import migrate_legacy_config
    from .video_downloader import (
        VideoDownloadError,
        detect_video_capabilities,
        download_youtube_video_isolated,
        normalise_youtube_url,
        video_worker_process_main,
    )
else:  # Preserve direct execution of youlina/youlina.py for existing developer workflows.
    from config_migration import migrate_legacy_config
    from video_downloader import (
        VideoDownloadError,
        detect_video_capabilities,
        download_youtube_video_isolated,
        normalise_youtube_url,
        video_worker_process_main,
    )

APP_NAME = "Youlina"
APP_ID = "youlina"
APP_VERSION = "0.2.8"
ORGANISATION = "brunonlinespace"
DESKTOP_ID = "io.github.brunonlinespace.youlina"
PROJECT_URL = "https://github.com/pythoine/youlina"
PROFILE_URL = "https://github.com/brunonlinespace"
DEFAULT_DOWNLOAD_FOLDER = Path.home() / "Downloads" / APP_NAME
CONFIG_DIRECTORY = Path.home() / ".config" / ORGANISATION / APP_ID
CONFIG_FILE = CONFIG_DIRECTORY / f"{APP_ID}.conf"
LEGACY_CONFIG_DIRECTORY = Path.home() / ".config" / ORGANISATION / "youlindo"
LEGACY_CONFIG_FILE = LEGACY_CONFIG_DIRECTORY / "youlindo.conf"
PROGRAM_DIR = Path(__file__).resolve().parent
SOURCE_ROOT = PROGRAM_DIR.parent
ROOT_ENTRY = SOURCE_ROOT / "main.py"
ASSET_DIR = PROGRAM_DIR / "assets"
APP_ICON = ASSET_DIR / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png"
ABOUT_LOGO = ASSET_DIR / "branding" / f"{APP_ID}-icon-master-1024.png"
ERROR_REPORT_NAME = f"{APP_ID}-errors.txt"
EXPORTED_LOG_NAME = f"{APP_ID}-download-log.txt"
EXPORTED_ERROR_LOG_NAME = f"{APP_ID}-error-log.txt"
CRASH_DIAGNOSTIC_NAME = f"{APP_ID}-crash-diagnostic.log"
SIDEBAR_MIN_WIDTH = 320
SIDEBAR_REVIEW_MIN_WIDTH = 420
_FAULT_LOG_STREAM: TextIO | None = None


class VideoThread(QThread):
    """Own one yt-dlp download outside the GUI thread."""

    log_line = pyqtSignal(str)
    progress = pyqtSignal(dict)

    def __init__(
        self,
        url: str,
        folder: str,
        subtitles: bool,
        media_mode: str,
        format_choice: str,
        quality: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.url = url
        self.folder = folder
        self.subtitles = bool(subtitles)
        self.media_mode = media_mode
        self.format_choice = format_choice
        self.quality = quality
        self.stop_event = Event()
        self.summary: dict | None = None
        self.error_message = ""

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> None:
        try:
            summary = download_youtube_video_isolated(
                self.url,
                self.folder,
                subtitles=self.subtitles,
                media_mode=self.media_mode,
                format_choice=self.format_choice,
                quality=self.quality,
                stop_event=self.stop_event,
                on_log=self.log_line.emit,
                on_progress=self.progress.emit,
                worker_entrypoint=ROOT_ENTRY,
            )
            self.summary = summary.to_dict()
        except VideoDownloadError as exc:
            self.error_message = str(exc)
        except Exception as exc:  # defensive boundary around a third-party downloader
            self.error_message = f"Unexpected downloader failure: {exc}"


class YouTubeLinkEdit(QLineEdit):
    """URL entry that accepts direct YouTube links dragged from a browser."""

    linkDropped = pyqtSignal(str)

    @staticmethod
    def _youtube_link_from_mime(mime_data) -> str | None:
        candidates: list[str] = []
        if mime_data.hasUrls():
            candidates.extend(url.toString().strip() for url in mime_data.urls())
        if mime_data.hasText():
            text = mime_data.text().strip()
            if text:
                candidates.append(text)
                candidates.extend(
                    match.rstrip(".,;:)]}>'\"")
                    for match in re.findall(r"https?://\S+", text)
                )
        for candidate in candidates:
            try:
                return normalise_youtube_url(candidate)
            except (TypeError, ValueError):
                continue
        return None

    def dragEnterEvent(self, event) -> None:
        if self._youtube_link_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._youtube_link_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:
        url = self._youtube_link_from_mime(event.mimeData())
        if not url:
            event.ignore()
            return
        self.setText(url)
        self.setFocus()
        self.linkDropped.emit(url)
        event.acceptProposedAction()


class YoulinaWindow(QMainWindow):
    """Main Youlina window with fixed Source/Action zones and adaptive configuration layouts."""

    def __init__(self) -> None:
        super().__init__()
        self.config_directory = CONFIG_DIRECTORY
        self.config_file = CONFIG_FILE
        _migrated, migration_error = migrate_legacy_config(CONFIG_FILE, LEGACY_CONFIG_FILE)
        self._settings_init_error = migration_error
        try:
            self.config_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError as exc:
            directory_error = str(exc)
            self._settings_init_error = (
                f"{self._settings_init_error}; {directory_error}"
                if self._settings_init_error
                else directory_error
            )
        self.settings = QSettings(str(self.config_file), QSettings.Format.IniFormat)
        self._harden_config_permissions()

        self.video_worker: VideoThread | None = None
        self._close_when_worker_finishes = False
        self.download_folder = str(DEFAULT_DOWNLOAD_FOLDER)
        self.layout_mode = 1
        self.default_tab_key = "results"
        self.review_tab_order = ["results", "errors", "activity"]
        self.sidebar_width = 320
        self.media_mode = "video"
        self.video_format_choice = "mp4"
        self.audio_format_choice = "m4a"
        self.video_quality_choice = "1080"
        self._updating_output_controls = False
        self._restoring_settings = False
        self._initial_layout_finalized = False
        self.automatic_full_export = False
        self.shortcuts_dialog: QDialog | None = None
        self._download_tree_items: dict[tuple[str, ...], QTreeWidgetItem] = {}
        self._session_log_stream: TextIO | None = None
        try:
            self._session_log_stream = tempfile.TemporaryFile(
                mode="w+", encoding="utf-8", newline="\n", buffering=1
            )
        except OSError:
            pass

        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        if APP_ICON.is_file():
            self.setWindowIcon(QIcon(str(APP_ICON)))
        self.resize(1040, 720)
        self._build_ui()
        self._restore_settings()
        self._set_video_running(False)
        self._set_progress_idle()
        if self._settings_init_error:
            self.status_message.setText(f"Preferences are not writable: {self._settings_init_error}")
        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not self.show_review_action.isChecked()))

    # ---------- UI ----------
    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        self.main_layout = QVBoxLayout(central)
        self.main_layout.setContentsMargins(6, 6, 6, 6)
        self.main_layout.setSpacing(6)

        # The native menu bar remains permanently visible. The working surface
        # is now deliberately split into three stable zones: SOURCE at the top,
        # a movable Configuration/Review workspace in the middle, and the
        # progress/action strip immediately above the status bar.
        self.app_menu_bar = self.menuBar()
        self.app_menu_bar.clear()
        self._make_file_menu()
        self._make_view_menu()
        self._make_download_menu()
        self._make_help_menu()
        self.app_menu_bar.show()

        self._build_workflow_panel()
        self._build_log_panel()
        self._build_status_bar()

        # SOURCE is intentionally outside the configurable workspace so it is
        # always full-width and always the first task visible to the user.
        self.main_layout.addWidget(
            self.source_section, 0, Qt.AlignmentFlag.AlignTop
        )

        # Only CONFIGURATION moves around the Review workspace.
        self.workspace_splitter = QSplitter(Qt.Orientation.Vertical, central)
        self.workspace_splitter.setObjectName("configurationReviewSplitter")
        self.workspace_splitter.setChildrenCollapsible(False)
        self.workspace_splitter.splitterMoved.connect(self._sidebar_splitter_moved)
        # One stable splitter slot owns Configuration. Top/Bottom mount the
        # panel directly at its natural height; Left/Right mount the same panel
        # inside a vertical scroll area so compact sidebars scroll instead of
        # crushing controls.
        self.configuration_slot = QWidget(central)
        self.configuration_slot.setObjectName("configurationSlot")
        self.configuration_slot_layout = QVBoxLayout(self.configuration_slot)
        self.configuration_slot_layout.setContentsMargins(0, 0, 0, 0)
        self.configuration_slot_layout.setSpacing(0)
        self.configuration_slot_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.configuration_scroll = QScrollArea(self.configuration_slot)
        self.configuration_scroll.setObjectName("configurationScrollArea")
        self.configuration_scroll.setWidgetResizable(True)
        self.configuration_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.configuration_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.configuration_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.configuration_scroll.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.configuration_scroll.setWidget(self.configuration_panel)
        # Some desktop styles (including compact/overlay scrollbar variants)
        # paint the vertical scrollbar over the scroll viewport instead of
        # reserving a full native gutter.  Track the live scroll range and
        # reserve matching space inside the Configuration form only while the
        # scrollbar is actually required, so fields never disappear beneath it.
        self._configuration_scrollbar_reserve = 0
        self.configuration_scroll.verticalScrollBar().rangeChanged.connect(
            self._configuration_scroll_range_changed
        )
        self.configuration_slot_layout.addWidget(self.configuration_scroll)
        self.workspace_splitter.addWidget(self.configuration_slot)
        self.workspace_splitter.addWidget(self.review_panel)
        self.main_layout.addWidget(self.workspace_splitter, 1)

        # Progress and the stateful Start/Stop action are likewise fixed and
        # full-width, directly above QMainWindow's status bar.
        self.main_layout.addWidget(
            self.action_section, 0, Qt.AlignmentFlag.AlignBottom
        )

    @staticmethod
    def _section_heading(text: str, parent: QWidget) -> QLabel:
        label = QLabel(f"<b>{html.escape(text)}</b>", parent)
        label.setObjectName("workflowSectionHeading")
        return label

    def _build_workflow_panel(self) -> None:
        # SOURCE -----------------------------------------------------------------
        self.source_section = QFrame(self)
        self.source_section.setObjectName("downloadSourceSection")
        self.source_section.setFrameShape(QFrame.Shape.StyledPanel)
        self.source_section.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        source_layout = QVBoxLayout(self.source_section)
        source_layout.setContentsMargins(8, 6, 8, 8)
        source_layout.setSpacing(4)
        source_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        source_layout.addWidget(self._section_heading("SOURCE", self.source_section))

        source_hint = QLabel("Insert video link:", self.source_section)
        source_hint.setObjectName("workflowFieldLabel")
        source_layout.addWidget(source_hint)
        self.url_edit = YouTubeLinkEdit(self.source_section)
        self.url_edit.setObjectName("youtubeUrlEntry")
        self.url_edit.setPlaceholderText("https://www.youtube.com/watch?v=…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self.start_download)
        self.url_edit.linkDropped.connect(self._source_link_dropped)
        self.url_edit.setToolTip("Type, paste, or drag a direct YouTube video link here")
        self.url_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        source_layout.addWidget(self.url_edit)

        # CONFIGURATION ----------------------------------------------------------
        self.configuration_panel = QFrame(self)
        self.configuration_panel.setObjectName("downloadConfigurationPanel")
        self.configuration_panel.setFrameShape(QFrame.Shape.StyledPanel)
        self.configuration_layout = QVBoxLayout(self.configuration_panel)
        self.configuration_layout.setContentsMargins(8, 6, 8, 8)
        self.configuration_layout.setSpacing(6)
        self.configuration_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.configuration_heading = self._section_heading("CONFIGURATION", self.configuration_panel)
        self.configuration_layout.addWidget(self.configuration_heading)

        self.configuration_sections_host = QWidget(self.configuration_panel)
        self.configuration_sections_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.configuration_sections_host
        )
        self.configuration_sections_layout.setContentsMargins(0, 0, 0, 0)
        self.configuration_sections_layout.setSpacing(8)
        self.configuration_sections_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.configuration_sections_host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.configuration_layout.addWidget(self.configuration_sections_host)
        # Absorb any extra sidebar viewport height *after* the live controls.
        # Without this explicit stretch Qt can distribute spare height into the
        # sections host, making a short natural-height form appear vertically
        # centred inside a tall sidebar.
        self.configuration_layout.addStretch(1)

        # OUTPUT -----------------------------------------------------------------
        self.output_section = QFrame(self.configuration_sections_host)
        self.output_section.setObjectName("configurationOutputSection")
        self.output_section.setFrameShape(QFrame.Shape.NoFrame)
        self.output_layout = QVBoxLayout(self.output_section)
        self.output_layout.setContentsMargins(0, 0, 0, 0)
        self.output_layout.setSpacing(4)
        self.output_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.output_heading = self._section_heading("OUTPUT", self.output_section)
        self.output_layout.addWidget(self.output_heading)

        self.output_controls_host = QWidget(self.output_section)
        self.output_controls_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.output_controls_host
        )
        self.output_controls_layout.setContentsMargins(0, 0, 0, 0)
        self.output_controls_layout.setSpacing(6)
        self.output_controls_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.output_layout.addWidget(self.output_controls_host)

        self.output_field_hosts: list[QWidget] = []

        def output_field(label_text: str) -> tuple[QWidget, QVBoxLayout]:
            host = QWidget(self.output_controls_host)
            host.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
            layout = QVBoxLayout(host)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            field_label = QLabel(label_text, host)
            field_label.setObjectName("workflowFieldLabel")
            layout.addWidget(field_label)
            self.output_controls_layout.addWidget(host)
            self.output_field_hosts.append(host)
            return host, layout

        media_host, media_layout = output_field("Media")
        self.media_combo = QComboBox(media_host)
        self.media_combo.setObjectName("mediaModeSelector")
        self.media_combo.addItem("Video", "video")
        self.media_combo.addItem("Audio Only", "audio")
        self.media_combo.setToolTip("Choose whether to download video or audio only")
        self.media_combo.setAccessibleName("Media")
        self.media_combo.currentIndexChanged.connect(self._media_mode_changed)
        media_layout.addWidget(self.media_combo)

        format_host, format_layout = output_field("Format")
        self.format_combo = QComboBox(format_host)
        self.format_combo.setObjectName("outputFormatSelector")
        self.format_combo.setToolTip("Choose the native output stream/container family")
        self.format_combo.setAccessibleName("Format")
        self.format_combo.currentIndexChanged.connect(self._format_choice_changed)
        format_layout.addWidget(self.format_combo)

        quality_host, quality_layout = output_field("Quality")
        self.quality_combo = QComboBox(quality_host)
        self.quality_combo.setObjectName("videoQualitySelector")
        for label, value in (("Best", "best"), ("1080p", "1080"), ("720p", "720"), ("480p", "480")):
            self.quality_combo.addItem(label, value)
        self.quality_combo.setToolTip("Maximum video resolution; Best removes the resolution cap")
        self.quality_combo.setAccessibleName("Quality")
        self.quality_combo.currentIndexChanged.connect(self._quality_choice_changed)
        quality_layout.addWidget(self.quality_combo)

        extras_host, extras_layout = output_field("Extras")
        self.extras_combo = QComboBox(extras_host)
        self.extras_combo.setObjectName("outputExtrasSelector")
        self.extras_combo.addItem("Without Subtitles", False)
        self.extras_combo.addItem("With Subtitles", True)
        self.extras_combo.setToolTip("Choose whether creator-provided subtitles are downloaded")
        self.extras_combo.setAccessibleName("Extras")
        self.extras_combo.currentIndexChanged.connect(self._extras_choice_changed)
        extras_layout.addWidget(self.extras_combo)

        self._sync_output_controls()

        # SAVE TO ----------------------------------------------------------------
        self.destination_section = QFrame(self.configuration_sections_host)
        self.destination_section.setObjectName("configurationDestinationSection")
        self.destination_section.setFrameShape(QFrame.Shape.NoFrame)
        self.destination_layout = QVBoxLayout(self.destination_section)
        self.destination_layout.setContentsMargins(0, 0, 0, 0)
        self.destination_layout.setSpacing(4)
        self.destination_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.destination_heading = self._section_heading("SAVING", self.destination_section)
        self.destination_layout.addWidget(self.destination_heading)

        # Top/Bottom places SAVING as the second natural-height row beneath the
        # output controls; its section heading stays hidden there. Sidebars show
        # the same content under a visible SAVING heading with a wrapping
        # "Current save path:" line above the stacked folder buttons.
        self.destination_field_row = QWidget(self.destination_section)
        self.destination_field_row_layout = QHBoxLayout(self.destination_field_row)
        self.destination_field_row_layout.setContentsMargins(0, 0, 0, 0)
        self.destination_field_row_layout.setSpacing(4)
        self.destination_field_row_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        self.destination_field_label = QLabel("Current save path:", self.destination_field_row)
        self.destination_field_label.setObjectName("workflowFieldLabel")
        self.destination_field_row_layout.addWidget(self.destination_field_label)

        self.folder_display = QLabel(self.destination_field_row)
        self.folder_display.setObjectName("mediaFolderDisplay")
        self.folder_display.setToolTip("Current media folder")
        self.folder_display.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folder_display.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.destination_field_row_layout.addWidget(self.folder_display, 1)
        self.destination_layout.addWidget(self.destination_field_row)

        self.destination_buttons_host = QWidget(self.destination_section)
        self.destination_buttons_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight, self.destination_buttons_host
        )
        self.destination_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.destination_buttons_layout.setSpacing(4)
        self.destination_buttons_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.destination_layout.addWidget(self.destination_buttons_host)

        self.open_folder_button = QToolButton(self.destination_buttons_host)
        self.open_folder_button.setDefaultAction(self.open_folder_action)
        self.open_folder_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.destination_buttons_layout.addWidget(self.open_folder_button)

        self.choose_folder_button = QToolButton(self.destination_buttons_host)
        self.choose_folder_button.setDefaultAction(self.choose_folder_action)
        self.choose_folder_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.destination_buttons_layout.addWidget(self.choose_folder_button)
        self._sync_folder_display()

        # LOGS -------------------------------------------------------------------
        # LOGS is a sidebar-only convenience block. The corresponding commands
        # remain available from Download in every layout.
        self.logs_section = QFrame(self.configuration_sections_host)
        self.logs_section.setObjectName("configurationLogsSection")
        self.logs_section.setFrameShape(QFrame.Shape.StyledPanel)
        self.logs_layout = QVBoxLayout(self.logs_section)
        self.logs_layout.setContentsMargins(8, 6, 8, 8)
        self.logs_layout.setSpacing(4)
        self.logs_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.logs_heading = self._section_heading("LOGS", self.logs_section)
        self.logs_layout.addWidget(self.logs_heading)

        self.logs_buttons_host = QWidget(self.logs_section)
        self.logs_buttons_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.logs_buttons_host)
        self.logs_buttons_layout.setContentsMargins(0, 0, 0, 0)
        self.logs_buttons_layout.setSpacing(4)
        self.logs_buttons_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.logs_layout.addWidget(self.logs_buttons_host)

        self.clear_log_button = QToolButton(self.logs_buttons_host)
        self.clear_log_button.setDefaultAction(self.clear_log_action)
        self.clear_log_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.logs_buttons_layout.addWidget(self.clear_log_button)

        self.export_log_button = QToolButton(self.logs_buttons_host)
        self.export_log_button.setText("Export Download Logs")
        self.export_log_button.setIcon(self._custom_icon("save-as"))
        self.export_log_button.setMenu(self.export_download_logs_menu)
        self.export_log_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.export_log_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.logs_buttons_layout.addWidget(self.export_log_button)

        self.configuration_sections_layout.addWidget(self.output_section, 4)
        self.configuration_sections_layout.addWidget(self.destination_section, 3)
        self.configuration_sections_layout.addWidget(self.logs_section, 0)

        # DOWNLOAD ACTION STRIP --------------------------------------------------
        self.action_section = QFrame(self)
        self.action_section.setObjectName("downloadActionStrip")
        self.action_section.setFrameShape(QFrame.Shape.StyledPanel)
        self.action_section.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        action_layout = QVBoxLayout(self.action_section)
        action_layout.setContentsMargins(8, 6, 8, 6)
        action_layout.setSpacing(4)
        action_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)

        self.progress_heading = self._section_heading("PROGRESS", self.action_section)
        action_layout.addWidget(self.progress_heading)

        self.progress_controls_host = QWidget(self.action_section)
        self.progress_controls_host.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
        )
        self.progress_controls_layout = QHBoxLayout(self.progress_controls_host)
        self.progress_controls_layout.setContentsMargins(0, 0, 0, 0)
        self.progress_controls_layout.setSpacing(8)
        self.progress_controls_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)
        action_layout.addWidget(self.progress_controls_host)

        self.busy_bar = QProgressBar(self.progress_controls_host)
        self.busy_bar.setObjectName("downloadProgressBar")
        self.busy_bar.setTextVisible(False)
        self.busy_bar.setRange(0, 1)
        self.busy_bar.setValue(0)
        self.busy_bar.setMaximumHeight(18)
        self.busy_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.progress_controls_layout.addWidget(self.busy_bar, 1)

        self.download_toggle_button = QToolButton(self.progress_controls_host)
        self.download_toggle_button.setObjectName("downloadStartStopButton")
        self.download_toggle_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.download_toggle_button.setAttribute(Qt.WidgetAttribute.WA_AlwaysShowToolTips, True)
        self.download_toggle_button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.download_toggle_button.setMinimumWidth(150)
        self.download_toggle_button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        self.download_toggle_button.setMenu(None)
        self.download_toggle_button.setStyleSheet(
            "QToolButton#downloadStartStopButton::menu-indicator { image: none; width: 0px; }"
        )
        self.progress_controls_layout.addWidget(self.download_toggle_button)
        self._sync_download_toggle_button(False)
        self._normalise_primary_control_sizes()

    def _build_log_panel(self) -> None:
        self.review_panel = QFrame(self)
        self.review_panel.setObjectName("downloadReviewPanel")
        self.review_panel.setFrameShape(QFrame.Shape.StyledPanel)
        review_layout = QVBoxLayout(self.review_panel)
        review_layout.setContentsMargins(8, 8, 8, 8)
        review_layout.setSpacing(6)

        self.review_heading = self._section_heading("REVIEW", self.review_panel)
        review_layout.addWidget(self.review_heading)

        self.log_tabs = QTabWidget(self.review_panel)
        self.log_tabs.setObjectName("downloadInspectorTabs")
        self.log_tabs.setMovable(True)
        self.log_tabs.tabBar().tabMoved.connect(self._review_tab_moved)
        review_layout.addWidget(self.log_tabs, 1)

        files_page = QWidget(self.log_tabs)
        files_layout = QVBoxLayout(files_page)
        files_layout.setContentsMargins(0, 0, 0, 0)
        files_layout.setSpacing(4)

        self.download_tree_filter = QLineEdit(files_page)
        self.download_tree_filter.setPlaceholderText("Search downloaded files…")
        self.download_tree_filter.setClearButtonEnabled(True)
        self.download_tree_filter.textChanged.connect(self._apply_download_tree_filter)
        files_layout.addWidget(self.download_tree_filter)

        self.download_tree = QTreeWidget(files_page)
        self.download_tree.setHeaderLabels(["Name", "Size", "Type", "Downloaded"])
        self.download_tree.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.download_tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.download_tree.setRootIsDecorated(True)
        self.download_tree.setSortingEnabled(True)
        files_layout.addWidget(self.download_tree, 1)
        self.results_page = files_page
        self.log_tabs.addTab(self.results_page, "Results")

        self.error_log = QPlainTextEdit(self.log_tabs)
        self.error_log.setReadOnly(True)
        self.error_log.setMaximumBlockCount(5000)
        self.log_tabs.addTab(self.error_log, "Errors")

        self.log = QPlainTextEdit(self.log_tabs)
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log_tabs.addTab(self.log, "Activity")
        self.review_pages = {
            "results": self.results_page,
            "errors": self.error_log,
            "activity": self.log,
        }

    def _build_status_bar(self) -> None:
        status = QStatusBar(self)
        self.setStatusBar(status)
        self.status_message = QLabel("Ready", status)
        self.download_count = QLabel("Downloaded Files: 0", status)
        self.error_count = QLabel("Errors: 0", status)
        status.addWidget(self.status_message, 1)
        status.addPermanentWidget(self.download_count)
        status.addPermanentWidget(self.error_count)

    # ---------- Menus/actions ----------
    def _action(self, text: str, slot, shortcut: str | None = None, *, checkable=False) -> QAction:
        action = QAction(text, self)
        action.setCheckable(checkable)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(slot)
        return action

    def _make_file_menu(self) -> None:
        self.file_menu = self.app_menu_bar.addMenu("&File")
        self.open_folder_action = self._action("Open Media Folder", self.open_download_folder, "Ctrl+O")
        self.choose_folder_action = self._action("Choose Media Folder…", self.choose_folder, "Ctrl+Shift+O")
        self.export_log_action = self._action("Export Full Log Now…", self.export_full_log_now, "Ctrl+E")
        self.export_error_log_action = self._action("Export Error Log Now…", self.export_error_log_now)
        self.automatic_full_export_action = self._action(
            "Automatic Full Export", self.toggle_automatic_full_export, checkable=True
        )
        self.exit_action = self._action("Exit", self.close, "Ctrl+Q")
        self.open_folder_action.setIcon(self._custom_icon("open"))
        self.choose_folder_action.setIcon(self._custom_icon("open-folder"))
        self.exit_action.setIcon(self._custom_icon("exit"))
        self.file_menu.addAction(self.open_folder_action)
        self.file_menu.addAction(self.choose_folder_action)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.exit_action)

    def _make_view_menu(self) -> None:
        self.view_menu = self.app_menu_bar.addMenu("&View")
        self.show_configuration_action = self._action(
            "Configuration", self.toggle_configuration, "Ctrl+Alt+C", checkable=True
        )
        self.show_configuration_action.setChecked(True)
        self.show_review_action = self._action(
            "Review", self.toggle_review, "Ctrl+Alt+R", checkable=True
        )
        self.show_review_action.setChecked(True)
        self.show_status_action = self._action("Status Bar", self.toggle_status_bar, "Ctrl+Alt+S", checkable=True)
        self.show_status_action.setChecked(True)
        self.view_menu.addAction(self.show_configuration_action)
        self.view_menu.addAction(self.show_review_action)
        self.view_menu.addAction(self.show_status_action)
        self.view_menu.addSeparator()

        default_tab_menu = self.view_menu.addMenu("Default Review")
        self.default_tab_action_group = QActionGroup(self)
        self.default_tab_action_group.setExclusive(True)
        self.default_tab_actions: dict[str, QAction] = {}
        for key, label in (("results", "Results"), ("errors", "Errors"), ("activity", "Activity")):
            action = QAction(label, self, checkable=True)
            action.triggered.connect(lambda _checked=False, selected=key: self.set_default_tab(selected))
            self.default_tab_action_group.addAction(action)
            default_tab_menu.addAction(action)
            self.default_tab_actions[key] = action
        self.default_tab_actions["results"].setChecked(True)

        layout_menu = self.view_menu.addMenu("Layout")
        self.layout_action_group = QActionGroup(self)
        self.layout_action_group.setExclusive(True)
        self.layout_actions: dict[int, QAction] = {}
        labels = {
            1: "Configuration — Top",
            2: "Configuration — Bottom",
            3: "Configuration — Left Sidebar",
            4: "Configuration — Right Sidebar",
        }
        for mode, label in labels.items():
            if mode == 3:
                layout_menu.addSeparator()
            action = QAction(label, self, checkable=True)
            action.triggered.connect(lambda _checked=False, selected=mode: self.set_layout_mode(selected))
            self.layout_action_group.addAction(action)
            layout_menu.addAction(action)
            self.layout_actions[mode] = action
        self.layout_actions[1].setChecked(True)

    def _make_download_menu(self) -> None:
        self.download_menu = self.app_menu_bar.addMenu("&Download")
        self.source_action = self._action("Source…", self.show_source_dialog, "Ctrl+S")
        self.source_action.setIcon(self._custom_icon("insert-link"))
        self.subtitles_action = self._action("Subtitles", self.toggle_subtitles, checkable=True)
        self.start_action = self._action("Start Download", self.start_download, "F5")
        self.stop_action = self._action("Stop Download", self.stop_download, "Shift+F5")
        self.clear_log_action = self._action("Clear This Log", self.clear_log, "Ctrl+Del")
        self.start_action.setIcon(self._custom_icon("find"))
        self.stop_action.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MediaStop))
        self.clear_log_action.setIcon(self._custom_icon("delete-text"))

        # Compact menu-driven workflow mirror. Source is first and separated
        # from the output choices, while Subtitles belongs to Media Output.
        self.download_menu.addAction(self.source_action)
        self.download_menu.addSeparator()

        self.media_output_menu = self.download_menu.addMenu("Media Output")
        self.media_output_group = QActionGroup(self)
        self.media_output_group.setExclusive(True)
        self.media_output_actions: dict[str, QAction] = {}
        for value, label in (("video", "Video"), ("audio", "Audio Only")):
            action = QAction(label, self, checkable=True)
            action.triggered.connect(
                lambda _checked=False, selected=value: self._set_media_mode_from_menu(selected)
            )
            self.media_output_group.addAction(action)
            self.media_output_menu.addAction(action)
            self.media_output_actions[value] = action
        self.media_output_menu.addSeparator()
        self.media_output_menu.addAction(self.subtitles_action)

        self.format_output_menu = self.download_menu.addMenu("Format Output")
        self.format_output_group = QActionGroup(self)
        self.format_output_group.setExclusive(True)
        self.format_output_actions: dict[tuple[str, str], QAction] = {}
        for mode, value, label in (
            ("video", "mp4", "MP4"),
            ("video", "webm", "WebM"),
            ("video", "auto", "Auto"),
            ("audio", "m4a", "M4A"),
            ("audio", "webm", "WebM / Opus"),
        ):
            action = QAction(label, self, checkable=True)
            action.triggered.connect(
                lambda _checked=False, selected_mode=mode, selected=value: self._set_format_from_menu(
                    selected_mode, selected
                )
            )
            self.format_output_group.addAction(action)
            self.format_output_menu.addAction(action)
            self.format_output_actions[(mode, value)] = action

        self.quality_output_menu = self.download_menu.addMenu("Quality Output")
        self.quality_output_group = QActionGroup(self)
        self.quality_output_group.setExclusive(True)
        self.quality_output_actions: dict[str, QAction] = {}
        for value, label in (("best", "Best"), ("1080", "1080p"), ("720", "720p"), ("480", "480p")):
            action = QAction(label, self, checkable=True)
            action.triggered.connect(
                lambda _checked=False, selected=value: self._set_quality_from_menu(selected)
            )
            self.quality_output_group.addAction(action)
            self.quality_output_menu.addAction(action)
            self.quality_output_actions[value] = action

        self.download_menu.addSeparator()
        self.download_menu.addAction(self.start_action)
        self.download_menu.addAction(self.stop_action)
        self.download_menu.addSeparator()
        self.download_menu.addAction(self.clear_log_action)
        self.export_download_logs_menu = self.download_menu.addMenu("Export Download Logs")
        self.export_download_logs_menu.setIcon(self._custom_icon("save-as"))
        self.export_download_logs_menu.addAction(self.automatic_full_export_action)
        self.export_download_logs_menu.addSeparator()
        self.export_download_logs_menu.addAction(self.export_log_action)
        self.export_download_logs_menu.addAction(self.export_error_log_action)

    def _make_help_menu(self) -> None:
        self.help_menu = self.app_menu_bar.addMenu("&Help")
        self.documentation_action = self._action("Documentation", self.show_documentation, "F1")
        self.shortcuts_action = self._action("Keyboard Shortcuts", self.show_keyboard_shortcuts, "Ctrl+Shift+/")
        self.github_action = self._action("GitHub Repository", self.open_github_repository)
        self.issue_action = self._action("Report an Issue", self.report_an_issue)
        self.about_action = self._action(f"About {APP_NAME}", self.show_about)
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)
        for action, icon_name in (
            (self.documentation_action, "documentation"),
            (self.shortcuts_action, "shortcuts"),
            (self.github_action, "github"),
            (self.issue_action, "issue"),
            (self.about_action, "about"),
        ):
            action.setIcon(self._custom_icon(icon_name))
        self.help_menu.addAction(self.documentation_action)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.shortcuts_action)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.github_action)
        self.help_menu.addAction(self.issue_action)
        self.help_menu.addSeparator()
        self.help_menu.addAction(self.about_action)

    def _source_link_dropped(self, _url: str) -> None:
        self.status_message.setText("Video link inserted")
        self._save_settings()

    def dragEnterEvent(self, event) -> None:
        if YouTubeLinkEdit._youtube_link_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:
        if YouTubeLinkEdit._youtube_link_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:
        url = YouTubeLinkEdit._youtube_link_from_mime(event.mimeData())
        if not url:
            super().dropEvent(event)
            return
        self.url_edit.setText(url)
        self.url_edit.setFocus()
        self._source_link_dropped(url)
        event.acceptProposedAction()

    def showEvent(self, event) -> None:
        """Finalize startup geometry only after Qt has polished and shown widgets."""
        super().showEvent(event)
        if self._initial_layout_finalized:
            return
        self._initial_layout_finalized = True
        QTimer.singleShot(0, self._finalize_initial_layout_geometry)

    def _finalize_initial_layout_geometry(self) -> None:
        """Re-run the live layout pass after first show to avoid stale pre-show size hints."""
        if not self.isVisible():
            return
        for widget in (
            self.source_section,
            self.configuration_panel,
            self.configuration_slot,
            self.review_panel,
            self.action_section,
            self.workspace_splitter,
        ):
            widget.ensurePolished()
            widget.updateGeometry()
        for layout in (
            self.main_layout,
            self.configuration_layout,
            self.configuration_sections_layout,
            self.output_layout,
            self.output_controls_layout,
            self.destination_layout,
            self.destination_field_row_layout,
            self.destination_buttons_layout,
        ):
            layout.invalidate()
            layout.activate()
        # apply_layout_mode() already contains the authoritative Top/Bottom
        # natural-height calculation and sidebar sizing. Reusing it here keeps
        # startup identical to a user-triggered layout/toggle reflow.
        self.apply_layout_mode()
        self.centralWidget().updateGeometry()
        self.centralWidget().layout().activate()
        self._update_adaptive_window_constraints(
            compact=not self.show_review_action.isChecked()
        )

    def _normalise_primary_control_sizes(self) -> None:
        controls = [
            self.media_combo,
            self.format_combo,
            self.quality_combo,
            self.extras_combo,
            self.open_folder_button,
            self.choose_folder_button,
            self.clear_log_button,
            self.export_log_button,
            self.download_toggle_button,
            self.url_edit,
        ]
        control_height = max(30, *(widget.sizeHint().height() for widget in controls))
        for combo in (self.media_combo, self.format_combo, self.quality_combo, self.extras_combo):
            combo.setMinimumHeight(control_height)
            combo.setMinimumWidth(118)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for button in (
            self.open_folder_button,
            self.choose_folder_button,
            self.clear_log_button,
            self.export_log_button,
            self.download_toggle_button,
        ):
            button.setMinimumHeight(control_height)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.url_edit.setMinimumHeight(control_height)

    def _configuration_natural_height(self) -> int:
        """Return the non-scrolling natural height of the live Configuration form."""
        self.configuration_panel.ensurePolished()
        for layout in (
            self.configuration_layout,
            self.configuration_sections_layout,
            self.output_layout,
            self.output_controls_layout,
            self.destination_layout,
            self.destination_field_row_layout,
            self.destination_buttons_layout,
        ):
            layout.invalidate()
            layout.activate()
        return max(1, self.configuration_panel.minimumSizeHint().height(), self.configuration_panel.sizeHint().height())

    def _update_adaptive_window_constraints(self, *, compact: bool = False) -> None:
        """Keep fixed zones safe while adapting the minimum to visible middle content."""
        if not hasattr(self, "source_section"):
            return

        configuration_visible = self.show_configuration_action.isChecked()
        review_visible = self.show_review_action.isChecked()
        sidebar = self.layout_mode in (3, 4)

        # Width follows the visible workflow. Top/Bottom must be wide enough for
        # the four aligned output fields; sidebars may scroll vertically and can
        # therefore keep a smaller practical desktop minimum.
        if configuration_visible and not sidebar:
            self.configuration_layout.activate()
            natural_width = self.configuration_panel.minimumSizeHint().width() + 36
            minimum_width = max(780, min(1080, natural_width))
        elif configuration_visible and sidebar and review_visible:
            minimum_width = 660
        else:
            minimum_width = 560

        menu_h = self.menuBar().sizeHint().height()
        source_h = max(1, self.source_section.sizeHint().height())
        action_h = max(1, self.action_section.sizeHint().height())
        status_h = self.statusBar().sizeHint().height() if self.statusBar().isVisible() else 0
        # Central margins + the gaps around the middle workspace. QMainWindow's
        # menu/status live outside the central widget, so include them explicitly.
        chrome_h = menu_h + source_h + action_h + status_h + 34

        config_h = self._configuration_natural_height() if configuration_visible else 0
        middle_min = 0
        target_middle = 0

        if sidebar:
            # Left/Right Configuration is scrollable, so it never needs to force
            # the full natural form height. The visible middle workspace itself
            # always gets useful vertical room and expands to all space between
            # SOURCE and PROGRESS.
            if configuration_visible or review_visible:
                middle_min = 190
                target_middle = 360 if review_visible else min(460, max(280, config_h))
        else:
            # Top/Bottom Configuration is deliberately *not* scrollable. Its full
            # natural height must fit, and Review receives an independent minimum
            # so neither panel can intrude into the fixed SOURCE/PROGRESS zones.
            review_min = 170 if review_visible else 0
            splitter_gap = self.workspace_splitter.handleWidth() if configuration_visible and review_visible else 0
            middle_min = config_h + review_min + splitter_gap
            if review_visible:
                target_middle = config_h + max(280, review_min) + splitter_gap
            else:
                target_middle = config_h

        minimum_h = chrome_h + middle_min
        target_h = chrome_h + target_middle
        # Also honour Qt's live layout minimum. This captures style/font metrics
        # more accurately than hand-estimated chrome and is the final guard that
        # keeps PROGRESS from clipping a Bottom Configuration on compact themes.
        central_min_h = self.centralWidget().minimumSizeHint().height()
        minimum_h = max(minimum_h, menu_h + status_h + central_min_h)
        target_h = max(target_h, minimum_h)

        screen = self.screen()
        if screen is not None:
            available = screen.availableGeometry()
            minimum_width = min(minimum_width, max(480, available.width() - 40))
            available_h = max(260, available.height() - 40)
            # On unusually short screens the sidebar remains usable through its
            # scroll area. Top/Bottom cannot safely shrink below natural content,
            # so cap only at the available desktop geometry as a last resort.
            minimum_h = min(minimum_h, available_h)
            target_h = min(max(minimum_h, target_h), available_h)

        self.setMinimumSize(int(minimum_width), int(max(220, minimum_h)))
        if self.isMaximized() or self.isFullScreen():
            QTimer.singleShot(0, self._apply_workspace_splitter_sizes)
            return

        current = self.size()
        target_width = max(current.width(), self.minimumWidth())
        if compact:
            self.resize(target_width, int(max(self.minimumHeight(), target_h)))
        elif current.height() < self.minimumHeight():
            self.resize(target_width, self.minimumHeight())
        QTimer.singleShot(0, self._apply_workspace_splitter_sizes)

    # ---------- Layout controller ----------
    def set_layout_mode(self, mode: int) -> None:
        if mode not in (1, 2, 3, 4):
            mode = 1
        self.layout_mode = mode
        action = self.layout_actions.get(mode)
        if action is not None and not action.isChecked():
            action.setChecked(True)
        self.apply_layout_mode()
        self._save_settings()
        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not self.show_review_action.isChecked()))

    def toggle_configuration(self) -> None:
        self.apply_layout_mode()
        self._save_settings()
        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not self.show_review_action.isChecked()))

    def toggle_review(self) -> None:
        self.apply_layout_mode()
        self._save_settings()
        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not self.show_review_action.isChecked()))

    def _configuration_scroll_range_changed(self, minimum: int, maximum: int) -> None:
        """Keep sidebar content clear of a live vertical scrollbar."""
        self._sync_configuration_scrollbar_reserve(maximum > minimum)

    def _sync_configuration_scrollbar_reserve(self, scrollbar_needed: bool | None = None) -> None:
        """Reserve a native-width gutter only when a sidebar scrollbar is needed.

        QScrollArea normally subtracts scrollbar width from its viewport, but
        some desktop styles use overlay/compact scrollbars.  In those styles a
        narrow sidebar can otherwise place combo arrows, labels, and wrapping
        save-path text underneath the scrollbar.  A dynamic right-side content
        reserve keeps the visible form width inside the unobstructed viewport
        without forcing an always-visible scrollbar or widening Top/Bottom.
        """
        sidebar = self.layout_mode in (3, 4)
        bar = self.configuration_scroll.verticalScrollBar()
        if scrollbar_needed is None:
            scrollbar_needed = bar.maximum() > bar.minimum()

        reserve = 0
        if sidebar and self.configuration_scroll.isVisible() and scrollbar_needed:
            style_extent = self.style().pixelMetric(QStyle.PixelMetric.PM_ScrollBarExtent)
            reserve = max(0, style_extent, bar.sizeHint().width()) + 6

        if reserve == self._configuration_scrollbar_reserve:
            return

        self._configuration_scrollbar_reserve = reserve
        self.configuration_layout.setContentsMargins(8, 6, 8 + reserve, 8)
        self.configuration_layout.invalidate()
        self.configuration_panel.updateGeometry()

    def _set_configuration_container(self, sidebar: bool) -> None:
        """Use scrolling only for Left/Right sidebars, never Top/Bottom."""
        if sidebar:
            if self.configuration_scroll.widget() is not self.configuration_panel:
                self.configuration_slot_layout.removeWidget(self.configuration_panel)
                self.configuration_scroll.setWidget(self.configuration_panel)
            self.configuration_scroll.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAsNeeded
            )
            self.configuration_scroll.show()
            QTimer.singleShot(0, self._sync_configuration_scrollbar_reserve)
            self.configuration_slot.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding
            )
            self.configuration_slot.setMinimumHeight(0)
            self.configuration_slot.setMaximumHeight(16777215)
        else:
            if self.configuration_scroll.widget() is self.configuration_panel:
                panel = self.configuration_scroll.takeWidget()
                if panel is not None:
                    self.configuration_slot_layout.addWidget(panel)
            self.configuration_scroll.hide()
            self._sync_configuration_scrollbar_reserve(False)
            self.configuration_panel.show()
            self.configuration_slot.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )

    def _set_configuration_reflow(self, sidebar: bool) -> None:
        # In Top/Bottom, CONFIGURATION is two natural-height rows: output first,
        # saving second, with no OUTPUT/SAVING subheadings. Sidebars retain the
        # explicit OUTPUT → SAVING → LOGS vertical stack.
        section_direction = QBoxLayout.Direction.TopToBottom
        control_direction = (
            QBoxLayout.Direction.TopToBottom if sidebar else QBoxLayout.Direction.LeftToRight
        )

        self.configuration_sections_layout.setDirection(section_direction)
        self.output_controls_layout.setDirection(control_direction)
        self.destination_buttons_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if sidebar else QBoxLayout.Direction.LeftToRight
        )
        self.logs_buttons_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if sidebar else QBoxLayout.Direction.LeftToRight
        )

        # Top/Bottom keeps the CONFIGURATION heading but stacks two compact
        # content rows/blocks: output first, saving second. OUTPUT and SAVING
        # subheadings remain hidden. Sidebars invert that presentation: no
        # CONFIGURATION heading, with OUTPUT then SAVING as visible sections.
        self.configuration_heading.setVisible(not sidebar)
        self.output_heading.setVisible(sidebar)
        self.destination_heading.setVisible(sidebar)
        self.destination_heading.setText("<b>SAVING</b>")
        self.destination_field_label.setVisible(not sidebar)
        self.logs_section.setVisible(sidebar)
        self.folder_display.setWordWrap(sidebar)
        self.folder_display.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.folder_display.setMinimumWidth(0)
        self.folder_display.setMaximumHeight(16777215)
        self.folder_display.setSizePolicy(
            QSizePolicy.Policy.Expanding if sidebar else QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self.destination_field_row.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self._sync_folder_display()

        if sidebar:
            self.output_section.setFrameShape(QFrame.Shape.StyledPanel)
            self.destination_section.setFrameShape(QFrame.Shape.StyledPanel)
            self.logs_section.setFrameShape(QFrame.Shape.StyledPanel)
            self.output_layout.setContentsMargins(8, 6, 8, 8)
            self.destination_layout.setContentsMargins(8, 6, 8, 8)
            self.logs_layout.setContentsMargins(8, 6, 8, 8)
            self.configuration_panel.setMinimumWidth(0)
            self.configuration_panel.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            sidebar_min = self._sidebar_minimum_width()
            self.configuration_slot.setMinimumWidth(sidebar_min)
            self.configuration_slot.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding
            )
            self.configuration_scroll.setMinimumWidth(sidebar_min)
            self.configuration_scroll.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            self.review_panel.setMinimumWidth(360)
            self.configuration_sections_layout.setStretch(0, 0)
            self.configuration_sections_layout.setStretch(1, 0)
            self.configuration_sections_layout.setStretch(2, 0)
            self.output_section.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )
            self.destination_section.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            self.logs_section.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )
        else:
            self.output_section.setFrameShape(QFrame.Shape.NoFrame)
            self.destination_section.setFrameShape(QFrame.Shape.NoFrame)
            self.output_layout.setContentsMargins(0, 0, 0, 0)
            self.destination_layout.setContentsMargins(0, 0, 0, 0)
            self.configuration_panel.setMinimumWidth(0)
            self.configuration_panel.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
            )
            self.configuration_slot.setMinimumWidth(0)
            self.configuration_slot.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )
            self.review_panel.setMinimumWidth(0)
            self.configuration_sections_layout.setStretch(0, 0)
            self.configuration_sections_layout.setStretch(1, 0)
            self.configuration_sections_layout.setStretch(2, 0)
            self.output_section.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )
            self.destination_section.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum
            )

        for index in range(len(self.output_field_hosts)):
            self.output_controls_layout.setStretch(index, 0 if sidebar else 1)

        # The outer configuration layout is permanently top-aligned. This is
        # especially important in Left/Right modes where the sidebar may be much
        # taller than its controls.
        self.configuration_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.configuration_sections_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.output_controls_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.destination_buttons_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.logs_buttons_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.configuration_panel.setMinimumHeight(0)
        self.configuration_layout.activate()
        natural_height = max(1, self.configuration_layout.sizeHint().height())
        self.configuration_panel.setMinimumHeight(natural_height)
        if sidebar:
            QTimer.singleShot(0, self._sync_configuration_scrollbar_reserve)

    def _put_splitter_widgets(self, first: QWidget, second: QWidget) -> None:
        # QSplitter.insertWidget() moves existing children without recreating
        # them, preserving all configuration state and signal connections.
        self.workspace_splitter.insertWidget(0, first)
        self.workspace_splitter.insertWidget(1, second)

    def apply_layout_mode(self) -> None:
        """Move only Configuration around Review; Source/Progress stay fixed."""
        sidebar = self.layout_mode in (3, 4)
        self._set_configuration_container(sidebar)
        self._set_configuration_reflow(sidebar)

        if sidebar:
            self.workspace_splitter.setOrientation(Qt.Orientation.Horizontal)
            self.workspace_splitter.setHandleWidth(6)
            if self.layout_mode == 3:
                self._put_splitter_widgets(self.configuration_slot, self.review_panel)
            else:
                self._put_splitter_widgets(self.review_panel, self.configuration_slot)
        else:
            self.workspace_splitter.setOrientation(Qt.Orientation.Vertical)
            self.workspace_splitter.setHandleWidth(0)
            if self.layout_mode == 1:
                self._put_splitter_widgets(self.configuration_slot, self.review_panel)
            else:
                self._put_splitter_widgets(self.review_panel, self.configuration_slot)

        configuration_visible = self.show_configuration_action.isChecked()
        review_visible = self.show_review_action.isChecked()
        workspace_visible = configuration_visible or review_visible
        self.configuration_slot.setVisible(configuration_visible)
        self.review_panel.setVisible(review_visible)
        self.workspace_splitter.setVisible(workspace_visible)

        if sidebar:
            workspace_min_height = 190 if workspace_visible else 0
        else:
            top_bottom_config_height = self._configuration_natural_height() if configuration_visible else 0
            top_bottom_review_height = 170 if review_visible else 0
            workspace_min_height = top_bottom_config_height + top_bottom_review_height
        self.workspace_splitter.setMinimumHeight(workspace_min_height)

        # The middle workspace owns every spare vertical pixel between fixed
        # SOURCE and fixed PROGRESS. This is especially important when Review is
        # hidden in a sidebar layout: the sidebar viewport must expand instead of
        # becoming a natural-height island centred in otherwise empty space.
        self.main_layout.setStretchFactor(self.workspace_splitter, 1 if workspace_visible else 0)

        if configuration_visible and not sidebar:
            config_height = self._configuration_natural_height()
            self.configuration_slot.setMinimumHeight(config_height)
            self.configuration_slot.setMaximumHeight(config_height)
        else:
            self.configuration_slot.setMinimumHeight(0)
            self.configuration_slot.setMaximumHeight(16777215)

        # Review may shrink in side-by-side sidebar mode because both panels share
        # the same full middle height. In Top/Bottom it needs a real minimum so it
        # cannot be squeezed through Configuration or the fixed Progress strip.
        self.review_panel.setMinimumHeight(0 if sidebar or not review_visible else 170)
        self.review_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # QSplitter stretch factors govern the splitter's own orientation. Keep
        # Configuration fixed and let Review consume spare space when both are
        # present; when Review is absent the sole sidebar is free to fill.
        for index in range(self.workspace_splitter.count()):
            self.workspace_splitter.setStretchFactor(index, 0)
        config_index = self.workspace_splitter.indexOf(self.configuration_slot)
        review_index = self.workspace_splitter.indexOf(self.review_panel)
        if review_visible and review_index >= 0:
            self.workspace_splitter.setStretchFactor(review_index, 1)
        elif configuration_visible and config_index >= 0:
            self.workspace_splitter.setStretchFactor(config_index, 1)

        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not review_visible))
        QTimer.singleShot(0, self._apply_workspace_splitter_sizes)

    def _apply_workspace_splitter_sizes(self) -> None:
        """Apply stable splitter sizes after the outer window geometry settles."""
        configuration_visible = self.show_configuration_action.isChecked()
        review_visible = self.show_review_action.isChecked()
        if not self.workspace_splitter.isVisible():
            return
        if self.layout_mode in (3, 4):
            if configuration_visible and review_visible:
                self._apply_sidebar_width()
            return
        if not (configuration_visible and review_visible):
            return

        configuration_height = self._configuration_natural_height()
        total = max(0, self.workspace_splitter.height())
        review_height = max(170, total - configuration_height)
        if self.layout_mode == 1:
            self.workspace_splitter.setSizes([configuration_height, review_height])
        else:
            self.workspace_splitter.setSizes([review_height, configuration_height])

    def _sidebar_minimum_width(self) -> int:
        """Return a usable sidebar floor based on the real controls, not just the splitter."""
        controls = [
            *self.output_field_hosts,
            self.open_folder_button,
            self.choose_folder_button,
            self.clear_log_button,
            self.export_log_button,
        ]
        widest = SIDEBAR_MIN_WIDTH
        for control in controls:
            try:
                widest = max(widest, int(control.minimumSizeHint().width()) + 40)
            except RuntimeError:
                pass
        # Keep pathological labels/desktop metrics from making the sidebar enormous.
        return max(SIDEBAR_MIN_WIDTH, min(widest, 380))

    def _apply_sidebar_width(self) -> None:
        if (
            self.layout_mode not in (3, 4)
            or not self.configuration_slot.isVisible()
            or not self.review_panel.isVisible()
        ):
            return
        sidebar_min = self._sidebar_minimum_width()
        total = max(self.workspace_splitter.width(), self.sidebar_width + SIDEBAR_REVIEW_MIN_WIDTH)
        sidebar = max(sidebar_min, min(int(self.sidebar_width), max(sidebar_min, total - SIDEBAR_REVIEW_MIN_WIDTH)))
        review = max(SIDEBAR_REVIEW_MIN_WIDTH, total - sidebar)
        if self.layout_mode == 3:
            self.workspace_splitter.setSizes([sidebar, review])
        else:
            self.workspace_splitter.setSizes([review, sidebar])

    def _sidebar_splitter_moved(self, _pos: int, _index: int) -> None:
        if (
            self.layout_mode not in (3, 4)
            or not self.configuration_slot.isVisible()
            or not self.review_panel.isVisible()
        ):
            return
        sizes = self.workspace_splitter.sizes()
        if len(sizes) < 2:
            return
        sidebar = sizes[0] if self.layout_mode == 3 else sizes[1]
        if sidebar >= self._sidebar_minimum_width():
            self.sidebar_width = sidebar
            self._save_settings()

    def _review_index(self, key: str) -> int:
        widget = self.review_pages.get(key)
        return self.log_tabs.indexOf(widget) if widget is not None else -1

    def _review_tab_moved(self, _from: int, _to: int) -> None:
        order: list[str] = []
        for index in range(self.log_tabs.count()):
            widget = self.log_tabs.widget(index)
            for key, page in self.review_pages.items():
                if page is widget:
                    order.append(key)
                    break
        if len(order) == len(self.review_pages):
            self.review_tab_order = order
            self._save_settings()

    def _restore_review_tab_order(self) -> None:
        for target_index, key in enumerate(self.review_tab_order):
            current_index = self._review_index(key)
            if current_index >= 0 and current_index != target_index:
                self.log_tabs.tabBar().moveTab(current_index, target_index)

    def set_default_tab(self, key: str) -> None:
        if key not in self.review_pages:
            key = "results"
        self.default_tab_key = key
        self.default_tab_actions[key].setChecked(True)
        index = self._review_index(key)
        if index >= 0:
            self.log_tabs.setCurrentIndex(index)
        self._save_settings()

    def toggle_status_bar(self) -> None:
        self.statusBar().setVisible(self.show_status_action.isChecked())
        self._save_settings()
        QTimer.singleShot(0, lambda: self._update_adaptive_window_constraints(compact=not self.show_review_action.isChecked()))

    def _sync_download_toggle_button(self, running: bool) -> None:
        action = self.stop_action if running else self.start_action
        self.download_toggle_button.setDefaultAction(action)
        # Stateful Start/Stop is a single action button, never a menu button.
        self.download_toggle_button.setMenu(None)
        self.download_toggle_button.setPopupMode(QToolButton.ToolButtonPopupMode.DelayedPopup)
        if running:
            self.download_toggle_button.setToolTip("Stop Download (Shift+F5)")
            self.download_toggle_button.setAccessibleName("Stop Download")
        else:
            self.download_toggle_button.setToolTip("Start Download (F5)")
            self.download_toggle_button.setAccessibleName("Start Download")

    def toggle_subtitles(self) -> None:
        checked = self.subtitles_action.isChecked()
        self._set_combo_to_data(self.extras_combo, checked)
        self._save_settings()

    def _extras_choice_changed(self) -> None:
        if self._updating_output_controls:
            return
        checked = bool(self.extras_combo.currentData())
        if self.subtitles_action.isChecked() != checked:
            self.subtitles_action.setChecked(checked)
        self._save_settings()

    @staticmethod
    def _set_combo_to_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _sync_output_controls(self) -> None:
        """Populate dependent output controls without creating signal loops."""
        self._updating_output_controls = True
        try:
            self._set_combo_to_data(self.media_combo, self.media_mode)
            if hasattr(self, "media_output_actions"):
                action = self.media_output_actions.get(self.media_mode)
                if action is not None:
                    action.setChecked(True)
            self.format_combo.clear()
            if self.media_mode == "audio":
                self.format_combo.addItem("M4A", "m4a")
                self.format_combo.addItem("WebM / Opus", "webm")
                self._set_combo_to_data(self.format_combo, self.audio_format_choice)
                self.quality_combo.setEnabled(False)
                self.quality_combo.setToolTip("Audio Only uses the best native audio stream in the selected format")
            else:
                self.format_combo.addItem("MP4", "mp4")
                self.format_combo.addItem("WebM", "webm")
                self.format_combo.addItem("Auto", "auto")
                self._set_combo_to_data(self.format_combo, self.video_format_choice)
                self.quality_combo.setEnabled(True)
                self.quality_combo.setToolTip("Maximum video resolution; Best removes the resolution cap")
                self._set_combo_to_data(self.quality_combo, self.video_quality_choice)

            if hasattr(self, "format_output_actions"):
                selected_format = (
                    self.audio_format_choice if self.media_mode == "audio" else self.video_format_choice
                )
                for (mode, value), action in self.format_output_actions.items():
                    action.setVisible(mode == self.media_mode)
                    action.setChecked(mode == self.media_mode and value == selected_format)

            if hasattr(self, "quality_output_actions"):
                for value, action in self.quality_output_actions.items():
                    action.setChecked(value == self.video_quality_choice)
                self.quality_output_menu.setEnabled(self.media_mode == "video")

            subtitles_available = self.media_mode == "video"
            if not subtitles_available and self.subtitles_action.isChecked():
                self.subtitles_action.setChecked(False)
            self.subtitles_action.setEnabled(subtitles_available)
            if hasattr(self, "extras_combo"):
                self._set_combo_to_data(self.extras_combo, self.subtitles_action.isChecked())
                self.extras_combo.setEnabled(subtitles_available)
                if subtitles_available:
                    self.extras_combo.setToolTip(
                        "Choose whether creator-provided subtitles are downloaded"
                    )
                else:
                    self.extras_combo.setToolTip("Subtitles are unavailable for Audio Only output")
        finally:
            self._updating_output_controls = False

    def _media_mode_changed(self) -> None:
        if self._updating_output_controls:
            return
        value = str(self.media_combo.currentData() or "video")
        self.media_mode = value if value in {"video", "audio"} else "video"
        self._sync_output_controls()
        self._save_settings()

    def _set_media_mode_from_menu(self, value: str) -> None:
        self.media_mode = value if value in {"video", "audio"} else "video"
        self._sync_output_controls()
        self._save_settings()

    def _format_choice_changed(self) -> None:
        if self._updating_output_controls:
            return
        value = str(self.format_combo.currentData() or "")
        if self.media_mode == "audio":
            if value in {"m4a", "webm"}:
                self.audio_format_choice = value
        elif value in {"mp4", "webm", "auto"}:
            self.video_format_choice = value
        self._save_settings()

    def _set_format_from_menu(self, mode: str, value: str) -> None:
        if mode != self.media_mode:
            return
        if mode == "audio" and value in {"m4a", "webm"}:
            self.audio_format_choice = value
        elif mode == "video" and value in {"mp4", "webm", "auto"}:
            self.video_format_choice = value
        self._sync_output_controls()
        self._save_settings()

    def _quality_choice_changed(self) -> None:
        if self._updating_output_controls:
            return
        value = str(self.quality_combo.currentData() or "1080")
        if value in {"best", "1080", "720", "480"}:
            self.video_quality_choice = value
        self._save_settings()

    def _set_quality_from_menu(self, value: str) -> None:
        if value in {"best", "1080", "720", "480"}:
            self.video_quality_choice = value
        self._sync_output_controls()
        self._save_settings()

    def _sync_folder_display(self) -> None:
        if hasattr(self, "folder_display"):
            path_text = str(Path(self.download_folder).expanduser())
            sidebar = self.layout_mode in (3, 4)
            self.folder_display.setText(f"Current save path: {path_text}" if sidebar else path_text)
            self.folder_display.setToolTip(path_text)
            self.folder_display.setWordWrap(sidebar)

    def show_source_dialog(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(self._dialog_title("Source"))
        dialog.setMinimumWidth(520)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        label = QLabel("Insert video link:", dialog)
        label.setObjectName("workflowFieldLabel")
        layout.addWidget(label)

        source_edit = QLineEdit(dialog)
        source_edit.setPlaceholderText("https://www.youtube.com/watch?v=…")
        source_edit.setClearButtonEnabled(True)
        source_edit.setText(self.url_edit.text())
        source_edit.selectAll()
        layout.addWidget(source_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        source_edit.returnPressed.connect(dialog.accept)

        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.url_edit.setText(source_edit.text().strip())
            self.url_edit.setFocus()
            self._save_settings()

    # ---------- Files/logs ----------
    def choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            self._dialog_title("Choose Media Folder"),
            self.download_folder,
        )
        if folder:
            self.download_folder = folder
            self._sync_folder_display()
            self._refresh_download_tree()
            self._save_settings()

    def open_download_folder(self) -> None:
        target = Path(self.download_folder)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, self._dialog_title("Media Folder"), f"Cannot create the media folder:\n{exc}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def clear_log(self) -> None:
        self.log.clear()
        self.error_log.clear()
        self._reset_counts()
        self._close_session_log_stream()
        try:
            self._session_log_stream = tempfile.TemporaryFile(
                mode="w+", encoding="utf-8", newline="\n", buffering=1
            )
        except OSError:
            self._session_log_stream = None

    def _session_log_text(self) -> str:
        text = self.log.toPlainText()
        if self._session_log_stream is not None:
            try:
                self._session_log_stream.seek(0)
                text = self._session_log_stream.read()
            except (OSError, ValueError):
                text = self.log.toPlainText()
        return text

    def _export_text_log(self, text: str, default_name: str, dialog_name: str) -> None:
        default_path = Path(self.download_folder) / default_name
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            self._dialog_title(dialog_name),
            str(default_path),
            "Text Files (*.txt);;All Files (*)",
        )
        if not file_path:
            return
        try:
            Path(file_path).write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.critical(self, self._dialog_title(dialog_name), str(exc))
            return
        self.status_message.setText(f"{dialog_name} exported")

    def export_full_log_now(self) -> None:
        self._export_text_log(self._session_log_text(), EXPORTED_LOG_NAME, "Full Download Log")

    def export_error_log_now(self) -> None:
        text = self.error_log.toPlainText()
        if not text.strip():
            QMessageBox.information(
                self, self._dialog_title("Error Log"), "There are no errors in the current activity log."
            )
            return
        self._export_text_log(text, EXPORTED_ERROR_LOG_NAME, "Error Download Log")

    def toggle_automatic_full_export(self) -> None:
        self.automatic_full_export = self.automatic_full_export_action.isChecked()
        self._save_settings()

    def _automatic_export_session_log(self, job_folder: Path) -> None:
        if not self.automatic_full_export_action.isChecked():
            return
        target = job_folder / EXPORTED_LOG_NAME
        try:
            job_folder.mkdir(parents=True, exist_ok=True)
            self._append_log(f"INFO: Automatic full log export: {target}")
            target.write_text(self._session_log_text(), encoding="utf-8")
        except OSError as exc:
            self._append_log(f"ERROR: Automatic full log export failed — {exc}")

    def _create_job_folder(self) -> Path | None:
        download_root = Path(self.download_folder).expanduser()
        try:
            download_root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, self._dialog_title("Media Folder"), f"Cannot create the media folder:\n{exc}")
            return None
        job_folder = download_root / datetime.now().strftime("%Y%m%d-%H%M%S")
        try:
            job_folder.mkdir(parents=False, exist_ok=False)
        except FileExistsError:
            QMessageBox.warning(
                self,
                self._dialog_title("Job Folder"),
                "A job folder for this exact second already exists. Please wait one second and try again.",
            )
            return None
        except OSError as exc:
            QMessageBox.critical(self, self._dialog_title("Job Folder"), f"Cannot create the job folder:\n{exc}")
            return None
        return job_folder

    # ---------- Download ----------
    def start_download(self) -> None:
        if self.video_worker and self.video_worker.isRunning():
            return
        try:
            url = normalise_youtube_url(self.url_edit.text())
        except ValueError as exc:
            QMessageBox.warning(self, self._dialog_title("YouTube URL"), str(exc))
            self.url_edit.setFocus()
            self.url_edit.selectAll()
            return
        self.url_edit.setText(url)
        self._save_settings()
        format_choice = (
            self.audio_format_choice if self.media_mode == "audio" else self.video_format_choice
        )
        quality = "best" if self.media_mode == "audio" else self.video_quality_choice
        self._start_video_download(
            url,
            self.media_mode == "video" and self.subtitles_action.isChecked(),
            self.media_mode,
            format_choice,
            quality,
        )

    def stop_download(self) -> None:
        if self.video_worker and self.video_worker.isRunning():
            self.status_message.setText("Stopping download…")
            self.stop_action.setEnabled(False)
            self.download_toggle_button.setEnabled(False)
            self.video_worker.stop()

    def _start_video_download(
        self,
        url: str,
        subtitles: bool,
        media_mode: str,
        format_choice: str,
        quality: str,
    ) -> None:
        if self.video_worker and self.video_worker.isRunning():
            return
        job_folder = self._create_job_folder()
        if job_folder is None:
            return
        self.clear_log()
        self._refresh_download_tree()
        self._append_log(f"{APP_NAME} {APP_VERSION}")
        self._append_log(f"Job folder: {job_folder}")
        self._append_log(f"YouTube URL: {url}")
        self._append_log("Subtitles: creator-provided/all languages" if subtitles else "Subtitles: off")
        if media_mode == "audio":
            format_label = "M4A" if format_choice == "m4a" else "WebM / Opus"
            self._append_log(f"Output: Audio Only / {format_label} / Best native audio")
        else:
            format_label = {"mp4": "MP4", "webm": "WebM", "auto": "Auto"}.get(format_choice, format_choice)
            quality_label = "Best" if quality == "best" else f"up to {quality}p"
            self._append_log(f"Output: Video / {format_label} / {quality_label}")
        self._append_log("Transcoding: disabled (native streams; merge only when needed)")

        worker = VideoThread(
            url,
            str(job_folder),
            subtitles,
            media_mode,
            format_choice,
            quality,
            self,
        )
        self.video_worker = worker
        worker.log_line.connect(self._append_log)
        worker.progress.connect(self._update_video_progress)
        worker.finished.connect(self._video_worker_finished)
        self._set_video_running(True)
        self.busy_bar.setRange(0, 0)
        worker.start()

    def _update_video_progress(self, state: dict) -> None:
        status = str(state.get("status") or "")
        percent = state.get("percent")
        noun = "audio" if self.video_worker and self.video_worker.media_mode == "audio" else "video"
        if isinstance(percent, (int, float)) and percent >= 0:
            value = max(0, min(int(float(percent) * 10), 1000))
            self.busy_bar.setRange(0, 1000)
            self.busy_bar.setValue(value)
            self.status_message.setText(f"Downloading {noun}… {float(percent):.1f}%")
        elif status == "postprocessing":
            self.busy_bar.setRange(0, 0)
            self.status_message.setText(f"Finalising {noun}…")
        else:
            self.busy_bar.setRange(0, 0)
            self.status_message.setText(f"Downloading {noun}…")

    def _video_worker_finished(self) -> None:
        worker = self.video_worker
        if worker is None:
            return
        summary = worker.summary
        error_message = worker.error_message
        worker_folder = Path(worker.folder)
        self.video_worker = None
        self._set_video_running(False)
        worker.deleteLater()

        if self._close_when_worker_finishes:
            if error_message:
                self._append_log(f"ERROR: Download — {error_message}")
            else:
                self._append_log("INFO: Download stopped during application shutdown.")
            self._automatic_export_session_log(worker_folder)
            self._close_when_worker_finishes = False
            QTimer.singleShot(0, self.close)
            return

        if error_message:
            self._append_log(f"ERROR: Download — {error_message}")
            self.error_count.setText("Errors: 1")
            errors_index = self._review_index("errors")
            if errors_index >= 0:
                self.log_tabs.setTabText(errors_index, "Errors (1)")
            self.status_message.setText("Download failed")
            self._set_progress_idle()
            self._write_error_report(error_message, worker_folder)
            self._automatic_export_session_log(worker_folder)
            QMessageBox.critical(self, self._dialog_title("Download Failed"), error_message)
            self._refresh_download_tree()
            return
        if summary is None:
            self._append_log("ERROR: Download — worker finished without a result.")
            self.status_message.setText("Download failed")
            self._set_progress_idle()
            self._automatic_export_session_log(worker_folder)
            QMessageBox.critical(
                self,
                self._dialog_title("Download Failed"),
                "The downloader finished without returning a result.",
            )
            return

        files = [str(path) for path in summary.get("files", [])]
        media_mode = str(summary.get("media_mode") or "video")
        self.download_count.setText(f"Downloaded Files: {len(files)}")
        for path_text in files:
            path = Path(path_text)
            if path.suffix.lower() in {".vtt", ".srt", ".ass", ".ssa", ".lrc"}:
                prefix = "SUBTITLE"
            else:
                prefix = "AUDIO" if media_mode == "audio" else "VIDEO"
            self._append_log(f"{prefix}: {path}")

        if bool(summary.get("stopped")):
            self._append_log("INFO: Download stopped by user.")
            self.status_message.setText("Download stopped")
            self._set_progress_idle()
            self._refresh_download_tree()
            self._automatic_export_session_log(worker_folder)
            QMessageBox.information(
                self,
                self._dialog_title("Download Stopped"),
                f"The download was stopped. Completed files: {len(files)}.",
            )
            return

        self._append_log("INFO: Download finished successfully.")
        self.status_message.setText("Download finished")
        self._set_progress_finished()
        self._refresh_download_tree()
        self._automatic_export_session_log(worker_folder)
        title = str(summary.get("title") or ("Audio" if media_mode == "audio" else "Video"))
        folder = str(summary.get("output_dir") or self.download_folder)
        QMessageBox.information(
            self,
            self._dialog_title("Download Finished"),
            f"{title}\n\nDownloaded files: {len(files)}\n\nSaved in:\n{folder}",
        )

    def _write_error_report(self, message: str, job_folder: Path) -> None:
        try:
            root = Path(self.download_folder).expanduser().resolve(strict=False)
            target = job_folder.expanduser().resolve(strict=False)
            target.relative_to(root)
            target.mkdir(parents=True, exist_ok=True)
            (target / ERROR_REPORT_NAME).write_text(
                "Youlina downloader error\n" + message.strip() + "\n",
                encoding="utf-8",
            )
        except (OSError, ValueError):
            pass

    def _set_video_running(self, running: bool) -> None:
        self.start_action.setEnabled(not running)
        self.stop_action.setEnabled(running)
        self.choose_folder_action.setEnabled(not running)
        self.open_folder_action.setEnabled(not running)
        self.export_log_action.setEnabled(not running)
        self.source_action.setEnabled(not running)
        subtitles_available = (not running) and self.media_mode == "video"
        self.subtitles_action.setEnabled(subtitles_available)
        self.extras_combo.setEnabled(subtitles_available)
        self.media_combo.setEnabled(not running)
        self.format_combo.setEnabled(not running)
        self.quality_combo.setEnabled(not running and self.media_mode == "video")
        self.media_output_menu.setEnabled(not running)
        self.format_output_menu.setEnabled(not running)
        self.quality_output_menu.setEnabled(not running and self.media_mode == "video")
        self.url_edit.setEnabled(not running)
        self.download_toggle_button.setEnabled(True)
        self._sync_download_toggle_button(running)
        if running:
            noun = "audio" if self.media_mode == "audio" else "video"
            self.status_message.setText(f"Downloading {noun}…")

    def _set_progress_idle(self) -> None:
        self.busy_bar.setRange(0, 1)
        self.busy_bar.setValue(0)

    def _set_progress_finished(self) -> None:
        self.busy_bar.setRange(0, 1000)
        self.busy_bar.setValue(1000)

    # ---------- Help ----------
    def _dialog_title(self, text: str) -> str:
        return f"{text} — {APP_NAME}"

    def show_documentation(self) -> None:
        path = PROGRAM_DIR / "docs" / "VIDEO_DOWNLOADER.md"
        if path.is_file():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_github_repository(self) -> None:
        QDesktopServices.openUrl(QUrl(PROJECT_URL))

    def report_an_issue(self) -> None:
        QDesktopServices.openUrl(QUrl(PROJECT_URL + "/issues"))

    def show_about(self) -> None:
        """Pad-family About dialog with Youlina's official roundel."""
        dialog = QDialog(self)
        dialog.setWindowTitle(self._dialog_title("About"))
        dialog.setMinimumWidth(390)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(10)

        logo = QLabel(dialog)
        if ABOUT_LOGO.is_file():
            pixmap = QPixmap(str(ABOUT_LOGO)).scaled(
                112,
                112,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo.setPixmap(pixmap)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(logo)

        title = QLabel(f"<h2>{html.escape(APP_NAME)}</h2>", dialog)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        version = QLabel(f"Version {APP_VERSION}", dialog)
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(version)

        tagline = QLabel("<b>Friendly. Fast. Focused.</b>", dialog)
        tagline.setTextFormat(Qt.TextFormat.RichText)
        tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(tagline)

        description = QLabel(
            "Youlina is a standalone video downloader, born as a spin-off from Crawlindo downloader",
            dialog,
        )
        description.setWordWrap(True)
        description.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(description)

        details = QLabel(
            f'<a href="{PROJECT_URL}">github.com/pythoine/youlina</a><br>'
            "Built with Python, PyQt6 and yt-dlp.<br>"
            f"<b>Configuration:</b> {html.escape(str(self.config_file))}<br><br>"
            f'Copyright © 2026 Bruno Machado (<a href="{PROFILE_URL}">brunonlinespace</a>)<br>'
            "Licensed under the GNU General Public License v3 or later.",
            dialog,
        )
        details.setAlignment(Qt.AlignmentFlag.AlignCenter)
        details.setOpenExternalLinks(True)
        details.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        layout.addWidget(details)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()

    def show_keyboard_shortcuts(self) -> None:
        if self.shortcuts_dialog is not None:
            self.shortcuts_dialog.show()
            self.shortcuts_dialog.raise_()
            self.shortcuts_dialog.activateWindow()
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(self._dialog_title("Keyboard Shortcuts"))
        dialog.setWindowIcon(self.windowIcon())
        dialog.setModal(False)
        dialog.setMinimumWidth(500)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("<h3>Keyboard Shortcuts</h3>", dialog)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        def key_text(action: QAction, fallback: str = "—") -> str:
            value = action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
            return value or fallback

        rows = (
            ("<b>File</b>", ""),
            ("Open Media Folder", key_text(self.open_folder_action)),
            ("Choose Media Folder", key_text(self.choose_folder_action)),
            ("Exit", key_text(self.exit_action)),
            ("<br><b>View</b>", ""),
            ("Configuration", key_text(self.show_configuration_action)),
            ("Review", key_text(self.show_review_action)),
            ("Status Bar", key_text(self.show_status_action)),
            ("<br><b>Download</b>", ""),
            ("Source", key_text(self.source_action)),
            ("Start Download", key_text(self.start_action)),
            ("Stop Download", key_text(self.stop_action)),
            ("Clear This Log", key_text(self.clear_log_action)),
            ("Export Full Log Now", key_text(self.export_log_action)),
            ("Source field — start", "Enter / Return"),
            ("<br><b>Help</b>", ""),
            ("Documentation", key_text(self.documentation_action)),
            ("Keyboard Shortcuts", key_text(self.shortcuts_action)),
        )
        body = "<table cellspacing='4' cellpadding='2' width='100%'>"
        for label, shortcut in rows:
            body += f"<tr><td>{label}</td><td align='right'>{shortcut}</td></tr>"
        body += "</table>"
        shortcuts = QLabel(body, dialog)
        shortcuts.setTextFormat(Qt.TextFormat.RichText)
        shortcuts.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(shortcuts)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, parent=dialog)
        buttons.accepted.connect(dialog.close)
        layout.addWidget(buttons)
        dialog.finished.connect(lambda _result: setattr(self, "shortcuts_dialog", None))
        self.shortcuts_dialog = dialog
        dialog.show()

    # ---------- Inspector/settings ----------
    def _append_log(self, text: str) -> None:
        if self._session_log_stream is not None:
            try:
                self._session_log_stream.write(text + "\n")
            except (OSError, ValueError):
                self._close_session_log_stream()

        self.log.appendPlainText(text)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

        if text.startswith("ERROR:") or text.startswith("Fatal error:"):
            self.error_log.appendPlainText(text)
            self.error_log.verticalScrollBar().setValue(self.error_log.verticalScrollBar().maximum())

        if text.startswith(("VIDEO:", "AUDIO:", "SUBTITLE:")):
            _kind, _separator, path_text = text.partition(":")
            if path_text.strip():
                self._add_download_tree_path(Path(path_text.strip()))

    def _reset_counts(self) -> None:
        self.download_count.setText("Downloaded Files: 0")
        self.error_count.setText("Errors: 0")
        errors_index = self._review_index("errors")
        if errors_index >= 0:
            self.log_tabs.setTabText(errors_index, "Errors")

    def _custom_icon(self, name: str) -> QIcon:
        palette_colour = self.palette().color(self.backgroundRole())
        theme = "light" if palette_colour.lightness() >= 128 else "dark"
        candidate = ASSET_DIR / "ribbon-icons" / theme / f"{name}.svg"
        if candidate.is_file():
            return QIcon(str(candidate))
        fallback = ASSET_DIR / "ribbon-icons" / "light" / f"{name}.svg"
        return QIcon(str(fallback)) if fallback.is_file() else QIcon()

    def _harden_config_permissions(self) -> None:
        if os.name == "nt":
            return
        try:
            if self.config_directory.exists():
                self.config_directory.chmod(0o700)
            if self.config_file.exists():
                self.config_file.chmod(0o600)
        except OSError:
            pass

    def _close_session_log_stream(self) -> None:
        stream = self._session_log_stream
        self._session_log_stream = None
        if stream is None:
            return
        try:
            stream.flush()
        except (OSError, ValueError):
            pass
        try:
            stream.close()
        except (OSError, ValueError):
            pass

    def _restore_settings(self) -> None:
        self._restoring_settings = True
        last_url = self.settings.value("last_url", "")
        download_folder = self.settings.value("download_folder", str(DEFAULT_DOWNLOAD_FOLDER))
        default_tab = self.settings.value("default_tab", "results")
        review_tab_order = self.settings.value("review_tab_order", "results,errors,activity")
        subtitles = self.settings.value("download_subtitles", False)
        media_mode = self.settings.value("media_mode", "video")
        video_format = self.settings.value("video_format", "mp4")
        audio_format = self.settings.value("audio_format", "m4a")
        video_quality = self.settings.value("video_quality", "1080")
        show_configuration = self.settings.value("show_configuration", True)
        show_review = self.settings.value("show_review", True)
        show_status = self.settings.value("show_status", True)
        automatic_full_export = self.settings.value("automatic_full_export", False)
        layout_mode = self.settings.value("layout_mode", 1)
        sidebar_width = self.settings.value("sidebar_width", 320)
        geometry = self.settings.value("geometry")

        self.url_edit.setText(str(last_url or ""))
        self.download_folder = str(download_folder or self.download_folder)

        def as_bool(value: object, default: bool = False) -> bool:
            if isinstance(value, bool):
                return value
            if value is None:
                return default
            return str(value).strip().lower() in {"1", "true", "yes", "on"}

        self.subtitles_action.setChecked(as_bool(subtitles))
        self.media_mode = str(media_mode or "video")
        if self.media_mode not in {"video", "audio"}:
            self.media_mode = "video"
        self.video_format_choice = str(video_format or "mp4")
        if self.video_format_choice not in {"mp4", "webm", "auto"}:
            self.video_format_choice = "mp4"
        self.audio_format_choice = str(audio_format or "m4a")
        if self.audio_format_choice not in {"m4a", "webm"}:
            self.audio_format_choice = "m4a"
        self.video_quality_choice = str(video_quality or "1080")
        if self.video_quality_choice not in {"best", "1080", "720", "480"}:
            self.video_quality_choice = "1080"
        self._sync_output_controls()
        self.show_configuration_action.setChecked(as_bool(show_configuration, True))
        self.show_review_action.setChecked(as_bool(show_review, True))
        self.show_status_action.setChecked(as_bool(show_status, True))
        self.automatic_full_export = as_bool(automatic_full_export, False)
        self.automatic_full_export_action.setChecked(self.automatic_full_export)
        self.statusBar().setVisible(self.show_status_action.isChecked())
        try:
            self.layout_mode = max(1, min(int(layout_mode), 4))
        except (TypeError, ValueError):
            self.layout_mode = 1
        try:
            self.sidebar_width = max(SIDEBAR_MIN_WIDTH, int(sidebar_width))
        except (TypeError, ValueError):
            self.sidebar_width = 320
        self.layout_actions[self.layout_mode].setChecked(True)

        order_text = str(review_tab_order or "results,errors,activity")
        candidate_order = [part.strip().lower() for part in order_text.split(",") if part.strip()]
        if set(candidate_order) == {"results", "errors", "activity"} and len(candidate_order) == 3:
            self.review_tab_order = candidate_order
        else:
            self.review_tab_order = ["results", "errors", "activity"]
        self._restore_review_tab_order()
        # Restore the user's saved outer geometry before applying the internal
        # splitter/layout sizing. Applying the layout first can leave Top/Bottom
        # Configuration constrained by stale dimensions from the constructor.
        if geometry is not None:
            self.restoreGeometry(geometry)
        self.apply_layout_mode()

        default_text = str(default_tab or "results").strip().lower()
        if default_text not in self.review_pages:
            # Migrate the exp9 numeric preference without forcing the user to
            # reset their configuration file.
            try:
                legacy_index = max(0, min(int(default_tab), 2))
            except (TypeError, ValueError):
                legacy_index = 0
            default_text = ("results", "errors", "activity")[legacy_index]
        self.default_tab_key = default_text
        self.default_tab_actions[self.default_tab_key].setChecked(True)
        default_index = self._review_index(self.default_tab_key)
        if default_index >= 0:
            self.log_tabs.setCurrentIndex(default_index)

        self._sync_folder_display()
        self._refresh_download_tree()
        self._restoring_settings = False

    def _save_settings(self) -> None:
        if self._restoring_settings:
            return
        self.settings.setValue("last_url", self.url_edit.text().strip())
        self.settings.setValue("download_folder", self.download_folder.strip())
        self.settings.setValue("default_tab", self.default_tab_key)
        self.settings.setValue("review_tab_order", ",".join(self.review_tab_order))
        self.settings.setValue("download_subtitles", self.subtitles_action.isChecked())
        self.settings.setValue("media_mode", self.media_mode)
        self.settings.setValue("video_format", self.video_format_choice)
        self.settings.setValue("audio_format", self.audio_format_choice)
        self.settings.setValue("video_quality", self.video_quality_choice)
        self.settings.setValue("show_configuration", self.show_configuration_action.isChecked())
        self.settings.setValue("show_review", self.show_review_action.isChecked())
        self.settings.setValue("show_status", self.show_status_action.isChecked())
        self.settings.setValue("automatic_full_export", self.automatic_full_export_action.isChecked())
        self.settings.setValue("layout_mode", self.layout_mode)
        self.settings.setValue("sidebar_width", int(self.sidebar_width))
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.sync()
        self._harden_config_permissions()

    def _relative_parts(self, path: Path) -> tuple[str, ...] | None:
        try:
            root = Path(self.download_folder).expanduser().resolve(strict=False)
            resolved = path.expanduser().resolve(strict=False)
            relative = resolved.relative_to(root)
        except (OSError, ValueError):
            return None
        return tuple(relative.parts)

    @staticmethod
    def _format_size(size: int) -> str:
        units = ["B", "KiB", "MiB", "GiB", "TiB"]
        value = float(max(0, size))
        unit = units[0]
        for unit in units:
            if value < 1024 or unit == units[-1]:
                break
            value /= 1024.0
        return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"

    @staticmethod
    def _file_type_label(path: Path) -> str:
        if path.is_dir():
            return "Folder"
        suffix = path.suffix.lower()
        if suffix in {".vtt", ".srt", ".ass", ".ssa", ".lrc"}:
            return "Subtitle"
        if suffix in {".mp4", ".mkv", ".webm", ".mov", ".m4a", ".mp3", ".opus"}:
            return "Media"
        return suffix[1:].upper() if suffix.startswith(".") else "File"

    def _add_download_tree_path(self, path: Path) -> None:
        parts = self._relative_parts(path)
        if not parts:
            return
        parent = self.download_tree.invisibleRootItem()
        cumulative: list[str] = []
        for part in parts:
            cumulative.append(part)
            key = tuple(cumulative)
            item = self._download_tree_items.get(key)
            current_path = Path(self.download_folder, *cumulative)
            if item is None:
                item = QTreeWidgetItem(parent)
                item.setText(0, part)
                self._download_tree_items[key] = item
                parent.addChild(item)
            try:
                stat_result = current_path.stat()
            except OSError:
                parent = item
                continue
            is_dir = current_path.is_dir()
            item.setText(1, "" if is_dir else self._format_size(stat_result.st_size))
            item.setText(2, self._file_type_label(current_path))
            item.setText(3, datetime.fromtimestamp(stat_result.st_mtime).strftime("%Y-%m-%d %H:%M:%S"))
            parent = item
        if self.download_tree_filter.text().strip():
            self._apply_download_tree_filter()

    def _refresh_download_tree(self) -> None:
        self.download_tree.setSortingEnabled(False)
        self.download_tree.clear()
        self._download_tree_items.clear()
        root = Path(self.download_folder)
        if root.exists():
            try:
                paths = sorted(root.rglob("*"))
            except OSError:
                paths = []
            for path in paths:
                if path.is_dir() or not path.is_file():
                    continue
                if path.name in {ERROR_REPORT_NAME, EXPORTED_LOG_NAME}:
                    continue
                self._add_download_tree_path(path)
        self.download_tree.expandToDepth(1)
        self.download_tree.setSortingEnabled(True)
        self.download_tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        self._apply_download_tree_filter()

    def _apply_download_tree_filter(self) -> None:
        needle = self.download_tree_filter.text().strip().lower()
        root = self.download_tree.invisibleRootItem()
        for i in range(root.childCount()):
            self._filter_tree_item(root.child(i), needle)

    def _filter_tree_item(self, item: QTreeWidgetItem, needle: str) -> bool:
        matched_here = (
            any(needle in (item.text(column) or "").lower() for column in range(4))
            if needle
            else True
        )
        child_match = False
        for index in range(item.childCount()):
            child_match = self._filter_tree_item(item.child(index), needle) or child_match
        visible = matched_here or child_match
        item.setHidden(not visible)
        return visible

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API name
        self._save_settings()
        if self.video_worker and self.video_worker.isRunning():
            if self.video_worker.stop_event.is_set():
                self._close_when_worker_finishes = True
                self.status_message.setText("Stopping before exit…")
                event.ignore()
                return
            answer = QMessageBox.question(
                self,
                self._dialog_title("Operation in Progress"),
                "A download is still running. Stop it and exit when cleanup is complete?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._close_when_worker_finishes = True
            self.status_message.setText("Stopping before exit…")
            self.download_toggle_button.setEnabled(False)
            self.video_worker.stop()
            event.ignore()
            return
        self._close_session_log_stream()
        event.accept()


def _crash_diagnostic_path() -> Path:
    return CONFIG_DIRECTORY / CRASH_DIAGNOSTIC_NAME


def _record_unhandled_exception(exc_type, exc_value, exc_tb, *, context: str = "main thread") -> bool:
    path = _crash_diagnostic_path()
    try:
        CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", buffering=1) as stream:
            stream.write(f"\nUNHANDLED EXCEPTION [{datetime.now().isoformat(timespec='seconds')}] {context}\n")
            traceback.print_exception(exc_type, exc_value, exc_tb, file=stream)
        if os.name != "nt":
            try:
                path.chmod(0o600)
            except OSError:
                pass
    except OSError as exc:
        _write_console_line(f"Failed to save crash diagnostic to {path}: {exc}", error=True)
        return False
    _write_console_line(f"Unhandled exception logged to {path}", error=True)
    return True


def _install_crash_diagnostics() -> Path:
    """Capture Python exceptions and fatal-signal tracebacks for post-crash diagnosis."""
    global _FAULT_LOG_STREAM
    path = _crash_diagnostic_path()
    try:
        CONFIG_DIRECTORY.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                CONFIG_DIRECTORY.chmod(0o700)
            except OSError:
                pass
        _FAULT_LOG_STREAM = path.open("a", encoding="utf-8", buffering=1)
        _FAULT_LOG_STREAM.write(
            f"\n=== {APP_NAME} {APP_VERSION} session {datetime.now().isoformat(timespec='seconds')} pid={os.getpid()} ===\n"
        )
        faulthandler.enable(file=_FAULT_LOG_STREAM, all_threads=True)
    except (OSError, RuntimeError):
        _FAULT_LOG_STREAM = None

    def exception_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        _record_unhandled_exception(exc_type, exc_value, exc_tb)
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    def thread_exception_hook(args):
        _record_unhandled_exception(
            args.exc_type, args.exc_value, args.exc_traceback,
            context=f"Python thread {getattr(args.thread, 'name', '<unknown>')}",
        )
        threading.__excepthook__(args)

    sys.excepthook = exception_hook
    threading.excepthook = thread_exception_hook
    return path


def _mark_clean_diagnostic_exit(exit_code: int) -> None:
    global _FAULT_LOG_STREAM
    stream = _FAULT_LOG_STREAM
    if stream is None:
        return
    try:
        stream.write(f"CLEAN EXIT code={exit_code} {datetime.now().isoformat(timespec='seconds')}\n")
        stream.flush()
        faulthandler.disable()
        stream.close()
    except (OSError, RuntimeError):
        pass
    finally:
        _FAULT_LOG_STREAM = None


def _write_console_line(text: str, *, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    if stream is None:
        return
    stream.write(text + "\n")
    stream.flush()


def _run_video_dependency_smoke_test() -> int:
    capabilities = detect_video_capabilities()
    failed = []
    if not capabilities.yt_dlp_available:
        failed.append("yt-dlp")
    if not capabilities.yt_dlp_ejs_available:
        failed.append("yt-dlp-ejs")
    try:
        normalise_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    except ValueError:
        failed.append("YouTube URL validator")
    if failed:
        _write_console_line("Video smoke test failed: " + ", ".join(failed), error=True)
        return 2
    _write_console_line("Video smoke test passed.")
    return 0



def _run_stop_smoke_test() -> int:
    """Prove that an unresponsive isolated worker can be stopped promptly."""
    with tempfile.TemporaryDirectory(prefix="youlina-stop-smoke-") as temp_dir:
        job = Path(temp_dir) / "job"
        job.mkdir()
        stop_event = Event()
        if getattr(sys, "frozen", False):
            worker_command = [sys.executable, "--youlina-sleep-worker"]
        else:
            worker_command = [sys.executable, str(ROOT_ENTRY), "--youlina-sleep-worker"]

        def request_stop() -> None:
            time.sleep(0.20)
            stop_event.set()

        stopper = Thread(target=request_stop, daemon=True)
        stopper.start()
        started = time.monotonic()
        try:
            summary = download_youtube_video_isolated(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                job,
                stop_event=stop_event,
                _worker_command=worker_command,
            )
        except Exception as exc:
            _write_console_line(f"Stop smoke test failed: {exc}", error=True)
            return 2
        elapsed = time.monotonic() - started
        stopper.join(timeout=1)
        if not summary.stopped or elapsed >= 6.0:
            _write_console_line(f"Stop smoke test failed: stopped={summary.stopped}, elapsed={elapsed:.2f}s", error=True)
            return 2
    _write_console_line("Stop smoke test passed.")
    return 0


def _run_gui_smoke_test(app: QApplication) -> int:
    window = YoulinaWindow()
    window.show()
    # Smoke checks must not depend on a developer/user's saved layout and must
    # not rewrite their preferences merely because the smoke mode was invoked.
    window._restoring_settings = True
    window.show_configuration_action.setChecked(True)
    window.show_review_action.setChecked(True)
    window.layout_mode = 1
    window.layout_actions[1].setChecked(True)
    window.apply_layout_mode()
    window._restoring_settings = False
    app.processEvents()
    checks = {
        "window title": window.windowTitle() == APP_NAME,
        "three inspector tabs": window.log_tabs.count() == 3,
        "results tab": window._review_index("results") >= 0,
        "errors tab": window._review_index("errors") >= 0,
        "activity tab": window._review_index("activity") >= 0,
        "review heading": window.review_heading.text() == "<b>REVIEW</b>",
        "review movable": window.log_tabs.isMovable(),
        "review visibility action": window.show_review_action.isCheckable(),
        "configuration shortcut": window.show_configuration_action.shortcut().toString()
        == QKeySequence("Ctrl+Alt+C").toString(),
        "review shortcut": window.show_review_action.shortcut().toString()
        == QKeySequence("Ctrl+Alt+R").toString(),
        "status shortcut": window.show_status_action.shortcut().toString()
        == QKeySequence("Ctrl+Alt+S").toString(),
        "source shortcut": window.source_action.shortcut().toString()
        == QKeySequence("Ctrl+S").toString(),
        "target placeholder": window.url_edit.placeholderText().startswith("https://www.youtube.com/"),
        "media selector": window.media_combo.currentData() in {"video", "audio"},
        "format selector": window.format_combo.currentData() in {"mp4", "webm", "auto", "m4a"},
        "quality selector": window.quality_combo.currentData() in {"best", "1080", "720", "480"},
        "configuration splitter": window.workspace_splitter.objectName() == "configurationReviewSplitter",
        "source fixed outside splitter": window.workspace_splitter.indexOf(window.source_section) == -1,
        "action fixed outside splitter": window.workspace_splitter.indexOf(window.action_section) == -1,
        "configuration movable": window.workspace_splitter.indexOf(window.configuration_slot) >= 0,
        "four layouts": len(window.layout_actions) == 4,
        "configuration visibility action": window.show_configuration_action.isCheckable(),
        "top configuration heading": window.configuration_heading.isVisible(),
        "top output heading hidden": not window.output_heading.isVisible(),
        "top save heading hidden": not window.destination_heading.isVisible(),
        "top save field label": window.destination_field_label.isVisible(),
        "top save path label": window.destination_field_label.text() == "Current save path:",
        "top path is label": isinstance(window.folder_display, QLabel),
        "top path no sidebar prefix": not window.folder_display.text().startswith("Current save path:"),
        "top save buttons inline": window.destination_buttons_layout.direction() == QBoxLayout.Direction.LeftToRight,
        "top logs hidden": not window.logs_section.isVisible(),
        "top configuration direct": window.configuration_scroll.widget() is None
        and window.configuration_panel.parent() is window.configuration_slot,
        "top configuration no scroll": not window.configuration_scroll.isVisible(),
        "top two-row sections": window.configuration_sections_layout.direction()
        == QBoxLayout.Direction.TopToBottom,
        "top output controls horizontal": window.output_controls_layout.direction()
        == QBoxLayout.Direction.LeftToRight,
        "extras dropdown": window.extras_combo.currentData() in {False, True},
        "source menu first": window.download_menu.actions()[0] is window.source_action,
        "download menu log order": window.download_menu.actions().index(window.clear_log_action)
        < window.download_menu.actions().index(window.export_download_logs_menu.menuAction()),
        "full log export submenu": window.export_log_action in window.export_download_logs_menu.actions(),
        "progress heading": window.progress_heading.text() == "<b>PROGRESS</b>",
        "bottom action order": window.progress_controls_layout.indexOf(window.busy_bar)
        < window.progress_controls_layout.indexOf(window.download_toggle_button),
        "source top policy": window.source_section.sizePolicy().verticalPolicy()
        == QSizePolicy.Policy.Maximum,
        "progress bottom policy": window.action_section.sizePolicy().verticalPolicy()
        == QSizePolicy.Policy.Maximum,
        "media folder labels": window.open_folder_action.text() == "Open Media Folder"
        and window.choose_folder_action.text() == "Choose Media Folder…",
    }

    # Left/Right must be genuine top-aligned sidebars with OUTPUT then SAVE TO,
    # and no CONFIGURATION heading. Exercise the reflow rather than only
    # checking static declarations.
    window._restoring_settings = True
    window.layout_mode = 3
    window.layout_actions[3].setChecked(True)
    window.apply_layout_mode()
    window._restoring_settings = False
    app.processEvents()
    checks.update({
        "sidebar horizontal splitter": window.workspace_splitter.orientation() == Qt.Orientation.Horizontal,
        "sidebar configuration heading hidden": not window.configuration_heading.isVisible(),
        "sidebar output heading": window.output_heading.isVisible(),
        "sidebar save heading": window.destination_heading.isVisible(),
        "sidebar save field label hidden": not window.destination_field_label.isVisible(),
        "sidebar current path prefix": window.folder_display.text().startswith("Current save path:"),
        "sidebar path wraps": window.folder_display.wordWrap(),
        "sidebar save buttons stacked": window.destination_buttons_layout.direction()
        == QBoxLayout.Direction.TopToBottom,
        "sidebar logs heading": window.logs_section.isVisible()
        and window.logs_heading.text() == "<b>LOGS</b>",
        "sidebar sections vertical": window.configuration_sections_layout.direction()
        == QBoxLayout.Direction.TopToBottom,
        "sidebar output vertical": window.output_controls_layout.direction()
        == QBoxLayout.Direction.TopToBottom,
        "sidebar top alignment": bool(
            window.configuration_layout.alignment() & Qt.AlignmentFlag.AlignTop
        ),
    })

    window._restoring_settings = True
    window._set_media_mode_from_menu("audio")
    window._restoring_settings = False
    app.processEvents()
    checks.update({
        "audio subtitles action disabled": not window.subtitles_action.isEnabled(),
        "audio extras disabled": not window.extras_combo.isEnabled(),
        "audio subtitles forced off": not window.subtitles_action.isChecked(),
    })

    failed = [name for name, ok in checks.items() if not ok]
    window.close()
    app.processEvents()
    if failed:
        _write_console_line("GUI smoke test failed: " + ", ".join(failed), error=True)
        return 2
    _write_console_line("GUI smoke test passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--youlina-worker" in args:
        index = args.index("--youlina-worker")
        worker_args = args[index + 1:index + 4]
        if len(worker_args) != 3:
            return 2
        return video_worker_process_main(*worker_args)
    if "--youlina-sleep-worker" in args:
        time.sleep(30)
        return 0
    if "--youlina-stop-smoke-test" in args:
        return _run_stop_smoke_test()
    if "--version" in args:
        _write_console_line(f"{APP_NAME} {APP_VERSION}")
        return 0
    if "--youlina-video-smoke-test" in args:
        return _run_video_dependency_smoke_test()
    smoke_test = "--youlina-smoke-test" in args
    qt_args = [sys.argv[0]] + [arg for arg in args if arg != "--youlina-smoke-test"]
    app = QApplication(qt_args)
    _install_crash_diagnostics()
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(ORGANISATION)
    app.setDesktopFileName(DESKTOP_ID)
    if APP_ICON.is_file():
        app.setWindowIcon(QIcon(str(APP_ICON)))
    if smoke_test:
        return _run_gui_smoke_test(app)
    window = YoulinaWindow()
    window.show()
    exit_code = app.exec()
    _mark_clean_diagnostic_exit(exit_code)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
