# SPDX-License-Identifier: GPL-3.0-only
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDoubleSpinBox, QFormLayout,
                               QLineEdit, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from . import native
from .dialogs import button, label, row
from .model import avoidance
from .render import COLORS, hex_color, rgba

SIDES = {"none": "无", "left": "左侧", "right": "右侧", "top": "上沿", "bottom": "下沿"}
MODES = dict(zip(native.MODES, ("起点", "居中", "终点", "重复", "等距分布", "拉伸")))
PRESETS = {
    "薄荷夜": ("dark", ["4C67CC", "C66733", "8854BE", "288468", "9CF0D3", "303D56", "455575",
                      "202941", "8491B3", "EFF4FF", "ACBAD6", "9CF0D3", "16263C", "FFFFFF"]),
    "鸢尾": ("light", ["D9E4FF", "FFDFCC", "E6DEFF", "C4EFE0", "5642D0", "E9E8FA", "D2CFF6",
                      "F9F8FF", "958AD7", "24213C", "766F90", "6450AC", "FFFFFF", "302752"]),
    "琥珀": ("dark", ["385569", "A55034", "6E507E", "397464", "FFD180", "453F41", "615152",
                      "2B2528", "BF9378", "FFF6D9", "C9B7A9", "F2BE73", "402B21", "FFF8EE"]),
    "海盐": ("light", ["CCE8FF", "FFE3C2", "E5DBFA", "BCEEDC", "006D67", "E2F1F4", "CAE7EB",
                      "F1FBF9", "609B9A", "123E42", "4D7179", "146F7B", "FFFFFF", "16434C"]),
}


def combo(options, value, on_change):
    box = QComboBox()
    for key, caption in options.items():
        box.addItem(caption, key)
    box.setCurrentIndex(box.findData(value))
    box.currentIndexChanged.connect(lambda i: on_change(box.itemData(i)))
    return box


def spin(value, low, high, action, digits=0, suffix="", step=1):
    widget = QDoubleSpinBox() if digits else QSpinBox()
    if digits:
        widget.setDecimals(digits)
    widget.setRange(low, high)
    widget.setKeyboardTracking(False)
    widget.setSingleStep(step)
    widget.setSuffix(suffix)
    widget.setValue(value)
    widget.valueChanged.connect(action)
    return widget


