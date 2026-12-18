"""Interactive waveform and loudness plot, built with pyqtgraph.

pyqtgraph draws directly with Qt and only repaints what changed, which makes
zooming and scrolling smooth. (A matplotlib version needed ~70-500 ms per
frame for a two-minute recording; this one needs a few milliseconds.)

Top panel: the waveform with one vertical marker per keystroke, labelled with
its cluster index (same index = same colour, spaces = white "␣", manually
added keystrokes = dashed).
Bottom panel: the RMS loudness in dB with the dB threshold as a red line that
can be dragged with the mouse.
Below: an orientation strip that always shows the whole recording, with a
window that marks (and moves) the visible range. Words are shaded in both.

Mouse:
* wheel                     -> zoom around the mouse pointer
* drag, Shift+wheel         -> scroll
* click                     -> depends on the edit mode (see main window)
* right-click               -> context menu
* double-click              -> show the whole recording
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg

from ..audio_io import AudioData
from ..display import MinMaxPyramid
from ..pipeline import AnalysisResult
from . import theme
from .qt_compat import (
    ARROW_CURSOR,
    CROSS_CURSOR,
    DASH_LINE,
    HORIZONTAL,
    LEFT_BUTTON,
    RIGHT_BUTTON,
    SHIFT_MODIFIER,
    QtCore,
    QtGui,
    QtWidgets,
    Signal,
)

pg.setConfigOptions(antialias=True, background=theme.PLOT_BG, foreground=theme.TEXT_MUTED)

MODE_NAVIGATE = "navigate"
MODE_ADD = "add"
MODE_REMOVE = "remove"
MODE_SPACE = "space"

_MIN_SPAN_S = 0.005  #: maximum zoom: 5 ms across the whole plot
_PAN_PER_NOTCH = 0.1  #: Shift+wheel scrolls by 10 % of the visible range
_MAX_LABELS = 120  #: show index labels only when at most this many are visible
_DENSE_MARKERS = 200  #: above this many visible keystrokes, draw short ticks only
_MAX_WORD_LABELS = 60  #: label words only when at most this many are visible
_DETAILED_WORD_LABELS = 12  #: up to this many visible words also show their indices
_LABEL_CHAR_PX = 7.5  #: approximate width of one label character (pixels)
_CLICK_TOLERANCE_PX = 8  #: how close (pixels) a click must be to a marker
_AXIS_WIDTH = 56


def _mix(color: str, background: str, strength: float):
    """Opaque colour ``strength`` of the way from ``background`` to ``color``."""
    a, b = pg.mkColor(color), pg.mkColor(background)
    return pg.mkColor(*(round(b_ + (a_ - b_) * strength) for a_, b_ in
                        zip(a.getRgb()[:3], b.getRgb()[:3])))


class _TimeViewBox(pg.ViewBox):
    """ViewBox that zooms/scrolls only in time and reports clicks."""

    clicked = Signal(float, bool)  #: time, double-click
    contextRequested = Signal(float, object)  #: time, global screen position

    def __init__(self) -> None:
        super().__init__(enableMenu=False)
        self.setMouseEnabled(x=True, y=False)

    def wheelEvent(self, ev, axis=None):  # noqa: N802 - Qt naming
        delta = ev.delta()
        shift = bool(ev.modifiers() & SHIFT_MODIFIER)
        if shift or ev.orientation() == HORIZONTAL:
            # Scroll sideways: wheel down / swipe left = later in time.
            x0, x1 = self.viewRange()[0]
            self.translateBy(x=-(delta / 120.0) * _PAN_PER_NOTCH * (x1 - x0))
            ev.accept()
        else:
            super().wheelEvent(ev, axis)  # zoom around the mouse (x only)

    def mouseDragEvent(self, ev, axis=None):  # noqa: N802
        if ev.button() == RIGHT_BUTTON:  # pyqtgraph would scale; we don't want that
            ev.ignore()
            return
        super().mouseDragEvent(ev, axis)

    def mouseClickEvent(self, ev):  # noqa: N802
        time_s = self.mapSceneToView(ev.scenePos()).x()
        if ev.button() == LEFT_BUTTON:
            ev.accept()
            self.clicked.emit(time_s, ev.double())
        elif ev.button() == RIGHT_BUTTON:
            ev.accept()
            self.contextRequested.emit(time_s, ev.screenPos().toPoint())


class _OverviewViewBox(pg.ViewBox):
    """Fixed (never zoomed) view of the whole recording.

    Clicking or dragging outside the view window moves the main view there;
    the wheel zooms the main view around the pointer.
    """

    jumpTo = Signal(float)  #: centre the main view on this time
    wheeled = Signal(float, float)  #: time under the pointer, wheel delta

    def __init__(self) -> None:
        super().__init__(enableMenu=False)
        self.setMouseEnabled(x=False, y=False)

    def _time(self, ev) -> float:
        return self.mapSceneToView(ev.scenePos()).x()

    def mouseClickEvent(self, ev):  # noqa: N802
        if ev.button() == LEFT_BUTTON:
            ev.accept()
            self.jumpTo.emit(self._time(ev))

    def mouseDragEvent(self, ev, axis=None):  # noqa: N802
        if ev.button() == LEFT_BUTTON:
            ev.accept()
            self.jumpTo.emit(self._time(ev))
        else:
            ev.ignore()

    def wheelEvent(self, ev, axis=None):  # noqa: N802
        ev.accept()
        self.wheeled.emit(self._time(ev), float(ev.delta()))


class WaveformView(QtWidgets.QWidget):
    clicked = Signal(float)  #: single left click at a time (s)
    contextRequested = Signal(float, object)  #: right click: time, screen position
    viewChanged = Signal(float, float)  #: visible range changed
    thresholdChanged = Signal(float)  #: threshold line dragged to a new dB value

    def __init__(self, parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        self._audio: AudioData | None = None
        self._result: AnalysisResult | None = None
        self._wave_pyramid: MinMaxPyramid | None = None
        self._env_pyramid: MinMaxPyramid | None = None
        self._times = np.zeros(0)  # keystroke times (sorted) for click lookup
        self._cursor_s = 0.0
        self._wave_ylim = 1.0
        self._db_ylim = (-80.0, 3.0)

        self.graphics = pg.GraphicsLayoutWidget()
        self.graphics.ci.layout.setSpacing(2)
        self.graphics.ci.setContentsMargins(4, 6, 10, 4)
        self.wave_vb, self.db_vb = _TimeViewBox(), _TimeViewBox()
        self.wave_plot = self.graphics.addPlot(row=0, col=0, viewBox=self.wave_vb)
        self.db_plot = self.graphics.addPlot(row=1, col=0, viewBox=self.db_vb)
        self.db_plot.setXLink(self.wave_plot)
        self.graphics.ci.layout.setRowStretchFactor(0, 3)
        self.graphics.ci.layout.setRowStretchFactor(1, 2)
        for plot, label in ((self.wave_plot, "Amplitude"), (self.db_plot, "Loudness (dB)")):
            plot.showGrid(x=True, y=True, alpha=0.12)
            plot.hideButtons()
            plot.setLabel("left", label)
            plot.getAxis("left").setWidth(_AXIS_WIDTH)
            for side in ("left", "bottom"):
                plot.getAxis(side).setPen(pg.mkPen(theme.BORDER))
                plot.getAxis(side).setTextPen(pg.mkPen(theme.TEXT_MUTED))
        self.wave_plot.getAxis("bottom").setStyle(showValues=False)
        self.db_plot.setLabel("bottom", "Time", units="s")

        # --- data curves -------------------------------------------------
        # The min/max strokes are vertical lines: antialiasing only costs time.
        self.wave_curve = pg.PlotCurveItem(pen=pg.mkPen(theme.WAVE, width=1), antialias=False)
        self.env_curve = pg.PlotCurveItem(pen=pg.mkPen(theme.ENVELOPE, width=1))
        # Draw the signal on top of the keystroke markers so it stays visible
        # even when many markers are shown.
        self.wave_curve.setZValue(10)
        self.env_curve.setZValue(10)
        self.wave_plot.addItem(self.wave_curve)
        self.db_plot.addItem(self.env_curve)

        # --- word regions (tinted background bands) and their labels ------
        self._word_items: list[pg.BarGraphItem] = []
        self._word_labels: list[pg.TextItem] = []
        self._word_starts = np.zeros(0)
        self._word_ends = np.zeros(0)

        # --- keystroke markers: one curve per colour (cheap to draw) ------
        self._marker_items: list[pg.PlotCurveItem] = []
        self._markers_dense: bool | None = None  # current marker style
        self._labels: list[pg.TextItem] = []
        self.removed_scatter = pg.ScatterPlotItem(
            symbol="x", size=10, pen=pg.mkPen(theme.DANGER, width=2), brush=None
        )
        self.removed_scatter.setToolTip("Removed keystroke")
        self.wave_plot.addItem(self.removed_scatter)

        # --- threshold, cursor, playhead, highlight -------------------------
        self.threshold_line = pg.InfiniteLine(
            angle=0, movable=True,
            pen=pg.mkPen(theme.THRESHOLD, width=1.5, style=DASH_LINE),
            hoverPen=pg.mkPen(theme.THRESHOLD, width=3),
            label="threshold {value:.1f} dB",
            labelOpts={"position": 0.97, "color": theme.THRESHOLD, "anchors": [(1, 1), (1, 1)]},
        )
        self.threshold_line.setZValue(20)
        self.threshold_line.sigPositionChangeFinished.connect(
            lambda line: self.thresholdChanged.emit(round(float(line.value()), 1))
        )
        self.db_plot.addItem(self.threshold_line)

        self._cursor_lines = self._vlines(theme.CURSOR, 30)
        self._playhead_lines = self._vlines(theme.PLAYHEAD, 31)
        for line in self._playhead_lines:
            line.setVisible(False)
        self._highlights = []
        for plot in (self.wave_plot, self.db_plot):
            region = pg.LinearRegionItem(movable=False, brush=pg.mkBrush(*theme.HIGHLIGHT),
                                         pen=pg.mkPen(None))
            region.setZValue(-5)
            region.setVisible(False)
            plot.addItem(region)
            self._highlights.append(region)

        for vb in (self.wave_vb, self.db_vb):
            vb.clicked.connect(self._on_click)
            vb.contextRequested.connect(self.contextRequested)
        self.wave_vb.sigXRangeChanged.connect(self._on_range_changed)

        self._build_overview()

        self.hint_label = QtWidgets.QLabel(
            "Wheel: zoom   ·   Drag / Shift+wheel: scroll   ·   Double-click: show all   ·   "
            "Right-click: edit menu   ·   Space: play / pause   ·   Ctrl+←/→: previous / next word"
        )
        self.hint_label.setObjectName("hint")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.graphics, 1)
        layout.addWidget(self.overview)
        layout.addWidget(self.hint_label)
        self._set_enabled_look()

    # ================================================================== setup

    def _build_overview(self) -> None:
        """The orientation strip below the plot: the whole recording, never
        zoomed, with a window that shows (and moves) the visible range."""
        self.overview_vb = _OverviewViewBox()
        self.overview = pg.PlotWidget(viewBox=self.overview_vb)
        self.overview.setFixedHeight(84)
        self.overview_plot = self.overview.getPlotItem()
        self.overview_plot.hideButtons()
        bottom = self.overview_plot.getAxis("bottom")
        bottom.setPen(pg.mkPen(theme.BORDER))
        bottom.setTextPen(pg.mkPen(theme.TEXT_MUTED))
        bottom.setHeight(20)
        bottom.setStyle(tickLength=-4)
        bottom.setTickFont(QtGui.QFont("Segoe UI", 8))
        # An invisible left axis of the same width as the main plots keeps the
        # strip's time axis aligned with the plots above.
        left = self.overview_plot.getAxis("left")
        left.setWidth(_AXIS_WIDTH)
        left.setStyle(showValues=False, tickLength=0)
        left.setPen(pg.mkPen(None))
        self.overview_plot.setContentsMargins(4, 0, 10, 0)
        self.overview_vb.disableAutoRange()

        self.ov_wave = pg.PlotCurveItem(pen=pg.mkPen(_mix(theme.WAVE, theme.PLOT_BG, 0.5), width=1),
                                        antialias=False)
        self.overview_plot.addItem(self.ov_wave)
        self.ov_cursor = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(theme.CURSOR, width=1))
        self.ov_playhead = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(theme.PLAYHEAD, width=1))
        self.ov_playhead.setVisible(False)
        self.ov_region = pg.LinearRegionItem(
            values=(0, 1), movable=True,
            brush=pg.mkBrush(*theme.VIEW_REGION), hoverBrush=pg.mkBrush(77, 141, 255, 70),
            pen=pg.mkPen(theme.ACCENT, width=2), hoverPen=pg.mkPen(theme.ACCENT_HOVER, width=3),
        )
        self.ov_region.setToolTip("Visible part. Drag to move, drag an edge to zoom.")
        # Everything outside the visible part is dimmed, so the window stands
        # out even when it is only a few pixels wide.
        self.ov_shades = [
            pg.LinearRegionItem(values=(0, 0), movable=False, brush=pg.mkBrush(0, 0, 0, 130),
                                pen=pg.mkPen(None))
            for _ in range(2)
        ]
        for item, z in ((self.ov_cursor, 20), (self.ov_playhead, 21), *((sh, 25) for sh in self.ov_shades),
                        (self.ov_region, 30)):
            item.setZValue(z)
            self.overview_plot.addItem(item)
        self.ov_region.sigRegionChanged.connect(self._update_overview_shades)

        self._syncing_overview = False
        self.ov_region.sigRegionChanged.connect(self._on_overview_region_changed)
        self.overview_vb.jumpTo.connect(self._center_view_at)
        self.overview_vb.wheeled.connect(
            lambda t, delta: self.zoom(0.8 ** (delta / 120.0), center_s=t)
        )

    def _update_overview_data(self) -> None:
        """Draw the whole recording once into the strip."""
        if self._audio is None or self._wave_pyramid is None:
            self.ov_wave.setData([], [])
            return
        sr = self._audio.sample_rate
        width = max(int(self.overview.width()), 400)
        ov = self._wave_pyramid.query(0, len(self._audio.samples), width)
        self._set_curve(self.ov_wave, ov.positions / sr, ov)
        duration = max(self._audio.duration, _MIN_SPAN_S)
        self.overview_vb.setRange(xRange=(0, duration), yRange=(-self._wave_ylim, self._wave_ylim),
                                  padding=0)
        self.ov_region.setBounds((0, duration))

    def _update_overview_shades(self) -> None:
        x0, x1 = self.ov_region.getRegion()
        self.ov_shades[0].setRegion((0, x0))
        self.ov_shades[1].setRegion((x1, max(self.duration, x1)))

    def _sync_overview_region(self) -> None:
        """Main view moved: move the window in the strip along."""
        self._syncing_overview = True
        self.ov_region.setRegion(self.view_range())
        self._syncing_overview = False

    def _on_overview_region_changed(self) -> None:
        """The window in the strip was dragged: move the main view."""
        if self._syncing_overview or self._audio is None:
            return
        x0, x1 = self.ov_region.getRegion()
        self._syncing_overview = True
        self.set_view(x0, x1)
        self._syncing_overview = False

    def _center_view_at(self, time_s: float) -> None:
        x0, x1 = self.view_range()
        span = x1 - x0
        self.set_view(time_s - span / 2, time_s + span / 2)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().resizeEvent(event)
        self._update_overview_data()

    def _vlines(self, color: str, z: int) -> list[pg.InfiniteLine]:
        lines = []
        for plot in (self.wave_plot, self.db_plot):
            line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(color, width=1.5))
            line.setZValue(z)
            plot.addItem(line)
            lines.append(line)
        return lines

    def _set_enabled_look(self) -> None:
        has_audio = self._audio is not None
        for item in (self.threshold_line, *self._cursor_lines, self.ov_cursor, self.ov_region,
                     *self.ov_shades):
            item.setVisible(has_audio)
        if not has_audio:
            for vb in (self.wave_vb, self.db_vb):
                vb.setLimits(xMin=None, xMax=None, minXRange=None, maxXRange=None)
            self.wave_plot.setXRange(0, 1, padding=0)
            self.wave_plot.setYRange(-1, 1, padding=0)
            self.db_plot.setYRange(*self._db_ylim, padding=0)

    # ==================================================================== API

    def set_audio(self, audio: AudioData | None) -> None:
        """Show new audio (clears results, resets zoom and cursor)."""
        self._audio = audio
        self._result = None
        self._times = np.zeros(0)
        self._env_pyramid = None
        self._cursor_s = 0.0
        self._clear_markers()
        self._draw_words()
        self.removed_scatter.clear()
        self.env_curve.setData([], [])
        self.set_playhead(None)
        self.clear_highlight()
        if audio is None:
            self._wave_pyramid = None
            self.wave_curve.setData([], [])
            self._update_overview_data()
            self._set_enabled_look()
            return

        self._wave_pyramid = MinMaxPyramid(audio.samples)
        peak = float(np.max(np.abs(audio.samples))) if len(audio.samples) else 1.0
        self._wave_ylim = (peak or 1.0) * 1.08
        self.wave_plot.setYRange(-self._wave_ylim, self._wave_ylim, padding=0)
        self.db_plot.setYRange(*self._db_ylim, padding=0)
        duration = max(audio.duration, _MIN_SPAN_S)
        for vb in (self.wave_vb, self.db_vb):
            vb.setLimits(xMin=0, xMax=duration, minXRange=_MIN_SPAN_S, maxXRange=duration)
        self._set_enabled_look()
        self._update_overview_data()
        self.set_cursor(0.0)
        self.reset_view()
        self._update_data()

    def set_result(self, result: AnalysisResult | None) -> None:
        """Show analysis results for the current audio (keeps the zoom)."""
        self._result = result
        if result is None:
            self._times = np.zeros(0)
            self._env_pyramid = None
            self.env_curve.setData([], [])
            self._clear_markers()
            self._draw_words()
            return
        det = result.detection
        self._env_pyramid = MinMaxPyramid(det.envelope.db)
        db = det.envelope.db
        floor = float(np.percentile(db, 5)) if len(db) else -80.0
        self._db_ylim = (max(min(floor, det.threshold_db) - 6, -120.0), 3.0)
        self.db_plot.setYRange(*self._db_ylim, padding=0)
        self.set_threshold(det.threshold_db)
        self._times = np.array([k.time_s for k in result.keystrokes])
        self._draw_markers()
        self._draw_words()
        self._update_data()

    def set_removed_marks(self, times: list[float]) -> None:
        """Show the user's removed keystrokes as small red crosses."""
        y = -self._wave_ylim * 0.9
        self.removed_scatter.setData(list(times), [y] * len(times))

    def set_threshold(self, threshold_db: float) -> None:
        # setValue() does not emit sigPositionChangeFinished (only a mouse drag
        # does), so there is no feedback loop; the line's label updates itself.
        self.threshold_line.setValue(threshold_db)

    def set_mode(self, mode: str) -> None:
        cursor = ARROW_CURSOR if mode == MODE_NAVIGATE else CROSS_CURSOR
        self.graphics.viewport().setCursor(cursor)

    @property
    def duration(self) -> float:
        return self._audio.duration if self._audio is not None else 0.0

    def view_range(self) -> tuple[float, float]:
        x0, x1 = self.wave_vb.viewRange()[0]
        return float(x0), float(x1)

    def set_view(self, start_s: float, end_s: float) -> None:
        if self._audio is None:
            return
        duration = max(self.duration, _MIN_SPAN_S)
        span = min(max(end_s - start_s, _MIN_SPAN_S), duration)
        start = min(max(start_s, 0.0), duration - span)
        self.wave_plot.setXRange(start, start + span, padding=0)

    def reset_view(self) -> None:
        self.set_view(0.0, self.duration)

    def zoom(self, factor: float, center_s: float | None = None) -> None:
        x0, x1 = self.view_range()
        c = (x0 + x1) / 2 if center_s is None else center_s
        self.set_view(c - (c - x0) * factor, c + (x1 - c) * factor)

    def cursor_position(self) -> float:
        return self._cursor_s

    def set_cursor(self, time_s: float) -> None:
        self._cursor_s = float(np.clip(time_s, 0.0, self.duration))
        for line in (*self._cursor_lines, self.ov_cursor):
            line.setValue(self._cursor_s)

    def set_playhead(self, time_s: float | None, follow: bool = True) -> None:
        """Move the playhead (None hides it); optionally scroll along."""
        for line in (*self._playhead_lines, self.ov_playhead):
            line.setVisible(time_s is not None)
            if time_s is not None:
                line.setValue(time_s)
        if follow and time_s is not None:
            x0, x1 = self.view_range()
            if not x0 <= time_s <= x1:
                span = x1 - x0
                self.set_view(time_s - 0.05 * span, time_s + 0.95 * span)

    def highlight(self, start_s: float, end_s: float) -> None:
        for region in self._highlights:
            region.setRegion((start_s, end_s))
            region.setVisible(True)

    def clear_highlight(self) -> None:
        for region in self._highlights:
            region.setVisible(False)

    def seconds_per_pixel(self) -> float:
        x0, x1 = self.view_range()
        width = max(self.wave_vb.width(), 1.0)
        return (x1 - x0) / width

    def nearest_keystroke(self, time_s: float) -> int | None:
        """Row of the keystroke whose marker is within a few pixels of ``time_s``."""
        if len(self._times) == 0:
            return None
        row = int(np.argmin(np.abs(self._times - time_s)))
        if abs(self._times[row] - time_s) <= _CLICK_TOLERANCE_PX * self.seconds_per_pixel():
            return row
        return None

    # ============================================================== drawing

    def _on_range_changed(self, *_args) -> None:
        self._update_data()
        if self._result is not None and self._is_dense() != self._markers_dense:
            self._draw_markers()
        self._update_labels()
        if not self._syncing_overview:
            self._sync_overview_region()
        self.viewChanged.emit(*self.view_range())

    def _max_points(self) -> int:
        return int(max(self.wave_vb.width(), 200) * 1.5)

    def _update_data(self) -> None:
        """Redraw waveform and envelope for the visible range at screen resolution."""
        if self._audio is None or self._wave_pyramid is None:
            return
        x0, x1 = self.view_range()
        sr = self._audio.sample_rate
        ov = self._wave_pyramid.query(x0 * sr - 2, x1 * sr + 2, self._max_points())
        self._set_curve(self.wave_curve, ov.positions / sr, ov)

        if self._env_pyramid is not None and self._result is not None:
            hop = self._result.detection.envelope.hop_length
            env = self._env_pyramid.query(x0 * sr / hop - 2, x1 * sr / hop + 2, self._max_points())
            # For loudness only the maxima matter (no keystroke peak may vanish).
            self.env_curve.setData(env.positions * hop / sr, env.maxima)

    @staticmethod
    def _set_curve(curve: pg.PlotCurveItem, times: np.ndarray, ov) -> None:
        if ov.is_raw:
            curve.setData(times, ov.maxima, connect="all")
        else:
            # One vertical stroke per bucket from its minimum to its maximum.
            x = np.repeat(times, 2)
            y = np.column_stack([ov.minima, ov.maxima]).ravel()
            curve.setData(x, y, connect="pairs")

    def _clear_markers(self) -> None:
        for item in self._marker_items:
            item.getViewBox() and item.getViewBox().removeItem(item)
        self._marker_items = []
        for label in self._labels:
            label.setVisible(False)

    def _is_dense(self) -> bool:
        x0, x1 = self.view_range()
        first, last = np.searchsorted(self._times, [x0, x1])
        return bool(last - first > _DENSE_MARKERS)

    def _draw_markers(self) -> None:
        """Vertical lines for all keystrokes, grouped by colour and style."""
        self._clear_markers()
        if self._result is None or not self._result.keystrokes:
            return
        self._markers_dense = self._is_dense()
        groups: dict[tuple[str, bool, bool], list[float]] = {}
        for ks in self._result.keystrokes:
            color = theme.SPACE_COLOR if ks.is_space else theme.cluster_color(ks.index)
            dashed = ks.is_manual or ks.space == "auto"
            groups.setdefault((color, dashed, ks.is_space), []).append(ks.time_s)

        # Speed: integer widths and *opaque* colours are drawn by Qt's fast
        # path (3x faster than semi-transparent 1.2 px lines). A dimmer look
        # is achieved by mixing the colour with the background instead.
        for (color, dashed, is_space), times in groups.items():
            x = np.repeat(times, 2)
            if self._markers_dense:
                # Zoomed out: short ticks along the top keep the waveform readable.
                spans = [(self.wave_plot, (self._wave_ylim * 0.78, self._wave_ylim), 1.0)]
            else:
                spans = [(self.wave_plot, (-self._wave_ylim, self._wave_ylim * 0.86), 0.85),
                         (self.db_plot, self._db_ylim, 0.4)]
            for plot, (y0, y1), strength in spans:
                pen = pg.mkPen(_mix(color, theme.PLOT_BG, strength), width=2 if is_space else 1)
                if dashed:
                    pen.setStyle(DASH_LINE)
                y = np.tile([y0, y1], len(times))
                item = pg.PlotCurveItem(x, y, connect="pairs", pen=pen, antialias=False)
                item.setSegmentedLineMode("on")
                item.setZValue(5)
                plot.addItem(item)
                self._marker_items.append(item)
        self._update_labels()

    def _draw_words(self) -> None:
        """Tint the time range of every word, alternating two colours, so the
        words (separated by spaces or long pauses) are easy to tell apart."""
        for item in self._word_items:
            if item.getViewBox() is not None:
                item.getViewBox().removeItem(item)
        self._word_items = []
        words = self._result.words if self._result is not None else []
        self._word_starts = np.array([w.start_s for w in words])
        self._word_ends = np.array([w.end_s for w in words])
        if words:
            targets = [
                (self.wave_plot, (-self._wave_ylim, self._wave_ylim), theme.WORD_BANDS),
                (self.db_plot, self._db_ylim, theme.WORD_BANDS),
                (self.overview_plot, (-self._wave_ylim, self._wave_ylim), theme.WORD_BANDS_OVERVIEW),
            ]
            for plot, (y0, y1), colors in targets:
                for parity, color in enumerate(colors):
                    chosen = [w for w in words if (w.number - 1) % 2 == parity]
                    if not chosen:
                        continue
                    bars = pg.BarGraphItem(
                        x0=[w.start_s for w in chosen],
                        width=[w.end_s - w.start_s for w in chosen],
                        y0=y0, height=y1 - y0,
                        brush=pg.mkBrush(*color), pen=pg.mkPen(None),
                    )
                    bars.setZValue(-10)
                    plot.addItem(bars, ignoreBounds=True)
                    self._word_items.append(bars)
        self._update_labels()

    def word_bounds(self) -> list[tuple[float, float]]:
        """(start, end) of every word, in time order."""
        return list(zip(self._word_starts.tolist(), self._word_ends.tolist()))

    def _update_word_labels(self, x0: float, x1: float) -> None:
        """Label the visible words: "word 3 · 7 3 12" when there is room,
        just the number when zoomed out further, nothing when too crowded."""
        words = self._result.words if self._result is not None else []
        visible = [w for w in words if w.end_s >= x0 and w.start_s <= x1] if words else []
        if len(visible) > _MAX_WORD_LABELS:
            visible = []
        detailed = len(visible) <= _DETAILED_WORD_LABELS
        while len(self._word_labels) < len(visible):
            label = pg.TextItem(anchor=(0.5, 1.0), color=theme.WORD_LABEL)
            label.setZValue(15)
            self.wave_plot.addItem(label, ignoreBounds=True)
            self._word_labels.append(label)
        y = -self._wave_ylim * 0.98
        spp = max(self.seconds_per_pixel(), 1e-9)
        shown = 0
        for word in visible:
            # Keep the label inside the visible part of a partly visible word,
            # and use the longest text that fits into that part.
            left, right = max(word.start_s, x0), min(word.end_s, x1)
            room_px = (right - left) / spp
            candidates = [f"word {word.number}  ·  {word.text}"] if detailed else []
            candidates += [f"word {word.number}", str(word.number)]
            text = next((c for c in candidates if len(c) * _LABEL_CHAR_PX <= room_px), None)
            if text is None:
                continue
            label = self._word_labels[shown]
            label.setText(text)
            label.setPos((left + right) / 2, y)
            label.setVisible(True)
            shown += 1
        for label in self._word_labels[shown:]:
            label.setVisible(False)

    def _update_labels(self) -> None:
        """Show index labels for the visible keystrokes (if not too many)."""
        self._update_word_labels(*self.view_range())
        if self._result is None or len(self._times) == 0:
            for label in self._labels:
                label.setVisible(False)
            return
        x0, x1 = self.view_range()
        first, last = np.searchsorted(self._times, [x0, x1])
        visible = range(first, last) if last - first <= _MAX_LABELS else range(0)
        while len(self._labels) < len(visible):
            label = pg.TextItem(anchor=(0.5, 0.0))
            label.setZValue(15)
            self.wave_plot.addItem(label, ignoreBounds=True)
            self._labels.append(label)
        y = self._wave_ylim * 0.99
        for label, row in zip(self._labels, visible):
            ks = self._result.keystrokes[row]
            text = "␣" if ks.is_space else str(ks.index)
            color = theme.SPACE_COLOR if ks.is_space else theme.cluster_color(ks.index)
            label.setText(text, color=color)
            label.setPos(ks.time_s, y)
            label.setVisible(True)
        for label in self._labels[len(visible):]:
            label.setVisible(False)

    # ================================================================ mouse

    def _on_click(self, time_s: float, double: bool) -> None:
        if self._audio is None:
            return
        if double:
            self.reset_view()
        else:
            self.clicked.emit(float(np.clip(time_s, 0.0, self.duration)))
