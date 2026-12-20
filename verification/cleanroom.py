"""
cleanroom.py - independent in-plane design calculator for RECTANGULAR CONCRETE BLOCK walls
written only from CSA S304-14 (incl. Update No. 1, Feb 2015) and CSA S304-24 (first April 2024 print;
since brought to the current print, April 2024 incl. June 2025 errata: changes 4 and 5 below),
with the S304-14-based textbook chapter "IP wall design.pdf" used for method only.

PROVENANCE (clean room).  This calculator was written during the 3 December 2026 audit by a checker who
read only the two standards (page images, because the equations are images) and the textbook chapter.
The checker never saw the app's engine (in_plane_engine.py) or its tests.  It is kept in the repository
as a second, independent implementation; verification/compare_cleanroom.py compares the two on a grid.
It does not import anything from the engine, and the engine must never import from it.

Changes made after the audit (2026-12-03, listed so the independence claim stays accurate; each was
decided from the standard, not copied from the engine):
  1. Bug fix: reinforced_mr is clamped at zero.  Under the squat-wall rule (S304-14 10.2.8 p74;
     S304-24 11.2.8 p88) all tension acts at d = min(0.67 lw, 0.7 hw); with net axial tension and
     d < lw/2 the moment about mid-length came out negative.  A resistance cannot be negative.
  2. S304-24 11.10.2.6.3 e) (p97) implemented: eps_x is doubled only when the axial tension is large
     enough to crack the flexural compression face, i.e. Pf/Ae + Mf/S < 0 (compression positive,
     fully grouted Ae = t lw, S = t lw^2/6).  The original version never doubled.  The 0.003 limit of
     d) is applied again after doubling (d) and e) are both "conditions [that] shall apply" in
     evaluating eps_x).  This last point is a reading, flagged as shared in compare_cleanroom.py.
  3. Keyword options used only by verification/compare_cleanroom.py to test documented alternative
     readings: shear_vr(..., dv=...) and reinforced_mr(..., beta1_per_part=...).  The defaults keep
     the behaviour described in the docstrings.
  4. S304-24 8.10.2.3 follows the current print (April 2024, incl. June 2025 errata; new PDF p63):
     vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm).  The original version followed the first April 2024 print
     (no sqrt(f'm)) and offered apply_errata=True; the default is now apply_errata=True, and
     apply_errata=False reproduces the first print for before/after comparisons only.
  5. S304-24 page references were renumbered to the current print (182 PDF pages): old p1-68 -> +1,
     old p75 onward -> +2 (nothing was cited on the reflowed old p69-74).  One page break moved:
     11.10.2.6.2 starts at the foot of p96 (ze = 300) and its equation ze = ga zs is on p97.
     S304-14 page references are unchanged.
  6. Port onto PR #1 (December 2026, port group G13): keyword option shear_vr(..., doubling="cracked")
     for the S304-24 11.10.2.6.3 e) (p97) reading the port map decided for (item B4, PR #1 register I-7):
     the compression face of the cracked section (masonry carries no tension, bars elastic, strain zero
     at the compression face, so bar forces in proportion to x) has no compression when the axial
     tension acts at or inside e_t = sum x (x - lw/2) / sum x from mid-length, i.e. Mf <= |Pf| e_t.
     The default stays "gross" (change 2), the clean room's own reading; compare_cleanroom.py uses the
     option under its exception X7.  Nothing else in this file was changed for the port.

Units: mm, MPa (N/mm2), N internally.  Inputs/outputs in kN and kN*m.  Compression positive.
edition in {"S304-14", "S304-24"}.  Standard library only.

Page references are PDF page numbers (not printed page numbers) of:
  S304-14 = CSA S304-14 Design of masonry structures (PDF with Update No. 1; the PDF carries the
            Update No. 1 replacement pages 37 and 38 as PDF p4 and p5; those govern over the original
            PDF p56 and p57)
  S304-24 = CSA S304:24 Design of masonry structures (April 2024, incl. June 2025 errata; the current
            print, 182 PDF pages)
Textbook = "IP wall design.pdf" (S304-14 based), Chapter 7.

Common constants
  phi_m = 0.60, phi_s = 0.85          S304-14 Cl. 4.3.2 (p39);  S304-24 Cl. 5.3.2 (p45)
  Es = 200 000 MPa                    S304-14 Cl. 6.5.1 (p48);  S304-24 Cl. 7.5.1 (p55)
  eps_mu = 0.003                      S304-14 Cl. 10.2.2 (p73); S304-24 Cl. 11.2.2 (p87)
  fy of bars <= 400 MPa for design    S304-14 Cl. 5.5 (p47);    S304-24 Cl. 6.5 (p54)

Misprints / ambiguities noticed (implemented as printed unless stated):
  S304-14 7.10.2.1 (p55): upper limit printed "0.4 phi_m sqrt(f'm) bw d_w gamma_g" - read d_w as dv.
  S304-14 10.10.2.2 (p80): squat limit printed with "d_b" (bar diameter) - read as dv.
  S304-14 7.10.5.1 (Update No.1, PDF p5): course equation uses "P1" (undefined here; P1 is the Annex E
          failure load) - read as Pd (as the textbook Eq. 7.19 and S304-24 8.10.5 do).  Auc unit "mm" -> mm2.
  S304-24 8.10.4, 8.10.5 (p64), 11.10.4, 11.10.5.1 (p98), 17.11.10 (p146): friction terms printed WITHOUT
          phi_m (S304-14 has phi_m mu C).  Consistent in five places, so implemented as printed; it raises
          friction resistance by 1/0.6 relative to S304-14.

Corrected by the June 2025 errata (not misprints in the current print; implemented as the current print reads):
  S304-24 8.10.2.3 (new PDF p63, delta mark in the margin): vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm).  The
          first April 2024 print had no sqrt(f'm); the errata added it.  apply_errata=False gives the
          first print, for before/after comparisons only (change 4 above).
  S304-24 11.10.2.5 a) (new PDF p96, delta mark in the margin): the partially grouted beta "shall be taken
          as that specified in Clause 11.10.2.6.1".  The first April 2024 print said 11.10.2.6.2 (which
          is ze); the errata corrected the reference.  The beta equation of 11.10.2.6.1 is what was
          implemented from the start, so no number changes.
"""

import math

EDITIONS = ("S304-14", "S304-24")

