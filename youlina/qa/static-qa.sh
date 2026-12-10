#!/usr/bin/env bash
set -Eeuo pipefail

PROGRAM_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
ROOT="$(cd -- "$PROGRAM_DIR/.." && pwd -P)"
CACHE="$(mktemp -d)"
trap 'rm -rf "$CACHE"' EXIT

PYTHONPYCACHEPREFIX="$CACHE" python3 -m py_compile \
    "$ROOT/main.py" \
    "$PROGRAM_DIR/__init__.py" \
    "$PROGRAM_DIR/config_migration.py" \
    "$PROGRAM_DIR/youlina.py" \
    "$PROGRAM_DIR/video_downloader.py" \
    "$PROGRAM_DIR/qa/test-video-downloader.py" \
    "$PROGRAM_DIR/qa/test-crash-diagnostics.py" \
    "$PROGRAM_DIR/qa/test-config-migration.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$PROGRAM_DIR/qa/test-video-downloader.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$PROGRAM_DIR/qa/test-crash-diagnostics.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$PROGRAM_DIR/qa/test-config-migration.py"

# Canonical Universal outer tree.
mapfile -t outer < <(find "$ROOT" -mindepth 1 -maxdepth 1 ! -name '__pycache__' -printf '%f\n' | sort)
expected=(README.md main.py suite-pythoine-component.json youlina)
[[ "${outer[*]}" == "${expected[*]}" ]] || {
    printf 'Unexpected outer tree: %s\n' "${outer[*]}" >&2
    exit 1
}

# Identity and version.
grep -Fq 'APP_NAME = "Youlina"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'APP_ID = "youlina"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'APP_VERSION = "0.2.8"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'DESKTOP_ID = "io.github.brunonlinespace.youlina"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'PROJECT_URL = "https://github.com/pythoine/youlina"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'github.com/pythoine/youlina</a><br>' "$PROGRAM_DIR/youlina.py"
grep -Fq 'DEFAULT_DOWNLOAD_FOLDER = Path.home() / "Downloads" / APP_NAME' "$PROGRAM_DIR/youlina.py"
grep -Fq 'CONFIG_DIRECTORY = Path.home() / ".config" / ORGANISATION / APP_ID' "$PROGRAM_DIR/youlina.py"
grep -Fq 'LEGACY_CONFIG_DIRECTORY = Path.home() / ".config" / ORGANISATION / "youlindo"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'LEGACY_CONFIG_FILE = LEGACY_CONFIG_DIRECTORY / "youlindo.conf"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'migrate_legacy_config(CONFIG_FILE, LEGACY_CONFIG_FILE)' "$PROGRAM_DIR/youlina.py"
[[ -f "$PROGRAM_DIR/config_migration.py" ]]
[[ -f "$PROGRAM_DIR/qa/test-config-migration.py" ]]

[[ -f "$ROOT/suite-pythoine-component.json" ]]
[[ ! -e "$PROGRAM_DIR/youlina.json" ]]
[[ -f "$PROGRAM_DIR/__init__.py" ]]
python3 - "$ROOT/suite-pythoine-component.json" "$ROOT" <<'PY'
import json, sys
from pathlib import Path
manifest=Path(sys.argv[1])
root=Path(sys.argv[2])
m=json.loads(manifest.read_text(encoding='utf-8'))
assert m == {
    'id':'youlina',
    'name':'Youlina',
    'version':'0.2.8',
    'publisher_id':'brunonlinespace',
    'portable_command':['main.py'],
    'icon':'youlina/assets/branding/youlina-icon-master-1024.png',
    'description':'Standalone graphical downloader for direct single-video YouTube URLs using yt-dlp.',
    'repository':'https://github.com/pythoine/youlina',
    'desktop_id':'io.github.brunonlinespace.youlina',
    'appstream_id':'io.github.brunonlinespace.youlina',
    'component_kind':'extension',
    'capabilities':{'routing':False,'open':False,'create':False},
    'extensions':[],
}
icon=root / m['icon']
assert icon.is_file(), icon
assert icon.suffix.lower() == '.png'
PY

