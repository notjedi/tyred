"""tyred enclosure, variant B: buttons on the top edge, thinnest stack.

SSD1306 0.96" OLED + Seeed XIAO ESP32C3 + 2 tact switches + LiPo.
The front is only the display. The XIAO sits right behind the display, the battery
behind the XIAO. Two 6x6 mm tact switches with tall actuators poke through the top wall.

    /Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd enclosure_top_buttons.py

Writes STLs + a STEP assembly into ./out/enclosure_top_buttons/.

Coordinates: X = width, Y = height (up when mounted), Z = depth.
The front face is at Z = 0 and the shell is printed face-down on the bed.
"""

import os

import sys

import FreeCAD as App
import Part
from FreeCAD import Vector as V

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts import BATTERY, OLED, SLIDE, TACT, v  # noqa: E402  sizes of the bought parts
from parts import XIAO as XIAO_PART  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out",
                   os.path.splitext(os.path.basename(__file__))[0])

# ---------------------------------------------------------------- parameters
WALL = 2.0
FRONT = 2.0
COVER = 1.6
CORNER_R = 3.0  # interior corner radius = CORNER_R - WALL
FIT = 0.3

# OLED module, 0.96" SSD1306 4-pin I2C clone (MEASURE)
OLED_PCB = (v(OLED, "board_w"), v(OLED, "board_h"), v(OLED, "board_t"))
OLED_GLASS = (v(OLED, "glass_w"), v(OLED, "glass_h"), v(OLED, "glass_t"))
OLED_HOLES = (v(OLED, "hole_x"), v(OLED, "hole_y"))
OLED_HOLE_D = v(OLED, "hole_d")  # mounting hole diameter
OLED_PIN_D = OLED_HOLE_D - 0.4  # printed pin that goes through each hole
OLED_STANDOFF_D = OLED_PIN_D + 1.0  # shoulder the board rests on
OLED_TOP_GAP = 0.5
VIEW = (v(OLED, "active_w") + 1.8, v(OLED, "active_h") + 1.9)  # window: lit area + margin
# The glass (the raised part of the display) sits in a pocket in the front wall: it
# locates the display and brings the screen closer to the front. No acrylic lens.
GLASS_POCKET = 0.8  # pocket depth; the wall in front of the glass is FRONT - this
GLASS_FIT = 0.3  # gap around the glass in its pocket
GLASS_Z = FRONT - GLASS_POCKET  # front face of the glass
WIRE_GAP = 2.2  # room behind the OLED for trimmed pins and solder joints

# Tall enough for the OLED, and for the XIAO below the two button switches
IN_H = max(OLED_PCB[1] + 0.5, 28.3)  # the battery can raise this further, below
OLED_BACK_Z = GLASS_Z + OLED_GLASS[2] + OLED_PCB[2]

# Top buttons: 6x6x5 mm tact switches (sizes in parts.py, measured with calipers).
# The short stem does not reach through the wall, so a printed cap (flange inside,
# shaft through the wall) sits on each stem.
SW_BODY = (v(TACT, "body_w"), v(TACT, "body_d"), v(TACT, "body_h"))  # x, z, height (to the top wall)
SW_STEM_D, SW_TOTAL_H = v(TACT, "stem_d"), v(TACT, "total_h")
SW_LEG_X, SW_LEG_Z = v(TACT, "leg_pitch_across") / 2, v(TACT, "leg_pitch_along") / 2
SW_LEG_DROP = v(TACT, "leg_drop") + 0.2  # the legs stay straight and hang below the body
BTN_X = 9.25  # switches at x = +-BTN_X (clear of the OLED header pins in the middle)
# Inner frame: a separate printed part between the OLED and the XIAO. It holds the OLED
# on its pins, carries the XIAO and the two tact switches, and is clamped by the cover.
FRAME_GAP = 0.25  # to the cavity walls
FRAME_Z0 = OLED_BACK_Z + 0.15  # front face, just behind the OLED board
POCKET_FLOOR = 0.5  # frame floor in front of each tact switch
BTN_Z = FRAME_Z0 + POCKET_FLOOR + 0.05 + SW_BODY[1] / 2  # switch centre depth
CAP_D, CAP_FLANGE_D, CAP_FLANGE_T, CAP_OUT = 4.6, 6.0, 0.8, 1.5  # CAP_OUT: above the wall
CAP_SOCKET = 1.0  # the cap's wide end has a socket this deep that fits over the switch stem,
# so the cap cannot shift sideways on the switch
CAP_EDGE_R = 0.7  # rounding on the cap's top edge, the part your finger touches
BTN_HOLE_D = CAP_D + 0.4
SW_TOP_Y_GAP = 0.1 + CAP_FLANGE_T + 0.1  # wall inner face -> stem tip (flange + 2 gaps)
RAIL_T = 1.0  # frame rails each side of the switch body
LEG_BAY = 1.0  # height above the switch seat left open where the legs leave the body
LEDGE_T = 1.2  # thickness of the ledge each switch body stands on
LEG_SLOT = (SW_BODY[0] / 2 - 0.15, SW_LEG_X + 0.95)  # leg slot, from - to (off the switch centre)
WIRE_SIDE = 1.5  # gap left and right of the XIAO for wires to pass from back to front

# XIAO ESP32C3 behind the display, USB-C down. Sizes from Seeed's STEP model
# (models/xiao_esp32c3.step): PCB 21 x 17.8 x 1.0, 4.21 tall over the USB-C,
# which overhangs the board edge by 1.5 mm.
XIAO = (v(XIAO_PART, "board_w"), v(XIAO_PART, "board_l"), v(XIAO_PART, "board_t"))
XIAO_STEP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "xiao_esp32c3.step")
XIAO_Z = OLED_BACK_Z + WIRE_GAP
XIAO_USB_TOP = v(XIAO_PART, "total_h")  # USB-C shell top above the board's underside
XIAO_TALL = XIAO_USB_TOP + 0.09  # PCB + USB-C, with a little margin
USB_CUT = (v(XIAO_PART, "usb_w") + 1.5, 5.0)  # opening width: the USB-C shell + 0.75 each side
USB_CX = v(XIAO_PART, "usb_off")  # USB-C centre off the board's centre line
# The opening starts 0.5 mm in front of the USB-C shell; it is a notch
USB_Z0 = XIAO_Z + v(XIAO_PART, "total_h") - v(XIAO_PART, "usb_h") - 0.5
# open to the back rim, so the XIAO drops straight in. A tooth on the cover closes it.

