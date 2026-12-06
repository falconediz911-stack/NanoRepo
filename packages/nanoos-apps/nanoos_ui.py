#!/usr/bin/env python3
"""NanoOS shared application UI kit (NanoOS 2.0: simple and flat).

One window, one set of widgets and one stylesheet for every NanoOS app
(Welcome, Control Center, Kernel Manager, Game Mode):

  NanoShell      sidebar with the pages, page area, status line, output
                 panel and a pkexec process runner
  ActionCard     icon + title + description + badge + one button
  StatTile       value with a small line graph (dashboards)
  NanoButton     flat button (sidebar entry or action)
  SmoothScrollArea, FadingScrollBar   the NanoOS scroll bar, smooth scrolling

Two looks only: Light and Dark. The choice is the user's
(~/.config/nanoos/apps.conf: theme=light|dark|system, default system, which
follows the desktop's light or dark colours). The only animation left is
the NanoOS scroll bar and its smooth scrolling.
"""

import shutil
from collections import deque
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPointF, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QScrollArea, QScrollBar, QSizePolicy, QStackedWidget,
    QVBoxLayout, QWidget,
)

NANOOS_APPS_VERSION = "2.0"
SETTINGS_FILE = Path.home() / ".config" / "nanoos" / "apps.conf"

# ------------------------------------------------------------------ looks
PALETTES = {
    "light": {
        "window": "#f5f6f7", "sidebar": "#eceef0", "card": "#ffffff", "border": "#d9dce0",
        "text": "#1f2328", "muted": "#5f6670", "accent": "#2f6fdb", "accent_text": "#ffffff",
        "accent_hover": "#255cc0", "hover": "#e2e5e9", "active": "#dde7fb",
        "ok": "#1f7a45", "ok_bg": "#e3f3e9", "warn": "#8a5a00", "warn_bg": "#fbf0d9",
        "bad": "#b3261e", "bad_bg": "#fbe4e2", "disabled": "#a3a8ae", "disabled_bg": "#e6e8eb",
    },
    "dark": {
        "window": "#1b1d21", "sidebar": "#16181b", "card": "#24272c", "border": "#33373e",
        "text": "#e8eaed", "muted": "#a0a6ae", "accent": "#5b93f0", "accent_text": "#0d1117",
        "accent_hover": "#7aa8f3", "hover": "#2c3036", "active": "#24334d",
        "ok": "#7fd19f", "ok_bg": "#1d3326", "warn": "#f0c46a", "warn_bg": "#3a3020",
        "bad": "#f28b82", "bad_bg": "#3d2424", "disabled": "#6b7078", "disabled_bg": "#2a2d32",
    },
}


def theme_setting():
    """'light', 'dark' or 'system' from the apps settings file."""
    try:
        for line in SETTINGS_FILE.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "theme" and value.strip().lower() in ("light", "dark", "system"):
                return value.strip().lower()
    except OSError:
        pass
    return "system"


def save_theme_setting(value):
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(f"theme={value}\n", encoding="utf-8")


def current_mode():
    """'light' or 'dark' for this run."""
    setting = theme_setting()
    if setting in ("light", "dark"):
        return setting
    app = QApplication.instance()
    if app is not None:
        hints = app.styleHints()
        scheme = getattr(hints, "colorScheme", lambda: None)()
        if scheme == Qt.ColorScheme.Dark:
            return "dark"
        if scheme == Qt.ColorScheme.Light:
            return "light"
        window = app.palette().color(QPalette.ColorRole.Window)
        return "dark" if window.lightness() < 128 else "light"
    return "dark"


def colors():
    return PALETTES[current_mode()]


# ------------------------------------------------------------------ icons
_ICON_THEME_READY = False


def _ensure_icon_theme():
    """Icons must work outside Plasma too (Hyprland, Sway, a bare session)."""
    global _ICON_THEME_READY
    if _ICON_THEME_READY:
        return
    _ICON_THEME_READY = True
    import os
    paths = list(QIcon.themeSearchPaths())
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for base in [str(Path.home() / ".local/share"), *data_dirs.split(":")]:
        candidate = str(Path(base) / "icons")
        if candidate not in paths and Path(candidate).is_dir():
            paths.append(candidate)
    QIcon.setThemeSearchPaths(paths)
    if QIcon.themeName() in ("", "hicolor") or not QIcon.hasThemeIcon("go-home"):
        dark = current_mode() == "dark"
        for theme in (("breeze-dark", "breeze") if dark else ("breeze", "breeze-dark")) + ("Papirus", "Adwaita"):
            if any((Path(p) / theme / "index.theme").is_file() for p in paths):
                QIcon.setThemeName(theme)
                break


