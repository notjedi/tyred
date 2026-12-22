"""tyred enclosure: SSD1306 0.96" OLED + Seeed XIAO ESP32C3 + 2 buttons + LiPo.

Parametric FreeCAD script. Run headless:

    /Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd enclosure_front_buttons.py

Writes STL files (for the slicer) and a STEP assembly (to open in FreeCAD/CAD)
into ./out/. Change the parameters below after measuring your parts.

Coordinates: X = width, Y = height (up when mounted), Z = depth.
The front face is at Z = 0 and the shell is printed face-down on the bed.
"""

import os

import FreeCAD as App
import Part
from FreeCAD import Vector as V

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out",
                   os.path.splitext(os.path.basename(__file__))[0])

# ---------------------------------------------------------------- parameters
# Measure your parts and adjust. Dimensions marked (MEASURE) vary by vendor.

WALL = 2.0  # side wall thickness
FRONT = 2.0  # front wall thickness
COVER = 2.0  # back cover thickness
CORNER_R = 3.0  # outer corner radius (seen from the front); interior = this - WALL
FIT = 0.3  # clearance between parts that slide together

# Layout: the XIAO and battery stack BEHIND the display; only a thin strip
# under the display holds the buttons.
OLED_PCB = (27.3, 27.8, 1.2)  # w, h, thickness (MEASURE)
STRIP_H = 11.0  # button strip height under the display
IN_W = OLED_PCB[0] + 0.7
IN_H = OLED_PCB[1] + 0.5 + STRIP_H
IN_D = 18.0  # display + switches + XIAO + battery, front to back
OUT_W, OUT_H = IN_W + 2 * WALL, IN_H + 2 * WALL
SHELL_D = FRONT + IN_D

# OLED module, 0.96" SSD1306 4-pin I2C clone (MEASURE)
OLED_GLASS = (26.7, 19.3, 1.6)  # w, h, thickness (glass sits against the front wall)
OLED_GLASS_DY = -0.6  # glass centre below PCB centre (header strip is on top)
OLED_HOLES = (23.4, 23.8)  # mounting-hole spacing x, y (2 mm holes)
OLED_TOP_GAP = 0.5  # gap between PCB top edge and interior top wall
VIEW = (23.5, 12.8)  # window opening; active area is ~21.7 x 10.9
VIEW_DY = 0.0  # move the window up/down relative to the glass centre
LENS = (27.0, 16.5, 0.8)  # optional clear lens pocket (0.75 mm PETG/acrylic)

# Buttons: 6x6 mm through-hole tact switches, 5 mm total height
BTN_X = 6.5  # buttons at x = -BTN_X, +BTN_X
BTN_Y = -IN_H / 2 + STRIP_H / 2
BTN_HOLE_D = 6.5  # hole in the front wall
CAP_STEM_D = 6.0  # printed cap stem
CAP_FLANGE_D = 8.0
CAP_FLANGE_T = 1.2
CAP_PROUD = 1.0  # how far the cap sticks out of the front
SW_BODY = (6.0, 6.0, 3.5)
SW_TOTAL_H = 5.0
SW_PIN_PITCH = (6.5, 4.5)  # pin spacing x, y
POST_D = 3.8  # one post between the buttons holds the switch plate (M2 self-tap)

# XIAO ESP32C3 (21 x 17.8, 4.5 mm over the USB-C), USB-C points down,
# behind the switch plate and the lower half of the display
XIAO = (17.8, 21.0, 1.2)
XIAO_Z = 10.5  # PCB front face depth
USB_CUT = (10.5, 4.6)  # width, height of the USB-C opening
USB_Z = XIAO_Z + XIAO[2] + 1.6  # USB-C centre depth

# Battery behind the XIAO: 402030 LiPo standing upright (4 x 20 wide x 30 tall)
BATT = (20.0, 30.0, 4.0)
BATT_Z = XIAO_Z + 4.8

# Slide power switch (SS12D00 style) in the side wall (right side seen from the front)
SLIDE_CUT = (6.0, 2.6)  # slot length (Y), height (Z)
SLIDE_Y, SLIDE_Z = BTN_Y + 4.0, 13.0

