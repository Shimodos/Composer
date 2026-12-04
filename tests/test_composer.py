"""Headless checks for composer.py.

Run inside 3ds Max through tests/run_tests.ps1 (3dsmaxbatch). Checks the grid
geometry, opens the panel and switches grids, writing a report to
%CP_OUT%\\report_<max year>.txt and pictures of the panel and of every grid
next to it.
"""
import math
import os
import sys
import time
import traceback

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from pymxs import runtime as rt

# The checks change render settings: never in a 3ds Max someone is working in.
# maxOps.isInNonInteractiveMode() is true under 3dsmaxbatch (2024 and 2026).
if not rt.maxOps.isInNonInteractiveMode():
    raise RuntimeError("test_composer.py changes the scene: run it with tests/run_tests.ps1, "
                       "not in an open 3ds Max")

SRC = os.environ["CP_SRC"]
OUT = os.environ["CP_OUT"]
YEAR = int(list(rt.maxVersion())[7])
REPORT = os.path.join(OUT, "report_{}.txt".format(YEAR))

failed = []
report = open(REPORT, "w", encoding="utf-8")


def log(*args):
    # Flushed line by line: if Max itself dies, the report shows how far we got.
    report.write(" ".join(str(a) for a in args) + "\n")
    report.flush()
    os.fsync(report.fileno())


def check(name, condition, detail=""):
    if condition:
        log("ok    ", name)
    else:
        failed.append(name)
        log("FAIL  ", name, detail)


def pump(ms=0):
    """Let Qt timers and queued events run."""
    app = QtWidgets.QApplication.instance()
    end = time.time() + ms / 1000.0
    app.processEvents()
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def near(a, b, eps=1e-6):
    return abs(a - b) <= eps


def open_panel(unfold=True):
    """Open the panel anew. Its blocks that start folded are unfolded for the
    checks, which look at what is in them."""
    rt.python.ExecuteFile(SRC)
    mod = sys.modules.get("adtools_composer")
    panel = getattr(mod, "composer", None)
    if unfold and panel is not None:
        for key in panel._sections:
            panel.set_section(key, True)
    return mod, panel