def theme_icon(names):
    """First icon of `names` (a name or a list) the icon theme has, or a null QIcon."""
    _ensure_icon_theme()
    if isinstance(names, QIcon):
        return names
    if isinstance(names, str):
        names = [names]
    for name in names or ():
        if name and QIcon.hasThemeIcon(name):
            return QIcon.fromTheme(name)
    return QIcon()


# ------------------------------------------------------------------ widgets
def _font(bold=False):
    font = QApplication.font() if QApplication.instance() else QFont()
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def button_width(text):
    width = QFontMetrics(_font(True)).horizontalAdvance(str(text))
    return max(84, min(240, width + 32))


class NanoButton(QWidget):
    """Flat button. variant: "nav" (sidebar entry), "primary", "secondary"."""
    clicked = Signal()

    def __init__(self, text, variant="nav", icon=None):
        super().__init__()
        self.text_value = str(text)
        self.variant = variant
        self.icon = theme_icon(icon) if icon else QIcon()
        self.hovered = False
        self.pressed = False
        self.active = False
        self.locked = False
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_active(self, active):
        self.active = active
        self.update()

    def enterEvent(self, event):
        self.hovered = True
        self.update()

    def leaveEvent(self, event):
        self.hovered = False
        self.pressed = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed = True

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            was_pressed, self.pressed = self.pressed, False
            if was_pressed and self.rect().contains(event.position().toPoint()):
                self.clicked.emit()

    def paintEvent(self, event):
        c = colors()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        border = None
        if not self.isEnabled():
            background, foreground = QColor(c["disabled_bg"]), QColor(c["disabled"])
        elif self.variant == "primary":
            background = QColor(c["accent_hover"] if self.hovered else c["accent"])
            foreground = QColor(c["accent_text"])
        elif self.variant == "secondary":
            background = QColor(c["hover"] if self.hovered else c["card"])
            foreground, border = QColor(c["text"]), QColor(c["border"])
        else:
            background = QColor(c["active"] if self.active else (c["hover"] if self.hovered else "transparent"))
            foreground = QColor(c["text"])
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)
        if background.alpha():
            painter.fillPath(path, background)
        if border is not None:
            painter.setPen(QPen(border, 1))
            painter.drawPath(path)
        painter.setPen(foreground)
        painter.setFont(_font(self.variant != "nav" or self.active))
        if self.variant == "nav":
            left = 12
            if not self.icon.isNull():
                mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
                self.icon.paint(painter, rect.left() + 10, rect.center().y() - 8, 16, 16,
                                Qt.AlignmentFlag.AlignCenter, mode)
                left = 36
            text_rect = rect.adjusted(left, 0, -8, 0)
            flags = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        else:
            text_rect = rect.adjusted(8, 0, -8, 0)
            flags = Qt.AlignmentFlag.AlignCenter
        metrics = QFontMetrics(painter.font())
        painter.drawText(text_rect, flags,
                         metrics.elidedText(self.text_value, Qt.TextElideMode.ElideRight, text_rect.width()))
        painter.end()

    def set_text(self, text):
        self.text_value = str(text)
        self.setToolTip(self.text_value)
        if self.variant != "nav":
            self.setFixedWidth(button_width(self.text_value))
        self.update()


