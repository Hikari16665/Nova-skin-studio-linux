# SPDX-License-Identifier: GPL-3.0-only
"""Typed bindings. All returned views are copied while their handles are alive."""
import ctypes as c
import json
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

HERE = Path(__file__).resolve().parents[1]
LIB = HERE / "libnova_studio.so"
if not LIB.exists():
    LIB = HERE.parent / "build/linux/libnova_studio.so"
lib = c.CDLL(str(LIB))
if lib.ns_abi_version() != 7:
    raise RuntimeError("工坊组件版本不匹配，请重新构建。")

ptr, text, size, uint, real = c.c_void_p, c.c_char_p, c.c_uint64, c.c_uint32, c.c_double
out = c.POINTER(ptr)
measure_fn = c.CFUNCTYPE(real, text, c.c_int32, real, ptr)


class View(c.Structure):
    _fields_ = [("data", ptr), ("length", size)]

    def copy(self):
        return c.string_at(self.data, self.length)


def bind(name, result, *args):
    func = getattr(lib, "ns_" + name)
    func.argtypes, func.restype = args, result
    return func


_error = bind("last_error", text, c.POINTER(size))
int_type = c.c_int32
_create = bind("create", int_type, text, size, c.POINTER(View), uint, out)
_release = bind("release", None, ptr)
_export = bind("export", int_type, ptr, text, size, uint)
_preview = bind("preview", int_type, ptr, int_type, measure_fn, ptr, out, c.POINTER(View))
_free_display = bind("display_release", None, ptr)
_pixels = bind("pixels", int_type, text, size, c.POINTER(uint), out)
_sample = bind("sample", int_type, text, size, c.POINTER(uint), int_type, int_type, uint, out)
_size = bind("sample_size", int_type, c.POINTER(uint), int_type, int_type, uint, c.POINTER(uint))
_view = bind("image_view", int_type, ptr, c.POINTER(uint), c.POINTER(uint), c.POINTER(View))
_free_image = bind("image_release", None, ptr)
_read = bind("linux_read", text, text, text, text)
_frame = bind("frame_plan", int_type, c.POINTER(real), c.POINTER(real))
_layer = bind("decoration_plan", int_type, c.POINTER(real), c.POINTER(real))


def check(status):
    if status:
        raise ValueError(_error(None).decode())


def parse(theme, skin, dimensions):
    for yaml in (theme, skin):
        if yaml is not None:
            yaml.decode("utf-8")
            if b"\0" in yaml:
                raise ValueError("YAML 含空字符")
    result = json.loads(_read(theme, skin, json.dumps(dimensions).encode()))
    if "error" in result:
        raise ValueError(result["error"])
    return result


@contextmanager
def project(design, assets):
    data = json.dumps(design, ensure_ascii=False, allow_nan=False).encode()
    views = (View * len(assets))(*(View(c.cast(text(b), ptr), len(b)) for b in assets.values()))
    handle = ptr()
    check(_create(data, len(data), views, len(views), c.byref(handle)))
    try:
        yield handle
    finally:
        _release(handle)


def export(design, assets, path, compact=False):
    filename = str(path).encode()
    mode = (2 if compact else 1) if design["frame"] else 0
    with project(design, assets) as p:
        check(_export(p, filename, len(filename), mode))


def display(design, scene, width):
    @measure_fn
    def measure(value, role, pixels, _):
        try:
            return width(value.decode(), role, pixels)
        except Exception:
            return -1

    with project(dict(design, frame=None, layers=[]), {}) as p:
        handle, data = ptr(), View()
        check(_preview(p, scene, measure, None, c.byref(handle), c.byref(data)))
        try:
            return json.loads(data.copy())
        finally:
            _free_display(handle)


def recipe(frame):
    s = frame.get("sampling", {})
    return ((uint * 4)(*frame["corner"]), s.get("side", 4), s.get("radius", 0), s.get("mirror", True))


def image(data, frame=None):
    handle = ptr()
    if frame and "slice" not in frame:
        check(_sample(data, len(data), *recipe(frame), c.byref(handle)))
    else:
        check(_pixels(data, len(data), None, c.byref(handle)))
    try:
        w, h, buf = uint(), uint(), View()
        check(_view(handle, c.byref(w), c.byref(h), c.byref(buf)))
        return QImage(buf.copy(), w.value, h.value, QImage.Format.Format_RGBA8888).copy()
    finally:
        _free_image(handle)


def png(img):
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not img.save(buffer, "PNG"):
        raise ValueError("无法编码 PNG")
    return bytes(buffer.data())


def slices(frame):
    if "slice" in frame:
        return frame["slice"]
    result = (uint * 4)()
    check(_size(*recipe(frame), result))
    return list(result[2:]) * 2


def cuts(target, frame):
    if not frame:
        values = [*target] + [0] * 10
    else:
        values = [*target, *frame["padding"], frame["minWidth"], frame["height"], *slices(frame)]
    result = (real * 8)()
    check(_frame((real * 14)(*values), result))
    return list(result)


SIDES = ["left", "right", "top", "bottom"]
MODES = ["start", "center", "end", "repeat", "space-between", "stretch"]


def placement(rect, layer, w, h):
    values = [*rect, w, h, layer["angle"], layer["scale"], layer["x"], layer["y"],
              SIDES.index(layer["side"]), MODES.index(layer["align"]), layer["spacing"], layer["count"]]
    result = (real * 6)()
    check(_layer((real * 14)(*values), result))
    return list(result)
