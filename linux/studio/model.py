# SPDX-License-Identifier: GPL-3.0-only
"""Editable snapshots. Original PNG bytes are shared by the undo history."""
import copy
import hashlib
import math
import struct
import uuid
from dataclasses import dataclass, field

from . import native


def uid():
    return uuid.uuid4().hex


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dimensions(data):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("不是有效的 PNG")
    return struct.unpack(">II", data[16:24])


def style_from_theme(values):
    def num(key):
        return float(values[key])
    return dict(appearance=values["appearance"],
                colors={k[7:]: v for k, v in values.items() if k.startswith("colors/") and v},
                edge=int(num("layout/edge")), chipPadding=int(num("style/chip_padding")),
                font=dict(face=values["font/face"], latin=values["font/latin"],
                          mono=values["font/mono"], size=num("font/size")),
                options=dict(preeditSize=num("font/preedit_size"), preeditGap=num("layout/preedit_gap"),
                             preeditPosition=values["layout/preedit_position"], columnGap=num("layout/column_gap"),
                             rowHeight=num("layout/row_height"), chipHeight=num("layout/chip_height"),
                             cardRadius=num("style/card_radius"), chipRadius=num("style/chip_radius"),
                             backdrop=values["layout/backdrop"], connector=values["style/connector"],
                             branch=values["style/branch"], divider=values["style/divider"],
                             separator=values["style/syllable_separator"], selectedChar=values["style/selected_char"],
                             previewAlt=values["style/preview_alt"]))


def initial():
    style = style_from_theme(native.parse(b"name: Nova\n", None, {})["theme"])
    style.update(edge=8, colors=dict(card="#202941", text="#EFF4FF", blue="#4C67CC",
                                     focus="#9CF0D3", focus_text="#16263C", alt_fill="#303D56",
                                     purple="#8854BE", orange="#C66733", green="#288468"))
    style["options"].update(backdrop="panel", selectedChar="invert")
    return dict(schemaVersion=1, id=uid(), revision=1, title="未命名主题", author="", license="",
                source="", style=style, frame=None, layers=[])


def new_layer(key, width, height):
    return dict(id=uid(), asset=key, plane="foreground", side="right", align="center",
                x=0, y=0, angle=0, scale=min(1, 96 / max(width, height)), opacity=1,
                spacing=64, count=3, avoid="none")


def avoidance(layer):
    side, mode = layer["side"], layer["align"]
    choices = ["none", side]
    if mode in ("start", "end"):
        others = ("top", "bottom") if side in ("left", "right") else ("left", "right")
        choices.append(others[mode == "end"])
    return choices


def rounded(v):
    return math.copysign(math.floor(abs(v) + .5), v)


@dataclass
class Document:
    design: dict = field(default_factory=initial)
    assets: dict = field(default_factory=dict)
    version: str = "1.0.1"
    description: str = ""
    readme: str | None = None
    minimum: str = "1.0.6.3"
    plugin_id: str = ""
    static: bool = False
    names: dict = field(default_factory=dict)
    hidden: dict = field(default_factory=dict)

    def clone(self):
        return copy.deepcopy(self)

    def add(self, data):
        key = digest(data)
        self.assets[key] = data
        return key

    def prune(self):
        keys = {item["asset"] for item in self.design["layers"]}
        if self.design["frame"]:
            keys.add(self.design["frame"]["asset"])
        self.assets = {k: self.assets[k] for k in keys}
        ids = {l["id"] for l in self.design["layers"]}
        self.names = {k: v for k, v in self.names.items() if k in ids}
        self.hidden = {k: v for k, v in self.hidden.items() if k in ids}

    def validate(self):
        with native.project(self.design, self.assets):
            pass
        if not all(isinstance(v, str) for v in (self.description, self.minimum, self.plugin_id, self.version)):
            raise ValueError("作品信息无效")
        if self.readme is not None and len(self.readme.encode()) > 256 << 10:
            raise ValueError("说明不能超过 256 KiB")
        if (not all(isinstance(v, str) for v in self.names.values()) or
                not all(isinstance(v, (float, int)) and 0 < v <= 1 for v in self.hidden.values())):
            raise ValueError("图层状态无效")

    def resolved_frame(self):
        frame = self.design["frame"]
        if not frame:
            return None
        padding = frame["padding"].copy()
        for layer in self.design["layers"]:
            edge = layer["avoid"]
            if edge == "none" or not layer["opacity"] or edge not in avoidance(layer):
                continue
            w, h = dimensions(self.assets[layer["asset"]])
            box = native.placement([0, 0, 1, 1], dict(layer, align="start"), w, h)
            width = math.ceil(box[2])
            height = math.ceil(box[3]) if layer["angle"] % 360 else width * h / w
            x, y = rounded(layer["x"]), rounded(layer["y"])
            i = ["left", "top", "right", "bottom"].index(edge)
            intrusion = [width+x, height+y, width-x, height-y][i]
            padding[i] = max(padding[i], math.ceil(intrusion + 2 - self.design["style"]["edge"]))
        return dict(frame, padding=padding)
