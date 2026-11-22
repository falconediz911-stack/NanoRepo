"""Smooth wheel scrolling for every QScrollArea in a NanoOS app.

install(app) adds one application-wide event filter, so scroll areas created
anywhere (pages, labs, dialogs) glide with the same feel as NanoOS Welcome and
Control Center: one mouse-wheel notch = 120 px, trackpads 1:1, 180 ms ease-out.
"""

from PySide6.QtCore import QEasingCurve, QEvent, QObject, Qt, QVariantAnimation
from PySide6.QtWidgets import QScrollArea

WHEEL_PIXELS_PER_NOTCH = 120   # angleDelta 120 = one notch
TRACKPAD_MULTIPLIER = 1.0
DURATION_MS = 180


class SmoothWheelScroller(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._anims = {}  # QScrollBar -> (animation, target)

    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Wheel:
            return False
        area = obj.parent()
        if not isinstance(area, QScrollArea) or obj is not area.viewport():
            return False
        # Ctrl+wheel (zoom) and horizontal gestures keep Qt's behaviour.
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return False
        pixel = event.pixelDelta().y()
        angle = event.angleDelta().y()
        if abs(event.angleDelta().x()) > abs(angle):
            return False
        delta = pixel * TRACKPAD_MULTIPLIER if pixel else angle * WHEEL_PIXELS_PER_NOTCH / 120.0
        if not delta:
            return False

        bar = area.verticalScrollBar()
        if bar.maximum() <= bar.minimum():
            return False  # nothing to scroll: let a parent area take it
        current = bar.value()
        anim, target = self._anims.get(bar, (None, None))
        running = anim is not None and anim.state() == QVariantAnimation.State.Running
        base = target if running else current
        new_target = int(max(bar.minimum(), min(bar.maximum(), base - delta)))
        if new_target == current and not running:
            return False  # at the edge: nested areas pass the wheel on

        if anim is None:
            anim = QVariantAnimation(bar)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(lambda v, b=bar: b.setValue(int(v)))
            bar.destroyed.connect(lambda *_, b=bar: self._anims.pop(b, None))
        anim.stop()
        anim.setDuration(DURATION_MS)
        anim.setStartValue(current)
        anim.setEndValue(new_target)
        self._anims[bar] = (anim, new_target)
        anim.start()
        return True


def install(app):
    scroller = SmoothWheelScroller(app)
    app.installEventFilter(scroller)
    return scroller
