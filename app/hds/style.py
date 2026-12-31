# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from .data import ROOT

INK = "#0d1019"
PANEL = "#131722"
CARD = "#111520"
LINE = "#272d3d"
LAV = "#b7a5ff"
TEXT = "#eff1fb"
SUB = "#a3aec4"
MUTE = "#8793ac"
MINT = "#51e2ca"

PATHS = {
    "sun": "M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19",
    "moon": "M20.8 14a9.2 9.2 0 0 1-11-11 9.2 9.2 0 1 0 11 11Z",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "welcome": "M3 10l9-7 9 7v10H15v-6H9v6H3z",
    "upload": "M12 16V3M6.5 8.5L12 3l5.5 5.5M3 15v5h18v-5",
    "sliders": "M3 6h3m4 0h11M3 12h11m4 0h3M3 18h5m4 0h9M6 4h4v4H6zM14 10h4v4h-4zM8 16h4v4H8z",
    "help": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9 9a3 3 0 1 1 4 3l-1 1v1M12 17h.01",
    "rail": "M3 4h18v16H3zM14 4v16",
    "suite": "M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4",
    "results": "M3 5h18v4H3zM5 9v11h14V9M9 13h6M10 16h4",
    "decision": "M9 3h6v5H9zM12 8v4M5 16v-4h14v4M2 16h6v5H2zM16 16h6v5h-6z",
    "relation": "M3 3v18h18M6 13h2v2H6zM10 7h2v2h-2zM13 11h2v2h-2zM17 4h2v2h-2zM18 15h2v2h-2z",
    "distribution": "M2 20h20M2 17C7 17 7 4 12 4s5 13 10 13M7 15v2m5-9v9m5-2v2",
    "campaign": "M5 9v7m14-7v6M9 5h6M6 16l9-9M2 5a3 3 0 1 0 6 0a3 3 0 1 0 -6 0M16 5a3 3 0 1 0 6 0a3 3 0 1 0 -6 0M2 19a3 3 0 1 0 6 0a3 3 0 1 0 -6 0M9 19h6M16 19a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
    "adaptive": "M3 4v16h18M6 15l5-6 4 3 6-8M16 4h5v5M9 16h.1M15 7h.1M18 16h.1",
    "robust": "M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM7 12h3l2-4 2 8 2-4h1",
    "bounds": "M3 19h18M3 19V4M5 14Q9 3 13 10T21 5M5 18l4-4 4 2 8-5",
    "statistics": "M2 19h20M2 16c6 0 5-12 10-12s4 12 10 12M12 8v2m0 3v2",
    "regions": "M3 4h18l-7 8v7l-4 2v-9zM7 8h10",
    "split": "M4 4h16v16H4zM10 4v16",
    "match": "M14 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0zM22 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0z",
    "fx": "M3 20q4 3 5-5l2-9q1-5 5-3M5 9h9m0 4 7 8m-7 0 7-8",
    "trash": "M3 6h18M9 3h6M5 6l1 15h12l1-15M10 10v7M14 10v7",
    "matrix": "M3 3h5v5H3zM3 11h5v4H3zM11 11h5v4h-5zM3 18h5v3H3zM11 18h5v3h-5zM19 18h2v3h-2zM12 7l3-4 5 4",
    "heat": "M3 4h18v16H3zM3 10h18M3 15h18M9 4v16M15 4v16M10 11l3 3M16 6l3 3",
    "composer": "M3 4h8v8H3zM14 4h7v5h-7zM3 15h8v5H3zM14 12h7v8h-7z",
    "studio": "M3 4h18v15H3zM16 4v15M5 15l4-5 2 2 3-4M6 7h.1",
    "save": "M4 3h12l5 5v13H4zM8 3v6h7V3M8 21v-8h9v8",
    "guide": "M3 19h18M6 16V5m4 11V9m4 7V5m4 11V9",
    "bars": "M3 7h6m-3 0v11m-3 0h6M15 3h6m-3 0v11m-3 0h6M4 12h4m8-4h4",
    "page": "M5 3h14v18H5zM8 7h8m-8 4h8m-8 4h4",
    "curves": "M2 18C7 18 6 5 12 5S17 17 22 17M2 11C8 11 8 20 13 20S18 6 22 6",
    "eye": "M2 12Q12 -2 22 12Q12 26 2 12M12 9a3 3 0 1 0 .01 0",
    "hidden": "M3 3l18 18M2 12Q5 7 7 7M11 5q6 0 11 7l-3 4M5 15q5 6 11 3",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "hist": "M3 20V12h4v8m0-12h4v12m0-16h4v16m0-10h4v10M2 20h20",
    "folder": "M3 17V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v2M3 18l2-7h17l-2.5 8H4z",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4",
    "scatter": "M3 3v18h18M7 15h.1M9 9h.1M12 13h.1M15 7h.1M17 11h.1M20 4h.1",
    "table": "M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1M3 9h18M3 14h18M10 9v11",
    "columns": "M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1M9 4v16M15 4v16",
    "file": "M5 3h9l5 5v13H5zM14 3v6h5M8 13h8m-8 4h6",
    "plus": "M12 5v14M5 12h14",
    "close": "M6 6l12 12M18 6 6 18",
    "down": "M6 9l6 6 6-6",
    "up": "M6 15l6-6 6 6",
    "axes": "M4 3v17h17M8 16l4-6 3 2 5-7",
    "filter": "M3 5h18l-7 8v6l-4 2v-8z",
    "swap": "M8 4v16m-4-4 4 4 4-4M16 20V4m-4 4 4-4 4 4",
    "check": "M4 12l5 5L20 6",
    "expand": "M4 9V4h5M15 4h5v5m0 6v5h-5M9 20H4v-5",
    "collapse": "M4 9h5V4m6 0v5h5m0 6h-5v5m-6 0v-5H4",
    "box": "M2 8V3h5m4 0h5v5m0 4v4h-5m-4 0H2v-4M12 12l9 9",
    "profile": "M2 16C2 9 12 2 18 3S23 12 17 17S2 24 2 16ZM7 14C7 11 13 7 16 8S17 13 14 15S7 18 7 14Z",
    "target": "M12 2v5m0 10v5M2 12h5m10 0h5M12 5a7 7 0 1 0 .01 0",
    "grid": "M8 3v18m8 0V3M3 8h18M3 16h18",
    "pan": "M8 12V5a1.5 1.5 0 0 1 3 0v6-8a1.5 1.5 0 0 1 3 0v8-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v7q0 7-7 7h-1q-4 0-7-5l-3-5q0-2 2-2l4 4z",
    "zoom": "M17 17l5 5M10 2a8 8 0 1 0 .01 0M10 6v8m-4-4h8",
    "reset": "M3 10a9 9 0 1 1 1 7M3 4v6h6",
    "adjust": "M4 6h5m4 0h7M4 12h9m4 0h3M4 18h3m4 0h9M9 4v4h4V4zM13 10v4h4v-4zM7 16v4h4v-4z",
    "pointer": "M5 3l15 9-7 1 4 7-3 1-4-7-5 5z",
    "edit": "M4 16 16 4l4 4L8 20H4zM13 7l4 4",
    "library": "M4 4v16M8 4v16M12 4v16m3-15 5 14",
    "copy": "M8 9h12v12H8zM4 16V4h12",
    "info": "M12 3a9 9 0 1 0 .01 0M12 11v5m0-9v.5",
    "point": "M12 7a5 5 0 1 0 .01 0",
    "arrow": "M5 19 19 5M8 5h11v11",
    "data": "M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0v12a9 3.5 0 1 0 18 0V6M3 12a9 3.5 0 1 0 18 0",
}