# Slide power switch in the left wall (sizes in parts.py). Its knob pokes out through
# the wall; its 3 solder lugs point at the XIAO and sit midway between the XIAO's pads
# and the battery.
SLIDE_FLANGE = (v(SLIDE, "plate_l"), v(SLIDE, "plate_w"), v(SLIDE, "plate_t"))  # y, z, x
SLIDE_BODY = (v(SLIDE, "body_l"), v(SLIDE, "body_w"),
              v(SLIDE, "height") - v(SLIDE, "plate_t"))  # y, z, height into the case (x)
SLIDE_KNOB = (v(SLIDE, "knob_l"), v(SLIDE, "knob_w"), v(SLIDE, "knob_h"))  # y, z, reach (x)
SLIDE_LUG = (v(SLIDE, "lug_l"), v(SLIDE, "lug_w"), v(SLIDE, "lug_t"), v(SLIDE, "lug_pitch"))
SLIDE_TRAVEL = v(SLIDE, "travel")
SLIDE_GAP = 1.0  # between the switch body and the XIAO's edge: wires pass here

# Wide enough for the slide switch beside the XIAO
IN_W = max(OLED_PCB[0] + 0.7,
           2 * (XIAO[0] / 2 + SLIDE_GAP + SLIDE_BODY[2] + SLIDE_FLANGE[2]))
OUT_W, OUT_H = IN_W + 2 * WALL, IN_H + 2 * WALL

# Battery behind the XIAO. Must fit inside 28 x 28 mm: 402025 (4 x 20 x 25 mm)
BATT = (v(BATTERY, "width"), v(BATTERY, "length"), v(BATTERY, "thick"))
BATT_CX = 0.4  # nudged right, clear of the slide switch body
BATT_BAR_T = 1.2  # thickness of the two bars on the cover that hold the battery sideways
BATT_Z = XIAO_Z + XIAO_TALL + 0.3

# The battery stands inside the cover's lip, so the cavity must be tall enough for it
IN_H = max(IN_H, BATT[1] + 2 * (FIT + 1.2) + 0.3)
OUT_H = IN_H + 2 * WALL
IN_D = BATT_Z + BATT[2] + 0.3 - FRONT
SHELL_D = FRONT + IN_D

# Slide power switch slot in the side wall: knob size + travel + clearance.
# SLIDE_Y keeps the flange clear of the screw boss and the body clear of the left button.
SLIDE_CUT = (SLIDE_KNOB[0] + SLIDE_TRAVEL + 0.4, SLIDE_KNOB[1] + 0.4)
# SLIDE_Z puts the lugs midway between the XIAO's pads and the battery.
SLIDE_Y, SLIDE_Z = 0.6, (XIAO_Z + XIAO[2] + BATT_Z) / 2

# Cover: hooks under the top wall, 2 screws into the bottom corner bosses
BOSS_D, BOSS_HOLE_D = 4.0, 1.7
SCREW_D, SCREW_HEAD_D = 2.3, 4.0
BOSS_INSET = 2.0
BOSS_START_Z = OLED_BACK_Z + 2.7
LIP_W, LIP_H = 1.2, 1.5
HOOK_W, HOOK_T, HOOK_REACH = 8.0, 0.8, 1.0  # tab on the cover that tucks under the top wall

# GoPro-style 2-finger mount on the back. Off: handheld, flat back.
GOPRO_MOUNT = False
BACK_EDGE_R = 0.8  # rounded back edge, nicer in the hand
GP_FINGER_T, GP_GAP, GP_W, GP_HOLE_D, GP_HOLE_H = 3.0, 3.2, 15.0, 5.2, 7.5

# Keyring lug on the top-right corner (away from the slide switch on the left).
# Flush with the front face, so it prints flat on the bed with the shell.
KEYRING = True
# "corner" or "top" (centre of the top edge, between the buttons; hangs straight).
# Draft: KEYRING_POS=top freecadcmd enclosure_top_buttons.py -> out/enclosure_top_buttons_lug_top/
KEYRING_POS = os.environ.get("KEYRING_POS", "corner")
if KEYRING_POS != "corner":
    OUT += "_lug_" + KEYRING_POS
LUG_D, LUG_HOLE_D, LUG_T = 6.5, 2.8, 3.0  # lug width, split-ring hole, thickness
LUG_REACH = CORNER_R + 0.5 + LUG_HOLE_D / 2  # corner-arc centre to hole centre
LUG_TOP_REACH = 1.0 + LUG_HOLE_D / 2  # top surface to hole centre (top position)


# ---------------------------------------------------------------- helpers
def rbox(w, h, d, r, z0=0.0, cx=0.0, cy=0.0):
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
    def rect(w, h, z):
        pts = [V(cx - w / 2, cy - h / 2, z), V(cx + w / 2, cy - h / 2, z),
               V(cx + w / 2, cy + h / 2, z), V(cx - w / 2, cy + h / 2, z)]
        return Part.makePolygon(pts + [pts[0]])

    return Part.makeLoft([rect(w0, h0, z0), rect(w1, h1, z1)], True)


