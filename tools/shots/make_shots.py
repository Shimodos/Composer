"""Screenshots of the panel for the README and the website, made inside 3ds Max.

Run through tools/make_shots.ps1 (3dsmaxbatch, nothing is shown). Everything is
painted by the panel itself: its widgets and the overlay that draws the grids.
What is staged:

- the picture under the grids is a finished render (tools/shots/images, see
  CREDITS.md there) where 3ds Max would show the viewport;
- the scene is a camera and a few boxes standing roughly where the furniture
  of that render stands, so the hints are real answers about a stand-in scene;
- the review is a made-up sample: no AI service is called.

Writes docs/shots: panel-dark.png, panel-light.png, panel-uk.png, panel-ru.png
(the panel, at 2x), key-dialog.png, viewport.jpg (grid, marks and pins over the
picture), grids.jpg (every grid on a tile) and demo/ with the slides of the
website carousel and demo.json.
"""
import json
import os
import shutil
import sys
import time
import traceback

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from pymxs import runtime as rt

# The scene is reset: never in a 3ds Max someone is working in.
# maxOps.isInNonInteractiveMode() is true under 3dsmaxbatch (2024 and 2026).
if not rt.maxOps.isInNonInteractiveMode():
    raise RuntimeError("make_shots.py resets the scene: run it with tools/make_shots.ps1, "
                       "not in an open 3ds Max")

ROOT = os.environ["CP_ROOT"]
SRC = os.path.join(ROOT, "src", "composer.py")
PHOTO = os.path.join(ROOT, "tools", "shots", "images", "01.jpg")
OUT = os.path.join(ROOT, "docs", "shots")
WORK = os.path.join(ROOT, "tests", "out", "shots")
SETTINGS = "ComposerShots"
VIEW_W, VIEW_H = 800, 600                   # the "viewport" of the slides
PANEL_W = 320
NOTES = []                                  # what the run found out, for the log

# Boxes where the furniture of the render stands: (name, where its middle
# meets the floor in the frame (u, v), length, width, height in cm).
FURNITURE = [
    ("Plant", (0.83, 0.76), 35.0, 35.0, 95.0),
    ("Armchair", (0.28, 0.63), 75.0, 75.0, 95.0),
    ("Coffee_table", (0.37, 0.67), 60.0, 110.0, 40.0),
    ("Sofa", (0.17, 0.80), 110.0, 230.0, 75.0),
    ("Side_table", (0.19, 0.97), 22.0, 22.0, 26.0),
]

# A sample of what a review looks like. Written by hand for this render.
ANSWER = {
    "summary": "A calm, well lit frame; the right half carries less than the left.",
    "score": 7,
    "strengths": ["The light lines of the ceiling lead to the TV wall",
                  "Clear depth from the sofa to the window"],
    "issues": [
        {"title": "Side table cut by the edge", "severity": "high", "x": 0.18, "y": 0.93,
         "advice": "Raise the camera a little or move the table into the frame"},
        {"title": "Plant between the line and the edge", "severity": "medium", "x": 0.83, "y": 0.62,
         "advice": "Move it to the right third line"},
        {"title": "A lot of ceiling", "severity": "low", "x": 0.42, "y": 0.10,
         "advice": "Tilt the camera down or crop the top"},
    ],
    "crop": "A 16:9 crop would lose part of the ceiling and keep the furniture",
}

# A sample of a review of one topic and one part of the picture (PART below).
PART = (0.52, 0.18, 0.44, 0.62)
ANSWER_PART = {
    "summary": "The TV wall is evenly lit and reads flat; the plant is the only accent.",
    "score": 6,
    "strengths": ["Soft daylight from the left keeps the shadows open"],
    "issues": [
        {"title": "Flat light on the TV wall", "severity": "medium", "x": 0.70, "y": 0.42,
         "advice": "Add a warm accent from the shelf lights, a third of the daylight"},
        {"title": "Plant in shade", "severity": "low", "x": 0.86, "y": 0.60,
         "advice": "Turn the nearest lamp towards it or move it into the daylight"},
    ],
    "crop": "",
}