# ---- the NanoOS scroll bar and smooth scrolling (kept from NanoOS 1.x)
class FadingScrollBar(QScrollBar):
    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Vertical, parent)

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.hovered = False
        self.dragging = False
        self.drag_offset = 0

        self.fade_value = 0.0
        self.fade_start = 0.0
        self.fade_target = 0.0
        self.fade_clock = QElapsedTimer()

        self.fade_timer = QTimer(self)
        self.fade_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.fade_timer.setInterval(4)
        self.fade_timer.timeout.connect(self.animate_fade)

        # Smooth sticky-arrow animation.
        self.arrow_position = 8.0
        self.arrow_start = 8.0
        self.arrow_target = 8.0
        self.arrow_clock = QElapsedTimer()

        self.arrow_timer = QTimer(self)
        self.arrow_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.arrow_timer.setInterval(4)
        self.arrow_timer.timeout.connect(self.animate_arrow)

        self.valueChanged.connect(self.update_arrow_target)
        self.rangeChanged.connect(
            lambda *_: self.update_arrow_target()
        )

        QTimer.singleShot(
            0,
            self.update_arrow_target,
        )

        self.setStyleSheet(
            "QScrollBar { background: transparent; border: none; }"
        )

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(30)
        return size

    def enterEvent(self, event):
        self.hovered = True
        self.fade_to(1.0)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        if not self.dragging:
            self.hovered = False
            self.fade_to(0.0)

        self.update()
        super().leaveEvent(event)

    def fade_to(self, target):
        self.fade_start = self.fade_value
        self.fade_target = target
        self.fade_clock.restart()
        self.fade_timer.start()

    def animate_fade(self):
        progress = self.fade_clock.elapsed() / 180.0

        if progress >= 1.0:
            self.fade_value = self.fade_target
            self.fade_timer.stop()
            self.update()
            return

        eased = 1.0 - (1.0 - progress) ** 3

        self.fade_value = (
            self.fade_start
            + (self.fade_target - self.fade_start) * eased
        )

        self.update()

    def scrollbar_geometry(self):
        arrow_zone = 12
        gap = 4

        # Keep the pill below the REAL top arrow position.
        # This prevents the Dynamic Island pill from overlapping
        # the arrow when the first option is at the top of the page.
        arrow_y = int(self.top_arrow_position())

        top = max(
            arrow_zone + gap,
            arrow_y + 6,
        )

        bottom = self.height() - arrow_zone - gap

        track_height = max(
            1,
            bottom - top,
        )

        minimum = self.minimum()
        maximum = self.maximum()
        page = self.pageStep()

        if maximum <= minimum:
            thumb_height = track_height
            thumb_y = top
        else:
            total = (maximum - minimum) + page

            ratio = page / max(1, total)

            thumb_height = max(
                58,
                int(track_height * ratio),
            )

            thumb_height = min(
                thumb_height,
                track_height,
            )

            travel = max(
                0,
                track_height - thumb_height,
            )

            position = (
                self.value() - minimum
            ) / max(
                1,
                maximum - minimum,
            )

            thumb_y = top + int(
                travel * position
            )

        return (
            arrow_zone,
            top,
            bottom,
            track_height,
            thumb_y,
            thumb_height,
        )



    def top_arrow_target_position(self):
        ceiling = 8.0

        # Walk up the widget hierarchy until we find
        # the actual QScrollArea.
        scroll_area = self.parentWidget()

        while (
            scroll_area is not None
            and not isinstance(scroll_area, QScrollArea)
        ):
            scroll_area = scroll_area.parentWidget()

        if scroll_area is None:
            return ceiling

        content = scroll_area.widget()

        if content is None:
            return ceiling

        cards = [
            widget
            for widget in content.findChildren(QFrame)
            if widget.objectName() == "actionCard"
        ]

        if not cards:
            return ceiling

        # The card highest on screen is the first option.
        first_card = min(
            cards,
            key=lambda widget:
                widget.mapToGlobal(
                    widget.rect().topLeft()
                ).y()
        )

        first_global = first_card.mapToGlobal(
            first_card.rect().topLeft()
        )

        first_y = self.mapFromGlobal(
            first_global
        ).y()

        # Exact NanoOS rule:
        # top arrow = 13px above the first option.
        desired = first_y - 13.0

        # Never allow the arrow above the scrollbar ceiling.
        return max(
            ceiling,
            desired,
        )

    def update_arrow_target(self):
        target = self.top_arrow_target_position()

        if abs(target - self.arrow_target) < 0.01:
            return

        self.arrow_start = self.arrow_position
        self.arrow_target = target
        self.arrow_clock.restart()
        self.arrow_timer.start()

    def animate_arrow(self):
        elapsed = self.arrow_clock.elapsed()

        # Longer animation = softer transition.
        duration = 210.0

        progress = elapsed / duration

        if progress >= 1.0:
            self.arrow_position = self.arrow_target
            self.arrow_timer.stop()
            self.update()
            return

        # Smooth cubic ease-out.
        eased = 1.0 - (1.0 - progress) ** 3

        self.arrow_position = (
            self.arrow_start
            + (
                self.arrow_target
                - self.arrow_start
            ) * eased
        )

        self.update()

    def top_arrow_position(self):
        return self.arrow_position


    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing,
            True,
        )

        (
            arrow_zone,
            top,
            bottom,
            track_height,
            thumb_y,
            thumb_height,
        ) = self.scrollbar_geometry()

        # Quiet -> accent fade, in the current Light/Dark look.
        dark = QColor(colors()["border"])
        blue = QColor(colors()["accent"])

        r = int(
            dark.red()
            + (blue.red() - dark.red()) * self.fade_value
        )

        g = int(
            dark.green()
            + (blue.green() - dark.green()) * self.fade_value
        )

        b = int(
            dark.blue()
            + (blue.blue() - dark.blue()) * self.fade_value
        )

        # -------------------------------------------------
        # Dynamic Island-style pill.
        # -------------------------------------------------

        pill_width = 22
        pill_x = (self.width() - pill_width) // 2

        pill = QPainterPath()

        pill.addRoundedRect(
            pill_x,
            thumb_y,
            pill_width,
            thumb_height,
            pill_width / 2,
            pill_width / 2,
        )

        painter.fillPath(
            pill,
            QColor(r, g, b),
        )

        # -------------------------------------------------
        # Top + bottom chevrons.
        # -------------------------------------------------

        alpha = 235 if self.hovered or self.dragging else 150

        pen = QPen(
            QColor(120, 145, 160, alpha)
        )

        pen.setWidthF(2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        painter.setPen(pen)

        center = self.width() / 2

        top_center = self.top_arrow_position()
        bottom_center = self.height() - arrow_zone / 2

        # Up chevron.
        painter.drawLine(
            int(center - 4),
            int(top_center + 1),
            int(center),
            int(top_center - 3),
        )

        painter.drawLine(
            int(center),
            int(top_center - 3),
            int(center + 4),
            int(top_center + 1),
        )

        # Down chevron.
        painter.drawLine(
            int(center - 4),
            int(bottom_center - 1),
            int(center),
            int(bottom_center + 3),
        )

        painter.drawLine(
            int(center),
            int(bottom_center + 3),
            int(center + 4),
            int(bottom_center - 1),
        )

        painter.end()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        (
            arrow_zone,
            top,
            bottom,
            track_height,
            thumb_y,
            thumb_height,
        ) = self.scrollbar_geometry()

        y = int(event.position().y())

        # Top arrow.
        top_center = self.top_arrow_position()

        if abs(y - top_center) <= 10:
            self.setValue(
                self.value()
                - max(1, self.singleStep() * 3)
            )
            return

        # Bottom arrow.
        if y > self.height() - arrow_zone:
            self.setValue(
                self.value()
                + max(1, self.singleStep() * 3)
            )
            return

        # Thumb.
        if thumb_y <= y <= thumb_y + thumb_height:
            self.dragging = True
            self.drag_offset = y - thumb_y
            self.fade_to(1.0)
            self.update()
            return

        # Page click above/below thumb.
        if y < thumb_y:
            self.setValue(
                self.value() - self.pageStep()
            )
        elif y > thumb_y + thumb_height:
            self.setValue(
                self.value() + self.pageStep()
            )

    def mouseMoveEvent(self, event):
        if not self.dragging:
            return

        (
            arrow_zone,
            top,
            bottom,
            track_height,
            thumb_y,
            thumb_height,
        ) = self.scrollbar_geometry()

        travel = max(
            1,
            track_height - thumb_height,
        )

        position = (
            int(event.position().y())
            - self.drag_offset
            - top
        )

        position = max(
            0,
            min(travel, position),
        )

        ratio = position / travel

        new_value = (
            self.minimum()
            + int(
                ratio
                * (
                    self.maximum()
                    - self.minimum()
                )
            )
        )

        self.setValue(new_value)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = False
            self.update()



class SmoothScrollArea(QScrollArea):
    def __init__(self):
        super().__init__()

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )

        self.scrollbar = FadingScrollBar(self)
        self.setVerticalScrollBar(self.scrollbar)

        self.animation = QTimer(self)
        self.animation.setTimerType(
            Qt.TimerType.PreciseTimer
        )
        self.animation.setInterval(7)

        self.clock = QElapsedTimer()

        self.scroll_start = 0
        self.scroll_target = 0
        self.scroll_duration = 180
        self.animation.timeout.connect(
            self.animate_scroll
        )

    def wheelEvent(self, event):
        # NANOOS_WELCOME_SCROLL_SPEED_V2
        pixel = event.pixelDelta().y()
        angle = event.angleDelta().y()

        # One mouse-wheel notch (angleDelta 120) = 120 px; trackpads 1:1.
        # Same feel as Game Mode (nanoos_smooth_scroll).
        if pixel:
            delta = pixel
            multiplier = 1.0
        else:
            delta = angle
            multiplier = 1.0

        if delta == 0:
            event.ignore()
            return

        bar = self.verticalScrollBar()
        current = bar.value()

        # Accumulate new wheel inputs on the planned destination.
        # This prevents rapid wheel events from restarting a tiny scroll.
        if self.animation.isActive():
            base = self.scroll_target
        else:
            base = current

        self.scroll_start = current
        self.scroll_target = max(
            0,
            min(
                bar.maximum(),
                int(base - delta * multiplier),
            ),
        )

        if self.scroll_target == current:
            self.animation.stop()
            event.accept()
            return

        self.clock.restart()
        self.animation.start()
        event.accept()

    def animate_scroll(self):
        bar = self.verticalScrollBar()

        elapsed = self.clock.elapsed()
        progress = elapsed / self.scroll_duration

        if progress >= 1.0:
            bar.setValue(self.scroll_target)
            self.animation.stop()
            return

        eased = 1.0 - pow(1.0 - progress, 3)

        value = (
            self.scroll_start
            + (
                self.scroll_target
                - self.scroll_start
            ) * eased
        )

        bar.setValue(int(value))



