# tyred enclosure

Handlebar case for a 0.96" SSD1306 OLED, a Seeed XIAO ESP32C3, two buttons and a small LiPo,
with a GoPro-style mount on the back. Two variants:

| Variant | Size (closed, no mount) | Buttons | Notes |
|---|---|---|---|
| `enclosure_top_buttons.py` (B) | 34 × 38 × 20 mm | 2 on the top edge | thinnest, handheld (flat back; `GOPRO_MOUNT = True` adds the mount). Keyring lug on the top-right corner (`KEYRING = False` removes it; it sticks out ~4 mm). 6×6×5 mm switches under printed caps in the top; slide power switch in the left wall; a printed inner frame holds every part (no glue); cover hooks in at the top, 2 screws at the bottom. 402025 battery |
| `enclosure_front_buttons.py` (A, draft) | 32 × 43 × 22 mm | 2 under the display | bigger, easier to press with gloves. Printed caps + switch plate, 4 cover screws. 402030 battery |

```bash
/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd enclosure_top_buttons.py   # -> out/enclosure_top_buttons/
/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd enclosure_front_buttons.py # -> out/enclosure_front_buttons/
blender -b -P render.py                                                                 # preview PNGs for each
blender -b -P render_final.py                                                           # photo-style final_*.png of B (~3 min)
```

Pages (3D viewer, parts spec, measurement form), served by a small local server:

```bash
python3 measure_server.py      # in hardware/enclosure
```

- `http://localhost:8765/viewer.html`: rotate, explode, cut away, click a part for its size and what holds it
- `http://localhost:8765/gallery.html`: every render from `render_final.py` (all sides, inside layer by layer, cut-aways, single parts)
- `http://localhost:8765/parts_spec.html`: datasheet-style drawings of the bought parts, and the wiring plan
- `http://localhost:8765/measure.html`: type in your caliper readings. Save writes `measurements.json`,
  which `parts.py` reads on the next build; those values override the ones in `parts.py`.

`render_final.py` renders the closed device with print colours, the real XIAO and switch
meshes, a split ring in the keyring lug and a mock dashboard on the display. Change the
filament colours at the top of the script (`PETG_BODY`, `PETG_ACCENT`).

Every dimension is a parameter at the top of each script. The build checks that no
two parts overlap and prints "interference: none". Variant B also nudges every part in all
6 directions and prints how far it can travel before it hits a stop ("movement: every part is held").

## Measure before printing

The model uses typical sizes. Measure your parts and update these parameters:

- `OLED` in `parts.py`: 0.96" modules vary (26–30 mm boards). Only the glass and lit-area
  sizes come from a datasheet; the board size, thickness and hole spacing are guesses.
- `VIEW`, `VIEW_DY`: the window must line up with the lit pixels, not with the glass.
- `XIAO`, `USB_Z`: taken from Seeed's STEP model (`models/xiao_esp32c3.step`, from the
  Seeed XIAO ESP32C3 download). The script places the real model when the file is there.
- `parts.py`: the two switches. Calipers gave most sizes; still to measure: the slide
  switch's body width, plate width and knob travel, and the tact switch's leg spacing.
- `BATTERY` in `parts.py`: the LiPo you buy. The case grows with it: its height follows the battery's length, its depth the thickness.

## Parts

For variant A. Variant B differs: two 6×6×5 mm tact switches under 2 printed caps (no switch plate), a mini slide switch with a 20 mm mounting flange (11 × 5.2 mm body, lugs bent flat after soldering) glued inside the left wall, 2 cover screws, and a 402025 battery (4 × 20 × 25 mm), which fits behind the 28 mm display.

| Part | Notes |
|---|---|
| Seeed XIAO ESP32C3 | stick its FPC antenna flat inside the cover, away from the battery |
| 0.96" SSD1306 I2C OLED, 4-pin | solder wires straight to the pins and trim the header |
| 2 × 6×6×5 mm through-hole tact switches | mounted on `switch_plate` |
| 402030 LiPo (≈200 mAh, 4 × 20 × 30 mm), JST or bare leads | stands upright behind the XIAO; to its BAT+/BAT− pads |
| SS12D00 mini slide switch | in series with BAT+, sits in the side slot |
| 5 × M2×6 self-tapping screws | 4 for the cover, 1 for the switch plate |
| Optional 0.75 mm clear PETG/acrylic, 27 × 16.5 mm | variant A only: lens over the display, glued in its pocket. Variant B has no lens: the display's glass sits in a pocket in the front wall |
| GoPro 3-prong handlebar mount + M5 bolt | standard |

## How variant B holds its parts

Nothing is glued. A printed inner frame sits between the OLED and the XIAO:

