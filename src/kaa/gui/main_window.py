"""Main application window: builds the interface and connects it to the
pipeline. No signal processing happens here; analysis runs in a background
thread via :class:`~kaa.gui.worker.Worker`.

Layout::

    +-----------------------------------------------------------------------+
    | Tool bar: open · record · save | play … stop | zoom | re-analyze       |
    +-------------+---------------------------------------------------------+
    | Detection   |  file name · stat tiles                                 |
    | Grouping    |  edit bar: navigate / add / remove / space · undo · save|
    | Output      |  waveform + loudness plot                               |
    |             +-----------------------------+---------------------------+
    | [Analyze]   |  Keystrokes (listen, edit)  |  Index sequence (copy)    |
    +-------------+-----------------------------+---------------------------+
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

from .. import audio_io, config, detection, pipeline, sequence
from ..annotations import SPACE_AUTO, SPACE_MARKED, Annotations, sidecar_path
from ..audio_io import AudioData, AudioError
from ..config import AnalysisParams
from . import theme
from .qt_compat import (
    ALIGN_RIGHT_VCENTER,
    FIXED_FONT,
    HEADER_STRETCH,
    HORIZONTAL,
    INSTANT_POPUP,
    MSGBOX_CANCEL,
    MSGBOX_DISCARD,
    MSGBOX_NO,
    MSGBOX_SAVE,
    MSGBOX_YES,
    NO_BUTTONS,
    NO_EDIT_TRIGGERS,
    SELECT_ROWS,
    SINGLE_SELECTION,
    SIZE_EXPANDING,
    SIZE_PREFERRED,
    TEXT_BESIDE_ICON,
    VERTICAL,
    QAction,
    QtCore,
    QtGui,
    QtWidgets,
)
from .waveform_view import MODE_ADD, MODE_NAVIGATE, MODE_REMOVE, MODE_SPACE, WaveformView
from .widgets import Card, LabeledSlider, StatTile
from .worker import Worker

QW = QtWidgets

#: Edit modes: (mode, label, icon, shortcut, explanation shown in the edit bar)
EDIT_MODES = [
    (MODE_NAVIGATE, "Navigate", "navigate", "1",
     "Click a marker to listen to it, or anywhere else to set the play cursor."),
    (MODE_ADD, "Add keystroke", "add", "2",
     "Click where a keystroke is missing. It snaps to the start of the nearest sound."),
    (MODE_REMOVE, "Remove", "remove", "3",
     "Click a marker to remove a wrong keystroke (noise, double count)."),
    (MODE_SPACE, "Mark space", "space", "4",
     "Click a marker to mark it as space bar (click again to unmark). "
     "Tip: press S while listening to mark the keystroke you just heard."),
]


class MainWindow(QW.QMainWindow):
    def __init__(self) -> None:
        super().__init__()

        # --- State -----------------------------------------------------------
        self.audio: AudioData | None = None
        self.result: pipeline.AnalysisResult | None = None
        self.recorder: audio_io.Recorder | None = None
        self.player = audio_io.Player()
        self.feature_cache = pipeline.FeatureCache()
        self._audio_unsaved = False
        self._follow_playhead = False  # True while playing the recording itself

        # Manual corrections with undo/redo history.
        self.annotations = Annotations()
        self._undo_stack: list[Annotations] = []
        self._redo_stack: list[Annotations] = []
        self._annotations_path: Path | None = None
        self._annotations_dirty = False
        self.mode = MODE_NAVIGATE

        # --- Background work -------------------------------------------------
        # A small private pool. Outdated analysis jobs are skipped (see
        # Worker.should_run) and their results ignored.
        self.thread_pool = QtCore.QThreadPool(self)
        self.thread_pool.setMaxThreadCount(2)
        self._workers: dict[int, Worker] = {}  # keep Python references alive
        self._job_counter = 0
        self._latest_analysis_job = 0
        self._reselect_time: float | None = None

        self._analysis_timer = self._timer(config.LIVE_UPDATE_DELAY_MS, self.start_analysis, single=True)
        self._record_timer = self._timer(200, self._update_recording_label)
        self._playhead_timer = self._timer(30, self._update_playhead)  # ~33 fps

        self._build_ui()
        self._update_title()
        self._update_enabled_state()
        self._update_edit_labels()
        self.resize(1500, 950)

    def _timer(self, interval: int, slot, single: bool = False) -> QtCore.QTimer:
        timer = QtCore.QTimer(self)
        timer.setInterval(interval)
        timer.setSingleShot(single)
        timer.timeout.connect(slot)
        return timer

    # =====================================================================
    # UI construction
    # =====================================================================

    def _build_ui(self) -> None:
        self._build_toolbar()

        central = QW.QWidget()
        central.setObjectName("central")
        layout = QW.QHBoxLayout(central)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        bottom = QW.QSplitter(HORIZONTAL)
        bottom.setHandleWidth(10)
        bottom.addWidget(self._build_keystroke_card())
        bottom.addWidget(self._build_sequence_card())
        bottom.setStretchFactor(0, 1)
        bottom.setStretchFactor(1, 1)

        right = QW.QSplitter(VERTICAL)
        right.setHandleWidth(10)
        right.addWidget(self._build_plot_card())
        right.addWidget(bottom)
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 1)
        right.setSizes([620, 280])

        layout.addWidget(self._build_sidebar())
        layout.addWidget(right, 1)
        self.setCentralWidget(central)

        # Status bar: message | play position | busy indicator.
        self.position_label = QW.QLabel("")
        self.busy_bar = QW.QProgressBar()
        self.busy_bar.setRange(0, 0)  # indeterminate animation
        self.busy_bar.setMaximumWidth(140)
        self.busy_bar.setVisible(False)
        self.statusBar().addPermanentWidget(self.position_label)
        self.statusBar().addPermanentWidget(self.busy_bar)
        self.statusBar().showMessage("Open an audio file or record from the microphone.")

        self._build_shortcuts()

    def _action(self, text: str, icon: str, slot, shortcut: str = "", tip: str = "") -> QAction:
        action = QAction(theme.make_icon(icon), text, self)
        action.triggered.connect(lambda *_: slot())
        if shortcut:
            action.setShortcut(QtGui.QKeySequence(shortcut))
        tooltip = tip or text
        action.setToolTip(f"{tooltip} ({shortcut})" if shortcut else tooltip)
        self.addAction(action)  # shortcuts work even when not in a tool bar
        return action

    def _build_toolbar(self) -> None:
        bar = QW.QToolBar("Main")
        bar.setMovable(False)
        bar.setIconSize(QtCore.QSize(18, 18))
        bar.setToolButtonStyle(TEXT_BESIDE_ICON)
        self.addToolBar(bar)

        self.open_action = self._action("Open", "open", self.on_open, "Ctrl+O", "Open an audio file")
        self.record_action = self._action("Record", "record", self.on_record_clicked, "Ctrl+R",
                                          "Start / stop recording from the microphone")
        self.save_audio_action = self._action("Save audio", "save", self.on_save_audio, "Ctrl+Shift+S",
                                              "Save the audio as WAV")
        self.play_all_action = self._action("Play all", "play", self.play_whole_file, "",
                                            "Play the whole recording from the start")
        self.play_cursor_action = self._action("Play", "play_cursor", self.toggle_playback, "",
                                               "Play from the green cursor / pause (Space)")
        self.play_view_action = self._action("Play visible", "play_range", self.play_visible_range, "",
                                             "Play only the part shown in the plot")
        self.stop_action = self._action("Stop", "stop", self.stop_playback, "Esc", "Stop playback")
        self.zoom_in_action = self._action("", "zoom_in", lambda: self.waveform.zoom(0.5), "Ctrl++", "Zoom in")
        self.zoom_out_action = self._action("", "zoom_out", lambda: self.waveform.zoom(2.0), "Ctrl+-", "Zoom out")
        self.zoom_all_action = self._action("", "fit", lambda: self.waveform.reset_view(), "Ctrl+0",
                                            "Show the whole recording")
        self.analyze_action = self._action("Re-analyze", "analyze", self.start_analysis, "F5",
                                           "Run the analysis again")

        for group in (
            (self.open_action, self.record_action, self.save_audio_action),
            (self.play_all_action, self.play_cursor_action, self.play_view_action, self.stop_action),
            (self.zoom_in_action, self.zoom_out_action, self.zoom_all_action),
        ):
            for action in group:
                bar.addAction(action)
            bar.addSeparator()
        spacer = QW.QWidget()
        spacer.setSizePolicy(SIZE_EXPANDING, SIZE_PREFERRED)
        bar.addWidget(spacer)
        self.follow_checkbox = QW.QCheckBox("Follow playback")
        self.follow_checkbox.setChecked(True)
        self.follow_checkbox.setToolTip("Scroll the plot along with the playhead.")
        bar.addWidget(self.follow_checkbox)
        bar.addSeparator()
        bar.addAction(self.analyze_action)

    def _build_shortcuts(self) -> None:
        def shortcut(keys: str, slot) -> None:
            action = QAction(self)
            action.setShortcut(QtGui.QKeySequence(keys))
            action.triggered.connect(lambda *_: slot())
            self.addAction(action)

        shortcut("Space", self.toggle_playback)
        shortcut("S", self.on_space_key)
        shortcut("Delete", self.remove_selected_keystroke)
        shortcut("Ctrl+Right", lambda: self.goto_word(+1))
        shortcut("Ctrl+Left", lambda: self.goto_word(-1))
        for mode, *_rest in EDIT_MODES:
            shortcut(_rest[2], lambda m=mode: self.set_mode(m))

    # ---- sidebar ----------------------------------------------------------

    def _build_sidebar(self) -> QW.QWidget:
        panel = QW.QWidget()
        layout = QW.QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(10)
        layout.addWidget(self._build_detection_card())
        layout.addWidget(self._build_grouping_card())
        layout.addWidget(self._build_output_card())
        layout.addStretch(1)

        footer = QW.QHBoxLayout()
        self.live_checkbox = QW.QCheckBox("Live update")
        self.live_checkbox.setChecked(True)
        self.live_checkbox.setToolTip("Re-analyse automatically whenever a setting changes.")
        self.analyze_button = QW.QPushButton("Re-analyze")
        self.analyze_button.setProperty("primary", True)
        self.analyze_button.clicked.connect(self.start_analysis)
        footer.addWidget(self.live_checkbox)
        footer.addStretch(1)
        footer.addWidget(self.analyze_button)
        layout.addLayout(footer)

        scroll = QW.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        scroll.setMinimumWidth(330)
        scroll.setMaximumWidth(380)
        return scroll

    def _build_detection_card(self) -> Card:
        card = Card("Keystroke detection")
        defaults = AnalysisParams()
        self.threshold_slider = LabeledSlider(
            "dB threshold", -60.0, 0.0, defaults.threshold_db, decimals=1, suffix=" dB",
            tooltip="Only sounds louder than this count as keystroke candidates.\n"
            "Loudness is a moving RMS in dB relative to the loudest point (0 dB).\n"
            "You can also drag the red line in the plot.",
        )
        self.sensitivity_slider = LabeledSlider(
            "Sensitivity", 0, 100, defaults.sensitivity, suffix=" %",
            tooltip="How easily a bump in loudness counts as a peak.\n"
            "Higher = smaller peaks are accepted (more detections).",
        )
        self.min_distance_slider = LabeledSlider(
            "Min distance", 10, 500, defaults.min_distance_ms, suffix=" ms",
            tooltip="Smallest allowed gap between two keystrokes.\n"
            "Each key makes two sounds (press and release, ~50-150 ms apart);\n"
            "this setting keeps the press and drops the release.",
        )
        self.threshold_slider.valueChanged.connect(self._on_threshold_slider)
        for slider in (self.threshold_slider, self.sensitivity_slider, self.min_distance_slider):
            if slider is not self.threshold_slider:
                slider.valueChanged.connect(self._schedule_analysis)
            card.body.addWidget(slider)

        row = QW.QHBoxLayout()
        row.addWidget(QW.QLabel("Expected keystrokes"), 1)
        self.expected_spin = QW.QSpinBox()
        self.expected_spin.setRange(0, 100_000)
        self.expected_spin.setSpecialValueText("not set")
        self.expected_spin.setMinimumWidth(96)
        self.expected_spin.setButtonSymbols(NO_BUTTONS)
        self.expected_spin.setToolTip("How many keys you actually typed (optional, for calibration).")
        self.expected_spin.valueChanged.connect(lambda *_: self._update_stats())
        row.addWidget(self.expected_spin)
        card.body.addLayout(row)
        self.calibration_label = QW.QLabel("")
        self.calibration_label.setObjectName("muted")
        self.calibration_label.setWordWrap(True)
        card.body.addWidget(self.calibration_label)
        return card

    def _build_grouping_card(self) -> Card:
        card = Card("Grouping")
        defaults = AnalysisParams()
        self.clusters_slider = LabeledSlider(
            "Number of clusters", 2, 80, defaults.n_clusters,
            tooltip="How many different keys to distinguish: roughly the number of\n"
            "different keys typed (letters + punctuation).",
        )
        self.clusters_slider.valueChanged.connect(self._schedule_analysis)
        self.auto_clusters_checkbox = QW.QCheckBox("Estimate automatically")
        self.auto_clusters_checkbox.setToolTip("Chooses the number with the best silhouette score (slower).")
        self.auto_clusters_checkbox.toggled.connect(self._on_auto_clusters_toggled)
        self.auto_spaces_checkbox = QW.QCheckBox("Find more spaces by sound")
        self.auto_spaces_checkbox.setToolTip(
            "Keystrokes that land in the same cluster as your marked spaces are treated as\n"
            "spaces too (shown dashed white). Mark a few spaces first. Wrong ones can be\n"
            "rejected in 'Mark space' mode."
        )
        self.auto_spaces_checkbox.toggled.connect(self._schedule_analysis)

        form = QW.QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        self.feature_combo = QW.QComboBox()
        for key, label in config.FEATURE_METHODS.items():
            self.feature_combo.addItem(label, key)
        self.feature_combo.currentIndexChanged.connect(self._schedule_analysis)
        self.method_combo = QW.QComboBox()
        for key, label in config.CLUSTERING_METHODS.items():
            self.method_combo.addItem(label, key)
        self.method_combo.currentIndexChanged.connect(self._schedule_analysis)

        self.window_start_spin = QW.QDoubleSpinBox()
        self.window_start_spin.setRange(-20.0, 200.0)
        self.window_start_spin.setValue(defaults.window_start_ms)
        self.window_end_spin = QW.QDoubleSpinBox()
        self.window_end_spin.setRange(1.0, 300.0)
        self.window_end_spin.setValue(defaults.window_end_ms)
        window_row = QW.QHBoxLayout()
        for spin in (self.window_start_spin, self.window_end_spin):
            spin.setDecimals(0)
            spin.setSuffix(" ms")
            spin.setKeyboardTracking(False)
            spin.setButtonSymbols(NO_BUTTONS)
            spin.setToolTip("Part of each keystroke (relative to its onset) used for the features.")
            spin.valueChanged.connect(self._schedule_analysis)
        window_row.addWidget(self.window_start_spin)
        window_row.addWidget(QW.QLabel("to"))
        window_row.addWidget(self.window_end_spin)

        form.addRow("Features", self.feature_combo)
        form.addRow("Algorithm", self.method_combo)
        form.addRow("Window", window_row)

        self.clusters_used_label = QW.QLabel("")
        self.clusters_used_label.setObjectName("muted")
        card.body.addWidget(self.clusters_slider)
        card.body.addWidget(self.auto_clusters_checkbox)
        card.body.addLayout(form)
        card.body.addWidget(self.auto_spaces_checkbox)
        card.body.addWidget(self.clusters_used_label)
        return card

    def _build_output_card(self) -> Card:
        card = Card("Output")
        self.word_gap_checkbox = QW.QCheckBox("Mark long pauses as word breaks")
        self.word_gap_checkbox.setChecked(True)
        self.word_gap_checkbox.toggled.connect(self._on_word_gap_changed)
        self.word_gap_slider = LabeledSlider(
            "Word gap", 100, 3000, AnalysisParams().word_gap_ms, suffix=" ms",
            tooltip=f"Pauses longer than this are marked with '{config.WORD_SEPARATOR}'.\n"
            "Marked spaces always produce a separator.",
        )
        self.word_gap_slider.valueChanged.connect(self._on_word_gap_changed)
        card.body.addWidget(self.word_gap_checkbox)
        card.body.addWidget(self.word_gap_slider)
        return card

    # ---- plot card -----------------------------------------------------------

    def _build_plot_card(self) -> Card:
        card = Card()
        head = QW.QHBoxLayout()
        title_box = QW.QVBoxLayout()
        title_box.setSpacing(2)
        self.file_title = QW.QLabel("No audio loaded")
        self.file_title.setObjectName("fileTitle")
        self.file_meta = QW.QLabel("Open a file (Ctrl+O) or record (Ctrl+R) to begin.")
        self.file_meta.setObjectName("muted")
        title_box.addWidget(self.file_title)
        title_box.addWidget(self.file_meta)
        head.addLayout(title_box, 1)

        self.tile_keystrokes = StatTile("Keystrokes")
        self.tile_distinct = StatTile("Distinct keys")
        self.tile_spaces = StatTile("Spaces")
        self.tile_words = StatTile("Words")
        for tile in (self.tile_keystrokes, self.tile_distinct, self.tile_spaces, self.tile_words):
            tile.setMinimumWidth(140)
            head.addWidget(tile)
        card.body.addLayout(head)
        card.body.addLayout(self._build_edit_bar())

        self.waveform = WaveformView()
        self.waveform.clicked.connect(self._on_plot_clicked)
        self.waveform.contextRequested.connect(self._on_plot_context_menu)
        self.waveform.viewChanged.connect(self._update_position_label)
        self.waveform.thresholdChanged.connect(self._on_threshold_dragged)
        card.body.addWidget(self.waveform, 1)
        return card

    def _build_edit_bar(self) -> QW.QHBoxLayout:
        bar = QW.QHBoxLayout()
        bar.setSpacing(4)
        self.mode_group = QW.QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QW.QToolButton] = {}
        for mode, label, icon, key, _help in EDIT_MODES:
            button = QW.QToolButton()
            button.setText(label)
            button.setIcon(theme.make_icon(icon))
            button.setToolButtonStyle(TEXT_BESIDE_ICON)
            button.setCheckable(True)
            button.setToolTip(f"{_help} ({key})")
            button.clicked.connect(lambda _=False, m=mode: self.set_mode(m))
            self.mode_group.addButton(button)
            self.mode_buttons[mode] = button
            bar.addWidget(button)
        self.mode_buttons[MODE_NAVIGATE].setChecked(True)

        self.snap_checkbox = QW.QCheckBox("Snap to sound")
        self.snap_checkbox.setChecked(True)
        self.snap_checkbox.setToolTip("When adding a keystroke, move it to the start of the nearest sound.")
        bar.addSpacing(8)
        bar.addWidget(self.snap_checkbox)
        bar.addStretch(1)

        self.edit_summary_label = QW.QLabel("")
        self.edit_summary_label.setObjectName("muted")
        bar.addWidget(self.edit_summary_label)
        bar.addSpacing(6)

        def tool(icon: str, tip: str, slot) -> QW.QToolButton:
            button = QW.QToolButton()
            button.setIcon(theme.make_icon(icon))
            button.setToolTip(tip)
            button.clicked.connect(lambda *_: slot())
            bar.addWidget(button)
            return button

        self.undo_button = tool("undo", "Undo edit (Ctrl+Z)", self.undo)
        self.redo_button = tool("redo", "Redo edit (Ctrl+Y)", self.redo)
        self.annotations_menu_button = QW.QToolButton()
        self.annotations_menu_button.setText("Edits")
        self.annotations_menu_button.setIcon(theme.make_icon("save"))
        self.annotations_menu_button.setToolButtonStyle(TEXT_BESIDE_ICON)
        self.annotations_menu_button.setPopupMode(INSTANT_POPUP)
        menu = QW.QMenu(self)
        self.save_edits_action = menu.addAction("Save edits", self.save_annotations)
        self.save_edits_action.setShortcut(QtGui.QKeySequence("Ctrl+S"))
        self.addAction(self.save_edits_action)
        menu.addAction("Save edits as…", lambda: self.save_annotations(ask=True))
        menu.addAction("Load edits…", self.load_annotations_dialog)
        menu.addSeparator()
        menu.addAction("Clear all edits", self.clear_annotations)
        self.annotations_menu_button.setMenu(menu)
        self.annotations_menu_button.setToolTip(
            "Your manual edits (added/removed keystrokes, spaces) can be saved next to the audio\n"
            "file and are loaded automatically when you open it again."
        )
        bar.addWidget(self.annotations_menu_button)

        for keys, slot in (("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo)):
            action = QAction(self)
            action.setShortcut(QtGui.QKeySequence(keys))
            action.triggered.connect(lambda *_, s=slot: s())
            self.addAction(action)

        outer = QW.QVBoxLayout()
        outer.setSpacing(4)
        outer.addLayout(bar)
        self.mode_help_label = QW.QLabel(EDIT_MODES[0][4])
        self.mode_help_label.setObjectName("hint")
        outer.addWidget(self.mode_help_label)
        return outer

    # ---- bottom cards --------------------------------------------------------

    def _build_keystroke_card(self) -> Card:
        card = Card("Keystrokes")
        self.table = QW.QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["#", "Time (s)", "Index", "Peak (dB)", "Source"])
        self.table.horizontalHeader().setSectionResizeMode(HEADER_STRETCH)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(SELECT_ROWS)
        self.table.setSelectionMode(SINGLE_SELECTION)
        self.table.setEditTriggers(NO_EDIT_TRIGGERS)
        self.table.cellClicked.connect(lambda row, _col: self.play_keystroke(row))
        self.table.currentCellChanged.connect(lambda row, *_: self._highlight_row(row))

        def button(text: str, icon: str, tip: str, slot) -> QW.QPushButton:
            b = QW.QPushButton(theme.make_icon(icon), text)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_: slot())
            return b

        self.play_button = button("Play", "listen", "Play the selected keystroke",
                                  lambda: self.play_keystroke(self.table.currentRow()))
        self.play_cluster_button = button("Same index", "listen",
                                          "Play every keystroke with the selected keystroke's index",
                                          self.play_cluster)
        self.toggle_space_button = button("Space", "space", "Mark / unmark the selected keystroke as space (S)",
                                          self.toggle_space_selected)
        self.remove_button = button("Remove", "remove", "Remove the selected keystroke (Del)",
                                    self.remove_selected_keystroke)
        row = QW.QHBoxLayout()
        for b in (self.play_button, self.play_cluster_button, self.toggle_space_button, self.remove_button):
            row.addWidget(b)
        card.body.addWidget(self.table, 1)
        card.body.addLayout(row)
        return card

    def _build_sequence_card(self) -> Card:
        card = Card("Index sequence")
        self.sequence_edit = QW.QTextEdit()
        self.sequence_edit.setReadOnly(True)
        font = QtGui.QFontDatabase.systemFont(FIXED_FONT)
        font.setPointSizeF(11)
        self.sequence_edit.setFont(font)
        self.sequence_edit.setPlaceholderText("The index sequence appears here after analysis.")

        self.copy_button = QW.QPushButton(theme.make_icon("copy"), "Copy")
        self.copy_button.setToolTip("Copy the raw sequence")
        self.copy_button.clicked.connect(self.copy_sequence)
        self.copy_prompt_button = QW.QPushButton(theme.make_icon("prompt", "#ffffff"), "Copy with LLM prompt")
        self.copy_prompt_button.setProperty("primary", True)
        self.copy_prompt_button.setToolTip("Copy the sequence together with an explanatory prompt")
        self.copy_prompt_button.clicked.connect(self.copy_with_prompt)
        self.export_button = QW.QPushButton(theme.make_icon("export"), "Export…")
        self.export_button.setToolTip("Save the sequence (.txt) or the keystroke table (.csv)")
        self.export_button.clicked.connect(self.export_results)

        row = QW.QHBoxLayout()
        row.addWidget(self.copy_button)
        row.addWidget(self.export_button)
        row.addStretch(1)
        row.addWidget(self.copy_prompt_button)
        card.body.addWidget(self.sequence_edit, 1)
        card.body.addLayout(row)
        return card

    # =====================================================================
    # Helpers
    # =====================================================================

    def _current_params(self) -> AnalysisParams:
        """Read all controls into an AnalysisParams object."""
        return AnalysisParams(
            threshold_db=self.threshold_slider.value(),
            sensitivity=self.sensitivity_slider.value(),
            min_distance_ms=self.min_distance_slider.value(),
            window_start_ms=self.window_start_spin.value(),
            window_end_ms=self.window_end_spin.value(),
            feature_method=self.feature_combo.currentData(),
            n_clusters=int(self.clusters_slider.value()),
            auto_clusters=self.auto_clusters_checkbox.isChecked(),
            clustering_method=self.method_combo.currentData(),
            auto_spaces=self.auto_spaces_checkbox.isChecked(),
            word_gap_ms=self.word_gap_slider.value(),
            use_word_gap=self.word_gap_checkbox.isChecked(),
        )

    def _update_enabled_state(self) -> None:
        recording = self.recorder is not None and self.recorder.is_recording
        has_audio = self.audio is not None and not recording
        has_result = self.result is not None and self.result.n_keystrokes > 0
        self.open_action.setEnabled(not recording)
        for action in (self.save_audio_action, self.play_all_action, self.play_cursor_action,
                       self.play_view_action, self.stop_action, self.zoom_in_action,
                       self.zoom_out_action, self.zoom_all_action, self.analyze_action):
            action.setEnabled(has_audio)
        self.analyze_button.setEnabled(has_audio)
        for button in self.mode_buttons.values():
            button.setEnabled(has_audio)
        self.annotations_menu_button.setEnabled(has_audio)
        self.undo_button.setEnabled(has_audio and bool(self._undo_stack))
        self.redo_button.setEnabled(has_audio and bool(self._redo_stack))
        for widget in (self.play_button, self.play_cluster_button, self.toggle_space_button,
                       self.remove_button, self.copy_button, self.copy_prompt_button,
                       self.export_button):
            widget.setEnabled(has_result)

    def _update_title(self) -> None:
        name = self.audio.source if self.audio else ""
        dirty = " •" if self._annotations_dirty else ""
        self.setWindowTitle(f"{name}{dirty} — {config.APP_NAME}" if name else config.APP_NAME)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.busy_bar.setVisible(busy)
        if message:
            self.statusBar().showMessage(message, 5000)

    def _start_worker(self, worker: Worker) -> None:
        self._workers[worker.job_id] = worker
        self.thread_pool.start(worker)

    def _next_job_id(self) -> int:
        self._job_counter += 1
        return self._job_counter

    def _show_error(self, title: str, message: str) -> None:
        QW.QMessageBox.critical(self, title, message)

    def _message(self, text: str) -> None:
        self.statusBar().showMessage(text, 6000)

    # =====================================================================
    # Audio input
    # =====================================================================

    def on_open(self) -> None:
        if not self._confirm_discard_edits():
            return
        patterns = " ".join(f"*{ext}" for ext in config.SUPPORTED_EXTENSIONS)
        path, _ = QW.QFileDialog.getOpenFileName(
            self, "Open audio file", "", f"Audio files ({patterns});;All files (*)"
        )
        if not path:
            return
        worker = Worker(self._next_job_id(), audio_io.load_audio, path)
        worker.signals.finished.connect(self._on_load_finished)
        worker.signals.failed.connect(self._on_load_failed)
        self._set_busy(True, f"Loading {Path(path).name}…")
        self._start_worker(worker)

    def _on_load_finished(self, job_id: int, audio: AudioData) -> None:
        self._workers.pop(job_id, None)
        self._set_busy(False)
        annotations, annotations_path = Annotations(), None
        if audio.path:
            candidate = sidecar_path(audio.path)
            if candidate.is_file():
                try:
                    annotations, annotations_path = Annotations.load(candidate), candidate
                except ValueError as exc:
                    self._show_error("Could not load edits", str(exc))
        self._set_audio(audio, unsaved=False, annotations=annotations, annotations_path=annotations_path)
        if annotations_path is not None:
            self._message(f"Loaded your saved edits ({annotations.summary()}).")

    def _on_load_failed(self, job_id: int, message: str) -> None:
        self._workers.pop(job_id, None)
        self._set_busy(False, "Loading failed.")
        self._show_error("Could not open file", message)

    def on_record_clicked(self) -> None:
        if self.recorder is not None and self.recorder.is_recording:
            self._stop_recording()
        elif self._confirm_discard_edits():
            self._start_recording()

    def _start_recording(self) -> None:
        self.stop_playback()
        recorder = audio_io.Recorder()
        try:
            recorder.start()
        except AudioError as exc:
            self._show_error("Microphone error", str(exc))
            return
        self.recorder = recorder
        self.record_action.setText("Stop recording")
        self.record_action.setIcon(theme.make_icon("stop_record"))
        self._record_timer.start()
        self._update_recording_label()
        self._update_enabled_state()

    def _stop_recording(self) -> None:
        self._record_timer.stop()
        try:
            audio = self.recorder.stop()
        except Exception as exc:  # noqa: BLE001
            self._show_error("Microphone error", f"Stopping the recording failed:\n{exc}")
            audio = None
        self.record_action.setText("Record")
        self.record_action.setIcon(theme.make_icon("record"))
        self._update_enabled_state()
        if audio is None or audio.samples.size == 0:
            QW.QMessageBox.warning(self, "Empty recording", "No audio was recorded.")
            return
        self._set_audio(audio, unsaved=True)

    def _update_recording_label(self) -> None:
        if self.recorder is not None:
            self.file_title.setText("● Recording…")
            self.file_meta.setText(f"{self.recorder.elapsed_seconds():.1f} s recorded. "
                                   "Click 'Stop recording' when you are done.")

    def on_save_audio(self) -> None:
        if self.audio is None:
            return
        stem = Path(self.audio.source).stem if self.audio.path else "recording"
        path, _ = QW.QFileDialog.getSaveFileName(self, "Save audio as WAV", stem + ".wav", "WAV files (*.wav)")
        if not path:
            return
        if not path.lower().endswith(".wav"):
            path += ".wav"
        try:
            audio_io.save_wav(path, self.audio)
        except AudioError as exc:
            self._show_error("Could not save file", str(exc))
            return
        self._audio_unsaved = False
        if self.audio.path is None:  # a recording now has a home
            self.audio.path = path
            self.audio.source = Path(path).name
            self._update_file_header()
            self._update_title()
        self._message(f"Saved {path}")

    def _set_audio(self, audio: AudioData, unsaved: bool,
                   annotations: Annotations | None = None,
                   annotations_path: Path | None = None) -> None:
        """Make ``audio`` the current signal and analyse it."""
        self.stop_playback()
        self.audio = audio
        self._audio_unsaved = unsaved
        self.result = None
        self.feature_cache.clear()
        self.annotations = annotations or Annotations()
        self._annotations_path = annotations_path
        self._annotations_dirty = False
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._update_file_header()
        self.waveform.set_audio(audio)
        self.waveform.set_threshold(self.threshold_slider.value())
        self.waveform.set_removed_marks(self.annotations.removed)
        self._update_position_label()
        self._show_result()
        self._update_title()
        self._update_edit_labels()
        self._update_enabled_state()
        self.start_analysis()

    def _update_file_header(self) -> None:
        if self.audio is None:
            return
        minutes, seconds = divmod(self.audio.duration, 60)
        self.file_title.setText(self.audio.source)
        self.file_meta.setText(
            f"{self.audio.sample_rate / 1000:.1f} kHz · mono · {int(minutes)}:{seconds:05.2f} min"
            + ("  ·  not saved yet" if self._audio_unsaved else "")
        )

    # =====================================================================
    # Analysis
    # =====================================================================

    def _schedule_analysis(self, *_args) -> None:
        """Called when a control changes: re-analyse after a short delay."""
        if self.audio is not None and self.live_checkbox.isChecked():
            self._analysis_timer.start()

    def _on_threshold_slider(self, value: float) -> None:
        self.waveform.set_threshold(value)
        self._schedule_analysis()

    def _on_threshold_dragged(self, value: float) -> None:
        self.threshold_slider.setValue(value)
        self._schedule_analysis()

    def _on_auto_clusters_toggled(self, checked: bool) -> None:
        self.clusters_slider.setEnabled(not checked)
        self._schedule_analysis()

    def start_analysis(self) -> None:
        """Run the pipeline in the background with the current settings and edits."""
        self._analysis_timer.stop()
        if self.audio is None:
            return
        params = self._current_params()
        try:
            params.validate()
        except ValueError as exc:
            self._message(f"Invalid settings: {exc}")
            return

        job_id = self._next_job_id()
        self._latest_analysis_job = job_id
        worker = Worker(
            job_id,
            pipeline.analyze,
            self.audio.samples,
            self.audio.sample_rate,
            params,
            self.annotations.copy(),
            self.feature_cache,
            # Skip the job if newer settings arrived while it was waiting.
            should_run=lambda: job_id == self._latest_analysis_job,
        )
        worker.signals.finished.connect(self._on_analysis_finished)
        worker.signals.failed.connect(self._on_analysis_failed)
        worker.signals.skipped.connect(lambda jid: self._workers.pop(jid, None))
        self._set_busy(True)
        self._start_worker(worker)

    def _on_analysis_finished(self, job_id: int, result: pipeline.AnalysisResult) -> None:
        self._workers.pop(job_id, None)
        if job_id != self._latest_analysis_job:
            return  # outdated result: newer settings are being analysed
        self._set_busy(False)
        # The output settings may have changed while the analysis was running.
        self.result = pipeline.rebuild_sequence(
            result, self.word_gap_slider.value(), self.word_gap_checkbox.isChecked()
        )
        self._show_result()
        self._update_enabled_state()

    def _on_analysis_failed(self, job_id: int, message: str) -> None:
        self._workers.pop(job_id, None)
        if job_id != self._latest_analysis_job:
            return
        self._set_busy(False, "Analysis failed.")
        self._show_error("Analysis failed", message)

    def _on_word_gap_changed(self, *_args) -> None:
        """Word-gap settings only affect the output text: no re-analysis needed."""
        self.word_gap_slider.setEnabled(self.word_gap_checkbox.isChecked())
        if self.result is not None:
            self.result = pipeline.rebuild_sequence(
                self.result, self.word_gap_slider.value(), self.word_gap_checkbox.isChecked()
            )
            self._show_sequence()
            self._update_stats()

    # =====================================================================
    # Showing results
    # =====================================================================

    def _show_result(self) -> None:
        selected_time = self._reselect_time
        if selected_time is None and self.table.currentRow() >= 0 and self.table.item(self.table.currentRow(), 1):
            selected_time = float(self.table.item(self.table.currentRow(), 1).text())
        self._reselect_time = None

        self._fill_table()
        self._show_sequence()
        self._update_stats()
        self.waveform.set_result(self.result)
        if self.result is None:
            self.clusters_used_label.setText("")
            return
        how = "estimated" if self.result.clusters_estimated else "requested"
        self.clusters_used_label.setText(f"{self.result.n_clusters_used} clusters used ({how})")
        # Keep the same keystroke selected after a re-analysis.
        if selected_time is not None and self.result.keystrokes:
            times = np.array([k.time_s for k in self.result.keystrokes])
            row = int(np.argmin(np.abs(times - selected_time)))
            if abs(times[row] - selected_time) < 0.03:
                self.table.blockSignals(True)
                self.table.selectRow(row)
                self.table.blockSignals(False)

    def _update_stats(self) -> None:
        if self.result is None:
            for tile in (self.tile_keystrokes, self.tile_distinct, self.tile_spaces, self.tile_words):
                tile.set("–")
            self.calibration_label.setText("")
            return
        r = self.result
        n = r.n_keystrokes
        expected = self.expected_spin.value()
        det = r.detection
        manual = sum(1 for k in r.keystrokes if k.is_manual)
        if expected == 0:
            self.tile_keystrokes.set(str(n), f"{manual} added by hand" if manual else "detected")
            hint = ""
        elif n == expected:
            self.tile_keystrokes.set(str(n), "✓ matches expected", "good")
            hint = ""
        elif n > expected:
            self.tile_keystrokes.set(str(n), f"{n - expected} more than expected", "warn")
            hint = "Too many: raise the threshold, lower the sensitivity or increase the min distance."
        else:
            self.tile_keystrokes.set(str(n), f"{expected - n} fewer than expected", "warn")
            hint = "Too few: lower the threshold, raise the sensitivity or reduce the min distance."
        removed_by_filter = det.n_candidates - det.count
        self.calibration_label.setText(
            (hint + "\n" if hint else "")
            + f"{det.n_candidates} peaks · {removed_by_filter} dropped by min distance"
        )
        self.tile_distinct.set(str(r.n_distinct), f"of {r.n_clusters_used} clusters")
        marked = sum(1 for k in r.keystrokes if k.space == SPACE_MARKED)
        auto = sum(1 for k in r.keystrokes if k.space == SPACE_AUTO)
        self.tile_spaces.set(str(r.n_spaces), f"{marked} marked + {auto} auto" if auto else f"{marked} marked")
        words = r.n_word_separators + 1 if r.tokens else 0
        self.tile_words.set(str(words), "words in sequence")

    def _fill_table(self) -> None:
        keystrokes = self.result.keystrokes if self.result else []
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(keystrokes))
        muted = QtGui.QColor(theme.TEXT_MUTED)
        for row, ks in enumerate(keystrokes):
            if ks.space == SPACE_MARKED:
                index_text, index_color = "␣ space", theme.SPACE_COLOR
            elif ks.space == SPACE_AUTO:
                index_text, index_color = "␣ space (found)", theme.SPACE_COLOR
            else:
                index_text, index_color = str(ks.index), theme.cluster_color(ks.index)
            cells = [
                (str(ks.number), None), (f"{ks.time_s:.3f}", None),
                (index_text, index_color), (f"{ks.peak_db:.1f}", None),
                (ks.source, theme.MANUAL_COLOR if ks.is_manual else None),
            ]
            for col, (text, color) in enumerate(cells):
                item = QW.QTableWidgetItem(text)
                item.setTextAlignment(ALIGN_RIGHT_VCENTER)
                if color:
                    item.setForeground(QtGui.QColor(color))
                elif col in (0, 4):
                    item.setForeground(muted)
                self.table.setItem(row, col, item)
        self.table.setUpdatesEnabled(True)

    def _show_sequence(self) -> None:
        if self.result is None:
            self.sequence_edit.clear()
            return
        self.sequence_edit.setPlainText(self.result.sequence_text)

    # =====================================================================
    # Edit modes and manual annotations
    # =====================================================================

    def set_mode(self, mode: str) -> None:
        if self.audio is None:
            return
        self.mode = mode
        self.mode_buttons[mode].setChecked(True)
        self.waveform.set_mode(mode)
        self.mode_help_label.setText(next(h for m, *_x, h in EDIT_MODES if m == mode))

    def _edit(self, change, message: str) -> None:
        """Apply ``change(annotations)`` with undo support and re-analyse."""
        self._undo_stack.append(self.annotations.copy())
        self._redo_stack.clear()
        change(self.annotations)
        self._after_annotation_change(message)

    def _after_annotation_change(self, message: str) -> None:
        self._annotations_dirty = True
        self.waveform.set_removed_marks(self.annotations.removed)
        self._update_edit_labels()
        self._update_title()
        self._update_enabled_state()
        self._message(message)
        self.start_analysis()  # fast: features of unchanged keystrokes are cached

    def undo(self) -> None:
        if self._undo_stack:
            self._redo_stack.append(self.annotations)
            self.annotations = self._undo_stack.pop()
            self._after_annotation_change("Undone.")

    def redo(self) -> None:
        if self._redo_stack:
            self._undo_stack.append(self.annotations)
            self.annotations = self._redo_stack.pop()
            self._after_annotation_change("Redone.")

    def _update_edit_labels(self) -> None:
        a = self.annotations
        parts = []
        if a.added:
            parts.append(f"{len(a.added)} added")
        if a.removed:
            parts.append(f"{len(a.removed)} removed")
        if a.spaces:
            parts.append(f"{len(a.spaces)} spaces")
        text = " · ".join(parts) if parts else "no manual edits"
        if self._annotations_dirty:
            text += "  (unsaved)"
        self.edit_summary_label.setText(text)

    def _keystroke(self, row: int | None) -> pipeline.Keystroke | None:
        if row is None or self.result is None or not 0 <= row < self.result.n_keystrokes:
            return None
        return self.result.keystrokes[row]

    def add_keystroke_at(self, time_s: float) -> None:
        if self.audio is None:
            return
        if self.snap_checkbox.isChecked():
            time_s = detection.refine_onset(self.audio.samples, self.audio.sample_rate, time_s)
        if self.result is not None and self.result.keystrokes:
            times = np.array([k.time_s for k in self.result.keystrokes])
            if np.min(np.abs(times - time_s)) <= config.ANNOTATION_MATCH_MS / 1000.0:
                self._message("There is already a keystroke here.")
                return
        self._reselect_time = time_s
        self._edit(lambda a: a.add_keystroke(time_s), f"Added a keystroke at {time_s:.3f} s.")
        self.waveform.set_cursor(time_s)
        self._play_snippet(time_s)

    def remove_keystroke(self, ks: pipeline.Keystroke) -> None:
        self._edit(lambda a: a.remove_keystroke(ks.time_s, ks.is_manual),
                   f"Removed keystroke #{ks.number} at {ks.time_s:.3f} s.")

    def toggle_space(self, ks: pipeline.Keystroke) -> None:
        self._reselect_time = ks.time_s
        holder = {}
        self._edit(lambda a: holder.setdefault("state", a.toggle_space(ks.time_s, ks.space)), "")
        state = holder.get("state")
        self._message(f"Keystroke #{ks.number} marked as space." if state == SPACE_MARKED
                      else f"Keystroke #{ks.number} is no longer a space.")

    def remove_selected_keystroke(self) -> None:
        ks = self._keystroke(self.table.currentRow())
        if ks is not None:
            self.remove_keystroke(ks)

    def toggle_space_selected(self) -> None:
        ks = self._keystroke(self.table.currentRow())
        if ks is not None:
            self.toggle_space(ks)

    def on_space_key(self) -> None:
        """S: while listening, mark the keystroke just heard as space;
        otherwise toggle the selected keystroke."""
        position = self.player.position()
        if position is not None and self._follow_playhead and self.result is not None:
            candidates = [k for k in self.result.keystrokes
                          if position - config.LISTEN_MARK_WINDOW_S <= k.time_s <= position]
            if not candidates:
                self._message("No keystroke in the last moment to mark as space.")
                return
            ks = candidates[-1]
            if ks.space == SPACE_MARKED:
                self._message(f"Keystroke #{ks.number} is already a space.")
                return
            self._edit(lambda a: a.mark_space(ks.time_s),
                       f"Marked keystroke #{ks.number} ({ks.time_s:.2f} s) as space while listening.")
        else:
            self.toggle_space_selected()

    def goto_word(self, step: int) -> None:
        """Ctrl+Left/Right: jump the play cursor to the previous/next word and
        scroll (or zoom out) so that the whole word is visible."""
        bounds = self.waveform.word_bounds()
        if not bounds:
            self._message("No words yet: mark spaces or enable word breaks at long pauses.")
            return
        cursor = self.waveform.cursor_position()
        starts = [start for start, _end in bounds]
        if step > 0:
            target = next((i for i, t in enumerate(starts) if t > cursor + 1e-3), None)
        else:
            # Like a text editor: inside a word, go to its start first.
            target = next((i for i in range(len(starts) - 1, -1, -1) if starts[i] < cursor - 1e-3), None)
        if target is None:
            return
        start, end = bounds[target]
        self.waveform.set_cursor(start)
        x0, x1 = self.waveform.view_range()
        span = max(x1 - x0, (end - start) * 1.3)
        if not (x0 <= start and end <= x1) or span != x1 - x0:
            self.waveform.set_view(start - 0.15 * span, start + 0.85 * span)
        self._message(f"Word {target + 1} of {len(bounds)}")

    def save_annotations(self, ask: bool = False) -> bool:
        """Save the edits as JSON (by default next to the audio file)."""
        if self.audio is None:
            return False
        path = self._annotations_path
        if path is None and not ask and self.audio.path:
            path = sidecar_path(self.audio.path)
        if path is None or ask:
            default = str(path or sidecar_path(self.audio.path or "recording.wav"))
            chosen, _ = QW.QFileDialog.getSaveFileName(self, "Save edits", default, "Edits (*.json)")
            if not chosen:
                return False
            path = Path(chosen)
        try:
            self.annotations.save(path)
        except OSError as exc:
            self._show_error("Could not save edits", str(exc))
            return False
        self._annotations_path = Path(path)
        self._annotations_dirty = False
        self._update_edit_labels()
        self._update_title()
        self._message(f"Edits saved to {path}")
        return True

    def load_annotations_dialog(self) -> None:
        if self.audio is None or not self._confirm_discard_edits():
            return
        path, _ = QW.QFileDialog.getOpenFileName(self, "Load edits", "", "Edits (*.json)")
        if not path:
            return
        try:
            loaded = Annotations.load(path)
        except ValueError as exc:
            self._show_error("Could not load edits", str(exc))
            return
        self._undo_stack.append(self.annotations)
        self.annotations = loaded
        self._annotations_path = Path(path)
        self._after_annotation_change(f"Loaded edits ({loaded.summary()}).")
        self._annotations_dirty = False
        self._update_edit_labels()
        self._update_title()

    def clear_annotations(self) -> None:
        if not self.annotations.is_empty():
            self._edit(lambda a: [marks.clear() for marks in (a.added, a.removed, a.spaces, a.not_spaces)],
                       "All manual edits cleared (Ctrl+Z to undo).")

    def _confirm_discard_edits(self) -> bool:
        """Ask before unsaved edits would be lost. Returns False to cancel."""
        if not self._annotations_dirty:
            return True
        answer = QW.QMessageBox.question(
            self, "Unsaved edits",
            "You have unsaved manual edits (added/removed keystrokes, spaces).\nSave them first?",
            MSGBOX_SAVE | MSGBOX_DISCARD | MSGBOX_CANCEL,
        )
        if answer == MSGBOX_SAVE:
            return self.save_annotations()
        return answer == MSGBOX_DISCARD

    # =====================================================================
    # Plot interaction
    # =====================================================================

    def _on_plot_clicked(self, time_s: float) -> None:
        row = self.waveform.nearest_keystroke(time_s)
        ks = self._keystroke(row)
        if self.mode == MODE_ADD:
            self.add_keystroke_at(time_s)
        elif self.mode == MODE_REMOVE:
            if ks is None:
                self._message("Click directly on a keystroke marker to remove it.")
            else:
                self.remove_keystroke(ks)
        elif self.mode == MODE_SPACE:
            if ks is None:
                self._message("Click directly on a keystroke marker to mark it as space.")
            else:
                self._select_row(row)
                self._play_keystroke_audio(ks, row)
                self.toggle_space(ks)
        elif ks is not None:
            self._select_row(row)
            self.play_keystroke(row)
        else:
            self.waveform.set_cursor(time_s)
            self._update_position_label()

    def _on_plot_context_menu(self, time_s: float, screen_pos) -> None:
        if self.audio is None:
            return
        row = self.waveform.nearest_keystroke(time_s)
        ks = self._keystroke(row)
        menu = QW.QMenu(self)
        menu.addAction(theme.make_icon("add"), "Add keystroke here", lambda: self.add_keystroke_at(time_s))
        if ks is not None:
            menu.addAction(theme.make_icon("remove"), f"Remove keystroke #{ks.number}",
                           lambda: self.remove_keystroke(ks))
            label = {SPACE_MARKED: "Unmark space", SPACE_AUTO: "Not a space"}.get(ks.space, "Mark as space")
            menu.addAction(theme.make_icon("space"), label, lambda: self.toggle_space(ks))
            menu.addAction(theme.make_icon("listen"), "Listen to this keystroke",
                           lambda: (self._select_row(row), self.play_keystroke(row)))
        menu.addSeparator()
        menu.addAction(theme.make_icon("play_cursor"), "Play from here",
                       lambda: (self.waveform.set_cursor(time_s), self.play_from_cursor()))
        menu.addAction("Set cursor here", lambda: (self.waveform.set_cursor(time_s),
                                                   self._update_position_label()))
        menu.exec(screen_pos)

    def _select_row(self, row: int) -> None:
        self.table.selectRow(row)
        item = self.table.item(row, 0)
        if item is not None:
            self.table.scrollToItem(item)

    def _highlight_row(self, row: int) -> None:
        ks = self._keystroke(row)
        if ks is None:
            return
        params = self.result.params
        self.waveform.highlight(ks.time_s + params.window_start_ms / 1000.0,
                                ks.time_s + params.window_end_ms / 1000.0)

    # =====================================================================
    # Playback
    # =====================================================================

    def _play(self, samples, origin_s: float | None = None, follow: bool = False) -> bool:
        """Play samples. ``origin_s`` = their position in the recording (for
        the playhead), ``follow`` = scroll the plot along."""
        if self.audio is None or len(samples) == 0:
            return False
        self._playhead_timer.stop()
        self.waveform.set_playhead(None)
        try:
            self.player.play(samples, self.audio.sample_rate, origin_s)
        except AudioError as exc:
            self._show_error("Playback error", str(exc))
            return False
        self._follow_playhead = follow
        if origin_s is not None:
            self._playhead_timer.start()
        return True

    def _play_range(self, start_s: float, end_s: float | None, message: str) -> None:
        """Play the recording from ``start_s`` to ``end_s`` (None = to the end)."""
        if self.audio is None:
            return
        sr = self.audio.sample_rate
        n = len(self.audio.samples)
        start = min(max(int(start_s * sr), 0), n)
        end = n if end_s is None else min(max(int(end_s * sr), start), n)
        if end - start < 1:
            self._message("Nothing to play: the cursor is at the end of the recording.")
            return
        if self._play(self.audio.samples[start:end], start / sr, follow=True):
            self._message(message)

    def _play_snippet(self, time_s: float, length_s: float = 0.15) -> None:
        self._play_range(time_s, time_s + length_s, "")
        self._follow_playhead = False

    def play_whole_file(self) -> None:
        self.waveform.set_cursor(0.0)
        self._play_range(0.0, None, "Playing the whole recording…")

    def play_from_cursor(self) -> None:
        start = self.waveform.cursor_position()
        self._play_range(start, None, f"Playing from {start:.2f} s…")

    def play_visible_range(self) -> None:
        start, end = self.waveform.view_range()
        self._play_range(start, end, f"Playing {start:.2f}–{end:.2f} s…")

    def stop_playback(self) -> None:
        """Stop playback. After playing the recording, the cursor moves to the
        stop position, so Space works like pause/resume."""
        position = self.player.position()
        self.player.stop()
        self._playhead_timer.stop()
        self.waveform.set_playhead(None)
        if position is not None and self._follow_playhead:
            self.waveform.set_cursor(position)
        self._update_position_label()

    def toggle_playback(self) -> None:
        if self.audio is None:
            return
        if self.player.is_playing():
            self.stop_playback()
        else:
            self.play_from_cursor()

    def _update_playhead(self) -> None:
        position = self.player.position()
        if position is None:  # playback finished
            self._playhead_timer.stop()
            self.waveform.set_playhead(None)
        else:
            follow = self._follow_playhead and self.follow_checkbox.isChecked()
            self.waveform.set_playhead(position, follow=follow)
        self._update_position_label()

    def _update_position_label(self, *_args) -> None:
        if self.audio is None:
            self.position_label.setText("")
            return
        x0, x1 = self.waveform.view_range()
        text = f"Cursor {self.waveform.cursor_position():.3f} s    View {x0:.2f}–{x1:.2f} s"
        position = self.player.position()
        if position is not None:
            text = f"▶ {position:.2f} s    " + text
        self.position_label.setText(text)

    def _play_keystroke_audio(self, ks: pipeline.Keystroke, row: int) -> None:
        window_start = ks.time_s + self.result.params.window_start_ms / 1000.0
        self._play(self.result.windows[row], origin_s=window_start)

    def play_keystroke(self, row: int) -> None:
        """Play the analysis window of one keystroke."""
        ks = self._keystroke(row)
        if ks is None:
            return
        self._highlight_row(row)
        self.waveform.set_cursor(ks.time_s)
        self._update_position_label()
        self._play_keystroke_audio(ks, row)
        label = "space" if ks.is_space else f"index {ks.index}"
        self._message(f"Keystroke #{ks.number} ({label})")

    def play_cluster(self) -> None:
        """Play every keystroke that has the same index as the selected one."""
        ks = self._keystroke(self.table.currentRow())
        if ks is None:
            self._message("Select a keystroke first.")
            return
        group = [k for k in self.result.keystrokes if k.index == ks.index]
        self._play(pipeline.cluster_audio(self.result, ks.index))
        name = "spaces" if ks.is_space else f"keystrokes with index {ks.index}"
        self._message(f"Playing all {len(group)} {name}")

    # =====================================================================
    # Output
    # =====================================================================

    def copy_sequence(self) -> None:
        if self.result is not None:
            QW.QApplication.clipboard().setText(self.result.sequence_text)
            self._message("Sequence copied to the clipboard.")

    def copy_with_prompt(self) -> None:
        if self.result is not None:
            QW.QApplication.clipboard().setText(pipeline.llm_prompt(self.result))
            self._message("Sequence and LLM prompt copied to the clipboard.")

    def export_results(self) -> None:
        if self.result is None:
            return
        txt_filter, csv_filter = "Text file – sequence (*.txt)", "CSV table – keystrokes (*.csv)"
        path, chosen = QW.QFileDialog.getSaveFileName(
            self, "Export results", "keystrokes", f"{txt_filter};;{csv_filter}"
        )
        if not path:
            return
        as_csv = path.lower().endswith(".csv") or (chosen == csv_filter and not path.lower().endswith(".txt"))
        if Path(path).suffix == "":
            path += ".csv" if as_csv else ".txt"
        try:
            if as_csv:
                sequence.export_keystrokes_csv(path, [
                    (k.number, k.time_s, k.index, k.peak_db, k.source, k.space)
                    for k in self.result.keystrokes
                ])
            else:
                sequence.save_text(path, self.result.sequence_text + "\n")
        except OSError as exc:
            self._show_error("Export failed", str(exc))
            return
        self._message(f"Exported {path}")

    # =====================================================================
    # Shutdown
    # =====================================================================

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming style
        if not self._confirm_discard_edits():
            event.ignore()
            return
        if self._audio_unsaved:
            answer = QW.QMessageBox.question(
                self, "Unsaved recording",
                "The current recording has not been saved. Quit anyway?",
                MSGBOX_YES | MSGBOX_NO,
            )
            if answer != MSGBOX_YES:
                event.ignore()
                return
        if self.recorder is not None and self.recorder.is_recording:
            try:
                self.recorder.stop()
            except Exception:  # noqa: BLE001
                pass
        self.player.stop()
        self.thread_pool.waitForDone(3000)
        event.accept()


def main() -> int:
    """Start the application."""
    app = QW.QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    theme.apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()
