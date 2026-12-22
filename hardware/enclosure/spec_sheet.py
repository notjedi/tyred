"""Draw the datasheet-style spec of the bought parts: parts_spec.html.

    python3 spec_sheet.py

Reads the sizes from parts.py (the same numbers the enclosure is built around), so the
drawings and the case can't drift apart. Plain Python, no dependencies.
"""

import json
import os

from parts import BATTERY, IGNORED, OLED, PARTS, SLIDE, TACT, XIAO, A, D, E, M, P, S

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = {M: ("m", "Measured with calipers"), E: ("e", "Estimated from a photo"),
         A: ("a", "Assumed (typical for this part)"), D: ("d", "Worked out from other values"),
         S: ("s", "From the maker's 3D model"), P: ("p", "Published (datasheet or nominal size)")}


LETTERS = None  # set while drawing the measurement form: {(part name, key): "A"}


def part_name(part):
    return next(n for n, p in PARTS.items() if p is part)


class Drawing:
    """A tiny SVG canvas in mm, with datasheet-style dimension lines."""

    def __init__(self, w, h, scale):
        self.w, self.h, self.k, self.out = w, h, scale, []

    def rect(self, x, y, w, h, cls="part", rx=0):
        self.out.append(f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>')

    def circle(self, x, y, r, cls="part"):
        self.out.append(f'<circle class="{cls}" cx="{x}" cy="{y}" r="{r}"/>')

    def path(self, d, cls="leg"):
        self.out.append(f'<path class="{cls}" d="{d}"/>')

    def text(self, x, y, s, cls="lbl", anchor="middle"):
        self.out.append(f'<text class="{cls}" x="{x}" y="{y}" text-anchor="{anchor}">{s}</text>')

    def _txt(self, part, key, prefix=""):
        """The value, or in the measurement form the dimension's letter."""
        if LETTERS is not None and (part_name(part), key) in LETTERS:
            return LETTERS[(part_name(part), key)]
        return f"{prefix}{part[key][0]:g}"

    def _open(self, part, key):
        self.out.append(f'<g class="dimg" data-k="{part_name(part)}.{key}">')

    def _label(self, x, y, part, key, prefix=""):
        src = part[key][1]
        self.out.append(f'<text class="dim {STYLE[src][0]}" x="{x}" y="{y}" text-anchor="middle">'
                        f'{self._txt(part, key, prefix)}</text>')

    def hdim(self, x1, x2, y, part, key, ext_from=None, prefix=""):
        """Horizontal dimension between x1 and x2, drawn at height y."""
        c = STYLE[part[key][1]][0]
        self._open(part, key)
        for x in (x1, x2):
            y0 = ext_from if ext_from is not None else y
            self.out.append(f'<line class="ext" x1="{x}" y1="{y0}" x2="{x}" y2="{y + (0.5 if y > y0 else -0.5)}"/>')
        self.out.append(f'<line class="dl {c}" x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" '
                        f'marker-start="url(#a)" marker-end="url(#a)"/>')
        self._label((x1 + x2) / 2, y - 0.45, part, key, prefix)
        self.out.append("</g>")

    def vdim(self, y1, y2, x, part, key, ext_from=None, side=1):
        """Vertical dimension between y1 and y2, drawn at x. The label sits beside it."""
        c = STYLE[part[key][1]][0]
        self._open(part, key)
        for y in (y1, y2):
            x0 = ext_from if ext_from is not None else x
            self.out.append(f'<line class="ext" x1="{x0}" y1="{y}" x2="{x + (0.5 if x > x0 else -0.5)}" y2="{y}"/>')
        self.out.append(f'<line class="dl {c}" x1="{x}" y1="{y1}" x2="{x}" y2="{y2}" '
                        f'marker-start="url(#a)" marker-end="url(#a)"/>')
        self.out.append(f'<text class="dim {c}" x="{x + side * 0.6}" y="{(y1 + y2) / 2 + 0.45}" '
                        f'text-anchor="{"start" if side > 0 else "end"}">{self._txt(part, key)}</text></g>')

    def svg(self, title):
        return (f'<svg viewBox="0 0 {self.w} {self.h}" width="{self.w * self.k}" role="img" '
                f'aria-label="{title}"><defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" '
                f'markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
                f'<path d="M0 1.5L9 5L0 8.5z" fill="context-stroke"/></marker></defs>'
                + "".join(self.out) + "</svg>")


def t(part, key):
    return part[key][0]


def tact_front():
    """Looking at the switch from the side: both rows of legs visible."""
    d = Drawing(26, 19, 20)
    bw, bh, th, sd = t(TACT, "body_w"), t(TACT, "body_h"), t(TACT, "total_h"), t(TACT, "stem_d")
    drop, lp = t(TACT, "leg_drop"), t(TACT, "leg_pitch_across")
    cx, top = 12, 4.5  # stem tip at y = top
    by0, by1 = top + (th - bh), top + th
    d.rect(cx - sd / 2, top, sd, th - bh + 0.3, "stem", 0.3)
    d.rect(cx - bw / 2, by0, bw, bh)
    d.rect(cx - bw / 2 - 0.15, by0 - 0.25, bw + 0.3, 0.5, "metal")
    for s in (-1, 1):  # kinked legs
        x = cx + s * lp / 2
        d.path(f"M{cx + s * bw / 2} {by1 - 0.7} L{x} {by1 - 0.7} L{x} {by1 + 0.6} "
               f"L{x + s * 0.35} {by1 + 1.0} L{x} {by1 + 1.4} L{x} {by1 + drop}")
    d.hdim(cx - bw / 2, cx + bw / 2, 1.7, TACT, "body_w", ext_from=by0)
    d.hdim(cx - sd / 2, cx + sd / 2, 3.7, TACT, "stem_d", ext_from=top, prefix="⌀")
    d.hdim(cx - lp / 2, cx + lp / 2, by1 + drop + 1.6, TACT, "leg_pitch_across", ext_from=by1 + drop)
    d.vdim(top, by1, 18.2, TACT, "total_h", ext_from=cx + bw / 2)
    d.vdim(top, by1 + drop, 21.6, TACT, "over_legs_h", ext_from=cx + lp / 2)
    d.vdim(by0, by1, 5.6, TACT, "body_h", ext_from=cx - bw / 2, side=-1)
    d.vdim(by1, by1 + drop, 7.4, TACT, "leg_drop", ext_from=cx - lp / 2, side=-1)
    return d.svg("Tact switch, side view")


def tact_top():
    d = Drawing(20, 15, 20)
    bw, bd, sd = t(TACT, "body_w"), t(TACT, "body_d"), t(TACT, "stem_d")
    lp, la, lw = t(TACT, "leg_pitch_across"), t(TACT, "leg_pitch_along"), t(TACT, "leg_w")
    cx, cy = 8.5, 7.2
    d.rect(cx - bw / 2, cy - bd / 2, bw, bd, "metal")
    d.circle(cx, cy, sd / 2, "stem")
    for sx in (-1, 1):
        for sy in (-1, 1):
            d.rect(cx + sx * lp / 2 - 0.25, cy + sy * la / 2 - lw / 2, 0.5, lw, "legf")
    for sy, n in ((-1, ("1", "2")), (1, ("3", "4"))):
        d.text(cx - lp / 2 - 0.9, cy + sy * la / 2 + 0.4, n[0], "pin")
        d.text(cx + lp / 2 + 0.9, cy + sy * la / 2 + 0.4, n[1], "pin")
    d.hdim(cx - bw / 2, cx + bw / 2, 2.2, TACT, "body_w", ext_from=cy - bd / 2)
    d.vdim(cy - bd / 2, cy + bd / 2, 14.6, TACT, "body_d", ext_from=cx + bw / 2)
    d.vdim(cy - la / 2, cy + la / 2, 17.6, TACT, "leg_pitch_along", ext_from=cx + lp / 2)
    return d.svg("Tact switch, top view")


def slide_side():
    """Knob on the left, mounting plate upright, lugs on the right."""
    d = Drawing(40, 30, 16)
    pl, pt, bl, h = t(SLIDE, "plate_l"), t(SLIDE, "plate_t"), t(SLIDE, "body_l"), t(SLIDE, "height")
    kl, kh, ll, lpitch, lw = (t(SLIDE, "knob_l"), t(SLIDE, "knob_h"), t(SLIDE, "lug_l"),
                              t(SLIDE, "lug_pitch"), t(SLIDE, "lug_w"))
    x0, cy = 14.5, 13.5  # plate's outer (knob-side) face at x0
    d.rect(x0 - kh, cy - kl / 2 + 1.5, kh, kl, "stem")  # knob, drawn at one end of its travel
    d.rect(x0, cy - pl / 2, pt, pl, "metal")
    d.rect(x0 + pt, cy - bl / 2, h - pt, bl)
    for i in (-1, 0, 1):
        d.rect(x0 + h, cy + i * lpitch - lw / 2, ll, lw, "legf")
    d.vdim(cy - pl / 2, cy + pl / 2, 5.0, SLIDE, "plate_l", ext_from=x0, side=-1)
    d.vdim(cy - bl / 2, cy + bl / 2, x0 + h + ll + 2.6, SLIDE, "body_l", ext_from=x0 + h)
    d.vdim(cy - lpitch, cy, x0 + h + ll + 8.0, SLIDE, "lug_pitch", ext_from=x0 + h + ll)
    d.hdim(x0 - kh, x0 + h + ll, 27.6, SLIDE, "overall", ext_from=cy + 2)
    d.hdim(x0, x0 + h, 25.2, SLIDE, "height", ext_from=cy + bl / 2)
    d.hdim(x0 - kh, x0, 25.2, SLIDE, "knob_h", ext_from=cy + 3)
    d.hdim(x0 + h, x0 + h + ll, 25.2, SLIDE, "lug_l", ext_from=cy + lpitch + lw / 2)
    return d.svg("Slide switch, side view")


def slide_plate():
    """Looking at the mounting plate from the knob side."""
    d = Drawing(34, 16, 16)
    pl, pw, hp, hd = t(SLIDE, "plate_l"), t(SLIDE, "plate_w"), t(SLIDE, "hole_pitch"), t(SLIDE, "hole_d")
    kl, kw, bw, tr = t(SLIDE, "knob_l"), t(SLIDE, "knob_w"), t(SLIDE, "body_w"), t(SLIDE, "travel")
    cx, cy = 13, 8.5
    d.rect(cx - pl / 2, cy - pw / 2, pl, pw, "metal", 0.6)
    for s in (-1, 1):
        d.circle(cx + s * hp / 2, cy, hd / 2, "hole")
    d.rect(cx - (kl + tr) / 2, cy - kw / 2 - 0.2, kl + tr, kw + 0.4, "hole")  # knob slot in the plate
    d.rect(cx - (kl + tr) / 2, cy - kw / 2, kl, kw, "stem")
    d.hdim(cx - pl / 2, cx + pl / 2, 2.0, SLIDE, "plate_l", ext_from=cy - pw / 2)
    d.hdim(cx - hp / 2, cx + hp / 2, 3.8, SLIDE, "hole_pitch", ext_from=cy)
    d.hdim(cx - (kl + tr) / 2, cx - (kl + tr) / 2 + kl, 14.6, SLIDE, "knob_l", ext_from=cy + kw / 2)
    d.vdim(cy - pw / 2, cy + pw / 2, 25.4, SLIDE, "plate_w", ext_from=cx + pl / 2)
    d.vdim(cy - bw / 2, cy + bw / 2, 28.0, SLIDE, "body_w", ext_from=cx + 3)
    return d.svg("Slide switch, plate view")


def xiao_top():
    """Component side, USB-C at the top, pads named as on Seeed's pinout."""
    d = Drawing(42, 36, 14)
    bl, bw, ov, uw = t(XIAO, "board_l"), t(XIAO, "board_w"), t(XIAO, "usb_overhang"), t(XIAO, "usb_w")
    sl, sw, pp, pe = t(XIAO, "shield_l"), t(XIAO, "shield_w"), t(XIAO, "pad_pitch"), t(XIAO, "pad_end")
    x0, y0 = 13, 8.5  # board's top-left corner
    cx = x0 + bw / 2 + t(XIAO, "usb_off")
    d.rect(x0, y0, bw, bl, "pcb", 1.6)
    d.rect(cx - uw / 2, y0 - ov, uw, 7.3, "metal", 0.6)
    d.rect(x0 + bw / 2 - sw / 2, y0 + bl - sl - 1.2, sw, sl, "metal", 0.3)
    left = ["D0", "D1", "D2", "D3", "D4", "D5", "D6"]
    right = ["5V", "GND", "3V3", "D10", "D9", "D8", "D7"]
    for i in range(7):
        y = y0 + pe + i * pp
        d.circle(x0 + 0.9, y, 0.55, "hole")
        d.circle(x0 + bw - 0.9, y, 0.55, "hole")
        d.text(x0 - 0.5, y + 0.4, left[i], "pin", "end")
        d.text(x0 + bw + 0.5, y + 0.4, right[i], "pin", "start")
    d.hdim(x0, x0 + bw, 2.6, XIAO, "board_w", ext_from=y0)
    d.hdim(cx - uw / 2, cx + uw / 2, 4.6, XIAO, "usb_w", ext_from=y0 - ov)
    d.vdim(y0, y0 + bl, 35.0, XIAO, "board_l", ext_from=x0 + bw)
    d.vdim(y0 - ov, y0 + bl, 38.6, XIAO, "over_usb_l", ext_from=cx + uw / 2)
    d.vdim(y0, y0 + pe, 6.6, XIAO, "pad_end", ext_from=x0 - 3.4, side=-1)
    d.hdim(x0 + bw / 2 - sw / 2, x0 + bw / 2 + sw / 2, y0 + bl + 2.4, XIAO, "shield_w",
           ext_from=y0 + bl - 1.2)
    return d.svg("XIAO ESP32C3, component side")


def xiao_side():
    d = Drawing(44, 15, 14)
    bl, bt, th, ov, uh, sh, sl = (t(XIAO, "board_l"), t(XIAO, "board_t"), t(XIAO, "total_h"),
                                  t(XIAO, "usb_overhang"), t(XIAO, "usb_h"), t(XIAO, "shield_h"),
                                  t(XIAO, "shield_l"))
    x0, base = 12, 10.5  # board's USB end at x0, underside at y = base
    d.rect(x0, base - bt, bl, bt, "pcb")
    d.rect(x0 - ov, base - th, 7.3, uh, "metal", 0.4)
    d.rect(x0 + bl - sl - 1.2, base - sh, sl, sh - bt, "metal")
    d.hdim(x0, x0 + bl, 13.4, XIAO, "board_l", ext_from=base)
    d.vdim(base - th, base, 7.6, XIAO, "total_h", ext_from=x0 - ov, side=-1)
    d.vdim(base - th, base - th + uh, 4.0, XIAO, "usb_h", ext_from=x0 - ov, side=-1)
    d.vdim(base - bt, base, 35.4, XIAO, "board_t", ext_from=x0 + bl)
    d.vdim(base - sh, base, 39.0, XIAO, "shield_h", ext_from=x0 + bl - 1.2)
    d.hdim(x0 + bl - sl - 1.2, x0 + bl - 1.2, 4.6, XIAO, "shield_l", ext_from=base - sh)
    return d.svg("XIAO ESP32C3, side view")


def oled_front():
    """Glass side, header at the top (as it sits in the case)."""
    d = Drawing(52, 44, 11)
    bw, bh, gw, gh, gt = (t(OLED, "board_w"), t(OLED, "board_h"), t(OLED, "glass_w"),
                          t(OLED, "glass_h"), t(OLED, "glass_top"))
    hx, hy, ht, hd = t(OLED, "hole_x"), t(OLED, "hole_y"), t(OLED, "hole_top"), t(OLED, "hole_d")
    aw, ah, at, hp = (t(OLED, "active_w"), t(OLED, "active_h"), t(OLED, "active_top"),
                      t(OLED, "header_pitch"))
    cx, top = 26, 8  # board centre line, header edge
    d.rect(cx - bw / 2, top, bw, bh, "pcbb", 1)
    d.rect(cx - 3.5, top + bh - 2.6, 7, 3.2, "flex", 0.4)  # flex folded over the bottom edge
    d.rect(cx - gw / 2, top + gt, gw, gh, "glass")
    d.rect(cx - aw / 2, top + gt + at, aw, ah, "lit")
    for sx in (-1, 1):
        for y in (top + ht, top + ht + hy):
            d.circle(cx + sx * hx / 2, y, hd / 2, "hole")
    for i, n in enumerate(("GND", "VDD", "SCK", "SDA")):
        d.circle(cx + (i - 1.5) * hp, top + 1.6, 0.5, "legc")
        d.text(cx + (i - 1.5) * hp, top + 3.6, n, "pinw")
    d.hdim(cx - bw / 2, cx + bw / 2, 2.4, OLED, "board_w", ext_from=top)
    d.hdim(cx - hx / 2, cx + hx / 2, 4.8, OLED, "hole_x", ext_from=top + ht)
    d.hdim(cx - gw / 2, cx + gw / 2, top + bh + 2.4, OLED, "glass_w", ext_from=top + gt + gh)
    d.hdim(cx - hx / 2 - hd / 2, cx - hx / 2 + hd / 2, top + bh + 5.0, OLED, "hole_d",
           ext_from=top + ht + hy)
    d.vdim(top, top + bh, 42.0, OLED, "board_h", ext_from=cx + bw / 2)
    d.vdim(top + ht, top + ht + hy, 46.0, OLED, "hole_y", ext_from=cx + hx / 2)
    d.vdim(top, top + ht, 49.4, OLED, "hole_top", ext_from=cx + hx / 2)
    d.vdim(top, top + gt, 10.6, OLED, "glass_top", ext_from=cx - gw / 2, side=-1)
    d.vdim(top + gt, top + gt + gh, 10.6, OLED, "glass_h", ext_from=cx - gw / 2, side=-1)
    d.vdim(top + gt, top + gt + at, 6.6, OLED, "active_top", ext_from=cx - aw / 2, side=-1)
    d.vdim(top + gt + at, top + gt + at + ah, 6.6, OLED, "active_h", ext_from=cx - aw / 2, side=-1)
    return d.svg("OLED module, glass side")


def oled_side():
    d = Drawing(26, 44, 11)
    bh, bt, gh, gt, gtop, back = (t(OLED, "board_h"), t(OLED, "board_t"), t(OLED, "glass_h"),
                                  t(OLED, "glass_t"), t(OLED, "glass_top"), t(OLED, "back_h"))
    x0, top = 9, 8  # glass front face at x0
    d.rect(x0, top + gtop, gt, gh, "glass")
    d.rect(x0 + gt, top, bt, bh, "pcbb")
    d.rect(x0 + gt + bt, top + 12, back, 5, "legf")  # parts on the back
    d.rect(x0 + gt + bt, top + 1.2, 2.2, 0.8, "legc")  # trimmed header pins
    d.hdim(x0, x0 + gt + bt, 4.0, OLED, "total_t", ext_from=top + gtop)
    d.hdim(x0 + gt, x0 + gt + bt, top + bh + 2.4, OLED, "board_t", ext_from=top + bh)
    d.hdim(x0 + gt + bt, x0 + gt + bt + back, top + 20.5, OLED, "back_h", ext_from=top + 17)
    return d.svg("OLED module, side view")


def battery_views():
    d = Drawing(44, 34, 11)
    w, l, th = t(BATTERY, "width"), t(BATTERY, "length"), t(BATTERY, "thick")
    x0, y0 = 6, 5
    d.rect(x0, y0, w, l, "cell", 1)
    d.rect(x0, y0, w, 3.0, "tape")
    d.path(f"M{x0 + 7} {y0} L{x0 + 7} {y0 - 2.5} M{x0 + 13} {y0} L{x0 + 13} {y0 - 2.5}")
    d.text(x0 + 7, y0 - 3.0, "+", "pin")
    d.text(x0 + 13, y0 - 3.0, "−", "pin")
    d.rect(x0 + w + 9, y0, th, l, "cell", 1)
    d.hdim(x0, x0 + w, y0 + l + 2.4, BATTERY, "width", ext_from=y0 + l)
    d.vdim(y0, y0 + l, x0 + w + 2.4, BATTERY, "length", ext_from=x0 + w)
    d.hdim(x0 + w + 9, x0 + w + 9 + th, y0 + l + 2.4, BATTERY, "thick", ext_from=y0 + l)
    return d.svg("Battery, front and side views")


def table(part, rows):
    out = ['<table><tr><th>Dimension</th><th>mm</th><th>How we know</th></tr>']
    for key, name in rows:
        val, src = part[key]
        out.append(f'<tr><td>{name}</td><td class="n">{val:g}</td>'
                   f'<td><span class="tag {STYLE[src][0]}">{STYLE[src][1]}</span></td></tr>')
    return "".join(out) + "</table>"


TACT_ROWS = [("body_w", "Body width (across the leg faces)"), ("body_d", "Body depth"),
             ("total_h", "Height, body bottom to stem tip"), ("body_h", "Body height"),
             ("stem_d", "Stem diameter"), ("over_legs_h", "Height over the legs, as measured"),
             ("leg_drop", "Legs below the body"), ("leg_pitch_across", "Leg spacing across the body"),
             ("leg_pitch_along", "Leg spacing along one face"), ("leg_w", "Leg width"),
             ("travel", "Press travel")]
SLIDE_ROWS = [("plate_l", "Mounting plate length"), ("plate_w", "Mounting plate width"),
              ("plate_t", "Mounting plate thickness"), ("hole_pitch", "Mounting hole spacing"),
              ("hole_d", "Mounting hole diameter"), ("body_l", "Body length"), ("body_w", "Body width"),
              ("height", "Height, plate face to body base"), ("overall", "Overall, knob tip to lug tips"),
              ("knob_h", "Knob height above the plate"), ("knob_l", "Knob length"),
              ("knob_w", "Knob width"), ("lug_l", "Solder lug length"), ("lug_pitch", "Lug spacing"),
              ("lug_w", "Lug width"), ("travel", "Knob travel")]

XIAO_ROWS = [("board_l", "Board length"), ("board_w", "Board width"), ("board_t", "Board thickness"),
             ("over_usb_l", "Length over the USB-C"), ("usb_overhang", "USB-C past the board edge"),
             ("usb_w", "USB-C shell width"), ("usb_h", "USB-C shell height"),
             ("total_h", "Total height, underside to USB-C top"),
             ("usb_off", "USB-C centre off the board's centre line"),
             ("shield_l", "Metal can length"), ("shield_w", "Metal can width"),
             ("shield_h", "Metal can top, above the underside"), ("pad_pitch", "Pad spacing"),
             ("pad_end", "Board end to the first pad")]
OLED_ROWS = [("board_w", "Board width"), ("board_h", "Board height, header edge to flex edge"),
             ("board_t", "Board thickness"), ("total_t", "Total thickness, glass front to board back"),
             ("glass_t", "Glass thickness"), ("glass_w", "Glass width"), ("glass_h", "Glass height"),
             ("glass_top", "Header edge of the board to the glass"),
             ("hole_x", "Mounting holes, across"), ("hole_y", "Mounting holes, header to flex"),
             ("hole_top", "Header edge of the board to the first holes"),
             ("hole_d", "Mounting hole diameter"), ("back_h", "Tallest part on the back of the board"),
             ("active_w", "Lit area width"), ("active_h", "Lit area height"),
             ("active_top", "Glass edge to the lit area"), ("header_pitch", "Header pin spacing")]
BATT_ROWS = [("width", "Width"), ("length", "Length, with the taped end"), ("thick", "Thickness")]

WIRING = [
    ("OLED VCC", "XIAO 3V3", "red", "centre channel, then under the XIAO"),
    ("OLED GND", "XIAO GND", "black", "centre channel, then under the XIAO"),
    ("OLED SDA", "XIAO D4", "any", "centre channel, then under the XIAO"),
    ("OLED SCL", "XIAO D5", "any", "centre channel, then under the XIAO"),
    ("Left button, leg 1 (inner face)", "XIAO D1", "any", "leg slot, centre channel, under the XIAO"),
    ("Right button, leg 1 (inner face)", "XIAO D3", "any", "leg slot, centre channel, under the XIAO"),
    ("Both buttons, leg 3 (inner face)", "XIAO GND", "black", "one wire, button to button, then GND"),
    ("Battery +", "Slide switch, centre lug", "red", "down the left side gap"),
    ("Slide switch, one end lug", "XIAO BAT+ pad (underside)", "red", "left side gap, into the window"),
    ("Battery −", "XIAO BAT− pad (underside)", "black", "right side gap, into the window"),
]


# ---------------------------------------------------------------- measurement form
# What to ask for each part: (key, how to measure it). Derived and datasheet-only values
# are left out. Each gets a letter, shown on the drawing where it can be drawn.
ASK = {
    "OLED": [
        ("board_w", "Across the board, along the edge with the 4 pins."),
        ("board_h", "From the pin edge to the opposite (flex) edge. Board only, not the flex."),
        ("board_t", "The bare blue board at an edge, away from any parts."),
        ("total_t", "Front of the glass to the back of the board, away from parts on the back."),
        ("glass_w", "The glass, in the same direction as the board width."),
        ("glass_h", "The glass, from its pin-side edge to its flex-side edge."),
        ("glass_top", "From the board's pin edge to the nearest edge of the glass."),
        ("hole_x", "Centre to centre of two holes, across. Easiest: inner edge of one hole to the outer edge of the other."),
        ("hole_y", "Centre to centre of two holes, pin side to flex side. Same trick."),
        ("hole_top", "From the board's pin edge to the centre of the nearest hole."),
        ("hole_d", "Diameter of the hole itself, the part you can see through. Not the silver ring around it."),
        ("back_h", "The tallest part on the back of the board, above the board surface. Ignore the pins."),
    ],
    "XIAO": [
        ("board_l", "The board only, end to end, without the USB-C."),
        ("board_w", "Across the board."),
        ("board_t", "The bare board at an edge."),
        ("over_usb_l", "From the far end of the board to the tip of the USB-C shell."),
        ("usb_w", "Across the metal USB-C shell."),
        ("usb_h", "The metal USB-C shell, top to bottom."),
        ("total_h", "From the underside of the board to the top of the USB-C shell."),
        ("usb_off", "0 if the USB-C sits in the middle of the board. Otherwise how far off centre it is."),
        ("pad_end", "From the USB-C end of the board to the centre of the first pad (D0 or 5V)."),
    ],
    "TACT": [
        ("body_w", "Across the black body, between the two sides the legs come out of."),
        ("body_d", "Across the black body, the other way."),
        ("total_h", "Bottom of the body to the tip of the blue stem."),
        ("body_h", "Bottom of the body to the top of its metal cover, without the stem."),
        ("stem_d", "Diameter of the blue stem."),
        ("over_legs_h", "Tip of the stem to the tips of the legs."),
        ("leg_pitch_across", "Between the two rows of legs, where they leave the body."),
        ("leg_pitch_along", "Between the two legs on the same side."),
        ("leg_w", "Width of one leg."),
    ],
    "SLIDE": [
        ("plate_l", "The metal mounting plate, end to end."),
        ("plate_w", "The metal mounting plate, across."),
        ("plate_t", "Thickness of the metal plate."),
        ("hole_pitch", "Centre to centre of the two plate holes."),
        ("hole_d", "Diameter of a plate hole."),
        ("body_l", "The black body, along the plate."),
        ("body_w", "The black body, across (its narrow side)."),
        ("height", "From the plate's outer face (knob side) to the base of the body, without the lugs."),
        ("overall", "From the tip of the knob to the tips of the lugs."),
        ("knob_l", "The knob, in the direction it slides."),
        ("knob_w", "The knob, across."),
        ("lug_l", "How far the solder lugs stick out of the body."),
        ("lug_pitch", "Centre to centre of two neighbouring lugs."),
        ("lug_w", "Width of one lug."),
        ("travel", "How far the knob moves from one end to the other."),
    ],
    "BATTERY": [
        ("width", "Across the cell."),
        ("length", "End to end, including the taped end with the wires (not the wires)."),
        ("thick", "The thickest point."),
    ],
}
TITLES = {"OLED": "Display (OLED module)", "XIAO": "XIAO ESP32C3", "TACT": "Button switch",
          "SLIDE": "Slide power switch", "BATTERY": "Battery"}
VIEWS = {"OLED": lambda: (oled_front(), oled_side()), "XIAO": lambda: (xiao_top(), xiao_side()),
         "TACT": lambda: (tact_front(), tact_top()), "SLIDE": lambda: (slide_side(), slide_plate()),
         "BATTERY": lambda: (battery_views(),)}
NAMES = {}  # (part, key) -> row name, filled from the spec tables in main()
NOTES = [("usb", "USB-C cutout: what is wrong with it?",
          "For example: too far left by 1 mm, too low, plug does not go in far enough."),
         ("oled", "Display mounting: anything else that does not fit?", ""),
         ("other", "Anything else", "")]


def build_measure(style):
    global LETTERS
    LETTERS = {}
    for pname, rows in ASK.items():
        for i, (key, _) in enumerate(rows):
            LETTERS[(pname, key)] = chr(ord("A") + i)
    current, sections = {}, []
    for pname, rows in ASK.items():
        part = PARTS[pname]
        figs = "".join(f"<figure>{svg}</figure>" for svg in VIEWS[pname]())
        trs = []
        for key, hint in rows:
            val, src = part[key]
            k = f"{pname}.{key}"
            current[k] = [val, src]
            need = "" if src == M else " need"
            if k in IGNORED:
                hint += f'<br><b style="color:var(--e)">Your saved reading was not used: {IGNORED[k]}</b>'
            trs.append(
                f'<tr class="row{need}" data-k="{k}"><td class="let">{LETTERS[(pname, key)]}</td>'
                f'<td><b>{NAMES[(pname, key)]}</b><div class="hint">{hint}</div></td>'
                f'<td class="inp"><input type="number" step="0.05" min="0" inputmode="decimal" '
                f'value="{val:g}" aria-label="{NAMES[(pname, key)]} in mm"> mm</td>'
                f'<td><span class="tag {STYLE[src][0]}">{STYLE[src][1]}</span></td>'
                f'<td class="chk"><label><input type="checkbox"> measured</label></td></tr>')
        sections.append(
            f'<section id="{pname}"><h2>{TITLES[pname]}</h2><div class="views">{figs}</div>'
            f'<div class="wrap"><table><tr><th></th><th>What to measure</th><th>Your reading</th>'
            f'<th>What the case uses now</th><th></th></tr>{"".join(trs)}</table></div></section>')
    LETTERS = None
    notes = "".join(f'<label class="note"><b>{q}</b><span class="hint">{h}</span>'
                    f'<textarea data-n="{k}" rows="2"></textarea></label>' for k, q, h in NOTES)
    nav = "".join(f'<a href="#{p}">{TITLES[p]}</a>' for p in ASK)
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>tyred measurements</title>
{style}
<style>
  nav {{ display:flex; flex-wrap:wrap; gap:6px; margin:12px 0; }}
  nav a {{ border:1px solid var(--line); border-radius:99px; padding:3px 12px; text-decoration:none; color:var(--text); background:var(--panel); font-size:14px; }}
  .dim {{ font-size:1.25px; }}
  .dimg.hot .dl {{ stroke:#e03131; stroke-width:.22; stroke-dasharray:none; }} .dimg.hot .dim {{ fill:#e03131; font-size:1.7px; }}
  .dimg.hot .ext {{ stroke:#e03131; stroke-width:.09; }}
  td.let {{ font-weight:700; font-size:17px; width:34px; }} .hint {{ color:var(--muted); font-size:13px; display:block; }}
  td.inp {{ white-space:nowrap; }} td.inp input {{ width:86px; font:inherit; padding:5px 7px; border:1px solid var(--line); border-radius:8px; background:var(--bg); color:var(--text); }}
  td.chk {{ white-space:nowrap; font-size:13px; }}
  tr.row.need td.let {{ color:var(--e); }} tr.row.done {{ background:color-mix(in srgb, var(--m) 10%, transparent); }}
  tr.row.done td.let {{ color:var(--m); }} tr.row:focus-within {{ outline:2px solid #e03131; outline-offset:-2px; }}
  .note {{ display:block; margin:12px 0; }} textarea {{ width:100%; font:inherit; padding:7px; border:1px solid var(--line); border-radius:8px; background:var(--panel); color:var(--text); }}
  #bar {{ position:sticky; bottom:0; background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:10px 14px; margin-top:24px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; }}
  #bar button {{ font:inherit; font-weight:600; padding:7px 16px; border-radius:8px; border:1px solid var(--line); background:var(--panel); color:var(--text); cursor:pointer; }}
  #bar button.primary {{ background:#1b5fd1; border-color:#1b5fd1; color:#fff; }}
  #msg {{ flex:1; min-width:200px; }}
</style></head><body><main>
<h1>tyred: measure your parts</h1>
<p>Each letter on a drawing is one caliper reading. Type what you measure in millimetres; the row
turns green and counts as measured. Click a row to light up its letter on the drawing.</p>
<p class="sub">The box already holds the number the case uses now. If your reading matches, just tick
<b>measured</b>. Rows with an orange letter are guesses, so those matter most. Skip anything you
can't reach with the calipers.</p>
<nav>{nav}</nav>
{"".join(sections)}
<h2>What doesn't fit</h2>
{notes}
<div id="bar"><span id="msg"></span><button id="copy">Copy as text</button>
<button id="save" class="primary">Save measurements</button></div>
</main>
<script>
const CURRENT = {json.dumps(current)};
const rows = [...document.querySelectorAll("tr.row")];
const store = k => "tyred-measure-" + k;
function mark(row, on) {{
  row.classList.toggle("done", on); row.querySelector(".chk input").checked = on; count();
}}
function count() {{
  const n = rows.filter(r => r.classList.contains("done")).length;
  document.getElementById("msg").textContent = n + " of " + rows.length + " measured";
}}
function hot(k) {{
  document.querySelectorAll(".dimg").forEach(g => g.classList.toggle("hot", g.dataset.k === k));
}}
function collect() {{
  const values = {{}}, notes = {{}};
  rows.forEach(r => {{
    const v = parseFloat(r.querySelector(".inp input").value);
    if (r.classList.contains("done") && isFinite(v)) values[r.dataset.k] = v;
  }});
  document.querySelectorAll("textarea").forEach(t => {{ if (t.value.trim()) notes[t.dataset.n] = t.value.trim(); }});
  return {{ values, notes }};
}}
function remember() {{ try {{ localStorage.setItem(store("draft"), JSON.stringify(collect())); }} catch (e) {{}} }}
function fill(d) {{
  if (!d) return;
  rows.forEach(r => {{
    if (d.values && r.dataset.k in d.values) {{ r.querySelector(".inp input").value = d.values[r.dataset.k]; mark(r, true); }}
  }});
  document.querySelectorAll("textarea").forEach(t => {{ if (d.notes && d.notes[t.dataset.n]) t.value = d.notes[t.dataset.n]; }});
}}
rows.forEach(r => {{
  const inp = r.querySelector(".inp input"), chk = r.querySelector(".chk input");
  inp.addEventListener("input", () => {{ mark(r, inp.value !== ""); remember(); }});
  chk.addEventListener("change", () => {{ mark(r, chk.checked); remember(); }});
  r.addEventListener("click", () => hot(r.dataset.k));
  inp.addEventListener("focus", () => hot(r.dataset.k));
}});
document.querySelectorAll(".dimg").forEach(g => g.addEventListener("click", () => {{
  const r = rows.find(x => x.dataset.k === g.dataset.k);
  if (r) {{ r.querySelector(".inp input").focus(); r.scrollIntoView({{ block: "center" }}); }}
}}));
document.querySelectorAll("textarea").forEach(t => t.addEventListener("input", remember));
document.getElementById("save").onclick = async () => {{
  const msg = document.getElementById("msg"), data = collect();
  try {{
    const res = await fetch("/save", {{ method: "POST", headers: {{ "Content-Type": "application/json" }}, body: JSON.stringify(data) }});
    if (!res.ok) throw new Error(res.status);
    const out = await res.json();
    msg.textContent = "Saved " + out.count + " measurements to measurements.json. Tell Claude to rebuild.";
  }} catch (e) {{
    msg.textContent = "Could not save here. Use Copy as text and paste it to Claude.";
  }}
}};
document.getElementById("copy").onclick = async () => {{
  const text = JSON.stringify(collect(), null, 1);
  try {{ await navigator.clipboard.writeText(text); document.getElementById("msg").textContent = "Copied. Paste it to Claude."; }}
  catch (e) {{ prompt("Copy this and paste it to Claude:", text); }}
}};
(async () => {{
  let saved = null;
  try {{ const r = await fetch("measurements.json", {{ cache: "no-store" }}); if (r.ok) saved = await r.json(); }} catch (e) {{}}
  fill(saved);
  try {{ fill(JSON.parse(localStorage.getItem(store("draft")) || "null")); }} catch (e) {{}}
  count();
}})();
</script></body></html>
"""
    with open(os.path.join(HERE, "measure.html"), "w") as f:
        f.write(html)
    print("measure.html written")


def main():
    for pname, rows in (("TACT", TACT_ROWS), ("SLIDE", SLIDE_ROWS), ("XIAO", XIAO_ROWS),
                        ("OLED", OLED_ROWS), ("BATTERY", BATT_ROWS)):
        for key, name in rows:
            NAMES[(pname, key)] = name
    legend = "".join(f'<span class="tag {c}">{name}</span>' for c, name in STYLE.values())
    wiring = "".join(f"<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in WIRING)
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>tyred parts spec</title>
<style>
  :root {{ --bg:#f6f7f8; --panel:#fff; --text:#14161a; --muted:#5d626b; --line:#d3d6db;
           --part:#e9ebee; --stroke:#22262c; --m:#0b6b3a; --e:#b25a00; --a:#6b7280; --d:#1b5fd1; --s:#0a7c86; --p:#7a3fc4; }}
  @media (prefers-color-scheme: dark) {{ :root {{ --bg:#15171a; --panel:#1e2125; --text:#eceef1; --muted:#a2a8b1;
           --line:#343941; --part:#2b3037; --stroke:#d5d9df; --m:#4fd08a; --e:#f0a04b; --a:#a2a8b1; --d:#7fb0ff; --s:#4cc9d4; --p:#c29bff; }} }}
  body {{ margin:0; background:var(--bg); color:var(--text); font:15px/1.55 -apple-system,system-ui,sans-serif; }}
  main {{ max-width:1000px; margin:0 auto; padding:24px 16px 60px; }}
  h1 {{ font-size:24px; margin:0 0 4px; }} h2 {{ font-size:19px; margin:34px 0 4px; }}
  h3 {{ font-size:13px; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); margin:18px 0 6px; }}
  p {{ margin:6px 0; max-width:70ch; }} .sub {{ color:var(--muted); }}
  .views {{ display:flex; flex-wrap:wrap; gap:14px; }}
  figure {{ margin:0; background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:10px 12px; overflow-x:auto; }}
  figcaption {{ font-size:13px; color:var(--muted); margin-top:4px; }}
  svg {{ max-width:100%; height:auto; display:block; }}
  .part {{ fill:var(--part); stroke:var(--stroke); stroke-width:.12; }}
  .metal {{ fill:#aab1bb; stroke:var(--stroke); stroke-width:.12; }} .stem {{ fill:#3f78d6; stroke:var(--stroke); stroke-width:.12; }}
  .hole {{ fill:var(--panel); stroke:var(--stroke); stroke-width:.1; }}
  .leg {{ fill:none; stroke:#8a919c; stroke-width:.32; stroke-linejoin:round; stroke-linecap:round; }} .legf {{ fill:#8a919c; }}
  .ext {{ stroke:var(--muted); stroke-width:.05; }} .dl {{ stroke-width:.09; fill:none; }}
  .dl.m {{ stroke:var(--m); }} .dl.e {{ stroke:var(--e); stroke-dasharray:.45 .25; }}
  .dl.a {{ stroke:var(--a); stroke-dasharray:.15 .25; }} .dl.d {{ stroke:var(--d); stroke-dasharray:.45 .25; }}
  .dl.s {{ stroke:var(--s); }} .dl.p {{ stroke:var(--p); }}
  .pcbb {{ fill:#2456c9; stroke:var(--stroke); stroke-width:.12; }} .flex {{ fill:#c9a227; }}
  .pinw {{ font-size:.75px; fill:#fff; text-anchor:middle; }}
  .pcb {{ fill:#2f8f4e; stroke:var(--stroke); stroke-width:.12; }} .glass {{ fill:#23262b; stroke:var(--stroke); stroke-width:.12; }}
  .lit {{ fill:#3f78d6; opacity:.55; }} .legc {{ fill:#c9ced6; stroke:var(--stroke); stroke-width:.08; }}
  .cell {{ fill:#d9c36a; stroke:var(--stroke); stroke-width:.12; }} .tape {{ fill:#c9a227; }}
  text {{ font-family:-apple-system,system-ui,sans-serif; }}
  .dim {{ font-size:1.05px; font-weight:600; }} .dim.m {{ fill:var(--m); }} .dim.e {{ fill:var(--e); }}
  .dim.a {{ fill:var(--a); }} .dim.d {{ fill:var(--d); }} .dim.s {{ fill:var(--s); }} .dim.p {{ fill:var(--p); }}
  .pin {{ font-size:.9px; fill:var(--muted); }} .note {{ font-size:.75px; fill:var(--muted); }}
  table {{ border-collapse:collapse; width:100%; background:var(--panel); border:1px solid var(--line); border-radius:12px; overflow:hidden; }}
  th {{ text-align:left; font-size:12px; color:var(--muted); padding:7px 12px; }}
  td {{ padding:6px 12px; border-top:1px solid var(--line); vertical-align:top; }} td.n {{ font-variant-numeric:tabular-nums; font-weight:600; }}
  .tag {{ display:inline-block; font-size:12px; font-weight:600; border-radius:99px; padding:1px 9px; margin-right:6px; border:1px solid currentColor; }}
  .tag.m {{ color:var(--m); }} .tag.e {{ color:var(--e); }} .tag.a {{ color:var(--a); }} .tag.d {{ color:var(--d); }}
  .tag.s {{ color:var(--s); }} .tag.p {{ color:var(--p); }}
  .wrap {{ overflow-x:auto; }}
</style></head><body><main>
<h1>tyred: parts spec</h1>
<p class="sub">Sizes of the bought parts the case is built around, in millimetres. Generated by
<code>spec_sheet.py</code> from <code>parts.py</code>.</p>
<p>{legend}</p>
<p><a href="measure.html">Measure your parts: fill in the form</a></p>
<p class="sub">Solid lines are firm: calipers, the maker's 3D model or a datasheet. Dashed lines are
guesses of some kind: measure those and change the number in <code>parts.py</code>, then rebuild.</p>

<h2>Button switch: 6 × 6 × 5 mm tact switch (×2)</h2>
<div class="views">
  <figure>{tact_front()}<figcaption>Side view, legs hanging down</figcaption></figure>
  <figure>{tact_top()}<figcaption>Top view. Legs 1–2 are joined inside, and so are 3–4; a press joins the two pairs.<br>So the 2 legs on one side face (1 and 3, or 2 and 4) are the 2 contacts. Check with a multimeter.</figcaption></figure>
</div>
<h3>Dimensions</h3><div class="wrap">{table(TACT, TACT_ROWS)}</div>
<h3>How the case houses it</h3>
<p>Each switch stands in a pocket of the inner frame, stem up. The body rests on a ledge between
its two rows of legs, and the legs stay straight: they hang down through two slots, one each side
of the ledge. The slots run front to back, so the switch slides in from the back with its legs on.
Solder to the two legs on the side nearest the centre of the case.</p>

<h2>Power switch: mini slide switch with mounting plate (×1)</h2>
<div class="views">
  <figure>{slide_side()}<figcaption>Side view: knob, plate, body, 3 solder lugs</figcaption></figure>
  <figure>{slide_plate()}<figcaption>Plate, seen from the knob side</figcaption></figure>
</div>
<h3>Dimensions</h3><div class="wrap">{table(SLIDE, SLIDE_ROWS)}</div>
<h3>How the case houses it</h3>
<p>The body and plate stay inside the case: the plate lies flat against the inside of the left wall,
and only the knob pokes out through a slot.
Two stops on the inner frame sit above and below the plate, and two fingers on the cover press its
ends to the wall. The three lugs point at the XIAO and sit midway between the XIAO's pads and the
battery, about 1.5 mm from each. Cover the solder joints with heat-shrink or tape.</p>

<h2>Controller: Seeed Studio XIAO ESP32C3 (×1)</h2>
<div class="views">
  <figure>{xiao_top()}<figcaption>Component side, USB-C at the top. Pad names as on Seeed's pinout.<br>The BAT+ and BAT− pads are on the other side (the underside).</figcaption></figure>
  <figure>{xiao_side()}<figcaption>Side view</figcaption></figure>
</div>
<h3>Dimensions</h3><div class="wrap">{table(XIAO, XIAO_ROWS)}</div>
<h3>How the case houses it</h3>
<p>It lies on the inner frame, components towards the back, USB-C pointing down into a notch in
the bottom wall. Its top edge tucks under two hooks, rails hold its corners, and a tooth on the
cover sits just behind the USB-C shell.</p>

<h2>Display: 0.96" SSD1306 OLED module, 128 × 64, I2C (×1)</h2>
<div class="views">
  <figure>{oled_front()}<figcaption>Glass side, header at the top: board, glass, lit area, 4 mounting holes, 4 header pins, flex at the bottom</figcaption></figure>
  <figure>{oled_side()}<figcaption>Side view, glass on the left</figcaption></figure>
</div>
<h3>Dimensions</h3><div class="wrap">{table(OLED, OLED_ROWS)}</div>
<h3>How the case houses it</h3>
<p>The glass sits in a 0.8 mm pocket in the front wall, behind the window. The board's 4 holes drop
onto 4 printed pins, and the inner frame sits 0.15 mm behind the board. There is no acrylic lens. The pins are placed from the hole positions below, so those
numbers matter most.</p>

<h2>Battery: 402025 LiPo pouch cell, 3.7 V (×1)</h2>
<div class="views">
  <figure>{battery_views()}<figcaption>Front and side views. The protection board sits under the tape at the wire end.</figcaption></figure>
</div>
<h3>Dimensions</h3><div class="wrap">{table(BATTERY, BATT_ROWS)}</div>
<h3>How the case houses it</h3>
<p>It lies behind the XIAO, boxed in by two side bars and the lip on the cover. The case is sized from the
battery's measured length, so a longer or thicker cell makes the case taller or deeper. Buy one
sold as protected (with PCM).</p>

<h2>Wiring plan</h2>
<div class="wrap"><table><tr><th>From</th><th>To</th><th>Wire</th><th>Route</th></tr>{wiring}</table></div>
<p class="sub">Use thin wire (28–30 AWG). No resistors for the buttons: turn on the pin's internal
pull-up in firmware; a press reads low. Solder the XIAO's wires from its underside so they lie in
the window of the frame. Leave 3–4 cm of slack on the OLED wires, so the OLED can go into the shell
before the frame.</p>
</main></body></html>
"""
    with open(os.path.join(HERE, "parts_spec.html"), "w") as f:
        f.write(html)
    print("parts_spec.html written")
    build_measure(html[html.index("<style>"):html.index("</style>") + 8])


main()