| Part | Held by |
|---|---|
| OLED | its glass in a 0.8 mm pocket in the front wall, 4 pins through its holes, the frame behind |
| Inner frame | cavity walls around it, OLED in front, the cover behind (through its 2 legs) |
| Button switches | a pocket in the frame each: floor, 2 rails, and a ledge underneath that takes the press |
| Button caps | flange inside the top wall, switch stem underneath |
| XIAO | lies on the frame, top edge under 2 hooks, rails at the corners; a tooth on the cover stops just behind the USB-C |
| Slide switch | body and plate inside the case, only the knob outside, through its slot; plate between 2 stops on the frame, pressed to the wall by 2 fingers on the cover |
| Battery | between the XIAO and the cover, boxed in by 2 side bars and the lip on the cover |

The USB-C opening is a notch open to the back rim, so the XIAO drops straight in; the
cover's tooth closes the notch.

Wire room in the frame (the viewer's "Wire paths" button shows these spaces):

- a centre channel, 10 mm wide and 2 mm deep, from the OLED header down to the XIAO
- a window under the XIAO, 2 mm deep, so wires reach its pads from underneath
- two leg slots under each button switch, one each side of the ledge it stands on: the 4
  legs stay straight and hang down through them
- lug space for the slide switch: its 3 lugs sit midway between the XIAO's pads and the
  battery, about 1.5 mm from each
- 1.5 mm gaps left and right of the XIAO, for the battery and slide-switch wires

Button wiring: a 6×6 tact switch has 4 legs in 2 connected pairs. The 2 legs on the same
side face are the 2 contacts (check with a multimeter; if in doubt use 2 diagonal legs).
Put that face towards the centre channel. One leg goes to the GPIO pad (D1 or D3), the
other to GND; both switches can share one GND wire. No resistors: turn on the pin's
internal pull-up in firmware, and a press reads low. Leave all 4 legs straight; the unused 2 just sit in the outer slot.

The slide switch's 3 lugs reach about 2 mm over the XIAO's left row of pads, 1.5 mm above
them. Cover the solder joints with heat-shrink or tape.

`parts.py` holds the sizes of every bought part (both switches, the XIAO, the OLED and the
battery) and says where each number comes from: calipers, Seeed's 3D model, a datasheet, or
a guess. The case is built from it. `python3 spec_sheet.py` draws them, datasheet style, with
the wiring plan, into `parts_spec.html`.

Assembly order (the viewer walks through it): caps, OLED, frame with both button switches,
slide switch, XIAO (top edge under the hooks first), battery, cover.

Measure before trusting the fit: `OLED_GLASS[2]` and `OLED_PCB[2]` (the frame sits 0.15 mm
behind the OLED), `OLED_HOLE_D`, and the slide switch (`SLIDE_*`).

## Printing (PETG or ASA for outdoor use; PLA softens in hot sun)

Only print the files without the `asm_` prefix. The `asm_*.stl` files (OLED, XIAO,
battery, switches) are stand-ins for the parts you buy, used for the fit check and renders.
The STLs are already turned to their printing orientation.

Variant B (`out/enclosure_top_buttons/`): print 5 parts. `tyred_print.3mf` has all of them
laid out on one plate: open it in OrcaSlicer (File > Open project / drag it in) and slice.

| File | Orientation | Notes |
|---|---|---|
| `shell.stl` | front face down | no supports |
| `cover.stl` | flat outer face down, lip up | no supports |
| `button_cap.stl` | flange down, print 2 | 0.12 mm layers for a smooth face |
| `frame.stl` | flat face down, walls up | no supports; the two small hooks have 45° undersides |

Variant A (`out/enclosure_front_buttons/`): print 5 parts.

| File | Orientation | Notes |
|---|---|---|
| `shell.stl` | front face down | no supports |
| `cover.stl` | mount fingers up, lip down | supports "on build plate only", inside the lip |
| `button_cap.stl` | flange down, print 2 | 0.12 mm layers for a smooth face |
| `switch_plate.stl` | flat | or use a cut piece of 2.54 mm perfboard |

0.2 mm layers, 3 walls, 25 % infill. Print the cover first (quick) to check the fit before the shell.

## Assembly order

1. Glue the lens into its pocket (optional).
2. Seat the OLED glass-first over the four locating pins.
3. Drop the two caps into their holes, then screw the switch plate (switches facing forward) onto the post between them.
4. Wire up, then place the XIAO behind the switch plate and display, USB-C into the bottom opening, then the battery behind it.
5. Fit the slide switch in the side slot (hot glue).
6. Close the cover. The lip keeps out splashes; add a bead of silicone for real rain.

## Wiring

| From | XIAO pin |
|---|---|
| OLED VCC / GND | 3V3 / GND |
| OLED SDA / SCL | D4 (GPIO6) / D5 (GPIO7) |
| Left button | D1 (GPIO3) → GND, internal pull-up |
| Right button | D3 (GPIO5) → GND, internal pull-up |
| LiPo + (via slide switch) / − | BAT+ / BAT− pads |

D0, D8 and D9 are ESP32-C3 strapping pins, so the buttons avoid them.