# ---------------------------------------------------------------- layout
top_in = IN_H / 2
oled_top = top_in - OLED_TOP_GAP  # the board's header edge, at the top
oled_cy = oled_top - OLED_PCB[1] / 2
glass_top = oled_top - v(OLED, "glass_top")
glass_cy = glass_top - OLED_GLASS[1] / 2
view_cy = glass_top - v(OLED, "active_top") - v(OLED, "active_h") / 2  # centre of the lit area
oled_hole_ys = (oled_top - v(OLED, "hole_top"), oled_top - v(OLED, "hole_top") - OLED_HOLES[1])
boss_xy = [(sx * (IN_W / 2 - BOSS_INSET), -(IN_H / 2 - BOSS_INSET)) for sx in (-1, 1)]
xiao_cy = -IN_H / 2 + XIAO[1] / 2 + 0.1
xiao_top, xiao_bot = xiao_cy + XIAO[1] / 2, xiao_cy - XIAO[1] / 2
frame_x, frame_y = IN_W / 2 - FRAME_GAP, IN_H / 2 - FRAME_GAP
batt_cy = 0.0  # centred: clears the cover lip top and bottom
hook_z0 = SHELL_D - LIP_H  # the hook sits at the bottom of the cover lip
sw_body_top = top_in - SW_TOP_Y_GAP - (SW_TOTAL_H - SW_BODY[2])  # tact switch body top (y)
sw_seat = sw_body_top - SW_BODY[2]  # the frame ledge the switch body stands on
usb_tooth_z = XIAO_Z + XIAO_USB_TOP + 0.1  # cover tooth stops just behind the USB-C shell
# Wire room in the frame: a window under the XIAO, and a centre channel up to the OLED header
win_top, win_bot = xiao_top - 1.5, xiao_bot + 1.5
win_half = XIAO[0] / 2 + WIRE_SIDE
chan = BTN_X - SW_BODY[0] / 2 - 0.15 - RAIL_T - 0.1
bay_half = LEG_SLOT[1]  # leg bay half-width
win_side_bot = boss_xy[0][1] + BOSS_D / 2 + 0.8  # the wide part of the window ends above the bosses
slide_x0 = -IN_W / 2  # flange against the inner face of the left wall
slide_top, slide_bot = SLIDE_Y + SLIDE_FLANGE[0] / 2, SLIDE_Y - SLIDE_FLANGE[0] / 2
# y ranges where the cover's fingers press the plate ends (clear of the frame's pocket)
slide_press_y = [(SLIDE_Y + SLIDE_BODY[0] / 2 + 0.5, slide_top - 0.2),
                 (slide_bot + 0.2, SLIDE_Y - SLIDE_BODY[0] / 2 - 0.5)]


# ---------------------------------------------------------------- shell
def make_shell():
    shell = rbox(OUT_W, OUT_H, SHELL_D, CORNER_R)
    shell = shell.cut(rbox(IN_W, IN_H, IN_D + 1, max(CORNER_R - WALL, 0.5), z0=FRONT))

    front_edges = [e for e in shell.Edges
                   if abs(e.Vertexes[0].Point.z) < 1e-6 and abs(e.Vertexes[-1].Point.z) < 1e-6
                   and e.BoundBox.XLength + e.BoundBox.YLength > 10]
    try:
        shell = shell.makeFillet(0.8, front_edges)
    except Exception:
        pass

    # Display window + lens pocket
    # Window through the wall in front of the glass, flared towards the outside
    shell = shell.cut(frustum(VIEW[0] + 2 * GLASS_Z, VIEW[1] + 2 * GLASS_Z, VIEW[0], VIEW[1],
                              -0.01, GLASS_Z + 0.01, cy=view_cy))
    # Pocket the glass sits in
    shell = shell.cut(box(OLED_GLASS[0] + 2 * GLASS_FIT, OLED_GLASS[1] + 2 * GLASS_FIT,
                          GLASS_POCKET + 0.01, cy=glass_cy, z0=GLASS_Z))

    # OLED standoffs + locating pins
    for sx in (-1, 1):
        for y in oled_hole_ys:
            x = sx * OLED_HOLES[0] / 2
            # Shoulder under the board, trimmed where the glass is
            standoff = cyl(OLED_STANDOFF_D, OLED_BACK_Z - OLED_PCB[2] - FRONT, x, y, FRONT)
            standoff = standoff.cut(box(OLED_GLASS[0] + 0.5, OLED_GLASS[1] + 0.5, OLED_GLASS[2] + 1,
                                        cy=glass_cy, z0=FRONT + 0.01))
            shell = shell.fuse(standoff)
            shell = shell.fuse(cyl(OLED_PIN_D, OLED_BACK_Z + 0.1 - FRONT, x, y, FRONT))

    # Top buttons: cap holes through the top wall. The switches sit in the inner frame.
    for sx in (-1, 1):
        hole = cyl(BTN_HOLE_D, WALL + 2, 0, 0, 0, axis=V(0, 1, 0))
        hole.translate(V(sx * BTN_X, top_in - 1, BTN_Z))
        shell = shell.cut(hole)

    # Bottom corner bosses for the 2 cover screws (cone underneath: no supports)
    for x, y in boss_xy:
        boss = cyl(BOSS_D, SHELL_D - BOSS_START_Z, x, y, BOSS_START_Z)
        sx = 1 if x > 0 else -1
        web = Part.makeBox(BOSS_INSET + WALL / 2, BOSS_INSET + WALL / 2, SHELL_D - BOSS_START_Z,
                           V(min(x, x + sx * (BOSS_INSET + WALL / 2)),
                             y - (BOSS_INSET + WALL / 2), BOSS_START_Z))
        cone = Part.makeCone(0.01, BOSS_D / 2, 2.0, V(x, y, BOSS_START_Z - 2.0))
        shell = shell.fuse(boss).fuse(web).fuse(cone)
        shell = shell.cut(cyl(BOSS_HOLE_D, 7.0, x, y, SHELL_D - 6.99))

    # Groove under the top wall for the cover hook
    shell = shell.cut(box(HOOK_W + 1.0, HOOK_REACH + 0.4, HOOK_T + 0.5,
                          cy=top_in + (HOOK_REACH + 0.4) / 2 - 0.01, z0=hook_z0 - 0.25))

    # USB-C notch (bottom, open to the back rim) and slide switch slot (side)
    shell = shell.cut(box(USB_CUT[0], WALL + 2, SHELL_D, cx=USB_CX, cy=-OUT_H / 2 + WALL / 2,
                          z0=USB_Z0))
    shell = shell.cut(Part.makeBox(WALL + 2, SLIDE_CUT[0], SLIDE_CUT[1],
                                   V(-OUT_W / 2 - 1, SLIDE_Y - SLIDE_CUT[0] / 2,
                                     SLIDE_Z - SLIDE_CUT[1] / 2)))

    # Keyring lug: a rounded tab sticking out of the corner at 45 degrees
    if KEYRING and KEYRING_POS == "top":
        # Flat tab rising out of the top wall, centred between the buttons (x = 0) and
        # centred in the closed case's depth. The hole runs front-to-back (along z).
        # Printed face-down the tab is a ledge in mid-air: enable supports under it.
        start = OUT_H / 2 - 1.0  # begin inside the top wall, never in the cavity
        hole_y = OUT_H / 2 + LUG_TOP_REACH
        z0 = (SHELL_D + COVER) / 2 - LUG_T / 2
        fin = box(LUG_D, hole_y - start, LUG_T, 0, (start + hole_y) / 2, z0)
        fin = fin.fuse(cyl(LUG_D, LUG_T, 0, hole_y, z0))
        fin = fin.cut(cyl(LUG_HOLE_D, LUG_T + 2, 0, hole_y, z0 - 1))
        shell = shell.fuse(fin)
        # Re-cut the cover-hook groove in case the fin's base filled part of it
        shell = shell.cut(box(HOOK_W + 1.0, HOOK_REACH + 0.4, HOOK_T + 0.5,
                              cy=top_in + (HOOK_REACH + 0.4) / 2 - 0.01, z0=hook_z0 - 0.25))
    elif KEYRING:
        cx, cy = OUT_W / 2 - CORNER_R, OUT_H / 2 - CORNER_R  # corner arc centre
        start = 1.5  # begin inside the corner wall, never in the cavity
        arm = Part.makeBox(LUG_REACH - start, LUG_D, LUG_T, V(start, -LUG_D / 2, 0))
        arm = arm.fuse(cyl(LUG_D, LUG_T, LUG_REACH, 0, 0))
        arm = arm.cut(cyl(LUG_HOLE_D, LUG_T + 2, LUG_REACH, 0, -1))
        arm.rotate(V(0, 0, 0), V(0, 0, 1), 45)
        arm.translate(V(cx, cy, 0))
        shell = shell.fuse(arm)
    return shell.removeSplitter()