# Cover screws: M2 self-tapping into corner bosses
BOSS_D, BOSS_HOLE_D = 4.5, 1.7
SCREW_D, SCREW_HEAD_D = 2.3, 4.0
BOSS_INSET = 2.25  # boss centre distance from the interior walls
BOSS_START_Z_TOP = 8.0  # top bosses start behind the OLED module
BOSS_START_Z_BOT = XIAO_Z - 0.2  # bottom bosses start behind the switch plate
LIP_W, LIP_H = 1.2, 1.5

# GoPro-style 2-finger mount on the cover (fits standard 3-prong mounts)
GP_FINGER_T = 3.0
GP_GAP = 3.2
GP_W = 15.0
GP_HOLE_D = 5.2
GP_HOLE_H = 7.5  # hole centre height above the cover


# ---------------------------------------------------------------- helpers
def rbox(w, h, d, r, z0=0.0, cx=0.0, cy=0.0):
    """Box centred on (cx, cy) from z0 to z0 + d, vertical edges rounded by r."""
    b = Part.makeBox(w, h, d, V(cx - w / 2, cy - h / 2, z0))
    if r > 0:
        edges = [e for e in b.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[1].Point.z) > 1e-6]
        b = b.makeFillet(min(r, w / 2 - 0.01, h / 2 - 0.01), edges)
    return b


def box(w, h, d, cx=0.0, cy=0.0, z0=0.0):
    return Part.makeBox(w, h, d, V(cx - w / 2, cy - h / 2, z0))


def cyl(d, h, cx=0.0, cy=0.0, z0=0.0, axis=V(0, 0, 1)):
    return Part.makeCylinder(d / 2, h, V(cx, cy, z0), axis)


def frustum(w0, h0, w1, h1, z0, z1, cx=0.0, cy=0.0):
    """Rectangular loft: w0 x h0 at z0 to w1 x h1 at z1 (for chamfered windows)."""

    def rect(w, h, z):
        pts = [V(cx - w / 2, cy - h / 2, z), V(cx + w / 2, cy - h / 2, z),
               V(cx + w / 2, cy + h / 2, z), V(cx - w / 2, cy + h / 2, z)]
        return Part.makePolygon(pts + [pts[0]])

    return Part.makeLoft([rect(w0, h0, z0), rect(w1, h1, z1)], True)


def triangle(cx, cy, size, z0, depth, pointing=1):
    """Engraved arrow pointing +x (pointing=1) or -x (-1)."""
    s = size / 2
    pts = [V(cx - s * pointing, cy - s, z0), V(cx + s * pointing, cy, z0),
           V(cx - s * pointing, cy + s, z0)]
    face = Part.Face(Part.makePolygon(pts + [pts[0]]))
    return face.extrude(V(0, 0, depth))


# ---------------------------------------------------------------- layout
top_in = IN_H / 2
oled_cy = top_in - OLED_TOP_GAP - OLED_PCB[1] / 2
glass_cy = oled_cy + OLED_GLASS_DY
view_cy = glass_cy + VIEW_DY
boss_xy = [(sx * (IN_W / 2 - BOSS_INSET), sy * (IN_H / 2 - BOSS_INSET))
           for sx in (-1, 1) for sy in (-1, 1)]
xiao_cy = -IN_H / 2 + XIAO[1] / 2 + 0.3  # USB end touching the bottom wall
sw_back_z = FRONT + CAP_FLANGE_T + 0.2 + SW_TOTAL_H  # back of the switch bodies