class ActionCard(QFrame):
    """Title + description + one button. `fraction` adds a usage bar;
    `action_text=None` makes an information-only card; `enabled=False`
    shows a permanently disabled button."""

    BADGE_KINDS = {"ok": "badgeOk", "info": "badge", "warn": "badgeWarn", "bad": "badgeBad"}

    def __init__(self, title, description, action_text=None, callback=None,
                 fraction=None, enabled=True, icon=None, badge=None):
        super().__init__()
        self.setObjectName("actionCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.title_text = str(title)
        self.description_text = str(description)
        self.search_blob = f"{self.title_text} {self.description_text}".casefold()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        if icon:
            qicon = theme_icon(icon)
            if not qicon.isNull():
                mark = QLabel()
                mark.setPixmap(qicon.pixmap(QSize(28, 28), self.devicePixelRatioF() or 1.0))
                mark.setFixedSize(30, 30)
                layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignVCenter)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_label = QLabel(self.title_text)
        self.title_label.setObjectName("cardTitle")
        title_row.addWidget(self.title_label, 0)
        self.badge_label = QLabel()
        self.badge_label.setObjectName("badge")
        self.badge_label.hide()
        title_row.addWidget(self.badge_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        body.addLayout(title_row)
        self.desc_label = QLabel(self.description_text)
        self.desc_label.setObjectName("cardDescription")
        self.desc_label.setWordWrap(True)
        self.desc_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if self.description_text:
            body.addWidget(self.desc_label)
        if fraction is not None:
            fraction = max(0.0, min(1.0, float(fraction)))
            bar = QProgressBar()
            bar.setObjectName("usageBarBad" if fraction > 0.9 else "usageBarWarn" if fraction > 0.75 else "usageBar")
            bar.setTextVisible(False)
            bar.setRange(0, 1000)
            bar.setValue(int(fraction * 1000))
            body.addSpacing(4)
            body.addWidget(bar)
        layout.addLayout(body, 1)
        if badge:
            self.set_badge(*(badge if isinstance(badge, tuple) else (badge,)))

        self.action_button = None
        if not action_text:
            return
        button = NanoButton(action_text, "primary")
        button.locked = not enabled
        button.setEnabled(enabled)
        button.setFixedWidth(button_width(action_text))
        button.setToolTip(action_text)
        if callback is not None:
            button.clicked.connect(callback)
        self.action_button = button
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_badge(self, text=None, kind="ok"):
        if not text:
            self.badge_label.hide()
            return
        self.badge_label.setObjectName(self.BADGE_KINDS.get(kind, "badge"))
        self.badge_label.setText(str(text))
        self.badge_label.style().unpolish(self.badge_label)
        self.badge_label.style().polish(self.badge_label)
        self.badge_label.show()

    def set_description(self, text):
        self.description_text = str(text)
        self.desc_label.setText(self.description_text)
        self.search_blob = f"{self.title_text} {self.description_text}".casefold()

    def set_action(self, text=None, visible=True):
        if self.action_button is None:
            return
        if text:
            self.action_button.set_text(text)
        self.action_button.setVisible(visible)


class Sparkline(QWidget):
    """A plain line of the last `capacity` values."""

    def __init__(self, capacity=60, maximum=100.0, color=None):
        super().__init__()
        self.values = deque(maxlen=capacity)
        self.maximum = maximum
        self.auto_scale = maximum is None
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def push(self, value):
        self.values.append(max(0.0, float(value)))
        self.update()

    def set_color(self, color):
        """Kept for compatibility: the line always uses the accent colour."""

    def paintEvent(self, _event):
        if len(self.values) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 2, -1, -2)
        top = (max(self.values) if self.auto_scale else self.maximum) or 1.0
        step = rect.width() / max(1, self.values.maxlen - 1)
        start = rect.right() - step * (len(self.values) - 1)
        line = QPainterPath()
        for i, value in enumerate(self.values):
            point = QPointF(start + i * step, rect.bottom() - min(1.0, value / top) * rect.height())
            line.moveTo(point) if i == 0 else line.lineTo(point)
        painter.setPen(QPen(QColor(colors()["accent"]), 1.5))
        painter.drawPath(line)
        painter.end()