PHI_M = 0.60      # S304-14 4.3.2 (p39); S304-24 5.3.2 (p45)
PHI_S = 0.85      # S304-14 4.3.2 (p39); S304-24 5.3.2 (p45)
ES = 200000.0     # S304-14 6.5.1 (p48); S304-24 7.5.1 (p55)
EPS_MU = 0.003    # S304-14 10.2.2 (p73); S304-24 11.2.2 (p87)
FY_BAR_MAX = 400.0  # S304-14 5.5 (p47); S304-24 6.5 (p54): specified fy of BARS used in design <= 400 MPa
CHI = 1.0         # S304-14 10.2.6 (p73): chi = 1.0 for compression normal to the bed face (in-plane bending
                  # of a vertically spanning wall).  S304-24 11.2.6.1 (p87-88) has no chi factor at all.

# ---------------------------------------------------------------------------------------------
# Table 4 - f'm for concrete block masonry, MPa (unit strength on average net area)
#   S304-14 Table 4, PDF p131.  S304-24 Table 4, PDF p149.
#   Footnote "*": "Linear interpolation may be used" (both editions) -> interpolation IS permitted.
#   Row "30 or more": units > 30 MPa use the 30 MPa row (Cl. 5.1.2 / 6.1.2 may justify more).
#   Columns: (ungrouted hollow units, solid units or grouted hollow units)
# ---------------------------------------------------------------------------------------------
_TABLE4 = {
    "S304-14": {  # PDF p131
        "S": {30: (17.5, 13.5), 20: (13.0, 10.0), 15: (10.0, 7.5), 10: (6.5, 5.0)},
        "N": {30: (12.0, 9.0), 20: (10.0, 7.5), 15: (8.0, 6.0), 10: (6.0, 4.5)},
    },
    "S304-24": {  # PDF p149
        "S": {30: (20.5, 16.0), 20: (15.5, 12.0), 15: (12.0, 9.0), 10: (7.5, 6.0)},
        "N": {30: (14.0, 10.5), 20: (12.0, 9.0), 15: (9.5, 7.0), 10: (7.0, 5.5)},
    },
}

# Table 5 - ft normal to bed joints (vertical span), MPa.  S304-14 Table 5 PDF p132; S304-24 Table 5 PDF p150.
# In-plane bending of a wall produces flexural tension normal to the bed joints.
_TABLE5_NORMAL = {
    # unit type: {mortar: ft}   (identical in both editions)
    "block": {"S": 0.40, "N": 0.30},          # "Concrete brick and block" (hollow ungrouted, solid block)
    "grouted": {"S": 0.65, "N": 0.50},        # "Grouted hollow block and brick"
}


def _check_edition(edition):
    if edition not in EDITIONS:
        raise ValueError("edition must be 'S304-14' or 'S304-24'")


def _mortar(m):
    m = str(m).strip().upper()
    if m not in ("S", "N"):
        raise ValueError("mortar must be 'S' or 'N'")
    return m


def fm_table(edition, mortar, unit_strength):
    """Table 4 f'm (MPa) -> (fm_hollow, fm_grouted).

    S304-14 Table 4 (PDF p131); S304-24 Table 4 (PDF p149).  Linear interpolation is permitted by the
    footnote '*' of both tables.  Units stronger than 30 MPa take the '30 or more' row.  Units weaker than
    10 MPa are outside the table (ValueError)."""
    _check_edition(edition)
    m = _mortar(mortar)
    tab = _TABLE4[edition][m]
    u = float(unit_strength)
    if u < 10.0 - 1e-9:
        raise ValueError("unit strength below 10 MPa is outside Table 4")
    if u >= 30.0:
        return tab[30]
    keys = sorted(tab)
    for lo, hi in zip(keys[:-1], keys[1:]):
        if lo - 1e-9 <= u <= hi + 1e-9:
            r = (u - lo) / (hi - lo)
            h = tab[lo][0] + r * (tab[hi][0] - tab[lo][0])
            g = tab[lo][1] + r * (tab[hi][1] - tab[lo][1])
            return (h, g)
    raise ValueError("unit strength not in table range")


def _beta1(fm):
    """S304-14 10.2.6 (p73) / S304-24 11.2.6.1 (p88): beta1 = 0.8 for f'm <= 20 MPa, minus 0.1 per 10 MPa
    above 20 MPa; linear interpolation permitted (Note)."""
    if fm <= 20.0:
        return 0.8
    return 0.8 - 0.1 * (fm - 20.0) / 10.0


def _fy_bar(fy):
    # S304-14 5.5 (p47) / S304-24 6.5 (p54): specified fy of reinforcing bars used for design <= 400 MPa
    return min(float(fy), FY_BAR_MAX)


# ---------------------------------------------------------------------------------------------
# Section model (strips along the wall length; compression face at x = 0)
# ---------------------------------------------------------------------------------------------
def _bar_positions(L, n_bars, end_dist):
    """Equally spaced bars from end_dist to L - end_dist (task definition).  One bar -> at mid-length."""
    n = int(n_bars)
    if n <= 0:
        return []
    if n == 1:
        return [L / 2.0]
    sp = (L - 2.0 * end_dist) / (n - 1)
    return [end_dist + i * sp for i in range(n)]


