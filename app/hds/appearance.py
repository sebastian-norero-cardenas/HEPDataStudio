# SPDX-License-Identifier: GPL-3.0-only
"""Workspace preferences. Plot palettes and print specifications are independent."""

import os
import re
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

ACCENTS = {
    "Iris": ("#b5a2ff", "#6447be", "#302b4e", "#ede8fd"),
    "Lagoon": ("#60e0ca", "#006d65", "#153b3e", "#cfefec"),
    "Sky": ("#7ecbff", "#155a9d", "#1b3453", "#dfedfc"),
    "Ember": ("#f9bc80", "#90470c", "#483127", "#fbe7d3"),
}
MODES = ("Dark", "Light")


def settings():
    folder = (
        Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        / "HEP-Data-Studio"
    )
    return QSettings(str(folder / "workspace.ini"), QSettings.IniFormat)


def prefs():
    store = settings()
    mode, accent = store.value("mode"), store.value("accent")
    return (mode if mode in MODES else "Dark", accent if accent in ACCENTS else "Iris")


def current():
    """Read the live preference even if settings could not be persisted."""
    app = QApplication.instance()
    return app.property("hdsMode") or "Dark", app.property("hdsAccent") or "Iris"


def on_change(slot):
    QApplication.instance()._hds_ink.changed.connect(slot)


def light():
    return QApplication.instance().property("hdsMode") == "Light"


def pigment(v):
    c = QColor(v)
    if light() and c.lightnessF() > 0.48:
        c.setHslF(c.hslHueF(), min(0.83, c.hslSaturationF()), 0.32)
    return c.name()


# Inline labels, separators and panel backgrounds created by individual editors.
def inline(qss):
    if not light() and QApplication.instance().property("hdsAccent") == "Iris":
        return qss
    accent = ACCENTS[QApplication.instance().property("hdsAccent") or "Iris"]

    def change(m):
        col = m[0].lower()
        if col in ("#b7a5ff", "#b5a2ff", "#ccbeff"):
            return accent[int(light())]
        if not light():
            return col
        if col in ("#eff1fb", "#e8edf7", "#edf2ff", "#ffffff", "#f2f5ff"):
            return "#182842"
        if col in ("#a3aec4", "#8793ac", "#9daec9", "#a9b3c9"):
            return "#4f617b"
        if col in ("#131722", "#111520", "#0d1019"):
            return "#ffffff"
        if QColor(col).lightnessF() < 0.28:
            return "#d9e1ee" if QColor(col).lightnessF() > 0.16 else "#eef2f8"
        return pigment(col)

    return re.sub(r"#[0-9a-fA-F]{6}\b", change, qss)


class LocalInk(QObject):
    changed = Signal()
    busy = False

    def apply(self, w):
        # Repolish only the widgets on screen. Hidden tools catch up on Show.
        target = light()
        if bool(w.property("hdsLight")) != target:
            self.busy = True
            try:
                w.setProperty("hdsLight", target)
                style = w.style()
                style.unpolish(w)
                style.polish(w)
            finally:
                self.busy = False
        if w.windowType() == Qt.ToolTip:
            # A source label can pass its transparent inline background to the tip.
            # Specify an opaque surface directly on the popup instead.
            pal = QToolTip.palette()
            bg = pal.color(QPalette.ToolTipBase).name()
            fg = pal.color(QPalette.ToolTipText).name()
            css = f"QToolTip {{background-color:{bg};color:{fg};}}"
            if w.styleSheet() != css:
                self.busy = True
                try:
                    w.setStyleSheet(css)
                finally:
                    self.busy = False
            return
        q = w.styleSheet()
        if not q or "#" not in q or self.busy:
            return
        if q != getattr(w, "_hds_last", None):
            w._hds_original = q
        mapped = inline(w._hds_original)
        w._hds_last = mapped
        if q != mapped:
            self.busy = True
            try:
                w.setStyleSheet(mapped)
            finally:
                self.busy = False

    def eventFilter(self, w, e):
        if (
            not self.busy
            and e.type() in (QEvent.Show, QEvent.StyleChange)
            and isinstance(w, QWidget)
            and (e.type() == QEvent.Show or w.isVisible())
        ):
            self.apply(w)
        return False


def install(app):
    app._hds_css = app.styleSheet()
    app._hds_palette = QPalette(app.palette())
    app._hds_ink = LocalInk(app)

    apply(*prefs(), remember=False)


