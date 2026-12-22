"""Render preview PNGs of the enclosure with Blender (headless).

    blender -b -P render.py                              # every variant in out/
    blender -b -P render.py -- enclosure_top_buttons     # just one

Reads out/<variant>/asm_*.stl (written by enclosure_*.py), writes out/<variant>/render_*.png.
"""

import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = None  # set per variant below

# name -> (rgba, exploded offset along the depth axis in mm)
PARTS = {
    "shell": ((0.12, 0.13, 0.15, 1), 0),
    "cover": ((0.2, 0.22, 0.25, 1), 30),
    "cap_l": ((0.9, 0.45, 0.1, 1), -12),
    "cap_r": ((0.9, 0.45, 0.1, 1), -12),
    "cap_-1": ((0.9, 0.45, 0.1, 1), -12),
    "cap_1": ((0.9, 0.45, 0.1, 1), -12),
    "slide_switch": ((0.25, 0.25, 0.27, 1), 12),
    "frame": ((0.1, 0.55, 0.55, 1), 8),
    "switch_plate": ((0.15, 0.45, 0.25, 1), 14),
    "switch_-1": ((0.75, 0.75, 0.75, 1), 9),
    "switch_1": ((0.75, 0.75, 0.75, 1), 9),
    "oled_glass": ((0.05, 0.25, 0.6, 1), 4),
    "oled_pcb": ((0.1, 0.3, 0.65, 1), 4),
    "oled_wires": ((0.8, 0.3, 0.3, 1), 4),
    "xiao": ((0.1, 0.35, 0.2, 1), 20),
    "usb_c": ((0.8, 0.8, 0.82, 1), 20),
    "battery": ((0.75, 0.6, 0.2, 1), 24),
}


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_WORKBENCH"
    scn.display.shading.light = "STUDIO"
    scn.display.shading.color_type = "OBJECT"
    scn.display.shading.show_cavity = True
    scn.display.shading.show_shadows = True
    scn.render.resolution_x, scn.render.resolution_y = 1200, 900
    scn.render.film_transparent = False
    world = bpy.data.worlds.new("w")
    scn.world = world
    scn.display.shading.background_type = "VIEWPORT"
    scn.display.shading.background_color = (0.93, 0.93, 0.92)


def load(exploded, hide=()):
    objs = []
    for name, (rgba, dz) in PARTS.items():
        if name in hide:
            continue
        path = os.path.join(OUT, f"asm_{name}.stl")
        if not os.path.exists(path):
            continue
        bpy.ops.wm.stl_import(filepath=path)
        o = bpy.context.selected_objects[0]
        o.color = rgba
        # FreeCAD front face is z=0, depth +z. Flip so the front faces the camera (+Y in Blender).
        o.rotation_euler = (math.radians(90), 0, 0)
        if exploded:
            o.location.y -= dz
        objs.append(o)
    return objs


def camera(loc, target=(0, 0, 0), ortho=None):
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    bpy.context.scene.collection.objects.link(cam)
    cam.location = loc
    d = Vector(target) - Vector(loc)
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    if ortho:
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = ortho
    else:
        cam.data.lens = 60
    bpy.context.scene.camera = cam


def shot(name, exploded, cam_loc, target=(0, 0, 0), hide=(), ortho=None, xray=False):
    reset()
    load(exploded, hide)
    bpy.context.scene.display.shading.show_xray = xray
    bpy.context.scene.display.shading.xray_alpha = 0.35
    camera(cam_loc, target, ortho)
    bpy.context.scene.render.filepath = os.path.join(OUT, f"render_{name}.png")
    bpy.ops.render.render(write_still=True)


args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
variants = args or sorted(d for d in os.listdir(os.path.join(HERE, "out"))
                          if os.path.isdir(os.path.join(HERE, "out", d)))
for variant in variants:
    OUT = os.path.join(HERE, "out", variant)
    # Front three-quarter, from slightly above: what you see on the handlebar
    shot("front", False, (80, 125, 60), (0, -8, 0))
    # Back: cover with the GoPro fingers and USB-C at the bottom
    shot("back", False, (-90, -150, -60), (0, -10, 0))
    # Exploded: how it all stacks
    shot("exploded", True, (170, 110, 95), (0, -14, 0))
    # X-ray front view: parts inside the closed case
    shot("xray", False, (0, 200, 0), (0, 0, 0), ortho=60, xray=True)
    # X-ray side view: the front-to-back stack (depth)
    shot("xray_side", False, (200, -10, 0), (0, -10, 0), ortho=60, xray=True)