# ---------------------------------------------------------------- shell
def make_shell():
    shell = rbox(OUT_W, OUT_H, SHELL_D, CORNER_R)
    cavity = rbox(IN_W, IN_H, IN_D + 1, max(CORNER_R - WALL, 0.5), z0=FRONT)
    shell = shell.cut(cavity)

    # Soft front edge
    front_edges = [e for e in shell.Edges
                   if abs(e.Vertexes[0].Point.z) < 1e-6 and abs(e.Vertexes[-1].Point.z) < 1e-6
                   and e.BoundBox.XLength + e.BoundBox.YLength > 10]
    try:
        shell = shell.makeFillet(0.8, front_edges)
    except Exception:
        pass

    # Display window, chamfered outward, plus a pocket for an optional lens
    lens_z = FRONT - LENS[2]
    win = frustum(VIEW[0] + 2 * lens_z, VIEW[1] + 2 * lens_z, VIEW[0], VIEW[1],
                  -0.01, lens_z + 0.01, cy=view_cy)
    shell = shell.cut(win)
    shell = shell.cut(box(LENS[0], LENS[1], LENS[2] + 0.01, cy=glass_cy, z0=lens_z))

    # OLED standoffs with locating pins (glass sits between them, against the wall)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * OLED_HOLES[0] / 2, oled_cy + sy * OLED_HOLES[1] / 2
            shell = shell.fuse(cyl(3.2, OLED_GLASS[2], x, y, FRONT))
            shell = shell.fuse(cyl(1.7, OLED_GLASS[2] + OLED_PCB[2] + 0.6, x, y, FRONT))

    # Button holes, plus a small engraved dot (left) and arrow (right) between them
    for sx in (-1, 1):
        shell = shell.cut(cyl(BTN_HOLE_D, FRONT + 0.02, sx * BTN_X, BTN_Y, -0.01))

    # One post between the buttons holds the switch plate (M2 self-tap from behind)
    post = cyl(POST_D, sw_back_z - FRONT, 0, BTN_Y, FRONT)
    shell = shell.fuse(post).cut(cyl(1.6, 6, 0, BTN_Y, sw_back_z - 5.9))

    # Corner bosses for the cover. Top ones sit behind the OLED (cone underneath so they
    # print without support); bottom ones start behind the switch plate, which they straddle.
    for x, y in boss_xy:
        z0 = BOSS_START_Z_TOP if y > 0 else BOSS_START_Z_BOT
        boss = cyl(BOSS_D, SHELL_D - z0, x, y, z0)
        # Block from the boss centre into the corner, so the boss is part of the walls
        sx, sy = (1 if x > 0 else -1), (1 if y > 0 else -1)
        web = Part.makeBox(BOSS_INSET + WALL / 2, BOSS_INSET + WALL / 2, SHELL_D - z0,
                           V(min(x, x + sx * (BOSS_INSET + WALL / 2)),
                             min(y, y + sy * (BOSS_INSET + WALL / 2)), z0))
        shell = shell.fuse(boss).fuse(web)
        if y > 0:
            shell = shell.fuse(Part.makeCone(0.01, BOSS_D / 2, 2.5, V(x, y, z0 - 2.5)))
        shell = shell.cut(cyl(BOSS_HOLE_D, 8.0, x, y, SHELL_D - 7.99))

    # USB-C opening in the bottom wall
    shell = shell.cut(box(USB_CUT[0], WALL + 2, USB_CUT[1], cy=-OUT_H / 2 + WALL / 2,
                          z0=USB_Z - USB_CUT[1] / 2))
    # Slide-switch slot in the left wall
    slot = Part.makeBox(WALL + 2, SLIDE_CUT[0], SLIDE_CUT[1],
                        V(-OUT_W / 2 - 1, SLIDE_Y - SLIDE_CUT[0] / 2, SLIDE_Z - SLIDE_CUT[1] / 2))
    shell = shell.cut(slot)
    return shell.removeSplitter()


