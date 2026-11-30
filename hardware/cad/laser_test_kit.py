"""Lantern head - laser-cut tolerance test kit (3 mm sheet).
Layers: CUT (red, cut through), SCORE (blue, low-power line), ENGRAVE (black, fill text).
Values mirror lantern_head_v3.py so the coupons test exactly what the printed parts assume.
"""
import math, os, zipfile
import ezdxf
from ezdxf.addons.drawing import matplotlib as dm
from matplotlib.textpath import TextPath
from matplotlib.font_manager import FontProperties

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "laser_test")
os.makedirs(OUT, exist_ok=True)

# ---- model values (lantern_head_v3.py) ----
PW, PD = 105.3, 104.0          # M110 width X, depth Y
LENS_X = -22.5                 # lens axis X (top view, +Y = front)
TAB_X, TAB_Y = -22.5, 38.0     # focus tab centre (top view, from projector centre)
REC_W, REC_L = 26.0, 10.0      # focus recess
FONT = FontProperties(family="DejaVu Sans", weight="bold")


class Plate:
    def __init__(self, name, w, h):
        self.name, self.w, self.h = name, w, h
        self.ents = []  # (layer, kind, data)
        self.rect("CUT", 0, 0, w, h)

    def rect(self, layer, x0, y0, x1, y1):
        self.ents.append((layer, "poly", [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))

    def crect(self, layer, cx, cy, w, h):
        self.rect(layer, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

    def circ(self, layer, cx, cy, d):
        self.ents.append((layer, "circle", (cx, cy, d / 2)))

    def poly(self, layer, pts):
        self.ents.append((layer, "poly", pts))

    def line(self, layer, a, b):
        self.ents.append((layer, "line", (a, b)))

    def hexa(self, layer, cx, cy, af):
        R = af / math.sqrt(3)
        self.poly(layer, [(cx + R * math.cos(math.radians(60 * i)), cy + R * math.sin(math.radians(60 * i))) for i in range(6)])

    def text(self, s, x, y, size=3.0, anchor="c", mirror=False):
        tp = TextPath((0, 0), s, size=size, prop=FONT)
        bb = tp.get_extents()
        dx = {"c": -(bb.x0 + bb.x1) / 2, "l": -bb.x0, "r": -bb.x1}[anchor]
        dy = -(bb.y0 + bb.y1) / 2
        for poly in tp.to_polygons(closed_only=True):
            pts = [((px + dx) * (-1 if mirror else 1) + x, py + dy + y) for px, py in poly]
            if len(pts) > 2:
                self.poly("ENGRAVE", pts)

    def ticks_h(self, x0, x1, y, zero, up=True, step=1.0):
        """tick scale along X at height y, labelled relative to `zero`"""
        n0, n1 = math.ceil((x0 - zero) / step), math.floor((x1 - zero) / step)
        for k in range(n0, n1 + 1):
            x = zero + k * step
            L = 3.0 if k % 5 == 0 else 1.5
            self.line("SCORE", (x, y), (x, y + (L if up else -L)))
            if k % 5 == 0:
                self.text(str(k), x, y + (4.6 if up else -4.6), 1.8)

    def ticks_v(self, y0, y1, x, zero, right=True, step=1.0):
        n0, n1 = math.ceil((y0 - zero) / step), math.floor((y1 - zero) / step)
        for k in range(n0, n1 + 1):
            y = zero + k * step
            L = 3.0 if k % 5 == 0 else 1.5
            self.line("SCORE", (x, y), (x + (L if right else -L), y))
            if k % 5 == 0:
                self.text(str(k), x + (5 if right else -5), y, 1.8)


plates = []

# ---------- 1. Projector TOP template: lens + focus tab position ----------
p = Plate("01_M110_top_template", PW, PD)
cx, cy = PW / 2, PD / 2
# window over the focus recess, oversize so the real recess/tab can be read off the scales
wx, wy, ww = cx + TAB_X, cy + TAB_Y, 40.0
wy0, wy1 = wy - 12.0, wy + 7.0          # window biased rearward to leave a 7 mm front bridge
p.rect("CUT", wx - ww / 2, wy0, wx + ww / 2, wy1)
p.ticks_h(wx - ww / 2 + 1, wx + ww / 2 - 1, wy0, wx, up=False)   # 0 = modelled tab X
p.ticks_v(wy0 + 1, wy1 - 1, wx + ww / 2, wy, right=True)        # 0 = modelled tab Y
# lens scale along the front edge (front = top of drawing); 0 = modelled lens axis
p.ticks_h(cx + LENS_X - 16, cx + LENS_X + 16, PD, cx + LENS_X, up=False)
p.text("LENS", cx + LENS_X - 24, PD - 3.5, 2.4)
p.text("FRONT (lens face)", cx + 18, PD - 4, 3.0)
p.text("M110 TOP TEMPLATE  - lay on top, edges flush", cx, 30, 3.2)
p.text("read tab / recess offset vs 0 (mm)", cx, 24, 2.6)
p.text("model: lens X -22.5, tab Y +38 from centre", cx, 18, 2.6)
# centre mark
p.line("SCORE", (cx - 4, cy), (cx + 4, cy)); p.line("SCORE", (cx, cy - 4), (cx, cy + 4))
plates.append(p)

# ---------- 2. Projector BOTTOM template: 1/4-20 insert position ----------
p = Plate("02_M110_bottom_template", PW, PD)
# viewed from below, X is mirrored: the lens side is on the +X side of this drawing
w = 18.0
p.crect("CUT", cx, cy, w, w)
p.ticks_h(cx - w / 2 + 1, cx + w / 2 - 1, cy - w / 2, cx, up=False)
p.ticks_v(cy - w / 2 + 1, cy + w / 2 - 1, cx + w / 2, cy, right=True)
p.ticks_h(cx - LENS_X - 16, cx - LENS_X + 16, PD, cx - LENS_X, up=False)
p.line("SCORE", (cx - LENS_X, PD), (cx - LENS_X, PD - 9))
p.text("LENS", cx - LENS_X, PD - 11, 2.4)
p.text("FRONT", cx - 30, PD - 4, 3.0)
p.text("M110 BOTTOM TEMPLATE - projector upside down", cx, 30, 3.0)
p.text("read 1/4-20 insert offset vs 0 (mm)", cx, 24, 2.6)
p.text("model: insert at footprint centre", cx, 18, 2.6)
plates.append(p)

# ---------- 3. Pi 4 fit plate ----------
m = 5.0
p = Plate("03_Pi4_fit", 85 + 2 * m, 56 + 2 * m)
p.rect("SCORE", m, m, m + 85, m + 56)
for u in (3.5, 61.5):
    for v in (3.5, 52.5):
        p.circ("CUT", m + u, m + v, 2.7)
p.rect("CUT", m + 12, m + 12, m + 54, m + 44)
p.text("USB/ETH", m + 77, m + 28, 2.6)
p.text("Pi 4  58x49  M2.5 dia 2.7", m + 33, m + 7, 2.4)
p.text("SD", m + 7, m + 28, 2.4)
plates.append(p)

# ---------- 4. Camera + IMU fit plate ----------
p = Plate("04_Camera_IMU_fit", 70, 40)
ox, oy = 6, 8  # camera board lower-left (FPC edge at bottom)
p.rect("SCORE", ox, oy, ox + 25, oy + 23.862)
top = oy + 23.862
for hx in (ox + 2, ox + 23):
    for hz in (top - 2, top - 14.5):
        p.circ("CUT", hx, hz, 2.2)
p.crect("SCORE", ox + 12.5, oy + 9.462, 10.8, 10.8)
p.circ("CUT", ox + 12.5, oy + 9.462, 6.0)          # lens peep hole
p.text("CAM 21x12.5 M2", ox + 12.5, 4, 2.2)
p.text("FPC", ox + 12.5, oy + 1.8, 1.8)
gx, gy = 40, 10  # GY-521 board lower-left, long edge vertical
p.rect("SCORE", gx, gy, gx + 16, gy + 21)
for hy in (gy + 10.5 - 7.6, gy + 10.5 + 7.6):
    p.circ("CUT", gx + 16 - 2.4, hy, 3.2)
p.rect("SCORE", gx + 0.4, gy + 0.3, gx + 2.9, gy + 20.7)   # header
p.text("GY-521 15.2 M3", gx + 8, 5, 2.2)
plates.append(p)

# ---------- 5. SG90 pocket variants ----------
variants = [(22.7, 12.4), (23.0, 12.6), (23.3, 12.8)]
p = Plate("05_SG90_pockets", 48, 24 * len(variants) + 6)
for i, (L, W) in enumerate(variants):
    yc = 6 + 24 * i + 10
    p.crect("CUT", 24, yc, L, W)
    for s in (-1, 1):
        p.circ("CUT", 24 + s * 13.6, yc, 1.8)
    p.text(f"{L} x {W}", 24, yc + W / 2 + 3, 2.4)
p.text("SG90 holes 27.2", 24, 3, 2.2)
plates.append(p)

# ---------- 6. Hole + 1/4-20 nut gauge ----------
p = Plate("06_hole_nut_gauge", 100, 52)
small = [1.6, 1.8, 2.0, 2.2, 2.4, 2.6, 2.8, 3.0, 3.2, 3.4, 3.6]
for i, d in enumerate(small):
    x = 6 + i * 8.6
    p.circ("CUT", x + 1, 44, d)
    p.text(f"{d:.1f}", x + 1, 38.5, 1.9)
big = [6.0, 6.3, 6.6, 6.9, 7.2, 7.5]
for i, d in enumerate(big):
    x = 9 + i * 16
    p.circ("CUT", x, 28, d)
    p.text(f"{d:.1f}", x, 22, 2.2)
nuts = [11.0, 11.2, 11.4, 11.6]
for i, af in enumerate(nuts):
    x = 14 + i * 24
    p.hexa("CUT", x, 10, af)
    p.text(f"{af}", x + 9.5, 3.2, 2.0)
p.text("1/4-20 nut AF", 50, 18.2, 1.8)
plates.append(p)

# ---------- 7. Focus tab gauge ----------
widths = [3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0, 6.5, 7.0]
p = Plate("07_focus_tab_gauge", 9 * 10 + 6, 50)
for i, wdt in enumerate(widths):
    x = 8 + i * 10
    p.crect("CUT", x, 33, wdt, 12)
    p.text(f"{wdt}", x, 24.5, 2.0)
lengths = [5, 6, 7, 8, 9, 10]
for i, L in enumerate(lengths):
    x = 10 + i * 15
    p.crect("CUT", x, 12, 9, L)
    p.text(f"{L}", x, 3.5, 2.0)
p.text("tab W (top) / L (bottom), 12 / 9 long", 48, 44, 2.2)
plates.append(p)

# ---------- 8. Kerf / thickness comb ----------
slots = [2.6, 2.7, 2.8, 2.9, 3.0, 3.1, 3.2, 3.3, 3.4]
p = Plate("08_kerf_comb", 9 * 9 + 6, 26)
pts = [(0, 0), (p.w, 0), (p.w, p.h)]
for i, s in reversed(list(enumerate(slots))):
    x = 7.5 + i * 9
    pts += [(x + s / 2, p.h), (x + s / 2, p.h - 12), (x - s / 2, p.h - 12), (x - s / 2, p.h)]
pts += [(0, p.h)]
p.ents[0] = ("CUT", "poly", pts)
for i, s in enumerate(slots):
    p.text(f"{s}", 7.5 + i * 9, 8.5, 2.0)
p.text("slot width - push sheet edge in", p.w / 2, 3.2, 2.0)
plates.append(p)


# ---------- export ----------
def write(plist, fn, layout):
    doc = ezdxf.new("R2010"); doc.units = ezdxf.units.MM; doc.header["$MEASUREMENT"] = 1
    for n, col in (("CUT", 1), ("SCORE", 5), ("ENGRAVE", 7)):
        doc.layers.add(n, color=col)
    msp = doc.modelspace()
    for pl, (ox, oy) in zip(plist, layout):
        for layer, kind, d in pl.ents:
            A = {"layer": layer}
            if kind == "poly":
                msp.add_lwpolyline([(x + ox, y + oy) for x, y in d], close=True, dxfattribs=A)
            elif kind == "circle":
                msp.add_circle((d[0] + ox, d[1] + oy), d[2], dxfattribs=A)
            else:
                (a, b) = d
                msp.add_line((a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy), dxfattribs=A)
    doc.saveas(fn)
    return doc, msp


# shelf-pack onto a sheet, 4 mm gaps
SHEET_W, GAP = 300, 4
layout, x, y, rowh = [], GAP, GAP, 0
for pl in sorted(plates, key=lambda q: -q.h):
    if x + pl.w + GAP > SHEET_W:
        x, y, rowh = GAP, y + rowh + GAP, 0
    layout.append((pl, (x, y)))
    x += pl.w + GAP
    rowh = max(rowh, pl.h)
order = [pl for pl, _ in layout]
pos = [xy for _, xy in layout]
doc, msp = write(order, f"{OUT}/Lantern_tolerance_kit_3mm_sheet.dxf", pos)
ext = ezdxf.bbox.extents(msp)
print("sheet", round(ext.extmax.x - ext.extmin.x, 1), "x", round(ext.extmax.y - ext.extmin.y, 1), "mm, entities", len(msp))
dm.qsave(msp, f"{OUT}/Lantern_tolerance_kit_preview.png", bg="#FFFFFF", size_inches=(10, 10 * (ext.extmax.y + 4) / 304), dpi=200)
for pl in plates:
    write([pl], f"{OUT}/{pl.name}.dxf", [(0, 0)])
    print(pl.name, round(pl.w, 1), "x", round(pl.h, 1), "cuts", sum(1 for e in pl.ents if e[0] == "CUT"))
with zipfile.ZipFile(f"{OUT}/Lantern_tolerance_kit_3mm.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(os.listdir(OUT)):
        if f.endswith((".dxf", ".png")):
            z.write(f"{OUT}/{f}", f)
print("zip ok")