def _grouted_intervals(L, xs, cell_width):
    """Grouted cells of width cell_width centred on each bar, clipped to the wall, overlaps merged."""
    ivs = sorted((max(0.0, x - cell_width / 2.0), min(L, x + cell_width / 2.0)) for x in xs)
    merged = []
    for a, b in ivs:
        if merged and a <= merged[-1][1] + 1e-9:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def _strips(edition, L, t, unit, mortar, grout, xs, face_shell, cell_width, partial_method="discrete"):
    """Return list of strips (x0, x1, width_b, fm) describing the effective section along the length.

    grout = "full": whole wall grouted, width t, f'm from 'grouted hollow' column (Table 4).
    grout = "partial": cells of width cell_width centred on each bar are grouted (width t, grouted f'm);
       elsewhere face-shell bedding only (effective width 2*face_shell, hollow f'm).  The effective area
       follows S304-14 10.3 (p74) / S304-24 11.3 (p88): mortar-bedded area plus grout-filled voids.
       partial_method = "smeared": one equivalent strip with t_eff = Ae/L and an area-weighted f'm,
       permitted by Table 4 Note (3) (S304-14 p131; S304-24 p150) and the textbook Eq. 7.10/7.11 (p20-21).
       partial_method = "discrete": grouted and ungrouted parts treated separately (Table 4 Note (3),
       with compatibility of deformations = the single plane-section strain profile).
    grout = "hollow"/"none": face shells only, hollow f'm.
    """
    fmh, fmg = fm_table(edition, mortar, unit)
    g = str(grout).lower()
    if g in ("full", "grouted", "solid"):
        return [(0.0, L, t, fmg)]
    if g in ("hollow", "none", "ungrouted"):
        return [(0.0, L, 2.0 * face_shell, fmh)]
    if g != "partial":
        raise ValueError("grout must be 'full', 'partial' or 'hollow'")
    cells = _grouted_intervals(L, xs, cell_width)
    strips = []
    x = 0.0
    for a, b in cells:
        if a > x + 1e-9:
            strips.append((x, a, 2.0 * face_shell, fmh))
        strips.append((a, b, t, fmg))
        x = b
    if x < L - 1e-9:
        strips.append((x, L, 2.0 * face_shell, fmh))
    if partial_method == "smeared":
        Ae = sum((x1 - x0) * b for x0, x1, b, f in strips)
        Fm = sum((x1 - x0) * b * f for x0, x1, b, f in strips)
        return [(0.0, L, Ae / L, Fm / Ae)]
    if partial_method != "discrete":
        raise ValueError("partial_method must be 'discrete' or 'smeared'")
    return strips


def _section_props(strips):
    Ae = sum((x1 - x0) * b for x0, x1, b, f in strips)
    FA = sum((x1 - x0) * b * f for x0, x1, b, f in strips)   # sum f'm * area
    return Ae, FA


def _masonry_block(strips, a, L):
    """Equivalent rectangular stress block of depth a from x = 0.
    Stress = 0.85*phi_m*chi*f'm (S304-14 10.2.6, p73) = 0.85*phi_m*f'm (S304-24 11.2.6.1, p87-88).
    Returns (force N, moment about mid-length N*mm, positive = resisting)."""
    F = 0.0
    M = 0.0
    for x0, x1, b, fm in strips:
        lo, hi = x0, min(x1, a)
        if hi <= lo:
            continue
        f = 0.85 * PHI_M * CHI * fm * b * (hi - lo)
        F += f
        M += f * (L / 2.0 - 0.5 * (lo + hi))
    return F, M


# ---------------------------------------------------------------------------------------------
# Reinforced walls - axial and flexure
# ---------------------------------------------------------------------------------------------
def reinforced_pr_max(edition, L, t, unit, mortar, bar_area, n_bars, end_dist, grout="full",
                      face_shell=36.2, cell_width=200.0):
    """Maximum factored axial resistance, kN.
    S304-14 10.4.1 (p74): Pr(max) = 0.80(0.85 phi_m f'm Ae).
    S304-24 11.4.1 (p88): Pr(max) = 0.80(0.85 phi_m f'm Ae).
    Untied vertical bars (no 10.4.2 / 11.4.2 credit).  For partial grouting the grouted and ungrouted
    parts carry their own f'm (Table 4 Note 3), i.e. sum(f'm_i * Ae_i)."""
    _check_edition(edition)
    xs = _bar_positions(L, n_bars, end_dist)
    strips = _strips(edition, L, t, unit, mortar, grout, xs, face_shell, cell_width, "discrete")
    Ae, FA = _section_props(strips)
    return 0.80 * (0.85 * PHI_M * FA) / 1000.0


def _solve_section(strips, L, beta1, xs, As_bar, fy, P, beta1_parts=None):
    """Solve neutral axis depth c (mm) for axial load P (N) by force equilibrium with strain compatibility.
    S304-14 10.2.1-10.2.7 (p72-73); S304-24 11.2.1-11.2.7 (p87-88):
      plane sections, eps_mu = 0.003, steel force phi_s*Es*eps*As <= phi_s*fy*As (10.2.3 / 11.2.3),
      masonry tension ignored (10.2.4 / 11.2.4), untied compression steel ignored (10.2.7 / 11.2.7).
    beta1_parts (optional, one value per strip): each part takes its own block depth beta1_i * c
    (grouted and ungrouted parts treated separately, Table 4 Note 3)."""
    def forces(c):
        a = min(beta1 * c, L)
        if beta1_parts is None:
            Cm, Mm = _masonry_block(strips, a, L)
        else:
            Cm = Mm = 0.0
            for strip, b1 in zip(strips, beta1_parts):
                f, m = _masonry_block([strip], min(b1 * c, L), L)
                Cm += f
                Mm += m
        T = []
        for x in xs:
            eps = EPS_MU * (x - c) / c          # tension positive
            if eps > 0:
                T.append(PHI_S * As_bar * min(ES * eps, fy))
            else:
                T.append(0.0)                    # compression steel not tied -> ignored
        return Cm, Mm, T

    smallest_beta1 = beta1 if beta1_parts is None else min(beta1_parts)
    lo, hi = 1e-6, L / smallest_beta1 * 1.0001
    for _ in range(300):
        mid = 0.5 * (lo + hi)
        Cm, Mm, T = forces(mid)
        if Cm - sum(T) - P > 0:
            hi = mid
        else:
            lo = mid
    c = 0.5 * (lo + hi)
    Cm, Mm, T = forces(c)
    return c, Cm, Mm, T


