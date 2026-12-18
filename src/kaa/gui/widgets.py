"""Reusable GUI building blocks: labelled slider, card and statistic tile."""

from __future__ import annotations

from .qt_compat import HORIZONTAL, NO_BUTTONS, QtWidgets, Signal


class LabeledSlider(QtWidgets.QWidget):
    """Title and value on one row, a horizontal :class:`QSlider` below.

    QSlider only handles integers, so decimal values are scaled: with
    ``decimals=1`` the slider works in tenths (slider value -300 = -30.0).
    Slider and value box are kept in sync; changing either one emits
    :attr:`valueChanged` with the real (unscaled) value.
    """

    valueChanged = Signal(float)

    def __init__(
        self,
        title: str,
        minimum: float,
        maximum: float,
        value: float,
        decimals: int = 0,
        suffix: str = "",
        tooltip: str = "",
        parent: QtWidgets.QWidget | None = None,
    ):
        super().__init__(parent)
        self._factor = 10**decimals

        self.title_label = QtWidgets.QLabel(title)
        self.slider = QtWidgets.QSlider(HORIZONTAL)
        self.slider.setRange(self._to_int(minimum), self._to_int(maximum))
        self.slider.setPageStep(max(1, (self._to_int(maximum) - self._to_int(minimum)) // 20))

        if decimals > 0:
            self.spin = QtWidgets.QDoubleSpinBox()
            self.spin.setDecimals(decimals)
            self.spin.setSingleStep(1.0 / self._factor)
            self.spin.setRange(float(minimum), float(maximum))
        else:
            self.spin = QtWidgets.QSpinBox()
            self.spin.setRange(int(minimum), int(maximum))
        self.spin.setSuffix(suffix)
        self.spin.setButtonSymbols(NO_BUTTONS)
        self.spin.setKeyboardTracking(False)  # emit only when typing is finished
        self.spin.setMinimumWidth(84)

        for widget in (self, self.title_label, self.slider, self.spin):
            widget.setToolTip(tooltip)

        top = QtWidgets.QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.title_label, 1)
        top.addWidget(self.spin)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addLayout(top)
        layout.addWidget(self.slider)

        self.setValue(value)
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.spin.valueChanged.connect(self._on_spin_changed)

    def _to_int(self, value: float) -> int:
        return int(round(value * self._factor))

    def _spin_value(self, value: float):
        return value if isinstance(self.spin, QtWidgets.QDoubleSpinBox) else int(round(value))

    def value(self) -> float:
        return float(self.spin.value())

    def setValue(self, value: float) -> None:  # noqa: N802 - Qt naming style
        """Set the value without emitting :attr:`valueChanged`."""
        for widget in (self.slider, self.spin):
            widget.blockSignals(True)
        self.slider.setValue(self._to_int(value))
        self.spin.setValue(self._spin_value(value))
        for widget in (self.slider, self.spin):
            widget.blockSignals(False)

    def _on_slider_changed(self, int_value: int) -> None:
        value = int_value / self._factor
        self.spin.blockSignals(True)
        self.spin.setValue(self._spin_value(value))
        self.spin.blockSignals(False)
        self.valueChanged.emit(value)

    def _on_spin_changed(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(self._to_int(value))
        self.slider.blockSignals(False)
        self.valueChanged.emit(float(value))


class Card(QtWidgets.QFrame):
    """A rounded panel with a small uppercase title. Add content to ``body``."""

    def __init__(self, title: str = "", parent: QtWidgets.QWidget | None = None, margins: int = 14):
        super().__init__(parent)
        self.setObjectName("card")
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(margins, margins - 2, margins, margins)
        outer.setSpacing(10)
        self.header = QtWidgets.QHBoxLayout()
        self.header.setContentsMargins(0, 0, 0, 0)
        if title:
            self.title_label = QtWidgets.QLabel(title.upper())
            self.title_label.setObjectName("cardTitle")
            self.header.addWidget(self.title_label)
        self.header.addStretch(1)
        outer.addLayout(self.header)
        self.body = QtWidgets.QVBoxLayout()
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(12)
        outer.addLayout(self.body, 1)


class StatTile(QtWidgets.QFrame):
    """A small tile showing a title, a big value and a sub-line."""

    def __init__(self, title: str, parent: QtWidgets.QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tile")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(0)
        self.title_label = QtWidgets.QLabel(title.upper())
        self.title_label.setObjectName("tileTitle")
        self.value_label = QtWidgets.QLabel("–")
        self.value_label.setObjectName("tileValue")
        self.sub_label = QtWidgets.QLabel("")
        self.sub_label.setObjectName("tileSub")
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)
        layout.addWidget(self.sub_label)

    def set(self, value: str, sub: str = "", state: str = "") -> None:
        """Update the tile. ``state`` may be "good" or "warn" to colour the sub-line."""
        self.value_label.setText(value)
        self.sub_label.setText(sub)
        self.sub_label.setObjectName({"good": "good", "warn": "warn"}.get(state, "tileSub"))
        # Re-apply the style sheet so the new object name takes effect.
        self.sub_label.style().unpolish(self.sub_label)
        self.sub_label.style().polish(self.sub_label)
