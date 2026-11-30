# Lantern head v3 — dimensions sourced from datasheets / manuals (see notes at bottom).
# World frame: Z up, +Y = projection direction, origin = tripod screw axis at the base underside.
# Printed: Base, Top Deck (+ camera ear, gantry legs), Focus Rail (bar + servo bracket),
#          Focus Carriage (sleeve + fork + yoke), Focus Tab Cap.  "(ref)" bodies are purchased parts.

PARAMS = [
    # Dell M110 (User's Guide p.8/20/59): W 105.3 x D 104 x H 36.5, 1/4"-20 insert at bottom centre
    ("proj_w", "105.3 mm", "mm", "Dell M110 width (X)"),
    ("proj_d", "104 mm", "mm", "Dell M110 depth (Y)"),
    ("proj_h", "36.5 mm", "mm", "Dell M110 height"),
    ("lens_x", "-22.5 mm", "mm", "Lens axis X (scaled from manual iso drawing; lens is front-right seen from the front)"),
    ("lens_dz", "15.4 mm", "mm", "Lens axis height above projector base (scaled)"),
    ("lens_od", "28 mm", "mm", "Lens bezel OD (scaled)"),
    ("tab_yc", "38 mm", "mm", "Focus tab centre Y (~14 mm behind front edge, scaled)"),
    ("tab_w", "5 mm", "mm", "Focus tab width X (estimate)"),
    ("tab_l", "6 mm", "mm", "Focus tab length Y (estimate)"),
    ("rec_w", "26 mm", "mm", "Focus recess width X (scaled)"),
    ("rec_l", "10 mm", "mm", "Focus recess length Y (scaled)"),
    ("rec_d", "3 mm", "mm", "Focus recess depth (estimate)"),
    # frame
    ("frame_w", "120 mm", "mm", "Deck width/depth"),
    ("post_s", "10 mm", "mm", "Corner post size"),
    ("base_t", "10 mm", "mm", "Base deck thickness"),
    ("nut_af", "11.4 mm", "mm", "1/4-20 hex nut pocket across flats (7/16 in + clr)"),
    ("nut_floor", "4 mm", "mm", "Material under the captive nut"),
    ("tri_r", "3.3 mm", "mm", "1/4-20 clearance radius (tripod)"),
    ("pscr_r", "3.75 mm", "mm", "Projector screw hole radius (+/-0.6 mm insert position tolerance)"),
    ("pi_so", "6 mm", "mm", "Pi standoff height"),
    ("pi_x0", "-40 mm", "mm", "Pi board HDMI-side edge X"),
    ("deck_z0", "44 mm", "mm", "Top deck underside Z (room for GPIO Dupont plugs)"),
    ("deck_t", "6 mm", "mm", "Top deck thickness"),
    ("deck_y1", "72 mm", "mm", "Camera ear front edge"),
    ("fence_h", "3 mm", "mm", "Side locator height (keeps side vents clear)"),
    ("leg_gap", "2 mm", "mm", "Air gap between gantry legs and projector sides"),
    # camera (RPi Camera Module 3 / Arducam same footprint: 25 x 23.862, holes 21 x 12.5)
    ("cam_x", "-64 mm", "mm", "Camera lens X (beside the lens, clear of the front fan grille)"),
    ("brk_y0", "56 mm", "mm", "Camera bracket rear face Y"),
    ("brk_t", "3 mm", "mm", "Camera bracket thickness"),
    ("cam_so", "4 mm", "mm", "Camera standoff length (FPC connector is 3.2 mm deep)"),
    # autofocus (SG90: body 22.5 x 12.2 x 22.7, ears 32.2 x 2.5 at 15.9, holes 27.2, spline top 29.9)
    ("horn_r", "16 mm", "mm", "Yoke pin radius on the SG90 single-arm horn"),
    ("cap_top", "12 mm", "mm", "Tab cap top above projector top"),
    # derived
    ("fh", "frame_w / 2", "mm", "(derived) half frame"),
    ("deck_top", "deck_z0 + deck_t", "mm", "(derived)"),
    ("ptop", "deck_top + proj_h", "mm", "(derived) projector top Z"),
    ("pcb_z", "base_t + pi_so", "mm", "(derived) Pi PCB underside"),
    ("lens_z", "deck_top + lens_dz", "mm", "(derived) optical axis Z"),
    ("pfy", "proj_d / 2", "mm", "(derived) projector front face Y"),
    ("cam_bot", "lens_z - 9.462 mm", "mm", "(derived) camera PCB bottom (FPC edge down)"),
    ("cam_top", "cam_bot + 23.862 mm", "mm", "(derived)"),
    ("brk_y1", "brk_y0 + brk_t", "mm", "(derived)"),
    ("cam_y0", "brk_y1 + cam_so", "mm", "(derived) camera PCB rear"),
    ("leg_x0", "proj_w / 2 + leg_gap", "mm", "(derived) gantry leg inner face"),
    ("bar_y0", "22.2 mm", "mm", "Rail bar rear"),
    ("bar_y1", "30.2 mm", "mm", "Rail bar front"),
    ("bar_z0", "ptop + 5.8 mm", "mm", "(derived) rail bar underside"),
    ("srv_z", "ptop + 9.1 mm", "mm", "(derived) servo shaft Z (body 3 mm above projector top)"),
    ("spl_y", "14.4 mm", "mm", "SG90 spline top / horn rear face Y"),
]


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    design.designType = adsk.fusion.DesignTypes.ParametricDesignType
    c = Ctx(design, PARAMS)

    def hexpts(R):
        return [(f"({R}) * {math.cos(math.radians(60 * i)):.6f}", f"({R}) * {math.sin(math.radians(60 * i)):.6f}") for i in range(6)]

    posts = [(f"{sx}*(fh - post_s / 2)", f"{sy}*(fh - post_s / 2)") for sx in (-1, 1) for sy in (-1, 1)]
    pi_holes = [(f"pi_x0 + {v} mm", f"{42.5 - u} mm") for u in (3.5, 61.5) for v in (3.5, 52.5)]
    imu_holes = [("37.6 mm", "-7.6 mm"), ("37.6 mm", "7.6 mm")]   # GY-521: 2x M3, 15.2 CTC

    # ================= Base =================
    c.part("Base")
    c.ext("z", "0 mm", "base_t", [("rect", "-fh", "fh", "-fh", "fh")], NEW)
    base = c.body
    for px, py in posts:
        c.ext("z", "base_t", "deck_z0", [("rect", f"({px}) - post_s / 2", f"({px}) + post_s / 2",
                                          f"({py}) - post_s / 2", f"({py}) + post_s / 2")], JOIN, targets=[base])
    for hx, hy in pi_holes:
        c.ext("z", "base_t", "pcb_z", [("circ", hx, hy, "3 mm")], JOIN, targets=[base])
    for hx, hy in imu_holes:
        c.ext("z", "base_t", "base_t + 4 mm", [("circ", hx, hy, "3 mm")], JOIN, targets=[base])
    c.ext("z", "base_t", "pcb_z", [("circ", hx, hy, "1.1 mm") for hx, hy in pi_holes], CUT, targets=[base])
    c.ext("z", "base_t", "base_t + 4 mm", [("circ", hx, hy, "1.25 mm") for hx, hy in imu_holes], CUT, targets=[base])
    # posts: M3 x 40 from below (counterbore 9 deep) so the deck+projector drops on last
    c.ext("z", "9 mm", "deck_z0", [("circ", px, py, "1.7 mm") for px, py in posts], CUT, targets=[base])
    c.ext("z", "0 mm", "9 mm", [("circ", px, py, "3.1 mm") for px, py in posts], CUT, targets=[base])
    # captive 1/4-20 nut
    c.ext("z", "nut_floor", "base_t", [("poly", hexpts("nut_af / sqrt(3)"))], CUT, targets=[base])
    c.ext("z", "0 mm", "nut_floor", [("circ", "0 mm", "0 mm", "tri_r")], CUT, targets=[base])

    # ================= Top deck =================
    c.part("Top Deck")
    c.ext("z", "deck_z0", "deck_top", [("rect", "-fh", "fh", "-fh", "fh")], NEW)
    deck = c.body
    # camera ear (front-left, -X side next to the lens)
    c.ext("z", "deck_z0", "deck_top", [("rect", "cam_x - 18 mm", "-fh + 1 mm", "30 mm", "deck_y1")], JOIN, targets=[deck])
    c.ext("z", "deck_z0", "deck_top", [("rect", "cam_x - 18 mm", "cam_x + 18 mm", "fh - 1 mm", "deck_y1")], JOIN, targets=[deck])
    # low side locators
    for xa, xb in (("proj_w / 2 + 0.5 mm", "proj_w / 2 + 3.5 mm"), ("-proj_w / 2 - 3.5 mm", "-proj_w / 2 - 0.5 mm")):
        c.ext("z", "deck_top", "deck_top + fence_h", [("rect", xa, xb, "-40 mm", "40 mm")], JOIN, targets=[deck])
    # gantry legs
    for xa, xb in (("leg_x0", "leg_x0 + 5 mm"), ("-leg_x0 - 5 mm", "-leg_x0")):
        c.ext("z", "deck_top", "bar_z0", [("rect", xa, xb, "bar_y0", "bar_y1")], JOIN, targets=[deck])
    leg_c = [(f"{sx}*(leg_x0 + 2.5 mm)", "(bar_y0 + bar_y1) / 2") for sx in (-1, 1)]
    c.ext("z", "bar_z0 - 10 mm", "bar_z0", [("circ", lx, ly, "1.25 mm") for lx, ly in leg_c], CUT, targets=[deck])
    # camera bracket + gussets + standoffs
    c.ext("z", "deck_top", "cam_top + 2.5 mm", [("rect", "cam_x - 16 mm", "cam_x + 16 mm", "brk_y0", "brk_y1")], JOIN, targets=[deck])
    for xa, xb in (("cam_x - 16 mm", "cam_x - 13.5 mm"), ("cam_x + 13.5 mm", "cam_x + 16 mm")):
        c.ext("x", xa, xb, [("poly", [("brk_y1", "deck_top"), ("deck_y1 - 1 mm", "deck_top"), ("brk_y1", "deck_top + 20 mm")])], JOIN, targets=[deck])
    cam_holes = [(f"cam_x {s} 10.5 mm", z) for s in ("-", "+") for z in ("cam_top - 2 mm", "cam_top - 14.5 mm")]
    c.ext("y", "brk_y1", "cam_y0", [("circ", hx, hz, "2.3 mm") for hx, hz in cam_holes], JOIN, targets=[deck])
    c.ext("y", "brk_y0", "cam_y0", [("circ", hx, hz, "0.9 mm") for hx, hz in cam_holes], CUT, targets=[deck])
    # holes: projector screw, post pilots (blind from below), camera FPC slot
    c.ext("z", "deck_z0", "deck_top", [("circ", "0 mm", "0 mm", "pscr_r")], CUT, targets=[deck])
    c.ext("z", "deck_z0", "deck_z0 + 5 mm", [("circ", px, py, "1.25 mm") for px, py in posts], CUT, targets=[deck])
    c.ext("z", "deck_z0", "deck_top", [("rect", "cam_x - 9 mm", "cam_x + 9 mm", "brk_y1 + 0.4 mm", "cam_y0 - 0.2 mm")], CUT, targets=[deck])

    # ================= Focus rail (bar + servo bracket) =================
    c.part("Focus Rail")
    c.ext("z", "bar_z0", "bar_z0 + 6 mm", [("rect", "-leg_x0 - 5 mm", "leg_x0 + 5 mm", "bar_y0", "bar_y1")], NEW)
    rail = c.body
    c.ext("z", "ptop + 2 mm", "bar_z0 + 6 mm", [("rect", "4 mm", "12 mm", "spl_y - 17 mm", "bar_y0 + 0.5 mm")], JOIN, targets=[rail])
    c.ext("y", "spl_y - 17 mm", "spl_y - 14 mm", [("rect", "-38 mm", "12 mm", "ptop + 2 mm", "srv_z + 7.5 mm")], JOIN, targets=[rail])
    c.ext("y", "spl_y - 17 mm", "spl_y - 14 mm", [("rect", "lens_x - 6.1 mm", "lens_x + 16.8 mm", "ptop + 1 mm", "srv_z + 6.4 mm")], CUT, targets=[rail])
    c.ext("y", "spl_y - 17 mm", "spl_y - 14 mm", [("circ", f"lens_x + 5.35 mm {s} 13.6 mm", "srv_z", "0.8 mm") for s in ("-", "+")], CUT, targets=[rail])
    c.ext("z", "bar_z0", "bar_z0 + 6 mm", [("circ", lx, ly, "1.7 mm") for lx, ly in leg_c], CUT, targets=[rail])

    # ================= Focus carriage (sleeve + fork + yoke) =================
    c.part("Focus Carriage")
    c.ext("x", "lens_x - 8 mm", "lens_x + 8 mm", [("rect", "bar_y0 - 2.8 mm", "bar_y1 + 2.8 mm", "bar_z0 - 2.8 mm", "bar_z0 + 8.8 mm")], NEW)
    car = c.body
    c.ext("x", "lens_x - 8 mm", "lens_x + 8 mm", [("rect", "bar_y0 - 0.3 mm", "bar_y1 + 0.3 mm", "bar_z0 - 0.3 mm", "bar_z0 + 6.3 mm")], CUT, targets=[car])
    # fork in front of the sleeve, open slot straddles the tab cap
    # 1.5 mm-tall jaws (5.4 mm gap) grip the cap pin; the wide relief above lets the radial pin tilt +/-28 deg
    c.ext("y", "bar_y1 + 2.8 mm", "tab_yc + 3 mm", [("rect", "lens_x - 9.5 mm", "lens_x + 9.5 mm", "ptop + 3 mm", "ptop + 16.6 mm")], JOIN, targets=[car])
    c.ext("y", "bar_y1 + 2.8 mm", "tab_yc + 3 mm", [("rect", "lens_x - 2.7 mm", "lens_x + 2.7 mm", "ptop + 3 mm", "ptop + 5 mm")], CUT, targets=[car])
    c.ext("y", "bar_y1 + 2.8 mm", "tab_yc + 3 mm", [("rect", "lens_x - 7.1 mm", "lens_x + 7.1 mm", "ptop + 4.5 mm", "ptop + 14 mm")], CUT, targets=[car])
    # yoke plate behind the sleeve, vertical slot for the horn pin
    c.ext("y", "bar_y0 - 5.8 mm", "bar_y0 - 2.8 mm", [("rect", "lens_x - 5 mm", "lens_x + 5 mm", "bar_z0 - 2.8 mm", "srv_z + horn_r + 3 mm")], JOIN, targets=[car])
    c.ext("y", "bar_y0 - 5.8 mm", "bar_y0 - 2.8 mm", [("slot", "lens_x", "srv_z + 6.2 mm", "srv_z + horn_r", "1.15 mm")], CUT, targets=[car])

    # ================= Focus tab cap (press fit over the tab) =================
    c.part("Focus Tab Cap")
    c.ext("z", "ptop - 2 mm", "ptop + 2 mm", [("rect", "lens_x - tab_w / 2 - 0.9 mm", "lens_x + tab_w / 2 + 0.9 mm",
                                               "tab_yc - tab_l / 2 - 0.9 mm", "tab_yc + tab_l / 2 + 0.9 mm")], NEW)
    cap = c.body
    c.ext("z", "ptop - 2 mm", "ptop + 1.2 mm", [("rect", "lens_x - tab_w / 2 - 0.1 mm", "lens_x + tab_w / 2 + 0.1 mm",
                                              "tab_yc - tab_l / 2 - 0.1 mm", "tab_yc + tab_l / 2 + 0.1 mm")], CUT, targets=[cap])
    c.ext("z", "ptop + 2 mm", "ptop + cap_top", [("circ", "lens_x", "tab_yc", "2 mm")], JOIN, targets=[cap])

    # ================= Reference parts =================
    c.part("Dell M110 (ref)")
    c.ext("z", "deck_top", "ptop", [("rect", "-proj_w / 2", "proj_w / 2", "-pfy", "pfy")], NEW)
    proj = c.body
    c.ext("z", "ptop - rec_d", "ptop", [("rect", "lens_x - rec_w / 2", "lens_x + rec_w / 2", "tab_yc - rec_l / 2", "tab_yc + rec_l / 2")], CUT, targets=[proj])
    c.part("Dell M110 focus tab (ref)")
    c.ext("z", "ptop - rec_d", "ptop + 1 mm", [("rect", "lens_x - tab_w / 2", "lens_x + tab_w / 2", "tab_yc - tab_l / 2", "tab_yc + tab_l / 2")], NEW)
    c.part("Dell M110 lens (ref)")
    c.ext("y", "pfy", "pfy + 5 mm", [("circ", "lens_x", "lens_z", "lens_od / 2")], NEW)

    c.part("Pi 4 PCB (ref)")
    c.ext("z", "pcb_z", "pcb_z + 1.6 mm", [("rect", "pi_x0", "pi_x0 + 56 mm", "-42.5 mm", "42.5 mm")], NEW)
    c.ext("z", "pcb_z", "pcb_z + 1.6 mm", [("circ", hx, hy, "1.35 mm") for hx, hy in pi_holes], CUT)
    for nm, v0, v1, h in (("USB A", 1.75, 16.25, 16), ("USB B", 19.75, 34.25, 16), ("Ethernet", 37.75, 53.75, 13.5)):
        c.part(f"Pi 4 {nm} (ref)")
        c.ext("z", "pcb_z + 1.6 mm", f"pcb_z + {1.6 + h} mm", [("rect", f"pi_x0 + {v0} mm", f"pi_x0 + {v1} mm", "-45 mm", "-22.5 mm")], NEW)
    c.part("Pi 4 GPIO header (ref)")
    c.ext("z", "pcb_z + 1.6 mm", "pcb_z + 10.1 mm", [("rect", "pi_x0 + 50 mm", "pi_x0 + 55 mm", "-15.5 mm", "35.5 mm")], NEW)

    c.part("MPU-6050 GY-521 (ref)")
    c.ext("z", "base_t + 4 mm", "base_t + 5.6 mm", [("rect", "24 mm", "40 mm", "-10.5 mm", "10.5 mm")], NEW)
    c.ext("z", "base_t + 4 mm", "base_t + 5.6 mm", [("circ", hx, hy, "1.5 mm") for hx, hy in imu_holes], CUT)
    c.part("GY-521 header (ref)")
    c.ext("z", "base_t + 5.6 mm", "base_t + 14.1 mm", [("rect", "24.4 mm", "26.9 mm", "-10.2 mm", "10.2 mm")], NEW)

    c.part("Camera PCB (ref)")
    c.ext("y", "cam_y0", "cam_y0 + 1.12 mm", [("rect", "cam_x - 12.5 mm", "cam_x + 12.5 mm", "cam_bot", "cam_top")], NEW)
    c.ext("y", "cam_y0", "cam_y0 + 1.12 mm", [("circ", hx, hz, "1.1 mm") for hx, hz in cam_holes], CUT)
    c.part("Camera FPC connector (ref)")
    c.ext("y", "cam_y0 - 3.2 mm", "cam_y0", [("rect", "cam_x - 9.8 mm", "cam_x + 9.8 mm", "cam_bot", "cam_bot + 5.71 mm")], NEW)
    c.part("Camera lens (ref)")
    c.ext("y", "cam_y0 + 1.12 mm", "cam_y0 + 5 mm", [("rect", "cam_x - 5.4 mm", "cam_x + 5.4 mm", "lens_z - 5.4 mm", "lens_z + 5.4 mm")], NEW)
    c.ext("y", "cam_y0 + 5 mm", "cam_y0 + 8.1 mm", [("circ", "cam_x", "lens_z", "2.875 mm")], JOIN)

    c.part("SG90 servo (ref)")
    c.ext("y", "spl_y - 29.9 mm", "spl_y - 7.2 mm", [("rect", "lens_x - 5.9 mm", "lens_x + 16.6 mm", "srv_z - 6.1 mm", "srv_z + 6.1 mm")], NEW)
    srv = c.body
    c.ext("y", "spl_y - 14 mm", "spl_y - 11.5 mm", [("rect", "lens_x + 5.35 mm - 16.1 mm", "lens_x + 5.35 mm + 16.1 mm", "srv_z - 6.1 mm", "srv_z + 6.1 mm")], JOIN, targets=[srv])
    c.ext("y", "spl_y - 7.2 mm", "spl_y", [("circ", "lens_x", "srv_z", "2.4 mm")], JOIN, targets=[srv])
    c.ext("y", "spl_y - 14 mm", "spl_y - 11.5 mm", [("circ", f"lens_x + 5.35 mm {s} 13.6 mm", "srv_z", "1 mm") for s in ("-", "+")], CUT, targets=[srv])
    c.part("SG90 horn + M2 pin (ref)")
    c.ext("y", "spl_y", "spl_y + 1.5 mm", [("slot", "lens_x", "srv_z", "srv_z + horn_r", "3 mm")], NEW)
    c.ext("y", "spl_y + 1.5 mm", "bar_y0 - 2.8 mm", [("circ", "lens_x", "srv_z + horn_r", "1 mm")], JOIN)

    c.part("1/4-20 tripod nut (ref)")
    c.ext("z", "nut_floor", "nut_floor + 5.56 mm", [("poly", hexpts("11.11 mm / sqrt(3)"))], NEW)
    c.ext("z", "nut_floor", "nut_floor + 5.56 mm", [("circ", "0 mm", "0 mm", "3.17 mm")], CUT)
    c.part("1/4-20 projector screw (ref)")
    c.ext("z", "deck_z0 - 6.35 mm", "deck_z0", [("circ", "0 mm", "0 mm", "4.76 mm")], NEW)
    c.ext("z", "deck_z0", "deck_top", [("circ", "0 mm", "0 mm", "3.17 mm")], JOIN)

    lib = app.materialLibraries.itemByName("Fusion Appearance Library")
    def look(prefix, name):
        a = lib.appearances.itemByName(name) if lib else None
        if a:
            for b in c.find(prefix):
                b.appearance = a
    look("Dell", "Plastic - Matte (Black)")
    look("Pi 4", "Plastic - Glossy (Green)")
    look("MPU", "Plastic - Glossy (Blue)")
    look("GY-521", "Plastic - Matte (Black)")
    look("Camera", "Plastic - Glossy (Green)")
    look("SG90", "Plastic - Glossy (Blue)")
    look("1/4", "Steel - Satin")
    look("Focus Carriage", "Plastic - Glossy (Red)")
    look("Focus Tab Cap", "Plastic - Glossy (Red)")
    print("built", design.timeline.count, [b.name for b in c.root.bRepBodies])