def reinforced_mr(edition, L, H, t, unit, mortar, bar_area, n_bars, end_dist, fy, Pf, grout="full",
                  partial_method="discrete", face_shell=36.2, cell_width=200.0, _details=False,
                  beta1_per_part=False):
    """Factored in-plane moment resistance (kN*m) at factored axial load Pf (kN), strain compatibility.

    Flexure: S304-14 10.2 (p72-74); S304-24 11.2 (p87-88).  Moments about the wall mid-length (Pf assumed
    applied at mid-length; the section is symmetric).  Returns None when Pf is outside the range
    [-sum(phi_s As fy), Pr(max)] (Pr(max) per 10.4.1 / 11.4.1).

    Low-aspect-ratio (squat) walls, hw/lw < 1.0:
      S304-14 10.2.8 (p74): designed as deep sections with a reduced moment arm; "d may be taken as 0.67 lw
        ... but not greater than 0.7 hw".  Implemented as in textbook Example 7.1(d) (p16-18): the neutral
        axis and bar forces come from strain compatibility with the actual bar depths; every bar in tension
        is then given the depth d = min(0.67 lw, 0.7 hw) for the moment.  The textbook (p18) states the
        clause is not intended to increase Mr, so Mr = min(squat Mr, regular Mr).
      S304-24 11.2.8 (p88): "in lieu of a more detailed analysis" dew = lesser of 0.67 lw, 0.7 hw, or the
        distance from the extreme compression fibre to the centroid of the tensile reinforcement
        (geometric centroid of the bars in tension).  All tension forces act at dew.

    The result is never below zero (post-audit fix 1, see the module docstring): a squat wall in axial
    tension with d < lw/2 otherwise gives a negative moment about mid-length.
    beta1_per_part=True gives each grouted / ungrouted part its own beta1 (Table 4 Note 3, S304-14 p131,
    S304-24 p150, parts treated separately with compatibility); the default uses the smallest beta1 of
    the parts for one block depth.
    """
    _check_edition(edition)
    fy = _fy_bar(fy)
    xs = _bar_positions(L, n_bars, end_dist)
    strips = _strips(edition, L, t, unit, mortar, grout, xs, face_shell, cell_width, partial_method)
    beta1 = min(_beta1(s[3]) for s in strips)   # one stress block depth; smallest beta1 of the parts
    P = Pf * 1000.0
    # 10.4.1 (p74) / 11.4.1 (p88); smeared and discrete give the same sum(f'm * A)
    Prmax = reinforced_pr_max(edition, L, t, unit, mortar, bar_area, n_bars, end_dist, grout,
                              face_shell, cell_width) * 1000.0
    Tmax = PHI_S * fy * bar_area * len(xs)
    if P > Prmax + 1e-6 or P < -Tmax - 1e-6:
        return None
    beta1_parts = [_beta1(s[3]) for s in strips] if beta1_per_part else None
    c, Cm, Mm, T = _solve_section(strips, L, beta1, xs, bar_area, fy, P, beta1_parts)
    M_reg = Mm + sum(Ti * (x - L / 2.0) for Ti, x in zip(T, xs))
    M = M_reg
    info = {"c": c, "a": min(beta1 * c, L), "Cm": Cm, "T": T, "xs": xs, "M_regular": M_reg / 1e6}
    if H / L < 1.0:
        Ttot = sum(T)
        if Ttot > 0:
            if edition == "S304-14":
                d_sq = min(0.67 * L, 0.7 * H)                               # 10.2.8 (p74)
                M_sq = Mm + Ttot * (d_sq - L / 2.0)
                M = min(M_reg, M_sq)
                info["d_squat"] = d_sq
            else:
                ten = [x for Ti, x in zip(T, xs) if Ti > 0]
                d_cent = sum(ten) / len(ten)                                # equal bars -> plain mean
                dew = min(0.67 * L, 0.7 * H, d_cent)                        # 11.2.8 (p88)
                M = Mm + Ttot * (dew - L / 2.0)
                info["d_squat"] = dew
    M = max(M, 0.0)                                                         # post-audit fix 1
    info["Mr"] = M / 1e6
    if _details:
        return info
    return M / 1e6


# ---------------------------------------------------------------------------------------------
# Reinforced walls - diagonal (in-plane) shear
# ---------------------------------------------------------------------------------------------
def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _mvd(Mf, Vf, dv):
    """Mf/(Vf dv) limited to 0.25..1.0 (S304-14 10.10.2.3 p81, 7.10.2.3 p4; S304-24 8.10.2.3 p63,
    11.10.2.6.1 p96).  Vf = 0 -> ratio taken as 1 (upper limit)."""
    if abs(Vf) < 1e-12:
        return 1.0
    return _clamp(abs(Mf) * 1e6 / (abs(Vf) * 1e3 * dv), 0.25, 1.0)


