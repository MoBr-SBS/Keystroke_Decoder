"""Import PyQt6 if available, otherwise fall back to PyQt5.

Set the environment variable ``KAA_QT_API=pyqt5`` to force PyQt5.

PyQt6 only accepts *scoped* enum names (``Qt.Orientation.Horizontal``), while
PyQt5 uses flat names (``Qt.Horizontal``). The constants at the bottom of this
module resolve the right object for whichever binding was loaded, so the rest
of the GUI code works with both.
"""

from __future__ import annotations

import os


def _import_binding():
    forced = os.environ.get("KAA_QT_API", "").strip().lower()
    candidates = [forced] if forced in ("pyqt6", "pyqt5") else ["pyqt6", "pyqt5"]
    errors = []
    for name in candidates:
        try:
            if name == "pyqt6":
                from PyQt6 import QtCore, QtGui, QtWidgets
            else:
                from PyQt5 import QtCore, QtGui, QtWidgets
            return name, QtCore, QtGui, QtWidgets
        except ImportError as exc:
            errors.append(f"{name}: {exc}")
    raise ImportError("Neither PyQt6 nor PyQt5 could be imported:\n" + "\n".join(errors))


QT_API, QtCore, QtGui, QtWidgets = _import_binding()
Signal = QtCore.pyqtSignal


def qt_enum(owner, scope: str, name: str):
    """Return ``owner.scope.name`` (PyQt6) or ``owner.name`` (PyQt5)."""
    scoped = getattr(owner, scope, None)
    if scoped is not None and hasattr(scoped, name):
        return getattr(scoped, name)
    return getattr(owner, name)


_Qt = QtCore.Qt
_View = QtWidgets.QAbstractItemView
_Header = QtWidgets.QHeaderView

HORIZONTAL = qt_enum(_Qt, "Orientation", "Horizontal")
VERTICAL = qt_enum(_Qt, "Orientation", "Vertical")
ALIGN_RIGHT_VCENTER = qt_enum(_Qt, "AlignmentFlag", "AlignRight") | qt_enum(
    _Qt, "AlignmentFlag", "AlignVCenter"
)
SELECT_ROWS = qt_enum(_View, "SelectionBehavior", "SelectRows")
SINGLE_SELECTION = qt_enum(_View, "SelectionMode", "SingleSelection")
NO_EDIT_TRIGGERS = qt_enum(_View, "EditTrigger", "NoEditTriggers")
HEADER_STRETCH = qt_enum(_Header, "ResizeMode", "Stretch")
SHIFT_MODIFIER = qt_enum(_Qt, "KeyboardModifier", "ShiftModifier")
# QShortcut and QAction moved from QtWidgets (PyQt5) to QtGui (PyQt6).
QShortcut = getattr(QtGui, "QShortcut", None) or QtWidgets.QShortcut
QAction = getattr(QtGui, "QAction", None) or QtWidgets.QAction
QActionGroup = getattr(QtGui, "QActionGroup", None) or QtWidgets.QActionGroup

ALIGN_CENTER = qt_enum(_Qt, "AlignmentFlag", "AlignCenter")
ALIGN_LEFT_VCENTER = qt_enum(_Qt, "AlignmentFlag", "AlignLeft") | qt_enum(
    _Qt, "AlignmentFlag", "AlignVCenter"
)
LEFT_BUTTON = qt_enum(_Qt, "MouseButton", "LeftButton")
RIGHT_BUTTON = qt_enum(_Qt, "MouseButton", "RightButton")
HORIZONTAL_ORIENTATION = HORIZONTAL
TEXT_BESIDE_ICON = qt_enum(_Qt, "ToolButtonStyle", "ToolButtonTextBesideIcon")
TRANSPARENT = qt_enum(_Qt, "GlobalColor", "transparent")
NO_PEN = qt_enum(_Qt, "PenStyle", "NoPen")
DASH_LINE = qt_enum(_Qt, "PenStyle", "DashLine")
NO_BRUSH = qt_enum(_Qt, "BrushStyle", "NoBrush")
ROUND_CAP = qt_enum(_Qt, "PenCapStyle", "RoundCap")
ROUND_JOIN = qt_enum(_Qt, "PenJoinStyle", "RoundJoin")
ANTIALIASING = qt_enum(QtGui.QPainter, "RenderHint", "Antialiasing")
NO_BUTTONS = qt_enum(QtWidgets.QAbstractSpinBox, "ButtonSymbols", "NoButtons")
FRAME_NONE = qt_enum(QtWidgets.QFrame, "Shape", "NoFrame")
POINTING_HAND = qt_enum(_Qt, "CursorShape", "PointingHandCursor")
CROSS_CURSOR = qt_enum(_Qt, "CursorShape", "CrossCursor")
ARROW_CURSOR = qt_enum(_Qt, "CursorShape", "ArrowCursor")
WIDGET_SHORTCUT = qt_enum(_Qt, "ShortcutContext", "WindowShortcut")
PALETTE_ROLES = {
    name: qt_enum(QtGui.QPalette, "ColorRole", name)
    for name in ("Window", "WindowText", "Base", "AlternateBase", "ToolTipBase", "ToolTipText",
                 "Text", "Button", "ButtonText", "BrightText", "Highlight", "HighlightedText",
                 "PlaceholderText", "Link")
}
MSGBOX_YES = qt_enum(QtWidgets.QMessageBox, "StandardButton", "Yes")
FIXED_FONT = qt_enum(QtGui.QFontDatabase, "SystemFont", "FixedFont")
MSGBOX_NO = qt_enum(QtWidgets.QMessageBox, "StandardButton", "No")
MSGBOX_SAVE = qt_enum(QtWidgets.QMessageBox, "StandardButton", "Save")
MSGBOX_DISCARD = qt_enum(QtWidgets.QMessageBox, "StandardButton", "Discard")
MSGBOX_CANCEL = qt_enum(QtWidgets.QMessageBox, "StandardButton", "Cancel")
SIZE_EXPANDING = qt_enum(QtWidgets.QSizePolicy, "Policy", "Expanding")
SIZE_PREFERRED = qt_enum(QtWidgets.QSizePolicy, "Policy", "Preferred")
INSTANT_POPUP = qt_enum(QtWidgets.QToolButton, "ToolButtonPopupMode", "InstantPopup")
