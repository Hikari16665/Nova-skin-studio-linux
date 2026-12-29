# SPDX-License-Identifier: GPL-3.0-only
"""Bounded package I/O. Never unpack a plugin into the user's filesystem."""
import io
import json
import math
import os
import re
import tempfile
import zipfile
from dataclasses import asdict
from pathlib import Path

from . import native
from .model import Document, digest, dimensions, new_layer, style_from_theme

MIB = 1 << 20
MINIMUM = "1.0.6.3"
VERSION = r"[0-9]+(?:\.[0-9]+){1,3}(?:-(?:alpha|beta|rc)\.[0-9]+)?"
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
PLUGIN_ID = r"[a-z0-9_-]{1,64}"


def bounded(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"文件不存在或超过限制 · {path.name}")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError(f"文件为空或超过限制 · {path.name}")
    return data


def archive(data, draft=False):
    result, used = {}, set()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if len(entries) > (129 if draft else 22):
            raise ValueError("文件数量超过限制")
        budget = (66 if draft else 12) * MIB
        for item in entries:
            name = item.orig_filename
            budget -= item.file_size
            if (budget < 0 or not FILE.fullmatch(name) or name.lower() in used or
                    item.flag_bits & 1 or item.compress_type not in (0, 8)):
                raise ValueError(f"无效或重复的压缩包条目 · {name}")
            used.add(name.lower())
            result[name] = z.read(item)
    return result


def scalar(raw):
    quote = ""
    for i, ch in enumerate(raw):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or raw[i-1].isspace()):
            raw = raw[:i]
            break
    value = raw.strip()
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        return value[1:-1]
    return value