# ---------------------------------------------------------------- cover
def make_cover():
    z0 = SHELL_D
    cover = rbox(OUT_W, OUT_H, COVER, CORNER_R, z0=z0)
    back_edges = [e for e in cover.Edges
                  if abs(e.BoundBox.ZMin - (z0 + COVER)) < 1e-6
                  and abs(e.BoundBox.ZMax - (z0 + COVER)) < 1e-6]
    try:
        cover = cover.makeFillet(BACK_EDGE_R, back_edges)
    except Exception:
        pass

    lw, lh = IN_W - 2 * FIT, IN_H - 2 * FIT
    lip = rbox(lw, lh, LIP_H, max(CORNER_R - WALL - FIT, 0.5), z0=z0 - LIP_H)
    lip = lip.cut(rbox(lw - 2 * LIP_W, lh - 2 * LIP_W, LIP_H + 1,
                       max(CORNER_R - WALL - FIT - LIP_W, 0.5), z0=z0 - LIP_H - 0.5))
    for x, y in boss_xy:
        lip = lip.cut(cyl(BOSS_D + 2 * FIT, LIP_H + 1, x, y, z0 - LIP_H - 0.5))
        lip = lip.cut(box(2 * (BOSS_INSET + WALL), 2 * (BOSS_INSET + WALL), LIP_H + 1,
                          x + (BOSS_INSET if x > 0 else -BOSS_INSET), y - BOSS_INSET,
                          z0 - LIP_H - 0.5))
    lip = lip.cut(box(USB_CUT[0] + 2, 6, LIP_H + 1, cx=USB_CX, cy=-IN_H / 2, z0=z0 - LIP_H - 0.5))
    # Clear the frame's switch pockets and legs at the top
    for sx in (-1, 1):
        lip = lip.cut(box(SW_BODY[0] + 2 * RAIL_T + 1.5, 6, LIP_H + 1, sx * BTN_X, top_in,
                          z0 - LIP_H - 0.5))
    cover = cover.fuse(lip)

    # Tooth: fills the USB notch in the bottom wall and stops just behind the USB-C
    # shell, so the XIAO cannot lift off the frame.
    tw = USB_CUT[0] - 0.4
    tooth = Part.makeBox(tw, WALL + FIT + LIP_W, z0 - usb_tooth_z,
                         V(USB_CX - tw / 2, -OUT_H / 2, usb_tooth_z))
    cover = cover.fuse(tooth)

    # Battery side bars: one each side of the battery, most of its thickness tall
    bar_h = BATT[2] - 1.5
    for sx in (-1, 1):
        cover = cover.fuse(box(BATT_BAR_T, BATT[1] * 0.65, bar_h,
                               BATT_CX + sx * (BATT[0] / 2 + 0.3 + BATT_BAR_T / 2), batt_cy,
                               z0 - bar_h))

    # Slide switch pressers: two fingers that hold the ends of its mounting plate
    # against the left wall once the cover is on.
    px0 = slide_x0 + SLIDE_FLANGE[2] + 0.1
    for y0, y1 in slide_press_y:
        cover = cover.fuse(Part.makeBox(0.9, y1 - y0, z0 - (XIAO_Z + 0.1),
                                        V(px0, y0, XIAO_Z + 0.1)))

    # Hook: tab at the top that tucks into the groove under the top wall.
    # Fit: tilt the cover, slide the hook in, swing it shut, screw the bottom.
    hook = box(HOOK_W, HOOK_REACH + LIP_W + FIT, HOOK_T,
               cy=top_in - FIT - LIP_W + (HOOK_REACH + LIP_W + FIT) / 2, z0=hook_z0)
    stem = box(HOOK_W, LIP_W, LIP_H, cy=top_in - FIT - LIP_W / 2, z0=hook_z0)
    cover = cover.fuse(hook).fuse(stem)

    for x, y in boss_xy:
        cover = cover.cut(cyl(SCREW_D, COVER + LIP_H + 1, x, y, z0 - LIP_H - 0.5))
        cover = cover.cut(Part.makeCone(SCREW_D / 2, SCREW_HEAD_D / 2, 1.0,
                                        V(x, y, z0 + COVER - 1.0)))
        cover = cover.cut(cyl(SCREW_HEAD_D, 1, x, y, z0 + COVER - 0.01))

    if not GOPRO_MOUNT:
        return cover.removeSplitter()

    top = z0 + COVER
    for sx in (-1, 1):
        x0 = sx * (GP_GAP / 2 + GP_FINGER_T / 2) - GP_FINGER_T / 2
        plate = Part.makeBox(GP_FINGER_T, GP_W, GP_HOLE_H, V(x0, -GP_W / 2, top))
        disc = cyl(GP_W, GP_FINGER_T, 0, 0, 0, axis=V(1, 0, 0))
        disc.translate(V(x0, 0, top + GP_HOLE_H))
        hole = cyl(GP_HOLE_D, GP_FINGER_T + 2, 0, 0, 0, axis=V(1, 0, 0))
        hole.translate(V(x0 - 1, 0, top + GP_HOLE_H))
        cover = cover.fuse(plate.fuse(disc).cut(hole))
    cover = cover.fuse(rbox(GP_GAP + 2 * GP_FINGER_T + 4, GP_W + 4, 1.2, 2.0, z0=top - 0.01))
    return cover.removeSplitter()


