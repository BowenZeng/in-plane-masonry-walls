"""Cross-check of the app engine against the clean-room calculator on a reduced grid.

Run from the repository folder:

    python verification/compare_cleanroom.py

The engine (in_plane_engine.calculate_wall) and verification/cleanroom.py are two separate
implementations of CSA S304-14 and S304:24 (the clean room was written from the standards without
seeing the engine; see its docstring).  Every compared quantity must agree within 0.5 % (or 0.05 kN /
kN-m for small numbers).  Where the engine follows a reading the clean room does not, the case is
recomputed with the clean room under that reading.  Each such reading is a documented exception below,
with its clause and PDF page; the engine must then match the clean room under the exception.  Any other
difference is a failure (exit code 1).

The grid is the audit grid (work/compare/harness.py, 81,652 runs) thinned to about 3,100 runs:
every geometry, material, grout and axial-load level is kept, and each one is run with one of the
shear/sliding variants in rotation, so every variant still appears many times ("--dense": three
variants each, about 6,000 runs).  Targeted cases add interpolated and >30 MPa units, squat walls,
the axial-load end points, Vf = 0, fine grout and 10M/25M bars.  Run time is about 20 s (dense: about
1 minute).

Exceptions (engine reading; the clean room's own reading is the other permitted or arguable one):

X1  S304-14 dv of reinforced walls with only the two end bars.  10.10.2.1 (PDF p80) says dv "need not be
    taken as less than 0.8 lw for walls with flexural reinforcement distributed along the length"; with
    only two end bars the steel is not distributed, so dv is the 2.3 definition (p30): the greater of
    0.9d and 0.72hb, d = lw - end distance, hb = lw.  Clean room: 0.8 lw for every wall.
X2  Pd = 0 in diagonal shear under net uplift (Pf < 0).  Pd is the "axial compressive load on the
    section" (S304-14 10.10.2.1 where-list p80; S304:24 3.2 symbol Pd p38), used in S304-14 Vm and the
    S304:24 partially grouted beta (11.10.2.6.1 p96).  Clean room: Pd as entered.
X3  S304:24 fully grouted walls in net axial tension use the general method even when the simplified one
    is requested: 11.10.2.4 (p96) forbids the simplified method under "significant" axial tension, which
    is not defined; the engine treats any net tension as significant.  Clean room: computes the requested
    method and adds a note.
X4  Sliding under net uplift: C = Pf + phi_s As fy and Auc = 0.  C is the "compressive force in the
    masonry acting normal to the sliding plane, normally taken as Pd plus ..." (S304-14 10.10.5.1 p81-82;
    S304:24 3.2 symbol C p34, 11.10.5.1 p98); axial tensile strength of masonry is zero (S304-14 5.2.3 p47;
    S304:24 6.2.3 p54).  Clean room: C = Pd + phi_s As fy.  Both are permitted readings.
X5  Horizontal steel that is not required for in-plane shear (Vf <= Vr with no horizontal steel) and is
    spaced beyond the 10.15.1.4 b) (S304-14 p84) / 11.15.1.4 b) (S304:24 p101) limit is not credited
    (audit finding B1: the spacing rule applies "where horizontal reinforcement is required to resist
    in-plane shear", so such steel is not shear reinforcement).  Clean room: always credits Av.
X6  Partially grouted discrete flexure where the hollow and grouted f'm fall on different sides of 20 MPa:
    each part takes its own beta1 (S304-14 10.2.6 p73; S304:24 11.2.6.1 p88; Table 4 Note 3 p131 / p150,
    parts treated separately with compatibility).  Clean room: the smallest beta1 for one block depth.
    Both are permitted readings.

S304:24 is the current print (April 2024, incl. June 2025 errata).  8.10.2.3 (new PDF p63) is
vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm) in both calculators.  The clean room first followed the first April
2024 print (no sqrt(f'm)); its default was changed when the engine was (cleanroom.py, change 4), so
agreement on this clause shows only that both now apply the same printed equation.

Shared readings (agreement does not prove these; they are listed so nobody mistakes them for checks):
- S304:24 friction terms without phi_m (8.10.5 p64, 11.10.5.1 p98), as printed.
- dv = 0.8 lw (except X1), bw = t, partial-grout f'm area-weighted in shear, gamma_g = min(Ae/Ag, 0.5).
- S304:24 11.10.2.6.3 e): face stress Pf/Ae + Mf/S with the entered Mf; 0.003 limit kept after doubling.
- S304:24 11.2.8 dew uses the geometric centroid of the bars in tension.
- S304-14 10.2.8 squat flexure: Mr = min(squat, regular), as in textbook Example 7.1(d).
Not compared (the clean room has no model): tied compression steel, stack pattern, precracked or
free-standing unreinforced walls, semi-solid units, flashings, unreinforced base dowels, the computed Auc,
detailing lengths, and all scope gates and confirmations.
"""