def _brand(size):
    """A binned spectrum. Keep the silhouette legible in small window icons."""
    small = size < 24
    if small:
        heights = (6, 13, 18, 10, 4)
    else:
        heights = (4, 9, 15, 18, 12, 7, 3.5)
    tones = (
        ("#36ceb7", "#55dce1", "#69b6ff", "#9e9afe", "#c28bff") if small else
        ("#36ceb7", "#42dacc", "#53d6ee", "#69b6ff", "#8b9cfe", "#ac92ff", "#ce8afb")
    )
    step = 22 / len(heights)
    width = step - (1.05 if small else 0.66)
    parts = []
    for i, (height, tone) in enumerate(zip(heights, tones)):
        x = 12 + (i - len(heights) / 2) * step + (step - width) / 2
        y = 20 - height
        # Flat baseline, gently rounded upper corners and separate bin caps.
        parts.append(
            f'<path fill="{tone}" d="M{x} 20 V{y + .75} q0 -.75 .75 -.75 '
            f'h{width - 1.5} q.75 0 .75 .75 V20 Z"/>'
        )
        if not small:
            parts.append(
                f'<path fill="#162762" fill-opacity=".24" '
                f'd="M{x} 20 v{-height * .43} l{width} {-height * .24} V20 Z"/>'
            )
    parts.append('<path d="M1.6 22H22.4" stroke="#8999ee" stroke-width="1.25"/>')
    return "".join(parts)