def pump(ms=0):
    app = QtWidgets.QApplication.instance()
    end = time.time() + ms / 1000.0
    app.processEvents()
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def grab(widget, path, scale=2):
    """The widget as it paints itself, at twice the size for sharp text."""
    pixmap = QtGui.QPixmap(widget.size() * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(QtCore.Qt.transparent)
    widget.render(pixmap, QtCore.QPoint(0, 0))
    pixmap.save(path)


def set_units():
    """Centimetres, shown as centimetres: lengths in the hints read like a scene."""
    for prop, value in (("SystemType", "centimeters"), ("DisplayType", "metric"),
                        ("MetricType", "centimeters")):
        try:
            setattr(rt.units, prop, rt.name(value))
        except Exception as e:
            NOTES.append("units.{}: {}".format(prop, e))


def make_camera(scale):
    """A camera at eye level of a seated person, looking slightly down."""
    eye = rt.Point3(0, -4.5 * scale, 1.3 * scale)
    aim = rt.Point3(0, 0, 1.0 * scale)
    if getattr(rt, "CoronaCam", None) is not None:
        cam = rt.CoronaCam(pos=eye)
        cam.target.pos = aim
    else:
        cam = rt.Targetcamera(pos=eye, target=rt.Targetobject(pos=aim))
    cam.name = "Living_Cam01"
    try:
        cam.fov = 65.5                      # 28 mm
    except Exception as e:
        NOTES.append("camera fov: {}".format(e))
    return cam


def run():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    render = os.path.join(WORK, "Living_Cam01.jpg")
    shutil.copy(PHOTO, render)

    # Nothing of the user's is read or written: own settings, own cache of reviews.
    os.environ["COMPOSER_SETTINGS"] = SETTINGS
    os.environ["COMPOSER_CACHE"] = os.path.join(WORK, "reviews.json")
    settings = QtCore.QSettings("AD Tools", SETTINGS)
    settings.clear()
    settings.setValue("ui_language", "en")

    rt.resetMaxFile(rt.name("noPrompt"))
    set_units()
    rt.renderWidth, rt.renderHeight, rt.renderPixelAspect = 1200, 900, 1.0

    rt.python.ExecuteFile(SRC)
    mod = sys.modules["adtools_composer"]
    panel = mod.composer
    for key in panel._sections:             # the blocks that start folded: shown in full,
        panel.set_section(key, True)        # and remembered for the panel in other languages
    pump(300)

    scale = mod.units_per_metre()
    NOTES.append("units per metre: {}, 12.5 reads as {}".format(scale, mod.format_length(12.5)))
    cam = make_camera(scale)
    rt.viewport.setCamera(cam)
    rt.displaySafeFrames = True
    rt.completeRedraw()
    view = mod.read_view()
    if view is None:
        raise RuntimeError("the camera view could not be read")
    nodes = {}
    for name, (u, v), length, width, height in FURNITURE:
        spot = mod.unproject_to_height(view, u, v, 0.0)
        box = rt.Box(length=length, width=width, height=height,
                     pos=rt.Point3(spot[0], spot[1], 0))
        box.name = name
        nodes[name] = box
    rt.clearSelection()
    rt.clearUndoBuffer()

    def fake(key, image_b64, media_type, context, language, provider="anthropic", model="",
             focus="composition", closeup=None):
        answer = ANSWER_PART if closeup else ANSWER
        return mod.parse_review({"type": "message", "stop_reason": "end_turn",
                                 "content": [{"type": "text", "text": json.dumps(answer)}]})

    mod.request_review = fake

    photo = QtGui.QImage(PHOTO).convertToFormat(QtGui.QImage.Format_ARGB32)
    photo_mirrored = photo.mirrored(True, False)
    size = (VIEW_W + PANEL_W + 48, VIEW_H + 32)
    demo = os.path.join(OUT, "demo")
    shutil.rmtree(demo, ignore_errors=True)
    os.makedirs(demo)
    captions = []

    def overlay_on(painter, frame, mirrored=False):
        painter.save()
        try:
            if mirrored:                    # as the overlay does over a mirrored viewport
                painter.translate(2.0 * frame[0] + frame[2], 0.0)
                painter.scale(-1.0, 1.0)
            panel.overlay.paint(painter, frame)
        finally:
            painter.restore()

    def scroll_to(card):
        """Bring a block of the panel under its title bar; None is the top."""
        bar = panel._scroll.verticalScrollBar()
        top = 0 if card is None else card.mapTo(panel._root, QtCore.QPoint(0, 0)).y()
        bar.setValue(0 if card is None else min(bar.maximum(), max(0, top - 36)))
        pump(60)

    def slide(caption, card=None, mirrored=False):
        for mode in ("dark", "light"):
            panel._theme_mode = mode
            panel.apply_theme()
            pump(200)
            scroll_to(card)
            canvas = QtGui.QImage(size[0] * 2, size[1] * 2, QtGui.QImage.Format_RGB32)
            canvas.fill(QtGui.QColor("#15171b" if mode == "dark" else "#e6e9ee"))
            painter = QtGui.QPainter(canvas)
            try:
                painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
                painter.scale(2, 2)
                painter.drawImage(QtCore.QRect(16, 16, VIEW_W, VIEW_H),
                                  photo_mirrored if mirrored else photo)
                overlay_on(painter, (16.0, 16.0, float(VIEW_W), float(VIEW_H)), mirrored)
                panel.render(painter, QtCore.QPoint(VIEW_W + 32, 16))
            finally:
                painter.end()
            canvas.save(os.path.join(demo, "{}-{:02d}.jpg".format(mode, len(captions))), "JPG", 92)
        captions.append(caption)

    panel.resize(PANEL_W, VIEW_H)
    panel.opacity_slider.setValue(100)
    panel.width_slider.setValue(2)
    pump(200)

    # --- the grids ---
    panel.set_grid("thirds", True)
    slide("Composition grids over the viewport, fitted to the render frame")

    panel.set_grid("thirds", False)
    panel.set_grid("spiral", True)
    panel.rows["spiral"]["flip"].click()
    slide("Nine grids, each in its own colour; the spiral and the triangle flip")

    panel.set_grid("spiral", False)
    panel.set_crop("16:9")
    panel.crop_slider.setValue(85)
    panel.set_grid("crop", True)
    slide("Pick a format and shrink the crop to see how the shot could be cut in")

    panel.set_crop("1:1")
    panel.crop_slider.setValue(90)
    panel.set_crop_shift(-0.9, 0.0)
    slide("Drag the crop about the frame to try another cut")
    panel.set_crop_shift(0.0, 0.0)
    panel.set_crop("16:9")
    panel.crop_slider.setValue(85)

    # --- the mirror: the picture and the grids flipped, as over a live viewport ---
    panel.set_grid("crop", False)
    panel.set_grid("spiral", True)
    slide("The shot as it is, with the golden spiral on it")
    panel.mirror_btn.blockSignals(True)     # the look of the button; nothing is grabbed here
    panel.mirror_btn.setChecked(True)
    slide("Mirror the viewport to see the shot afresh: the grids flip with it", mirrored=True)
    panel.mirror_btn.setChecked(False)
    panel.mirror_btn.blockSignals(False)
    panel.set_grid("spiral", False)

    # --- hints from the scene ---
    panel.set_grid("thirds", True)
    panel.poll()
    NOTES.append("camera: {}".format([h["text"] for h in panel.hints]))
    slide("Camera hints: horizon, verticals, lens and height, with buttons that fix them",
          panel.hints_layout.parentWidget())

    rt.select(nodes["Plant"])
    panel.poll()
    NOTES.append("object: {}".format([h["text"] for h in panel.object_hints]))
    slide("Select decor: how far it is from the nearest line and power point, and a button to move it",
          panel.objects_layout.parentWidget())

    panel.frame_btn.click()
    pump(100)
    NOTES.append("frame: {}".format([h["text"] for h in panel.frame_hints]))
    slide("Check the whole frame: what its edges cut and how it weighs left against right",
          panel.objects_layout.parentWidget())

    # --- the review: the answer is the sample above, nothing is sent ---
    panel.set_key("sk-ant-sample", "anthropic", "")
    panel.set_review_language("English")
    panel.set_render(render)
    panel.review_btn.click()
    end = time.time() + 5.0
    while panel.review is None and time.time() < end:
        pump(50)
    if panel.review is None:
        raise RuntimeError("the review did not arrive: " + panel.status_label.text())
    rt.clearSelection()
    panel.poll()
    slide("After the render: an AI review of the picture, its issues as pins over the viewport",
          panel.review_layout.parentWidget())

    # --- one topic, one part of the picture, the user's own wishes ---
    panel.focus_combo.setCurrentIndex(mod.FOCUS_KEYS.index("lighting"))
    panel.set_region(PART)
    panel.note_edit.setPlainText("Look at the light on the TV wall. Leave the ceiling alone.")
    panel._sync_review()
    panel.review_btn.click()
    end = time.time() + 5.0
    while panel.review is None and time.time() < end:
        pump(50)
    if panel.review is None:
        raise RuntimeError("the review of a part did not arrive: " + panel.status_label.text())
    panel.select_issue(1)
    slide("Review one topic and one part of the picture, in your own words",
          panel.review_tools)
    panel.select_issue(1)
    panel.note_edit.setPlainText("")
    panel.set_region(None)
    panel.focus_combo.setCurrentIndex(0)
    panel._sync_review()

    with open(os.path.join(demo, "demo.json"), "w", encoding="utf-8") as f:
        json.dump({"width": size[0], "height": size[1], "themes": dict(
            (mode, [{"image": "{}-{:02d}.jpg".format(mode, i), "caption": caption}
                    for i, caption in enumerate(captions)])
            for mode in ("dark", "light"))}, f, indent=2)

    # --- grid, marks and pins over the picture, as on the viewport ---
    rt.select(nodes["Plant"])
    panel.poll()
    picture = QtGui.QImage(photo)
    painter = QtGui.QPainter(picture)
    try:
        overlay_on(painter, (0.0, 0.0, float(picture.width()), float(picture.height())))
    finally:
        painter.end()
    picture.save(os.path.join(OUT, "viewport.jpg"), "JPG", 92)

    # --- every grid on a tile of its own ---
    overlay = panel.overlay
    kept = (overlay.items, overlay.marks, overlay.pins, overlay.crop_scale)
    overlay.marks, overlay.pins, overlay.crop_scale = [], [], 0.85
    tile_w, tile_h, gap, cols = 400, 300, 10, 3
    rows = (len(mod.GRIDS) + cols - 1) // cols
    sheet = QtGui.QImage((cols * (tile_w + gap) + gap) * 2, (rows * (tile_h + gap) + gap) * 2,
                         QtGui.QImage.Format_RGB32)
    sheet.fill(QtGui.QColor("#15171b"))
    painter = QtGui.QPainter(sheet)
    try:
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        painter.scale(2, 2)
        for i, grid in enumerate(mod.GRIDS):
            left = gap + (i % cols) * (tile_w + gap)
            top = gap + (i // cols) * (tile_h + gap)
            painter.setOpacity(1.0)
            painter.drawImage(QtCore.QRect(left, top, tile_w, tile_h), photo)
            painter.fillRect(QtCore.QRect(left, top, tile_w, tile_h), QtGui.QColor(0, 0, 0, 70))
            overlay.items = [(grid[0], grid[2], 0)]
            overlay_on(painter, (float(left), float(top), float(tile_w), float(tile_h)))
    finally:
        painter.end()
    sheet.save(os.path.join(OUT, "grids.jpg"), "JPG", 90)
    overlay.items, overlay.marks, overlay.pins, overlay.crop_scale = kept

    # --- the panel alone, all of it, in both themes and the other languages ---
    def whole_panel(name, mode="dark"):
        current = mod.composer
        current._theme_mode = mode
        current.apply_theme()
        current.resize(PANEL_W, 600)
        pump(150)
        current.resize(PANEL_W, current.height() + current._scroll.verticalScrollBar().maximum())
        pump(200)
        grab(current, os.path.join(OUT, name))

    whole_panel("panel-dark.png", "dark")
    whole_panel("panel-light.png", "light")
    for code in ("uk", "ru"):
        mod.composer.set_ui_language(code)  # the panel is opened anew in that language
        pump(500)
        rt.select(nodes["Plant"])
        mod.composer.poll()
        mod.composer.frame_btn.click()
        whole_panel("panel-{}.png".format(code))
    mod.composer.set_ui_language("en")
    pump(500)
    panel = mod.composer
    panel._theme_mode = "dark"
    panel.apply_theme()

    dialog = mod.KeyDialog(panel, "anthropic", "", "")
    dialog.key_edit.setText("sk-ant-sample")
    dialog.adjustSize()
    pump(100)
    grab(dialog, os.path.join(OUT, "key-dialog.png"))
    dialog.deleteLater()

    panel.all_off()
    panel.close()
    pump(200)
    QtCore.QSettings("AD Tools", SETTINGS).clear()


log = os.path.join(ROOT, "tests", "out", "make_shots.log")
try:
    run()
    result = "ok"
except Exception:
    result = traceback.format_exc()
with open(log, "w", encoding="utf-8") as f:
    f.write("\n".join(NOTES + [result]))