# Universal canonical entry contract: root main is the real importable analysis entry.
grep -Fq 'from youlina.youlina import main as application_main' "$ROOT/main.py"
! grep -Fq 'runpy' "$ROOT/main.py"
grep -Fq 'if __name__ == "__main__":' "$ROOT/main.py"
grep -Fq 'return application_main(args)' "$ROOT/main.py"
grep -Fq 'from .video_downloader import (' "$PROGRAM_DIR/youlina.py"
grep -Fq 'ROOT_ENTRY = SOURCE_ROOT / "main.py"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'worker_entrypoint=ROOT_ENTRY' "$PROGRAM_DIR/youlina.py"
grep -Fq 'str(ROOT_ENTRY), "--youlina-sleep-worker"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'Path(__file__).resolve().parent.parent / "main.py"' "$PROGRAM_DIR/video_downloader.py"

# Requested About wording and Pad-family geometry.
grep -Fq 'Youlina is a standalone video downloader, born as a spin-off from Crawlindo downloader' "$PROGRAM_DIR/youlina.py"
grep -Fq 'layout.setContentsMargins(24, 22, 24, 18)' "$PROGRAM_DIR/youlina.py"
grep -Fq '112,' "$PROGRAM_DIR/youlina.py"
grep -Fq 'tagline = QLabel("<b>Friendly. Fast. Focused.</b>", dialog)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'tagline.setTextFormat(Qt.TextFormat.RichText)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)' "$PROGRAM_DIR/youlina.py"
grep -Fq '<b>Configuration:</b>' "$PROGRAM_DIR/youlina.py"
grep -Fq 'Copyright © 2026 Bruno Machado (<a href="{PROFILE_URL}">brunonlinespace</a>)<br>' "$PROGRAM_DIR/youlina.py"
! grep -Fq '<b>Preferences:</b>' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'github.com/brunonlinespace</a>]</' "$PROGRAM_DIR/youlina.py"

