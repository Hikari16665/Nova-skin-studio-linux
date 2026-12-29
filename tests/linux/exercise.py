# SPDX-License-Identifier: GPL-3.0-only
"""Run inside tests/linux/isolated.sh. Uses a real xcb window, plus the CLI."""
import argparse
import io
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt, QPoint, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QPushButton, QDoubleSpinBox

from main import application, Editor
from studio import native, package
from studio.dialogs import FrameDialog, DetailsDialog
from studio.gallery import open_design, Library
from studio.model import Document
from studio.render import Layout, Images

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/grid-lamp"
LEFT = Qt.MouseButton.LeftButton


def expect_invalid(f):
    try:
        f()
    except (ValueError, KeyError, zipfile.BadZipFile):
        return
    raise AssertionError("Expected invalid content")


def direct(out):
    d = Document()
    p = out / "纯色.novaplugin"
    d.design["title"] = "星语 · 校验"
    d.design["style"]["colors"]["card"] = "#A3B2C1C4"
    d.description = "基础主题 #1"
    d.readme = "自定义说明\n"
    saved, fingerprint, warning = package.save(p, d)
    assert not warning and package.load(p)[0] == saved
    opened = package.load(p, restore=False)[0]
    assert opened.description == d.description and opened.readme == d.readme
    assert opened.design["style"]["colors"]["card"].upper() == "#A3B2C1C4"
    files = package.archive(p.read_bytes())
    assert "skin.yaml" not in files
    assert b'1.0.6.3' in files["manifest.yaml"]
    for name in ("../escape.png", "/home/escape.png", "Theme.yaml"):
        expect_invalid(lambda: package.archive(package.pack({**files, name: b"bad"})))
    expect_invalid(lambda: package.import_plugin(package.pack({**files, "theme.yaml": b"changed"})))
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("huge.png", bytes(13 << 20))
    expect_invalid(lambda: package.archive(pack.getvalue()))
    conflict = out / "conflict"
    conflict.write_bytes(b"other")
    expect_invalid(lambda: package.save(conflict, d, fingerprint))
    assert conflict.read_bytes() == b"other"
    # Re-saving preserves the ID, and stale local originals must never be overwritten.
    d.plugin_id = saved.plugin_id
    d.design["title"] = "再次保存"
    saved, fingerprint, warning = package.save(p, d, fingerprint)
    assert not warning and package.load(p)[0] == saved
    backup = package.sidecar(p)
    backup.write_bytes(b"unrelated file")
    saved, fingerprint, warning = package.save(p, saved, fingerprint)
    assert warning and backup.read_bytes() == b"unrelated file"
    assert package.load(p)[0].plugin_id == saved.plugin_id
    for profile in ("base", "frame", "layered"):
        data = (ROOT / f"tests/fixtures/appearance-v1/{profile}.novaplugin").read_bytes()
        fixture = package.import_plugin(data)
        converted, key = package.make_plugin(fixture)
        assert fixture.plugin_id == key and package.import_plugin(converted).minimum == "1.0.7"
    for kind in ("base", "static"):
        folder = FIXTURES / ("grid-lamp-" + kind)
        doc = package.import_plugin(package.pack({p.name: p.read_bytes() for p in folder.iterdir()}))
        data, key = package.make_plugin(doc)
        assert doc.plugin_id == key
        (out / (key+".novaplugin")).write_bytes(data)
    print("PASS package integrity, conflicts, minimum versions and legacy aliases", flush=True)