def pix(name, color=SUB, size=18):
    if name == "brand":
        part = _brand(size)
    elif name == "hue":
        part = "".join([
            f'<circle cx="{x}" cy="{y}" r="5" fill="{c}" opacity=".94"/>'
            for x, y, c in [(12, 7, "#a08bff"), (7, 15, "#45dbc2"), (17, 15, "#ffbd78")]
        ])
    else:
        part = f'<path d="{PATHS[name]}" stroke="{color}" stroke-width="{1.85 if name != "scatter" else 2.35}"/>'
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round">'
        + part
        + "</svg>"
    )
    p = QPixmap(size * 3, size * 3)
    p.fill(Qt.transparent)
    paint = QPainter(p)
    QSvgRenderer(QByteArray(svg.encode())).render(paint)
    paint.end()
    p.setDevicePixelRatio(3)
    return p


def icon(name, color=SUB, size=18):
    if name == "brand":
        i = QIcon()
        for side in (16, 20, 24, 32, 48, 64, 128, 256):
            mark = pix("brand", color, side).scaled(side, side, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            mark.setDevicePixelRatio(1)
            i.addPixmap(mark)
        return i
    i = QIcon(pix(name, color, size))
    if name != "hue":
        i.addPixmap(pix(name, LAV, size), QIcon.Normal, QIcon.On)
    return i


def symbol(name, color=SUB, size=18):
    a = QLabel()
    a.setPixmap(pix(name, color, size))
    a.setFixedSize(size, size)
    return a


def font(px=13, bold=False, spacing=0):
    f = QFont("Inter")
    f.setPixelSize(px)
    f.setBold(bold)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def label(text="", size=13, col=TEXT, bold=False, spacing=0):
    a = QLabel()
    a.setTextFormat(Qt.PlainText)
    a.setText(text)
    a.setStyleSheet(f"color:{col};background:transparent")
    a.setFont(font(size, bold, spacing))
    return a


def btn(text="", image=None, hint="", kind="quiet", size=32, isize=17, color=None, *, factory=QPushButton):
    b = factory(text)
    b.setObjectName(kind)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(size)
    if image:
        b.setIcon(
            icon(image, color or ("#18132a" if kind == "primary" else SUB), isize)
        )
        b.setIconSize(QSize(isize, isize))
    if not text:
        b.setFixedWidth(size)
    b.setToolTip(hint)
    b.setAccessibleName(text.strip() or hint)
    b.setFont(font(13, kind == "primary"))
    b.setAutoDefault(False)
    return b


def stack(vertical=True, pad=0, gap=0, name=""):
    widget = QFrame()
    if name:
        widget.setObjectName(name)
    layout = (QVBoxLayout if vertical else QHBoxLayout)(widget)
    layout.setContentsMargins(*((pad,) * 4 if isinstance(pad, int) else pad))
    layout.setSpacing(gap)
    return widget, layout


def line(vertical=False):
    a = QFrame()
    a.setStyleSheet(f"background:{LINE};")
    if vertical:
        a.setFixedWidth(1)
    else:
        a.setFixedHeight(1)
    return a


class Combo(QComboBox):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(36)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(1)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setMaxVisibleItems(16)
        self.setFont(font(13))
        self.currentTextChanged.connect(self.setToolTip)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.drawPixmap(self.width() - 26, (self.height() - 16) // 2, pix("down", SUB, 16))
        p.end()

    def wheelEvent(self, e):
        e.ignore()


def setup(app):
    for file in (ROOT / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(file))
    app.setStyle("Fusion")
    app.setFont(font())
    app.setWindowIcon(icon("brand", size=56))
    pal = QPalette()
    for name, c in [
        ("Window", INK),
        ("WindowText", TEXT),
        ("Button", PANEL),
        ("ButtonText", TEXT),
        ("Base", PANEL),
        ("AlternateBase", "#161b27"),
        ("Text", TEXT),
        ("Highlight", "#3b355c"),
        ("HighlightedText", TEXT),
        ("PlaceholderText", MUTE),
    ]:
        pal.setColor(getattr(QPalette, name), QColor(c))
    app.setPalette(pal)
    app.setStyleSheet("""
    QWidget {color:#e8edf7; background:transparent; outline:none}
    QMainWindow, QDialog, QMessageBox, QFileDialog {background:#0d1019}
    QWidget#nextSteps {background:#131722;border-bottom:1px solid #282e3d}
    QFrame#workspaceStatus {background:#131722; border-top:1px solid #282e3d}
    QFrame#toolControls {background:qlineargradient(x1:0,y1:0,x2:0.3,y2:1,stop:0 #191e2c,stop:1 #131722);border:1px solid #2c3548;border-radius:13px}
    QFrame#toolControls QComboBox, QFrame#toolControls QLineEdit {border-radius:8px;background:#1a2030;border:1px solid #32394b}
    QFrame#toolControls QComboBox:focus, QFrame#toolControls QLineEdit:focus {border-color:#8271c9}
    QFrame#toolControls QScrollBar:vertical{width:5px}
    QFrame#toolControls QPushButton#primary {border-radius:9px}
    QFrame#viewStrip {background:#131722; border:1px solid #292f40;border-radius:10px}
    QFrame#bar {background:#131722; border-bottom:1px solid #292e3f}
    QFrame#inspectorRail {background:qlineargradient(x1:0,y1:0,x2:0.4,y2:1,stop:0 #191e2c,stop:1 #131722);border-left:1px solid #282e3d}
    QFrame#inspectorRail QComboBox, QFrame#inspectorRail QLineEdit {border-radius:8px;background:#1a2030;border:1px solid #32394b}
    QFrame#inspectorRail QComboBox:hover, QFrame#inspectorRail QComboBox:focus, QFrame#inspectorRail QLineEdit:focus {border:1px solid #8271c9}
    QFrame#inspectorRail QScrollBar:vertical{width:5px}
    QFrame#inspectorRail QScrollBar::handle:vertical {border-radius:2px}
    QFrame#inspectorRail QPushButton#tiny:checked {border-color:#8271c9}
    QFrame#inspectorRail QPushButton#primary {border-radius:9px}
    QFrame#side {background:#131722; border-left:1px solid #282e3d}
    QFrame#card {background:#111520; border:1px solid #292f40; border-radius:13px}
    QFrame#pill {background:#1c2131; border:1px solid #303649; border-radius:8px}
    QFrame#tool {background:#191e2c; border:1px solid #2b3144; border-radius:9px}
    QFrame#tag {background:#26243f; border-radius:6px}
    QPushButton {border:1px solid #363c50;background:#1a2030;border-radius:7px;padding:0 12px;color:#e7eaf6}
    QPushButton#quiet, QPushButton#nav, QPushButton#tiny {border:1px solid transparent;background:transparent;color:#a9b3c9;padding:0 5px}
    QPushButton#nav {padding:0 8px;border-radius:7px}
    QPushButton#tiny {border-color:#32384b;color:#9faac2;background:#191e2b;padding:0 6px}
    QPushButton:hover,QPushButton#quiet:hover,QPushButton#nav:hover,QPushButton#tiny:hover {background:#282e43;color:white}
    QPushButton:checked,QPushButton#nav:checked,QPushButton#quiet:checked,QPushButton#tiny:checked {color:#ccbeff;background:#302b4e;border:1px solid #443962}
    QPushButton#primary {background:#b5a2ff;border:1px solid #c3b5ff;color:#1a1132;padding:0 15px}
    QPushButton#primary:hover {background:#c9baff}
    QPushButton#action {background:#24223c;border:1px solid #42375f;color:#cebeff;padding:0 8px}
    QPushButton#action:hover {background:#393354}
    QPushButton:focus,QPushButton#quiet:focus,QPushButton#nav:focus {border:1px solid #8271c9}
    QPushButton:disabled,QComboBox:disabled,QPushButton#tiny:disabled,QPushButton#primary:disabled {color:#687188;background:#191c29;border-color:#292f41}
    QPushButton::menu-indicator {width:0px}
    QMenu, QComboBox QAbstractItemView {background:#1a1f30;color:#e9edff;border:1px solid #40465c;padding:4px;selection-background-color:#393356;selection-color:#eeeaff}
    QMenu::item {padding:7px 22px 7px 12px;border-radius:4px}
    QMenu::item:selected {background:#3b3457}
    QMenu::separator {background:#373e4e;height:1px;margin:4px}
    QSpinBox#recordNumber {background:#191e2b;border:1px solid #32394b;border-radius:7px;padding:0 2px;selection-color:white;selection-background-color:#524487}
    QSpinBox#recordNumber:focus {border-color:#8876ce}
    QComboBox, QLineEdit {background:#191e2b;border:1px solid #32394b;border-radius:7px;padding:0 10px;selection-color:white;selection-background-color:#524487}
    QComboBox {padding-right:29px}
    QComboBox::drop-down {width:0px;border:0}
    QComboBox:hover,QLineEdit:focus,QComboBox:focus {border-color:#8876ce}
    QComboBox QAbstractItemView::item {height:28px;min-height:28px}
    QTableView, QTreeWidget {qproperty-alternatingRowColors:true;border:0px;background:#101623;alternate-background-color:#1b263b;color:#d1d9ea;gridline-color:#282e3d;selection-background-color:#302d50;selection-color:#e4ddff}
    QTableView::item {padding:0 8px;border-bottom:1px solid #26344c}
    QTableView::item:hover:!selected {background:#293a53}
    QHeaderView {background:#191e2d;border:0px}
    QHeaderView::section {color:#9eabc5;background:#191e2d;padding:0 10px;border:0px;border-bottom:1px solid #292f40}
    QDialog QTabWidget::pane {background:#131722;border:1px solid #363c50;border-radius:5px}
    QDialog QTabBar::tab {background:#191e2b;color:#a9b3c9;padding:7px 13px}
    QDialog QTabBar::tab:selected {background:#20354c;color:#9ce9ff;font-weight:bold}
    QToolTip {background:#23293b;color:#f5f6ff;border:1px solid #636f8e;padding:7px}
    QScrollArea {border:0;background:transparent}
    QScrollBar:vertical{background:transparent;width:9px}
    QScrollBar:horizontal{background:transparent;height:9px}
    QScrollBar::handle{background:#3b4359;border-radius:4px;min-height:24px;min-width:24px}
    QScrollBar::handle:hover{background:#656f90}
    QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0}
    QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
    QProgressBar {background:#2e3445;border:0;border-radius:3px}
    QProgressBar::chunk {background:#ae98fc;border-radius:3px}
    QSlider::groove:horizontal{height:4px;background:#363b51;border-radius:2px}
    QSlider::sub-page:horizontal{background:#a195fe;border-radius:2px}
    QSlider::handle:horizontal{background:#c4b6ff;width:12px;margin:-4px 0;border-radius:6px}
    """)

    from .appearance import install

    install(app)
    from .figure_tools import install as install_figure_tools

    install_figure_tools(app)