def shear_vr(edition, L, H, t, unit, mortar, grout, Pd, Pf, Mf, Vf, Av, s, fyh, bar_area, n_bars,
             end_dist, fy, method="simplified", coarse_grout=True, face_shell=36.2, cell_width=200.0,
             squat_increase=True, dv=None, doubling="gross"):
    """Reinforced in-plane diagonal shear.  Returns dict(Vm, Vs, Vr_max, Vr [kN], notes).

    dv = 0.8 lw (S304-14 10.10.2.1 p80 and 2.3 p30; S304-24 3.2 p35: dv "need not be taken as less than
    0.8 lw for walls").  bw/t = full thickness t (gamma_g accounts for partial grouting, textbook p33).
    For partial grouting f'm = area-weighted (smeared) value, Table 4 Note (3) / textbook Example 7.4(b).

    S304-14 10.10.2.1 (p80): Vr = phi_m(vm bw dv + 0.25 Pd) gamma_g + 0.60 phi_s Av fy dv/s
                             <= 0.4 phi_m sqrt(f'm) bw dv gamma_g
             10.10.2.2 (p80): squat (hw/lw < 1) limit may be raised to
                             0.40 phi_m sqrt(f'm) bw d gamma_g [2 - hw/lw], 0.5 <= hw/lw <= 1
                             (printed "d_b" - read as dv)
             10.10.2.3 (p81): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), 0.25 <= Mf/(Vf dv) <= 1
    S304-24 11.10.2.1 (p95): Vr = Vm + Vs <= Vr,max = 0.25 phi_m f'm t dv gamma_g  (no squat increase)
             11.10.2.2 (p95): Vm = phi_m beta sqrt(f'm) t dv gamma_g
             11.10.2.3 (p95): Vs = phi_s Av fy dv cot(theta1)/s, dv cot(theta1) <= hw
             11.10.2.5 (p96) simplified; 11.10.2.6 (p96-97) general; 11.10.2.7 (p97) Av,min = 0.35 t s/fy
             11.10.2.6.3 e) (p97): eps_x doubled when the axial tension cracks the flexural compression
             face, Pf/Ae + Mf/S < 0 (post-audit change 2); 0.003 limit of d) kept after doubling.
    dv (optional): an effective shear depth other than 0.8 lw, for testing other readings only.
    doubling (optional, change 6): "gross" (default) tests Pf/Ae + Mf/S < 0 for 11.10.2.6.3 e);
    "cracked" tests Mf <= |Pf| e_t on the cracked section (the reading decided in the port, item B4).
    """
    _check_edition(edition)
    notes = []
    fy = _fy_bar(fy)
    xs = _bar_positions(L, n_bars, end_dist)
    g = str(grout).lower()
    strips = _strips(edition, L, t, unit, mortar, grout, xs, face_shell, cell_width, "discrete")
    Ae, FA = _section_props(strips)
    fm = FA / Ae
    Ag = t * L
    full = g in ("full", "grouted", "solid")
    gam = 1.0 if full else min(Ae / Ag, 0.5)
    dv = 0.8 * L if dv is None else float(dv)
    Pd_N = Pd * 1000.0
    Av = float(Av or 0.0)
    has_s = Av > 0 and s and s > 0
    if fyh > FY_BAR_MAX:
        notes.append("fyh > 400 MPa: allowed only for wire (G30.3); bars are limited to 400 MPa (5.5/6.5).")
    notes.append("dv = 0.8*lw = %.0f mm; gamma_g = %.3f; f'm used = %.3f MPa" % (dv, gam, fm))

    if edition == "S304-14":
        if method != "simplified":
            notes.append("S304-14 has a single method (10.10.2); 'method' ignored")
        ratio = _mvd(Mf, Vf, dv)
        vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)                           # 10.10.2.3 (p81)
        Vm = max(0.0, PHI_M * (vm * t * dv + 0.25 * Pd_N) * gam)            # 10.10.2.1 (p80)
        Vs = 0.60 * PHI_S * Av * fyh * dv / s if has_s else 0.0             # 10.10.2.1 (p80)
        Vrmax = 0.4 * PHI_M * math.sqrt(fm) * t * dv * gam                  # 10.10.2.1 (p80)
        if H / L < 1.0 and squat_increase:                                 # 10.10.2.2 (p80)
            r = _clamp(H / L, 0.5, 1.0)
            Vrmax = 0.40 * PHI_M * math.sqrt(fm) * t * dv * gam * (2.0 - r)
            notes.append("squat upper limit raised per 10.10.2.2 (requires shear input distributed along wall)")
        notes.append("vm = %.4f MPa, Mf/(Vf dv) = %.3f" % (vm, ratio))
    else:
        ratio = _mvd(Mf, Vf, dv)
        if full:
            Avmin = 0.35 * t * s / fyh if (s and s > 0) else float("inf")    # 11.10.2.7 (p97)
            has_min = has_s and Av >= Avmin - 1e-9
            # horizontal spacing of vertical bars, used as zs where permitted
            zbar = (L - 2.0 * end_dist) / (len(xs) - 1) if len(xs) > 1 else dv
            zbar_ok = bar_area >= 0.002 * t * zbar                            # 11.10.2.5 d) / 11.10.2.6.2
            if method == "simplified":
                if fy > FY_BAR_MAX:
                    notes.append("simplified method requires longitudinal fy <= 400 MPa (11.10.2.5)")
                if Pf < 0:
                    notes.append("axial tension: 11.10.2.4 forbids the simplified method under significant tension")
                theta = 42.0                                                 # 11.10.2.5 (p96)
                if has_min:
                    beta = 0.18                                              # 11.10.2.5 b)
                else:
                    beta = 230.0 / (1000.0 + 1.4 * dv)                       # 11.10.2.5 c)
                    if zbar_ok and zbar < dv:
                        beta_z = 230.0 / (1000.0 + 1.4 * zbar)               # 11.10.2.5 d) (permissive)
                        notes.append("beta with dv = %.4f; with zs = %.0f mm (11.10.2.5 d) = %.4f, used"
                                     % (beta, zbar, beta_z))
                        beta = beta_z
                notes.append("simplified: Av,min = %.1f mm2, Av>=Av,min: %s" % (Avmin, has_min))
            elif method == "general":
                # 11.10.2.6.3 (p97): eps_x = (Mf/dv + Vf + 0.5 Nf)/(2 Es As); Nf + tension
                Mf_N = abs(Mf) * 1e6
                Vf_N = abs(Vf) * 1e3
                Mf_N = max(Mf_N, Vf_N * dv)                                  # a) Mf >= Vf dv
                Nf = -Pf * 1000.0                                            # a) tension positive
                As = sum(bar_area for x in xs if (L - x) <= 0.5 * L + 1e-9)  # b) within 0.5 lw of tension face
                if As <= 0:
                    ex = 0.003
                else:
                    ex = (Mf_N / dv + Vf_N + 0.5 * Nf) / (2.0 * ES * As)
                ex = _clamp(ex, 0.0, 0.003)                                  # d)
                if Pf < 0:
                    # e) (p97), post-audit change 2: stress at the flexural compression face from the
                    # axial tension and the moment, fully grouted section Ae = t lw, S = t lw^2 / 6.
                    face = Pf * 1000.0 / (t * L) + abs(Mf) * 1e6 / (t * L * L / 6.0)
                    face_text = "%.3f MPa" % face
                    if doubling == "cracked":
                        # change 6: cracked section, bar forces in proportion to x (strain zero at the
                        # compression face); no compression zone while the tension acts within e_t.
                        e_t = sum(x * (x - L / 2.0) for x in xs) / sum(xs)
                        face = -1.0 if abs(Mf) * 1e6 <= -Pf * 1000.0 * e_t else 1.0
                        face_text = "cracked section: Mf %s |Pf| e_t = %.2f kN-m, e_t = %.1f mm" % (
                            "<=" if face < 0 else ">", -Pf * e_t / 1000.0, e_t)
                    elif doubling != "gross":
                        raise ValueError("doubling must be 'gross' or 'cracked'")
                    if face < 0:
                        ex = min(2.0 * ex, 0.003)
                        notes.append("11.10.2.6.3 e): compression face cracked (%s), eps_x doubled" % face_text)
                if has_min:
                    ze = 300.0                                               # 11.10.2.6.2 (p96-97)
                else:
                    zs = min(dv, zbar) if zbar_ok else dv
                    ga = 1.4 if coarse_grout else 1.7
                    ze = ga * zs
                beta = 0.40 / (1.0 + 1500.0 * ex) * 1300.0 / (1000.0 + ze)   # 11.10.2.6.1 (p96)
                theta = 29.0 + 7000.0 * ex                                   # 11.10.2.6.4 (p97)
                notes.append("general: eps_x = %.6f (As = %.0f mm2), ze = %.0f, Av>=Av,min: %s"
                             % (ex, As, ze, has_min))
            else:
                raise ValueError("method must be 'simplified' or 'general'")
        else:
            # partially grouted: 11.10.2.5 a) -> 11.10.2.6.1 (new PDF p96; the June 2025 errata corrected
            # the reference, which read "11.10.2.6.2" in the first April 2024 print)
            beta = 0.16 * (2.0 - ratio) + 0.25 * Pd_N / (math.sqrt(fm) * t * dv)    # 11.10.2.6.1 (p96)
            theta = 59.0                                                     # 11.10.2.5 / 11.10.2.6.4
        beta = max(beta, 0.0)
        Vm = PHI_M * beta * math.sqrt(fm) * t * dv * gam                     # 11.10.2.2 (p95)
        cot = 1.0 / math.tan(math.radians(theta))
        arm = min(dv * cot, H)                                               # 11.10.2.3 (p95)
        Vs = PHI_S * Av * fyh * arm / s if has_s else 0.0                    # 11.10.2.3 (p95)
        Vrmax = 0.25 * PHI_M * fm * t * dv * gam                             # 11.10.2.1 (p95)
        notes.append("beta = %.4f, theta1 = %.2f deg" % (beta, theta))
    Vr = min(Vm + Vs, Vrmax)
    return {"Vm": Vm / 1000.0, "Vs": Vs / 1000.0, "Vr_max": Vrmax / 1000.0, "Vr": Vr / 1000.0,
            "notes": notes}