class Inspector(QTabWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumWidth(272)
        self.setMaximumWidth(380)
        for name in ("配色", "排版", "属性"):
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.addTab(area, name)
        self.tabBar().setExpanding(True)
        self.currentChanged.connect(lambda _: self.refresh())

    def refresh(self, tab=None):
        if tab is not None and self.currentIndex() != tab:
            self.setCurrentIndex(tab)
            return
        area = self.currentWidget()
        top = area.verticalScrollBar().value()
        self.page = QWidget()
        self.page.setObjectName("page")
        layout = QVBoxLayout(self.page)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)
        self.form = QFormLayout()
        self.form.setSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(self.form)
        layout.addStretch()
        self.style = self.editor.doc.design["style"]
        (self.palette_page, self.typography, self.properties)[self.currentIndex()]()
        if area.widget():
            area.takeWidget().deleteLater()
        area.setWidget(self.page)
        area.verticalScrollBar().setValue(top)

    def field(self, name, child):
        self.form.addRow(label(name), child)

    def heading(self, text):
        self.form.addRow(label(text, "section"))

    def palette_page(self):
        self.field("外观", combo({"dark": "深色", "light": "浅色"}, self.style["appearance"],
                               lambda v: self.editor.set_style("", "appearance", v)))
        self.form.addRow(row(*(button(name, lambda n=name: self.preset(n)) for name in PRESETS)))
        colors = self.style["colors"]
        for i, (key, title) in enumerate(COLORS.items()):
            if i in (0, 4, 9, 14):
                self.heading({0: "语义色", 4: "焦点与底板", 9: "文字", 14: "可选颜色"}[i])
            value = colors.get(key)
            c = rgba(value) if value else self.editor.canvas.plan.colors[i]
            swatch = button("", lambda k=key, col=c: self.choose_color(k, col), tip="选择颜色或从屏幕取色")
            swatch.setFixedSize(28, 28)
            swatch.setStyleSheet(f"background: {c.name(QColor.NameFormat.HexArgb)}; border: 1px solid #8893a7;")
            field = QLineEdit(value or "")
            field.setPlaceholderText("跟随默认")
            field.setMaxLength(9)
            field.editingFinished.connect(lambda k=key, w=field: self.hex_field(k, w))
            reset = button("↺", lambda k=key: self.set_color(k, None), tip="恢复默认")
            reset.setFixedWidth(26)
            self.field(title, row(swatch, field, reset))

    def preset(self, name):
        appearance, colors = PRESETS[name]
        doc = self.editor.doc.clone()
        doc.design["style"].update(appearance=appearance, colors={k: "#"+v for k, v in zip(COLORS, colors)})
        self.editor.apply(doc)

    def choose_color(self, key, color):
        c = QColorDialog.getColor(color, self, "选择" + COLORS[key],
                                  QColorDialog.ColorDialogOption.ShowAlphaChannel |
                                  QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if c.isValid():
            self.set_color(key, hex_color(c))

    def hex_field(self, key, field):
        if not field.isModified():
            return
        field.setModified(False)
        value = field.text().strip()
        import re
        if value and not re.fullmatch(r"#[a-fA-F0-9]{6}(?:[a-fA-F0-9]{2})?", value):
            self.editor.statusBar().showMessage("颜色格式应为 #RRGGBB 或 #RRGGBBAA", 5000)
            field.setText(self.style["colors"].get(key, ""))
            return
        self.set_color(key, value)

    def set_color(self, key, value):
        doc = self.editor.doc.clone()
        colors = doc.design["style"]["colors"]
        if value:
            colors[key] = value
        else:
            colors.pop(key, None)
        self.editor.apply(doc)

    def typography(self):
        self.heading("字体")
        fonts = self.style["font"]
        families = QFontDatabase.families()
        for key, name in (("face", "中文"), ("latin", "西文"), ("mono", "等宽")):
            w = QComboBox()
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            w.addItems([""] + families)
            w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.lineEdit().setPlaceholderText("系统默认")
            w.setCurrentText(fonts[key])
            w.activated.connect(lambda i, k=key, box=w: self.editor.set_style("font", k, box.itemText(i)))
            w.lineEdit().editingFinished.connect(lambda k=key, box=w: self.editor.set_style("font", k, box.currentText()))
            self.field(name, w)
        options = self.style["options"]
        self.field("字号", spin(fonts["size"], 10, 40, lambda v: self.editor.set_style("font", "size", v), 1, " pt"))
        self.heading("编码行与间距")
        for name, key, low, high, digits in (
            ("编码字号", "preeditSize", 0, 40, 1), ("编码间距", "preeditGap", 0, 64, 1),
            ("四周留白", "edge", 2, 30, 0), ("词块间距", "columnGap", 0, 40, 1),
            ("行高倍数", "rowHeight", 1.1, 2.5, 2), ("词块高度", "chipHeight", 1.1, 2.5, 2),
            ("词块留白", "chipPadding", 2, 24, 0), ("词块圆角", "chipRadius", 0, 16, 1),
            ("底板圆角", "cardRadius", 0, 24, 1)):
            group = "options" if key in options else ""
            value = options[key] if group else self.style[key]
            widget = spin(value, low, high, lambda v, k=key, g=group: self.editor.set_style(g, k, v),
                          digits, step=.05 if digits == 2 else 1)
            if key == "preeditSize":
                widget.setSpecialValueText("自动")
            self.field(name, widget)
        self.heading("元素样式")
        for name, key, choices in (
            ("底板范围", "backdrop", dict(auto="自动", panel="整窗", main_row="主行")),
            ("编码位置", "preeditPosition", dict(auto="自动", top="上方")),
            ("连接线", "connector", dict(bar="粗条", line="细线", dot="圆点", none="隐藏")),
            ("分支线", "branch", dict(rounded="圆角", square="直角", none="隐藏")),
            ("分割线", "divider", dict(none="隐藏", line="直线")),
            ("音节间隔", "separator", dict(space="空格", apostrophe="撇号", dot="圆点", none="无")),
            ("单字选中", "selectedChar", dict(invert="反色", underline="下划线")),
            ("预测候选", "previewAlt", dict(dashed="虚线", solid="实线"))):
            self.field(name, combo(choices, options[key], lambda v, k=key: self.editor.set_style("options", k, v)))

    def properties(self):
        e = self.editor
        if e.selected >= 0:
            self.layer_properties(e.doc.design["layers"][e.selected])
        elif e.doc.design["frame"]:
            self.frame_properties(e.doc.design["frame"])
        else:
            self.heading("图片皮肤")
            hint = label("选择 PNG 的一角、一条边或整张图片，制作可伸缩的候选框。", "muted")
            hint.setWordWrap(True)
            self.form.addRow(hint)
            self.form.addRow(button("取样建框…", e.add_frame, "primary"))

    def frame_properties(self, frame):
        e = self.editor
        self.heading("九宫格框体")
        self.form.addRow(row(button("编辑取样", lambda: e.add_frame(True)), button("替换图片", e.add_frame)))
        self.field("包围范围", combo(dict(classic="整个面板", layered="主词块行"), frame["layout"],
                                  lambda v: e.set_frame("layout", v)))
        self.field("固定切片", label(" / ".join(map(str, native.slices(frame))), "muted"))
        for key, title in (("minWidth", "最小宽度"), ("height", "最小高度")):
            w = spin(frame[key], 0, 2048, lambda v, k=key: e.set_frame(k, v))
            w.setSpecialValueText("自动")
            self.field(title, w)
        self.heading("内容留白")
        for i, name in enumerate(("左", "上", "右", "下")):
            self.field(name, spin(frame["padding"][i], 0, 256, lambda v, n=i: e.set_frame(n, v)))
        self.form.addRow(button("移除框体", e.remove, "danger"))

    def layer_properties(self, layer):
        e = self.editor
        self.heading("装饰图层")
        name = QLineEdit(e.doc.names.get(layer["id"], ""))
        name.editingFinished.connect(lambda: e.rename(name.text()))
        self.field("名称", name)
        self.form.addRow(row(button("镜像", e.mirror), button("替换图片", lambda: e.add_layers(True))))
        modes = MODES if layer["side"] in ("top", "bottom") else dict(list(MODES.items())[:3])
        for title, key, choices in (
            ("层级", "plane", dict(foreground="框体上方", background="框体下方")),
            ("锚定边", "side", {k: SIDES[k] for k in native.SIDES}), ("排列", "align", modes),
            ("避让", "avoid", {k: SIDES[k] for k in avoidance(layer)})):
            self.field(title, combo(choices, layer[key], lambda v, k=key: e.set_layer(k, v)))
        if layer["align"] == "repeat":
            self.field("重复间隔", spin(layer["spacing"], 4, 2048, lambda v: e.set_layer("spacing", v)))
        if layer["align"] == "space-between":
            self.field("分布数量", spin(layer["count"], 2, 64, lambda v: e.set_layer("count", v)))
        self.heading("变换")
        for key, title, low, high, factor, unit, digits in (
            ("x", "水平偏移", -512, 512, 1, " px", 1), ("y", "垂直偏移", -512, 512, 1, " px", 1),
            ("scale", "缩放", .01, 51200, 100, " %", 2), ("angle", "旋转", -360, 360, 1, " °", 1),
            ("opacity", "不透明度", 0, 100, 100, " %", 1)):
            self.field(title, spin(layer[key]*factor, low, high,
                                   lambda v, k=key, n=factor: e.set_layer(k, v/n), digits, unit))
        self.form.addRow(row(button("复制", e.duplicate), button("删除", e.remove, "danger")))