def button_checks(mod, panel):
    """Every button of the panel takes a click anywhere on it, its padding
    included (Qt 5.15 drops those clicks on a styled QPushButton)."""
    # By name: the panel may come from a later load of the module than `mod`.
    plain = [b for b in panel.findChildren(QtWidgets.QPushButton) if type(b).__name__ != "Button"]
    check("buttons: all of the panel's are the kind that take a click anywhere",
          not plain, [b.text() or b.objectName() for b in plain])
    button = panel.flip_buttons["y"]
    w, h = button.width(), button.height()
    edges = [(1, 1), (w - 2, h // 2), (w // 2, h - 2), (2, h // 2)]
    check("buttons: a click near the edge counts",
          all(button.hitButton(QtCore.QPoint(x, y)) for x, y in edges)
          and not button.hitButton(QtCore.QPoint(w + 2, h // 2)), (w, h))


def section_checks(mod, panel):
    """The blocks under the hints start folded and unfold at a click."""
    review_body = panel.review_card.parentWidget()
    frame_card = panel.frame_layout.parentWidget()
    check("sections: the frame check and the render review start folded",
          sorted(panel._sections) == ["frame", "review"]
          and not panel.section_open("frame") and not panel.section_open("review")
          and frame_card.isHidden() and panel.frame_btn.isHidden() and review_body.isHidden()
          and panel.key_btn.parentWidget().isHidden())
    folded = panel._root.sizeHint().height()
    panel.resize(320, folded + 40)
    pump(200)
    pixmap = QtGui.QPixmap(panel.size())
    panel.render(pixmap, QtCore.QPoint(0, 0))
    pixmap.save(os.path.join(OUT, "panel_{}_folded.png".format(YEAR)))
    button = panel._sections["review"][0]
    check("sections: the heading is a button with an arrow",
          button.text() == "Render review" and not button.icon().isNull())
    button.click()
    check("sections: a click unfolds the block and it is remembered",
          panel.section_open("review") and not review_body.isHidden()
          and not panel.key_btn.parentWidget().isHidden()
          and mod.load_text("section_review") == "open" and frame_card.isHidden())
    button.click()
    check("sections: another click folds it again",
          not panel.section_open("review") and review_body.isHidden()
          and mod.load_text("section_review") == "")
    for key in panel._sections:
        panel.set_section(key, True)
    check("sections: folded, the panel is shorter",
          not frame_card.isHidden() and panel._root.sizeHint().height() > folded + 100,
          (folded, panel._root.sizeHint().height()))
    mod2, again = open_panel(unfold=False)
    check("sections: a block left open is open in the next session",
          again.section_open("frame") and again.section_open("review"))
    return again


def perpendicular(line_a, line_b, aspect):
    """True when two lines in frame units are at a right angle on a frame of
    the given aspect."""
    ax = (line_a[1][0] - line_a[0][0]) * aspect
    ay = line_a[1][1] - line_a[0][1]
    bx = (line_b[1][0] - line_b[0][0]) * aspect
    by = line_b[1][1] - line_b[0][1]
    return abs(ax * bx + ay * by) < 1e-6


def geometry_checks(mod):
    g = mod.grid_shapes
    thirds = g("thirds", 16.0 / 9.0)
    check("thirds: four lines", len(thirds) == 4, len(thirds))
    check("thirds: at 1/3 and 2/3",
          near(thirds[0][0][0][0], 1.0 / 3.0) and near(thirds[1][0][0][0], 2.0 / 3.0)
          and near(thirds[2][0][0][1], 1.0 / 3.0) and near(thirds[3][0][0][1], 2.0 / 3.0))
    phi = g("phi", 1.5)
    check("golden ratio: at 0.382 and 0.618",
          near(phi[0][0][0][0], 0.381966, 1e-5) and near(phi[1][0][0][0], 0.618034, 1e-5))
    check("custom: 2 x 3 divisions give five lines", len(g("custom", 1.5, divs=(2, 3))) == 5)
    check("custom: no divisions give none", g("custom", 1.5, divs=(0, 0)) == [])
    check("cross: through the middle", g("cross", 1.5)[0][0] == [(0.5, 0.0), (0.5, 1.0)])

    check("crop 1:1 in 16:9 is 0.5625 wide",
          near(mod.inscribed(16.0 / 9.0, 1.0)[2], 0.5625) and near(mod.inscribed(16.0 / 9.0, 1.0)[3], 1.0))
    check("crop 16:9 in a square is 0.5625 high", near(mod.inscribed(1.0, 16.0 / 9.0)[3], 0.5625))

    for aspect in (16.0 / 9.0, 1.0, 9.0 / 16.0):
        tag = "aspect {:.2f}".format(aspect)
        for variant in (0, 1):
            tri = [s[0] for s in g("triangle", aspect, variant)]
            check("triangle {} v{}: perpendiculars".format(tag, variant),
                  len(tri) == 3 and perpendicular(tri[0], tri[1], aspect)
                  and perpendicular(tri[0], tri[2], aspect))
        dyn = g("dynamic", aspect)
        check("dynamic {}: two diagonals, four reciprocals".format(tag),
              len(dyn) == 6 and [s[2] for s in dyn] == [False, False, True, True, True, True])
        # Reciprocals from the top left and the bottom right corner cross the
        # diagonal that runs from the bottom left to the top right; the other two the other one.
        check("dynamic {}: reciprocals at a right angle".format(tag),
              perpendicular(dyn[0][0], dyn[2][0], aspect) and perpendicular(dyn[1][0], dyn[3][0], aspect)
              and perpendicular(dyn[1][0], dyn[4][0], aspect) and perpendicular(dyn[0][0], dyn[5][0], aspect))
        inside = all(-1e-6 <= x <= 1 + 1e-6 and -1e-6 <= y <= 1 + 1e-6
                     for s in dyn for x, y in s[0])
        check("dynamic {}: inside the frame".format(tag), inside)
        for variant in range(4):
            shapes = g("spiral", aspect, variant)
            curve = shapes[-1][0]
            points = [p for s in shapes for p in s[0]]
            check("spiral {} v{}: inside the frame".format(tag, variant),
                  all(-1e-6 <= x <= 1 + 1e-6 and -1e-6 <= y <= 1 + 1e-6 for x, y in points))
            steps = [math.hypot((curve[i + 1][0] - curve[i][0]) * aspect,
                                curve[i + 1][1] - curve[i][1]) for i in range(len(curve) - 1)]
            check("spiral {} v{}: one unbroken curve".format(tag, variant),
                  len(curve) > 60 and max(steps) < 0.15, max(steps))
            # Not stretched: the first square is a square on the frame.
            square = shapes[0][0]
            side_a = math.hypot((square[1][0] - square[0][0]) * aspect, square[1][1] - square[0][1])
            side_b = math.hypot((square[2][0] - square[1][0]) * aspect, square[2][1] - square[1][1])
            check("spiral {} v{}: squares stay square".format(tag, variant),
                  near(side_a, side_b, 1e-6), (side_a, side_b))


def hint(panel, key):
    for item in panel.hints:
        if item["key"] == key:
            return item
    return None


def flip_checks(mod, panel):
    """A camera moved to the other side of an axis, looking at the same
    point at the same angle."""
    def cross(a, b):
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    def same(a, b, eps=1e-3):
        return all(abs(x - y) <= eps for x, y in zip(a, b))

    # --- the maths ---
    check("flip: a point across X, across Y, half way round Z",
          mod.flip_point((5, 3, 2), (1, 1, 0), "x") == (5, -1, 2)
          and mod.flip_point((5, 3, 2), (1, 1, 0), "y") == (-3, 3, 2)
          and mod.flip_point((5, 3, 2), (1, 1, 0), "z") == (-3, -1, 2))
    s = math.sqrt(0.5)
    rows = ((s, s, 0.0), (0.0, 0.0, 1.0), (s, -s, 0.0), (300.0, -300.0, 100.0))
    for axis in mod.FLIP_AXES:
        right, up, back, pos = mod.flip_rows(rows, (0.0, 0.0, 50.0), axis)
        check("flip {}: still a camera, not a mirrored one (right x up = back)".format(axis),
              same(cross(right, up), back) and same(up, mod.flip_vector(rows[1], axis))
              and same(back, mod.flip_vector(rows[2], axis)), (right, up, back))
    # A camera aimed at the pivot still aims at it from the other side.
    _r, _u, back, pos = mod.flip_rows(rows, (0.0, 0.0, 50.0), "y")
    check("flip: from (300, -300) to (-300, -300), still looking at the pivot",
          same(pos, (-300.0, -300.0, 100.0)) and same(back, (-s, -s, 0.0)), (pos, back))

    # --- every kind of camera in a scene ---
    box = rt.Box(pos=rt.Point3(40, 20, 0), length=50, width=50, height=50)
    box.name = "Flip_pivot"
    makers = [("Targetcamera", lambda: rt.Targetcamera(target=rt.Targetobject())),
              ("Freecamera", lambda: rt.Freecamera())]
    for name in ("CoronaCam", "Physical"):
        if getattr(rt, name, None) is not None:
            makers.append((name, getattr(rt, name)))
    made = []
    for name, make in makers:
        cam = make()
        made.append(cam)
        eye, aim = (340.0, -280.0, 160.0), (40.0, 20.0, 60.0)
        if getattr(cam, "target", None) is not None:
            cam.pos = rt.Point3(*eye)
            cam.target.pos = rt.Point3(*aim)
            cam.controller.roll_angle = 12.0
        else:
            d = mod._unit(tuple(a - e for a, e in zip(aim, eye)))
            axes = mod.level_axes(d)
            r, u = axes
            tilt = math.radians(12.0)       # a roll of 12 degrees
            r2 = tuple(math.cos(tilt) * a + math.sin(tilt) * b for a, b in zip(r, u))
            u2 = cross(tuple(-v for v in d), r2)       # right x up = back
            cam.transform = rt.Matrix3(rt.Point3(*r2), rt.Point3(*u2),
                                       rt.Point3(*(-v for v in d)), rt.Point3(*eye))
        shift_props = [p for p in mod.lens_props(cam) if "tilt" not in p.lower()]
        for prop in shift_props:
            rt.setProperty(cam, prop, 0.25)
        right, direction, pos = mod.camera_axes(cam)
        pitch, roll = mod.camera_angles(right, direction)
        rt.clearUndoBuffer()
        mod.flip_camera(cam, "y", (40.0, 20.0, 0.0))
        right2, direction2, pos2 = mod.camera_axes(cam)
        pitch2, roll2 = mod.camera_angles(right2, direction2)
        tm = cam.transform
        upright = same(cross(mod._vec(tm.row1), mod._vec(tm.row2)), mod._vec(tm.row3), 1e-2)
        shifts = [rt.getProperty(cam, p) for p in shift_props]
        check("flip {}: on the other side of Y through the object, same height".format(name),
              same(pos2, (2 * 40.0 - 340.0, -280.0, 160.0)), pos2)
        check("flip {}: looks the mirrored way, same tilt, roll the other way, not mirrored".format(name),
              same(direction2, mod.flip_vector(direction, "y"), 1e-3)
              and abs(pitch2 - pitch) < 0.01 and abs(roll2 + roll) < 0.05 and upright,
              (pitch, roll, pitch2, roll2, upright))
        check("flip {}: the sideways shift of the lens turns the other way".format(name),
              all(abs(v + 0.25) < 1e-4 for v in shifts), shifts)
        rt.execute("max undo")
        check("flip {}: one undo takes it back".format(name),
              same(mod.camera_axes(cam)[2], eye), mod.camera_axes(cam)[2])
        mod.flip_camera(cam, "z", (40.0, 20.0, 0.0))
        _r3, direction3, pos3 = mod.camera_axes(cam)
        check("flip {}: half way round Z: across the object, looking back at it".format(name),
              same(pos3, (80.0 - 340.0, 40.0 + 280.0, 160.0))
              and same(direction3, (-direction[0], -direction[1], direction[2]), 1e-3)
              and abs(mod.camera_angles(*mod.camera_axes(cam)[:2])[1] - roll) < 0.05, pos3)

    # --- the panel ---
    cam = made[0]
    check("flip: three buttons and where the axis goes",
          sorted(panel.flip_buttons) == ["x", "y", "z"]
          and [panel.flip_pivot_combo.itemData(i) for i in range(2)] == ["camera", "object"])
    rt.select(cam)
    panel.flip_pivot_combo.setCurrentIndex(0)
    for node in made:                       # every kind: its pivot is the point it looks at
        aim = mod.camera_aim_point(node)
        eye = mod.camera_axes(node)[2]
        rt.select(node)
        panel.flip_buttons["x"].click()
        name = str(rt.classOf(node))
        check("flip {}: around the camera's pivot the camera goes round, its aim stays".format(name),
              aim is not None and same(mod.camera_aim_point(node), aim, 1e-2)
              and same(mod.camera_axes(node)[2], mod.flip_point(eye, aim, "x"), 1e-2)
              and panel.status_label.text().endswith("flipped across X. Ctrl+Z takes it back"),
              (aim, mod.camera_aim_point(node), eye, mod.camera_axes(node)[2], panel.status_label.text()))
    rt.select(cam)
    before = mod.camera_axes(cam)[2]
    panel.flip_pivot_combo.setCurrentIndex(1)
    panel.flip_buttons["y"].click()
    check("flip: around an object, with none selected, it says so",
          panel.status_label.text() == "Select the object to flip the camera around",
          panel.status_label.text())
    rt.select(rt.Array(cam, box))
    panel.flip_buttons["y"].click()
    check("flip: around the selected object", same(mod.camera_axes(cam)[2], (80.0 - before[0], before[1], before[2])),
          mod.camera_axes(cam)[2])
    check("flip: the choice is remembered", mod.load_text("flip_pivot") == "object")
    panel.flip_pivot_combo.setCurrentIndex(0)
    rt.clearSelection()
    for node in made:                       # a target goes with its camera
        if rt.isValidNode(node):
            rt.delete(node)
    rt.delete(box)
    rt.clearUndoBuffer()
    panel.poll()


def camera_checks(mod, panel):
    sin, cos, rad = math.sin, math.cos, math.radians
    # --- the maths ---
    check("angles: level camera", mod.camera_angles((1, 0, 0), (0, 1, 0)) == (0.0, 0.0))
    pitch, roll = mod.camera_angles((1, 0, 0), (0, cos(rad(10)), -sin(rad(10))))
    check("angles: looking 10 down", near(pitch, -10.0, 1e-6) and near(roll, 0.0, 1e-6), (pitch, roll))
    pitch, roll = mod.camera_angles((cos(rad(5)), 0, sin(rad(5))), (0, 1, 0))
    check("angles: rolled 5", near(pitch, 0.0, 1e-6) and near(roll, 5.0, 1e-6), (pitch, roll))
    check("angles: straight down has no roll", mod.camera_angles((1, 0, 0), (0, 0, -1)) == (-90.0, 0.0))
    check("focal length of a 54.43 fov is 35 mm", near(mod.focal_length(54.4322), 35.0, 0.01))

    base = {"name": "c", "pitch": 0.0, "roll": 0.0, "fov": 45.0, "can_correct": True,
            "corrected": False, "height_m": 1.2}
    levels = lambda **kw: dict((h["key"], h) for h in mod.camera_hints(dict(base, **kw)))
    good = levels()
    check("hints: a level camera is all fine",
          [good[k]["level"] for k in ("roll", "verticals", "lens", "height")] == ["ok", "ok", "ok", "info"]
          and not any(h["fixes"] for h in good.values()))
    check("hints: roll offers to level",
          levels(roll=1.2)["roll"]["level"] == "warn"
          and levels(roll=1.2)["roll"]["fixes"] == [("Level", "level_roll")]
          and "left" in levels(roll=1.2)["roll"]["text"] and "right" in levels(roll=-1.2)["roll"]["text"])
    tilted = levels(pitch=-4.0)["verticals"]
    check("hints: small pitch offers both fixes",
          tilted["level"] == "warn" and [f[1] for f in tilted["fixes"]] == ["auto_tilt", "level_pitch"]
          and "down" in tilted["text"])
    check("hints: no in-camera correction for a camera without it",
          [f[1] for f in levels(pitch=3.0, can_correct=False)["verticals"]["fixes"]] == ["level_pitch"])
    check("hints: corrected verticals are fine", levels(pitch=-4.0, corrected=True)["verticals"]["level"] == "ok")
    steep = levels(pitch=-40.0)["verticals"]
    check("hints: a steep angle is left alone", steep["level"] == "info" and steep["fixes"] == [])
    check("hints: very wide lens warns", levels(fov=100.0)["lens"]["level"] == "warn")
    check("hints: no height without units", "height" not in levels(height_m=None))

    # --- a camera with a target ---
    check("no camera in the view: no hints", panel.hints == [] and panel.camera_label.text() == "")
    scale = mod.units_per_metre()
    check("units per metre known", scale is not None and scale > 0, scale)
    cam = rt.Targetcamera(pos=rt.Point3(0, -300, 120),
                          target=rt.Targetobject(pos=rt.Point3(0, 0, 100)))
    rt.viewport.setCamera(cam)
    # Creating the camera from Python is itself on the undo stack here, and
    # one undo would take it away together with the fix (probed in 2024).
    rt.clearUndoBuffer()
    panel.poll_camera()
    info = mod.read_camera(cam)
    check("target camera: pitch read from the scene",
          near(info["pitch"], -math.degrees(math.atan(20.0 / 300.0)), 1e-3) and near(info["roll"], 0.0, 1e-3),
          info)
    check("target camera: height in metres", near(info["height_m"], 120.0 / scale, 1e-4), info["height_m"])
    check("panel names the camera", panel.camera_label.text() == str(cam.name))
    check("panel warns about the verticals",
          hint(panel, "verticals")["level"] == "warn" and list(panel.hint_buttons) == ["level_pitch"],
          (panel.hints, list(panel.hint_buttons)))
    panel.hint_buttons["level_pitch"].click()
    check("level camera: target comes to the camera's height",
          near(float(cam.target.pos.z), 120.0, 1e-3) and hint(panel, "verticals")["level"] == "ok",
          float(cam.target.pos.z))
    rt.execute("max undo")
    panel.poll_camera()
    check("level camera: one undo takes it back",
          near(float(cam.target.pos.z), 100.0, 1e-3) and hint(panel, "verticals")["level"] == "warn",
          float(cam.target.pos.z))

    cam.controller.Roll_Angle = 7.0
    panel.poll_camera()
    check("target camera: roll read from the scene", near(abs(mod.read_camera(cam)["roll"]), 7.0, 1e-3),
          mod.read_camera(cam))
    check("panel warns about the horizon", hint(panel, "roll")["level"] == "warn")
    panel.hint_buttons["level_roll"].click()
    check("level: the roll of the look-at is cleared",
          near(float(cam.controller.Roll_Angle), 0.0) and hint(panel, "roll")["level"] == "ok")

    # --- a free camera ---
    d = (0.0, cos(rad(10)), -sin(rad(10)))
    r0, u0 = mod.level_axes(d)
    a = rad(6)
    right = tuple(cos(a) * r0[i] + sin(a) * u0[i] for i in range(3))
    up = tuple(-sin(a) * r0[i] + cos(a) * u0[i] for i in range(3))
    free = rt.Freecamera()
    free.transform = rt.Matrix3(rt.Point3(*right), rt.Point3(*up),
                                rt.Point3(-d[0], -d[1], -d[2]), rt.Point3(50, -200, 140))
    rt.viewport.setCamera(free)
    panel.poll_camera()
    info = mod.read_camera(free)
    check("free camera: pitch and roll read", near(info["pitch"], -10.0, 1e-3) and near(info["roll"], 6.0, 1e-3), info)
    panel.hint_buttons["level_roll"].click()
    info = mod.read_camera(free)
    pos = free.transform.row4
    check("free camera: levelled where it stands, still looking the same way",
          near(info["roll"], 0.0, 1e-3) and near(info["pitch"], -10.0, 1e-3)
          and near(float(pos.x), 50.0, 1e-3) and near(float(pos.y), -200.0, 1e-3)
          and near(float(pos.z), 140.0, 1e-3), info)
    panel.hint_buttons["level_pitch"].click()
    info = mod.read_camera(free)
    check("free camera: level camera looks at the horizon",
          near(info["pitch"], 0.0, 1e-3) and near(info["roll"], 0.0, 1e-3), info)

    # --- Corona camera (when Corona is installed) ---
    if getattr(rt, "CoronaCam", None) is not None:
        corona = rt.CoronaCam(pos=rt.Point3(200, -300, 120))
        corona.target.pos = rt.Point3(200, 0, 100)
        rt.viewport.setCamera(corona)
        panel.poll_camera()
        check("corona: both fixes offered",
              list(panel.hint_buttons) == ["auto_tilt", "level_pitch"], list(panel.hint_buttons))
        panel.hint_buttons["auto_tilt"].click()
        check("corona: verticals corrected in the camera",
              bool(corona.autoVerticalTilt) and hint(panel, "verticals")["level"] == "ok"
              and near(float(corona.target.pos.z), 100.0, 1e-3), panel.hints)
    else:
        log("note   Corona is not installed here: its camera is not checked")

    # Left for the pictures: a camera with something to say about.
    cam.controller.Roll_Angle = 2.0
    rt.viewport.setCamera(cam)
    panel.poll_camera()


def cube(x, y, z, size=20.0):
    half = size / 2.0
    return [(x + dx, y + dy, z + dz) for dx in (-half, half) for dy in (-half, half)
            for dz in (0.0, size)]


def centre_of(mod, view, node):
    return mod.box_centre(mod.frame_box(view, mod.world_corners(node)))


def object_checks(mod, panel):
    # --- the maths: a level camera at (0, -400, 150) looking along +Y ---
    view = {"rows": ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (0.0, -150.0, -400.0)),
            "tan": math.tan(math.radians(45.0) / 2.0), "aspect": 16.0 / 9.0}
    seen = mod.project(view, (0.0, 0.0, 150.0))
    check("project: straight ahead is the middle of the frame",
          near(seen[0], 0.5) and near(seen[1], 0.5) and near(seen[2], 400.0), seen)
    check("project: behind the camera is nothing", mod.project(view, (0.0, -500.0, 0.0)) is None)
    right_edge = mod.project(view, (400.0 * view["tan"], 0.0, 150.0))
    check("project: the field of view is the width of the frame", near(right_edge[0], 1.0), right_edge)
    back = mod.unproject_to_height(view, 0.3, 0.8, 0.0)
    again = mod.project(view, back)
    check("unproject: back on the floor where it is seen",
          near(back[2], 0.0) and near(again[0], 0.3, 1e-9) and near(again[1], 0.8, 1e-9), (back, again))
    check("unproject: the floor is never seen above the horizon",
          mod.unproject_to_height(view, 0.5, 0.2, 0.0) is None)
    right, forward = mod.floor_axes(view)
    check("floor axes", right == (1.0, 0.0, 0.0) and forward == (0.0, 1.0, 0.0), (right, forward))

    corners = cube(60.0, 0.0, 0.0)
    anchor = (60.0, 0.0, 10.0)
    start = mod.box_centre(mod.frame_box(view, corners))
    move = mod.solve_move(view, corners, anchor, (2.0 / 3.0, start[1]), sideways=right)
    moved = [(c[0] + move[0], c[1] + move[1], c[2]) for c in corners]
    check("solve: sideways to a line",
          near(mod.box_centre(mod.frame_box(view, moved))[0], 2.0 / 3.0, 1e-5) and near(move[1], 0.0)
          and move[2] == 0.0, move)
    move = mod.solve_move(view, corners, anchor, (1.0 / 3.0, 2.0 / 3.0))
    moved = [(c[0] + move[0], c[1] + move[1], c[2]) for c in corners]
    there = mod.box_centre(mod.frame_box(view, moved))
    check("solve: along the floor to a point",
          near(there[0], 1.0 / 3.0, 1e-5) and near(there[1], 2.0 / 3.0, 1e-5), (move, there))
    check("solve: a point in the sky cannot be reached",
          mod.solve_move(view, corners, anchor, (0.5, 0.1)) is None)

    lines, points = mod.grid_targets("thirds", 16.0 / 9.0)
    check("targets: thirds have two lines and four points", len(lines) == 2 and len(points) == 4)
    check("targets: dynamic symmetry has five points", len(mod.grid_targets("dynamic", 1.5)[1]) == 5)
    eye = mod.grid_targets("spiral", 16.0 / 9.0, 2)[1][0]
    check("targets: the eye of the spiral is in the frame", 0.0 < eye[0] < 1.0 and 0.0 < eye[1] < 1.0, eye)
    check("targets: a crop has none", mod.grid_targets("crop", 1.5) == ([], []))
    check("targets: custom 2 x 1", mod.grid_targets("custom", 1.5, divs=(2, 1))
          == ([1.0 / 3.0, 2.0 / 3.0], [(1.0 / 3.0, 0.5), (2.0 / 3.0, 0.5)]))
    fmt = lambda value: "{:.0f}".format(value)
    check("words: right", mod.describe_move(view, (10.0, 0.0, 0.0), fmt) == "10 right")
    check("words: left and further",
          mod.describe_move(view, (-10.0, 20.0, 0.0), fmt) == "10 left, 20 further")
    place = mod.placement(view, corners, anchor, lines, points)
    text = mod.object_hint(0, "Vase", view, place, fmt)
    check("hint: offers the line and the point",
          text["level"] == "warn" and [f[1] for f in text["fixes"]] == [("move", 0, "line"), ("move", 0, "point")]
          and text["text"].startswith("Vase: to the nearest line: ") and "to the power point" in text["text"],
          text)

    # --- the viewport: our projection against where 3ds Max draws the point ---
    rt.clearSelection()
    panel.all_off()
    cam = rt.Targetcamera(pos=rt.Point3(0, -400, 160),
                          target=rt.Targetobject(pos=rt.Point3(0, 0, 100)))
    cameras = [("target camera", cam)]
    if getattr(rt, "CoronaCam", None) is not None:
        corona = rt.CoronaCam(pos=rt.Point3(0, -400, 160))
        corona.target.pos = rt.Point3(0, 0, 100)
        corona.autoVerticalTilt = True
        corona.verticalShift = 0.2
        cameras.append(("corona with tilt and shift", corona))
    for size in ((1920, 1080), (1000, 2000)):
        rt.renderWidth, rt.renderHeight = size
        for name, node in cameras:
            rt.viewport.setCamera(node)
            rt.displaySafeFrames = True
            rt.completeRedraw()
            scene_view = mod.read_view()
            left, top, w, h = mod.fit_frame(int(rt.gw.getWinSizeX()), int(rt.gw.getWinSizeY()))
            rt.gw.setTransform(rt.Matrix3(1))
            worst = 0.0
            for p in ((0, 0, 0), (100, 0, 0), (-100, 50, 0), (0, 0, 150), (80, 100, 60)):
                drawn = rt.gw.wTransPoint(rt.Point3(*p))
                ours = mod.project(scene_view, p)
                worst = max(worst, abs(left + ours[0] * w - float(drawn.x)),
                            abs(top + ours[1] * h - float(drawn.y)))
            # gw answers in whole pixels, about one to the left and above.
            check("projection matches the viewport: {} at {}x{}".format(name, size[0], size[1]),
                  worst < 2.5, worst)
    rt.renderWidth, rt.renderHeight = 1920, 1080
    rt.viewport.setCamera(cam)
    rt.completeRedraw()
    check("lengths come in the display units", len(mod.format_length(12.5)) > 0, mod.format_length(12.5))

    # --- the panel ---
    panel.poll()
    check("no grid: asks for one",
          panel.object_hints == [] and panel._objects_note.startswith("Turn a grid on"), panel._objects_note)
    panel.set_grid("crop", True)
    check("a grid without lines says so", panel._objects_note.startswith("This grid has no lines"))
    panel.set_grid("crop", False)
    panel.set_grid("thirds", True)
    check("nothing selected: asks to select", panel._objects_note.startswith("Select an object"))
    rt.select(cam)
    panel.poll()
    check("a camera is not a thing to place", panel._objects_note.startswith("Select an object"))

    box = rt.Box(length=20, width=20, height=40, pos=rt.Point3(60, 0, 0))
    box.name = "Vase"
    rt.select(box)
    rt.clearUndoBuffer()
    panel.poll()
    scene_view = mod.read_view()
    check("selected object gets a hint with both moves",
          len(panel.object_hints) == 1 and panel.object_hints[0]["level"] == "warn"
          and sorted(panel.object_buttons) == [("move", 0, "line"), ("move", 0, "point")]
          and panel.object_hints[0]["text"].startswith("Vase: to the nearest line: "),
          panel.object_hints)
    check("two marks on the viewport", len(panel.overlay.marks) == 2, panel.overlay.marks)

    image = QtGui.QImage(800, 450, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#3c4048"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    image.save(os.path.join(OUT, "marks_{}.png".format(YEAR)))

    panel.object_buttons[("move", 0, "line")].click()
    u = centre_of(mod, scene_view, box)[0]
    check("to line: the object is on a third now",
          min(abs(u - 1.0 / 3.0), abs(u - 2.0 / 3.0)) < 1e-4 and near(float(box.pos.z), 0.0)
          and near(float(box.pos.y), 0.0, 1e-3), (u, box.pos))
    check("to line: the hint says so, the point is still offered",
          "sits on a line" in panel.object_hints[0]["text"] and panel.object_hints[0]["level"] == "ok"
          and list(panel.object_buttons) == [("move", 0, "point")], panel.object_hints)
    rt.execute("max undo")
    panel.poll()
    check("to line: one undo takes it back", near(float(box.pos.x), 60.0, 1e-3), box.pos)

    panel.object_buttons[("move", 0, "point")].click()
    u, v = centre_of(mod, scene_view, box)
    check("to point: the object is on a power point now",
          min(abs(u - 1.0 / 3.0), abs(u - 2.0 / 3.0)) < 1e-4
          and min(abs(v - 1.0 / 3.0), abs(v - 2.0 / 3.0)) < 1e-4 and near(float(box.pos.z), 0.0), (u, v))
    check("to point: nothing left to fix",
          panel.object_hints[0]["text"] == "Vase sits on a power point"
          and panel.object_buttons == {} and panel.overlay.marks == [], panel.object_hints)

    # --- what counts as one thing ---
    child = rt.Sphere(radius=5, pos=rt.Point3(60, 0, 60))
    child.parent = box
    rt.select(box)
    rt.selectMore(child)
    panel.poll()
    check("a parent stands for what hangs on it", len(panel.object_hints) == 1, panel.object_hints)
    for i in range(5):
        rt.selectMore(rt.Box(length=5, width=5, height=5, pos=rt.Point3(-100 + i * 20, 50, 0)))
    panel.poll()
    check("too many objects: asks for fewer",
          panel.object_hints == [] and panel._objects_note.startswith("Select up to"))

    # Left for the pictures: an object away from the lines.
    away = rt.Box(length=20, width=20, height=40, pos=rt.Point3(15, 40, 0))
    away.name = "Vase02"
    rt.select(away)
    panel.poll()


def frame_checks(mod, panel):
    # --- the maths ---
    items = [
        ("Wall", (-0.2, -0.1, 1.2, 1.1)),           # the room: never reported
        ("Chair", (0.88, 0.5, 1.08, 0.8)),          # 40% of it past the right edge
        ("Lamp", (0.3, -0.18, 0.4, 0.02)),          # a tenth of it shows at the top
        ("Plant", (0.002, 0.4, 0.1, 0.7)),          # touches the left edge
        ("Table", (0.4, 0.5, 0.6, 0.7)),            # fine
        ("Outside", (1.2, 0.2, 1.4, 0.4)),          # not in the frame
    ]
    hints, picks = mod.frame_check(items)
    texts = dict((h["key"], h["text"]) for h in hints)
    check("frame: what is cut, what barely shows, what touches",
          [items[i][0] for i in picks] == ["Chair", "Plant", "Lamp"]
          and texts["edge0"] == "Chair is cut by the right edge, 40% of it is outside"
          and texts["edge1"] == "Plant touches the left edge: give it some air"
          and texts["edge2"].startswith("Lamp barely shows at the top edge"), (hints, picks))
    check("frame: every find can be selected",
          [h["fixes"] for h in hints[:3]] == [[("Select", ("select", n))] for n in range(3)])
    check("frame: balance is told", texts["balance"].startswith("Left and right are in balance"),
          texts["balance"])
    lean = mod.frame_check([("A", (0.1, 0.3, 0.4, 0.7)), ("B", (0.7, 0.5, 0.75, 0.6))])[0]
    check("frame: a lean is a warning, clean edges are fine",
          [h["level"] for h in lean] == ["ok", "warn"] and "leans to the left" in lean[1]["text"], lean)
    crowd = [("Box{}".format(i), (0.95, 0.1 * i, 1.05, 0.1 * i + 0.05)) for i in range(9)]
    hints, picks = mod.frame_check(crowd)
    check("frame: a long list is cut short",
          len(picks) == 6 and hints[6]["text"] == "and 3 more at the edges")
    check("frame: an empty view says nothing",
          mod.frame_check([]) == ([], []) and mod.frame_check(items[:1]) == ([], []))

    # --- the scene: the camera and the objects object_checks left ---
    check("frame: asks for a check first",
          panel.frame_hints == [] and panel.frame_layout.itemAt(0).widget().text().startswith("Press Check"))
    view = mod.read_view()
    spot = mod.unproject_to_height(view, 0.985, 0.75, 0.0)     # on the floor, into the right edge
    edge_box = rt.Box(length=20, width=20, height=20, pos=rt.Point3(spot[0], spot[1], 0))
    edge_box.name = "EdgeBox"
    hidden = rt.Box(length=20, width=20, height=20, pos=rt.Point3(spot[0], spot[1] + 30, 0))
    hidden.name = "HiddenBox"
    hidden.isHidden = True
    panel.frame_btn.click()
    found = [h["text"] for h in panel.frame_hints]
    check("frame: the object at the edge is found",
          any(t.startswith("EdgeBox is cut by the right edge") for t in found), found)
    check("frame: hidden objects are left out", not any("HiddenBox" in t for t in found), found)
    check("frame: balance and status",
          panel.frame_hints[-1]["key"] == "balance"
          and panel.status_label.text().startswith("Frame checked: "), panel.status_label.text())
    number = [n for n, node in enumerate(panel._frame_nodes) if str(node.name) == "EdgeBox"][0]
    panel.frame_buttons[("select", number)].click()
    check("frame: Select picks the object",
          [str(n.name) for n in rt.selection] == ["EdgeBox"]
          and panel.status_label.text() == "Selected EdgeBox", [str(n.name) for n in rt.selection])
    check("frame: and the hints for the selection follow",
          len(panel.object_hints) == 1 and panel.object_hints[0]["text"].startswith("EdgeBox"),
          panel.object_hints)
    rt.delete(edge_box)
    panel.frame_buttons[("select", number)].click()
    check("frame: an object deleted since the check is said to be gone",
          panel.status_label.text() == "That object is gone, check again", panel.status_label.text())

    # Left for the pictures: a check on show, the vase selected again.
    panel.frame_btn.click()
    for node in rt.objects:
        if str(node.name) == "Vase02":
            rt.select(node)
    panel.poll()


ANSWER = {
    "summary": "A calm frame, but the vase pulls the eye out of it.",
    "score": 6,
    "strengths": ["The horizon is level", "Good depth from the rug to the window"],
    "issues": [
        {"title": "Vase cut by the edge", "severity": "high", "x": 0.97, "y": 0.6,
         "advice": "Move it a third of its width into the frame"},
        {"title": "Empty left side", "severity": "low", "x": -0.2, "y": 1.4,
         "advice": "Bring the chair closer to the left third"},
    ],
    "crop": "A 4:5 crop would lose the empty ceiling",
}


def api_answer(payload, stop_reason="end_turn"):
    return {"type": "message", "model": "claude-opus-5-5", "stop_reason": stop_reason,
            "content": [{"type": "thinking", "thinking": ""},
                        {"type": "text", "text": payload}]}


def raises(mod, call):
    try:
        call()
    except mod.ReviewError as e:
        return str(e)
    return None


def wait_for(condition, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end and not condition():
        pump(50)
    return condition()


def provider_checks(mod, panel, calls, render):
    """The other services a review can be asked of."""
    import json

    guesses = [mod.guess_provider(k) for k in
               ("sk-ant-api03-x", "sk-or-v1-abc", "sk-proj-abc", "sk-abc", "AIzaSyX", "xai-abc", " zzz", "")]
    check("services: a key names its service",
          guesses == ["anthropic", "openrouter", "openai", "openai", "gemini", "xai", None, None], guesses)
    check("services: the five on offer",
          list(mod.PROVIDER_IDS) == ["anthropic", "openai", "gemini", "xai", "openrouter"])

    # --- the Responses API: OpenAI, xAI, OpenRouter ---
    for provider, url, model in (
            ("openai", "https://api.openai.com/v1/responses", "gpt-6.2-astra"),
            ("xai", "https://api.x.ai/v1/responses", "grok-4.7"),
            ("openrouter", "https://openrouter.ai/api/v1/responses", "google/gemini-3-flash-preview")):
        got_url, headers, body = mod.review_request(" k ", "QUJD", "image/jpeg", "ctx", "Russian", provider)
        sent = json.loads(body.decode("utf-8"))
        check("services: {} - endpoint, key, model".format(provider),
              got_url == url and headers["Authorization"] == "Bearer k" and sent["model"] == model
              and "x-api-key" not in headers, (got_url, headers, sent["model"]))
        user = sent["input"][1]["content"]
        check("services: {} - instructions, text, picture".format(provider),
              sent["input"][0]["role"] == "system" and "Write every text in Russian." in sent["input"][0]["content"]
              and user[0] == {"type": "input_text", "text": "ctx"}
              and user[1] == {"type": "input_image", "image_url": "data:image/jpeg;base64,QUJD"}, sent["input"])
        fmt = sent["text"]["format"]
        check("services: {} - a strict schema, room for the answer".format(provider),
              fmt["type"] == "json_schema" and fmt["strict"] is True and fmt["name"] == "composition_review"
              and fmt["schema"] == mod.REVIEW_SCHEMA and sent["max_output_tokens"] == 16000
              and "temperature" not in sent, sorted(sent))
    sent = json.loads(mod.review_request("k", "QUJD", "image/jpeg", "ctx", "English", "openai",
                                         " gpt-6.2-sol ")[2].decode("utf-8"))
    check("services: the user's own model is used", sent["model"] == "gpt-6.2-sol")

    payload = json.dumps(ANSWER)
    message = {"type": "message", "content": [{"type": "output_text", "text": payload}]}
    answer = {"status": "completed", "output": [{"type": "reasoning", "summary": []}, message]}
    check("services: responses - the answer is read",
          mod.parse_review(answer, "openai")["score"] == 6 and len(mod.parse_review(answer, "xai")["issues"]) == 2)
    refusal = {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "refusal", "refusal": "no"}]}]}
    check("services: responses - a refusal",
          "declined" in (raises(mod, lambda: mod.parse_review(refusal, "openai")) or ""))
    cut = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []}
    check("services: responses - a cut-off answer",
          "cut off" in (raises(mod, lambda: mod.parse_review(cut, "openrouter")) or ""))
    filtered = {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}, "output": []}
    check("services: responses - a filtered answer",
          "declined" in (raises(mod, lambda: mod.parse_review(filtered, "openai")) or ""))
    check("services: responses - an answer of another shape is an error",
          raises(mod, lambda: mod.parse_review({"output": ["text"]}, "openai")) is not None
          and raises(mod, lambda: mod.parse_review(api_answer(payload), "openai")) is not None)

    # --- Gemini ---
    got_url, headers, body = mod.review_request("AIzaK", "QUJD", "image/jpeg", "ctx", "Ukrainian", "gemini")
    sent = json.loads(body.decode("utf-8"))
    check("services: gemini - endpoint with the model and the key",
          got_url == "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-carbon"
                     ":generateContent?key=AIzaK" and "Authorization" not in headers, got_url)
    parts = sent["contents"][0]["parts"]
    check("services: gemini - the text carries the instructions, the schema and the context",
          "Write every text in Ukrainian." in parts[0]["text"] and '"additionalProperties": false' in parts[0]["text"]
          and parts[0]["text"].endswith("ctx")
          and parts[1] == {"inline_data": {"mime_type": "image/jpeg", "data": "QUJD"}}, parts[0]["text"][-200:])
    check("services: gemini - JSON asked for",
          sent["generationConfig"] == {"responseMimeType": "application/json", "maxOutputTokens": 16000})
    fenced = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"text": "thinking...", "thought": True}, {"text": "```json\n" + payload + "\n```"}]}}]}
    check("services: gemini - the answer is read, fenced or not",
          mod.parse_review(fenced, "gemini")["score"] == 6)
    blocked = {"promptFeedback": {"blockReason": "SAFETY"}}
    check("services: gemini - a blocked picture",
          raises(mod, lambda: mod.parse_review(blocked, "gemini")) == "Review: the service blocked this picture (SAFETY).")
    long = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": '{"sum'}]}}]}
    check("services: gemini - a cut-off answer",
          "cut off" in (raises(mod, lambda: mod.parse_review(long, "gemini")) or ""))
    check("services: gemini - no answer at all is an error",
          raises(mod, lambda: mod.parse_review({"candidates": []}, "gemini")) is not None)

    # --- the panel ---
    panel.set_key("sk-or-v1-abc")
    check("panel: a pasted key picks its service and the service's model",
          panel._provider == "openrouter" and panel._model == ""
          and panel.review_model() == "google/gemini-3-flash-preview"
          and "OpenRouter" in panel.key_btn.toolTip(), (panel._provider, panel.key_btn.toolTip()))
    panel.set_key("whatever", "xai", "grok-4.7-latest")
    check("panel: the service and the model can be given",
          (panel._provider, panel._model, panel.review_model()) == ("xai", "grok-4.7-latest", "grok-4.7-latest")
          and mod.load_review_account() == ("xai", "whatever", "grok-4.7-latest"), mod.load_review_account())
    panel.set_key("other-key")
    check("panel: a key that says nothing keeps the service and its model",
          (panel._provider, panel._model) == ("xai", "grok-4.7-latest"))
    panel.set_render(render)
    panel.set_review_language("English")
    check("panel: another service has reviews of its own", panel.review is None)
    before = len(calls)
    panel.review_btn.click()
    check("panel: the review is asked of that service and model",
          wait_for(lambda: panel.review is not None) and len(calls) == before + 1
          and calls[-1][0] == "other-key" and calls[-1][5:] == ("xai", "grok-4.7-latest"), calls[-1:])

    settings = QtCore.QSettings("AD Tools", os.environ["COMPOSER_SETTINGS"])
    for name in ("review_key", "review_provider", "review_model"):
        settings.remove(name)
    settings.setValue("anthropic_key", "sk-ant-old")
    check("panel: a key of the version that only knew Claude is taken over",
          mod.load_review_account() == ("anthropic", "sk-ant-old", ""), mod.load_review_account())
    settings.remove("anthropic_key")

    # --- the dialog ---
    dialog = mod.KeyDialog(panel, "anthropic", "", "")
    dialog.key_edit.setText("AIzaSyExample")
    check("dialog: a pasted key picks the service and shows its model",
          dialog.provider() == "gemini" and "gemini-4-carbon" in dialog.model_edit.placeholderText(),
          (dialog.provider(), dialog.model_edit.placeholderText()))
    dialog.provider_combo.setCurrentIndex(list(mod.PROVIDER_IDS).index("openrouter"))
    dialog._provider_picked(0)                      # as when the user opens the list and picks
    dialog.key_edit.setText("sk-ant-other")
    dialog.model_edit.setText(" ~anthropic/claude-opus-latest ")
    check("dialog: a service picked by hand is not overruled by the key",
          dialog.values() == ("sk-ant-other", "openrouter", "~anthropic/claude-opus-latest"), dialog.values())
    check("dialog: the key is not shown", dialog.key_edit.echoMode() == QtWidgets.QLineEdit.Password)
    dialog.adjustSize()
    dialog.grab().save(os.path.join(OUT, "key_dialog_{}.png".format(YEAR)))
    dialog.deleteLater()