# ---------------------------------------------------------------------------------------------
# Unreinforced walls - diagonal shear
# ---------------------------------------------------------------------------------------------
def _unreinf_section(edition, L, t, unit, mortar, condition, face_shell):
    fmh, fmg = fm_table(edition, mortar, unit)
    c = str(condition).lower()
    if c == "hollow":
        return fmh, 2.0 * face_shell * L, 2.0 * face_shell, _TABLE5_NORMAL["block"][_mortar(mortar)]
    if c == "grouted":
        return fmg, t * L, t, _TABLE5_NORMAL["grouted"][_mortar(mortar)]
    if c == "solid":
        return fmg, t * L, t, _TABLE5_NORMAL["block"][_mortar(mortar)]
    raise ValueError("condition must be 'hollow', 'grouted' or 'solid'")


def unreinforced_shear_vr(edition, L, H, t, unit, mortar, condition, Pd, Mf, Vf, face_shell=36.2,
                          apply_errata=True, squat_increase=True):
    """Unreinforced in-plane diagonal shear.  Returns dict(Vm, Vr_max, Vr [kN], notes).

    S304-14 (with Update No. 1):
      7.10.2.1 (p55 eq.; symbols on replacement p37 = PDF p4): Vr = phi_m (vm bw dv + 0.25 Pd) gamma_g,
               not greater than 0.4 phi_m sqrt(f'm) bw d_w gamma_g  (printed "d_w"; read as dv)
      7.10.2.2 (PDF p4): squat limit 0.4 phi_m sqrt(f'm) bw dv gamma_g [2 - hw/lw], 0.5 <= hw/lw <= 1
      7.10.2.3 (PDF p4): vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm)
    S304-24:
      8.10.2.1 (p63): Vr = phi_m (vm t dv + 0.25 Pd) gamma_g <= 0.4 phi_m sqrt(f'm) t dv gamma_g
      8.10.2.2 (p63): squat limit 0.4 phi_m sqrt(f'm) t dv gamma_g [2 - hw/lw]
      8.10.2.3 (new PDF p63, June 2025 errata): vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm), with
         Mf/(Vf dv) not less than 0.25 nor more than 1 - the same expression as S304-14 7.10.2.3.
         apply_errata=False drops sqrt(f'm), as the first April 2024 print had it (comparison only).
    gamma_g = 1 grouted/solid; Ae/Ag <= 0.5 otherwise.  dv = 0.8 lw.
    """
    _check_edition(edition)
    notes = []
    fm, Ae, b, ft = _unreinf_section(edition, L, t, unit, mortar, condition, face_shell)
    Ag = t * L
    gam = 1.0 if str(condition).lower() in ("grouted", "solid") else min(Ae / Ag, 0.5)
    dv = 0.8 * L
    ratio = _mvd(Mf, Vf, dv)
    if edition == "S304-14":
        vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)                           # 7.10.2.3 (PDF p4)
    else:
        if apply_errata:
            vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)                       # 8.10.2.3 (new PDF p63)
            notes.append("8.10.2.3 (June 2025 errata): vm includes sqrt(f'm)")
        else:
            vm = 0.16 * (2.0 - ratio)                                        # first April 2024 print
            notes.append("8.10.2.3 of the first April 2024 print: no sqrt(f'm) (superseded by the June 2025 errata)")
    Vm = max(0.0, PHI_M * (vm * t * dv + 0.25 * Pd * 1000.0) * gam)         # 7.10.2.1 / 8.10.2.1
    Vrmax = 0.4 * PHI_M * math.sqrt(fm) * t * dv * gam                       # 7.10.2.1 / 8.10.2.1
    if H / L < 1.0 and squat_increase:                                      # 7.10.2.2 / 8.10.2.2
        r = _clamp(H / L, 0.5, 1.0)
        Vrmax *= (2.0 - r)
        notes.append("squat upper limit raised (shear input must be distributed along the wall)")
    notes.append("vm = %.4f MPa, Mf/(Vf dv) = %.3f, gamma_g = %.3f, f'm = %.2f" % (vm, ratio, gam, fm))
    return {"Vm": Vm / 1000.0, "Vr_max": Vrmax / 1000.0, "Vr": min(Vm, Vrmax) / 1000.0, "notes": notes}


