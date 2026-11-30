import adsk.core, adsk.fusion, math, re

# ---- Hermes parametric Fusion helper library (prepended to build scripts) ----
# Every sketch entity is dimensioned to user-parameter expressions from a fixed anchor point,
# plane offsets and extents are expressions, so Change Parameters regenerates the model.

V = adsk.core.ValueInput
P = adsk.core.Point3D
MM = 0.1
REF = 1000.0
NEW = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
JOIN = adsk.fusion.FeatureOperations.JoinFeatureOperation
CUT = adsk.fusion.FeatureOperations.CutFeatureOperation
HORIZ = adsk.fusion.DimensionOrientations.HorizontalDimensionOrientation
VERT = adsk.fusion.DimensionOrientations.VerticalDimensionOrientation


class Ctx:
    def __init__(self, design, params):
        self.design = design
        self.root = design.rootComponent
        self.ns = {}
        self.prefix = ""
        self.body = None
        self.bodies = {}
        up = design.userParameters
        for n, e, u, c in params:
            self.ns[n] = self.ev(e)
            up.add(n, V.createByString(e), u, c)

    def ev(self, s):
        s = re.sub(r"\bmm\b", "", s).replace("^", "**")
        s = re.sub(r"(\d+(?:\.\d+)?)\s*deg\b", r"(\1*deg)", s)
        return eval(s, {"PI": math.pi, "sqrt": math.sqrt, "ceil": math.ceil, "floor": math.floor,
                        "min": min, "max": max, "abs": abs,
                        "sin": math.sin, "cos": math.cos, "tan": math.tan, "atan": math.atan,
                        "deg": math.pi / 180}, self.ns)

    def part(self, name):
        self.prefix = name

    def plane(self, axis, expr):
        r = self.root
        base = {"x": r.yZConstructionPlane, "y": r.xZConstructionPlane, "z": r.xYConstructionPlane}[axis]
        val = self.ev(expr)
        if abs(val) < 1e-9:
            return base
        for e in (expr, f"-({expr})"):
            inp = r.constructionPlanes.createInput()
            inp.setByOffset(base, V.createByString(e))
            pl = r.constructionPlanes.add(inp)
            o = pl.geometry.origin
            if abs({"x": o.x, "y": o.y, "z": o.z}[axis] / MM - val) < 1e-6:
                pl.isLightBulbOn = False
                return pl
            pl.deleteMe()
        raise RuntimeError("could not place plane " + expr)

    def ext(self, axis, lo, hi, shapes, op, name=None, targets=None):
        sk = Sk(self, axis, f"(({lo}) + ({hi})) / 2")
        for sh in shapes:
            getattr(sk, sh[0])(*sh[1:])
        sk = sk.done()
        profs = adsk.core.ObjectCollection.create()
        for i in range(sk.profiles.count):
            profs.add(sk.profiles.item(i))
        fin = self.root.features.extrudeFeatures.createInput(profs, op)
        fin.setSymmetricExtent(V.createByString(f"({hi}) - ({lo})"), True)
        if op != NEW:
            fin.participantBodies = list(targets) if targets else [self.body]
        f = self.root.features.extrudeFeatures.add(fin)
        if op == NEW:
            b = f.bodies.item(0)
            b.name = self.prefix + (" - " + name if name else "")
            self.body = b
            self.bodies[b.name] = b
        return f

    def mark(self):
        return self.design.timeline.count

    def group(self, start, name):
        """Timeline group of everything created since `start` (from mark())."""
        tl = self.design.timeline
        if tl.count - 1 >= start:
            g = tl.timelineGroups.add(start, tl.count - 1)
            g.name = name
            return g

    def find(self, prefix):
        return [b for b in self.root.bRepBodies if b.name.startswith(prefix)]

    def pattern(self, axis, count_expr, spacing_expr, name):
        """Rectangular pattern of the current body along a world axis (+ direction)."""
        r = self.root
        ax = {"x": r.xConstructionAxis, "y": r.yConstructionAxis, "z": r.zConstructionAxis}[axis]
        ents = adsk.core.ObjectCollection.create()
        ents.add(self.body)
        pin = r.features.rectangularPatternFeatures.createInput(
            ents, ax, V.createByString(count_expr), V.createByString(spacing_expr),
            adsk.fusion.PatternDistanceType.SpacingPatternDistanceType)
        pin.quantityTwo = V.createByReal(1)
        f = r.features.rectangularPatternFeatures.add(pin)
        # make sure the copies went in + direction; flip if not
        bb = f.bodies.item(f.bodies.count - 1).boundingBox if f.bodies.count else None
        src = self.body.boundingBox
        if bb is not None:
            lo = {"x": bb.minPoint.x, "y": bb.minPoint.y, "z": bb.minPoint.z}[axis]
            slo = {"x": src.minPoint.x, "y": src.minPoint.y, "z": src.minPoint.z}[axis]
            if lo < slo - 1e-6:
                f.deleteMe()
                pin = r.features.rectangularPatternFeatures.createInput(
                    ents, ax, V.createByString(count_expr), V.createByString(f"-({spacing_expr})"),
                    adsk.fusion.PatternDistanceType.SpacingPatternDistanceType)
                pin.quantityTwo = V.createByReal(1)
                f = r.features.rectangularPatternFeatures.add(pin)
        for i in range(f.bodies.count):
            f.bodies.item(i).name = f"{name} ({i + 2})"
        self.body.name = f"{name} (1)"
        return f

    def circular(self, count_expr, name, axis="z"):
        r = self.root
        ax = {"x": r.xConstructionAxis, "y": r.yConstructionAxis, "z": r.zConstructionAxis}[axis]
        ents = adsk.core.ObjectCollection.create()
        ents.add(self.body)
        cin = r.features.circularPatternFeatures.createInput(ents, ax)
        cin.quantity = V.createByString(count_expr)
        cin.totalAngle = V.createByString("360 deg")
        cin.isSymmetric = False
        f = r.features.circularPatternFeatures.add(cin)
        self.body.name = f"{name} (1)"
        for i in range(f.bodies.count):
            f.bodies.item(i).name = f"{name} ({i + 2})"
        return f


