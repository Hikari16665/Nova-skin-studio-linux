# SPDX-License-Identifier: GPL-3.0-only
from math import atan2, degrees, hypot

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QTransform
from PySide6.QtWidgets import QWidget

from .render import Images, Layout


class Canvas(QWidget):
    selected = Signal(int)
    changed = Signal(object)
    mirrored = Signal()
    zoomed = Signal(int)
    backgrounds = ["#E7EBF1", "#2A3141", "#FAFAFA", "#ABC9C2"]

    def __init__(self):
        super().__init__()
        self.setMinimumSize(275, 260)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.images = Images()
        self.scene = 1
        self.selection = -2
        self.background = 0
        self.guides = False
        self.clean = False
        self.pan = QPointF()
        self.zoom = 2.0
        self.drag = self.hover = self.plan = None
        self.transform = QTransform()

    def refresh(self, doc):
        for key in set(self.images.cache) - doc.assets.keys():
            del self.images.cache[key]
        self.plan = Layout(doc, self.scene, self.images)
        self.update()

    def center(self):
        self.pan = QPointF()
        self.set_zoom(min(3.0, (self.width()-84)/self.plan.bounds.width(),
                          (self.height()-84)/self.plan.bounds.height()))

    def set_zoom(self, value, at=None):
        value = max(.1, min(12, value))
        if at is not None:
            self.pan += (at-QPointF(self.rect().center())-self.pan)*(1-value/self.zoom)
        self.zoom = value
        self.zoomed.emit(round(value*100))
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor(self.backgrounds[self.background]))
            if not self.clean:
                p.setPen(QPen(QColor("#260F264E" if self.background != 1 else "#30CED8EE"), 1.5))
                for y in range(10, self.height(), 20):
                    p.drawPoints([QPointF(x, y) for x in range(10, self.width(), 20)])
            if not self.plan:
                return
            center = QPointF(self.rect().center()) + self.pan
            origin = self.drag["origin"] if self.drag else self.plan.bounds.center()
            tr = QTransform()
            tr.translate(center.x(), center.y())
            tr.scale(self.zoom, self.zoom)
            tr.translate(-origin.x(), -origin.y())
            self.transform = tr
            p.setTransform(tr)
            self.plan.draw(p, self.hover)
            if self.clean:
                return
            if self.guides and self.plan.frame:
                c = self.plan.cuts
                p.setPen(QPen(QColor("#E48C27"), 1/self.zoom, Qt.PenStyle.DashLine))
                for i in (1, 2):
                    p.drawLine(QPointF(c[i], c[4]), QPointF(c[i], c[7]))
                    p.drawLine(QPointF(c[0], c[i+4]), QPointF(c[3], c[i+4]))
            p.resetTransform()
            rect = self.selection_rect()
            if rect:
                color = QColor("#6654D9" if self.selection >= 0 else "#188778")
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(QPen(color, 1.5, Qt.PenStyle.DashLine))
                p.drawRect(rect)
                p.setBrush(color)
                for tool, point in self.handles(rect).items():
                    p.setPen(QPen(Qt.GlobalColor.white, 1.4))
                    p.drawEllipse(point, 10, 10)
                    p.drawText(QRectF(point.x()-10, point.y()-10, 20, 20), Qt.AlignmentFlag.AlignCenter,
                               {"rotate": "↻", "mirror": "↔", "scale": "↘", "height": "↕", "width": "↔"}[tool])

    def selection_rect(self):
        if self.selection == -1 and self.plan.frame:
            return self.transform.mapRect(self.plan.box)
        if 0 <= self.selection < len(self.plan.instances):
            boxes = self.plan.instances[self.selection]
            if boxes:
                return self.transform.mapRect(boxes[0])
        return None

    def handles(self, rect):
        if self.selection == -1:
            return {"height": QPointF(rect.center().x(), rect.bottom()),
                    "width": QPointF(rect.right(), rect.center().y())}
        return {"mirror": QPointF(rect.center().x(), rect.top()-20), "rotate": rect.topRight(),
                "scale": rect.bottomRight()}

    def pick(self, pos):
        rect = self.selection_rect()
        if rect:
            for tool, center in self.handles(rect).items():
                if (center-pos).manhattanLength() < 14:
                    return self.selection, tool
        point = self.transform.inverted()[0].map(pos)
        layers = self.plan.doc.design["layers"]
        for plane in ("foreground", "background"):
            for i in reversed(range(len(layers))):
                if layers[i]["plane"] == plane and layers[i]["opacity"] > 0:
                    if any(box.contains(point) for box in self.plan.instances[i]):
                        return i, "move"
        if self.plan.frame and self.plan.box.contains(point):
            return -1, "padding"
        return -2, "pan"

    def mousePressEvent(self, event):
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            return
        pos = event.position()
        if self.clean or event.button() == Qt.MouseButton.MiddleButton:
            tool = "pan"
        else:
            index, tool = self.pick(pos)
            if index != self.selection:
                self.selected.emit(index)
        if tool == "mirror":
            self.mirrored.emit()
            return
        rect = self.selection_rect()
        self.drag = dict(tool=tool, start=pos, plan=self.plan, origin=self.plan.bounds.center(),
                         pan=self.pan, center=rect.center() if rect else pos)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        pos, g = event.position(), self.drag
        if not g:
            self.hover = self.transform.inverted()[0].map(pos)
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.clean or self.pick(pos)[1] == "pan"
                           else Qt.CursorShape.SizeAllCursor)
            self.update()
            return
        delta = pos-g["start"]
        tool = g["tool"]
        if tool == "pan":
            self.pan = g["pan"] + delta
            self.update()
            return
        doc = g["plan"].doc.clone()
        dx, dy = delta.x()/self.zoom, delta.y()/self.zoom
        if self.selection >= 0:
            layer = doc.design["layers"][self.selection]
            a, b = g["start"]-g["center"], pos-g["center"]
            if tool == "move":
                layer["x"] = max(-512, min(512, round(layer["x"]+dx)))
                layer["y"] = max(-512, min(512, round(layer["y"]+dy)))
            elif tool == "rotate":
                angle = layer["angle"] + degrees(atan2(b.y(), b.x()) - atan2(a.y(), a.x()))
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    angle = round(angle/15)*15
                layer["angle"] = round((angle+180)%360-180, 1)
            else:
                ratio = hypot(b.x(), b.y())/max(.1, hypot(a.x(), a.y()))
                layer["scale"] = max(.001, min(512, layer["scale"]*ratio))
        else:
            f = doc.design["frame"]
            if tool == "height":
                f["height"] = max(0, min(2048, round(g["plan"].box.height()+dy*2)))
            elif tool == "width":
                f["minWidth"] = max(0, min(2048, round(g["plan"].box.width()+dx)))
            else:
                for i, shift in enumerate((dx, dy)):
                    pad = f["padding"]
                    pad[i] = min(256, max(0, round(pad[i]-shift)))
                    pad[i+2] = min(256, max(0, round(pad[i+2]+shift)))
        self.refresh(doc)

    def mouseReleaseEvent(self, event):
        if not self.drag:
            return
        old = self.drag["plan"]
        self.drag = None
        self.unsetCursor()
        if self.plan.doc != old.doc:
            self.pan += (self.plan.bounds.center()-old.bounds.center())*self.zoom
            self.changed.emit(self.plan.doc)
        self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def wheelEvent(self, event):
        self.set_zoom(self.zoom * 1.15**(event.angleDelta().y()/120), event.position())

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape and self.drag:
            self.plan = self.drag["plan"]
            self.drag = None
            self.unsetCursor()
            self.update()
            return
        arrows = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                  Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if self.selection >= 0 and key in arrows:
            doc = self.plan.doc.clone()
            layer = doc.design["layers"][self.selection]
            step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            for axis, delta in zip("xy", arrows[key]):
                layer[axis] = max(-512, min(512, layer[axis]+step*delta))
            self.changed.emit(doc)
        else:
            super().keyPressEvent(event)