# ---------------------------------------------------------------------------------------------
# Sliding shear
# ---------------------------------------------------------------------------------------------
def sliding_vr(edition, L, t, unit, mortar, grout, Pd, Pf, mu, developed_bar_area_total, fy, plane="base",
               uncracked_fraction=0.0, reinforced=True, face_shell=36.2, n_bars=None, end_dist=None,
               cell_width=200.0):
    """Factored in-plane sliding shear resistance, kN.

    C = Pd + factored tensile yield force of vertical bars/dowels developed on both sides of the plane
        = Pd + phi_s * As * fy   (S304-14 7.10.5.1 PDF p5 and 10.10.5.1 p81-82; S304-24 8.10.5 p64,
          symbol C p34, 11.10.5.1 p98).
    S304-14 (phi_m applied to friction):
      reinforced: 10.10.5.1 (p81): Vr = phi_m mu C
      unreinforced 7.10.5.1 (PDF p5, replacement p38): course: Vr = 0.16 phi_m sqrt(f'm) Auc + phi_m mu Pd
               (printed "P1", read as Pd); base: Vr = phi_m mu C
    S304-24 (NO phi_m on the friction term, as printed in 8.10.4, 8.10.5, 11.10.4, 11.10.5.1, 17.11.10):
      reinforced: 11.10.5.1 (p98): Vr = mu C
      unreinforced 8.10.5 (p64): course: Vr = 0.16 phi_m sqrt(f'm) Auc + mu Pd ; base: Vr = mu C
    10.10.5 / 11.10.5 Note 1: where reinforcement is not counted, 7.10.5 / 8.10.5 may be used.  For a
      'course' plane with reinforced=True the greater of the two permitted values is returned.
    Auc = uncracked_fraction * Ae.  Pf is not used by the standard (C uses Pd).
    """
    _check_edition(edition)
    fy = _fy_bar(fy)
    g = str(grout).lower()
    if g == "partial" and n_bars and end_dist is not None:
        xs = _bar_positions(L, n_bars, end_dist)
        strips = _strips(edition, L, t, unit, mortar, "partial", xs, face_shell, cell_width, "discrete")
        Ae, FA = _section_props(strips)
        fm = FA / Ae
    elif g in ("full", "grouted", "solid"):
        fm = fm_table(edition, mortar, unit)[1]
        Ae = t * L
    else:
        # hollow, or partial without a bar layout: face shells only, hollow f'm
        # (grout may be ignored - Table 4 Note 2, S304-14 p131 / S304-24 p149)
        fm = fm_table(edition, mortar, unit)[0]
        Ae = 2.0 * face_shell * L
    Pd_N = Pd * 1000.0
    T = PHI_S * developed_bar_area_total * fy
    C = Pd_N + T
    phi_f = PHI_M if edition == "S304-14" else 1.0
    friction_C = phi_f * mu * C                       # 10.10.5.1 / 11.10.5.1 ; base of 7.10.5.1 / 8.10.5
    Auc = _clamp(uncracked_fraction, 0.0, 1.0) * Ae
    course_unreinf = 0.16 * PHI_M * math.sqrt(fm) * Auc + phi_f * mu * Pd_N   # 7.10.5.1 / 8.10.5 course
    if plane == "base":
        Vr = friction_C
    elif plane == "course":
        Vr = max(friction_C, course_unreinf) if reinforced else course_unreinf
    else:
        raise ValueError("plane must be 'base' or 'course'")
    return Vr / 1000.0


# ---------------------------------------------------------------------------------------------
# Unreinforced walls - axial + in-plane bending
# ---------------------------------------------------------------------------------------------
def unreinforced_mr(edition, L, t, unit, mortar, condition, Pf, face_shell=36.2, ft_override=None,
                    _details=False):
    """In-plane factored moment resistance of an unreinforced wall at Pf (kN), kN*m.

    S304-14 7.2.1-7.2.4 (p49-50); S304-24 8.2.1-8.2.4 (p57):
      uncracked (7.2.3/7.2.4, 8.2.3/8.2.4): linear elastic; tension <= phi_m ft, compression <= 0.6 phi_m f'm
         M_unc = min((phi_m ft + Pf/Ae) Se, (0.6 phi_m f'm - Pf/Ae) Se)
      cracked (7.2.1/7.2.2, 8.2.1/8.2.2): rectangular stress block (10.2.6 / 11.2.6), valid only for
         e = M/Pf < e_limit = 0.33 lw (rectangular), so M_crk <= Pf * 0.33 lw (Note 2 of 7.2.1/8.2.1).
      Mr = max(M_unc, M_crk).  ft from Table 5, normal to bed joints (S304-14 p132; S304-24 p150).
      Pf > Pr(max) = 0.80(0.85 phi_m f'm Ae) (7.4 p50 / 8.4 p58) -> None.
      Pf < 0 -> None (axial tensile strength = 0: S304-14 5.2.3 p47; S304-24 6.2.3 p54).
    """
    _check_edition(edition)
    fm, Ae, b, ft = _unreinf_section(edition, L, t, unit, mortar, condition, face_shell)
    if ft_override is not None:
        ft = ft_override
    Se = b * L * L / 6.0
    P = Pf * 1000.0
    Prmax = 0.80 * 0.85 * PHI_M * fm * Ae
    if P > Prmax + 1e-6 or P < 0:
        return None
    M_t = (PHI_M * ft + P / Ae) * Se
    M_c = (0.6 * PHI_M * fm - P / Ae) * Se
    M_unc = max(0.0, min(M_t, M_c))
    a = P / (0.85 * PHI_M * CHI * fm * b)
    M_crk_raw = P * (L / 2.0 - a / 2.0) if a <= L else 0.0
    e_lim = 0.33 * L
    M_crk = max(0.0, min(M_crk_raw, P * e_lim))
    Mr = max(M_unc, M_crk)
    if _details:
        return {"M_unc_tension": M_t / 1e6, "M_unc_compression": M_c / 1e6, "M_unc": M_unc / 1e6,
                "M_crk_raw": M_crk_raw / 1e6, "M_crk_capped": M_crk / 1e6, "Mr": Mr / 1e6,
                "Ae": Ae, "Se": Se, "a": a}
    return Mr / 1e6