def _theme(mode, accent):
    app = QApplication.instance()
    bg, foc, active, subtle = ACCENTS[accent]
    islight = mode == "Light"
    colors = {
        "#b5a2ff": bg,
        "#c3b5ff": bg,
        "#302b4e": active,
        "#443962": bg,
        "#ccbeff": bg,
        "#3b355c": active,
        "#8271c9": bg,
        "#302d50": active,
        "#a195fe": bg,
        "#ae98fc": bg,
        "#c4b6ff": bg,
        "#c9baff": QColor(bg).lighter(110).name(),
    }
    palette = QPalette(app._hds_palette)
    palette.setColor(QPalette.Highlight, QColor(active))
    if islight:
        colors.update(
            {
                "#101623": "#ffffff",
                "#1b263b": "#e9f0fb",
                "#26344c": "#d5e0ef",
                "#293a53": "#d5e6fb",
                "#483e76": foc,
                "#20354c": "#d6e7f9",
                "#9ce9ff": "#103e6a",
                "#397695": "#5684ae",
                "#334f69": "#b5cbdf",
                "#23293b": "#f8fbff",
                "#f5f6ff": "#182842",
                "#636f8e": "#6482a1",
                "#0d1019": "#f2f5fb",
                "#131722": "#ffffff",
                "#111520": "#ffffff",
                "#e8edf7": "#192b49",
                "#e7eaf6": "#1a3152",
                "#1a2030": "#ffffff",
                "#363c50": "#ccd6e6",
                "#1c2131": subtle,
                "#191e2c": "#f6f8fc",
                "#26243f": subtle,
                "#191e2b": "#f4f7fc",
                "#a9b3c9": "#445c78",
                "#9faac2": "#38506f",
                "#282e43": foc,
                "#302b4e": subtle,
                "#443962": foc,
                "#ccbeff": foc,
                "#b5a2ff": foc,
                "#c3b5ff": foc,
                "#1a1132": "#ffffff",
                "#c9baff": QColor(foc).darker(118).name(),
                "#24223c": subtle,
                "#42375f": foc,
                "#cebeff": foc,
                "#393354": "#dae3ef",
                "#191c29": "#e7ecf4",
                "#687188": "#8090a7",
                "#1a1f30": "#ffffff",
                "#e9edff": "#12213a",
                "#40465c": "#c8d1de",
                "#141925": "#f5f8fd",
                "#d1d9ea": "#243654",
                "#302d50": subtle,
                "#e4ddff": foc,
                "#20263a": "#e2eaf7",
                "#191e2d": "#edf2f9",
                "#9eabc5": "#455c7a",
                "#3b4359": "#bbc8da",
                "#656f90": "#7990af",
                "#363b51": "#d9e2f2",
                "#2e3445": "#cfd7e6",
                "#a195fe": foc,
                "#ae98fc": foc,
                "#c4b6ff": foc,
                "#3b3457": foc,
                "#393356": foc,
                "#524487": foc,
                "#8271c9": foc,
                **dict.fromkeys(
                    [
                        "#292e3f",
                        "#282e3d",
                        "#292f40",
                        "#303649",
                        "#2b3144",
                        "#32384b",
                        "#292f41",
                        "#373e4e",
                        "#32394b",
                        "#212737",
                    ],
                    "#d9e1ee",
                ),
            }
        )
        for name, value in {
            "Window": "#f2f5fb",
            "WindowText": "#192b49",
            "Button": "#ffffff",
            "ButtonText": "#203755",
            "Base": "#ffffff",
            "AlternateBase": "#f4f7fc",
            "Text": "#1b304d",
            "Highlight": foc,
            "HighlightedText": "#ffffff",
            "PlaceholderText": "#617695",
        }.items():
            palette.setColor(getattr(QPalette, name), QColor(value))
    palette.setColor(QPalette.ToolTipBase, QColor("#f8fbff" if islight else "#23293b"))
    palette.setColor(QPalette.ToolTipText, QColor("#182842" if islight else "#f5f6ff"))
    css = re.sub(r"#[0-9a-f]{6}\b", lambda m: colors.get(m[0], m[0]), app._hds_css)
    return css, palette


def _light_rules(css):
    # Qualify the final widget in each selector, before any state or subcontrol.
    def qualify(match):
        selectors = []
        for raw in match.group(1).split(","):
            widget, sep, state = raw.strip().partition(":")
            selectors.append(f'{widget}[hdsLight="true"]{sep}{state}')
        return "\n" + ", ".join(selectors) + " {"

    return re.sub(r"([^{}]+)\{", qualify, css)


def apply(mode, accent, remember=True):
    app = QApplication.instance()
    islight = mode == "Light"
    if getattr(app, "_hds_theme_accent", None) != accent:
        dark_css, dark_palette = _theme("Dark", accent)
        light_css, light_palette = _theme("Light", accent)
        app._hds_themes = (dark_palette, light_palette)
        app._hds_rules = dark_css + _light_rules(light_css)
        app._hds_theme_accent = accent
    app.setProperty("hdsMode", mode)
    app.setProperty("hdsAccent", accent)
    palette = app._hds_themes[int(islight)]
    watcher = app._hds_ink
    app.removeEventFilter(watcher)
    watcher.busy = True
    try:
        app.setPalette(palette)
        QToolTip.setPalette(palette)
        if app.styleSheet() != app._hds_rules:
            app.setStyleSheet(app._hds_rules)
    finally:
        watcher.busy = False
    for widget in app.allWidgets():
        if widget.isVisible():
            watcher.apply(widget)
            widget.update()
    app.installEventFilter(watcher)
    watcher.changed.emit()
    if remember:
        st = settings()
        st.setValue("mode", mode)
        st.setValue("accent", accent)
        st.sync()
        if st.status() != QSettings.NoError:
            raise OSError(
                "Theme applied for this session. Could not write preferences."
            )