def review_checks(mod, panel):
    import base64
    import json

    # --- the request ---
    url, headers, body = mod.review_request(" key-1 ", "QUJD", "image/jpeg", "context text", "Russian")
    sent = json.loads(body.decode("utf-8"))
    check("request: endpoint and headers",
          url == "https://api.anthropic.com/v1/messages" and headers["x-api-key"] == "key-1"
          and headers["anthropic-version"] == "2026-10-21"
          and headers["anthropic-beta"] == "server-side-fallback-2026-07-01", headers)
    check("request: model, effort, fallback, no sampling parameters",
          sent["model"] == "claude-opus-5-5" and sent["output_config"]["effort"] == "high"
          and sent["fallbacks"] == "default" and "temperature" not in sent and "thinking" not in sent,
          sorted(sent))
    content = sent["messages"][0]["content"]
    check("request: the picture, then the text",
          content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                     "data": "QUJD"}}
          and content[1] == {"type": "text", "text": "context text"})
    check("request: language and limit are in the system prompt",
          "Write every text in Russian." in sent["system"] and "at most 6 issues" in sent["system"]
          and "{" not in sent["system"])
    schema = sent["output_config"]["format"]
    check("request: a strict schema for the answer",
          schema["type"] == "json_schema" and schema["schema"]["additionalProperties"] is False
          and schema["schema"]["properties"]["issues"]["items"]["additionalProperties"] is False
          and sorted(schema["schema"]["required"]) == sorted(schema["schema"]["properties"]))
    context = mod.review_context(1920, 1080, ["Horizon is level"], ["Rule of thirds"])
    check("context: size, camera and guides",
          "1920 x 1080" in context and "- Horizon is level" in context and "Rule of thirds" in context)

    # --- the answer ---
    review = mod.parse_review(api_answer(json.dumps(ANSWER)))
    check("answer: read", review["score"] == 6 and len(review["issues"]) == 2
          and review["strengths"][0] == "The horizon is level" and review["crop"].startswith("A 4:5"))
    check("answer: points are kept inside the frame",
          (review["issues"][1]["x"], review["issues"][1]["y"]) == (0.0, 1.0))
    many = dict(ANSWER, score=40, issues=[ANSWER["issues"][0]] * 9)
    check("answer: score and number of issues are capped",
          mod.parse_review(api_answer(json.dumps(many)))["score"] == 10
          and len(mod.parse_review(api_answer(json.dumps(many)))["issues"]) == 6)
    check("answer: a refusal is said plainly",
          "declined" in (raises(mod, lambda: mod.parse_review(api_answer("", "refusal"))) or ""))
    check("answer: a cut-off answer is not shown",
          "cut off" in (raises(mod, lambda: mod.parse_review(api_answer('{"summ', "max_tokens"))) or ""))
    check("answer: nonsense is an error",
          raises(mod, lambda: mod.parse_review(api_answer("not json"))) is not None
          and raises(mod, lambda: mod.parse_review(api_answer('{"summary": "x"}'))) is not None
          and raises(mod, lambda: mod.parse_review(None)) is not None)
    rows = mod.review_rows(review)
    check("rows: verdict, issues, strengths, crop",
          [r["level"] for r in rows] == ["info", "bad", "info", "ok", "ok", "info"]
          and rows[0]["text"].startswith("6/10. ") and rows[1]["text"].startswith("1. Vase cut by the edge: ")
          and rows[-1]["text"].startswith("Crop: "), rows)
    check("network: no answer is an error, not a crash",
          "no answer" in (raises(mod, lambda: mod.api_call("http://127.0.0.1:9/", {}, b"{}")) or ""))

    # --- the picture ---
    render = os.path.join(OUT, "render_{}.png".format(YEAR))
    big = QtGui.QImage(4000, 2000, QtGui.QImage.Format_RGB32)
    big.fill(QtGui.QColor("#7a6f63"))
    big.save(render)
    data, media, size = mod.encode_image(render)
    small = QtGui.QImage.fromData(base64.b64decode(data))
    check("picture: scaled down and sent as jpeg",
          media == "image/jpeg" and size == (4000, 2000)
          and (small.width(), small.height()) == (2048, 1024), (small.width(), small.height()))
    check("picture: a file that is no picture is an error",
          raises(mod, lambda: mod.encode_image(REPORT)) is not None)

    # --- the panel: without a key ---
    check("no key: the review tools are hidden, the rest is as before",
          panel.review_tools.isHidden() and panel.review is None and panel.review_rows == []
          and panel.key_btn.text().startswith("API key") and len(panel.object_hints) == 1)
    note = panel.review_layout.itemAt(0).widget().text()
    check("no key: says the review is optional", note.startswith("Optional: add an API key of Claude"), note)

    # --- with a key: the network is stood in for, nothing is sent ---
    calls = []

    def fake(key, image_b64, media_type, context, language, provider="anthropic", model="",
             focus="composition", closeup=None):
        calls.append((key, media_type, context, language, len(image_b64), provider, model))
        if key == "bad-key":
            raise mod.ReviewError("Review: the API key was not accepted.")
        return mod.parse_review(api_answer(json.dumps(ANSWER)))

    mod.request_review = fake
    panel.set_key("test-key")
    panel.set_review_language("English")
    check("key: the tools appear", not panel.review_tools.isHidden() and panel.key_btn.text() == "Key")
    check("key: no picture, nothing to send", not panel.review_btn.isEnabled())
    panel.set_render(render)
    check("picture chosen: ready to review",
          panel.review_btn.isEnabled() and panel.image_label.text() == os.path.basename(render))
    panel.review_btn.click()
    check("while waiting the button is off",
          not panel.review_btn.isEnabled() and panel.review_btn.text().startswith("Reviewing"))
    check("the review arrives", wait_for(lambda: panel.review is not None), panel.status_label.text())
    check("the call got the key, the picture, the camera hints and the grid",
          len(calls) == 1 and calls[0][0] == "test-key" and calls[0][1] == "image/jpeg"
          and "4000 x 2000" in calls[0][2] and "Rule of thirds" in calls[0][2]
          and "Lens " in calls[0][2] and calls[0][3] == "English" and calls[0][4] > 1000, calls)
    check("the review is on show",
          len(panel.review_rows) == 6 and panel.status_label.text() == "Review ready: 6/10"
          and panel.review_btn.isEnabled() and panel.review_btn.text() == "Review", panel.review_rows)
    check("its issues are pins on the viewport",
          panel.overlay.pins == [(0.97, 0.6, 1, "high"), (0.0, 1.0, 2, "low")], panel.overlay.pins)
    panel.pins_btn.click()
    check("pins can be switched off", panel.overlay.pins == [] and not panel.pins_btn.isChecked())
    panel.pins_btn.click()

    image = QtGui.QImage(800, 450, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#3c4048"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    image.save(os.path.join(OUT, "pins_{}.png".format(YEAR)))
    pin = QtGui.QColor(image.pixel(776, 263))       # inside the first pin, off its number
    check("a pin of a serious issue is red", pin.red() > 200 and pin.green() < 110, pin.name())

    panel.set_review_language("Russian")
    check("another language is another review", panel.review is None and panel.overlay.pins == [])
    panel.set_review_language("English")
    check("a review already made comes back without a call",
          panel.review is not None and len(calls) == 1)

    mod, panel = open_panel()
    pump(300)
    mod.request_review = fake
    check("after a restart the key, the picture and the review are there",
          panel._key == "test-key" and panel._review_path == os.path.normpath(render)
          and panel.review is not None and len(panel.overlay.pins) == 2 and len(calls) == 1)

    # --- errors ---
    panel.set_key("bad-key")
    panel.set_review_language("German")
    panel.review_btn.click()
    check("a refused key is reported",
          wait_for(lambda: panel.status_label.text() == "Review: the API key was not accepted.")
          and panel.review is None and panel.review_btn.isEnabled(), panel.status_label.text())
    panel.set_render(os.path.join(OUT, "gone.png"))
    check("a picture that is gone cannot be sent", not panel.review_btn.isEnabled())
    panel.set_key("")
    check("removing the key switches the reviews off",
          panel.review_tools.isHidden() and panel.review is None and panel.overlay.pins == []
          and mod.load_text("review_key") == "")

    provider_checks(mod, panel, calls, render)

    # Left for the pictures: a review on show.
    panel.set_key("test-key", "anthropic", "")
    panel.set_render(render)
    panel.set_review_language("English")
    panel.poll()
    return mod, panel                               # the panel was opened anew: a new module too


def review_tools_checks(mod, panel):
    """What a review is about, a part of the picture, picking an issue,
    keeping a review, the size of the text. The panel comes with a review of
    render_<year>.png (4000 x 2000) on show."""
    import base64
    import json

    render = panel._review_path
    plain = panel.review

    # --- what the review is about ---
    def system_of(focus):
        return json.loads(mod.review_request("k", "QUJD", "image/jpeg", "ctx", "English",
                                             focus=focus)[2].decode("utf-8"))["system"]

    check("focus: composition, decor and lighting are asked for in their own words",
          "Judge the composition, not the rendering" in system_of("composition")
          and "reviewing the decor and styling of" in system_of("decor")
          and "Judge the decor and styling, not the camera" in system_of("decor")
          and "for the lighting alone" in system_of("lighting")
          and "Judge the lighting, not the framing" in system_of("lighting")
          and system_of("nonsense") == system_of("all")
          and "Judge the picture as a whole" in system_of("all")
          and "for the overall quality alone" in system_of("all")
          and "Judge the materials and the colours" in system_of("materials")
          and "as a photograph of a real place" in system_of("realism")
          and mod.FOCUS_KEYS == ("all", "composition", "decor", "lighting", "materials", "realism")
          and not any("{" in system_of(f) for f in mod.FOCUS_KEYS))
    check("focus: the context names it",
          mod.review_context(10, 10, focus="lighting").startswith("Review the lighting of this render"))

    # --- a part of the picture ---
    check("region: kept inside the picture, too small or the whole of it is none",
          mod.tidy_region((0.5, 0.5, 0.9, 0.25)) == (0.5, 0.5, 0.5, 0.25)
          and mod.tidy_region((0.2, 0.2, 0.01, 0.5)) is None
          and mod.tidy_region((0.0, 0.0, 1.0, 1.0)) is None and mod.tidy_region("junk") is None)
    context = mod.review_context(4000, 2000, focus="decor", region=(0.5, 0.5, 0.25, 0.5))
    check("region: the context gives the rectangle",
          "from x=0.50, y=0.50 to x=0.75, y=1.00" in context and "close-up" in context, context)
    data, media, size = mod.encode_image(render, region=(0.5, 0.5, 0.25, 0.5))
    part = QtGui.QImage.fromData(base64.b64decode(data))
    check("region: the close-up is that part of the picture",
          size == (4000, 2000) and (part.width(), part.height()) == (1000, 1000),
          (part.width(), part.height()))
    close = ("REVG", "image/jpeg")
    sent = json.loads(mod.review_request("k", "QUJD", "image/jpeg", "ctx", "English",
                                         closeup=close)[2].decode("utf-8"))
    content = sent["messages"][0]["content"]
    check("region: claude gets the picture, the close-up, then the text",
          [c["type"] for c in content] == ["image", "image", "text"]
          and content[1]["source"]["data"] == "REVG")
    sent = json.loads(mod.review_request("k", "QUJD", "image/jpeg", "ctx", "English", "openai",
                                         closeup=close)[2].decode("utf-8"))
    user = sent["input"][1]["content"]
    check("region: the responses services too",
          [c["type"] for c in user] == ["input_text", "input_image", "input_image"]
          and user[2]["image_url"] == "data:image/jpeg;base64,REVG")
    sent = json.loads(mod.review_request("k", "QUJD", "image/jpeg", "ctx", "English", "gemini",
                                         closeup=close)[2].decode("utf-8"))
    check("region: and gemini",
          [sorted(p)[0] for p in sent["contents"][0]["parts"]] == ["text", "inline_data", "inline_data"])
    ids = [mod.review_id(render, "English"), mod.review_id(render, "English", "anthropic", "", "composition", None),
           mod.review_id(render, "English", focus="decor"),
           mod.review_id(render, "English", region=(0.5, 0.5, 0.25, 0.5))]
    check("a review of another kind or part is another review",
          ids[0] == ids[1] and len(set(ids)) == 3, ids)

    # --- the user's own wishes ---
    context = mod.review_context(10, 10, focus="all", note="  look at the tap,\n not the floor ")
    check("note: goes into the context in the user's words, tidied",
          context.startswith("Review the overall quality of this render")
          and context.endswith("\nlook at the tap, not the floor") and "Follow them" in context, context)
    check("note: none, nothing is added",
          mod.review_context(10, 10, note=" \n ") == mod.review_context(10, 10))
    check("note: cut to what is sent", len(mod.tidy_note("x" * 5000)) == mod.NOTE_LIMIT)
    ids = [mod.review_id(render, "English"), mod.review_id(render, "English", note="  "),
           mod.review_id(render, "English", note="the tap"),
           mod.review_id(render, "English", note=" the  tap "),
           mod.review_id(render, "English", note="the floor"),
           mod.review_id(render, "English", focus="all"),
           mod.review_id(render, "English", focus="all", note="the tap")]
    check("note: a review asked for with other wishes is another review",
          ids[0] == ids[1] and ids[2] == ids[3] and len(set(ids)) == 5, ids)

    # --- the panel: kind and part ---
    calls = []

    def fake(key, image_b64, media_type, context, language, provider="anthropic", model="",
             focus="composition", closeup=None):
        calls.append((focus, closeup, context))
        return mod.parse_review(api_answer(json.dumps(ANSWER)))

    mod.request_review = fake
    check("panel: starts with a review of everything in the whole picture, no wishes",
          panel.focus_combo.currentData() == "all" and panel.focus_combo.currentIndex() == 0
          and panel._region is None and panel._note == "" and panel.note_edit.toPlainText() == ""
          and not panel.area_btn.isChecked() and not panel.save_btn.isHidden())
    panel.focus_combo.setCurrentIndex(mod.FOCUS_KEYS.index("decor"))
    check("panel: decor is a review of its own",
          panel._focus == "decor" and panel.review is None and panel.save_btn.isHidden()
          and mod.load_text("review_kind") == "decor")
    panel.review_btn.click()
    check("panel: the review of the decor is asked for",
          wait_for(lambda: panel.review is not None) and calls[-1][0] == "decor"
          and calls[-1][1] is None and calls[-1][2].startswith("Review the decor and styling"),
          calls[-1:])
    panel.set_region((0.5, 0.5, 0.25, 0.5))
    check("panel: a part of the picture is a review of its own",
          panel.review is None and panel.area_btn.isChecked()
          and mod.load_region() == (0.5, 0.5, 0.25, 0.5), mod.load_region())
    panel.review_btn.click()
    check("panel: the part goes along as a close-up",
          wait_for(lambda: panel.review is not None) and len(calls) == 2
          and calls[-1][1][1] == "image/jpeg" and len(calls[-1][1][0]) > 1000
          and "inside this rectangle" in calls[-1][2], [c[0] for c in calls])
    check("panel: the part is outlined with the pins",
          panel.overlay.region == (0.5, 0.5, 0.25, 0.5) and len(panel.overlay.pins) == 2)
    other = os.path.join(OUT, "render_{}_other.png".format(YEAR))
    QtGui.QImage(render).scaled(400, 200).save(other)
    panel.set_render(other)
    check("panel: another picture starts with the whole of it",
          panel._region is None and mod.load_text("review_region") == "" and panel.overlay.region is None)
    panel.set_render(render)
    panel.focus_combo.setCurrentIndex(0)
    check("panel: back to the first review, without a call",
          panel.review == plain and len(calls) == 2 and panel.overlay.region is None)

    # --- the panel: the user's wishes ---
    panel.note_edit.setPlainText("Look at the tap,\nleave the floor alone")
    check("panel: wishes are kept as they are typed",
          panel._note == "Look at the tap, leave the floor alone"
          and mod.load_text("review_note") == panel._note and panel.review == plain)
    check("panel: the review on show follows when the typing stops",
          wait_for(lambda: panel.review is None) and panel.save_btn.isHidden())
    panel.review_btn.click()
    check("panel: the wishes go along with the picture",
          wait_for(lambda: panel.review is not None) and len(calls) == 3 and calls[-1][0] == "all"
          and calls[-1][2].endswith("\nLook at the tap, leave the floor alone"), calls[-1:])
    target = os.path.join(OUT, "saved_{}_note.md".format(YEAR))
    panel.export_review(target)
    with open(target, "r", encoding="utf-8") as f:
        text = f.read()
    check("panel: a saved review says what was asked",
          "Reviewed: Everything\n" in text
          and "Asked: Look at the tap, leave the floor alone\n" in text, text[:400])
    panel.note_edit.setPlainText("")
    check("panel: no wishes, the first review is back without a call",
          wait_for(lambda: panel.review == plain) and len(calls) == 3)

    # --- the lists and the wheel ---
    wheel = QtGui.QWheelEvent(QtCore.QPointF(5, 5), QtCore.QPointF(5, 5), QtCore.QPoint(0, 0),
                              QtCore.QPoint(0, -120), QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
                              QtCore.Qt.NoScrollPhase, False)
    plain_combo = QtWidgets.QComboBox(panel)
    plain_combo.addItems(["a", "b", "c"])
    QtWidgets.QApplication.sendEvent(plain_combo, wheel)
    check("lists: a list of Qt as it comes is changed by the wheel", plain_combo.currentIndex() == 1,
          plain_combo.currentIndex())
    plain_combo.deleteLater()
    before = (panel.review_language(), panel.focus_combo.currentIndex())
    for combo in (panel.language_combo, panel.focus_combo):
        combo.setFocus()
        QtWidgets.QApplication.sendEvent(combo, wheel)
    check("lists: the wheel does not change the language or the kind of a review",
          (panel.review_language(), panel.focus_combo.currentIndex()) == before)

    # --- the dialog of the part ---
    dialog = mod.RegionDialog(panel, QtGui.QImage(render), (0.1, 0.1, 0.3, 0.3))
    canvas = dialog.canvas

    def lay_out(width, height):
        # The dialog is not shown here, and a hidden window is only laid out
        # when it is shown: do it by hand.
        dialog.resize(width, height)
        dialog.layout().setGeometry(QtCore.QRect(0, 0, width, height))

    hint = dialog.sizeHint()
    lay_out(hint.width(), hint.height())
    w, h = canvas.width(), canvas.height()
    check("area: the dialog opens with the part chosen before",
          dialog.region() == (0.1, 0.1, 0.3, 0.3) and (w, h) == (900, 450)
          and canvas.box() == (0, 0, 900, 450), (w, h))
    canvas.begin(0.75 * w, 0.9 * h)
    canvas.drag(0.25 * w, 0.4 * h)
    canvas.drag(-50, 0.4 * h)                       # dragged out of the picture
    canvas.end()
    check("area: a drag in any direction gives the part, kept inside the picture",
          dialog.region() == (0.0, 0.4, 0.75, 0.5), dialog.region())
    dialog.grab().save(os.path.join(OUT, "area_dialog_{}.png".format(YEAR)))
    canvas.begin(100, 100)
    canvas.drag(104, 180)
    canvas.end()
    check("area: a slip of the mouse is no part", dialog.region() is None)
    # A larger window is a larger picture: as large as fits, in the middle.
    lay_out(hint.width() + 300, hint.height() + 400)
    left, top, bw, bh = canvas.box()
    check("area: the picture grows with the window and keeps its shape",
          canvas.width() == 1200 and canvas.height() == 850 and (bw, bh) == (1200, 600)
          and (left, top) == (0, 125), (canvas.width(), canvas.height(), canvas.box()))
    canvas.begin(left + 0.5 * bw, top + 0.5 * bh)
    canvas.drag(left + 0.75 * bw, top - 40)         # above the picture, in the empty band
    canvas.end()
    check("area: a part is dragged out on the picture where it now is",
          dialog.region() == (0.5, 0.0, 0.25, 0.5), dialog.region())
    dialog.grab().save(os.path.join(OUT, "area_dialog_{}_large.png".format(YEAR)))
    dialog.deleteLater()

    # --- the picture stays open next to the panel ---
    panel.choose_region()
    shown = panel._picture
    check("picture: its window does not hold the panel",
          shown is not None and shown.isVisible() and not shown.isModal()
          and QtWidgets.QApplication.activeModalWidget() is None)
    check("picture: Review waits for the window to close, the rest works",
          not panel.review_btn.isEnabled() and panel.area_btn.isEnabled()
          and panel.focus_combo.isEnabled() and panel.review == plain)
    before = len(calls)
    panel.start_review()
    panel.choose_region()
    check("picture: no review is started and no second window opened meanwhile",
          len(calls) == before and panel._review_wait is None and panel._picture is shown)
    shown.canvas.region = (0.5, 0.5, 0.25, 0.5)
    shown.accept()
    check("picture: OK takes the part and gives Review back",
          panel._picture is None and panel._region == (0.5, 0.5, 0.25, 0.5)
          and panel.review_btn.isEnabled() and panel.area_btn.isChecked())
    panel.choose_region()
    panel._picture.canvas.region = None
    panel._picture.reject()
    check("picture: closed without OK, the part stays as it was",
          panel._picture is None and panel._region == (0.5, 0.5, 0.25, 0.5)
          and panel.review_btn.isEnabled())
    panel.choose_region()
    panel.set_render(other)
    check("picture: another render closes the window of the one before",
          panel._picture is None and panel._region is None)
    panel.set_render(render)
    check("picture: back to the first review", panel.review == plain and panel._region is None)

    # --- an issue and its pin ---
    check("issues: each has a row to click", sorted(panel._issue_rows) == [1, 2])
    panel.select_issue(2)
    check("issues: a click on the text picks the pin",
          panel._issue == 2 and panel.overlay.selected == 2
          and "background-color" in panel._issue_rows[2].styleSheet()
          and panel._issue_rows[1].styleSheet() == "")
    image = QtGui.QImage(800, 450, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#3c4048"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.selected = 1
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    image.save(os.path.join(OUT, "pins_selected_{}.png".format(YEAR)))
    ring = QtGui.QColor(image.pixel(776 - 15, 270))  # 15 px left of the centre of pin 1
    check("issues: the picked pin has a ring", ring.blue() > 180 and ring.red() < 120, ring.name())
    panel.select_issue(2)
    check("issues: a second click lets go", panel._issue is None and panel.overlay.selected is None
          and panel._issue_rows[2].styleSheet() == "")
    layer = panel.overlay.pin_layer
    layer.place(QtCore.QRect(100, 100, 800, 450), (0.0, 0.0, 800.0, 450.0), panel.overlay.pins, None)
    check("pins: found under the mouse, and only there",
          layer.pin_at(776, 270) == 1 and layer.pin_at(784, 276) == 1 and layer.pin_at(4, 446) == 2
          and layer.pin_at(400, 200) is None)
    check("pins: the layer takes the mouse on the pins only",
          layer.mask().contains(QtCore.QPoint(776, 270)) and not layer.mask().contains(QtCore.QPoint(400, 200))
          and not layer.mask().contains(QtCore.QPoint(776, 300)))
    layer.clicked.emit(1)
    check("pins: a click on a pin picks its text", panel._issue == 1 and panel.overlay.selected == 1)
    layer.clicked.emit(1)
    check("pins: a second click keeps it", panel._issue == 1)
    panel.pins_btn.click()
    check("pins: switched off, nothing is picked on the viewport", panel.overlay.selected is None)
    panel.pins_btn.click()
    panel.select_issue(1)

    # --- keeping a review ---
    target = os.path.join(OUT, "saved_{}.md".format(YEAR))
    for old in (target, target[:-3] + ".jpg"):
        if os.path.isfile(old):
            os.remove(old)
    panel.export_review(target)
    with open(target, "r", encoding="utf-8") as f:
        text = f.read()
    check("save: the review as text",
          text.startswith("# Render review: render_{}.png\n".format(YEAR))
          and "Reviewed: Everything\n" in text and "Model: claude-opus-5-5\n" in text
          and "**6/10.** " in text and "1. **Vase cut by the edge** (high). " in text
          and "## What works\n\n- The horizon is level\n" in text and "## Crop\n\nA 4:5" in text, text)
    saved = QtGui.QImage(target[:-3] + ".jpg")
    pin = QtGui.QColor(saved.pixel(3880 - 35, 1200))    # inside the first pin, off its number
    check("save: the picture with the pins next to it",
          (saved.width(), saved.height()) == (4000, 2000) and pin.red() > 200 and pin.green() < 110,
          (saved.width(), pin.name()))
    check("save: reported", panel.status_label.text() == "Review saved: saved_{}.md".format(YEAR))
    panel.export_review(os.path.join(OUT, "no", "such", "folder.md"))
    check("save: a file that cannot be written is reported",
          panel.status_label.text().startswith("The review could not be saved"), panel.status_label.text())

    # --- a folder of their own for the reviews ---
    beside = os.path.splitext(panel._review_path)[0] + "_review.md"
    check("save: offered next to the render at first",
          os.path.normcase(panel.review_target()) == os.path.normcase(beside), panel.review_target())
    apart = os.path.join(OUT, "reviews_{}".format(YEAR))
    if not os.path.isdir(apart):
        os.makedirs(apart)
    panel.keep_review_folder(os.path.join(apart, "any.md"))
    check("save: a folder away from the renders is remembered",
          os.path.normcase(panel.review_target())
          == os.path.normcase(os.path.join(apart, os.path.basename(beside))), panel.review_target())
    panel.focus_combo.setCurrentIndex(mod.FOCUS_KEYS.index("decor"))
    check("save: the kind of the review is in the name there too",
          os.path.basename(panel.review_target()) == os.path.basename(beside)[:-3] + "_decor.md",
          panel.review_target())
    panel.focus_combo.setCurrentIndex(0)
    mod.save_text("review_folder", os.path.join(apart, "gone"))
    check("save: a remembered folder that is gone falls back to the render's",
          os.path.normcase(panel.review_target()) == os.path.normcase(beside), panel.review_target())
    panel.keep_review_folder(os.path.join(apart, "any.md"))
    panel.keep_review_folder(beside)
    check("save: saving next to the render again forgets the folder",
          mod.load_text("review_folder") == ""
          and os.path.normcase(panel.review_target()) == os.path.normcase(beside), panel.review_target())

    # --- the size of the text ---
    check("text size: a stylesheet is made larger all through",
          mod.sized('a { font: 11px "Segoe UI"; } b { font: 600 12px "Segoe UI"; width: 10px; }', 14)
          == 'a { font: 13px "Segoe UI"; } b { font: 600 14px "Segoe UI"; width: 10px; }'
          and mod.sized("x 12px", 12) == "x 12px")
    check("text size: starts as designed",
          panel._font_size == 12 and panel.titleBarWidget().font_button.text() == "Aa")
    def row_parts(row):
        return row.findChildren(mod.Dot)[0], row.findChildren(QtWidgets.QLabel)[0]

    def sizes():
        # Rows just made are shown, and get their font, a moment later.
        hint_row = panel.hints_layout.itemAt(0).widget()
        wait_for(lambda: row_parts(panel._issue_rows[1])[1].isVisible()
                 and row_parts(hint_row)[1].isVisible())
        return (row_parts(hint_row)[1].fontInfo().pixelSize(),
                row_parts(panel._issue_rows[1])[1].fontInfo().pixelSize())

    check("text size: the review starts at the size of the panel",
          panel._review_font_size == 12 and sizes() == (12, 12), sizes())
    panel.set_font_size(16)
    check("text size: the panel follows and remembers, the review keeps its own",
          'font: 16px "Segoe UI"' in panel._scroll.styleSheet() and mod.load_font_size() == 16
          and sizes() == (16, 12) and mod.load_review_font_size() == 16, sizes())
    panel.set_review_font_size(14)
    check("text size: the text of a review is sized apart",
          sizes() == (16, 14) and mod.load_review_font_size() == 14 and mod.load_font_size() == 16,
          sizes())
    panel.set_review_font_size(15)
    check("text size: only the sizes on offer for a review too", panel._review_font_size == 14)
    for name, row, size in (("hint", panel.hints_layout.itemAt(0).widget(), 16),
                            ("issue", panel._issue_rows[1], 14)):
        dot, text = row_parts(row)
        check("dots: the dot of a {} sits on the first line of its text".format(name),
              dot.height() == mod.line_height(size) and dot.y() == text.y()
              and dot.height() == text.fontMetrics().height(),
              (dot.height(), mod.line_height(size), dot.y(), text.y(), text.fontMetrics().height()))
    summary = panel.review_layout.itemAt(0).widget()
    hint_row = panel.hints_layout.itemAt(0).widget()
    lefts = (row_parts(summary)[0].mapTo(panel.review_card, QtCore.QPoint(0, 0)).x(),
             row_parts(panel._issue_rows[1])[0].mapTo(panel.review_card, QtCore.QPoint(0, 0)).x(),
             row_parts(hint_row)[0].mapTo(hint_row.parentWidget(), QtCore.QPoint(0, 0)).x())
    check("review: the verdict, the issues and the hints of the other cards start at one place",
          lefts[0] == lefts[1] == lefts[2], lefts)
    check("languages of a review: short in the list, the name in the tooltip",
          [panel.language_combo.itemText(i) for i in range(panel.language_combo.count())]
          == ["EN", "RU", "UK", "DE", "FR", "ES"]
          and panel.language_combo.itemData(3, QtCore.Qt.ToolTipRole) == "German"
          and panel.review_language() == "English")
    check("buttons: the small ones are as tall as the lists next to them",
          panel.review_btn.height() == panel.language_combo.height() == panel.area_btn.height(),
          (panel.review_btn.height(), panel.language_combo.height(), panel.area_btn.height()))
    panel.resize(320, 1500)
    pump(200)
    pixmap = QtGui.QPixmap(panel.size())
    panel.render(pixmap, QtCore.QPoint(0, 0))
    pixmap.save(os.path.join(OUT, "panel_{}_large.png".format(YEAR)))
    panel.set_font_size(15)
    check("text size: only the sizes on offer", panel._font_size == 16)
    panel.set_font_size(12)
    panel.set_review_font_size(12)
    check("text size: back", mod.load_font_size() == 12 and 'font: 16px' not in panel._scroll.styleSheet()
          and sizes() == (12, 12))


def crop_checks(mod, panel):
    x, y, w, h = mod.crop_rect(16.0 / 9.0, 1.0, 0.5)
    check("crop: half size, still square on the frame and in its middle",
          near(w, 0.28125) and near(h, 0.5) and near(x, (1 - w) / 2) and near(y, 0.25), (x, y, w, h))
    check("crop: full size is the largest that fits",
          mod.crop_rect(16.0 / 9.0, 1.0) == mod.inscribed(16.0 / 9.0, 1.0))
    shape = mod.grid_shapes("crop", 16.0 / 9.0, crop=1.0, crop_scale=0.5)[0][0]
    check("crop: the outline follows the size", near(shape[0][0], x) and near(shape[2][1], y + h), shape)
    check("crop: starts at full size",
          panel.crop_slider.value() == 100 and panel.crop_size_label.text() == "100%"
          and near(panel.overlay.crop_scale, 1.0))
    panel.crop_slider.setValue(55)
    check("crop: the slider sizes the crop on the viewport",
          near(panel.overlay.crop_scale, 0.55) and panel.crop_size_label.text() == "55%"
          and panel.state["crop_scale"] == 55)
    panel.set_crop("1:1")
    panel.set_grid("crop", True)
    panel.opacity_slider.setValue(100)
    image = QtGui.QImage(800, 450, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#808080"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    image.save(os.path.join(OUT, "crop_{}.png".format(YEAR)))
    # A 1:1 crop at 55% of a 450 high frame is 247.5 wide around x = 400.
    inside = QtGui.QColor(image.pixel(300, 200)).red()      # y = 200: off the lines of thirds
    outside = QtGui.QColor(image.pixel(250, 200)).red()
    check("crop: what it cuts off is shaded right up to the smaller crop",
          inside > 120 and outside < 100, (inside, outside))

    # --- moving the crop about the frame ---
    check("crop: a shift is kept inside the frame, junk is the middle",
          mod.tidy_shift((3, -0.25)) == (1.0, -0.25) and mod.tidy_shift(None) == (0.0, 0.0)
          and mod.tidy_shift(("a", 1)) == (0.0, 0.0))
    x, y, w, h = mod.crop_rect(16.0 / 9.0, 1.0, 0.5, (-1.0, 1.0))
    check("crop: shifted all the way it lies against the edges",
          near(x, 0.0) and near(y + h, 1.0) and near(w, 0.28125) and near(h, 0.5), (x, y, w, h))
    x, y, w, h = mod.crop_rect(16.0 / 9.0, 1.0, 1.0, (1.0, 1.0))
    check("crop: at full size it only goes where there is room",
          near(x + w, 1.0) and near(y, 0.0) and near(h, 1.0), (x, y, w, h))
    check("crop: starts in the middle", panel.state["crop_shift"] == [0.0, 0.0]
          and panel.overlay.crop_shift == (0.0, 0.0))
    layer = panel.overlay.crop_layer
    frame = (100.0, 50.0, 800.0, 450.0)

    def lay():      # as the overlay does on screen, for a frame of our own
        layer.place(QtCore.QRect(0, 0, 1000, 600), frame,
                    mod.crop_rect(800.0 / 450.0, 1.0, 0.55, panel.overlay.crop_shift),
                    panel.overlay.crop_shift)

    lay()
    # The crop is 247.5 x 247.5 at (376.25, 151.25) of the frame, i.e. from x = 376 to 624.
    mask = layer.mask()
    check("crop: the layer takes the mouse along the outline only",
          mask.contains(QtCore.QPoint(376, 300)) and mask.contains(QtCore.QPoint(500, 151))
          and mask.contains(QtCore.QPoint(623, 300))
          and not mask.contains(QtCore.QPoint(500, 300)) and not mask.contains(QtCore.QPoint(300, 300))
          and not mask.contains(QtCore.QPoint(390, 300)), mask.boundingRect())
    # Room: (800 - 247.5) / 2 = 276.25 px across, (450 - 247.5) / 2 = 101.25 px down.
    layer.begin(376, 300)
    layer.drag(376 - 138, 300)
    check("crop: dragging the outline moves the crop by as much",
          near(panel.state["crop_shift"][0], -138 / 276.25, 0.001) and panel.state["crop_shift"][1] == 0.0
          and panel.overlay.crop_shift == tuple(panel.state["crop_shift"]), panel.state["crop_shift"])
    layer.drag(376 - 2000, 300 + 2000)
    check("crop: it stops at the edges of the frame", panel.state["crop_shift"] == [-1.0, 1.0],
          panel.state["crop_shift"])
    layer.end()
    layer.drag(0, 0)
    check("crop: nothing moves once the button is up", panel.state["crop_shift"] == [-1.0, 1.0])
    image.fill(QtGui.QColor("#808080"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    image.save(os.path.join(OUT, "crop_moved_{}.png".format(YEAR)))
    inside = QtGui.QColor(image.pixel(100, 350)).red()      # the crop is at the left, at the bottom
    outside = QtGui.QColor(image.pixel(400, 100)).red()     # both off the lines of thirds
    check("crop: it is drawn where it was dragged to", inside > 120 and outside < 100, (inside, outside))
    check("crop: the place is remembered", mod.load_state()["crop_shift"] == [-1.0, 1.0])
    panel.crop_centre_btn.click()
    check("crop: Centre puts it back in the middle",
          panel.state["crop_shift"] == [0.0, 0.0] and panel.overlay.crop_shift == (0.0, 0.0)
          and mod.load_state()["crop_shift"] == [0.0, 0.0])
    panel.set_grid("crop", False)
    check("crop: the size is remembered", mod.load_state()["crop_scale"] == 55)


def mirror_checks(mod, panel):
    """The viewport and the rendered picture flipped left to right."""
    overlay = panel.overlay

    # --- the viewport ---
    linear = mod.viewport_image()
    check("mirror: the viewport gives its picture",
          linear is not None and linear.width() > 16 and linear.height() > 16)
    check("gamma: starts at 2.2, on the panel and on the overlay",
          panel.gamma_spin.value() == 2.2 and overlay.mirror_gamma == 2.2)
    table = mod.gamma_table(2.2)
    check("gamma: the table lifts the middle and keeps the ends",
          (table[0], table[255], len(table)) == (0, 255, 256) and table[55] == 127, table[55])
    straight = mod.viewport_image(2.2)
    spot = (linear.width() // 2, linear.height() // 2)
    before, after = QtGui.QColor(linear.pixel(*spot)), QtGui.QColor(straight.pixel(*spot))
    check("gamma: it is put on the picture of the viewport",
          straight.size() == linear.size()
          and (after.red(), after.green(), after.blue())
          == (table[before.red()], table[before.green()], table[before.blue()]),
          (before.name(), after.name()))
    # --- the panel's own minus and plus at every number field ---
    spins = [s for s, _m, _p in panel._steppers]
    check("steppers: every number field of the panel has them, Qt's arrows are gone",
          set(spins) == set(panel.div_spins + [panel.gamma_spin])
          and all(s.buttonSymbols() == QtWidgets.QAbstractSpinBox.NoButtons for s in spins)
          and sorted(panel.findChildren(QtWidgets.QAbstractSpinBox), key=id) == sorted(spins, key=id))
    spin, minus, plus = [t for t in panel._steppers if t[0] is panel.gamma_spin][0]
    plus.click()
    up = panel.gamma_spin.value()
    minus.click()
    minus.click()
    check("steppers: plus and minus step the field",
          near(up, 2.3) and near(panel.gamma_spin.value(), 2.1) and near(overlay.mirror_gamma, 2.1),
          (up, panel.gamma_spin.value()))
    plus.click()
    for size in (12, 16):
        panel.set_font_size(size)
        font = QtGui.QFont("Segoe UI")
        font.setPixelSize(size)
        need = QtGui.QFontMetrics(font).boundingRect("8,8").width() + 14    # padding and border
        check("gamma: its field is wide enough for the number at {} px".format(size),
              panel.gamma_spin.width() >= need + 4, (panel.gamma_spin.width(), need))
    panel.set_font_size(12)
    spin, minus, plus = [t for t in panel._steppers if t[0] is panel.gamma_spin][0]
    check("steppers: as tall as their field, with the panel's icons",
          minus.height() == plus.height() == spin.height() and not minus.icon().isNull()
          and not plus.icon().isNull(), (minus.height(), spin.height()))
    before = panel.div_spins[0].value()
    [t for t in panel._steppers if t[0] is panel.div_spins[0]][0][2].click()
    check("steppers: the divisions of the custom grid too",
          panel.div_spins[0].value() == before + 1 and panel.state["divs"][0] == before + 1)
    panel.div_spins[0].setValue(before)
    check("mirror: one row under the crop: both buttons and the gamma",
          panel.mirror_btn.y() == panel.mirror_render_btn.y()
          and abs(spin.parentWidget().y() - panel.mirror_btn.y()) <= 1
          and panel.mirror_btn.height() == spin.height(),
          (panel.mirror_btn.y(), spin.parentWidget().y(), panel.mirror_btn.height(), spin.height()))
    root = panel._root
    card_rows = panel.mirror_btn.parentWidget().layout()
    check("panel: fits its narrowest width, with the scroll bar",
          root.minimumSizeHint().width() <= panel.minimumWidth() - 14 and panel.minimumWidth() == 310,
          (root.minimumSizeHint().width(),
           [root.layout().itemAt(i).minimumSize().width() for i in range(root.layout().count())],
           [card_rows.itemAt(i).minimumSize().width() for i in range(card_rows.count())]))
    check("gamma: only what the panel offers, else 2.2",
          mod.tidy_gamma("1.8") == 1.8 and mod.tidy_gamma(9) == 2.2 and mod.tidy_gamma("x") == 2.2)
    check("mirror: starts off", not overlay.mirror and not panel.mirror_btn.isChecked()
          and overlay._mirror_image is None)
    panel.mirror_btn.click()
    check("mirror: the button switches it on, the overlay is on show for it alone",
          overlay.mirror and panel.mirror_btn.isChecked() and overlay._timer.isActive()
          and panel.status_label.text() == "The viewport is shown mirrored")
    overlay.grab_mirror()
    flipped = overlay._mirror_image
    w, y = straight.width(), straight.height() // 2
    check("mirror: the picture of the viewport is flipped left to right",
          flipped is not None and flipped.size() == straight.size()
          and all(flipped.pixel(x, y) == straight.pixel(w - 1 - x, y) for x in (0, 7, w // 3, w - 1)))
    panel.gamma_spin.setValue(1.0)
    check("gamma: the field sets it, the mirror is taken anew and it is remembered",
          overlay.mirror_gamma == 1.0 and mod.load_text("mirror_gamma") == "1.0"
          and overlay._mirror_image.pixel(w - 1 - spot[0], spot[1]) == linear.pixel(*spot))
    panel.gamma_spin.setValue(2.2)
    panel.set_grid("crop", True)
    panel.set_crop_shift(-1.0, 0.0)
    layer = overlay.crop_layer
    layer.flip = True                   # as the overlay sets it while mirrored
    layer.place(QtCore.QRect(0, 0, 1000, 600), (100.0, 50.0, 800.0, 450.0),
                mod.crop_rect(800.0 / 450.0, 1.0, 0.55, (1.0, 0.0)), (-1.0, 0.0))
    layer.begin(700, 300)
    layer.drag(700 - 138, 300)          # to the left on screen is to the right in the scene
    layer.end()
    check("mirror: the crop is dragged the way it is seen",
          near(panel.state["crop_shift"][0], -1.0 + 138 / 276.25, 0.001), panel.state["crop_shift"])
    layer.flip = False
    panel.set_crop_shift(0.0, 0.0)
    panel.set_grid("crop", False)
    check("mirror: stays on without a grid", overlay.mirror and overlay._timer.isActive())
    panel.all_off()
    check("mirror: All off takes it off too",
          not overlay.mirror and not panel.mirror_btn.isChecked() and overlay._mirror_image is None
          and panel.status_label.text() == "The viewport is shown as it is",
          (overlay.mirror, panel.mirror_btn.isChecked(), panel.status_label.text()))
    check("mirror: it is not kept between sessions", "mirror" not in mod.load_state())

    # --- the rendered picture ---
    image, source = mod.frame_buffer_image()
    check("render mirror: nothing rendered, nothing to show", image is None, (image, source))
    real = mod.frame_buffer_image
    sample = QtGui.QImage(200, 100, QtGui.QImage.Format_RGB32)
    sample.fill(QtGui.QColor("#202020"))
    painter = QtGui.QPainter(sample)
    try:
        painter.fillRect(0, 0, 50, 100, QtGui.QColor("#ff0000"))    # red on the left
    finally:
        painter.end()
    answer = [(sample, "Corona")]
    asked = []

    def fake_buffer(gamma=1.0):
        asked.append(gamma)
        return answer[0]

    mod.frame_buffer_image = fake_buffer
    try:
        panel.mirror_render_btn.click()
        dialog = panel._mirror_dialog
        shown = dialog.view.image()
        check("render mirror: the frame buffer is read with the gamma of the panel",
              asked == [2.2] and dialog.gamma == 2.2, asked)
        panel.gamma_spin.setValue(1.8)
        check("render mirror: another gamma reads it anew",
              asked == [2.2, 1.8] and dialog.gamma == 1.8, asked)
        panel.gamma_spin.setValue(2.2)
        check("render mirror: the frame buffer is shown flipped, the panel stays free",
              dialog.isVisible() and not dialog.isModal() and dialog.flip_btn.isChecked()
              and QtGui.QColor(shown.pixel(190, 50)).red() == 255
              and QtGui.QColor(shown.pixel(10, 50)).red() < 60
              and dialog.caption.text() == "Rendered picture: Corona, 200 x 100", dialog.caption.text())
        dialog.flip_btn.click()
        check("render mirror: and as rendered",
              QtGui.QColor(dialog.view.image().pixel(10, 50)).red() == 255)
        dialog.flip_btn.click()
        dialog.resize(700, 500)
        pump(100)
        dialog.grab().save(os.path.join(OUT, "mirror_render_{}.png".format(YEAR)))
        panel.mirror_render_btn.click()
        check("render mirror: a second click keeps the one window", panel._mirror_dialog is dialog)
        answer[0] = (None, "Corona")
        dialog.refresh()
        check("render mirror: an empty frame buffer is said so",
              dialog.view.image() is None
              and dialog.caption.text() == "Nothing has been rendered yet (Corona).", dialog.caption.text())
        dialog.reject()
        check("render mirror: closed", panel._mirror_dialog is None and not dialog._timer.isActive())
    finally:
        mod.frame_buffer_image = real


def language_checks(mod, panel):
    import ast
    import re

    # --- every text of the panel has both translations ---
    with open(SRC, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read())
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" and node.args \
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            used.add(node.args[0].value)
    for grid in mod.GRIDS:                          # passed to tr() as variables
        used.update((grid[1], grid[4]))
    used.update(focus[1] for focus in mod.FOCUSES)
    used.update(mod.EDGES)
    used.update(mod.FIX_LABELS.values())
    used.update(mod.API_ERRORS.values())
    used.update(("Level", "Correct", "Level camera", "To line", "To point", "Select"))
    check("languages: plenty of texts found in the code", len(used) > 120, len(used))
    for code in ("ru", "uk"):
        table = mod.TR[code]
        missing = sorted(used - set(table))
        extra = sorted(set(table) - used)
        check("languages: {} has every text".format(code), not missing, missing)
        check("languages: {} has no text the panel does not use".format(code), not extra, extra)
        broken = [key for key, value in table.items()
                  if re.findall(r"\{[^}]*\}", key) != re.findall(r"\{[^}]*\}", value)
                  or key.count("\n") != value.count("\n") or not value.strip()]
        check("languages: {} keeps the places for the numbers and names".format(code),
              not broken, broken)
    check("languages: the three on offer", [c for c, _n in mod.UI_LANGUAGES] == ["en", "uk", "ru"])

    # --- switching ---
    bar = panel.titleBarWidget()
    check("languages: the button shows the current one", bar.language_button.text() == "EN")
    grids_on = [i[0] for i in panel.overlay.items]
    main_window = panel.parentWidget()
    for code, words in (("ru", ("Выключить все", "Правило третей", "Камера", "Проверить", "Разобрать")),
                        ("uk", ("Вимкнути всі", "Правило третин", "Камера", "Перевірити", "Розібрати"))):
        panel.set_ui_language(code)
        pump(400)
        panel = mod.composer
        mod.request_review = lambda *a, **k: None
        check("languages: {} - the panel is opened anew, once".format(code),
              mod.LANG == code and panel.titleBarWidget().language_button.text() == code.upper()
              and len(main_window.findChildren(QtWidgets.QDockWidget, mod.OBJECT_NAME)) == 1)
        shown = (panel.off_btn.text(), panel.rows["thirds"]["toggle"].text(),
                 panel.camera_label.parentWidget().findChildren(QtWidgets.QLabel, "heading")[1].text(),
                 panel.frame_btn.text(), panel.review_btn.text())
        check("languages: {} - buttons and headings".format(code), shown == words, shown)
        check("languages: {} - hints of the camera".format(code),
              panel.hints and not any(h["text"].startswith(("Horizon", "Camera", "Lens", "Verticals"))
                                      for h in panel.hints), [h["text"] for h in panel.hints])
        check("languages: {} - the grids stay as they were".format(code),
              [i[0] for i in panel.overlay.items] == grids_on)
        check("languages: {} - the reviews are asked for in the language of the panel".format(code),
              panel.review_language() == {"ru": "Russian", "uk": "Ukrainian"}[code]
              and panel.review is None, panel.review_language())
        panel.frame_btn.click()
        panel.resize(320, 1500)
        pump(200)
        pixmap = QtGui.QPixmap(panel.size())
        panel.render(pixmap, QtCore.QPoint(0, 0))
        pixmap.save(os.path.join(OUT, "panel_{}_{}.png".format(YEAR, code)))
    mod.save_text("review_language", "Spanish")    # left by a version that kept one for all
    check("languages: a choice kept by an older version is not taken over",
          mod.load_language() == "Ukrainian", mod.load_language())
    panel.set_review_language("German")
    check("languages: another language of the reviews is kept for this language of the panel",
          mod.load_language() == "German" and mod.load_text("review_language_uk") == "German",
          mod.load_language())
    panel.set_review_language("Ukrainian")
    panel.set_ui_language("uk")                     # the current one: nothing happens
    pump(200)
    check("languages: choosing the current one keeps the panel", mod.composer is panel)
    panel.set_ui_language("en")
    pump(400)
    panel = mod.composer
    check("languages: back to English",
          mod.LANG == "en" and panel.off_btn.text() == "All off" and panel.review_btn.text() == "Review"
          and panel.review_language() == "English" and panel.review is not None)
    return panel


def draw_sheet(mod, panel, name, width, height):
    """Every grid on a tile of its own, as the overlay paints it."""
    rt.renderWidth, rt.renderHeight = width, height
    tile_w, tile_h = 400, int(400.0 * height / width)
    cols = 3
    rows = int(math.ceil(len(mod.GRIDS) / float(cols)))
    image = QtGui.QImage(cols * (tile_w + 10) + 10, rows * (tile_h + 10) + 10,
                         QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#15171a"))
    painter = QtGui.QPainter(image)
    try:
        overlay = panel.overlay
        for i, grid in enumerate(mod.GRIDS):
            key, color = grid[0], grid[2]
            frame = (10.0 + (i % cols) * (tile_w + 10), 10.0 + (i // cols) * (tile_h + 10),
                     float(tile_w), float(tile_h))
            painter.setOpacity(1.0)
            painter.fillRect(QtCore.QRectF(*frame), QtGui.QColor("#3c4048"))
            overlay.items = [(key, color, 0)]
            overlay.paint(painter, frame)
    finally:
        painter.end()
    image.save(os.path.join(OUT, name))
    return image


try:
    QtCore.QSettings("AD Tools", os.environ["COMPOSER_SETTINGS"]).clear()
    # The checks read the English texts, whatever the language of this Windows.
    QtCore.QSettings("AD Tools", os.environ["COMPOSER_SETTINGS"]).setValue("ui_language", "en")
    # Reviews of the tests are kept apart from the user's.
    os.environ["COMPOSER_CACHE"] = os.path.join(OUT, "reviews_{}.json".format(YEAR))
    if os.path.isfile(os.environ["COMPOSER_CACHE"]):
        os.remove(os.environ["COMPOSER_CACHE"])
    rt.resetMaxFile(rt.name("noPrompt"))
    rt.renderWidth, rt.renderHeight = 1920, 1080

    mod, panel = open_panel(unfold=False)
    check("panel created", panel is not None)
    pump(300)
    panel = section_checks(mod, panel)
    button_checks(mod, panel)
    pump(300)
    geometry_checks(mod)

    check("fit_frame: 16:9 in a 1000 x 1000 viewport",
          mod.fit_frame(1000, 1000) == (0.0, 218.75, 1000.0, 562.5), mod.fit_frame(1000, 1000))
    check("starts with no grid", panel.overlay.items == [] and not panel.overlay.isVisible())
    check("one row for every grid", sorted(panel.rows) == sorted(mod.GRID_KEYS))

    # --- switching grids ---
    panel.rows["thirds"]["toggle"].click()
    pump(200)
    check("click puts the grid on", [i[0] for i in panel.overlay.items] == ["thirds"],
          panel.overlay.items)
    check("safe frame switched on", bool(rt.displaySafeFrames))
    check("status counts the grids", panel.status_label.text().startswith("1 grid"))
    panel.set_grid("spiral", True)
    check("grids keep the order of the list",
          [i[0] for i in panel.overlay.items] == ["thirds", "spiral"])
    check("button follows set_grid", panel.rows["spiral"]["toggle"].isChecked())

    seen = []
    for _ in range(4):
        panel.rows["spiral"]["flip"].click()
        seen.append(panel.state["grids"]["spiral"]["variant"])
    check("flip goes round the four orientations", seen == [1, 2, 3, 0], seen)
    panel.rows["triangle"]["flip"].click()
    check("triangle has two", panel.state["grids"]["triangle"]["variant"] == 1)
    check("grids without orientations have no flip button", panel.rows["thirds"]["flip"] is None)

    panel.set_color("thirds", "#ff0000")
    check("colour reaches the overlay", panel.overlay.items[0][1] == "#ff0000")
    panel.set_divs(2, 7)
    check("divisions reach the overlay", panel.overlay.divs == (2, 7), panel.overlay.divs)
    panel.set_crop("16:9")
    check("crop reaches the overlay", near(panel.overlay.crop, 16.0 / 9.0))
    panel.opacity_slider.setValue(50)
    panel.width_slider.setValue(3)
    check("opacity and width reach the overlay",
          near(panel.overlay.opacity, 0.5) and near(panel.overlay.line_width, 3.0))

    # --- what the overlay paints ---
    image = QtGui.QImage(800, 450, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor("#000000"))
    painter = QtGui.QPainter(image)
    try:
        panel.overlay.opacity = 1.0
        panel.overlay.paint(painter, (0.0, 0.0, 800.0, 450.0))
    finally:
        painter.end()
    pixel = QtGui.QColor(image.pixel(267, 40))      # on the first vertical third
    check("thirds painted in the chosen colour",
          pixel.red() > 150 and pixel.green() < 60, pixel.name())
    check("nothing painted away from the lines",
          QtGui.QColor(image.pixel(200, 40)).name() == "#000000")

    # --- kept between sessions ---
    mod, panel = open_panel()
    pump(300)
    main_window = panel.parentWidget()
    check("one panel after a second start",
          len(main_window.findChildren(QtWidgets.QDockWidget, mod.OBJECT_NAME)) == 1)
    check("grids are remembered",
          [i[0] for i in panel.overlay.items] == ["thirds", "spiral"], panel.overlay.items)
    check("settings are remembered",
          panel.state["grids"]["thirds"]["color"] == "#ff0000" and panel.state["divs"] == [2, 7]
          and panel.state["crop"] == "16:9" and panel.state["opacity"] == 50
          and panel.state["width"] == 3 and panel.state["grids"]["triangle"]["variant"] == 1
          and panel.crop_combo.currentText() == "16:9" and panel.div_spins[1].value() == 7)

    QtCore.QSettings("AD Tools", os.environ["COMPOSER_SETTINGS"]).setValue("state", "{broken")
    check("damaged settings fall back to the defaults", mod.load_state() == mod.default_state())

    camera_checks(mod, panel)
    flip_checks(mod, panel)
    object_checks(mod, panel)
    frame_checks(mod, panel)
    mod, panel = review_checks(mod, panel)
    review_tools_checks(mod, panel)
    crop_checks(mod, panel)
    mirror_checks(mod, panel)
    panel = language_checks(mod, panel)
    main_window = panel.parentWidget()
    panel.resize(320, 1500)
    pump(200)

    # --- pictures ---
    panel.opacity_slider.setValue(100)
    panel.width_slider.setValue(1)
    panel.set_color("thirds", "#ffd60a")
    for mode in ("dark", "light"):
        panel._theme_mode = mode
        panel.apply_theme()
        pump(200)
        pixmap = QtGui.QPixmap(panel.size())
        panel.render(pixmap, QtCore.QPoint(0, 0))
        pixmap.save(os.path.join(OUT, "panel_{}_{}.png".format(YEAR, mode)))
    panel.overlay.line_width = 1.5
    draw_sheet(mod, panel, "grids_{}_landscape.png".format(YEAR), 1920, 1080)
    draw_sheet(mod, panel, "grids_{}_portrait.png".format(YEAR), 1080, 1350)

    # --- collapse, all off, close ---
    height = panel.height()
    panel.toggle_collapsed()
    pump(100)
    check("collapses to the title bar", panel.height() <= 40, panel.height())
    panel.toggle_collapsed()
    pump(100)
    check("expands back", panel.height() == height, (panel.height(), height))

    panel.off_btn.click()
    pump(100)
    check("all off clears the viewport",
          panel.overlay.items == [] and not panel.overlay.isVisible()
          and not any(panel.rows[k]["toggle"].isChecked() for k in mod.GRID_KEYS))
    panel.set_grid("cross", True)
    panel.close()
    pump(300)
    check("closing removes the overlay",
          main_window.findChildren(QtWidgets.QWidget, mod.OVERLAY_NAME) == [])
    check("the grid is still on for the next start",
          mod.load_state()["grids"]["cross"]["on"] is True)
except Exception:
    failed.append("exception")
    log(traceback.format_exc())
log("RESULT: PASSED" if not failed else "RESULT: FAILED ({})".format(", ".join(failed)))
report.close()