def launch(cli, path, title):
    args = [cli, path] if path else [cli]
    process = subprocess.Popen(args, cwd=Path.home(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(100):
            if process.poll() is not None:
                raise AssertionError(process.stderr.read().decode())
            tree = subprocess.check_output(["xwininfo", "-root", "-tree"]).decode()
            if title + " · 星语皮肤工坊" in tree:
                print("PASS CLI", *args, flush=True)
                return
            time.sleep(.1)
        raise AssertionError(tree[:1500])
    finally:
        process.terminate()
        _, err = process.communicate(timeout=5)
        if b"Traceback" in err:
            raise AssertionError(err.decode())


def gui(out, screenshots):
    app = application()
    assert app.platformName() == "xcb"
    uncaught = []
    def report(typ, value, trace):
        sys.__excepthook__(typ, value, trace)
        uncaught.append(value)
    sys.excepthook = report
    e = Editor()
    e.error = lambda err: uncaught.append(err)
    e.show()
    QTest.qWait(150)
    assert e.canvas.isVisible() and e.canvas.height() > 500

    def screenshot(widget, name):
        if screenshots:
            assert widget.grab().save(str(screenshots / (name + ".png")))

    def press(text, parent=e):
        target = next(w for w in parent.findChildren(QPushButton) if w.isVisible() and w.text() == text)
        QTest.mouseClick(target, LEFT)
        QTest.qWait(30)

    screenshot(e, "editor")
    press("海盐")
    assert e.doc.design["style"]["appearance"] == "light"
    press("↶  撤销")
    assert e.doc.design["style"]["appearance"] == "dark"
    press("↷  重做")
    assert e.doc.design["style"]["appearance"] == "light"
    e.inspector.setCurrentIndex(1)
    app.processEvents()
    fields = e.inspector.page.findChildren(QDoubleSpinBox)
    fields[0].setValue(19)
    assert e.doc.design["style"]["font"]["size"] == 19
    fields[1].setValue(13)
    assert e.doc.design["style"]["options"]["preeditSize"] == 13

    def details():
        dialog = app.activeModalWidget()
        assert isinstance(dialog, DetailsDialog)
        dialog.fields["title"].setText("海盐 · 九宫格")
        dialog.fields["author"].setText("测试作者")
        dialog.fields["version"].setText("1.2.0-beta.1")
        dialog.fields["description"].setText("取样与装饰测试")
        dialog.accept()
    QTimer.singleShot(80, details)
    press("作品信息")
    assert e.doc.design["title"] == "海盐 · 九宫格"
    with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(FIXTURES/"source/lamp.png")], "")):
        press("＋  添加装饰")
    assert len(e.doc.design["layers"]) == 1, uncaught
    draft = out / "只有装饰.novaskin"
    with patch.object(e, "choose_target", return_value=draft):
        press("保存")
    assert package.load(draft)[0] == e.doc
    expect_invalid(lambda: package.make_plugin(e.doc))

    def sample():
        dialog = app.activeModalWidget()
        assert isinstance(dialog, FrameDialog)
        try:
            for side in range(9):
                dialog.mode.setCurrentIndex(side)
                assert dialog.frame, dialog.info.text()
            screenshot(dialog, "slicing")
            view = dialog.view
            start = view.mapFromScene(2.4, 2.4)
            end = view.mapFromScene(6.4, 6.4)
            QTest.mousePress(view.viewport(), LEFT, pos=start)
            QTest.mouseMove(view.viewport(), end)
            QTest.mouseRelease(view.viewport(), LEFT, pos=end)
            assert dialog.frame["slice"] == [2]*4, dialog.frame
            dialog.mode.setCurrentIndex(4)
            QTest.mouseClick(dialog.buttons.button(QDialogButtonBox.StandardButton.Ok), LEFT)
        finally:
            if dialog.isVisible():
                dialog.reject()
    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(FIXTURES/"source/corner.png"), "")):
        QTimer.singleShot(100, sample)
        press("＋  取样建框")
    assert e.doc.design["frame"], uncaught
    assert native.slices(e.doc.design["frame"]) == [8]*4
    e.set_frame("layout", "layered")
    e.set_frame(0, 19)
    e.set_frame("height", 130)
    e.guides.click()
    e.select(0)
    app.processEvents()
    e.set_layer("side", "top")
    e.set_layer("avoid", "top")
    e.set_layer("opacity", .81)
    e.set_layer("scale", 1.2)
    app.processEvents()
    for mode in native.MODES:
        e.set_layer("align", mode)
        app.processEvents()
        assert e.canvas.plan.instances[0]
    e.set_layer("align", "center")
    e.canvas.center()
    QTest.qWait(50)
    box = e.canvas.selection_rect()
    point = box.center().toPoint()
    QTest.mousePress(e.canvas, LEFT, pos=point)
    QTest.mouseMove(e.canvas, point+QPoint(36, 19))
    QTest.mouseRelease(e.canvas, LEFT, pos=point+QPoint(36, 19))
    assert e.doc.design["layers"][0]["x"] > 0
    app.processEvents()
    for tool in ("rotate", "scale"):
        point = e.canvas.handles(e.canvas.selection_rect())[tool].toPoint()
        QTest.mousePress(e.canvas, LEFT, pos=point)
        QTest.mouseMove(e.canvas, point+QPoint(12, 17))
        QTest.mouseRelease(e.canvas, LEFT, pos=point+QPoint(12, 17))
        QTest.qWait(20)
    assert e.doc.design["layers"][0]["angle"] != 0
    assert e.doc.design["layers"][0]["scale"] != 1.2
    press("镜像", e.inspector.page)
    press("复制", e.inspector.page)
    assert len(e.doc.design["layers"]) == 2
    press("隐藏")
    assert e.doc.design["layers"][1]["opacity"] == 0
    press("显示")
    assert e.doc.design["layers"][1]["opacity"] == .81
    e.set_layer("plane", "background")
    assert not e.down.isEnabled()
    e.duplicate()
    e.set_layer("plane", "foreground")
    top = e.doc.design["layers"][2]["id"]
    assert e.neighbor(-1) == 0
    e.move(-1)
    assert e.doc.design["layers"][0]["id"] == top
    assert e.doc.design["layers"][1]["plane"] == "background"
    e.undo()
    e.remove()
    e.select(1)
    e.set_layer("align", "repeat")
    e.set_layer("spacing", 47)
    for scene in range(9):
        e.scenes.setCurrentIndex(scene)
        app.processEvents()
        preview = e.canvas.plan.thumbnail()
        assert native.image(preview).width() <= 768
    e.scenes.setCurrentIndex(1)
    screenshot(e, "layers")
    target = out / "海盐 九宫格.novaplugin"
    with patch.object(e, "choose_target", return_value=target):
        assert e.save(True), uncaught
    assert package.load(target)[0] == e.doc
    bare = package.load(target, restore=False)[0]
    assert bare.design["frame"]["layout"] == "layered"
    assert bare.design["layers"][1]["align"] == "repeat"
    assert bare.design["layers"][1]["spacing"] == 47
    assert bare.design["layers"][0]["angle"] == 0
    assert e.doc.design["layers"][0]["angle"] != 0
    public = out / "发布.novaplugin"
    with patch.object(e, "choose_target", return_value=public):
        press("导出插件…")
    assert package.load(public)[0].plugin_id == e.doc.plugin_id
    assert not package.sidecar(public).exists()
    e.new()
    e.open(target)
    assert e.doc.design["layers"][0]["angle"] != 0
    e.select(0)
    e.set_layer("opacity", .5)
    e.set_layer("opacity", .6)
    e.undo()
    assert e.doc.design["layers"][0]["opacity"] == .81
    e.select(-1)
    press("删除")
    assert not e.doc.design["frame"]
    e.undo()
    assert e.doc.design["frame"]
    e.resize(1024, 660)
    app.processEvents()
    assert e.width() <= 1024, e.minimumSizeHint()
    e.close()
    assert not uncaught, uncaught
    sys.excepthook = sys.__excepthook__
    print("PASS Qt xcb controls, all sampling modes, canvas, history, drafts, plugin and export", flush=True)
    return app, target