# ---------------------------------------------------------------- inner frame (printed)
def make_frame():
    """Printed flat, front face down. Everything on it rises straight up: no supports."""
    z0, z1 = FRAME_Z0, XIAO_Z  # plate: front face, back face (the XIAO lies on it)
    fx, fy = frame_x, frame_y
    ledge_y0 = xiao_top + 0.1  # also the XIAO's top stop

    plate = box(2 * fx, 2 * fy, z1 - z0, z0=z0)
    # Window under the XIAO + channel up to the OLED header
    plate = plate.cut(box(2 * (XIAO[0] / 2 + 0.7), win_top - win_bot, 10,
                          cy=(win_top + win_bot) / 2, z0=z0 - 1))
    # ...wider above the screw bosses, so wires can pass beside the XIAO
    plate = plate.cut(box(2 * win_half, win_top - win_side_bot, 10,
                          cy=(win_top + win_side_bot) / 2, z0=z0 - 1))
    plate = plate.cut(Part.makeBox(2 * chan, fy + 1 - win_top, 10, V(-chan, win_top - 0.01, z0 - 1)))
    # Bottom corners: clear the cones under the screw bosses
    for x, y in boss_xy:
        plate = plate.cut(cyl(BOSS_D + 0.6, 10, x, y, z0 - 1))
    # Relief on the front face for the parts on the back of the OLED board. The frame
    # touches the board only on a pad around each of the 2 lower mounting holes and along
    # the top, by the switch pockets. Printed face-down, the relief's roof is a short bridge.
    relief_top = min(oled_hole_ys[0] - 2.5, sw_seat - 0.3)
    relief = Part.makeBox(OLED_PCB[0] + 1.0, relief_top - (oled_top - OLED_PCB[1]) + 0.5,
                          v(OLED, "back_h") + 0.2,
                          V(-OLED_PCB[0] / 2 - 0.5, oled_top - OLED_PCB[1] - 0.5, z0 - 0.15))
    for sx in (-1, 1):
        relief = relief.cut(box(5.0, 5.0, 5.0, sx * OLED_HOLES[0] / 2, oled_hole_ys[1], z0 - 1))
    plate = plate.cut(relief)
    frame = plate

    for sx in (-1, 1):
        x = sx * BTN_X
        half = SW_BODY[0] / 2 + 0.15
        # Pocket: the switch body sits in a recess, on a thin floor in front of it
        frame = frame.cut(Part.makeBox(2 * half, fy + 1 - sw_seat, 10,
                                       V(x - half, sw_seat, z0 + POCKET_FLOOR)))
        # Leg bay: wider, just above the seat, where the 4 legs leave the body
        bay = bay_half
        frame = frame.cut(Part.makeBox(2 * bay, LEG_BAY, 10, V(x - bay, sw_seat, z0 + POCKET_FLOOR)))
        # Ledge under the switch body, between its two rows of legs: takes the press force
        frame = frame.fuse(Part.makeBox(2 * LEG_SLOT[0], LEDGE_T, BTN_Z + SW_BODY[1] / 2 - z1,
                                        V(x - LEG_SLOT[0], sw_seat - LEDGE_T, z1)))
        # Stop bar just above the XIAO's top edge; the hook below grows out of it
        bx0 = sx * chan if sx > 0 else -XIAO[0] / 2
        frame = frame.fuse(Part.makeBox(XIAO[0] / 2 - chan, min(1.2, sw_seat - ledge_y0),
                                        XIAO[2] + 1.4, V(bx0, ledge_y0, z1)))
        # Rails left and right of the body, above the leg bay
        rail_y0 = sw_seat + LEG_BAY
        inner = Part.makeBox(RAIL_T, fy - rail_y0, BTN_Z + SW_BODY[1] / 2 - z1,
                             V(x - sx * (half + RAIL_T) if sx > 0 else x + half, rail_y0, z1))
        # The outer rail is also a leg: it reaches the cover, which clamps the frame
        outer = Part.makeBox(RAIL_T - 0.2, fy - rail_y0, SHELL_D - 0.1 - z1,
                             V(x + half if sx > 0 else x - half - (RAIL_T - 0.2), rail_y0, z1))
        frame = frame.fuse(inner).fuse(outer)
        # Hook over the XIAO's top edge (45 degrees underneath, prints without supports)
        hx0 = sx * 6.8 if sx > 0 else -XIAO[0] / 2
        hz = XIAO_Z + XIAO[2] + 0.1
        pts = [V(hx0, ledge_y0, hz), V(hx0, ledge_y0, hz + 1.2), V(hx0, ledge_y0 - 0.6, hz + 1.2),
               V(hx0, ledge_y0 - 0.6, hz + 0.6)]
        hook = Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(XIAO[0] / 2 - 6.8, 0, 0))
        frame = frame.fuse(hook)

    # Leg slots: the legs stay straight and hang down each side of the ledge. The slots
    # run front to back, so the switch slides in from the back with its legs on.
    for sx in (-1, 1):
        for side in (-1, 1):
            xa = sx * BTN_X + side * LEG_SLOT[0]
            xb = sx * BTN_X + side * LEG_SLOT[1]
            frame = frame.cut(Part.makeBox(abs(xb - xa), sw_seat - win_top + 0.01, 30,
                                           V(min(xa, xb), win_top, z0 + POCKET_FLOOR)))

    # XIAO side rails: top right (the slide switch is on the left) and both bottom corners
    rz = XIAO[2] + 0.6
    frame = frame.fuse(Part.makeBox(1.0, ledge_y0 - win_top, rz, V(XIAO[0] / 2 + 0.15, win_top, z1)))
    for sx in (-1, 1):
        frame = frame.fuse(Part.makeBox(1.0, win_bot - 0.3 - (-fy), rz,
                                        V(XIAO[0] / 2 + 0.15 if sx > 0 else -XIAO[0] / 2 - 1.15,
                                          -fy, z1)))
    # Stops above and below the slide switch's plate, so it cannot creep along the wall
    sz = SLIDE_Z + SLIDE_FLANGE[1] / 2 - z1
    for y0 in (slide_top + 0.15, slide_bot - 0.15 - 0.6):
        frame = frame.fuse(Part.makeBox(1.2, 0.6, sz, V(-fx, y0, z1)))

    outline = rbox(2 * fx, 2 * fy, SHELL_D, max(CORNER_R - WALL - FRAME_GAP, 0.5), z0=z0 - 1)
    return frame.common(outline).removeSplitter()