class StatTile(QFrame):
    """Dashboard tile: caption, value, detail line and a small graph."""

    def __init__(self, caption, icon=None, maximum=100.0, color=None):
        super().__init__()
        self.setObjectName("statTile")
        self.setMinimumWidth(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        caption_label = QLabel(caption)
        caption_label.setObjectName("statCaption")
        layout.addWidget(caption_label)
        self.value_label = QLabel("–")
        self.value_label.setObjectName("statValue")
        layout.addWidget(self.value_label)
        self.detail_label = QLabel(" ")
        self.detail_label.setObjectName("statDetail")
        self.detail_label.setWordWrap(True)
        layout.addWidget(self.detail_label)
        self.graph = Sparkline(maximum=maximum)
        layout.addWidget(self.graph)

    def update_value(self, value_text, detail=None, sample=None):
        self.value_label.setText(value_text)
        if detail is not None:
            self.detail_label.setText(detail)
        if sample is not None:
            self.graph.push(sample)


def stylesheet(c):
    return f"""
    QWidget {{ color: {c['text']}; }}
    QWidget#nanoosWindow, QWidget#pageBody, QScrollArea#pageScroll, QStackedWidget#pageStack
        {{ background: {c['window']}; }}
    QScrollArea#pageScroll {{ border: none; }}
    QFrame#sidebar {{ background: {c['sidebar']}; border: none; border-right: 1px solid {c['border']}; }}
    QLabel#brand {{ font-size: 15px; font-weight: 600; }}
    QLabel#brandSub, QLabel#footer {{ color: {c['muted']}; font-size: 11px; }}
    QLabel#pageTitle {{ font-size: 20px; font-weight: 600; }}
    QLabel#pageDescription {{ color: {c['muted']}; }}
    QLabel#groupLabel {{ color: {c['muted']}; font-size: 11px; font-weight: 600; padding: 8px 2px 0 2px; }}
    QFrame#actionCard, QFrame#statTile {{
        background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px; }}
    QLabel#cardTitle {{ font-weight: 600; }}
    QLabel#cardDescription, QLabel#statDetail, QLabel#statCaption {{ color: {c['muted']}; }}
    QLabel#statValue {{ font-size: 18px; font-weight: 600; }}
    QLabel#badge, QLabel#badgeOk, QLabel#badgeWarn, QLabel#badgeBad {{
        border-radius: 4px; padding: 1px 6px; font-size: 11px; }}
    QLabel#badge {{ color: {c['accent']}; background: {c['active']}; }}
    QLabel#badgeOk {{ color: {c['ok']}; background: {c['ok_bg']}; }}
    QLabel#badgeWarn {{ color: {c['warn']}; background: {c['warn_bg']}; }}
    QLabel#badgeBad {{ color: {c['bad']}; background: {c['bad_bg']}; }}
    QLabel#status {{ color: {c['muted']}; }}
    QPushButton#headerAction, QPushButton#outputToggle {{
        background: {c['card']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 5px 12px; }}
    QPushButton#headerAction:hover, QPushButton#outputToggle:hover {{ background: {c['hover']}; }}
    QPlainTextEdit#installLog {{
        background: {c['card']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 6px;
        font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace; font-size: 11px; }}
    QProgressBar#installProgress, QProgressBar#usageBar, QProgressBar#usageBarWarn, QProgressBar#usageBarBad {{
        border: none; border-radius: 2px; background: {c['border']}; max-height: 4px; min-height: 4px; }}
    QProgressBar#installProgress::chunk, QProgressBar#usageBar::chunk {{ background: {c['accent']}; border-radius: 2px; }}
    QProgressBar#usageBarWarn::chunk {{ background: {c['warn']}; border-radius: 2px; }}
    QProgressBar#usageBarBad::chunk {{ background: {c['bad']}; border-radius: 2px; }}
    QToolTip {{ color: {c['text']}; background: {c['card']}; border: 1px solid {c['border']}; padding: 4px; }}
    """


def apply_palette(app):
    """Plain Qt widgets (dialogs, combo boxes, scroll bars) in the same look."""
    c = colors()
    palette = QPalette()
    for role, key in ((QPalette.ColorRole.Window, "window"), (QPalette.ColorRole.Base, "card"),
                      (QPalette.ColorRole.AlternateBase, "sidebar"), (QPalette.ColorRole.Button, "card"),
                      (QPalette.ColorRole.Text, "text"), (QPalette.ColorRole.WindowText, "text"),
                      (QPalette.ColorRole.ButtonText, "text"), (QPalette.ColorRole.ToolTipBase, "card"),
                      (QPalette.ColorRole.ToolTipText, "text"), (QPalette.ColorRole.Highlight, "accent"),
                      (QPalette.ColorRole.HighlightedText, "accent_text"),
                      (QPalette.ColorRole.PlaceholderText, "muted"), (QPalette.ColorRole.Mid, "border")):
        palette.setColor(role, QColor(c[key]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(c["disabled"]))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(c["disabled"]))
    app.setPalette(palette)


class NanoShell(QWidget):
    """The shared NanoOS application window.

    Subclasses set the class attributes, list their pages in MENU and
    build them in build_pages() with page_header()/add_page().
    """

    APP_NAME = "NanoOS"
    BRAND_SUB = "NANOOS"
    EYEBROW = "NANOOS"           # kept for compatibility (not shown)
    FOOTER = "NANOOS"
    MENU = []
    NAV_ICONS = {}
    START_PAGE = None
    LOG_PLACEHOLDER = "Command output appears here."

    def __init__(self):
        super().__init__()
        self.setObjectName("nanoosWindow")
        app = QApplication.instance()
        if app is not None:
            app.setStyle("Fusion")
            apply_palette(app)
        self.process = None
        self.current_task = None
        self.pages = {}
        self.nav_buttons = {}
        self.setWindowTitle(self.APP_NAME)
        self.setMinimumSize(720, 480)
        self.resize(1040, 700)
        self.setStyleSheet(stylesheet(colors()))
        self.build_ui()
        self.build_pages()
        self.show_page(self.START_PAGE or (self.MENU[0] if self.MENU else ""))

    def build_pages(self):
        raise NotImplementedError

    def on_task_finished(self, title, success):
        """Called after a run_command() task ends."""

    # ------------------------------------------------------------ layout
    def build_ui(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(200)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(10, 14, 10, 10)
        side.setSpacing(2)
        brand = QLabel(self.APP_NAME)
        brand.setObjectName("brand")
        brand.setWordWrap(True)
        side.addWidget(brand)
        side.addSpacing(10)
        for item in self.MENU:
            button = NanoButton(item, icon=self.NAV_ICONS.get(item))
            button.setToolTip(item)
            button.setAccessibleName(f"Open {item}")
            button.clicked.connect(lambda item=item: self.show_page(item))
            self.nav_buttons[item] = button
            side.addWidget(button)
        side.addStretch(1)
        self.footer_label = QLabel(f"NanoOS {NANOOS_APPS_VERSION}")
        self.footer_label.setObjectName("footer")
        side.addWidget(self.footer_label)
        outer.addWidget(self.sidebar)

        content = QWidget()
        content.setObjectName("mainContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(20, 16, 20, 12)
        content_layout.setSpacing(8)
        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        content_layout.addWidget(self.stack, 1)

        self.progress = QProgressBar()
        self.progress.setObjectName("installProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.hide()
        content_layout.addWidget(self.progress)
        status_row = QHBoxLayout()
        self.status = QLabel("Ready")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        status_row.addWidget(self.status, 1)
        self.output_toggle_button = QPushButton("Show output")
        self.output_toggle_button.setObjectName("outputToggle")
        self.output_toggle_button.clicked.connect(lambda: self.toggle_output())
        status_row.addWidget(self.output_toggle_button)
        content_layout.addLayout(status_row)
        self.log = QPlainTextEdit()
        self.log.setObjectName("installLog")
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(150)
        self.log.setMaximumBlockCount(3000)
        self.log.setPlaceholderText(self.LOG_PLACEHOLDER)
        self.log.hide()
        content_layout.addWidget(self.log)
        outer.addWidget(content, 1)

    # ------------------------------------------------------------ pages
    def page_header(self, title, description, searchable=False, action=None):
        """A page with title and description. `action` is an optional
        (text, callback) button next to the title. `searchable` is ignored."""
        page = QWidget()
        page.setObjectName("pageBody")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 8, 8)
        layout.setSpacing(8)
        title_row = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        title_label.setWordWrap(True)
        title_row.addWidget(title_label, 1)
        if action:
            button = QPushButton(action[0])
            button.setObjectName("headerAction")
            button.clicked.connect(action[1])
            title_row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(title_row)
        if description:
            desc = QLabel(description)
            desc.setObjectName("pageDescription")
            desc.setWordWrap(True)
            layout.addWidget(desc)
        layout.addSpacing(4)
        return page, layout

    @staticmethod
    def group_label(text):
        label = QLabel(text)
        label.setObjectName("groupLabel")
        return label

    def add_page(self, name, page):
        """Add a page, or replace an existing page of the same name."""
        previous = self.pages.get(name)
        was_current = previous is not None and self.stack.currentWidget() is previous
        scroll = SmoothScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidget(page)
        self.pages[name] = scroll
        if previous is not None:
            index = self.stack.indexOf(previous)
            self.stack.insertWidget(index, scroll)
            self.stack.removeWidget(previous)
            previous.deleteLater()
        else:
            self.stack.addWidget(scroll)
        if was_current:
            self.stack.setCurrentWidget(scroll)

    def show_page(self, name):
        target = self.pages.get(name)
        if target is None:
            return
        self.stack.setCurrentWidget(target)
        for item, button in self.nav_buttons.items():
            button.set_active(item == name)
        if not self.task_running():
            self.status.setText("Ready")

    def current_page_name(self):
        current = self.stack.currentWidget()
        for name, widget in self.pages.items():
            if widget is current:
                return name
        return ""

    # ------------------------------------------------------------ output
    def toggle_output(self, force_visible=None):
        visible = self.log.isVisible()
        target = (not visible) if force_visible is None else bool(force_visible)
        self.log.setVisible(target)
        self.output_toggle_button.setText("Hide output" if target else "Show output")

    def copy_value(self, label, value):
        QApplication.clipboard().setText(str(value))
        self.status.setText(f"Copied {label}.")

    # ------------------------------------------------------------ tasks
    def task_running(self):
        return bool(self.process and self.process.state() != QProcess.ProcessState.NotRunning)

    def set_action_controls_enabled(self, enabled):
        for button in self.findChildren(NanoButton):
            if button.variant == "primary" and not getattr(button, "locked", False):
                button.setEnabled(bool(enabled))

    def run_command(self, command, args, title, display_command, verb="Running"):
        """Run one command with live output in the panel. Returns False if busy."""
        if self.task_running():
            self.status.setText("Another operation is already running.")
            return False
        self.current_task = title
        self.log.clear()
        self.log.appendPlainText(f"$ {display_command}\n")
        self.status.setText(f"{verb} {title}…")
        self.progress.setRange(0, 0)
        self.progress.show()
        self.set_action_controls_enabled(False)
        process = QProcess(self)
        self.process = process
        process.setProgram(command)
        process.setArguments([str(arg) for arg in args])
        process.readyReadStandardOutput.connect(self._read_output)
        process.readyReadStandardError.connect(self._read_error)
        process.errorOccurred.connect(self._task_error)
        process.finished.connect(self._task_finished)
        process.start()
        return True

    def run_privileged(self, args, title, verb="Running"):
        """Run `args` as root through pkexec (password prompt)."""
        pkexec = shutil.which("pkexec")
        if not pkexec:
            self.status.setText("Cancelled: pkexec was not found.")
            return False
        display = "pkexec " + " ".join(str(arg) for arg in args)
        return self.run_command(pkexec, list(args), title, display, verb)

    def _read_output(self):
        if self.process is not None:
            data = self.process.readAllStandardOutput().data()
            if data:
                self.log.appendPlainText(data.decode(errors="replace").rstrip())

    def _read_error(self):
        if self.process is not None:
            data = self.process.readAllStandardError().data()
            if data:
                self.log.appendPlainText(data.decode(errors="replace").rstrip())

    def _end_task(self):
        self.process = None
        self.current_task = None
        self.progress.setRange(0, 100)
        self.progress.hide()
        self.set_action_controls_enabled(True)

    def _task_error(self, error):
        process = self.process
        if process is None:
            return
        detail = process.errorString() or str(error)
        self.log.appendPlainText(f"\n[error] {detail}")
        if error == QProcess.ProcessError.FailedToStart:
            self.status.setText(f"{self.current_task or 'Operation'} could not start: {detail}")
            self._end_task()
            self.toggle_output(True)

    def _task_finished(self, exit_code, exit_status):
        self._read_output()
        self._read_error()
        title = self.current_task or "Operation"
        success = exit_status == QProcess.ExitStatus.NormalExit and exit_code == 0
        if success:
            self.status.setText(f"{title}: done.")
        elif exit_code in (126, 127):
            self.status.setText(f"{title}: not authorized, nothing was changed.")
        else:
            self.status.setText(f"{title} failed (exit code {exit_code}). See the output.")
            self.toggle_output(True)
            output = self.log.toPlainText()
            if "failed retrieving file" in output or "404" in output:
                self.log.appendPlainText("[NanoOS] Package lists look out of date: update the system first.")
        self._end_task()
        self.on_task_finished(title, success)

    def closeEvent(self, event):
        # Closing would kill a package transaction halfway (locked pacman database).
        if self.task_running():
            answer = QMessageBox.warning(
                self, "Operation in progress",
                f"{self.current_task or 'An operation'} is still running. Wait for it to finish?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        super().closeEvent(event)
