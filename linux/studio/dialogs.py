# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGraphicsScene,
    QGraphicsView, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from . import native, package
from .model import digest


def label(text, name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(name)
    return w


def button(text, action, name="", tip=""):
    w = QPushButton(text)
    w.setObjectName(name)
    w.setToolTip(tip)
    w.setAutoDefault(False)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda: action())
    return w


def row(*widgets):
    w = QWidget()
    layout = QHBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for child in widgets:
        if child is None:
            layout.addStretch()
        else:
            layout.addWidget(child)
    return w


def controls(dialog, text="确定"):
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Ok).setText(text)
    box.button(QDialogButtonBox.StandardButton.Ok).setObjectName("primary")
    box.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class CropView(QGraphicsView):
    picked = Signal(object)

    def __init__(self, img):
        super().__init__()
        self.setMinimumSize(400, 320)
        self.setScene(QGraphicsScene(self))
        self.scene().addPixmap(QPixmap.fromImage(img))
        self.setBackgroundBrush(QColor("#D6DCE6"))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.selection = QRectF()
        self.cuts = self.start = None
        self.bounds = QRectF(img.rect())

    def fit(self):
        self.fitInView(self.bounds.adjusted(-.5, -.5, .5, .5), Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event):
        factor = 1.25 if event.angleDelta().y() > 0 else .8
        if .02 <= self.transform().m11()*factor <= 128:
            self.scale(factor, factor)

    def position(self, event):
        pos = self.mapToScene(event.pos())
        return QPointF(max(0, min(self.bounds.width()-1, int(pos.x()))),
                       max(0, min(self.bounds.height()-1, int(pos.y()))))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.start = self.position(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.start is not None:
            r = QRectF(self.start, self.position(event)).normalized()
            self.picked.emit(r.adjusted(0, 0, 1, 1))
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.start is not None:
            self.mouseMoveEvent(event)
            self.start = None

    def drawForeground(self, p, region):
        p.setPen(QPen(QColor("#007F68"), 2 / self.transform().m11()))
        p.setBrush(QColor("#3024DCA8"))
        p.drawRect(self.selection)
        if self.cuts:
            p.setPen(QPen(QColor("#AB4CEC"), 1.5/self.transform().m11(), Qt.PenStyle.DashLine))
            for x in (self.selection.left(), self.selection.right()):
                p.drawLine(QPointF(x, 0), QPointF(x, self.bounds.height()))
            for y in (self.selection.top(), self.selection.bottom()):
                p.drawLine(QPointF(0, y), QPointF(self.bounds.width(), y))


class FrameDialog(QDialog):
    def __init__(self, parent, data, current=None):
        super().__init__(parent)
        self.setWindowTitle("取样建框 · 九宫格")
        self.resize(880, 570)
        self.data = data
        self.key = digest(data)
        self.img = native.image(data)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(lambda: self.update_frame(force=True))
        self.w, self.h = self.img.width(), self.img.height()
        self.view = CropView(self.img)
        self.current = current or {}
        same = self.current.get("asset") == self.key
        sampling = self.current.get("sampling", {}) if same else {}
        layout = QVBoxLayout(self)
        layout.addWidget(label("取样建框", "title"))
        layout.addWidget(label("拖选角或边来生成框体。使用整图时，拖选中间可拉伸区域。滚轮缩放原图。", "muted"))
        sides = QHBoxLayout()
        layout.addLayout(sides, 1)
        sides.addWidget(self.view, 1)
        form = QFormLayout()
        form.setSpacing(8)
        sides.addLayout(form)
        self.mode = QComboBox()
        self.mode.addItems(["上边", "下边", "左边", "右边", "左上角", "右上角", "左下角", "右下角", "整图九宫格"])
        self.mode.setCurrentIndex(8 if same and "slice" in self.current else sampling.get("side", 4))
        form.addRow("取样方式", self.mode)
        self.fields = []
        self.labels = []
        for i in range(4):
            field = QSpinBox()
            field.setRange(0, self.w if i%2 == 0 else self.h)
            self.fields.append(field)
            self.labels.append(label(""))
            form.addRow(self.labels[i], field)
            field.valueChanged.connect(self.update_frame)
        self.radius = QSpinBox()
        self.radius.setRange(0, 256)
        self.radius.setValue(sampling.get("radius", 0))
        self.mirror = QCheckBox("沿边镜像重复")
        self.mirror.setChecked(sampling.get("mirror", True))
        form.addRow("圆角", self.radius)
        form.addRow("", self.mirror)
        form.addRow(button("适应窗口", self.view.fit))
        self.result_img = label("")
        self.result_img.setFixedSize(215, 114)
        self.result_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_img.setStyleSheet("background:#E0E5EC;border-radius:8px")
        form.addRow(self.result_img)
        self.info = label("", "muted")
        self.info.setFixedWidth(225)
        self.info.setWordWrap(True)
        form.addRow(self.info)
        self.buttons = controls(self, "应用框体")
        layout.addWidget(self.buttons)
        self.mode.currentIndexChanged.connect(lambda: self.reset(False))
        self.radius.valueChanged.connect(self.update_frame)
        self.mirror.toggled.connect(self.update_frame)
        self.view.picked.connect(self.set_rect)
        self.reset(same)

    def showEvent(self, event):
        super().showEvent(event)
        self.view.fit()

    def reset(self, same):
        sliced = self.mode.currentIndex() == 8
        entries = ("左切片", "上切片", "右切片", "下切片") if sliced else ("起点 X", "起点 Y", "宽度", "高度")
        for w, text in zip(self.labels, entries):
            w.setText(text)
        if sliced:
            values = self.current["slice"] if same else [self.w//3, self.h//3]*2
        else:
            values = self.current["corner"] if same else [0, 0, min(128, self.w), min(128, self.h)]
        self.set_values(values)

    def set_rect(self, rect):
        x, y, w, h = map(int, rect.getRect())
        if self.mode.currentIndex() == 8:
            self.set_values([x, y, self.w-x-w, self.h-y-h])
        else:
            self.set_values([x, y, w, h])

    def set_values(self, values):
        for widget, value in zip(self.fields, values):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.update_frame()

    def update_frame(self, *args, force=False):
        side = self.mode.currentIndex()
        self.mirror.setEnabled(side < 4)
        self.radius.setEnabled(side < 4)
        values = [w.value() for w in self.fields]
        a, b, c, d = values
        self.view.cuts = side == 8
        self.view.selection = QRectF(a, b, self.w-a-c, self.h-b-d) if side == 8 else QRectF(*values)
        self.view.viewport().update()
        self.frame = None
        self.debounce.stop()
        if not force and self.view.start is not None and side != 8 and self.w*self.h > 1_000_000:
            # Move guides immediately, but don't decode a large PNG for every pointer event.
            self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(False)
            self.debounce.start(90)
            return
        try:
            f = dict(asset=self.key, corner=values, padding=self.current.get("padding", [8]*4),
                     layout=self.current.get("layout", "classic"), minWidth=self.current.get("minWidth", 0),
                     height=self.current.get("height", 0))
            if side == 8:
                if a+c >= self.w or b+d >= self.h:
                    raise ValueError("中央区域至少保留 1 × 1 像素")
                f.update(slice=values, corner=[0, 0, self.w, self.h])
                img = self.img
            else:
                f["sampling"] = dict(side=side, radius=self.radius.value() if side < 4 else 0,
                                     mirror=self.mirror.isChecked() if side < 4 else True)
                img = native.image(self.data, f)
            if max(img.width(), img.height()) > 2048:
                raise ValueError("生成的框图单边不能超过 2048 像素")
            self.result_img.setPixmap(QPixmap.fromImage(img).scaled(
                self.result_img.size(), Qt.AspectRatioMode.KeepAspectRatio))
            self.info.setText(f"{img.width()} × {img.height()} px   ·   切片 " + " / ".join(map(str, native.slices(f))))
            self.frame = f
        except ValueError as e:
            self.info.setText(str(e))
            self.result_img.clear()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.frame))