# ---------------------------------------------------------------- button caps (printed)
def make_caps():
    """T-shaped caps: flange inside under the top wall, shaft through the hole."""
    caps = []
    for sx in (-1, 1):
        flange_y0 = top_in - 0.1 - CAP_FLANGE_T - CAP_SOCKET
        flange = cyl(CAP_FLANGE_D, CAP_FLANGE_T + CAP_SOCKET, 0, 0, 0, axis=V(0, 1, 0))
        flange = flange.cut(cyl(SW_STEM_D + 0.3, CAP_SOCKET, 0, 0, 0, axis=V(0, 1, 0)))
        flange.translate(V(sx * BTN_X, flange_y0, BTN_Z))
        shaft_l = OUT_H / 2 + CAP_OUT - (top_in - 0.1)
        shaft = cyl(CAP_D, shaft_l, 0, 0, 0, axis=V(0, 1, 0))
        if CAP_EDGE_R > 0:  # round the top edge
            top = [e for e in shaft.Edges if abs(e.BoundBox.YMin - shaft_l) < 1e-6]
            shaft = shaft.makeFillet(min(CAP_EDGE_R, CAP_OUT - 0.2, CAP_D / 2 - 0.3), top)
        shaft.translate(V(sx * BTN_X, top_in - 0.1, BTN_Z))
        caps.append(flange.fuse(shaft).removeSplitter())
    return caps


# ---------------------------------------------------------------- dummies (fit check only)
def load_xiao():
    """Seeed's XIAO ESP32C3 STEP, turned so USB-C points down and parts face the back."""
    if not os.path.exists(XIAO_STEP):
        return None
    s = Part.Shape()
    s.read(XIAO_STEP)
    # STEP axes: X = long side (USB-C at +X), Y = up from the PCB, Z = short side.
    # Case axes: x = -STEP Z, y = -STEP X, z = STEP Y.
    m = App.Matrix(0, 0, -1, 0,
                   -1, 0, 0, 0,
                   0, 1, 0, 0,
                   0, 0, 0, 1)
    s = s.transformGeometry(m)
    pcb = max(s.Solids, key=lambda so: so.Volume).BoundBox
    s.translate(V(-pcb.Center.x, xiao_cy - pcb.Center.y, XIAO_Z - pcb.ZMin))
    return s


def make_dummies():
    parts = {}
    parts["oled_glass"] = box(*OLED_GLASS[:2], OLED_GLASS[2], cy=glass_cy, z0=GLASS_Z)
    pcb = box(*OLED_PCB[:2], OLED_PCB[2], cy=oled_cy, z0=GLASS_Z + OLED_GLASS[2])
    for sx in (-1, 1):  # its 4 mounting holes, which sit on the shell's pins
        for y in oled_hole_ys:
            pcb = pcb.cut(cyl(OLED_HOLE_D, OLED_PCB[2] + 2, sx * OLED_HOLES[0] / 2,
                              y, GLASS_Z + OLED_GLASS[2] - 1))
    parts["oled_pcb"] = pcb
    parts["oled_wires"] = box(9.6, 3.0, WIRE_GAP - 0.2, cy=oled_cy + OLED_PCB[1] / 2 - 2.0,
                              z0=OLED_BACK_Z)
    for sx in (-1, 1):
        body = box(SW_BODY[0], SW_BODY[2], SW_BODY[1], sx * BTN_X, sw_body_top - SW_BODY[2] / 2,
                   BTN_Z - SW_BODY[1] / 2)
        stem = cyl(SW_STEM_D, SW_TOTAL_H - SW_BODY[2], 0, 0, 0, axis=V(0, 1, 0))
        stem.translate(V(sx * BTN_X, sw_body_top, BTN_Z))
        sw = body.fuse(stem)
        lw = v(TACT, "leg_w")
        for lx in (-1, 1):  # 4 straight legs, 2 on each side face
            for lz in (-1, 1):
                sw = sw.fuse(Part.makeBox(0.4, SW_LEG_DROP - 0.2 + 0.8, lw,
                                          V(sx * BTN_X + lx * SW_LEG_X - 0.2, sw_seat - SW_LEG_DROP + 0.2,
                                            BTN_Z + lz * SW_LEG_Z - lw / 2)))
        parts[f"switch_{sx}"] = sw
    xiao = load_xiao()
    if xiao is not None:
        parts["xiao"] = xiao
    else:
        parts["xiao"] = box(*XIAO[:2], XIAO[2], cy=xiao_cy, z0=XIAO_Z)
        parts["usb_c"] = box(9.0, 7.5, 3.2, cy=-IN_H / 2 + 3.4, z0=XIAO_Z + XIAO[2])
    parts["battery"] = box(*BATT[:2], BATT[2], cx=BATT_CX, cy=batt_cy, z0=BATT_Z)
    # Slide switch: flange on the wall, body inside, knob out through the slot
    fx = slide_x0
    flange = Part.makeBox(SLIDE_FLANGE[2], SLIDE_FLANGE[0], SLIDE_FLANGE[1],
                          V(fx, SLIDE_Y - SLIDE_FLANGE[0] / 2, SLIDE_Z - SLIDE_FLANGE[1] / 2))
    body = Part.makeBox(SLIDE_BODY[2], SLIDE_BODY[0], SLIDE_BODY[1],
                        V(fx + SLIDE_FLANGE[2], SLIDE_Y - SLIDE_BODY[0] / 2,
                          SLIDE_Z - SLIDE_BODY[1] / 2))
    knob = Part.makeBox(SLIDE_KNOB[2], SLIDE_KNOB[0], SLIDE_KNOB[1],
                        V(fx - SLIDE_KNOB[2], SLIDE_Y - SLIDE_KNOB[0] / 2,
                          SLIDE_Z - SLIDE_KNOB[1] / 2))
    slide = flange.fuse(body).fuse(knob)
    lx0 = fx + SLIDE_FLANGE[2] + SLIDE_BODY[2]
    for i in (-1, 0, 1):  # 3 solder lugs, pointing at the XIAO
        slide = slide.fuse(Part.makeBox(SLIDE_LUG[0], SLIDE_LUG[1], SLIDE_LUG[2],
                                        V(lx0, SLIDE_Y + i * SLIDE_LUG[3] - SLIDE_LUG[1] / 2,
                                          SLIDE_Z - SLIDE_LUG[2] / 2)))
    parts["slide_switch"] = slide
    return parts