# ---------------------------------------------------------------------------------------------
# Self-test against textbook (S304-14 based) Examples 7.1, 7.2, 7.4, 7.10, 7.11
# ---------------------------------------------------------------------------------------------
def _self_test():
    rows = []

    def chk(name, got, ref, tol=0.005):
        if got is None:
            rows.append((name, None, ref, "None"))
            return
        err = (got - ref) / ref if ref else got
        rows.append((name, round(got, 2), ref, "%+.2f%%" % (100 * err)))

    E = "S304-14"
    # Example 7.1: 5000 x 5000, 20 cm (190) H/15 S, fully grouted, 5-15M (200 mm2) at 1200, end 100, fy 400
    kw = dict(edition=E, L=5000, t=190, unit=15, mortar="S", bar_area=200, n_bars=5, end_dist=100, fy=400)
    chk("7.1(a) Mr Pf=0", reinforced_mr(H=5000, Pf=0, **kw), 792.3)
    chk("7.1(b) Mr Pf=200", reinforced_mr(H=5000, Pf=200, **kw), 1186.6)
    chk("7.1(c) Mr Pf=1141.843", reinforced_mr(H=5000, Pf=1141.843, **kw), 2325.4)
    chk("7.1(d) squat H=3000 Pf=1141.843", reinforced_mr(H=3000, Pf=1141.843, **kw), 2021.1)
    chk("Pr,max full (Fig 7.7 plateau ~2900)", reinforced_pr_max(E, 5000, 190, 15, "S", 200, 5, 100), 2907.0)
    # Example 7.2: partially grouted, face shell 36.2
    chk("7.2(a) discrete Pf=200", reinforced_mr(H=5000, Pf=200, grout="partial", partial_method="discrete",
                                                **kw), 1102.4)
    chk("7.2(b) smeared Pf=200", reinforced_mr(H=5000, Pf=200, grout="partial", partial_method="smeared",
                                               **kw), 1073.4)
    chk("Pr,max partial (Fig 7.9 plateau ~1760)",
        reinforced_pr_max(E, 5000, 190, 15, "S", 200, 5, 100, grout="partial"), 1763.0)
    # Example 7.4(a): fully grouted shear; Pd = 0.9(150+103); Vf=200 at top of 5 m cantilever
    r = shear_vr(E, 5000, 5000, 190, 15, "S", "full", Pd=0.9 * 253, Pf=0, Mf=1000, Vf=200, Av=0, s=0,
                 fyh=400, bar_area=200, n_bars=5, end_dist=100, fy=400)
    chk("7.4(a) Vm", r["Vm"], 234.8)
    chk("7.4(a) Vr,max", r["Vr_max"], 499.5)
    chk("7.4(a) sliding base", sliding_vr(E, 5000, 190, 15, "S", "full", 0.9 * 253, 0, 1.0, 5 * 200, 400,
                                          "base"), 340.6)
    chk("7.4(a) sliding top mu=0.7 no bars", sliding_vr(E, 5000, 190, 15, "S", "full", 0.9 * 150, 0, 0.7, 0,
                                                       400, "base"), 56.7)
    chk("7.4(a) sliding top mu=1 bars", sliding_vr(E, 5000, 190, 15, "S", "full", 0.9 * 150, 0, 1.0, 1000,
                                                  400, "base"), 285.0)
    # Example 7.4(b): partially grouted; Pd = 0.9(150+64.4); wire Av=21.0 every 200
    r = shear_vr(E, 5000, 5000, 190, 15, "S", "partial", Pd=0.9 * 214.4, Pf=0, Mf=1000, Vf=200, Av=0, s=0,
                 fyh=400, bar_area=200, n_bars=5, end_dist=100, fy=400)
    chk("7.4(b) Vm (textbook f'm 9.0 rounded)", r["Vm"], 123.9)
    chk("7.4(b) Vr,max", r["Vr_max"], 273.6)
    r = shear_vr(E, 5000, 5000, 190, 15, "S", "partial", Pd=0.9 * 214.4, Pf=0, Mf=1000, Vf=200, Av=21.0,
                 s=200, fyh=400, bar_area=200, n_bars=5, end_dist=100, fy=400)
    chk("7.4(b) Vr with std wire @200", r["Vr"], 209.6)
    # Example 7.10: 6000 x 3000 hollow, H/15, S (f'm 10), tf 36.2
    d = unreinforced_mr(E, 6000, 190, 15, "S", "hollow", 104.256, _details=True)
    chk("7.10(a) M_unc tension-ctrl at Pr=104.3", d["M_unc"], 208.6)
    d = unreinforced_mr(E, 6000, 190, 15, "S", "hollow", 738.48, _details=True)
    chk("7.10(b) cracked M at Pr=738.5 (raw, textbook e=L/3)", d["M_crk_raw"], 1477.0)
    chk("7.10(b) cracked M capped at 0.33 lw (as written)", d["M_crk_capped"], 1477.0)
    d = unreinforced_mr(E, 1200, 190, 15, "S", "hollow", 31.5, _details=True)
    chk("7.10(c) pier1 M_unc", d["M_unc"], 10.4)
    chk("7.10(c) pier1 Mr (textbook 0.4*31.5)", d["Mr"], 12.6)
    d = unreinforced_mr(E, 3000, 190, 15, "S", "hollow", 58.5, _details=True)
    chk("7.10(c) pier2 M_unc tension", d["M_unc"], 55.3)
    chk("7.10(c) pier2 Mr (textbook 1.0*58.5)", d["Mr"], 58.5)
    # Example 7.11 (textbook uses sqrt(8): f'm = 8 = Type N hollow, inconsistent with 7.10's S/10 MPa)
    r = unreinforced_shear_vr(E, 1200, 3000, 190, 15, "N", "hollow", Pd=17.0, Mf=5.7, Vf=1.9)
    chk("7.11 pier1 diagonal (N mortar to match sqrt 8)", r["Vr"], 19.7)
    r = unreinforced_shear_vr(E, 3000, 3000, 190, 15, "N", "hollow", Pd=31.6, Mf=58.4, Vf=19.5)
    chk("7.11 pier2 diagonal", r["Vr"], 48.6)
    chk("7.11 pier1 sliding base mu=0.7", sliding_vr(E, 1200, 190, 15, "N", "hollow", 17.0, 0, 0.7, 0, 400,
                                                     "base", reinforced=False), 7.14)
    chk("7.11 pier2 sliding base mu=0.7", sliding_vr(E, 3000, 190, 15, "N", "hollow", 31.6, 0, 0.7, 0, 400,
                                                     "base", reinforced=False), 13.3)
    chk("7.11 pier2 sliding course Auc=0.5", sliding_vr(E, 3000, 190, 15, "N", "hollow", 31.6, 0, 1.0, 0, 400,
                                                        "course", 0.5, reinforced=False), 48.4)
    return rows


if __name__ == "__main__":
    for row in _self_test():
        print("%-55s got %-10s textbook %-8s %s" % row)