from __future__ import annotations

import itertools
import math
import os
import sys
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for path in (ROOT, HERE):
    if path not in sys.path:
        sys.path.insert(0, path)

import cleanroom as C  # noqa: E402
import in_plane_engine as E  # noqa: E402

TOL = 0.005  # 0.5 % relative
ABS = 0.05  # kN or kN-m: differences below this are not counted

ED = {"S304-14": "S304-14", "S304-24": "S304:24"}
BAR = {"10M": 100.0, "15M": 200.0, "20M": 300.0, "25M": 500.0}
HORIZ = {  # name: (engine type, bar size, Av, s)
    "none": ("None", "10M", 0.0, 400.0),
    "10M@800": ("Bond beam bars", "10M", 100.0, 800.0),  # below the S304:24 Av,min for t >= 190
    "15M@400": ("Bond beam bars", "15M", 200.0, 400.0),  # above the S304:24 Av,min
}
EXCEPTION_IDS = ("X1", "X2", "X3", "X4", "X5", "X6")


def agree(engine_value, reference_value) -> bool:
    if engine_value is None or reference_value is None:
        return engine_value is None and reference_value is None
    diff = engine_value - reference_value
    denom = max(abs(engine_value), abs(reference_value), 1e-12)
    return abs(diff) <= ABS or abs(diff) / denom <= TOL


class Tally:
    def __init__(self) -> None:
        self.cases = 0
        self.comparisons = 0
        self.applied: Counter = Counter()  # exception -> comparisons where it applied
        self.changed: Counter = Counter()  # exception -> comparisons the as-written value would fail
        self.failures: list[str] = []

    def compare(self, label: str, quantity: str, engine_value, written, expected=None, used=()):
        """written = clean room as written; expected = clean room under the exceptions in `used`."""
        self.comparisons += 1
        target = written if expected is None else expected
        for key in used:
            self.applied[key] += 1
            if not agree(engine_value, written):
                self.changed[key] += 1
        if not agree(engine_value, target):
            self.failures.append(
                f"{label} | {quantity}: engine {engine_value!r} vs clean room {target!r}"
                + (f" (as written {written!r}; exceptions {','.join(used)})" if used else "")
            )


def engine_wall(**kw):
    base = dict(
        face_shell_thickness=36.2,
        grouted_cell_width=200.0,
        end_bar_distance=100.0,
        fy=400.0,
        grout_type="Coarse",
        horizontal_fy=400.0,
        horizontal_anchorage_confirmed=True,
        horizontal_continuity_confirmed=True,
        available_horizontal_development=1.0e6,
        available_vertical_development=1.0e6,
        vertical_bars_developed_at_base=True,
        unit_geometry_confirmed=True,
        least_clear_cell_dimension=100.0,
    )
    base.update(kw)
    return E.calculate_wall(E.WallInput(**base))


# ---------------------------------------------------------------------------------------------
# Reinforced walls
# ---------------------------------------------------------------------------------------------
def _bond_beam_spacing_limit(ed: str, L: float, H: float) -> float:
    # 10.15.1.4 b) (S304-14 p84): lesser of 2400 mm and 0.5 lw; 11.15.1.4 b) (S304:24 p101) adds 0.5 hw.
    limit = min(2400.0, 0.5 * L)
    return min(limit, 0.5 * H) if ed == "S304-24" else limit


def _two_bar_dv(L: float, end: float) -> float:
    # X1: S304-14 2.3 dv (p30): greater of 0.9 d and 0.72 hb, d = lw - end distance, hb = lw.
    return max(0.9 * (L - end), 0.72 * L)


