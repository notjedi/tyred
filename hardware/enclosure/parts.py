"""Sizes of the bought parts, in mm: one source of truth.

enclosure_top_buttons.py builds the case around these, spec_sheet.py draws the
datasheet-style spec (parts_spec.html) and the measurement form (measure.html) from them.
No FreeCAD imports here.

Each value is (number, source):
    M = measured with calipers (photos of 2026-12-14 and 2026-12-16, or typed into measure.html)
    E = estimated from a photo (not measured directly)
    A = assumed, typical for this kind of part
    D = derived from other values
    S = read off the maker's 3D model (Seeed's STEP file for the XIAO)
    P = published: a datasheet or the part's nominal size

measurements.json, written by measure.html, overrides any value here and marks it measured.
"""

import json
import os

M, E, A, D = "measured", "estimated from photo", "assumed (typical)", "derived"
S, P = "maker's 3D model", "published"

# 6x6x5 mm through-hole tact switch (the two top buttons)
TACT = {
    "body_w": (5.9, M),  # across the two leg faces
    "body_d": (5.9, A),  # the other way; taken as square
    "total_h": (5.0, M),  # body bottom to stem tip
    "body_h": (3.5, E),  # body bottom to the top of the metal cover
    "stem_d": (3.3, E),
    "over_legs_h": (7.0, M),  # stem tip to where the caliper met the leg
    "leg_pitch_across": (6.5, A),  # between the two leg faces
    "leg_pitch_along": (4.5, A),  # between the two legs on one face
    "leg_w": (0.7, A),
    "travel": (0.25, A),
}

# Mini slide switch with a 2-hole mounting plate (SS12F15 style), the power switch
SLIDE = {
    "plate_l": (19.3, M),
    "plate_w": (5.0, E),
    "plate_t": (0.5, E),
    "hole_pitch": (15.0, E),
    "hole_d": (2.3, E),
    "body_l": (10.4, M),
    "body_w": (4.6, E),
    "height": (5.0, M),  # plate's outer face to the base of the body
    "knob_l": (3.1, M),  # along the slide direction
    "knob_w": (2.0, E),
    "overall": (13.1, M),  # knob tip to lug tips
    "lug_l": (3.0, E),
    "lug_pitch": (3.1, E),
    "lug_w": (1.2, E),
    "lug_t": (0.4, A),
    "travel": (3.0, A),  # how far the knob slides; not measured yet
}

# Seeed Studio XIAO ESP32C3 (models/xiao_esp32c3.step)
XIAO = {
    "board_l": (21.0, M),
    "board_w": (17.9, M),
    "board_t": (1.0, S),
    "over_usb_l": (22.8, M),  # board end to the tip of the USB-C shell
    "total_h": (4.21, S),  # underside of the board to the top of the USB-C shell
    "usb_w": (9.0, M),
    "usb_h": (3.21, S),
    "usb_off": (0.0, A),  # USB-C centre off the board's centre line
    "shield_l": (10.6, S),  # metal can over the radio
    "shield_w": (12.6, S),
    "shield_h": (3.0, S),  # its top, above the board's underside
    "pad_pitch": (2.54, P),
    "pad_end": (2.88, A),  # board end to the first pad centre (7 pads, taken as centred)
}

# 0.96" SSD1306 OLED module, 128 x 64, 4-pin I2C: the blue 24.7 x 27.2 mm board with the
# header (GND VDD SCK SDA) on one short edge and the flex folded over the opposite edge.
# "Height" runs from the header edge to the flex edge.
OLED = {
    "board_w": (24.7, M),
    "board_h": (27.2, M),
    "board_t": (1.1, M),
    "total_t": (2.9, M),  # front of the glass to the back of the board
    "glass_w": (24.7, E),
    "glass_h": (16.5, M),
    "glass_top": (7.3, E),  # header edge of the board to the near edge of the glass
    "hole_x": (20.2, E),  # mounting hole spacing, across (centre to centre)
    "hole_y": (22.7, E),  # mounting hole spacing, header edge to flex edge
    "hole_top": (2.25, E),  # header edge of the board to the first holes' centres
    "hole_d": (2.2, E),
    "back_h": (1.0, E),  # tallest thing on the back of the board (not the header pins)
    "active_w": (21.74, P),  # lit pixel area
    "active_h": (10.86, P),
    "active_top": (2.1, A),  # header-side edge of the glass to the lit area
    "header_pitch": (2.54, P),
}

# 402025 LiPo pouch cell, 3.7 V, about 150 mAh
BATTERY = {
    "thick": (4.0, P),
    "width": (20.0, P),
    "length": (25.0, P),  # everything: cell plus the protection board under the tape
}

PARTS = {"TACT": TACT, "SLIDE": SLIDE, "XIAO": XIAO, "OLED": OLED, "BATTERY": BATTERY}
MEASUREMENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "measurements.json")


# Saved readings that are not used, and why. Remove the entry once it is re-measured.
IGNORED = {
    "OLED.hole_d": "4.0 mm would leave 0.15 mm of board beside each hole, so it looks like the "
                   "silver ring was measured, not the hole. The photo estimate (2.2) is kept.",
}


def _apply_measurements():
    """Values typed into measure.html win over everything above."""
    if not os.path.exists(MEASUREMENTS):
        return
    with open(MEASUREMENTS) as f:
        saved = json.load(f)
    for name, val in saved.get("values", {}).items():
        part, _, key = name.partition(".")
        if name in IGNORED:
            continue
        if part in PARTS and key in PARTS[part] and isinstance(val, (int, float)):
            PARTS[part][key] = (float(val), M)


def _derive():
    TACT["leg_drop"] = (round(TACT["over_legs_h"][0] - TACT["total_h"][0], 2), D)
    SLIDE["knob_h"] = (round(SLIDE["overall"][0] - SLIDE["height"][0] - SLIDE["lug_l"][0], 2), D)
    XIAO["usb_overhang"] = (round(XIAO["over_usb_l"][0] - XIAO["board_l"][0], 2), D)
    OLED["glass_t"] = (round(OLED["total_t"][0] - OLED["board_t"][0], 2), D)


_apply_measurements()
_derive()


def v(part, key):
    return part[key][0]
