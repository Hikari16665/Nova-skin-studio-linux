# SPDX-License-Identifier: GPL-3.0-only
"""Local library and the upstream public design.json interchange format."""
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLineEdit, QListWidget,
                               QListWidgetItem, QVBoxLayout)

from . import native, package
from .dialogs import button, label, row
from .model import Document, digest, uid
from .render import Images, Layout


def open_design(path):
    path = path.absolute()
    folder = path.parent
    if folder.parent.name != "examples" or folder.is_symlink() or folder.parent.is_symlink() or path.is_symlink():
        raise ValueError("请从作品的 examples 子目录打开 design.json")
    root = folder.parent.parent
    public = json.loads(package.bounded(path, 4*package.MIB))
    design = public["doc"]
    if public["schema"] != 1 or len(public["mirrors"]) != len(design["layers"]) or len(public["images"]) > 128:
        raise ValueError("无法读取此案例版本")
    doc = Document(design=design, version=public["version"])
    remaining = 64*package.MIB
    for key, relative in public["images"].items():
        parts = Path(relative).parts
        if (Path(relative).is_absolute() or ".." in parts or not relative.lower().endswith(".png") or
                not (parts[0] == "materials" or relative == f"examples/{folder.name}/assets/{key}.png")):
            raise ValueError("案例素材路径无效")
        file = root
        for part in parts:
            file /= part
            if file.is_symlink():
                raise ValueError("案例不接受链接")
        data = package.bounded(file, min(16*package.MIB, remaining))
        remaining -= len(data)
        if digest(data) != key:
            raise ValueError("素材摘要不符 · " + relative)
        doc.assets[key] = data
    rows = public["rows"]
    style = design["style"]
    style.setdefault("font", dict(face="", mono="", latin="", size=15))
    style["font"].setdefault("latin", "")
    style["options"] = dict(public["elements"], preeditSize=rows["size"], preeditGap=rows["gap"],
                            preeditPosition="top" if rows["fixed"] else "auto")
    for key in ("columnGap", "cardRadius", "rowHeight", "chipHeight", "chipRadius"):
        style["options"][key] = public[key]
    design.pop("parent", None)
    design["source"] = f'改编自《{design["title"]}》 · {design["author"]} · {design["id"]} · {design["source"]}'
    design["id"] = uid()
    doc.validate()
    package.version_fields(doc)
    for layer, mirror in zip(design["layers"], public["mirrors"]):
        if mirror:
            img = native.image(doc.assets[layer["asset"]])
            layer["asset"] = doc.add(native.png(img.mirrored(True, False)))
        doc.names[layer["id"]] = Path(public["images"].get(layer["asset"], "装饰")).stem[:30]
    doc.prune()
    doc.validate()
    return doc


class Library(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.resize(780, 510)
        self.setWindowTitle("本地作品库")
        self.path = None
        self.collection = native.HERE.parent / "build/gallery/skins"
        layout = QVBoxLayout(self)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("搜索文件名或案例")
        self.filter.textChanged.connect(self.search)
        head = row(label("作品库", "title"), None, self.filter, button("选择目录…", self.choose))
        if self.collection.is_dir():
            head.layout().addWidget(button("社区案例", lambda: self.scan(self.collection)))
        layout.addWidget(head)
        body = QHBoxLayout()
        self.items = QListWidget()
        self.items.currentItemChanged.connect(self.show_item)
        self.items.itemDoubleClicked.connect(lambda: self.accept() if self.path else None)
        body.addWidget(self.items, 2)
        right = QVBoxLayout()
        self.thumb = label("")
        self.thumb.setMinimumSize(380, 275)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet("background:#e7ebf1;border-radius:8px")
        self.info = label("", "muted")
        self.info.setWordWrap(True)
        right.addWidget(self.thumb)
        right.addWidget(self.info)
        body.addLayout(right, 3)
        layout.addLayout(body)
        self.load = button("打开作品", self.accept, "primary")
        layout.addWidget(row(label("社区原件保留在原目录，改编前请核对许可。", "muted"), None, self.load))
        self.load.setEnabled(False)
        if root or self.collection.is_dir():
            self.scan(root or self.collection)
        else:
            self.info.setText("选择包含插件、工程或社区案例的文件夹。")

    def choose(self):
        result = QFileDialog.getExistingDirectory(self, "选择作品目录")
        if result:
            self.scan(Path(result))

    def scan(self, root):
        self.filter.clear()
        self.items.clear()
        self.show_item(None)
        for pattern in ("*.novaplugin", "*.novaskin", "examples/*/design.json", "*/examples/*/design.json"):
            for path in sorted(root.glob(pattern)):
                if path.is_symlink() or not path.is_file():
                    continue
                name = path.stem
                if path.name == "design.json":
                    try:
                        name = json.loads(package.bounded(path, 4*package.MIB))["doc"]["title"]
                    except Exception:
                        name = path.parent.name
                item = QListWidgetItem(str(name))
                item.setToolTip(str(path))
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                self.items.addItem(item)
        if self.items.count():
            self.items.setCurrentRow(0)
        else:
            self.info.setText("此目录没有找到作品。")

    def search(self, text):
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())

    def show_item(self, item):
        self.path = None
        self.load.setEnabled(False)
        self.thumb.clear()
        self.info.clear()
        if not item:
            return
        try:
            path = Path(item.data(Qt.ItemDataRole.UserRole))
            public = path.name == "design.json"
            doc = open_design(path) if public else package.load(path)[0]
            d = doc.design
            pix = QPixmap()
            pix.loadFromData(Layout(doc, 1, Images()).thumbnail())
            self.thumb.setPixmap(pix.scaled(370, 260, Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))
            self.info.setText(f'{d["title"]}   ·   {doc.version}\n{d["author"]}   ·   {d["license"]}\n'
                              + (d["source"] or doc.description)[:170])
            self.load.setText("打开独立副本" if public else "打开作品")
            self.path = path
            self.load.setEnabled(True)
        except Exception as exc:
            self.info.setText(str(exc))