def compatibility(out, market, gallery, screenshots):
    if market:
        for p in (market/"dist").glob("studio-*.novaplugin"):
            d = package.load(p)[0]
            images = Images()
            for n in range(9):
                preview = Layout(d, n, images).thumbnail()
            data, plugin_id = package.make_plugin(d, preview)
            (out / (plugin_id+".novaplugin")).write_bytes(data)
            if screenshots:
                e = Editor()
                e.show()
                e.open(p)
                e.select(1)
                QTest.qWait(50)
                e.canvas.center()
                e.grab().save(str(screenshots / (plugin_id+".png")))
                e.close()
    if gallery:
        paths = sorted(gallery.glob("*/examples/*/design.json"))
        assert paths
        for p in paths:
            doc = open_design(p)
            data, key = package.make_plugin(doc, Layout(doc, 1, Images()).thumbnail())
            (out/(key+".novaplugin")).write_bytes(data)
        dialog = Library(None, gallery)
        dialog.show()
        QTest.qWait(100)
        assert dialog.items.count() == len(paths) and dialog.path
        if screenshots:
            dialog.grab().save(str(screenshots / "gallery.png"))
        dialog.close()
        print("PASS community cases", len(paths))
    if market:
        targets = list(out.glob("*.novaplugin"))
        subprocess.run([sys.executable, market / "scripts/novaplugin.py", "check", *targets], check=True)
        print("PASS official validator", len(targets))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", type=Path)
    parser.add_argument("--gallery", type=Path)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--cli", type=Path, default=ROOT / "nova-skin-studio")
    args = parser.parse_args()
    assert os.getenv("QT_QPA_PLATFORM") == "xcb" and os.getenv("QT_IM_MODULE") == "compose"
    out = Path.home() / "test"
    out.mkdir()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    direct(out)
    app, plugin = gui(out, args.screenshots)
    compatibility(out, args.market, args.gallery, args.screenshots)
    launch(args.cli.absolute(), None, "未命名主题")
    launch(args.cli.absolute(), plugin, "海盐 · 九宫格")
