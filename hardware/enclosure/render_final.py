"""Photo-style renders of the finished, closed device (Blender Cycles, headless).

    blender -b -P render_final.py                              # variant B
    blender -b -P render_final.py -- enclosure_top_buttons     # same, explicit
    blender -b -P render_final.py -- enclosure_top_buttons cutaway open_xiao   # some shots

Uses the real part meshes written by enclosure_*.py (out/<variant>/asm_*.stl, including
Seeed's XIAO model) and out/<variant>/render_info.json for the screen and keyring positions.
The display shows a mock of the two-tyre dashboard. Writes out/<variant>/final_*.png.
"""

import json
import math
import os
import sys

import bpy
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
VARIANT = args[0] if args else "enclosure_top_buttons"
OUT = os.path.join(HERE, "out", VARIANT)
INFO = json.load(open(os.path.join(OUT, "render_info.json")))

SAMPLES = 128
RES = (1600, 1200)

# Print colours: swap these to try other filaments
PETG_BODY = (0.035, 0.037, 0.042)  # charcoal
PETG_ACCENT = (0.85, 0.32, 0.05)  # orange caps
PETG_FRAME = (0.04, 0.3, 0.3)  # inner frame (hidden once closed; teal so it shows in the inside views)
SCREEN = (0.55, 0.85, 1.0)  # SSD1306 white/blue glow


def case_to_blender(x, y, z):
    """FreeCAD case coords (front face z = 0, depth +z) -> Blender (front faces +Y)."""
    return Vector((x, -z, y))