class DetailsDialog(QDialog):
    def __init__(self, parent, doc):
        super().__init__(parent)
        self.setWindowTitle("作品信息与说明")
        self.resize(525, 605)
        self.doc = doc.clone()
        layout = QVBoxLayout(self)
        layout.addWidget(label("作品信息", "title"))
        self.fields = {}
        form = QFormLayout()
        layout.addLayout(form)
        for key, text in (("title", "作品名"), ("author", "作者"), ("version", "版本"), ("license", "许可"),
                          ("source", "来源"), ("description", "简介")):
            value = doc.design[key] if key in doc.design else getattr(doc, key)
            field = QLineEdit(value)
            field.setMaxLength(1024)
            form.addRow(text, field)
            self.fields[key] = field
        self.fields["source"].setPlaceholderText("公开署名或不含账号信息的 HTTP(S) 链接")
        self.fields["license"].setPlaceholderText("未填写时导出为 NOASSERTION")
        form.addRow("插件 ID", label(doc.plugin_id or "首次保存时生成", "muted"))
        form.addRow("最低版本", label(doc.minimum, "muted"))
        layout.addWidget(label("README.md", "section"))
        self.notes = QPlainTextEdit(doc.readme or "")
        self.notes.setPlaceholderText("留空时根据作品名、主题与图片内容自动生成说明")
        layout.addWidget(self.notes)
        layout.addWidget(controls(self, "应用"))

    def accept(self):
        for key, widget in self.fields.items():
            if key in self.doc.design:
                self.doc.design[key] = widget.text().strip()
            else:
                setattr(self.doc, key, widget.text().strip())
        self.doc.readme = self.notes.toPlainText() or None
        try:
            package.version_fields(self.doc)
            self.doc.validate()
        except ValueError as e:
            QMessageBox.warning(self, "请检查作品信息", str(e))
            return
        super().accept()
