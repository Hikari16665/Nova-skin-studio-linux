# SPDX-License-Identifier: GPL-3.0-only
"""Render the Nova UI display list for both the canvas and the plugin thumbnail."""
import math
import re
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from . import native
from .model import dimensions

SCENES = ["单字", "中英混排", "分支候选", "向上展开", "长候选列表", "设置预览", "窄窗换行", "联想预测", "状态提示"]
COLORS = {"blue": "蓝色词块", "orange": "橙色词块", "purple": "紫色词块", "green": "绿色词块",
          "focus": "焦点底色", "alt_fill": "备选底色", "alt_hover": "备选悬停", "card": "底板",
          "branch": "分支线", "text": "主文字", "dim": "辅助文字", "share": "词频",
          "focus_text": "焦点文字", "chip_text": "词块文字", "preedit": "编码行", "divider": "分割线",
          "connector": "连接线"}


def rgba(value):
    c = QColor(value[:7])
    if len(value) == 9:
        c.setAlpha(int(value[7:], 16))
    return c


def hex_color(c):
    return c.name().upper() + (f"{c.alpha():02X}" if c.alpha() != 255 else "")


@lru_cache(maxsize=64)
def font(family, pixels, role):
    f = QFont()
    f.setFamilies([part.strip() for part in family.split(",") if part.strip()] +
                  (["monospace", "Noto Sans CJK SC"] if role else ["Noto Sans CJK SC", "sans-serif"]))
    f.setPixelSize(max(1, round(pixels)))
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if role == 1:
        f.setWeight(QFont.Weight.Medium)
    return f


def text_segments(value, role, size, fonts):
    if role or not fonts["latin"]:
        yield value, font(fonts["mono" if role else "face"], size, role)
        return
    for part in re.split(r"([a-zA-Z0-9À-ɏḀ-ỿ]+)", value):
        if part:
            yield part, font(fonts["latin" if ord(part[0]) < 0x250 and part[0].isalnum() else "face"],
                             size, role)


class Images:
    def __init__(self):
        self.cache = {}
        self.sample = self.recipe = None

    def get(self, doc, key):
        if key not in self.cache:
            self.cache[key] = native.image(doc.assets[key])
        return self.cache[key]

    def frame(self, doc, f):
        if "slice" in f:
            return self.get(doc, f["asset"])
        recipe = (f["asset"], f["corner"], f.get("sampling"))
        if recipe != self.recipe:
            self.sample = native.image(doc.assets[f["asset"]], f)
            self.recipe = recipe
        return self.sample