# Fixed zones remain: SOURCE first, configurable/review workspace middle,
# Progress + Start/Stop fixed immediately above the status bar.
grep -Fq 'self.source_section, 0, Qt.AlignmentFlag.AlignTop' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.main_layout.addWidget(self.workspace_splitter, 1)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.action_section, 0, Qt.AlignmentFlag.AlignBottom' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.workspace_splitter.setObjectName("configurationReviewSplitter")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_scroll = QScrollArea' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_slot.setObjectName("configurationSlot")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _set_configuration_container(self, sidebar: bool)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_scroll.takeWidget()' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_scroll.setVerticalScrollBarPolicy(' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_scroll.verticalScrollBar().rangeChanged.connect(' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _configuration_scroll_range_changed(self, minimum: int, maximum: int) -> None:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _sync_configuration_scrollbar_reserve(self, scrollbar_needed: bool | None = None) -> None:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'QStyle.PixelMetric.PM_ScrollBarExtent' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_layout.setContentsMargins(8, 6, 8 + reserve, 8)' "$PROGRAM_DIR/youlina.py"
grep -Fq '_section_heading("SOURCE"' "$PROGRAM_DIR/youlina.py"
grep -Fq '_section_heading("REVIEW"' "$PROGRAM_DIR/youlina.py"
! grep -Fq '_section_heading("WORKFLOW"' "$PROGRAM_DIR/youlina.py"

# Independently hideable Configuration and Review with requested shortcuts.
grep -Fq '"Configuration", self.toggle_configuration, "Ctrl+Alt+C", checkable=True' "$PROGRAM_DIR/youlina.py"
grep -Fq '"Review", self.toggle_review, "Ctrl+Alt+R", checkable=True' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.settings.setValue("show_configuration"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.settings.setValue("show_review"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.workspace_splitter.setVisible(workspace_visible)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.show_status_action = self._action("Status Bar", self.toggle_status_bar, "Ctrl+Alt+S", checkable=True)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.source_action = self._action("Source…", self.show_source_dialog, "Ctrl+S")' "$PROGRAM_DIR/youlina.py"

# Keyboard Shortcuts dialog mirrors Crawlindo's grouped menu-oriented presentation.
grep -Fq 'dialog.setMinimumWidth(500)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'layout.setContentsMargins(20, 18, 20, 16)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'title = QLabel("<h3>Keyboard Shortcuts</h3>", dialog)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'QKeySequence.SequenceFormat.NativeText' "$PROGRAM_DIR/youlina.py"
grep -Fq '("<b>File</b>", "")' "$PROGRAM_DIR/youlina.py"
grep -Fq '("<br><b>View</b>", "")' "$PROGRAM_DIR/youlina.py"
grep -Fq '("<br><b>Download</b>", "")' "$PROGRAM_DIR/youlina.py"
grep -Fq '("Source field — start", "Enter / Return")' "$PROGRAM_DIR/youlina.py"
grep -Fq '("<br><b>Help</b>", "")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'body = "<table cellspacing='"'"'4'"'"' cellpadding='"'"'2'"'"' width='"'"'100%'"'"'>"' "$PROGRAM_DIR/youlina.py"
grep -Fq '<td align='"'"'right'"'"'>' "$PROGRAM_DIR/youlina.py"
[[ -f "$PROGRAM_DIR/docs/EXP18_SHORTCUTS_DIALOG_AUDIT.md" ]]

grep -Fq 'source_hint = QLabel("Insert video link:"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'class YouTubeLinkEdit(QLineEdit):' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def dropEvent(self, event)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.setAcceptDrops(True)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _update_adaptive_window_constraints' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.setMinimumSize(int(minimum_width), int(max(220, minimum_h)))' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _normalise_primary_control_sizes' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def showEvent(self, event)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'QTimer.singleShot(0, self._finalize_initial_layout_geometry)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _finalize_initial_layout_geometry(self)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'widget.ensurePolished()' "$PROGRAM_DIR/youlina.py"
grep -Fq 'layout.invalidate()' "$PROGRAM_DIR/youlina.py"

# Review tabs: user-draggable, order persisted by semantic key rather than index.
grep -Fq 'self.log_tabs.setMovable(True)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.log_tabs.tabBar().tabMoved.connect(self._review_tab_moved)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.settings.setValue("review_tab_order", ",".join(self.review_tab_order))' "$PROGRAM_DIR/youlina.py"
grep -Fq '"results": self.results_page' "$PROGRAM_DIR/youlina.py"
grep -Fq '"errors": self.error_log' "$PROGRAM_DIR/youlina.py"
grep -Fq '"activity": self.log' "$PROGRAM_DIR/youlina.py"

# Layout system: Top/Bottom use a natural-height, non-scrolling CONFIGURATION
# with two stacked rows (output then saving); sidebars expose OUTPUT, SAVING
# and LOGS, always top-aligned and scrollable.
for label in \
    'Configuration — Top' \
    'Configuration — Bottom' \
    'Configuration — Left Sidebar' \
    'Configuration — Right Sidebar'; do
    grep -Fq "$label" "$PROGRAM_DIR/youlina.py"
done
grep -Fq 'self.configuration_heading.setVisible(not sidebar)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.output_heading.setVisible(sidebar)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.destination_heading.setVisible(sidebar)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.destination_heading.setText("<b>SAVING</b>")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.logs_section.setVisible(sidebar)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'section_direction = QBoxLayout.Direction.TopToBottom' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_scroll.hide()' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_slot.setMaximumHeight(config_height)' "$PROGRAM_DIR/youlina.py"
grep -Fq '_section_heading("LOGS"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_layout.setAlignment(Qt.AlignmentFlag.AlignTop)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_sections_layout.setAlignment(Qt.AlignmentFlag.AlignTop)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.output_controls_layout.setAlignment(Qt.AlignmentFlag.AlignTop)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.source_section.setSizePolicy(' "$PROGRAM_DIR/youlina.py"
grep -Fq 'source_layout.setAlignment(Qt.AlignmentFlag.AlignTop)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.progress_heading = self._section_heading("PROGRESS"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'action_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.progress_controls_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_layout.addStretch(1)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.main_layout.setStretchFactor(self.workspace_splitter, 1 if workspace_visible else 0)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.review_panel.setMinimumHeight(0 if sidebar or not review_visible else 170)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _configuration_natural_height(self) -> int:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _apply_workspace_splitter_sizes(self) -> None:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'review_height = max(170, total - configuration_height)' "$PROGRAM_DIR/youlina.py"
[[ -f "$PROGRAM_DIR/docs/EXP15_WORKSPACE_GEOMETRY_AUDIT.md" ]]
[[ -f "$PROGRAM_DIR/docs/EXP16_SIDEBAR_SCROLLBAR_GUTTER_AUDIT.md" ]]

# Compact output controls and non-input Save To path.
grep -Fq 'self.extras_combo = QComboBox' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.extras_combo.addItem("Without Subtitles", False)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.extras_combo.addItem("With Subtitles", True)' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'subtitles_checkbox' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.destination_field_label = QLabel("Current save path:"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.folder_display = QLabel' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'self.folder_display = QLineEdit' "$PROGRAM_DIR/youlina.py"
grep -Fq 'f"Current save path: {path_text}" if sidebar else path_text' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.folder_display.setWordWrap(sidebar)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.folder_display.setMaximumHeight(16777215)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'QBoxLayout.Direction.TopToBottom if sidebar else QBoxLayout.Direction.LeftToRight' "$PROGRAM_DIR/youlina.py"

# Sidebar LOGS mirrors clear plus the Export Download Logs submenu.
grep -Fq 'self.clear_log_button.setDefaultAction(self.clear_log_action)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.export_log_button.setText("Export Download Logs")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.export_log_button.setMenu(self.export_download_logs_menu)' "$PROGRAM_DIR/youlina.py"

# Log workflow and persistent automatic full export.
grep -Fq 'self.clear_log_action = self._action("Clear This Log"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.export_download_logs_menu = self.download_menu.addMenu("Export Download Logs")' "$PROGRAM_DIR/youlina.py"
grep -Fq '"Automatic Full Export", self.toggle_automatic_full_export, checkable=True' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.export_log_action = self._action("Export Full Log Now…"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.export_error_log_action = self._action("Export Error Log Now…"' "$PROGRAM_DIR/youlina.py"
# Menu icon ownership: parent export submenu carries the prior error-export/save-as icon; children are text-only.
grep -Fq 'self.export_download_logs_menu.setIcon(self._custom_icon("save-as"))' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.source_action.setIcon(self._custom_icon("insert-link"))' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'self.export_log_action.setIcon' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'self.export_error_log_action.setIcon' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.settings.setValue("automatic_full_export"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'target.write_text(self._session_log_text(), encoding="utf-8")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'text = self.error_log.toPlainText()' "$PROGRAM_DIR/youlina.py"

# Download menu must be a complete compact workflow mirror.
python3 - "$PROGRAM_DIR/youlina.py" <<'PYMENU'
from pathlib import Path
import sys
s=Path(sys.argv[1]).read_text(encoding='utf-8')
menu=s[s.index('    def _make_download_menu'):s.index('    def _make_help_menu')]
assert menu.index('self.download_menu.addAction(self.source_action)') < menu.index('self.download_menu.addSeparator()')
for token in ('addMenu("Media Output")', 'addMenu("Format Output")', 'addMenu("Quality Output")'):
    assert token in menu, token
assert menu.index('self.media_output_menu.addSeparator()') < menu.index('self.media_output_menu.addAction(self.subtitles_action)')
assert menu.index('self.download_menu.addAction(self.clear_log_action)') < menu.index('self.export_download_logs_menu = self.download_menu.addMenu("Export Download Logs")')
assert menu.index('self.export_download_logs_menu.addAction(self.automatic_full_export_action)') < menu.index('self.export_download_logs_menu.addSeparator()') < menu.index('self.export_download_logs_menu.addAction(self.export_log_action)') < menu.index('self.export_download_logs_menu.addAction(self.export_error_log_action)')
file_menu=s[s.index('    def _make_file_menu'):s.index('    def _make_view_menu')]
assert 'self.file_menu.addAction(self.export_log_action)' not in file_menu
build=s[s.index('    def _build_workflow_panel'):s.index('    def _build_log_panel')]
assert build.index('self.busy_bar = QProgressBar') < build.index('self.download_toggle_button = QToolButton')
assert build.index('self.configuration_sections_layout.addWidget(self.destination_section') < build.index('self.configuration_sections_layout.addWidget(self.logs_section')
PYMENU

# Output preset defaults/persistence and menu<->combo synchronization.
grep -Fq 'self.media_mode = "video"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.video_format_choice = "mp4"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.audio_format_choice = "m4a"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.video_quality_choice = "1080"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.media_combo.addItem("Audio Only", "audio")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.format_combo.addItem("WebM / Opus", "webm")' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.quality_combo.setEnabled(False)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'subtitles_available = self.media_mode == "video"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.subtitles_action.setEnabled(subtitles_available)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.extras_combo.setEnabled(subtitles_available)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.media_mode == "video" and self.subtitles_action.isChecked()' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _set_media_mode_from_menu' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _set_format_from_menu' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _set_quality_from_menu' "$PROGRAM_DIR/youlina.py"
for key in media_mode video_format audio_format video_quality; do
    grep -Fq "self.settings.setValue(\"$key\"" "$PROGRAM_DIR/youlina.py"
done

# Deterministic Stop/shutdown hardening retained.
grep -Fq 'download_youtube_video_isolated(' "$PROGRAM_DIR/youlina.py"
grep -Fq 'video_worker_process_main' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def download_youtube_video_isolated(' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'def _terminate_process_tree(' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'Stop requested; terminating the isolated download process' "$PROGRAM_DIR/video_downloader.py"
grep -Fq -- '--youlina-worker' "$PROGRAM_DIR/youlina.py"
grep -Fq -- '--youlina-stop-smoke-test' "$PROGRAM_DIR/youlina.py"
grep -Fq -- '--youlina-worker' "$PROGRAM_DIR/video_downloader.py"
! grep -Fq -- '--youlindo-worker' "$PROGRAM_DIR/youlina.py"
! grep -Fq -- '--youlindo-worker' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'ERROR_REPORT_NAME = f"{APP_ID}-errors.txt"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'EXPORTED_LOG_NAME = f"{APP_ID}-download-log.txt"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'EXPORTED_ERROR_LOG_NAME = f"{APP_ID}-error-log.txt"' "$PROGRAM_DIR/youlina.py"

# Core downloader hardening retained.
grep -Fxq 'yt-dlp[default]==2026.10.21' "$PROGRAM_DIR/requirements.txt"
grep -Fq 'noplaylist' "$PROGRAM_DIR/video_downloader.py"
! grep -Fq '"max_downloads"' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"usenetrc": False' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"remote_components": []' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'MAX_VIDEO_BYTES = 20 * 1024 * 1024 * 1024' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'TRANSIENT_DOWNLOAD_ATTEMPTS = 3' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"continuedl": True' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"retries": 10' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 're-extracting YouTube media URLs and resuming partial data where possible' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'Youlina 0.2.8' "$PROGRAM_DIR/video_downloader.py"

# Native format selection only: no codec-transcoding postprocessors.
grep -Fq 'f"bv*[ext=mp4]{quality_filter}+ba[ext=m4a]/b[ext=mp4]{quality_filter}"' "$PROGRAM_DIR/video_downloader.py"
grep -Fq 'f"bv*[ext=webm]{quality_filter}+ba[ext=webm]/b[ext=webm]{quality_filter}"' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"ba[ext=m4a]/ba[acodec^=mp4a]"' "$PROGRAM_DIR/video_downloader.py"
grep -Fq '"ba[ext=webm][acodec=opus]/ba[acodec=opus]/ba[ext=webm]"' "$PROGRAM_DIR/video_downloader.py"
! grep -Fq 'FFmpegExtractAudio' "$PROGRAM_DIR/video_downloader.py"
! grep -Fq 'VideoConvertor' "$PROGRAM_DIR/video_downloader.py"

# Portable environment reuse: persistent venv -> local .venv -> system python3.
PORTABLE="$PROGRAM_DIR/portable/run-youlina.sh"
grep -Fq 'brunonlinespace/youlina/venv' "$PORTABLE"
grep -Fq 'YOULINA_VENV' "$PORTABLE"
grep -Fq '${ROOT}/.venv/bin/python' "$PORTABLE"
python3 - "$PORTABLE" <<'PYPORTABLE'
from pathlib import Path
import sys
s=Path(sys.argv[1]).read_text(encoding='utf-8')
persistent=s.index('if [ -x "$PERSISTENT_PYTHON" ]')
local=s.index('elif [ -x "$LOCAL_PYTHON" ]')
system=s.index('elif command -v python3')
assert persistent < local < system
PYPORTABLE

# Assets and source-only distribution policy.
for size in 16 22 24 32 48 64 128 256 512 1024; do
    [[ -f "$PROGRAM_DIR/assets/hicolor/${size}x${size}/apps/youlina.png" ]]
done
[[ -f "$PROGRAM_DIR/assets/branding/youlina-logo-master.png" ]]
[[ -f "$PROGRAM_DIR/assets/branding/youlina-icon-master-1024.png" ]]
[[ -f "$PROGRAM_DIR/assets/branding/youlina.ico" ]]
[[ ! -e "$PROGRAM_DIR/packaging" ]]
[[ ! -e "$PROGRAM_DIR/windows" ]]
[[ ! -e "$ROOT/youlindo" ]]
[[ -f "$ROOT/README.md" ]]
[[ ! -e "$PROGRAM_DIR/README.md" ]]
[[ -f "$PROGRAM_DIR/docs/README-0.2.5-internal.md" ]]
[[ "$(sha256sum "$PROGRAM_DIR/docs/README-0.2.5-internal.md" | awk '{print $1}')" == 'fbfca94da2c6fb489949f562481a7fdeb016ab6641bc67d6611dd532734bf4bc' ]]
grep -Fq '<a href="https://github.com/pythoine/youlina">' "$ROOT/README.md"
grep -Fq 'Current release: **0.2.8**' "$ROOT/README.md"
grep -Fq 'Repository: <https://github.com/pythoine/youlina>' "$ROOT/README.md"
! grep -Fq 'Publisher: **brunonlinespace**' "$ROOT/README.md"
grep -Fq '## Links' "$ROOT/README.md"
grep -Fq -- '- Youlina: <https://github.com/pythoine/youlina>' "$ROOT/README.md"
grep -Fq -- '- Issues: <https://github.com/pythoine/youlina/issues>' "$ROOT/README.md"
grep -Fq -- '- Suite Pythoine: <https://github.com/pythoine/suite>' "$ROOT/README.md"
grep -Fq -- '- Publisher: <https://github.com/brunonlinespace/>' "$ROOT/README.md"
[[ -f "$PROGRAM_DIR/docs/EXP19_SIDEBAR_CRASH_DIAGNOSTICS_AUDIT.md" ]]
grep -Fq '# Youlindo 0.0.1-exp19 — sidebar and crash diagnostics audit' "$PROGRAM_DIR/docs/EXP19_SIDEBAR_CRASH_DIAGNOSTICS_AUDIT.md"
grep -Fq 'direct rebrand continuation of Youlindo 0.2.3' "$PROGRAM_DIR/OFFICIAL_SOURCE.md"
grep -Fq '~/.config/brunonlinespace/youlindo/youlindo.conf' "$ROOT/README.md"

# Universal source manifest: complete source-root-relative POSIX coverage.
(cd "$ROOT" && sha256sum --check --status "youlina/SOURCE_MANIFEST.sha256")
python3 - "$ROOT" <<'MANIFEST'
from pathlib import Path
import re, sys
root = Path(sys.argv[1]).resolve()
manifest = root / 'youlina' / 'SOURCE_MANIFEST.sha256'
lines = [line for line in manifest.read_text(encoding='utf-8').splitlines() if line.strip()]
entries = []
for line in lines:
    assert re.fullmatch(r'[0-9a-f]{64}  .+', line), line
    path = line.split('  ', 1)[1]
    assert not path.startswith('./'), path
    assert '..' not in Path(path).parts, path
    assert '\\' not in path, path
    entries.append(path)
assert len(entries) == len(set(entries)), 'Duplicate manifest entries'
expected = {f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file() and f != manifest}
assert set(entries) == expected, (set(entries) - expected, expected - set(entries))
MANIFEST

# exp19 sidebar safety, stateful-button and crash diagnostics remain retained.
grep -Fq 'SIDEBAR_MIN_WIDTH = 320' "$PROGRAM_DIR/youlina.py"
grep -Fq 'def _sidebar_minimum_width(self) -> int:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.configuration_slot.setMinimumWidth(sidebar_min)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'QToolButton#downloadStartStopButton::menu-indicator' "$PROGRAM_DIR/youlina.py"
grep -Fq 'self.download_toggle_button.setMenu(None)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'CRASH_DIAGNOSTIC_NAME = f"{APP_ID}-crash-diagnostic.log"' "$PROGRAM_DIR/youlina.py"
grep -Fq 'faulthandler.enable(file=_FAULT_LOG_STREAM, all_threads=True)' "$PROGRAM_DIR/youlina.py"
grep -Fq 'threading.excepthook = thread_exception_hook' "$PROGRAM_DIR/youlina.py"
[[ -f "$PROGRAM_DIR/docs/EXP19_SIDEBAR_CRASH_DIAGNOSTICS_AUDIT.md" ]]

# 0.2.2 diagnostic truthfulness and dependency-light regression coverage.
[[ -f "$PROGRAM_DIR/qa/test-crash-diagnostics.py" ]]
grep -Fq 'def _record_unhandled_exception(exc_type, exc_value, exc_tb, *, context: str = "main thread") -> bool:' "$PROGRAM_DIR/youlina.py"
grep -Fq 'Failed to save crash diagnostic to {path}: {exc}' "$PROGRAM_DIR/youlina.py"
grep -Fq 'return False' "$PROGRAM_DIR/youlina.py"
grep -Fq 'return True' "$PROGRAM_DIR/youlina.py"
grep -Fq 'threading.__excepthook__(args)' "$PROGRAM_DIR/youlina.py"
grep -Fq '320 px hard minimum width' "$PROGRAM_DIR/docs/README-0.2.5-internal.md"
grep -Fq 'deliberately menu-less' "$PROGRAM_DIR/docs/README-0.2.5-internal.md"
grep -Fq '~/.config/brunonlinespace/youlina/youlina-crash-diagnostic.log' "$ROOT/README.md"
python3 - "$PROGRAM_DIR/docs/QA_TEST_PLAN.md" <<'QAPLAN'
from pathlib import Path
import re, sys
p=Path(sys.argv[1])
lines=p.read_text(encoding='utf-8').splitlines()
ids=[m.group(1) for line in lines if (m:=re.match(r'^(QA-\d{2})\. ', line))]
assert len(ids) == 38, ids
assert len(ids) == len(set(ids)), ids
assert ids == [f'QA-{i:02d}' for i in range(1, 39)], ids
QAPLAN

# Corrected GUI smoke assertion follows the actual Export Download Logs submenu.
grep -Fq 'window.export_download_logs_menu.menuAction()' "$PROGRAM_DIR/youlina.py"
grep -Fq 'window.export_log_action in window.export_download_logs_menu.actions()' "$PROGRAM_DIR/youlina.py"
! grep -Fq 'window.download_menu.actions().index(window.export_log_action)' "$PROGRAM_DIR/youlina.py"

# 0.2.1 audit-truthfulness corrections remain pinned.
[[ "$(grep -c '^## 0.0.1-exp18$' "$PROGRAM_DIR/docs/RELEASE_NOTES.md")" -eq 1 ]]
[[ "$(grep -c '^## 0.0.1-exp19$' "$PROGRAM_DIR/docs/RELEASE_NOTES.md")" -eq 1 ]]
grep -Fq '# Youlindo 0.0.1-exp18 — Keyboard Shortcuts Dialog Audit' "$PROGRAM_DIR/docs/EXP18_SHORTCUTS_DIALOG_AUDIT.md"
grep -Fq '320 px hard floor' "$PROGRAM_DIR/docs/ARCHITECTURE.md"
grep -Fq 'capped at 380 px' "$PROGRAM_DIR/docs/ARCHITECTURE.md"
! grep -Fq '240 px-minimum' "$PROGRAM_DIR/docs/ARCHITECTURE.md"
! grep -Fq 'The exp14 window' "$PROGRAM_DIR/docs/ARCHITECTURE.md"
grep -Fq 'On POSIX, a Stop first sends SIGTERM' "$PROGRAM_DIR/docs/VIDEO_DOWNLOADER.md"
grep -Fq 'taskkill /PID <pid> /T /F' "$PROGRAM_DIR/docs/VIDEO_DOWNLOADER.md"

# Dependency-light, location-independent root --version path.
grep -Fq 'if "--version" in args:' "$ROOT/main.py"
grep -Fq 'suite-pythoine-component.json' "$ROOT/main.py"
VERSION_HOME="$CACHE/version-home"
mkdir -p "$VERSION_HOME"
version_output="$(cd "$CACHE" && HOME="$VERSION_HOME" XDG_CONFIG_HOME="$VERSION_HOME/.config" python3 -S "$ROOT/main.py" --version)"
[[ "$version_output" == 'Youlina 0.2.8' ]]
[[ -z "$(find "$VERSION_HOME" -mindepth 1 -print -quit)" ]]

# Source-level appearance remains application-owned and factory-independent.
! grep -RqiE 'packaging/appimage/styles|factory[_ -]?qss|factory[_ -]?icon|QT_QPA_PLATFORMTHEME|QT_STYLE_OVERRIDE' "$ROOT/main.py" "$PROGRAM_DIR/youlina.py" "$PROGRAM_DIR/portable"
grep -Fq 'ASSET_DIR = PROGRAM_DIR / "assets"' "$PROGRAM_DIR/youlina.py"
[[ ! -e "$PROGRAM_DIR/packaging" ]]
[[ ! -e "$PROGRAM_DIR/windows" ]]

printf 'Youlina static QA: PASS\n'
