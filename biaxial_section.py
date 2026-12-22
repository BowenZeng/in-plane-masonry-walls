"""Plane-section biaxial resistance of the finite wall section (plan WP-E2a; register I-38).

S304-14 10.8 / S304:24 11.8 give no wall equation for combined in-plane and
out-of-plane bending (10.9.3 / 11.9.3 is the column form). This module is the
rational analysis the project reads into them (I-38): plane sections, the
masonry strain eps_mu = 0.003 at the extreme compression corner, a rotated
neutral axis, the equivalent rectangular block of depth beta_1,k c of each
material measured normal to the axis, sigma = 0.85 phi_m f'm,k (no chi, as the
in-plane engine), no masonry tension, elastic-plastic steel (tension <= kdev
fy; compression only with qualifying ties, displaced grout deducted), at a
fixed axial force P along the applied moment direction. It does not
demonstrate compression-zone stability, lateral buckling or span-wise
second-order effects (I-39; those come from the demand records).

Library function: the app does not call it (G12, BX-4 / UI-8). The app's
10.8 / 11.8 item is the linear screen in_plane_engine reports: the column rule
of 10.9.3 / 11.9.3, which the textbook uses for walls (Eq. 7.12; register I-38).

What the module refuses (G12; status, lam None): unreinforced walls (BX-3;
Clause 7 / 8 limit the block to e <= 0.33 of the section and need an
uncracked section beyond it), walls whose 10.6.1 / 11.6.1 width acting with
each bar does not cover the wall length (BX-2; the masonry is modelled over
the full length), and squat walls with a bar in tension (BX-1, register
I-40; plane sections do not apply to deep members, 10.2.1 / 10.2.8 and
11.2.1 / 11.2.8). A demand without the minimum primary moment Pf x 0.1t
(10.7.2 / 11.7.2) or without declared secondary effects is
"incomplete_demand" (BXV-2, register I-39): lam is then for information only.

Geometry (mm): x along the wall (0..L), y through the thickness (0..t).
Grouted segments of the in-plane section are one rectangle over [0, t] at
f'm,g; hollow segments are two face shells [0, tf] and [t - tf, t] at f'm,ug
(tf of the edition, as the in-plane section). Bars lie at the in-plane bar
positions and at y = t - cover (cover measured as the out-of-plane strip's
cover_to_bar_centre, so its depth d = t - cover from the face y = 0).
Signs: P compression +; M_ip > 0 compresses the end x = 0 (as the in-plane
engine); M_oop > 0 compresses the face y = 0. Moments about the in-plane
section centroid and t/2. Forces kN, moments kNm.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math

if __package__:
    from . import in_plane_engine as ip
else:
    import in_plane_engine as ip

THETA_SAMPLES = 72
ROOT_ITERATIONS = 60
C_ITERATIONS = 80
SQUAT_DETAIL = "squat-wall biaxial method outstanding (WP-E2d, register I-40)"
# Minimum primary moment Pf x 0.10t (S304-14 10.7.2, PDF p76; S304:24 11.7.2, PDF p90-91).
MINIMUM_ECCENTRICITY_RATIO = 0.10
# Vertical spacing of reinforced bond beams up to which S304:24 11.6.1 b) i) takes 6t in stack pattern (PDF p89).
STACK_BOND_BEAM_SPACING_LIMIT = 1200.0
# The interpretation entries this module implements (owned by the in-plane engine register).
BIAXIAL_INTERPRETATIONS = {key: ip.INTERPRETATIONS[key] for key in ("I-38", "I-39", "I-40")}


@dataclass(frozen=True)
class Region:
    x0: float
    x1: float
    y0: float
    y1: float
    fm: float
    grouted: bool


@dataclass(frozen=True)
class BiaxialSection:
    length: float
    thickness: float
    regions: tuple[Region, ...]
    bars: tuple[tuple[float, float], ...]
    bar_area: float
    fy: float
    kdev: float
    ties: bool
    fm_grouted: float
    centroid_x: float
    centroid_y: float
    squat: bool
    axial_cap: float      # Pr,max, kN (in-plane engine, 0.80 factor)
    tension_cap: float    # Tr, kN
    face_shell: float | None


def _unreinforced_detail(wall: ip.WallInput) -> str:
    """BX-3: why an unreinforced wall is outside the module."""
    s14 = wall.edition == "S304-14"
    clauses = "7.2.1 Note 2, 7.2.2 and 7.2.3" if s14 else "8.2.1 Note 2, 8.2.2 and 8.2.3"
    return (f"unreinforced wall: Clause {'7' if s14 else '8'} allows the rectangular block only up to e = 0.33 of the "
            f"section dimension and needs an uncracked section beyond it ({clauses}); the module's reinforced "
            f"plane-section model does not apply")


def effective_width_reason(wall: ip.WallInput) -> str | None:
    """BX-2: None when the width acting with each bar in minor-axis bending covers the wall length, else why not.

    S304-14 10.6.1 (PDF p74): the lesser of the bar spacing and 4t (running
    bond) or the length of the reinforced unit (stack pattern). S304:24 11.6.1
    (PDF p89): 6t for running bond or for stack pattern with reinforced bond
    beams at a vertical spacing not exceeding 1200 mm; the unit length for other
    stack pattern. The module counts the masonry over the full length, which is
    the clause model only when the width, centred on each bar, leaves no gap:
    s <= 4t / 6t and the end distance e <= s/2. The unit-length rule is not
    modelled (no unit length input).
    """
    s14 = wall.edition == "S304-14"
    t = wall.thickness
    spacing = (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
    bond_beams = (wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_reinforcement_area > 0.0
                  and wall.horizontal_reinforcement_spacing <= STACK_BOND_BEAM_SPACING_LIMIT + 1.0e-9)
    if wall.bond_pattern == "Stack pattern" and (s14 or not bond_beams):
        clause = "10.6.1(b)(ii)" if s14 else "11.6.1 b) ii)"
        return (f"stack pattern{'' if s14 else ' without reinforced bond beams at 1200 mm or less'}: the width acting "
                f"with one bar is the length of the reinforced unit ({clause}), which the module does not model")
    factor = 4.0 if s14 else 6.0
    clause = "10.6.1(b)(i)" if s14 else "11.6.1 b) i)"
    if spacing > factor * t + 1.0e-9:
        return (f"bar spacing s = {spacing:.1f} mm > {factor:.0f}t = {factor * t:.0f} mm ({clause}): the width "
                f"acting with each bar leaves masonry between the bars uncounted, which the module does not model")
    if wall.end_bar_distance > spacing / 2.0 + 1.0e-9:
        return (f"end distance {wall.end_bar_distance:.1f} mm > s/2 = {spacing / 2.0:.1f} mm ({clause}): the width "
                f"s acting with the end bar does not reach the wall end, which the module does not model")
    return None


def build_section(wall: ip.WallInput, cover_to_bar_centre: float | None = None) -> BiaxialSection:
    if wall.wall_type == "Unreinforced masonry":
        raise ip.CalculationError(f"Biaxial section check: {_unreinforced_detail(wall)} (BX-3).")
    section = ip.section_properties(wall, "Discrete")
    t = wall.thickness
    cover = t / 2.0 if cover_to_bar_centre is None else cover_to_bar_centre
    if not 0.0 < cover < t:
        raise ip.CalculationError("The bar centre must lie inside the wall thickness.")
    regions = []
    tf = None
    for segment in section.segments:
        if segment.grouted:
            regions.append(Region(segment.x0, segment.x1, 0.0, t, segment.fm, True))
        else:
            tf = segment.effective_thickness / 2.0
            regions.append(Region(segment.x0, segment.x1, 0.0, tf, segment.fm, False))
            regions.append(Region(segment.x0, segment.x1, t - tf, t, segment.fm, False))
    bars = tuple((x, t - cover) for x in section.bar_positions)
    return BiaxialSection(
        wall.length, t, tuple(regions), bars, ip.BAR_AREAS[wall.bar_size], wall.fy,
        ip._development_factor(wall, section), ip._ties_qualify(wall), section.fm_grouted,
        section.centroid, t / 2.0, wall.height / wall.length < 1.0,
        ip._axial_cap(wall, section), ip._tension_cap(wall, section), tf)


def _clip(region: Region, nx: float, ny: float, limit: float) -> tuple[float, float, float]:
    """(area, centroid x, centroid y) of the rectangle part with nx x + ny y <= limit (Sutherland-Hodgman)."""
    corners = [(region.x0, region.y0), (region.x1, region.y0), (region.x1, region.y1), (region.x0, region.y1)]
    values = [nx * x + ny * y - limit for x, y in corners]
    if all(v <= 0.0 for v in values):
        area = (region.x1 - region.x0) * (region.y1 - region.y0)
        return area, (region.x0 + region.x1) / 2.0, (region.y0 + region.y1) / 2.0
    if all(v >= 0.0 for v in values):
        return 0.0, 0.0, 0.0
    polygon = []
    for i in range(4):
        (xa, ya), (xb, yb) = corners[i], corners[(i + 1) % 4]
        va, vb = values[i], values[(i + 1) % 4]
        if va <= 0.0:
            polygon.append((xa, ya))
        if (va < 0.0 < vb) or (vb < 0.0 < va):
            s = va / (va - vb)
            polygon.append((xa + s * (xb - xa), ya + s * (yb - ya)))
    area2 = cx = cy = 0.0
    for i in range(len(polygon)):
        (xa, ya), (xb, yb) = polygon[i], polygon[(i + 1) % len(polygon)]
        cross = xa * yb - xb * ya
        area2 += cross
        cx += (xa + xb) * cross
        cy += (ya + yb) * cross
    if abs(area2) <= 0.0:
        return 0.0, 0.0, 0.0
    return area2 / 2.0, cx / (3.0 * area2), cy / (3.0 * area2)


def _direction(theta: float) -> tuple[float, float]:
    return math.cos(theta), math.sin(theta)


def _origin(section: BiaxialSection, nx: float, ny: float) -> float:
    """n . p of the extreme compression corner of the gross rectangle."""
    return min(nx * x + ny * y for x in (0.0, section.length) for y in (0.0, section.thickness))


def depth_extent(section: BiaxialSection, theta: float) -> float:
    nx, ny = _direction(theta)
    return section.length * abs(nx) + section.thickness * abs(ny)


def resultants(section: BiaxialSection, theta: float, c: float) -> tuple[float, float, float]:
    """(P, M_ip, M_oop) at the neutral-axis depth c (mm, normal to the axis), kN and kNm."""
    if not (c > 0.0 and math.isfinite(c)):
        raise ip.CalculationError("Neutral-axis depth must be positive and finite.")
    nx, ny = _direction(theta)
    origin = _origin(section, nx, ny)
    force = mx = my = 0.0
    for region in section.regions:
        area, x, y = _clip(region, nx, ny, origin + ip.beta_one(region.fm) * c)
        if area <= 0.0:
            continue
        f = 0.85 * ip.PHI_M * region.fm * area
        force += f
        mx += f * (section.centroid_x - x)
        my += f * (section.centroid_y - y)
    block_grout = ip.beta_one(section.fm_grouted) * c
    for x, y in section.bars:
        u = nx * x + ny * y - origin
        strain = ip.EPS_MU * (u - c) / c   # tension +
        if strain > 0.0:
            f = -ip.PHI_S * section.bar_area * min(section.kdev * section.fy, ip.E_S * strain)
        elif section.ties:
            f = ip.PHI_S * section.bar_area * min(section.fy, ip.E_S * -strain)
            if u <= block_grout:
                f = max(0.0, f - 0.85 * ip.PHI_M * section.fm_grouted * section.bar_area)
        else:
            continue
        force += f
        mx += f * (section.centroid_x - x)
        my += f * (section.centroid_y - y)
    return force / 1000.0, mx / 1.0e6, my / 1.0e6


def neutral_axis_at_axial(section: BiaxialSection, theta: float, p: float) -> float | None:
    """c with P(c) = P by bisection, or None when P is not reached.

    Without tied compression steel P(c) is non-decreasing in c. With tied
    compression steel it is not (BXV-3): when a compressed bar enters the
    grout block its displaced grout, 0.85 phi_m f'm,g Ab, is deducted at once
    (the (Ae - As) form of 10.4.2 / 11.4.2), so P(c) has small downward steps
    and a P inside a step is carried at up to three depths. The bisection
    returns one of them; the load factor then depends on the bracket within
    about 1e-3 relative (2.5e-4 in the BXV-3 wall).
    """
    extent = depth_extent(section, theta)
    lo, hi = 1.0e-9 * extent, extent / 0.5
    p_lo = resultants(section, theta, lo)[0]
    if p < p_lo - 1.0e-9 * max(1.0, abs(p_lo)):
        return None
    for _ in range(60):
        if resultants(section, theta, hi)[0] >= p:
            break
        hi *= 2.0
    else:
        return None
    scale = max(abs(p), 0.85 * ip.PHI_M * section.fm_grouted * section.length * section.thickness / 1000.0)
    for _ in range(C_ITERATIONS):
        mid = 0.5 * (lo + hi)
        value = resultants(section, theta, mid)[0]
        if abs(value - p) <= 1.0e-12 * scale:
            return mid
        if value < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def moments_at_axial(section: BiaxialSection, theta: float, p: float):
    c = neutral_axis_at_axial(section, theta, p)
    if c is None:
        return None
    force, m_ip, m_oop = resultants(section, theta, c)
    return m_ip, m_oop, c, force


def _theta(section: BiaxialSection, psi: float) -> float:
    """Neutral-axis angle from the sampling angle: tan(theta) = (L/t) tan(psi) clusters the
    samples where the axis turns from cutting the short sides to cutting the long sides,
    where the moment direction changes fastest for a long wall."""
    return math.atan2(section.length * math.sin(psi), section.thickness * math.cos(psi))


@dataclass
class BiaxialResult:
    # "ok"; "incomplete_demand" (lam for information only, BXV-2); "unsupported_unreinforced" (BX-3),
    # "unsupported_effective_width" (BX-2), "unsupported_squat" (BX-1), "net_tension", "no_root" (lam None);
    # "over_capacity" (P > Pr,max). detail says why.
    status: str
    p: float
    m_ip: float
    m_oop: float
    lam: float | None = None
    theta: float | None = None
    c: float | None = None
    mr_ip: float | None = None
    mr_oop: float | None = None
    residual_direction: float | None = None
    residual_axial: float | None = None
    multiplicity: int = 0
    tension_bars: int = 0
    reversed_lambda: float | None = None
    uniaxial_ip: float | None = None
    uniaxial_oop: float | None = None
    axial_cap: float = 0.0
    squat: bool = False
    notes: list = field(default_factory=list)
    detail: str = ""

    @property
    def verdict(self) -> str:
        """PASS / FAIL only for a usable demand on a supported section; otherwise INCOMPLETE or UNSUPPORTED."""
        if self.status == "ok":
            return "PASS" if self.lam is not None and self.lam >= 1.0 - 1.0e-9 else "FAIL"
        if self.status == "over_capacity":
            return "FAIL"
        if self.status == "incomplete_demand":
            return "INCOMPLETE"
        return "UNSUPPORTED"


def _solve(section: BiaxialSection, p: float, m_ip: float, m_oop: float, samples: int):
    """Smallest load factor lambda with (P, lambda M) on the surface, and its root data."""
    target = math.hypot(m_ip, m_oop)

    def evaluate(psi):
        theta = _theta(section, psi)
        found = moments_at_axial(section, theta, p)
        if found is None:
            return None
        mr_ip, mr_oop, c, force = found
        cross = mr_ip * m_oop - mr_oop * m_ip
        dot = mr_ip * m_ip + mr_oop * m_oop
        return cross, dot, theta, mr_ip, mr_oop, c, force

    grid = [2.0 * math.pi * k / samples for k in range(samples + 1)]
    values = [evaluate(psi) for psi in grid]
    roots = []
    for (a, va), (b, vb) in zip(zip(grid, values), zip(grid[1:], values[1:])):
        if va is None or vb is None:
            continue
        if abs(va[0]) <= 1.0e-12 * math.hypot(va[3], va[4]) * target and va[1] > 0.0:
            roots.append(va)   # the direction is met at a sample (e.g. a pure in-plane moment at theta = 0)
            continue
        if va[0] * vb[0] > 0.0 or max(va[1], vb[1]) <= 0.0:
            continue
        lo, hi, flo = a, b, va[0]
        best = vb
        for _ in range(ROOT_ITERATIONS):
            mid = 0.5 * (lo + hi)
            vm = evaluate(mid)
            if vm is None:
                break
            best = vm
            if vm[0] == 0.0:
                break
            if (vm[0] < 0.0) == (flo < 0.0):
                lo, flo = mid, vm[0]
            else:
                hi = mid
        if best[1] > 0.0:
            roots.append(best)
    solutions, seen = [], []
    for cross, dot, theta, mr_ip, mr_oop, c, force in roots:
        angle = theta % (2.0 * math.pi)
        if any(min(abs(angle - other), 2.0 * math.pi - abs(angle - other)) <= 1.0e-9 for other in seen):
            continue
        seen.append(angle)
        magnitude = math.hypot(mr_ip, mr_oop)
        solutions.append((magnitude / target, theta, c, mr_ip, mr_oop, force,
                          abs(cross) / (magnitude * target) if magnitude > 0.0 else math.inf))
    if not solutions:
        return None
    solutions.sort(key=lambda item: item[0])
    best = solutions[0]
    multiplicity = sum(1 for item in solutions if abs(item[0] - best[0]) <= 1.0e-9 * max(1.0, best[0]))
    return best, multiplicity


def uniaxial_limit(section: BiaxialSection, p: float, plane: str, sense: float = 1.0) -> float | None:
    """|M| at P in one plane: in-plane theta 0 / pi, out-of-plane pi/2 / 3pi/2."""
    theta = {"ip": 0.0, "oop": math.pi / 2.0}[plane] + (0.0 if sense >= 0.0 else math.pi)
    found = moments_at_axial(section, theta, p)
    if found is None:
        return None
    return abs(found[0] if plane == "ip" else found[1])


def tension_bar_count(section: BiaxialSection, theta: float, c: float) -> int:
    """Bars with tensile strain (depth u > c) at the neutral-axis angle theta and depth c."""
    nx, ny = _direction(theta)
    origin = _origin(section, nx, ny)
    return sum(1 for x, y in section.bars if nx * x + ny * y - origin > c)


def _squat_detail(wall: ip.WallInput, bars: int, state: str) -> str:
    s14 = wall.edition == "S304-14"
    clauses = "10.2.1 and 10.2.8" if s14 else "11.2.1 and 11.2.8"
    return (f"{SQUAT_DETAIL}: hw/lw = {wall.height / wall.length:.3f} < 1 with {bars} bar(s) in tension in the {state}; "
            f"plane sections do not apply to deep members and the reduced moment arm is not modelled ({clauses})")


def _demand_reasons(wall: ip.WallInput, p: float, m_oop: float, secondary_effects_included: bool) -> list[str]:
    """BXV-2 / register I-39: why the demand cannot show 10.8 (c) / 11.8 c)."""
    s14 = wall.edition == "S304-14"
    reasons = []
    minimum = MINIMUM_ECCENTRICITY_RATIO * wall.thickness * p / 1000.0
    if p > 0.0 and abs(m_oop) + 1.0e-9 < minimum:
        reasons.append(f"|M_oop| = {abs(m_oop):.3f} kN-m < Pf x 0.1t = {p:.3f} x 0.1 x {wall.thickness:.0f} / 1000 = "
                       f"{minimum:.3f} kN-m, the minimum primary moment ({'10.7.2' if s14 else '11.7.2'})")
    if not secondary_effects_included:
        reasons.append("M_oop not declared to include the secondary effects "
                       f"({'10.7.3-10.7.4' if s14 else '11.7.3-11.7.4'})")
    return reasons


def biaxial_resistance(wall: ip.WallInput, p: float, m_ip: float, m_oop: float, *,
                       cover_to_bar_centre: float | None = None, samples: int = THETA_SAMPLES,
                       secondary_effects_included: bool = False) -> BiaxialResult:
    """Biaxial resistance at fixed P along the applied moment direction (register I-38).

    status "ok": lam is the factor with (P, lam M_ip, lam M_oop) on the
    resistance surface (lam >= 1 passes; verdict PASS / FAIL);
    "incomplete_demand": lam as for "ok" but for information only, because
    |M_oop| < Pf x 0.1t or the secondary effects are not declared included
    (secondary_effects_included; register I-39, BXV-2); "over_capacity":
    P > Pr,max; "net_tension": P < 0 (unsupported); "no_root": no section state
    carries P in that direction; "unsupported_unreinforced" (BX-3),
    "unsupported_effective_width" (BX-2, effective_width_reason) and
    "unsupported_squat" (BX-1, register I-40: hw/lw < 1 with a bar in tension
    in the solved state, or under an in-plane moment in the in-plane state at
    P) give lam None. uniaxial_ip is None for a squat wall whose in-plane state
    at P has a bar in tension (not the 10.2.8 / 11.2.8 Mr). The reversed
    out-of-plane sense is solved as a diagnostic (reversed_lambda), never
    substituted.
    """
    if wall.wall_type == "Unreinforced masonry":
        return BiaxialResult("unsupported_unreinforced", p, m_ip, m_oop, detail=_unreinforced_detail(wall))
    section = build_section(wall, cover_to_bar_centre)
    result = BiaxialResult("ok", p, m_ip, m_oop, axial_cap=section.axial_cap, squat=section.squat)
    width = effective_width_reason(wall)
    if width is not None:
        result.status, result.detail = "unsupported_effective_width", width
        return result
    if p < 0.0:
        result.status, result.detail = "net_tension", "net axial tension: not supported by the module"
        return result
    if p > section.axial_cap + 1.0e-9:
        result.status, result.detail = "over_capacity", f"P = {p:.3f} kN > Pr,max = {section.axial_cap:.3f} kN"
        return result
    theta_ip = 0.0 if (m_ip if m_ip else 1.0) >= 0.0 else math.pi
    in_plane = moments_at_axial(section, theta_ip, p)
    in_plane_tension = 0 if in_plane is None else tension_bar_count(section, theta_ip, in_plane[2])
    if in_plane is not None and not (section.squat and in_plane_tension > 0):
        result.uniaxial_ip = abs(in_plane[0])
    result.uniaxial_oop = uniaxial_limit(section, p, "oop", m_oop if m_oop else 1.0)
    if section.squat and m_ip != 0.0 and in_plane_tension > 0:
        result.status, result.tension_bars = "unsupported_squat", in_plane_tension
        result.detail = _squat_detail(wall, in_plane_tension, "in-plane state at P")
        return result
    reasons = _demand_reasons(wall, p, m_oop, secondary_effects_included)
    if m_ip == 0.0 and m_oop == 0.0:
        result.lam = math.inf
    else:
        solved = _solve(section, p, m_ip, m_oop, samples)
        if solved is None:
            result.status, result.detail = "no_root", "no section state carries P in the moment direction"
            return result
        (lam, theta, c, mr_ip, mr_oop, force, residual), multiplicity = solved
        result.tension_bars = tension_bar_count(section, theta, c)
        if section.squat and result.tension_bars > 0:
            result.status = "unsupported_squat"
            result.detail = _squat_detail(wall, result.tension_bars, "solved state")
            return result
        result.lam, result.theta, result.c, result.mr_ip, result.mr_oop = lam, theta, c, mr_ip, mr_oop
        result.residual_direction = residual
        result.residual_axial = abs(force - p) / max(abs(p), 0.85 * ip.PHI_M * section.fm_grouted
                                                     * section.length * section.thickness / 1000.0)
        result.multiplicity = multiplicity
        if m_oop != 0.0:
            reversed_solution = _solve(section, p, m_ip, -m_oop, samples)
            result.reversed_lambda = reversed_solution[0][0] if reversed_solution else None
    if reasons:
        result.status = "incomplete_demand"
        result.detail = "; ".join(reasons) + ": the load factor is for information only (register I-39)"
    return result


__all__ = ["BIAXIAL_INTERPRETATIONS", "BiaxialResult", "BiaxialSection", "MINIMUM_ECCENTRICITY_RATIO", "Region",
           "SQUAT_DETAIL", "STACK_BOND_BEAM_SPACING_LIMIT", "biaxial_resistance", "build_section", "depth_extent",
           "effective_width_reason", "moments_at_axial", "neutral_axis_at_axial", "resultants",
           "tension_bar_count", "uniaxial_limit"]