def reinforced_case(tally: Tally, ed, mort, unit, t, L, H, grout, bar, nb, Pf, Pd, pm, ratio, hname, meth,
                    plane, mu, squat_conf, grout_type="Coarse", Vf=None, label=""):
    Ab = BAR[bar]
    wt = "Fully grouted reinforced masonry" if grout == "full" else "Partially grouted reinforced masonry"
    if Vf is None:
        Vf = 0.3 * t * L / 1000.0
    dv_nominal = 0.8 * L
    Mf = ratio * Vf * dv_nominal / 1000.0 if Vf > 0 else ratio * 0.3 * t * L * dv_nominal / 1e6
    htype, hbar, Av, s = HORIZ[hname]
    label = label or (f"{ed} {mort} {unit} t{t:.0f} L{L:.0f} H{H:.0f} {grout} {nb}-{bar} Pf{Pf:.1f} Pd{Pd:.1f} "
                      f"{pm} r{ratio} {hname} {meth} {plane[:4]} mu{mu} sq{squat_conf} {grout_type}")
    try:
        r = engine_wall(edition=ED[ed], wall_type=wt, length=L, height=H, thickness=t,
                        nominal_unit_strength=unit, mortar_type="Type " + mort, partial_grout_method=pm,
                        bar_size=bar, bar_count=nb, factored_axial=Pf, factored_moment=Mf, factored_shear=Vf,
                        dead_load_compression=Pd, horizontal_reinforcement_type=htype, horizontal_bar_size=hbar,
                        horizontal_reinforcement_area=Av, horizontal_reinforcement_spacing=s,
                        shear_method=meth, squat_shear_distribution_confirmed=squat_conf, sliding_friction=mu,
                        sliding_plane=plane, uncracked_area_fraction=0.5, grout_type=grout_type)
    except E.CalculationError as exc:
        tally.failures.append(f"{label} | engine error: {exc}")
        return
    tally.cases += 1

    # Material, axial cap and flexure.
    fmh, fmg = C.fm_table(ed, mort, unit)
    tally.compare(label, "f'm hollow", r.section.fm_ungrouted, fmh)
    tally.compare(label, "f'm grouted", r.section.fm_grouted, fmg)
    tally.compare(label, "Pr,max", r.axial_cap, C.reinforced_pr_max(ed, L, t, unit, mort, Ab, nb, 100.0, grout=grout))
    mr_args = (ed, L, H, t, unit, mort, Ab, nb, 100.0, 400.0, Pf)
    mr_written = C.reinforced_mr(*mr_args, grout=grout, partial_method=pm.lower())
    mr_used: tuple[str, ...] = ()
    mr_expected = None
    if grout == "partial" and pm == "Discrete" and (fmh > 20.0) != (fmg > 20.0):
        mr_used = ("X6",)
        mr_expected = C.reinforced_mr(*mr_args, grout=grout, partial_method="discrete", beta1_per_part=True)
    tally.compare(label, "Mr", r.moment_resistance, mr_written, mr_expected, mr_used)

    # Diagonal shear.
    used: list[str] = []
    dv = None
    if ed == "S304-14" and nb == 2:
        used.append("X1")
        dv = _two_bar_dv(L, 100.0)
    pd_shear = Pd
    if Pf < 0 and (ed == "S304-14" or grout == "partial") and Pd != 0:
        used.append("X2")
        pd_shear = 0.0
    method = {"Simplified": "simplified", "General": "general"}.get(meth, "lower")
    written_method = method
    if ed == "S304-24" and grout == "full" and Pf < 0 and method != "general":
        used.append("X3")
        method = "general"

    def cr_shear(av, method_name, pd_value, dv_value):
        return C.shear_vr(ed, L, H, t, unit, mort, grout, pd_value, Pf, Mf, Vf, av, s if av > 0 else 0, 400.0,
                          Ab, nb, 100.0, 400.0, method=method_name, coarse_grout=(grout_type == "Coarse"),
                          squat_increase=squat_conf, dv=dv_value)

    av_used = Av
    if Av > 0 and s > _bond_beam_spacing_limit(ed, L, H) + 1e-9:
        # X5: is the steel required for shear? Vr of the same wall with no horizontal steel, under the
        # engine's readings (X1-X3), the lower route when the lower of the two S304:24 methods is asked.
        if method == "lower":
            without = min(cr_shear(0.0, m, pd_shear, dv)["Vr"] for m in ("simplified", "general"))
        else:
            without = cr_shear(0.0, method if ed == "S304-24" else "simplified", pd_shear, dv)["Vr"]
        if Vf <= without + 1e-8:
            used.append("X5")
            av_used = 0.0

    def run(av, method_name, pd_value, dv_value):
        if ed == "S304-14" or method_name != "lower":
            m = method_name if ed == "S304-24" else "simplified"
            return cr_shear(av, m, pd_value, dv_value)
        a = cr_shear(av, "simplified", pd_value, dv_value)
        b = cr_shear(av, "general", pd_value, dv_value)
        return a if a["Vr"] <= b["Vr"] else b

    written = run(Av, written_method, Pd, None)
    expected = run(av_used, method, pd_shear, dv) if used else None
    keys = tuple(used)
    lower_mode = ed == "S304-24" and grout == "full" and method == "lower"
    if not lower_mode:
        # Vm and Vs belong to one route; in "lower" mode only Vr is compared (ties are ambiguous).
        tally.compare(label, "Vm", r.shear.masonry_resistance, written["Vm"], expected and expected["Vm"], keys)
        tally.compare(label, "Vs", r.shear.steel_resistance, written["Vs"], expected and expected["Vs"], keys)
    tally.compare(label, "Vr,max", r.shear.maximum_resistance, written["Vr_max"], expected and expected["Vr_max"], keys)
    tally.compare(label, "Vr", r.shear.resistance, written["Vr"], expected and expected["Vr"], keys)
    if ed == "S304-24" and grout == "full":
        # Both S304:24 routes are shown in the app (C3) whichever is selected.
        for route, value in (("simplified", r.shear.simplified_resistance), ("general", r.shear.general_resistance)):
            route_used = [k for k in keys if k != "X3"]
            w = cr_shear(Av, route, Pd, None)["Vr"]
            x = cr_shear(av_used, route, pd_shear, dv)["Vr"] if route_used else None
            tally.compare(label, f"Vr {route} route", value, w, x, tuple(route_used))

    # Sliding.
    cr_plane = "base" if plane.startswith("Base") else "course"
    sl_written = C.sliding_vr(ed, L, t, unit, mort, grout, Pd, Pf, mu, nb * Ab, 400.0, plane=cr_plane,
                              uncracked_fraction=0.5, reinforced=True, n_bars=nb, end_dist=100.0)
    sl_expected = None
    sl_used: tuple[str, ...] = ()
    if Pf < 0:
        sl_used = ("X4",)
        sl_expected = C.sliding_vr(ed, L, t, unit, mort, grout, Pf, Pf, mu, nb * Ab, 400.0, plane=cr_plane,
                                   uncracked_fraction=0.0, reinforced=True, n_bars=nb, end_dist=100.0)
    tally.compare(label, "sliding Vr", r.sliding.resistance, sl_written, sl_expected, sl_used)