# ---------------------------------------------------------------- cover
def make_cover():
    z0 = SHELL_D  # cover sits on the shell rim
    cover = rbox(OUT_W, OUT_H, COVER, CORNER_R, z0=z0)

    # Lip that drops into the shell, keeps it aligned and blocks splashes
    lw, lh = IN_W - 2 * FIT, IN_H - 2 * FIT
    lip = rbox(lw, lh, LIP_H, max(CORNER_R - WALL - FIT, 0.5), z0=z0 - LIP_H)
    lip = lip.cut(rbox(lw - 2 * LIP_W, lh - 2 * LIP_W, LIP_H + 1,
                       max(CORNER_R - WALL - FIT - LIP_W, 0.5), z0=z0 - LIP_H - 0.5))
    for x, y in boss_xy:  # clear the bosses and their corner webs
        lip = lip.cut(cyl(BOSS_D + 2 * FIT, LIP_H + 1, x, y, z0 - LIP_H - 0.5))
        lip = lip.cut(box(2 * (BOSS_INSET + WALL), 2 * (BOSS_INSET + WALL), LIP_H + 1,
                          x + (BOSS_INSET if x > 0 else -BOSS_INSET),
                          y + (BOSS_INSET if y > 0 else -BOSS_INSET), z0 - LIP_H - 0.5))
    lip = lip.cut(box(USB_CUT[0] + 2, 6, LIP_H + 1, cy=-IN_H / 2, z0=z0 - LIP_H - 0.5))
    cover = cover.fuse(lip)

    # Countersunk screw holes
    for x, y in boss_xy:
        cover = cover.cut(cyl(SCREW_D, COVER + LIP_H + 1, x, y, z0 - LIP_H - 0.5))
        cover = cover.cut(Part.makeCone(SCREW_D / 2, SCREW_HEAD_D / 2, 1.2,
                                        V(x, y, z0 + COVER - 1.2)))
        cover = cover.cut(cyl(SCREW_HEAD_D, 1, x, y, z0 + COVER - 0.01))

    # GoPro fingers: rounded plates with a 5 mm bolt hole along X
    top = z0 + COVER
    for sx in (-1, 1):
        x0 = sx * (GP_GAP / 2 + GP_FINGER_T / 2) - GP_FINGER_T / 2
        plate = Part.makeBox(GP_FINGER_T, GP_W, GP_HOLE_H, V(x0, -GP_W / 2, top))
        disc = cyl(GP_W, GP_FINGER_T, 0, 0, 0, axis=V(1, 0, 0))
        disc.translate(V(x0, 0, top + GP_HOLE_H))
        finger = plate.fuse(disc)
        hole = cyl(GP_HOLE_D, GP_FINGER_T + 2, 0, 0, 0, axis=V(1, 0, 0))
        hole.translate(V(x0 - 1, 0, top + GP_HOLE_H))
        cover = cover.fuse(finger.cut(hole))
    # Fillet-like base pad so the fingers don't snap off
    pad = rbox(GP_GAP + 2 * GP_FINGER_T + 4, GP_W + 4, 1.2, 2.0, z0=top - 0.01)
    cover = cover.fuse(pad)
    return cover.removeSplitter()


# ---------------------------------------------------------------- small parts
def make_cap(x):
    """Button cap, printed flange-down. Positioned in the assembly."""
    stem_len = FRONT + CAP_PROUD
    flange = cyl(CAP_FLANGE_D, CAP_FLANGE_T, x, BTN_Y, FRONT)
    stem = cyl(CAP_STEM_D, stem_len, x, BTN_Y, -CAP_PROUD)
    cap = flange.fuse(stem)
    # Dome-ish top: small chamfer on the outer edge
    try:
        e = [ed for ed in cap.Edges if abs(ed.BoundBox.ZMin + CAP_PROUD) < 1e-6
             and ed.BoundBox.XLength > CAP_STEM_D - 0.1]
        cap = cap.makeChamfer(0.5, e)
    except Exception:
        pass
    return cap


def make_switch_plate():
    """Plate behind the buttons that holds both tact switches; one screw into the post."""
    w = IN_W - 2 * FIT
    plate = rbox(w, STRIP_H - 1.0, 1.6, 1.0, z0=sw_back_z, cy=BTN_Y)
    plate = plate.cut(cyl(SCREW_D, 3, 0, BTN_Y, sw_back_z - 0.5))
    for sx in (-1, 1):
        for px in (-1, 1):
            for py in (-1, 1):
                plate = plate.cut(cyl(1.2, 3, sx * BTN_X + px * SW_PIN_PITCH[0] / 2,
                                      BTN_Y + py * SW_PIN_PITCH[1] / 2, sw_back_z - 0.5))
    return plate


