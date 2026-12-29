# SPDX-License-Identifier: GPL-3.0-only
import copy
import re
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QMessageBox, QSplitter, QVBoxLayout, QWidget,
)

from . import native, package
from .canvas import Canvas
from .dialogs import DetailsDialog, FrameDialog, button, label, row
from .inspector import Inspector
from .model import Document, avoidance, dimensions, new_layer, uid
from .render import SCENES

THEME = -2
FRAME = -1
OPEN_FILTER = "星语作品 (*.novaplugin *.novaskin design.json theme.json);;所有文件 (*)"
PLUGIN_FILTER = "Nova 主题插件 (*.novaplugin)"
DRAFT_FILTER = "工坊可编辑工程 (*.novaskin)"


class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("星语皮肤工坊")
        self.resize(1280, 800)
        self.setAcceptDrops(True)
        self.doc = Document()
        self.selected = THEME
        self.path = self.fingerprint = None
        self.saved = self.doc
        self.history, self.future = [], []
        self.last_edit = None
        self.thumbnails = {}
        self.canvas = Canvas()
        self.canvas.selected.connect(self.select)
        self.canvas.changed.connect(self.apply)
        self.canvas.mirrored.connect(self.mirror)
        self.canvas.zoomed.connect(lambda val: self.zoom.setText(f"{val}%"))
        self.slideshow = QTimer(self)
        self.slideshow.setInterval(2100)
        self.slideshow.timeout.connect(lambda: self.scenes.setCurrentIndex((self.scenes.currentIndex()+1)%len(SCENES)))
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setSpacing(0)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.toolbar())
        self.split = QSplitter()
        self.split.setChildrenCollapsible(False)
        self.split.addWidget(self.rail())
        self.split.addWidget(self.workspace())
        self.inspector = Inspector(self)
        self.split.addWidget(self.inspector)
        self.split.setSizes([236, 718, 326])
        self.split.setStretchFactor(1, 1)
        layout.addWidget(self.split, 1)
        self.setCentralWidget(body)
        self.summary = label("", "muted")
        self.statusBar().addPermanentWidget(self.summary)
        self.shortcuts()
        self.refresh()
        QTimer.singleShot(0, self.canvas.center)

    def toolbar(self):
        bar = QWidget()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(58)
        line = QHBoxLayout(bar)
        line.setContentsMargins(17, 10, 14, 10)
        line.setSpacing(5)
        icon = label("")
        icon.setPixmap(self.windowIcon().pixmap(33, 33))
        line.addWidget(icon)
        line.addSpacing(4)
        line.addWidget(label("星语皮肤工坊", "title"))
        line.addSpacing(18)
        for title, action, shortcut in (("新建", self.new, "Ctrl+N"), ("打开…", self.open, "Ctrl+O"),
                                        ("保存", self.save, "Ctrl+S")):
            line.addWidget(button(title, action, tip=shortcut))
        more = button("▾", lambda: None, tip="另存为与导出")
        menu = QMenu(self)
        menu.addAction("另存为…    Ctrl+Shift+S", lambda: self.save(True))
        menu.addAction("另存可编辑工程…", lambda: self.save(True, True))
        menu.addAction("导出预览 PNG…", self.export_preview)
        menu.addAction("作品信息与说明…", self.details)
        more.setMenu(menu)
        more.setStyleSheet("QPushButton::menu-indicator {width:0px;}")
        line.addWidget(more)
        line.addWidget(label("│", "spacer"))
        self.back = button("↶  撤销", self.undo, tip="Ctrl+Z")
        self.forward = button("↷  重做", self.redo, tip="Ctrl+Shift+Z")
        line.addWidget(self.back)
        line.addWidget(self.forward)
        line.addStretch()
        line.addWidget(button("作品信息", self.details))
        line.addWidget(button("导出插件…", self.export_plugin, "cta", "Ctrl+E · 按显示尺寸优化装饰图片"))
        return bar

    def rail(self):
        rail = QWidget()
        rail.setObjectName("rail")
        rail.setMinimumWidth(186)
        rail.setMaximumWidth(325)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(14, 16, 14, 14)
        layout.setSpacing(10)
        layout.addWidget(row(label("当前作品", "section"), None, button("编辑", self.details, "ghost")))
        self.title = label("", "title")
        self.title.setWordWrap(True)
        self.title.setMaximumHeight(70)
        layout.addWidget(self.title)
        self.state = label("", "muted")
        layout.addWidget(self.state)
        layout.addSpacing(7)
        layout.addWidget(button("＋  取样建框", self.add_frame, "primary"))
        layout.addWidget(button("＋  添加装饰", self.add_layers))
        layout.addSpacing(8)
        self.count = label("", "muted")
        layout.addWidget(row(label("图层", "section"), None, self.count))
        self.layers = QListWidget()
        self.layers.setIconSize(QSize(32, 32))
        self.layers.currentItemChanged.connect(self.item_selected)
        self.layers.itemDoubleClicked.connect(self.layer_double_click)
        layout.addWidget(self.layers)
        self.up = button("↑", lambda: self.move(1), tip="上移一层")
        self.down = button("↓", lambda: self.move(-1), tip="下移一层")
        self.hide_layer = button("隐藏", self.visibility)
        self.copy_layer = button("复制", self.duplicate)
        self.delete_layer = button("删除", self.remove, "danger")
        layout.addWidget(row(self.up, self.down, self.hide_layer, self.copy_layer, self.delete_layer))
        layout.addWidget(button("本地作品库…", self.library))
        return rail

    def workspace(self):
        w = QWidget()
        w.setObjectName("workspace")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.scenes = QComboBox()
        self.scenes.addItems(SCENES)
        self.scenes.setCurrentIndex(1)
        self.scenes.currentIndexChanged.connect(self.scene)
        self.play = button("▶  模拟", self.toggle_play)
        self.play.setCheckable(True)
        self.guides = button("九宫格", self.toggle_guides, tip="显示九宫格参考线")
        self.guides.setCheckable(True)
        self.clean = button("预览", self.toggle_clean, tip="隐藏控制柄与网格 · F6")
        self.clean.setCheckable(True)
        header = row(self.scenes, self.play, None, self.guides, self.clean)
        header.layout().setContentsMargins(12, 8, 12, 8)
        layout.addWidget(header)
        layout.addWidget(self.canvas, 1)
        self.zoom = label("200%", "muted")
        footer = row(button("背景", self.background, "ghost", "切换画布背景"), None,
                     button("−", lambda: self.canvas.set_zoom(self.canvas.zoom/1.2), "ghost"),
                     self.zoom, button("＋", lambda: self.canvas.set_zoom(self.canvas.zoom*1.2), "ghost"),
                     button("1:1", lambda: self.canvas.set_zoom(1), "ghost"),
                     button("适应", self.canvas.center, "ghost", "Ctrl+0"))
        footer.layout().setContentsMargins(10, 6, 10, 6)
        layout.addWidget(footer)
        return w

    def shortcuts(self):
        for keys, func in (("Ctrl+O", self.open), ("Ctrl+N", self.new), ("Ctrl+S", self.save),
                           ("Ctrl+Shift+S", lambda: self.save(True)), ("Ctrl+E", self.export_plugin),
                           ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo), ("Ctrl+Shift+Z", self.redo),
                           ("Ctrl+D", self.duplicate), ("Ctrl+0", self.canvas.center), ("F6", self.clean.click),
                           ("Delete", self.remove), ("Ctrl+Q", self.close)):
            a = QAction(self)
            a.setShortcut(QKeySequence(keys))
            a.triggered.connect(lambda checked=False, action=func: action())
            self.addAction(a)

    def scene(self, index):
        self.canvas.scene = index
        self.canvas.refresh(self.doc)
        self.canvas.center()

    def toggle_play(self):
        if self.play.isChecked():
            self.slideshow.start()
            self.play.setText("Ⅱ  暂停")
        else:
            self.slideshow.stop()
            self.play.setText("▶  模拟")

    def toggle_clean(self):
        self.canvas.clean = self.clean.isChecked()
        self.canvas.update()

    def toggle_guides(self):
        self.canvas.guides = self.guides.isChecked()
        self.canvas.update()

    def background(self):
        self.canvas.background = (self.canvas.background+1)%len(self.canvas.backgrounds)
        self.canvas.update()

    def refresh(self, panel=True, tab=None):
        self.canvas.refresh(self.doc)
        self.canvas.selection = self.selected
        design = self.doc.design
        dirty = self.doc != self.saved
        self.title.setText(design["title"])
        self.title.setToolTip(design["title"])
        self.setWindowTitle(("* " if dirty else "") + design["title"] + " · 星语皮肤工坊")
        self.state.setText(("未保存" if dirty else "已保存" if self.path else "新建作品") + "   ·   " + self.doc.version)
        self.state.setToolTip(str(self.path or ""))
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))
        self.fill_layers()
        if panel:
            self.inspector.refresh(tab)
        box = self.canvas.plan.box
        kind = "静态图片" if design["frame"] else ("草稿 · 待建框" if design["layers"] else "基础主题")
        self.summary.setText(f"{kind}   ·   {box.width():.0f} × {box.height():.0f} px   ·   Nova 1.0.6.3-beta.14")
        self.statusBar().showMessage("拖入 PNG 添加装饰，滚轮缩放，中键平移" if self.selected < 0
                                     else "拖动定位，顶部镜像，右上旋转，右下缩放。按住 Shift 以 15° 旋转")

    def fill_layers(self):
        self.layers.blockSignals(True)
        self.layers.clear()
        for key in self.thumbnails.keys() - self.doc.assets.keys():
            del self.thumbnails[key]
        design = self.doc.design
        items = design["layers"]
        self.count.setText(f'{sum(bool(l["opacity"]) for l in items)} / 16 可见')
        def add(name, index, key=None):
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, index)
            if key:
                if key not in self.thumbnails:
                    img = self.canvas.images.get(self.doc, key)
                    thumb = img.scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
                    self.thumbnails[key] = QIcon(QPixmap.fromImage(thumb))
                item.setIcon(self.thumbnails[key])
            self.layers.addItem(item)
            if index == self.selected:
                self.layers.setCurrentItem(item)
        add("◈   主题与配色", THEME)
        for plane in ("foreground", "background"):
            for i in reversed(range(len(items))):
                layer = items[i]
                if layer["plane"] == plane:
                    text = self.doc.names.get(layer["id"]) or f"装饰 {i+1}"
                    add(("" if layer["opacity"] else "隐藏 · ")+text, i, layer["asset"])
            if plane == "foreground" and design["frame"]:
                add("九宫格框体", FRAME, design["frame"]["asset"])
        self.layers.blockSignals(False)
        self.fill_controls()

    def item_selected(self, item, previous):
        if item:
            self.select(item.data(Qt.ItemDataRole.UserRole), False)

    def layer_double_click(self, item):
        index = item.data(Qt.ItemDataRole.UserRole)
        if index == FRAME:
            self.add_frame(True)
        elif index == THEME:
            self.details()
        else:
            self.visibility()

    def select(self, index, rebuild=True):
        self.selected = self.canvas.selection = index
        self.canvas.update()
        if rebuild:
            self.fill_layers()
        else:
            self.fill_controls()
        self.inspector.refresh(0 if index == THEME else 2)

    def neighbor(self, delta):
        """Only reorder within one paint plane. The plane selector crosses the frame."""
        layers, index = self.doc.design["layers"], self.selected
        if index < 0:
            return None
        while 0 <= index+delta < len(layers):
            index += delta
            if layers[index]["plane"] == layers[self.selected]["plane"]:
                return index
        return None

    def fill_controls(self):
        i = self.selected
        items = self.doc.design["layers"]
        self.up.setEnabled(self.neighbor(1) is not None)
        self.down.setEnabled(self.neighbor(-1) is not None)
        self.copy_layer.setEnabled(i >= 0)
        self.delete_layer.setEnabled(i != THEME)
        self.hide_layer.setEnabled(i >= 0)
        self.hide_layer.setText("显示" if i >= 0 and not items[i]["opacity"] else "隐藏")

    def apply(self, doc, index=None, panel=True, tab=None, edit=None):
        doc.prune()
        if doc == self.doc:
            return
        previous = self.doc, self.selected
        self.doc = doc
        if index is not None:
            self.selected = index
        try:
            self.refresh(panel, tab)
        except (ValueError, KeyError) as e:
            self.doc, self.selected = previous
            self.refresh()
            self.error(e)
            return
        # A held spin button or repeated key press should be a single undo step.
        now = time.monotonic()
        if not (edit and self.last_edit and self.last_edit[0] == edit and now-self.last_edit[1] < .45):
            self.history.append(previous)
            self.history = self.history[-80:]
        self.last_edit = edit, now
        self.future.clear()
        self.back.setEnabled(True)
        self.forward.setEnabled(False)

    def restore(self, source, destination):
        if source:
            self.last_edit = None
            destination.append((self.doc, self.selected))
            self.doc, self.selected = source.pop()
            self.refresh()

    def undo(self):
        self.restore(self.history, self.future)

    def redo(self):
        self.restore(self.future, self.history)

    def set_style(self, group, key, value):
        d = self.doc.clone()
        style = d.design["style"]
        if key == "preeditSize" and 0 < value < 8:
            value = 0 if style["options"][key] >= 8 else 8
            style["options"][key] = value
            self.apply(d)
            return
        (style[group] if group else style)[key] = value
        self.apply(d, panel=False, edit=("style", group, key))

    def set_layer(self, key, value):
        if self.selected < 0:
            return
        d = self.doc.clone()
        layer = d.design["layers"][self.selected]
        layer[key] = value
        if layer["side"] in ("left", "right") and layer["align"] in native.MODES[3:]:
            layer["align"] = "center"
        if layer["avoid"] not in avoidance(layer):
            layer["avoid"] = "none"
        self.apply(d, panel=key in ("side", "align"), edit=("layer", layer["id"], key))

    def set_frame(self, key, value):
        d = self.doc.clone()
        f = d.design["frame"]
        if isinstance(key, int):
            f["padding"][key] = value
        else:
            f[key] = value
        self.apply(d, panel=False, edit=("frame", key))

    def rename(self, text):
        if self.selected >= 0 and text.strip():
            d = self.doc.clone()
            d.names[d.design["layers"][self.selected]["id"]] = text.strip()
            self.apply(d, panel=False)

    def visibility(self):
        if self.selected < 0:
            return
        d = self.doc.clone()
        layer = d.design["layers"][self.selected]
        if layer["opacity"]:
            d.hidden[layer["id"]] = layer["opacity"]
            layer["opacity"] = 0
        else:
            layer["opacity"] = d.hidden.pop(layer["id"], 1)
        self.apply(d)

    def mirror(self):
        if self.selected >= 0:
            d = self.doc.clone()
            layer = d.design["layers"][self.selected]
            img = self.canvas.images.get(d, layer["asset"])
            layer["asset"] = d.add(native.png(img.mirrored(True, False)))
            self.apply(d)

    def duplicate(self):
        if self.selected >= 0:
            d = self.doc.clone()
            layers = d.design["layers"]
            layer = copy.copy(layers[self.selected])
            name = d.names.get(layer["id"], "装饰")
            layer.update(id=uid(), x=min(512, layer["x"]+8), y=min(512, layer["y"]+8))
            layers.insert(self.selected+1, layer)
            d.names[layer["id"]] = name + " 副本"
            self.apply(d, self.selected+1, tab=2)

    def move(self, delta):
        d = self.doc.clone()
        layers = d.design["layers"]
        i, j = self.selected, self.neighbor(delta)
        if j is not None:
            layers[i], layers[j] = layers[j], layers[i]
            self.apply(d, j)

    def remove(self):
        d = self.doc.clone()
        if self.selected == FRAME:
            d.design["frame"] = None
        elif self.selected >= 0:
            d.design["layers"].pop(self.selected)
        else:
            return
        self.apply(d, THEME, tab=0)

    def error(self, exc):
        QMessageBox.warning(self, "星语皮肤工坊", f"操作未完成\n{exc}")

    def add_frame(self, existing=False):
        try:
            current = self.doc.design["frame"]
            if existing and current:
                data = self.doc.assets[current["asset"]]
            else:
                path, _ = QFileDialog.getOpenFileName(self, "选择框体素材", "", "PNG 图片 (*.png *.PNG)")
                if not path:
                    return
                data = package.bounded(Path(path), 16*package.MIB)
            dialog = FrameDialog(self, data, current)
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.frame:
                d = self.doc.clone()
                d.add(data)
                d.design["frame"] = dialog.frame
                d.prune()
                d.validate()
                self.apply(d, FRAME, tab=2)
                self.canvas.center()
        except Exception as exc:
            self.error(exc)

    def add_layers(self, replace=False, paths=None):
        if not paths:
            if replace:
                path, _ = QFileDialog.getOpenFileName(self, "替换装饰", "", "PNG 图片 (*.png *.PNG)")
                paths = [path] if path else []
            else:
                paths, _ = QFileDialog.getOpenFileNames(self, "添加装饰", "", "PNG 图片 (*.png *.PNG)")
        if not paths:
            return
        try:
            d = self.doc.clone()
            items = d.design["layers"]
            if len(paths) > 128 or (not replace and len(items)+len(paths) > 256):
                raise ValueError("工程最多使用 128 份原件和 256 个图层")
            for path in map(Path, paths):
                data = package.bounded(path, 16*package.MIB)
                layer = new_layer(d.add(data), *dimensions(data))
                if replace:
                    i = self.selected
                    items[i].update(asset=layer["asset"], scale=layer["scale"])
                else:
                    i = len(items)
                    items.append(layer)
                d.names[items[i]["id"]] = path.stem
                if sum(map(len, d.assets.values())) > 64*package.MIB:
                    raise ValueError("原件总量不能超过 64 MiB")
            d.prune()
            d.validate()
            self.apply(d, i, tab=2)
            self.canvas.center()
        except Exception as exc:
            self.error(exc)

    def details(self):
        dialog = DetailsDialog(self, self.doc)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply(dialog.doc)

    def confirm(self):
        if self.doc == self.saved:
            return True
        choices = QMessageBox.StandardButton
        answer = QMessageBox.question(self, "保留更改", "要先保存当前作品吗？",
                                      choices.Save | choices.Discard | choices.Cancel, choices.Save)
        return answer == choices.Discard or (answer == choices.Save and self.save())

    def reset(self, doc, path=None, fingerprint=None):
        # Fail before discarding the current editor state if any preview input is invalid.
        self.canvas.refresh(doc)
        self.doc = self.saved = doc
        self.path, self.fingerprint = path, fingerprint
        self.selected = THEME
        self.last_edit = None
        self.history.clear()
        self.future.clear()
        self.refresh(tab=0)
        self.canvas.center()

    def new(self):
        if self.confirm():
            self.reset(Document())

    def open(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "打开作品", "", OPEN_FILTER)
        if not path:
            return
        try:
            path = Path(path).absolute()
            if path.name == "theme.json":
                self.library(path.parent)
                return
            if not self.confirm():
                return
            if path.name == "design.json":
                from .gallery import open_design
                self.reset(open_design(path))
                self.statusBar().showMessage("已打开社区案例的独立副本。保存时将生成新插件 ID。", 8000)
            else:
                doc, fingerprint = package.load(path)
                self.reset(doc, path, fingerprint)
                if tuple(map(int, doc.minimum.split("."))) > (1, 0, 6, 3):
                    self.statusBar().showMessage(f"此作品要求 Nova {doc.minimum}，保存时保留最低版本要求。")
        except Exception as exc:
            self.error(exc)

    def library(self, root=None):
        from .gallery import Library
        dialog = Library(self, root or (self.path.parent if self.path else None))
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.path:
            self.open(dialog.path)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls()]
        if all(p.suffix.lower() == ".png" for p in paths):
            self.add_layers(paths=paths)
        elif len(paths) == 1:
            if paths[0].is_dir():
                self.library(paths[0])
            else:
                self.open(paths[0])
        else:
            self.error("请选择单个作品或一组 PNG。")
        event.acceptProposedAction()

    def choose_target(self, title, ext, file_filter):
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", self.doc.design["title"])[:60] + ext
        suggestion = str(self.path.parent / name) if self.path else name
        result, _ = QFileDialog.getSaveFileName(self, title, suggestion, file_filter,
                                               options=QFileDialog.Option.DontConfirmOverwrite)
        if not result:
            return None
        path = Path(result)
        if path.suffix.lower() != ext:
            path = Path(str(path)+ext)
        if path.exists():
            if QMessageBox.question(self, title, f"覆盖已有文件「{path.name}」？",
                                    defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return None
        return path

    def expected(self, path):
        if path == self.path:
            return self.fingerprint
        return package.digest(package.bounded(path, 68*package.MIB)) if path.exists() else None

    def save(self, save_as=False, draft=False):
        try:
            d = self.doc.clone()
            if not d.design["frame"] and d.design["layers"]:
                draft = True
            target = None if save_as else self.path
            if draft and target and target.suffix.lower() != ".novaskin":
                target = None
            if target is None:
                target = self.choose_target("保存可编辑工程", ".novaskin", DRAFT_FILTER) if draft else \
                         self.choose_target("保存主题插件", ".novaplugin", PLUGIN_FILTER)
                if not target:
                    return False
            if save_as and target != self.path and target.suffix.lower() == ".novaplugin":
                d.plugin_id = ""
                d.design.update(id=uid(), revision=1)
            preview = None if target.suffix.lower() == ".novaskin" else self.canvas.plan.thumbnail()
            saved, fingerprint, warning = package.save(target, d, self.expected(target), preview)
            for previous, _ in self.history + self.future:
                previous.plugin_id, previous.static = saved.plugin_id, saved.static
                previous.design.update(id=saved.design["id"], revision=saved.design["revision"])
            self.last_edit = None
            self.doc = self.saved = saved
            self.path, self.fingerprint = target, fingerprint
            self.refresh()
            self.statusBar().showMessage(f"已保存至 {target}", 7000)
            if warning:
                QMessageBox.warning(self, "原件备份", warning)
            return True
        except Exception as exc:
            self.error(exc)
            return False

    def export_plugin(self):
        try:
            path = self.choose_target("导出主题插件", ".novaplugin", PLUGIN_FILTER)
            if not path:
                return
            if path == self.path:
                self.save()
                return
            package.save(path, self.doc, self.expected(path), self.canvas.plan.thumbnail(), compact=True)
            self.statusBar().showMessage(f"已导出并回读校验 {path}", 8000)
        except Exception as exc:
            self.error(exc)

    def export_preview(self):
        try:
            path = self.choose_target("导出当前场景", ".png", "PNG 图片 (*.png)")
            if path:
                package.atomic(path, self.canvas.plan.thumbnail(), self.expected(path))
                self.statusBar().showMessage(f"已导出预览 {path}", 7000)
        except Exception as exc:
            self.error(exc)

    def closeEvent(self, event):
        if self.confirm():
            event.accept()
        else:
            event.ignore()