class Sk:
    """Sketch on the plane normal to `axis` at world coordinate `mid_expr`.
    Shapes take world expressions for the two in-plane axes: z->(x, y), x->(y, z), y->(x, z)."""

    def __init__(self, ctx, axis, mid_expr):
        self.c = ctx
        self.axis = axis
        self.mid = ctx.ev(mid_expr)
        self.sk = ctx.root.sketches.add(ctx.plane(axis, mid_expr))
        self.sk.isVisible = False
        self.sk.isComputeDeferred = True
        self.k = 0
        s0, sa, sb = self.s(0, 0), self.s(1, 0), self.s(0, 1)
        self.mx = ("a", 1 if sa.x - s0.x > 0 else -1) if abs(sa.x - s0.x) > 0.05 else ("b", 1 if sb.x - s0.x > 0 else -1)
        self.my = ("a", 1 if sa.y - s0.y > 0 else -1) if abs(sa.y - s0.y) > 0.05 else ("b", 1 if sb.y - s0.y > 0 else -1)
        self.ref = self.sk.sketchPoints.add(P.create(-REF * MM, -REF * MM, 0))
        self.ref.isFixed = True
        self.D = self.sk.sketchDimensions

    def to3(self, a, b):
        m = self.mid
        if self.axis == "z": return P.create(a * MM, b * MM, m * MM)
        if self.axis == "x": return P.create(m * MM, a * MM, b * MM)
        return P.create(a * MM, m * MM, b * MM)

    def s(self, a, b):
        return self.sk.modelToSketchSpace(self.to3(a, b))

    def sn(self, a, b):
        # exact shared coordinates trigger inferred constraints -> nudge, dims set exact values
        self.k += 1
        p = self.s(a, b)
        return P.create(p.x + 0.0013 * self.k, p.y + 0.0017 * self.k, 0)

    def pin(self, pt, ae, be):
        ex = {"a": ae, "b": be}
        for (src, sg), orient in ((self.mx, HORIZ), (self.my, VERT)):
            tp = P.create(pt.geometry.x + 0.3, pt.geometry.y + 0.3, 0)
            d = self.D.addDistanceDimension(self.ref, pt, orient, tp)
            d.parameter.expression = f"{REF:g} mm {'+' if sg > 0 else '-'} ({ex[src]})"

    def circ(self, ae, be, re_):
        a, b, r = self.c.ev(ae), self.c.ev(be), self.c.ev(re_)
        c = self.sk.sketchCurves.sketchCircles.addByCenterRadius(self.sn(a, b), r * MM)
        self.pin(c.centerSketchPoint, ae, be)
        g = c.centerSketchPoint.geometry
        d = self.D.addDiameterDimension(c, P.create(g.x + r * MM, g.y + r * MM, 0))
        d.parameter.expression = f"2 * ({re_})"

    def rect(self, a0e, a1e, b0e, b1e):
        ev = self.c.ev
        p0, p1 = self.sn(ev(a0e), ev(b0e)), self.sn(ev(a1e), ev(b1e))
        L = self.sk.sketchCurves.sketchLines
        G = self.sk.geometricConstraints
        q = [p0, P.create(p1.x, p0.y, 0), p1, P.create(p0.x, p1.y, 0)]
        l0 = L.addByTwoPoints(q[0], q[1])
        l1 = L.addByTwoPoints(l0.endSketchPoint, q[2])
        l2 = L.addByTwoPoints(l1.endSketchPoint, q[3])
        l3 = L.addByTwoPoints(l2.endSketchPoint, l0.startSketchPoint)
        G.addHorizontal(l0); G.addHorizontal(l2); G.addVertical(l1); G.addVertical(l3)
        self.pin(l0.startSketchPoint, a0e, b0e)
        self.pin(l1.endSketchPoint, a1e, b1e)

    def poly(self, pts):
        """Closed polygon through world-expression vertices [(ae, be), ...]; every vertex pinned."""
        ev = self.c.ev
        L = self.sk.sketchCurves.sketchLines
        sp = [self.sn(ev(a), ev(b)) for a, b in pts]
        lines = []
        prev = None
        for i in range(len(sp)):
            start = prev.endSketchPoint if prev else sp[0]
            end = lines[0].startSketchPoint if i == len(sp) - 1 else sp[i + 1]
            ln = L.addByTwoPoints(start, end)
            lines.append(ln)
            prev = ln
        for i, (a, b) in enumerate(pts):
            self.pin(lines[i].startSketchPoint, a, b)

    def slot(self, ae, b0e, b1e, re_):  # slot running along b
        self.circ(ae, b0e, re_)
        self.circ(ae, b1e, re_)
        self.rect(f"({ae}) - ({re_})", f"({ae}) + ({re_})", b0e, b1e)

    def done(self):
        self.sk.isComputeDeferred = False
        return self.sk