# ---------------------------------------------------------------- movement check
DIRS = {"front": V(0, 0, -1), "back": V(0, 0, 1), "left": V(-1, 0, 0), "right": V(1, 0, 0),
        "up": V(0, 1, 0), "down": V(0, -1, 0)}
PLAY_MAX = 2.0  # a part that can travel this far counts as loose


def boxes_of(shape):
    """Cheap stand-in for a detailed model: the bounding box of each of its solids."""
    out = []
    for so in shape.Solids:
        b = so.BoundBox
        out.append(Part.makeBox(b.XLength, b.YLength, b.ZLength, V(b.XMin, b.YMin, b.ZMin)))
    return out  # a list: boolean checks on a compound of overlapping boxes are unreliable


def measure_play(groups, fixed):
    """How far can each group of parts move in each direction before it hits something?

    groups: name -> list of shapes that move together. fixed: shapes that never move.
    Every other group counts as an obstacle, so a part resting on another part is held.
    """
    def hits(shapes, others, d):
        for sh in shapes:
            m = sh.copy()
            m.translate(d)
            for o in others:
                if not m.BoundBox.intersect(o.BoundBox):
                    continue
                # Compare with the resting overlap (the OLED's holes sit on printed pins)
                base = sh.common(o).Volume if sh.BoundBox.intersect(o.BoundBox) else 0.0
                if m.common(o).Volume > base + 0.01:
                    return True
        return False

    play = {}
    for name, shapes in groups.items():
        others = list(fixed) + [x for n, g in groups.items() if n != name for x in g]
        play[name] = {}
        for dn, dv in DIRS.items():
            if not hits(shapes, others, dv * PLAY_MAX):
                play[name][dn] = None  # free
                continue
            lo, hi = 0.0, PLAY_MAX
            for _ in range(7):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if hits(shapes, others, dv * mid) else (mid, hi)
            play[name][dn] = round(lo, 2)
    return play