def material(name, color, rough=0.5, metal=0.0, emit=None, emit_strength=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if coat:
        b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_strength
    return m


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.samples = SAMPLES
    scn.cycles.use_denoising = True
    try:  # Apple GPU if available, else CPU
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        for d in prefs.devices:
            d.use = True
        scn.cycles.device = "GPU"
    except Exception:
        scn.cycles.device = "CPU"
    scn.render.resolution_x, scn.render.resolution_y = RES
    scn.view_settings.view_transform = "AgX"
    scn.view_settings.look = "AgX - Medium High Contrast"
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.75, 0.76, 0.78, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35
    scn.world = world


# Exploded view: (Blender x, y, z) shift per part; +y is towards the front/camera
EXPLODE = {"oled_glass": (0, 26, 0), "oled_pcb": (0, 20, 0), "oled_wires": (0, 20, 0),
           "frame": (0, -16, 0),
           "shell": (0, 0, 0), "cap_-1": (0, 0, 14), "cap_1": (0, 0, 14),
           "switch_-1": (0, -16, 7), "switch_1": (0, -16, 7), "slide_switch": (-14, -16, 0),
           "xiao": (0, -34, 0), "battery": (0, -50, 0), "cover": (0, -68, 0)}
SCREEN_PART = "oled_glass"  # the mock dashboard moves with the glass


def colour_xiao(o, pcb, metal, black):
    """Split the XIAO mesh into its loose parts: board green, big metal parts silver."""
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.separate(type="LOOSE")
    bpy.ops.object.mode_set(mode="OBJECT")
    pieces = list(bpy.context.selected_objects)
    vol = lambda p: p.dimensions.x * p.dimensions.y * p.dimensions.z
    pieces.sort(key=vol, reverse=True)
    for i, p in enumerate(pieces):
        p.data.materials.clear()
        d = sorted(p.dimensions)
        if i == 0:
            p.data.materials.append(pcb)  # the board itself
        elif d[2] > 6:
            p.data.materials.append(metal)  # USB-C shell, RF shield can
        else:
            p.data.materials.append(black)  # chips, buttons, pins
    return pieces


def load_parts(hide=(), explode=False, cut=None):
    body = material("petg_body", PETG_BODY, rough=0.55)
    accent = material("petg_accent", PETG_ACCENT, rough=0.5)
    glass = material("oled_glass", (0.01, 0.01, 0.012), rough=0.05, coat=1.0)
    black = material("plastic_black", (0.02, 0.02, 0.02), rough=0.4)
    metal = material("metal", (0.8, 0.8, 0.82), rough=0.25, metal=1.0)
    pcb = material("pcb", (0.05, 0.25, 0.12), rough=0.4)
    oled_pcb = material("oled_pcb", (0.03, 0.12, 0.35), rough=0.4)
    wires = material("wires", (0.6, 0.08, 0.05), rough=0.5)
    battery = material("battery", (0.7, 0.68, 0.6), rough=0.3, metal=0.6)
    frame_mat = material("petg_frame", PETG_FRAME, rough=0.55)
    mats = {"shell": body, "cover": body, "frame": frame_mat, "cap_-1": accent, "cap_1": accent,
            "oled_glass": glass, "oled_pcb": oled_pcb, "oled_wires": wires,
            "slide_switch": black, "xiao": metal, "battery": battery,
            "switch_-1": black, "switch_1": black}
    cutter = None
    if cut is not None:  # cut-away: remove the printed parts on the +X side of x = cut
        bpy.ops.mesh.primitive_cube_add(size=1, location=(cut + 100, 0, 0))
        cutter = bpy.context.object
        cutter.scale = (200, 400, 400)
        cutter.hide_render = True
    for name, mat in mats.items():
        path = os.path.join(OUT, f"asm_{name}.stl")
        if name in hide or not os.path.exists(path):
            continue
        bpy.ops.wm.stl_import(filepath=path)
        o = bpy.context.selected_objects[0]
        o.rotation_euler = (math.radians(90), 0, 0)
        if explode:
            o.location = Vector(EXPLODE.get(name, (0, 0, 0)))
        o.data.materials.append(mat)
        bpy.context.view_layer.objects.active = o
        if cutter is not None and name in ("shell", "cover", "frame", "cap_-1", "cap_1"):
            m = o.modifiers.new("cut", "BOOLEAN")
            m.operation = "DIFFERENCE"
            m.object = cutter
            m.solver = "EXACT"
        bpy.ops.object.shade_auto_smooth(angle=math.radians(35))
        if name == "xiao":
            try:
                colour_xiao(o, pcb, metal, black)
            except Exception as e:
                print("xiao colouring skipped:", e)
    return -INFO["out"][1] / 2


def text(body, size, x, y, z, align="CENTER"):
    bpy.ops.object.text_add()
    t = bpy.context.object
    t.data.body = body
    t.data.size = size
    t.data.align_x = align
    t.data.align_y = "CENTER"
    # Stand the text up facing +Y (the camera side), reading left to right
    t.rotation_euler = (math.radians(90), 0, math.radians(180))
    t.location = (x, y, z)
    return t


def add_screen(explode=False):
    """Mock dashboard on the OLED: front and rear pressure, like the UI design."""
    s = INFO["screen"]
    glow = material("screen_glow", (0, 0, 0), emit=SCREEN, emit_strength=6.0)
    c = case_to_blender(s["cx"], s["cy"], s["z"] - 0.03)
    if explode:
        c += Vector(EXPLODE[SCREEN_PART])
    w, h = s["w"] * 0.9, s["h"] * 0.9
    parts = [
        # Seen from the front, -X is on the right: FRONT goes at +X (left)
        text("FRONT", h * 0.13, c.x + w / 4, c.y, c.z + h * 0.34),
        text("REAR", h * 0.13, c.x - w / 4, c.y, c.z + h * 0.34),
        text("32.4", h * 0.42, c.x + w / 4, c.y, c.z + h * 0.02),
        text("35.1", h * 0.42, c.x - w / 4, c.y, c.z + h * 0.02),
        text("psi    28 C    psi", h * 0.12, c.x, c.y, c.z - h * 0.34),
    ]
    bpy.ops.mesh.primitive_cube_add(size=1, location=(c.x, c.y, c.z + h * 0.05))
    div = bpy.context.object
    div.scale = (0.25, 0.02, h * 0.55)
    parts.append(div)
    for p in parts:
        p.data.materials.append(glow)


def add_keyring():
    lug = INFO.get("lug")
    if not lug:
        return
    ring = material("split_ring", (0.85, 0.85, 0.87), rough=0.2, metal=1.0)
    r_major, r_minor = 7.0, 0.55
    d = Vector((lug["dir"][0], 0, lug["dir"][1]))  # outward, in Blender xz
    hole = case_to_blender(lug["x"], lug["y"], lug["z"])
    bpy.ops.mesh.primitive_torus_add(major_radius=r_major, minor_radius=r_minor,
                                     major_segments=96, minor_segments=16)
    t = bpy.context.object
    # Ring plane holds the outward direction and the hole axis (depth, Blender Y)
    axis = d.cross(Vector((0, 1, 0))).normalized()
    t.rotation_euler = Vector((0, 0, 1)).rotation_difference(axis).to_euler()
    t.location = hole + d * r_major
    t.data.materials.append(ring)
    bpy.ops.object.shade_smooth()


def floor(z):
    bpy.ops.mesh.primitive_plane_add(size=600, location=(0, 0, z))
    p = bpy.context.object
    p.data.materials.append(material("floor", (0.62, 0.63, 0.65), rough=0.8))


def light(name, loc, energy, size, target=(0, 0, 0)):
    l = bpy.data.objects.new(name, bpy.data.lights.new(name, "AREA"))
    l.data.energy = energy
    l.data.size = size
    l.location = loc
    l.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(l)


def camera(loc, target, lens=85):
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = lens
    cam.data.dof.use_dof = True
    cam.data.dof.focus_distance = (Vector(target) - Vector(loc)).length
    cam.data.dof.aperture_fstop = 8
    cam.location = loc
    cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam


ALL_PARTS = ("shell", "cover", "frame", "cap_-1", "cap_1", "oled_glass", "oled_pcb", "oled_wires",
             "slide_switch", "xiao", "battery", "switch_-1", "switch_1")


def shot(name, cam_loc, target, hide=(), explode=False, cut=None, ring=True, lens=85,
         only=None, ground=True):
    setup()
    if only is not None:  # show just these parts
        hide = tuple(p for p in ALL_PARTS if p not in only)
    bottom = load_parts(hide, explode, cut)
    if "oled_glass" not in hide:
        add_screen(explode)
    if ring and not explode and "shell" not in hide:
        add_keyring()
    if ground:
        floor(bottom - 0.01)
    else:  # looking up at the underside: no floor, and a light from below
        light("under", (40, -60, -160), 60000, 120)
    light("key", (120, 140, 160), 90000, 120)
    light("fill", (-160, 80, 40), 25000, 160)
    light("rim", (-40, -180, 120), 50000, 100)
    light("inside", (-60, -160, 20), 30000, 80)  # lights the open back
    camera(cam_loc, target, lens)
    bpy.context.scene.render.filepath = os.path.join(OUT, f"final_{name}.png")
    bpy.ops.render.render(write_still=True)


def save_scene():
    """Closed device with colours and lights, saved as a .blend to open and orbit in Blender.
    Hide parts with the eye icons in the Outliner (e.g. cover, battery) to look inside."""
    setup()
    bottom = load_parts()
    add_screen()
    add_keyring()
    floor(bottom - 0.01)
    light("key", (120, 140, 160), 90000, 120)
    light("fill", (-160, 80, 40), 25000, 160)
    light("rim", (-40, -180, 120), 50000, 100)
    light("inside", (-60, -160, 20), 30000, 80)
    camera((95, 170, 45), (0, -8, -2))
    scn = bpy.context.scene
    scn.unit_settings.system = "METRIC"
    scn.unit_settings.scale_length = 0.001  # 1 Blender unit = 1 mm
    scn.unit_settings.length_unit = "MILLIMETERS"
    for o in scn.objects:  # names in the Outliner = part names
        if o.type == "MESH" and o.name.startswith("asm_"):
            o.name = o.name[4:]
    path = os.path.join(OUT, "tyred_final.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    print("Saved scene:", path)


SHOTS = {
    # Not a render: saves out/<variant>/tyred_final.blend to open in Blender
    "blend": save_scene,
    # Hero: front three-quarter, display lit
    "front": lambda: shot("front", (95, 170, 45), (0, -8, -2)),
    # Back three-quarter: cover screws and the slide switch knob on the side
    "back": lambda: shot("back", (-130, -150, 40), (0, -8, -4)),
    # Top: the two button caps and the keyring
    "top": lambda: shot("top", (40, 90, 160), (0, -8, 4)),
    # Cover off: battery in the back
    "open_back": lambda: shot("open_back", (-70, -160, 70), (0, -10, 0), hide=("cover",)),
    # Cover and battery off: XIAO, button switches, slide switch
    "open_xiao": lambda: shot("open_xiao", (-70, -160, 70), (0, -10, 0),
                              hide=("cover", "battery")),
    # Cut-away: printed parts sliced through the right button, inside parts left whole
    "cutaway": lambda: shot("cutaway", (170, 60, 70), (0, -8, 0), cut=9.25,
                            ring=False),
    # Exploded: every part pulled apart front to back
    "exploded": lambda: shot("exploded", (215, 130, 125), (0, -28, 0), explode=True, lens=60),

    # ---- every side of the closed case
    "side_front": lambda: shot("side_front", (0, 160, 8), (0, -9, 0)),
    "side_back": lambda: shot("side_back", (0, -178, 8), (0, -9, 0)),
    "side_left": lambda: shot("side_left", (-170, -9, 8), (0, -9, 0)),  # slide switch
    "side_right": lambda: shot("side_right", (170, -9, 8), (0, -9, 0)),
    "side_top": lambda: shot("side_top", (0, -8.9, 170), (0, -9, 0)),  # button caps
    "side_bottom": lambda: shot("side_bottom", (0, -9.1, -170), (0, -9, 0), ground=False),  # USB-C

    # ---- inside, one layer at a time (seen from the back)
    # Cover, battery and XIAO off: the inner frame with both button switches
    "open_frame": lambda: shot("open_frame", (-70, -160, 70), (0, -10, 0),
                               hide=("cover", "battery", "xiao")),
    # Frame off too: the back of the display on its 4 pins
    "open_display": lambda: shot("open_display", (-70, -160, 70), (0, -10, 0),
                                 only=("shell", "cap_-1", "cap_1", "oled_glass", "oled_pcb",
                                       "oled_wires")),
    # The empty shell: pins, standoffs, screw bosses
    "open_shell": lambda: shot("open_shell", (-70, -160, 70), (0, -10, 0),
                               only=("shell", "cap_-1", "cap_1")),
    # Cut through the middle: display header, XIAO, USB-C, battery
    "cutaway_middle": lambda: shot("cutaway_middle", (170, 60, 70), (0, -8, 0), cut=0.0, ring=False),
    # Cut through the left button and the slide switch
    "cutaway_left": lambda: shot("cutaway_left", (170, 60, 70), (0, -8, 0), cut=-9.25, ring=False),

    # ---- the printed parts on their own
    "part_frame": lambda: shot("part_frame", (-70, -160, 80), (0, -9, 0), only=("frame",)),
    "part_frame_front": lambda: shot("part_frame_front", (80, 150, 70), (0, -6, 0), only=("frame",)),
    "part_cover": lambda: shot("part_cover", (80, 130, 70), (0, -16, 0), only=("cover",)),
}

# blender -b -P render_final.py -- <variant> [shot ...]   (default: every shot)
for n in (args[1:] or [k for k in SHOTS if k != "blend"]):
    SHOTS[n]()