class Layout:
    def __init__(self, doc, scene, images):
        self.doc, self.images = doc, images
        self.style = doc.design["style"]
        self.fonts = self.style["font"]

        def measure(text, role, size):
            return sum(QFontMetricsF(f).horizontalAdvance(part)
                       for part, f in text_segments(text, role, size, self.fonts))

        self.view = v = native.display(doc.design, scene, measure)
        self.colors = [QColor(*channels) for channels in v["Colors"]]
        self.frame = f = doc.resolved_frame()
        target = v["Main"] if f and f["layout"] == "layered" else v["Panel"]
        self.cuts = c = native.cuts(target, f)
        self.box = QRectF(c[0], c[4], c[3]-c[0], c[7]-c[4])
        self.bounds = self.box.united(QRectF(*v["Panel"]))
        self.instances = []
        for layer in doc.design["layers"]:
            size = dimensions(doc.assets[layer["asset"]])
            x, y, w, h, step, count = native.placement(self.box.getRect(), layer, *size)
            rects = [QRectF(x+i*step, y, w, h) for i in range(int(count))]
            if layer["opacity"] > 0:
                for r in rects:
                    self.bounds = self.bounds.united(r)
            self.instances.append(rects)

    def draw_frame(self, p):
        if not self.frame:
            if "Backdrop" in self.view:
                p.setBrush(self.colors[7])
                radius = self.style["options"]["cardRadius"]
                p.drawRoundedRect(QRectF(*self.view["Backdrop"]), radius, radius)
            return
        img = self.images.frame(self.doc, self.frame)
        l, t, r, b = native.slices(self.frame)
        xs = (0, l, img.width()-r, img.width())
        ys = (0, t, img.height()-b, img.height())
        c = self.cuts
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        for row in range(3):
            for col in range(3):
                src = QRectF(xs[col], ys[row], xs[col+1]-xs[col], ys[row+1]-ys[row])
                dst = QRectF(c[col], c[row+4], c[col+1]-c[col], c[row+5]-c[row+4])
                if not src.isEmpty() and not dst.isEmpty():
                    p.drawImage(dst, img, src)
        p.restore()

    def draw_layers(self, p, plane):
        for layer, rects in zip(self.doc.design["layers"], self.instances):
            if layer["plane"] != plane or layer["opacity"] <= 0:
                continue
            img = self.images.get(self.doc, layer["asset"])
            w, h = img.width()*layer["scale"], img.height()*layer["scale"]
            for rect in rects:
                p.save()
                p.setOpacity(layer["opacity"])
                p.translate(rect.center())
                if layer["align"] == "stretch":
                    unscaled = native.placement(self.box.getRect(), dict(layer, align="start"),
                                                img.width(), img.height())[2]
                    p.scale(rect.width()/unscaled, 1)
                p.rotate(layer["angle"])
                p.drawImage(QRectF(-w/2, -h/2, w, h), img)
                p.restore()

    def draw(self, p, hover=None):
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(Qt.PenStyle.NoPen)
        self.draw_layers(p, "background")
        self.draw_frame(p)
        self.draw_layers(p, "foreground")
        v, colors = self.view, self.colors
        if "Divider" in v:
            x1, x2, y = v["Divider"]
            p.setPen(QPen(colors[15], 1))
            p.drawLine(QPointF(x1, y), QPointF(x2, y))
        for name in ("Links", "Boxes"):
            p.setPen(Qt.PenStyle.NoPen)
            for box in v.get(name, []):
                rect = QRectF(*box["Rect"])
                color = box["Color"]
                if hover is not None and color == 5 and rect.contains(hover):
                    color = 6
                p.setBrush(colors[color])
                p.drawRoundedRect(rect, box["Radius"], box["Radius"])
            if name == "Links" and v.get("Path"):
                path = QPainterPath()
                for kind, x, y, ax, ay, bx, by in v["Path"]:
                    if kind == 0:
                        path.moveTo(x, y)
                    elif kind == 1:
                        path.lineTo(x, y)
                    elif kind == 2:
                        path.cubicTo(ax, ay, bx, by, x, y)
                p.strokePath(path, QPen(colors[8], 1))
        for run in v.get("Runs", []):
            pieces = [(run["Text"], run["Color"])]
            if 0 <= run["Start"] < run["End"]:
                raw = run["Text"].encode("utf-16-le")
                start, end = 2*run["Start"], 2*run["End"]
                pieces = [(part.decode("utf-16-le", errors="replace"), color)
                          for part, color in [(raw[:start], run["Color"]), (raw[start:end], run["Highlight"]),
                                              (raw[end:], run["Color"])]]
            x = run["X"]
            for value, color in pieces:
                p.setPen(colors[color])
                for part, f in text_segments(value, run["Font"], run["Size"], self.fonts):
                    p.setFont(f)
                    p.drawText(QPointF(x, run["Baseline"]), part)
                    x += QFontMetricsF(f).horizontalAdvance(part)
        p.restore()

    def thumbnail(self):
        bounds = self.bounds.adjusted(-12, -12, 12, 12)
        factor = min(2, 768/bounds.width(), 512/bounds.height())
        result = QImage(min(768, math.ceil(bounds.width()*factor)), min(512, math.ceil(bounds.height()*factor)),
                        QImage.Format.Format_ARGB32_Premultiplied)
        result.fill(Qt.GlobalColor.transparent)
        with QPainter(result) as p:
            p.scale(factor, factor)
            p.translate(-bounds.topLeft())
            self.draw(p)
        return native.png(result)