# ---------------------------------------------------------------- build + export
def main():
    os.makedirs(OUT, exist_ok=True)
    shell, cover = make_shell(), make_cover()
    dummies = make_dummies()
    caps = make_caps()
    frame = make_frame()
    printed = {"shell": shell, "cover": cover, "frame": frame,
               "cap_-1": caps[0], "cap_1": caps[1]}

    problems = []
    for dn, d in dummies.items():
        for pn, p in printed.items():
            v = d.common(p).Volume
            if v > 0.05:
                problems.append(f"{dn} overlaps {pn}: {v:.2f} mm^3")
    names = list(dummies)
    for i, a in enumerate(names):  # inside parts against each other
        for b in names[i + 1:]:
            if {a, b} <= {"oled_glass", "oled_pcb", "oled_wires"} or {a, b} == {"xiao", "usb_c"}:
                continue
            v = dummies[a].common(dummies[b]).Volume
            if v > 0.05:
                problems.append(f"{a} overlaps {b}: {v:.2f} mm^3")
    pnames = list(printed)
    for i, a in enumerate(pnames):  # printed parts against each other
        for b in pnames[i + 1:]:
            v = printed[a].common(printed[b]).Volume
            if v > 0.05:
                problems.append(f"{a} overlaps {b}: {v:.2f} mm^3")
    for n, p in printed.items():
        if len(p.Solids) != 1 or not p.isValid():
            problems.append(f"{n}: {len(p.Solids)} solids, valid={p.isValid()}")
    print("interference:", "none" if not problems else "\n  " + "\n  ".join(problems))

    # Movement check: nudge every part in all 6 directions and measure its free travel
    d = dummies
    groups = {"oled": [d["oled_glass"], d["oled_pcb"]], "frame": [frame],
              "xiao": boxes_of(d["xiao"]), "switch_-1": [d["switch_-1"]],
              "switch_1": [d["switch_1"]], "slide_switch": [d["slide_switch"]],
              "battery": [d["battery"]], "cap_-1": [caps[0]], "cap_1": [caps[1]]}
    play = measure_play(groups, [shell, cover])
    loose = []
    print("free travel in mm (front back left right up down):")
    for name, pl in play.items():
        row = " ".join("free" if pl[k] is None else f"{pl[k]:.2f}" for k in DIRS)
        print(f"  {name:13s} {row}")
        loose += [f"{name} {k}" for k in DIRS if pl[k] is None or pl[k] > 0.6]
    print("movement:", "every part is held" if not loose else "LOOSE: " + ", ".join(loose))

    # Assembly check: can each board drop straight in from the back, past the screw bosses?
    blocked = []
    for name, half_w, y_lo in (("display", OLED_PCB[0] / 2, oled_top - OLED_PCB[1]),
                               ("XIAO", XIAO[0] / 2, xiao_bot)):
        for bx, by in boss_xy:
            if half_w > abs(bx) - BOSS_D / 2 - 0.2 and y_lo < by + BOSS_D / 2 + 0.2:
                blocked.append(name)
    print("assembly:", "boards drop straight in, clear of the screw bosses" if not blocked
          else "BLOCKED by a screw boss: " + ", ".join(sorted(set(blocked))))

    def export(shape, name, flip=False, rot_x=0):
        """Write a print-ready STL: centred, sitting on the bed (z = 0). Returns the shape."""
        s = shape.copy()
        if flip:
            s.rotate(V(0, 0, 0), V(1, 0, 0), 180)
        if rot_x:
            s.rotate(V(0, 0, 0), V(1, 0, 0), rot_x)
        bb = s.BoundBox
        s.translate(V(-bb.Center.x, -bb.Center.y, -bb.ZMin))
        s.exportStl(os.path.join(OUT, name + ".stl"))
        print(f"{name}: {bb.XLength:.1f} x {bb.YLength:.1f} x {bb.ZLength:.1f} mm")
        return s

    bed = {}
    bed["shell"] = export(shell, "shell")  # front face on the bed
    # Flat outer face on the bed, lip and hook pointing up. With the GoPro mount the
    # fingers are on the outer face, so then print lip-down with supports instead.
    bed["cover"] = export(cover, "cover", flip=not GOPRO_MOUNT)
    # Button cap: flange on the bed, shaft up. Print 2.
    bed["button_cap"] = export(caps[0], "button_cap", rot_x=90)
    bed["frame"] = export(frame, "frame")  # front face on the bed, walls up

    # One OrcaSlicer project-ready 3MF with every printed part laid out on the plate
    import Mesh
    plate = App.newDocument("tyred_plate")
    gap = 6.0
    layout = {"shell": (0, 0), "cover": (OUT_W + gap, 0), "frame": (0, -(OUT_H + gap)),
              "button_cap_1": (-(OUT_W / 2 + gap), 5), "button_cap_2": (-(OUT_W / 2 + gap), -5)}
    for name, (x, y) in layout.items():
        s = bed["button_cap" if name.startswith("button_cap") else name].copy()
        s.translate(V(x, y, 0))
        obj = plate.addObject("Mesh::Feature", name)
        obj.Mesh = Mesh.Mesh(s.tessellate(0.02))
    plate.recompute()
    Mesh.export(list(plate.Objects), os.path.join(OUT, "tyred_print.3mf"))
    print("tyred_print.3mf: shell, cover, frame, 2 button caps")
    print(f"closed case: {OUT_W:.1f} x {OUT_H:.1f} x {SHELL_D + COVER:.1f} mm (without mount)")

    # Positions the photo-style render (render_final.py) needs, in case coordinates
    import json
    info = {"screen": {"cx": 0.0, "cy": view_cy, "w": VIEW[0], "h": VIEW[1], "z": GLASS_Z},
            "out": [OUT_W, OUT_H, SHELL_D + COVER], "lug": None, "play": play}
    # Where wires can run (x0, x1, y0, y1, z0, z1), for the viewer
    floor = FRAME_Z0 + POCKET_FLOOR
    slide_low = SLIDE_Y - SLIDE_BODY[0] / 2 - 0.3
    info["wire_zones"] = {
        "Centre channel: OLED and button wires": [-chan, chan, win_top, frame_y, FRAME_Z0, XIAO_Z],
        "Window under the XIAO: wires reach its pads": [-win_half, win_half, win_bot, win_top, FRAME_Z0, XIAO_Z],
        "Leg slots, left button (use the 2 legs nearest the centre)": [-BTN_X + LEG_SLOT[0], -BTN_X + LEG_SLOT[1], win_top, sw_seat, floor, BTN_Z + 3],
        "Leg slots, right button (use the 2 legs nearest the centre)": [BTN_X - LEG_SLOT[1], BTN_X - LEG_SLOT[0], win_top, sw_seat, floor, BTN_Z + 3],
        "Lug space: slide switch lugs, between XIAO pads and battery": [slide_x0 + SLIDE_FLANGE[2] + SLIDE_BODY[2], slide_x0 + SLIDE_FLANGE[2] + SLIDE_BODY[2] + SLIDE_LUG[0] + 0.3, SLIDE_Y - SLIDE_LUG[3] - 1.2, SLIDE_Y + SLIDE_LUG[3] + 1.2, XIAO_Z + XIAO[2], BATT_Z],
        "Side gap: battery wires pass to the front": [XIAO[0] / 2, win_half, win_side_bot, win_top, XIAO_Z, BATT_Z],
        "Side gap: slide switch wires pass to the front": [-win_half, -XIAO[0] / 2, win_side_bot, slide_low, XIAO_Z, BATT_Z],
    }
    if KEYRING and KEYRING_POS == "top":
        z0 = (SHELL_D + COVER) / 2 - LUG_T / 2
        info["lug"] = {"x": 0.0, "y": OUT_H / 2 + LUG_TOP_REACH, "z": z0 + LUG_T / 2,
                       "dir": [0.0, 1.0], "hole_d": LUG_HOLE_D}
    elif KEYRING:
        cx, cy, k = OUT_W / 2 - CORNER_R, OUT_H / 2 - CORNER_R, 2 ** -0.5
        info["lug"] = {"x": cx + LUG_REACH * k, "y": cy + LUG_REACH * k, "z": LUG_T / 2,
                       "dir": [k, k], "hole_d": LUG_HOLE_D}
    with open(os.path.join(OUT, "render_info.json"), "w") as f:
        json.dump(info, f, indent=1)

    doc = App.newDocument("tyred_top")
    for name, shp in {**printed, **dummies}.items():
        doc.addObject("Part::Feature", name).Shape = shp
        # Coarse mesh for renders only (the XIAO model is huge at full detail)
        Mesh.Mesh(shp.tessellate(0.05)).write(os.path.join(OUT, f"asm_{name}.stl"))
    doc.recompute()
    Part.export(list(doc.Objects), os.path.join(OUT, "tyred_assembly.step"))

    # Exploded copy: every part pulled apart along the depth axis, in assembly order,
    # so it can be inspected in FreeCAD (View > Standard views > Right shows it sideways).
    explode = {"oled_glass": -12, "oled_pcb": -6, "oled_wires": 0, "shell": 0, "frame": 8,
               "cap_-1": 3, "cap_1": 3, "switch_-1": 6, "switch_1": 6,
               "slide_switch": 10, "xiao": 14, "usb_c": 14,
               "battery": 24, "cover": 36}
    ex = App.newDocument("tyred_top_exploded")
    for name, shp in {**printed, **dummies}.items():
        s = shp.copy()
        s.translate(V(0, 0, explode.get(name, 0)))
        ex.addObject("Part::Feature", name).Shape = s
    ex.recompute()
    ex.saveAs(os.path.join(OUT, "tyred_exploded.FCStd"))
    doc.saveAs(os.path.join(OUT, "tyred_assembly.FCStd"))


main()
