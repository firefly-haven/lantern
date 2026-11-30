# Lantern head v1: Dell M110 + Pi 4 + MPU-6050 (GY-521) + Arducam on a 1/4"-20 tripod screw.
# World frame: Z up, +Y = projection direction, origin = tripod screw axis at the base underside.
# Printed bodies: "Base" (lower deck, posts, standoffs, captive 1/4-20 nut) and
# "Top Deck" (projector seat, side fences, camera bracket). "(ref)" bodies are purchased parts.

PARAMS = [
    ("proj_w", "104 mm", "mm", "Dell M110 width (X)"),
    ("proj_d", "105.3 mm", "mm", "Dell M110 depth (Y)"),
    ("proj_h", "36.5 mm", "mm", "Dell M110 height"),
    ("lens_x", "-25 mm", "mm", "Projector lens X (approx, measure)"),
    ("lens_dz", "18 mm", "mm", "Projector lens height above its base (approx)"),
    ("frame_w", "112 mm", "mm", "Deck width/depth"),
    ("post_s", "10 mm", "mm", "Corner post size"),
    ("base_t", "10 mm", "mm", "Base deck thickness"),
    ("nut_af", "11.4 mm", "mm", "1/4-20 hex nut pocket across flats (7/16 in + clr)"),
    ("nut_floor", "3 mm", "mm", "Material under the captive nut"),
    ("tri_r", "3.3 mm", "mm", "1/4-20 clearance radius"),
    ("pi_so", "6 mm", "mm", "Pi standoff height"),
    ("pi_x0", "-40 mm", "mm", "Pi board HDMI-side edge X"),
    ("deck_z0", "36 mm", "mm", "Top deck underside Z"),
    ("deck_t", "6 mm", "mm", "Top deck thickness"),
    ("deck_y1", "72 mm", "mm", "Top deck front edge (camera shelf)"),
    ("fence_h", "6 mm", "mm", "Side fence height"),
    ("cam_x", "31 mm", "mm", "Camera lens X (baseline = cam_x - lens_x)"),
    ("brk_y0", "56 mm", "mm", "Camera bracket rear face Y"),
    ("brk_t", "3 mm", "mm", "Camera bracket thickness"),
    ("cam_so", "4 mm", "mm", "Camera standoff length"),
    # derived
    ("fh", "frame_w / 2", "mm", "(derived) half frame"),
    ("deck_top", "deck_z0 + deck_t", "mm", "(derived)"),
    ("pcb_z", "base_t + pi_so", "mm", "(derived) Pi PCB underside"),
    ("lens_z", "deck_top + lens_dz", "mm", "(derived) optical axis Z"),
    ("cam_top", "lens_z + 9.46 mm", "mm", "(derived) Arducam board top (lens 9.46 below top)"),
    ("brk_y1", "brk_y0 + brk_t", "mm", "(derived)"),
    ("cam_y0", "brk_y1 + cam_so", "mm", "(derived) Arducam PCB rear"),
]


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    c = Ctx(design, PARAMS)
    ev = c.ev

    # ---------------- Base (printed) ----------------
    c.part("Base")
    c.ext("z", "0 mm", "base_t", [("rect", "-fh", "fh", "-fh", "fh")], NEW)
    base = c.body
    # corner posts
    for sx in (-1, 1):
        for sy in (-1, 1):
            xa, xb = (f"fh - post_s", "fh") if sx > 0 else ("-fh", "-fh + post_s")
            ya, yb = (f"fh - post_s", "fh") if sy > 0 else ("-fh", "-fh + post_s")
            c.ext("z", "base_t", "deck_z0", [("rect", xa, xb, ya, yb)], JOIN, targets=[base])
    # Pi standoffs (Pi long axis along Y, USB/Ethernet to the rear, HDMI side at pi_x0)
    pi_holes = [(f"pi_x0 + {v} mm", f"{42.5 - u} mm") for u in (3.5, 61.5) for v in (3.5, 52.5)]
    for hx, hy in pi_holes:
        c.ext("z", "base_t", "pcb_z", [("circ", hx, hy, "3 mm")], JOIN, targets=[base])
    # IMU standoffs (GY-521, two holes at the +Y end)
    imu_holes = [("26.5 mm", "8 mm"), ("37.5 mm", "8 mm")]
    for hx, hy in imu_holes:
        c.ext("z", "base_t", "base_t + 4 mm", [("circ", hx, hy, "2.75 mm")], JOIN, targets=[base])
    # pilot holes: M2.5 for Pi, M3 for IMU and posts
    c.ext("z", "base_t", "pcb_z", [("circ", hx, hy, "1.1 mm") for hx, hy in pi_holes], CUT, targets=[base])
    c.ext("z", "base_t", "base_t + 4 mm", [("circ", hx, hy, "1.25 mm") for hx, hy in imu_holes], CUT, targets=[base])
    posts = [(f"{sx}*(fh - post_s / 2)", f"{sy}*(fh - post_s / 2)") for sx in (-1, 1) for sy in (-1, 1)]
    c.ext("z", "deck_z0 - 12 mm", "deck_z0", [("circ", px, py, "1.25 mm") for px, py in posts], CUT, targets=[base])
    # captive 1/4-20 nut: hex pocket from the top, clearance hole through
    R = "nut_af / sqrt(3)"
    hexpts = [(f"({R}) * {math.cos(math.radians(60 * i)):.6f}", f"({R}) * {math.sin(math.radians(60 * i)):.6f}") for i in range(6)]
    c.ext("z", "nut_floor", "base_t", [("poly", hexpts)], CUT, targets=[base])
    c.ext("z", "0 mm", "nut_floor", [("circ", "0 mm", "0 mm", "tri_r")], CUT, targets=[base])

    # ---------------- Top deck + camera bracket (printed) ----------------
    c.part("Top Deck")
    c.ext("z", "deck_z0", "deck_top", [("rect", "-fh", "fh", "-fh", "deck_y1")], NEW)
    deck = c.body
    for xa, xb in (("proj_w / 2 + 0.5 mm", "fh"), ("-fh", "-proj_w / 2 - 0.5 mm")):
        c.ext("z", "deck_top", "deck_top + fence_h", [("rect", xa, xb, "-40 mm", "40 mm")], JOIN, targets=[deck])
    c.ext("z", "deck_top", "cam_top + 2.5 mm", [("rect", "cam_x - 16 mm", "cam_x + 16 mm", "brk_y0", "brk_y1")], JOIN, targets=[deck])
    cam_holes = [(f"cam_x {s} 10.5 mm", z) for s in ("-", "+") for z in ("cam_top - 2 mm", "cam_top - 14.5 mm")]
    c.ext("y", "brk_y1", "cam_y0", [("circ", hx, hz, "2.5 mm") for hx, hz in cam_holes], JOIN, targets=[deck])
    c.ext("y", "brk_y0", "cam_y0", [("circ", hx, hz, "1.1 mm") for hx, hz in cam_holes], CUT, targets=[deck])
    # projector screw hole, post screw clearance, camera ribbon slot
    c.ext("z", "deck_z0", "deck_top", [("circ", "0 mm", "0 mm", "tri_r")] +
          [("circ", px, py, "1.7 mm") for px, py in posts], CUT, targets=[deck])
    c.ext("z", "deck_z0", "deck_top", [("rect", "cam_x - 8.5 mm", "cam_x + 8.5 mm", "brk_y1 + 0.5 mm", "cam_y0 - 0.5 mm")], CUT, targets=[deck])

    # ---------------- Reference parts ----------------
    c.part("Dell M110 (ref)")
    c.ext("z", "deck_top", "deck_top + proj_h", [("rect", "-proj_w / 2", "proj_w / 2", "-proj_d / 2", "proj_d / 2")], NEW)
    c.part("Dell M110 lens (ref)")
    c.ext("y", "proj_d / 2", "proj_d / 2 + 3 mm", [("circ", "lens_x", "lens_z", "11 mm")], NEW)

    c.part("Pi 4 PCB (ref)")
    c.ext("z", "pcb_z", "pcb_z + 1.6 mm", [("rect", "pi_x0", "pi_x0 + 56 mm", "-42.5 mm", "42.5 mm")], NEW)
    c.ext("z", "pcb_z", "pcb_z + 1.6 mm", [("circ", hx, hy, "1.35 mm") for hx, hy in pi_holes], CUT)
    c.part("Pi 4 USB-Ethernet (ref)")
    c.ext("z", "pcb_z + 1.6 mm", "pcb_z + 17.6 mm", [("rect", "pi_x0 + 2 mm", "pi_x0 + 54 mm", "-44.5 mm", "-25 mm")], NEW)

    c.part("MPU-6050 GY-521 (ref)")
    c.ext("z", "base_t + 4 mm", "base_t + 5.6 mm", [("rect", "24 mm", "40 mm", "-10.5 mm", "10.5 mm")], NEW)
    c.ext("z", "base_t + 4 mm", "base_t + 5.6 mm", [("circ", hx, hy, "1.5 mm") for hx, hy in imu_holes], CUT)

    c.part("Arducam PCB (ref)")
    c.ext("y", "cam_y0", "cam_y0 + 1.6 mm", [("rect", "cam_x - 12.5 mm", "cam_x + 12.5 mm", "cam_top - 24 mm", "cam_top")], NEW)
    c.ext("y", "cam_y0", "cam_y0 + 1.6 mm", [("circ", hx, hz, "1.1 mm") for hx, hz in cam_holes], CUT)
    c.part("Arducam lens (ref)")
    c.ext("y", "cam_y0 + 1.6 mm", "cam_y0 + 6.6 mm", [("rect", "cam_x - 4.25 mm", "cam_x + 4.25 mm", "lens_z - 4.25 mm", "lens_z + 4.25 mm")], NEW)

    c.part("1/4-20 tripod nut (ref)")
    Rn = "11.11 mm / sqrt(3)"
    nutpts = [(f"({Rn}) * {math.cos(math.radians(60 * i)):.6f}", f"({Rn}) * {math.sin(math.radians(60 * i)):.6f}") for i in range(6)]
    c.ext("z", "nut_floor", "nut_floor + 5.56 mm", [("poly", nutpts)], NEW)
    c.ext("z", "nut_floor", "nut_floor + 5.56 mm", [("circ", "0 mm", "0 mm", "3.17 mm")], CUT)

    c.part("1/4-20 projector screw (ref)")
    c.ext("z", "deck_z0 - 6.35 mm", "deck_z0", [("circ", "0 mm", "0 mm", "4.76 mm")], NEW)
    c.ext("z", "deck_z0", "deck_top", [("circ", "0 mm", "0 mm", "3.17 mm")], JOIN)

    # appearance: make refs visually distinct
    lib = app.materialLibraries.itemByName("Fusion Appearance Library")
    def look(prefix, name):
        a = lib.appearances.itemByName(name) if lib else None
        if a:
            for b in c.find(prefix):
                b.appearance = a
    look("Dell", "Plastic - Matte (Black)")
    look("Pi 4", "Plastic - Glossy (Green)")
    look("MPU", "Plastic - Glossy (Blue)")
    look("Arducam", "Plastic - Glossy (Blue)")
    look("1/4", "Steel - Satin")
    print("built", design.timeline.count, [b.name for b in c.root.bRepBodies])