def bar_layouts(L):
    return {1200: ((2, "20M"), (4, "15M")), 3000: ((3, "20M"), (8, "15M")), 6000: ((4, "15M"), (13, "15M"))}[int(L)]


def reinforced_grid(tally: Tally, variants_per_case: int = 1) -> None:
    variants_14 = list(itertools.product((0.2, 0.6, 1.5), HORIZ, ("Simplified",)))
    variants_24 = list(itertools.product((0.2, 0.6, 1.5), HORIZ, ("Simplified", "General",
                                                                    "Use lower of simplified and general")))
    k = 0
    geo = itertools.product(("S304-14", "S304-24"), ("S", "N"), (15.0, 30.0), (190.0, 240.0),
                            (1200.0, 3000.0, 6000.0), (3000.0, 7500.0), ("full", "partial"))
    for ed, mort, unit, t, L, H, grout in geo:
        for nb, bar in bar_layouts(L):
            prmax = C.reinforced_pr_max(ed, L, t, unit, mort, BAR[bar], nb, 100.0, grout=grout)
            tmax = 0.85 * nb * BAR[bar] * 400.0 / 1000.0
            for Pf in (0.0, 0.15 * prmax, 0.70 * prmax, -0.40 * tmax):
                Pd = 0.6 * Pf if Pf > 0 else (0.0 if Pf == 0 else 0.02 * prmax)
                variants = variants_14 if ed == "S304-14" else variants_24
                n = len(variants)
                for j in range(variants_per_case):
                    ratio, hname, meth = variants[(k + j * (n // 3 + 1)) % n]
                    plane = ("Base/support joint", "Between masonry courses")[(k + j) % 2]
                    mu = (1.0, 0.7)[((k + j) // 2) % 2]
                    squat_conf = ((k + j) // 4) % 2 == 0
                    pm = ("Discrete", "Smeared")[(k + j) % 2] if grout == "partial" else "Discrete"
                    reinforced_case(tally, ed, mort, unit, t, L, H, grout, bar, nb, Pf, Pd, pm, ratio, hname,
                                    meth, plane, mu, squat_conf)
                k += 1


def reinforced_targeted(tally: Tally) -> None:
    cases = []
    for ed in ("S304-14", "S304-24"):
        # Interpolated and above-30 MPa units (Table 4 "30 or more" row, S304-14 p131, S304:24 p149).
        for unit in (12.5, 25.0, 35.0):
            for grout in ("full", "partial"):
                cases.append(dict(ed=ed, mort="S", unit=unit, t=190.0, L=3000.0, H=3000.0, grout=grout,
                                  bar="15M", nb=8, Pf=150.0, Pd=90.0, pm="Discrete", ratio=0.6,
                                  hname="15M@400", meth="Simplified", plane="Base/support joint", mu=1.0,
                                  squat_conf=False))
        # Squat walls: S304-14 10.2.8 (p74), S304:24 11.2.8 (p88); H/L = 0.5, 0.8, 0.95.
        for H in (3000.0, 4800.0, 5700.0):
            for grout in ("full", "partial"):
                for Pf, Pd in ((0.0, 0.0), (300.0, 180.0), (-150.0, 40.0)):
                    for nb, bar in ((4, "15M"), (6, "10M"), (2, "25M")):
                        cases.append(dict(ed=ed, mort="S", unit=15.0, t=190.0, L=6000.0, H=H, grout=grout,
                                          bar=bar, nb=nb, Pf=Pf, Pd=Pd, pm="Discrete", ratio=1.5, hname="none",
                                          meth="General" if grout == "full" else "Simplified",
                                          plane="Base/support joint", mu=1.0, squat_conf=True))
        # Axial-load end points: 0.999 Pr,max and -0.999 Tmax.
        for grout in ("full", "partial"):
            prmax = C.reinforced_pr_max(ed, 3000.0, 190.0, 20.0, "S", 200.0, 8, 100.0, grout=grout)
            tmax = 0.85 * 8 * 200.0 * 400.0 / 1000.0
            for Pf, Pd in ((0.999 * prmax, 0.5 * prmax), (-0.999 * tmax, 30.0)):
                cases.append(dict(ed=ed, mort="N", unit=20.0, t=190.0, L=3000.0, H=6000.0, grout=grout, bar="15M",
                                  nb=8, Pf=Pf, Pd=Pd, pm="Smeared", ratio=0.6, hname="15M@400", meth="General",
                                  plane="Between masonry courses", mu=0.7, squat_conf=False))
        # Vf = 0 (Mf/(Vf dv) taken as 1), fine grout (ze = 1.7 zs, 11.10.2.6.2 p96-97), 10M bars.
        cases.append(dict(ed=ed, mort="S", unit=20.0, t=240.0, L=4000.0, H=6000.0, grout="full", bar="10M",
                          nb=9, Pf=100.0, Pd=60.0, pm="Discrete", ratio=0.6, hname="none", meth="General",
                          plane="Base/support joint", mu=1.0, squat_conf=False, Vf=0.0))
        for hname in ("none", "10M@800"):
            cases.append(dict(ed=ed, mort="S", unit=20.0, t=190.0, L=4000.0, H=6000.0, grout="full", bar="15M",
                              nb=9, Pf=100.0, Pd=60.0, pm="Discrete", ratio=0.6, hname=hname, meth="General",
                              plane="Base/support joint", mu=1.0, squat_conf=False, grout_type="Fine"))
    for c in cases:
        reinforced_case(tally, **c)


# ---------------------------------------------------------------------------------------------
# Unreinforced walls
# ---------------------------------------------------------------------------------------------
COND = {"hollow": "Hollow ungrouted", "grouted": "Fully grouted hollow", "solid": "Full solid units (100 % net)"}


def unreinforced_case(tally: Tally, ed, mort, unit, t, L, H, cond, Pf, Pd, ratio, plane, mu, squat_conf):
    Vf = 0.05 * t * L / 1000.0
    Mf = ratio * Vf * 0.8 * L / 1000.0
    label = f"URM {ed} {mort} {unit} t{t:.0f} L{L:.0f} H{H:.0f} {cond} Pf{Pf:.1f} r{ratio} {plane[:4]} mu{mu} sq{squat_conf}"
    try:
        r = engine_wall(edition=ED[ed], wall_type="Unreinforced masonry", length=L, height=H, thickness=t,
                        nominal_unit_strength=unit, mortar_type="Type " + mort, unreinforced_condition=COND[cond],
                        bar_count=0, factored_axial=Pf, factored_moment=Mf, factored_shear=Vf,
                        dead_load_compression=Pd, horizontal_reinforcement_type="None",
                        squat_shear_distribution_confirmed=squat_conf, sliding_friction=mu, sliding_plane=plane,
                        uncracked_area_fraction=0.5)
    except E.CalculationError as exc:
        tally.failures.append(f"{label} | engine error: {exc}")
        return
    tally.cases += 1
    fmh, fmg = C.fm_table(ed, mort, unit)
    fm = fmh if cond == "hollow" else fmg
    Ae = (2 * 36.2 if cond == "hollow" else t) * L
    tally.compare(label, "f'm hollow", r.section.fm_ungrouted, fmh)
    tally.compare(label, "f'm grouted", r.section.fm_grouted, fmg)
    # 7.4 / 8.4: Pr,max = 0.80 (0.85 phi_m f'm Ae)
    tally.compare(label, "Pr,max", r.axial_cap, 0.8 * 0.85 * 0.6 * fm * Ae / 1000.0)
    tally.compare(label, "Mr", r.moment_resistance, C.unreinforced_mr(ed, L, t, unit, mort, cond, Pf))
    sh = C.unreinforced_shear_vr(ed, L, H, t, unit, mort, cond, Pd, Mf, Vf, squat_increase=squat_conf)
    tally.compare(label, "Vm", r.shear.masonry_resistance, sh["Vm"])
    tally.compare(label, "Vr,max", r.shear.maximum_resistance, sh["Vr_max"])
    tally.compare(label, "Vr", r.shear.resistance, sh["Vr"])
    gmap = {"hollow": "hollow", "grouted": "full", "solid": "solid"}
    sl = C.sliding_vr(ed, L, t, unit, mort, gmap[cond], Pd, Pf, mu, 0.0, 400.0,
                      plane="base" if plane.startswith("Base") else "course", uncracked_fraction=0.5,
                      reinforced=False)
    tally.compare(label, "sliding Vr", r.sliding.resistance, sl)


def unreinforced_grid(tally: Tally) -> None:
    variants = list(itertools.product((0.2, 0.6, 1.5), ("Base/support joint", "Between masonry courses")))
    k = 0
    geo = itertools.product(("S304-14", "S304-24"), ("S", "N"), (15.0, 30.0), (190.0, 240.0),
                            (1200.0, 3000.0, 6000.0), (3000.0, 7500.0), ("hollow", "grouted", "solid"))
    for ed, mort, unit, t, L, H, cond in geo:
        fmh, fmg = C.fm_table(ed, mort, unit)
        fm = fmh if cond == "hollow" else fmg
        Ae = (2 * 36.2 if cond == "hollow" else t) * L
        prmax = 0.8 * 0.85 * 0.6 * fm * Ae / 1000.0
        for frac in (0.0, 0.03, 0.15, 0.7, 0.999):
            Pf = frac * prmax
            ratio, plane = variants[k % len(variants)]
            mu = (1.0, 0.7)[(k // 2) % 2]
            unreinforced_case(tally, ed, mort, unit, t, L, H, cond, Pf, 0.6 * Pf, ratio, plane, mu, (k // 3) % 2 == 0)
            k += 1
    for ed in ("S304-14", "S304-24"):
        for unit in (12.5, 25.0, 35.0):
            for cond in ("hollow", "grouted", "solid"):
                unreinforced_case(tally, ed, "N", unit, 190.0, 3000.0, 2400.0, cond, 80.0, 48.0, 0.6,
                                  "Between masonry courses", 1.0, True)


def run(variants_per_case: int = 1) -> Tally:
    tally = Tally()
    reinforced_grid(tally, variants_per_case)
    reinforced_targeted(tally)
    unreinforced_grid(tally)
    return tally


def main() -> int:
    start = time.time()
    # "--dense" runs three shear/sliding variants per reinforced case (about 6,000 engine runs).
    tally = run(3 if "--dense" in sys.argv[1:] else 1)
    print(f"engine runs {tally.cases}, comparisons {tally.comparisons}, {time.time() - start:.1f} s")
    for key in EXCEPTION_IDS:
        print(f"  {key}: applied in {tally.applied[key]} comparisons, changed the value in {tally.changed[key]}")
    if tally.failures:
        print(f"FAIL: {len(tally.failures)} unexplained differences above 0.5 %")
        for line in tally.failures[:40]:
            print("  " + line)
        return 1
    print("CLEANROOM_CROSSCHECK=PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