# ---------------------------------------------------------------- dummy parts (fit check only)
def make_dummies():
    parts = {}
    z = FRONT
    parts["oled_glass"] = box(*OLED_GLASS[:2], OLED_GLASS[2], cy=glass_cy, z0=z)
    parts["oled_pcb"] = box(*OLED_PCB[:2], OLED_PCB[2], cy=oled_cy, z0=z + OLED_GLASS[2])
    for sx in (-1, 1):
        parts[f"switch_{sx}"] = box(*SW_BODY[:2], SW_BODY[2], sx * BTN_X, BTN_Y,
                                    sw_back_z - SW_BODY[2])
    parts["xiao"] = box(*XIAO[:2], XIAO[2], cy=xiao_cy, z0=XIAO_Z)
    parts["usb_c"] = box(9.0, 7.5, 3.2, cy=-IN_H / 2 + 3.4, z0=XIAO_Z + XIAO[2])
    parts["battery"] = box(BATT[0], BATT[1], BATT[2], cy=0, z0=BATT_Z)
    # Wires and solder joints on the OLED back (keep the XIAO clear of them)
    parts["oled_wires"] = box(12.0, 3.0, 2.0, cy=oled_cy + OLED_PCB[1] / 2 - 2.0,
                              z0=FRONT + OLED_GLASS[2] + OLED_PCB[2])
    return parts


# ---------------------------------------------------------------- build + export
def main():
    os.makedirs(OUT, exist_ok=True)
    shell = make_shell()
    cover = make_cover()
    caps = [make_cap(-BTN_X), make_cap(BTN_X)]
    plate = make_switch_plate()
    dummies = make_dummies()

    # Interference check against the printed parts
    printed = {"shell": shell, "cover": cover, "switch_plate": plate,
               "cap_l": caps[0], "cap_r": caps[1]}
    problems = []
    for dn, d in dummies.items():
        for pn, p in printed.items():
            v = d.common(p).Volume
            if v > 0.05 and not (dn == "oled_pcb" and pn == "shell"):  # pins in holes
                problems.append(f"{dn} overlaps {pn}: {v:.2f} mm^3")
    names = list(printed)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = printed[a].common(printed[b]).Volume
            if v > 0.05:
                problems.append(f"{a} overlaps {b}: {v:.2f} mm^3")
    for n, p in printed.items():
        if len(p.Solids) != 1 or not p.isValid():
            problems.append(f"{n}: {len(p.Solids)} solids, valid={p.isValid()}")
    print("interference:", "none" if not problems else "\n  " + "\n  ".join(problems))

    # Print-ready STLs, each moved to its printing orientation
    def export(shape, name, flip=False):
        s = shape.copy()
        if flip:
            s.rotate(V(0, 0, 0), V(1, 0, 0), 180)
        bb = s.BoundBox
        s.translate(V(-bb.Center.x, -bb.Center.y, -bb.ZMin))
        mesh_path = os.path.join(OUT, name + ".stl")
        s.exportStl(mesh_path)
        print(f"{name}: {bb.XLength:.1f} x {bb.YLength:.1f} x {bb.ZLength:.1f} mm -> {mesh_path}")

    export(shell, "shell")  # face-down
    export(cover, "cover")  # fingers up
    export(caps[0], "button_cap", flip=True)  # flange down (print 2)
    export(plate, "switch_plate")

    # Assembly STEP + per-part STLs in place (for renders)
    doc = App.newDocument("tyred")
    for name, shp in {**printed, **dummies}.items():
        doc.addObject("Part::Feature", name).Shape = shp
        shp.exportStl(os.path.join(OUT, f"asm_{name}.stl"))
    doc.recompute()
    Part.export(list(doc.Objects), os.path.join(OUT, "tyred_assembly.step"))
    doc.saveAs(os.path.join(OUT, "tyred_assembly.FCStd"))
    print("assembly written")


main()