def manifest(files):
    data = files["manifest.yaml"]
    if len(data) > 65536 or b"\0" in data:
        raise ValueError("清单无效")
    meta, hashes, section = {}, {}, False
    for line in data.decode("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, sep, val = line.partition(":")
        nested = line[0].isspace()
        if not sep or (nested and (not section or not line.startswith("  ") or line[2].isspace())):
            raise ValueError("清单结构错误")
        key = scalar(key.strip())
        dest = hashes if nested else meta
        if key in dest:
            raise ValueError("清单字段重复 · " + key)
        dest[key] = scalar(val)
        if not nested:
            section = key == "files" and not dest[key]
    if (meta.get("type") != "theme" or meta.get("api_version", "1") != "1" or
            not all(meta.get(k) for k in ("id", "name", "version", "author", "license")) or
            not re.fullmatch(PLUGIN_ID, meta["id"]) or meta["id"] == "quanpin"):
        raise ValueError("请选择有效的 Nova API 1 主题插件")
    if hashes != {k: digest(v) for k, v in files.items() if k != "manifest.yaml"}:
        raise ValueError("文件列表或 SHA-256 摘要不匹配")
    return meta


def version_fields(doc):
    if not re.fullmatch(VERSION, doc.version) or len(doc.version) > 64:
        raise ValueError("版本号应为 1.0.0 或 1.0.0-beta.1 等格式")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", doc.minimum) or len(doc.minimum) > 64:
        raise ValueError("最低版本号无效")
    if doc.plugin_id and (not re.fullmatch(PLUGIN_ID, doc.plugin_id) or doc.plugin_id == "quanpin"):
        raise ValueError("插件 ID 无效")


def import_plugin(data):
    files = archive(data)
    meta = manifest(files)
    limits = {"theme.yaml": 65536, "skin.yaml": 16384, "preview.png": 2*MIB,
              "README.md": 256*1024, "manifest.yaml": 65536}
    for name, content in files.items():
        if name in limits:
            if len(content) > limits[name]:
                raise ValueError("文件超限 · " + name)
        elif not name.lower().endswith(".png"):
            raise ValueError("不支持的文件 · " + name)
    images = {k: v for k, v in files.items() if k not in limits}
    sizes = {k: dimensions(v) for k, v in images.items()}
    if sum(map(len, images.values())) > 8*MIB or sum(w*h for w, h in sizes.values()) > 4*MIB:
        raise ValueError("图片总量超限")
    parsed = native.parse(files["theme.yaml"], files.get("skin.yaml"), sizes)
    doc = Document(version=meta["version"], plugin_id=meta["id"], static="skin" in parsed,
                   description=meta.get("description", ""), minimum=meta.get("min_nova", MINIMUM))
    version_fields(doc)
    if "README.md" in files:
        doc.readme = files["README.md"].decode("utf-8")
    doc.design.update(title=meta["name"], author=meta["author"], source=meta.get("source", ""),
                      license=meta["license"], style=style_from_theme(parsed["theme"]))
    used = set()
    if doc.static:
        frame = parsed["skin"]["frame"]
        used.add(frame["asset"])
        frame["asset"] = doc.add(images[frame["asset"]])
        doc.design["frame"] = frame
        for raw in parsed["skin"]["layers"]:
            name = raw.pop("asset")
            used.add(name)
            w, h = sizes[name]
            width = raw.pop("width") or w
            scale = width / w
            if scale*w > width:
                scale = math.nextafter(scale, 0)
            layer = new_layer(doc.add(images[name]), w, h)
            layer.update(raw, scale=scale)
            doc.design["layers"].append(layer)
            doc.names[layer["id"]] = Path(name).stem
    if used != set(images):
        raise ValueError("存在未引用的 PNG")
    doc.validate()
    return doc


def pack(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for key, data in files.items():
            z.writestr(key, data)
    return out.getvalue()


def make_plugin(doc, preview=None, compact=False):
    version_fields(doc)
    if doc.design["layers"] and not doc.design["frame"]:
        raise ValueError("请先取样建框，或保存为可编辑工程。")
    design = dict(doc.design, frame=doc.resolved_frame())
    if design["frame"] and max(design["frame"]["padding"]) > 256:
        raise ValueError("避让留白超过 256，请缩小装饰或调整偏移。")
    with tempfile.TemporaryDirectory(prefix="nova-studio-") as directory:
        target = Path(directory) / "output.novaplugin"
        native.export(design, doc.assets, target, compact)
        files = archive(bounded(target, 12*MIB))
    head = files.pop("manifest.yaml").decode().split("\nfiles:\n")[0].splitlines()
    if doc.readme is not None:
        files["README.md"] = doc.readme.encode()
    if preview:
        files["preview.png"] = preview
    minimum = max(MINIMUM, doc.minimum, key=lambda v: tuple(map(int, v.split("."))))
    changes = dict(version=doc.version, min_nova=f'"{minimum}"')
    if doc.plugin_id and doc.static == bool(design["frame"]):
        changes["id"] = doc.plugin_id
    for i, line in enumerate(head):
        key = line.partition(":")[0]
        if key in changes:
            head[i] = f"{key}: {changes[key]}"
    if doc.description:
        if not doc.description.isprintable() or ('"' in doc.description and "'" in doc.description):
            raise ValueError("简介只能使用单行文本，请避免混用两种英文引号。")
        quote = "'" if '"' in doc.description else '"'
        head.append(f"description: {quote}{doc.description}{quote}")
    head.append("files:")
    head.extend(f"  {name}: {digest(data)}" for name, data in files.items())
    files["manifest.yaml"] = ("\n".join(head) + "\n").encode()
    data = pack(files)
    if len(data) > 12*MIB:
        raise ValueError("插件超过 12 MiB")
    checked = import_plugin(data)
    return data, checked.plugin_id


def make_draft(doc, fingerprint=""):
    doc.validate()
    fields = asdict(doc)
    assets = fields.pop("assets")
    fields["fingerprint"] = fingerprint
    payload = json.dumps(fields, ensure_ascii=False, allow_nan=False).encode()
    if len(payload) > 2*MIB:
        raise ValueError("工程信息过大")
    return pack({"project.json": payload, **{k+".png": v for k, v in assets.items()}})


def open_draft(data, fingerprint=""):
    files = archive(data, draft=True)
    raw = files.pop("project.json")
    if len(raw) > 2*MIB:
        raise ValueError("工程信息超限")
    fields = json.loads(raw)
    if fields.pop("fingerprint") != fingerprint and fingerprint:
        raise ValueError("成品已更新")
    if any(k != digest(v)+".png" for k, v in files.items()):
        raise ValueError("工程原件摘要不匹配")
    doc = Document(assets={k[:-4]: v for k, v in files.items()}, **fields)
    doc.validate()
    style = doc.design["style"]
    if "options" not in style or "latin" not in style.get("font", {}):
        raise ValueError("工程缺少排版信息")
    if any(not {"avoid", "spacing", "count"} <= layer.keys() for layer in doc.design["layers"]):
        raise ValueError("工程缺少图层属性")
    version_fields(doc)
    return doc


def sidecar(path):
    return path.parent / ".nova" / (path.name + ".novaskin")


def load(path, restore=True):
    if path.suffix.lower() == ".novaskin":
        data = bounded(path, 68*MIB)
        return open_draft(data), digest(data)
    data = bounded(path, 12*MIB)
    doc, fingerprint = import_plugin(data), digest(data)
    cache = sidecar(path)
    if restore and not cache.parent.is_symlink() and not cache.is_symlink() and cache.is_file():
        try:
            snapshot = open_draft(bounded(cache, 68*MIB), fingerprint)
            if snapshot.plugin_id == doc.plugin_id:
                doc = snapshot
        except Exception:
            pass  # A stale or broken local cache never prevents opening the verified plugin.
    return doc, fingerprint


def atomic(path, data, expected=None):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".studio-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if expected is None:
            os.link(tmp, path)  # never clobber an unexpected new file
        else:
            if path.is_symlink() or digest(bounded(path, 68*MIB)) != expected:
                raise ValueError("磁盘文件已改变，请另存为。")
            os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def save(path, doc, expected=None, preview=None, compact=False):
    updated = doc.clone()
    updated.design["revision"] += 1
    if path.suffix.lower() == ".novaskin":
        data = make_draft(updated)
    else:
        data, updated.plugin_id = make_plugin(updated, preview, compact)
        updated.static = bool(updated.design["frame"])
    atomic(path, data, expected)
    fingerprint = digest(data)
    warning = ""
    if path.suffix.lower() == ".novaplugin" and not compact:
        cache = sidecar(path)
        try:
            cache.parent.mkdir(mode=0o700, exist_ok=True)
            if cache.parent.is_symlink() or cache.is_symlink():
                raise ValueError("拒绝写入链接")
            previous = None
            if cache.exists():
                old = bounded(cache, 68*MIB)
                # Never replace an unrelated draft or file in the user's .nova folder.
                try:
                    open_draft(old, expected or fingerprint)
                except Exception as exc:
                    raise ValueError("现有备份与原文件不匹配，已保留旧备份") from exc
                previous = digest(old)
            atomic(cache, make_draft(updated, fingerprint), previous)
        except (OSError, ValueError) as exc:
            warning = f"插件已保存，但原件备份失败。请另存工程。\n{exc}"
    return updated, fingerprint, warning
