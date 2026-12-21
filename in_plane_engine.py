"""CSA S304 in-plane masonry wall design engine.

The engine is independent of Streamlit.  It covers rectangular, solid wall
segments without openings for the three public routes in the UI:

* unreinforced concrete block masonry (hollow, fully grouted, full solid or
  semi-solid units);
* fully grouted reinforced concrete masonry; and
* partially grouted reinforced concrete masonry.

Lengths are millimetres, stresses are MPa, forces are kN, and moments are
kN-m unless a field says otherwise.  Compression is positive.  The tool is a
validated draft, not a substitute for project-specific engineering review.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Callable, Literal


Edition = Literal["S304-14", "S304:24"]
WallType = Literal[
    "Unreinforced masonry",
    "Fully grouted reinforced masonry",
    "Partially grouted reinforced masonry",
]
CheckLevel = Literal["pass", "warning", "blocked"]
# Why a blocked numeric check is unresolved: "" = the requirement is not met
# (a failure); "incomplete" = a declaration the check needs is missing (no
# review evidence can resolve it); "unsupported" = the engine does not
# implement the requirement for the declared conditions (a coverage gap).
Unresolved = Literal["", "unsupported", "incomplete"]

PHI_M = 0.60
PHI_S = 0.85
E_S = 200_000.0
EPS_MU = 0.003
ECCENTRICITY_LIMIT = 0.33

# Pd is based on 0.9 times the dead load (S304-14 2.3 and 10.10.2.1; S304:24
# Clause 3). NBC 2025 4.1.3.2.(5) takes 1.0D in load case 5 for member
# resistances; this engine keeps 0.9 in every combination (register I-1,
# F-062). Flipping the constant changes only load-case-5 values.
PD_DEAD_LOAD_FACTOR = 0.9
# A bar exactly at mid-length belongs to the tension half in the S304:24
# eps_x area ("within 0.5 lw"), with a tolerance of 1e-6 lw (register I-6).
TENSION_HALF_BOUNDARY_BAR = "include"
# Reference face-shell thicknesses (mm) by nominal unit thickness. Source: the
# comparison workbook via masonry_oop.masonry_tables; CSA A165.1 was not
# supplied, so the values are unverified (register I-14). A result that uses
# one of them carries an INCOMPLETE ip.unit_face_shell_declared item.
UNIT_FACE_SHELL_REFERENCE = {
    "mortar_bedded": {140.0: 26.0, 190.0: 36.2, 240.0: 38.6, 290.0: 41.4},
    "minimum": {140.0: 25.0, 190.0: 30.0, 240.0: 35.0, 290.0: 35.0},
}
WALL_ROLES = ("loadbearing_shear_wall", "non_loadbearing_shear_wall", "infill_shear_wall")
# End anchorage of bond-beam shear bars at the wall ends (F-080, ERV-1, G5
# review). Mechanical anchorage developing fy (12.4.11.2(b) / 13.4.11.2 b)) and,
# for 10M and 15M bars, a standard (stirrup) hook of 90 degrees or more around
# the end vertical bar (12.4.11.2(a) / 13.4.11.2 a); S304-14 PDF p103, S304:24
# PDF p120) anchor the bars with no development length: 12.4.5.1 / 13.4.5.1
# apply "except as provided in" 12.4.11 / 13.4.11, and 12.4.7.1 / 13.4.7.1 take
# the device as tested. A hook on a 20M or 25M bar:
# - S304-14 (register I-17, a reading): 10.10.2.1 (PDF p80) does not call up
#   12.4.11 and the textbook (7.4.2, printed p449) reads 12.4.11.2 as the beam
#   rule, so the hook is accepted at a wall end (ERV-1); without the 12.4.11
#   exception it is a hooked bar in tension, developed by ldh (12.4.1.1,
#   12.4.5.1-12.4.5.3, PDF p98 / p100-101) between the critical section and the
#   outside of the hook (available_horizontal_development);
# - S304:24: 11.10.2.1 (PDF p95) credits Vs only for steel anchored in
#   accordance with Clause 13.4 (17.7.5 / 17.8.5.4 / 17.9.5.4 add hooks for SFRS
#   walls of those classes, which this engine does not design), so 13.4.11.2
#   governs and the hooked bar is not anchored (Vs = 0).
# These are rules for Vs. The seismic minimum horizontal steel counts a hooked
# 20M / 25M bar with ldh in both editions (register I-22), and the head-joint
# force Ch of a stack-pattern wall needs no end anchorage (register I-17).
# Running-bond bars so anchored need no straight ld (it is information there);
# stack-pattern head-joint steel and unreinforced walls keep ld.
BOND_BEAM_ANCHORAGES = ("standard_hook", "mechanical")
HOOK_ANCHORED_BAR_SIZES = ("10M", "15M")
# Table route of S304-14 12.4.2.4 / S304:24 13.4.2.4 (Table 10): coefficient for
# walls whose bars being developed have a clear spacing of at least 2 db; 0.6
# for other cases. Preconditions: clear cover >= db, clear spacing >= 1.4 db.
# Read on the page (G6, P2): S304-14 table in 12.4.2.4, PDF p99 (0.45 / 0.6);
# S304:24 Table 10, PDF p153, printed p147 (0.4 / 0.6).
TABLE_LD_COEFFICIENT = {"S304-14": 0.45, "S304:24": 0.4}
TABLE_LD_OTHER_CASES = 0.6
# f'gr for wire in Type S mortar (S304-14 12.4.1.3; S304:24 13.4.1.3); Type N
# mortar needs a declared joint_reinforcement_fgr.
JOINT_WIRE_MORTAR_FGR = 10.0
# Yield strength of reinforcing wire (G6, A9, ER-2, ND-M2): "as specified in CSA
# G30.3", whose minimum yield strength is 485 MPa (Note to S304-14 5.5, PDF p47;
# S304:24 6.5, PDF p54). A larger design value is a failed check; a smaller one
# is conservative and accepted. Bond-beam bars are limited to 400 MPa (_validate).
WIRE_FY_G30_3 = 485.0
# Clause 16 / 17 provisions the engine does not evaluate for a reinforced SFRS
# wall (register I-22; none of them applies to an unreinforced SFRS wall, G9
# review). G9 (A1, ER-8) checks the hazard-driven ones for every wall:
# minimum seismic reinforcement 16.4.5.1 / 17.4.5.1, seismic spacings
# 16.4.5.3-16.4.5.4 / 17.4.5.3-17.4.5.4 and the conventional-construction
# spacing 16.5.2 / 17.5.2 (_seismic_checks); running bond 16.1.2 / 17.1.2 is
# its own review item.
SEISMIC_PROVISIONS = {
    "S304-14": ("grade of reinforcement 16.4.1 (400 maximum; weldable for Rd = 3.0); conventional construction "
                "16.5.3 (axial limit) and 16.5.4 (capacity-design shear); moderately ductile and ductile walls "
                "16.6-16.9 (hinge ties 16.6.5); increased strain 16.10; boundary elements 16.11"),
    "S304:24": ("grade of reinforcement 17.4.1 (400 maximum; weldable for Rd = 3.0); conventional construction "
                "17.5.3 (c/d limit) and 17.5.4 (capacity-design shear); moderately ductile and ductile walls "
                "17.6-17.9 (hinge ties 17.6.5); increased strain 17.10; boundary elements 17.11; elastic "
                "performance 17.3.5"),
}
# Seismic Category of S304:24 (NBC 2025 Table 4.1.8.5.-B), entered for every
# wall (G9, A1); S304-14 takes IEFaSa(0.2) instead.
SEISMIC_CATEGORIES = ("SC1", "SC2", "SC3", "SC4")


def _register(question: str, reading: str, cls: str, blocking: str, findings: str) -> dict[str, str]:
    return {"question": question, "reading": reading, "class": cls, "blocking": blocking, "findings": findings}


# Interpretation register entries owned by the in-plane engine. Classes: C
# confirmed defect, P provisional interpretation, S conservative policy, M
# model choice, G capability gap; "policy" and "declaration" mark tool rules.
# The ids are shared with the masonry_check provenance and the check details.
INTERPRETATIONS = {
    "I-1": _register("Dead-load factor in Pd for NBC load case 5: 0.9 (S304 Pd definition) or 1.0 (NBC 4.1.3.2.(5))?",
                     "0.9 in every combination; constant PD_DEAD_LOAD_FACTOR", "P",
                     "none; printed in every Pd trace", "F-062, F-002, F-003"),
    "I-2": _register("Pd without a declared case composition",
                     "not computed; the Pd-dependent checks are INCOMPLETE", "policy",
                     "diagonal shear (Pd routes) and sliding INCOMPLETE until D_cnt and the signed lateral axial load, or a sourced signed Pd, are declared; "
                     "a Pd above the case Pf is inconsistent: ip.case_pd_above_pf INCOMPLETE (G10, UI M-4; PR #1 reported it as information); "
                     "the checks then use min(Pd, Pf) (G11, I-3); the direct-row D_cnt has no default (G11, loads M-2)",
                     "F-005, F-003, R05, UI M-4, L-2, ND-2, loads M-2"),
    "I-3": _register("Sliding clamp basis",
                     "C = max(0, min(Pd_case, Pf) + phi_s As,dev fy kdev); bed-joint friction max(0, min(Pd_case, Pf)); "
                     "S304-14 7.10.5.1 P1 read as Pd. Pd is the compression on the section from 0.9 x dead load "
                     "(S304-14 2.3 / 10.10.2.1; S304:24 Clause 3), so it never exceeds the case Pf; the same min(Pd, Pf) "
                     "enters the 0.25 Pd term of Vm and the S304:24 partially grouted beta (G11, L-2, ND-2; PR #1 used "
                     "Pd_case and never Pf). Pd_case subtracts the factored uplift of every load (N_lat and N_up, ND-M1)",
                     "C + P", "none", "F-003, F-192, L-2, ND-2, ND-M1"),
    "I-4": _register("S304:24 shear-friction resistances without phi_m as printed (April 2024, incl. June 2025 "
                     "errata)",
                     "printed form, read again on the current print (G14, ER-12, UI-5, ND-M6): 8.10.4 Vr = mu Ch and "
                     "8.10.5 mu Pd / mu C (PDF p64, printed p58), 11.10.4 Vr = mu Ch and 11.10.5.1 Vr = mu C (PDF "
                     "p98, printed p92), none with phi_m and none with a change mark; PR #1 cited printed page 91 "
                     "of the first print", "P",
                     "none; the detail names the printed basis", "F-056, ER-12, UI-5, ND-M6"),
    "I-5": _register("S304:24 8.10.2.3 vm: the first April 2024 print omits sqrt(f'm)",
                     "errata applied: the current print (April 2024, incl. June 2025 errata; PDF p63, printed p57, "
                     "change mark) gives vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), the only S304:24 route; "
                     "the apply_proposed_8_10_2_3_correction option is removed", "C",
                     "none; the shear method, the diagonal-shear detail and the vm trace row name the clause",
                     "F-059, ER-4, UI-1, ND-3"),
    "I-6": _register("Bar exactly at mid-length in the eps_x area",
                     "include, tolerance 1e-6 lw (TENSION_HALF_BOUNDARY_BAR)", "P",
                     "none; one convention for every geometry", "F-057, R07"),
    "I-7": _register("eps_x doubling under net tension (S304:24 11.10.2.6.3 e), PDF p97; general method for any "
                     "net tension, 11.10.2.4, PDF p96)",
                     "only when Mf <= |Pf| e_t (compression face cracked), on the cracked section with no masonry "
                     "tension: e_t = sum x (x - lw/2) / sum x over the bars, x from the compression face; the "
                     "clause gives the condition but no formula; the audit build read the gross section "
                     "(Pf/Ae + Mf/S < 0); the port keeps this reading (map B4, G5) and the clean-room comparison "
                     "names it as exception X7 (G13)", "P",
                     "none; the 'eps_x doubled' trace row states the test", "F-065, B4"),
    "I-8": _register("S304-14 dv for walls without distributed flexural reinforcement",
                     "declared flexural_reinforcement_distributed; true -> 0.8 lw (10.10.2.1, PDF p80); false -> "
                     "max(0.9 d, 0.72 lw) (2.3 dv, PDF p30), d to the centroid of the bars in the tension half "
                     "(the far bar of a two-bar wall); undeclared: 3 or more evenly spaced bars read as distributed, "
                     "two bars as not distributed; G5 (ER-5, ND-5) replaced min(0.8 lw, d), which is in neither "
                     "clause", "P",
                     "INCOMPLETE for an undeclared two-bar S304-14 wall while max(0.9 d, 0.72 lw) < 0.8 lw",
                     "F-101, ER-5, ND-5"),
    "I-9": _register("Partially grouted flexure model",
                     "discrete segments (Table 4 Note 3 second option); the smeared value is reported beside it",
                     "P", "none", "F-071"),
    "I-10": _register("Squat-wall deep-section model (10.2.8 / 11.2.8)",
                      "plane-section bar forces, every bar in tension acting at d (textbook Example 7.1(d)); "
                      "S304-14 d = min(0.67 lw, 0.7 hw) (10.2.8, PDF p74); S304:24 dew = least of 0.67 lw, 0.7 hw "
                      "and the area centroid of the bars in tension (11.2.8, PDF p88; dew, 3.2, PDF p35), which "
                      "replaces the force-weighted centroid of F-068 (ND-1)",
                      "P", "P-M UNSUPPORTED when the reduced-arm moment is negative; a = beta1 c >= d is noted, "
                      "not blocked, since neither clause limits the compression block (ND-4)",
                      "F-055, F-058, F-068, ND-1, ND-4"),
    "I-12": _register("dcs reading",
                      "S304:24 outside masonry surface (t/2 for a centred bar, the wall end for vertical bars, 2s/3); "
                      "S304-14 'closest masonry surface' = min(least clear cell / 2, t/2, end_bar_distance); "
                      "clear cover to that same physical surface, with the separate 2s/3 limit on dcs; "
                      "the 12.4.2.4 / 13.4.2.4 table route offered; 12.4.2.3 with sqrt(f'gr); "
                      "unreinforced-wall base dowels (G4, B3): one per grouted cell, end distance and 2s/3 not "
                      "limiting, equation route only (dowel spacing not entered); G6: the epoxy k2 cover is taken "
                      "to the same surface as dcs for vertical and bond-beam bars (A7, ER-3); two or more bars in a "
                      "bond beam form a centred group, the outer bar (n - 1) pitch / 2 nearer the surface (ERV-2); "
                      "joint wire on the face shells, dcs = min(tf/2, 2(t - tf)/3) with the table route (A10, P2)",
                      "P", "none", "F-038, F-053, F-141, A7, A10, ERV-2"),
    "I-13": _register("Bars developed over less than ld",
                      "proportional kdev in Mr, Tr and the S304:24 dowel force; S304-14 dowels all-or-nothing; "
                      "the same rule for unreinforced-wall base dowels (G4, B3)",
                      "P", "none", "F-047"),
    "I-14": _register("Face-shell thickness per edition (CSA A165.1 not supplied)",
                      "declared values; reference table UNIT_FACE_SHELL_REFERENCE unverified", "declaration",
                      "ip.unit_face_shell_declared INCOMPLETE whenever a reference value was used",
                      "F-030, F-061, F-052"),
    "I-15": _register("Undeclared grout type under 'lower of'",
                      "candidate ga 1.4 bounded by the simplified route; forced general route INCOMPLETE", "policy",
                      "as stated; the General method raises", "F-034"),
    "I-16": _register("k1 for bond-beam bars",
                      "declared horizontal_top_bar: True 1.3, False 1.0; not declared (None) uses 1.3 and the text "
                      "says 'not declared' (G6, UI-6)", "declaration",
                      "k1 text printed only for bond beams", "F-037, UI-6"),
    "I-17": _register("Horizontal steel beyond the spacing limit; spacing items where no shear steel is needed; "
                      "end anchorage of horizontal shear steel",
                      "not credited; items not applicable when Vf <= Vr(Av = 0); reinforced walls only: "
                      "unreinforced walls get no 10.15 / 11.15 item (G4, B2: formerly applied by analogy), "
                      "running-bond steel is information (7.1.1 / 8.1.1 Note) and stack-pattern steel is "
                      "checked against 7.10.4 / 8.10.4; stack pattern, both wall types: the head-joint force Ch "
                      "(S304-14 7.10.4 / 10.10.4, PDF p56-57 / p81; S304:24 8.10.4 / 11.10.4, PDF p64 / p98, Ch in "
                      "3.2, PDF p34) needs continuous steel that develops fy on both sides of the joint (straight "
                      "ld), not the end anchorage below, which is a condition of Vs only and an item only where Vf "
                      "exceeds Vr without horizontal steel (final review, F2 / F4; it was a condition of Ch too); "
                      "end anchorage of bond-beam bars for Vs (G5, ERV-1, reverses "
                      "the F-080 hook-size limit for S304-14 only; G5 review): mechanical anchorage, or a standard "
                      "hook of 90 degrees or more on 10M / 15M bars, needs no development length (12.4.11.2 / "
                      "13.4.11.2, S304-14 PDF p103, S304:24 PDF p120; 12.4.5.1 / 13.4.5.1 'except as provided in' "
                      "12.4.11 / 13.4.11); S304-14 reading: a hook on a 20M / 25M bar is accepted (10.10.2.1 does "
                      "not call up 12.4.11; textbook 7.4.2) with ldh of 12.4.5 from the critical section to the "
                      "outside of the hook (12.4.1.1); S304:24: 11.10.2.1 (PDF p95) names Clause 13.4, so a hook "
                      "does not anchor a 20M / 25M bar and Vs = 0 (the 17.7.5 / 17.8.5.4 / 17.9.5.4 hooks belong "
                      "to SFRS walls of those classes, not designed here); the seismic minimum counts that bar "
                      "with ldh of 13.4.5 (I-22); 12.4.5.4 / 13.4.5.4 (confinement of a hook with both covers under "
                      "60 mm) is stated in the items, the covers are not entered; no straight ld in addition in running "
                      "bond; joint wire needs no end anchorage (10.15.3 / 11.15.3; ERV-1 also dropped its "
                      "anchorage tick); joint wire (G6, A10, ER-2, reverses PR #1's "
                      "reliance on the continuity tick for the lap): credited only with an entered Class B lap "
                      "max(300, 1.3 ld), smooth wire ld doubled (12.4.2.2 / 13.4.2.2), wire fy <= 485 MPa (5.5 / 6.5)",
                      "C + P", "none", "F-046, F-066, F-080, B1, ERV-1, A9, A10, G5 review, F2, F4"),
    "I-18": _register("Minimum vertical steel for s <= 4t",
                      "total As >= 0.00125 t lw, as printed (S304-14 10.15.1.1, PDF p84; S304:24 11.15.1.1, "
                      "PDF p101); the end-bar tributary rule 0.00125 t min(e + s/2, 4t) is removed (G5, ND-6: "
                      "not in either clause)", "C",
                      "none", "F-075, ND-6"),
    "I-19": _register("Column definition h > 5(t+10) and lw < 3(t+10)",
                      "partially grouted, hollow or ungrouted semi-solid elements blocked (7.1.2 / 8.1.2); h is the "
                      "unsupported height; a fully grouted or full solid element is checked as a solid wall element "
                      "(10.15.4.3 / 11.15.4.3; G9, A2: audit tests ported, PR #1's check kept)", "C",
                      "ip.column_dimension_limits BLOCKED", "F-089, R08, A2"),
    "I-20": _register("Vertical bars terminated within the wall height",
                      "G7 (A5, ER-9; reverses PR #1's UNSUPPORTED result): the 10.15.1.1 / 11.15.1.1 minimum "
                      "continuous over the height (loadbearing) or between lateral supports (non-loadbearing), "
                      "confirmed by the designer (S304-14 10.15.1.2 and Note, PDF p84; S304:24 11.15.1.2 and Note, "
                      "PDF p101); extension max(d, 12 db) (12.4.8.3 / 13.4.8.3), continuing-bar embedment "
                      "ld + max(d, 12 db) (12.4.8.4 / 13.4.8.4) and the tension-zone cut-off a) Vf <= 2/3 Vr or "
                      "b) excess horizontal steel >= bw s/(3 fy) / t s/(3 fy) with s <= d/(8 beta_b) (12.4.8.5 / "
                      "13.4.8.5; S304-14 PDF p102, S304:24 PDF p118) checked numerically; d in 12.4.8.3 / "
                      "12.4.8.4 = depth of the extreme tension bar (textbook 7.4.1, the larger d); d in 12.4.8.5 b) "
                      "/ 13.4.8.5 b) = the d each edition defines: S304-14 2.3 (PDF p29) to the centroid of the "
                      "tension reinforcement, the tension-half centroid used for dv (I-6; G7 review); S304:24 3.2 "
                      "(PDF p34) to the centroid of the extreme layer of tension reinforcement, the end bar (final "
                      "review, F6 / F10; the G7 review used the S304-14 d in both editions, so S304:24 blocked "
                      "spacings it allows); continuing bars taken as the checked size and fy; the cut-off is "
                      "taken in a tension zone with the case Vf and this section's Vr (OP8: a cut-off section with "
                      "much less Pd is checked as its own case); the credited horizontal steel is the stirrup "
                      "steel, uniform over the height; the extension and the embedment have no default (G7 review)",
                      "C + P",
                      "ip.minimum_vertical_reinforcement_continuity BLOCKED until confirmed (review); "
                      "ip.vertical_bar_continuity_or_termination_extension and ip.continuing_bar_embedment "
                      "INCOMPLETE until entered; ip.bar_cutoff_in_tension_zone INCOMPLETE without Vr (case Pd)",
                      "F-033, R04, A5, OP8, ER-9, G7 review, F6, F10"),
    "I-21": _register("A371 clearance limits (not supplied)",
                      "none; G9 (ER-13, UI M-3): the designer confirms the A371 clearance and placement "
                      "requirements (a371_confirmed); the engine checks only the S304 bar-fit rules; asked for "
                      "every wall with reinforcement in the masonry (S304-14 12.1.6, PDF p97; S304:24 13.1.6, PDF "
                      "p114): vertical bars, horizontal steel or the base dowels of an unreinforced wall (final "
                      "review, F8: the dowels were left out)", "declaration",
                      "ip.a371_clearance_and_placement BLOCKED until confirmed (review); no numeric check",
                      "F-099, ER-13, UI M-3, F8"),
    "I-22": _register("Seismic provisions (Clause 16 / 17) and NBC 4.1.8 applicability",
                      "G9 (A1, R1, R2, OP7, ER-1, ER-8, L-3, M-1, UI M-2; reverses PR #1's SFRS / earthquake-factor "
                      "gate in part): the site hazard is entered for every wall (S304-14 IEFaSa(0.2), S304:24 "
                      "Seismic Category) and drives the URM limit (4.5.1 / 16.2.1, PDF p39 / p115; 5.5.1 / 17.2.1, "
                      "PDF p45 / p132) and, for every reinforced shear wall whether or not it is part of the SFRS, "
                      "the 16.4.5.1 / 17.4.5.1 minimum ratios with the horizontal steel counted when continuous and "
                      "developed (no shear anchorage needed, R1; a hooked 20M / 25M bond-beam bar with ldh of 12.4.5 / "
                      "13.4.5, S304-14 PDF p100-101, S304:24 PDF p117, in both editions, final review F5: S304:24 "
                      "asked for the straight ld), the 16.4.5.3-16.4.5.4 / 17.4.5.3-17.4.5.4 spacings "
                      "and the continuity of the vertical seismic steel (S304-14 PDF p117; S304:24 PDF p135-136; "
                      "cut-off bars confirmed, R2); a conventional-construction SFRS wall (Rd = 1.5) gets the "
                      "16.5.2 / 17.5.2 spacing at any hazard (PDF p118 / p136) and a review item for 16.5.3-16.5.4 / "
                      "17.5.3-17.5.4; other reinforced SFRS walls (moderately ductile, ductile, other) are not "
                      "implemented; an unreinforced SFRS wall (NBC Table 4.1.8.9, Rd = 1.0) needs only 16.1.2 / "
                      "17.1.2 and 16.2 / 17.2, all checked, since 16.3-16.11 / 17.3-17.11 are the provisions for "
                      "reinforced masonry (S304-14 PDF p115; S304:24 PDF p133; G9 review: it was UNSUPPORTED); a "
                      "case's earthquake factor no longer drives a check; the 4.1.8.1 exemption (API only, "
                      "verified eligibility) replaces the Clause 16 / 17 items", "G + C",
                      "ip.seismic_basis_declared INCOMPLETE until the hazard is entered; seismic minimum steel, "
                      "spacing and URM limit BLOCKED when not met; ip.seismic_provisions_not_evaluated UNSUPPORTED for "
                      "a reinforced SFRS wall other than conventional construction (INCOMPLETE while the SFRS "
                      "declaration is missing)",
                      "F-007, F-048, F-049, F-014, A1, R1, R2, ER-1, ER-8, L-3, M-1, G9 review, F5"),
    "I-30": _register("Infill shear walls", "not evaluated", "G",
                      "ip.infill_shear_wall_role UNSUPPORTED", "F-012"),
    "I-31": _register("Unreinforced shear walls", "legacy route only, outside Release 1 scope", "G",
                      "masonry_check has no URM route; UI/batch URM runs carry the URM seismic items (hazard limit, NBC height review, not combined with reinforced walls) and the face-shell declaration item",
                      "F-031, F-052, F-090, F-098"),
    # Release 0.4.0 (biaxial_section.py, plan WP-E2).
    # G12 (BX-4, UI-8, BXV-1): 10.8 / 11.8 (S304-14 PDF p79, S304:24 PDF p94) give no wall equation;
    # the linear form of 10.9.3 / 11.9.3 (PDF p80 / p94-95) is the textbook's method for walls (Eq. 7.12)
    # and the conservative side of the 11.9.3 Note, so the app keeps it as its 10.8 / 11.8 check.
    "I-38": _register("10.8 / 11.8 for walls (no wall equation; 10.9.3 / 11.9.3 is the column form); 7.8 / 8.8 "
                      "for unreinforced walls (7.9.3.2 / 8.9.3.2 column form)",
                      "the app checks the linear screen in-plane utilization + OOP utilization <= 1.0 (the 10.9.3 / "
                      "11.9.3 form, used for walls by the textbook, Eq. 7.12) with the linked OOP result; a sum above "
                      "1 is not shown by the screen (a more detailed analysis can still pass the wall, S304:24 11.9.3 "
                      "Note; S304-14 10.1.1) and the app runs no such analysis. G12 review: an unreinforced wall gets "
                      "its own clauses, 7.8.1 (c) / 8.8.1 c) with the 7.9.3.2 / 8.9.3.2 form (S304-14 PDF p54-55; "
                      "S304:24 PDF p62, 8.9.3.2 Note), and, where its in-plane Mr at Pf uses linear elastic analysis "
                      "(uncracked) and a linked OOP utilization is above 0, the 7.8.2 / 8.8.2 tension-zone rule (sum "
                      "of the tensile stresses of both axes < phi_m ft) as a review item: the linked result is a "
                      "utilization, not a stress. biaxial_section.biaxial_resistance "
                      "(plane sections at fixed P along the applied moment direction: rotated axis, eps_mu 0.003, "
                      "0.85 phi_m f'm,k blocks of depth beta_1,k c, kdev fy tension, tied compression steel only) is "
                      "a library function that the app does not call (G12, BX-4, UI-8). G12 (BXV-1) makes the three "
                      "out-of-plane items code limits (PR #1: diagnostics that no top-line status counted); this "
                      "reverses PR #1's 'the additive screen stays a diagnostic'",
                      "P",
                      "ip.concurrent_minor_axis_oop_check_supplied INCOMPLETE without a linked OOP result; "
                      "ip.weak_axis_slenderness_and_stability and ip.conservative_major_minor_interaction_screen "
                      "BLOCKED when not met; all three are listed as blocked code limits; ip.urm_tension_zone_stress "
                      "(unreinforced, review) BLOCKED until urm_tension_zone_confirmed. biaxial_resistance: "
                      "unsupported_unreinforced (BX-3), unsupported_effective_width where the 10.6.1 / 11.6.1 width "
                      "(4t / 6t, unit length in stack pattern) centred on each bar leaves masonry uncounted (BX-2), "
                      "unsupported_squat (I-40), net_tension, no_root and incomplete_demand (I-39)",
                      "F-077, F-102, BX-2, BX-3, BX-4, BXV-1, UI-8"),
    "I-39": _register("Stability and secondary effects in the biaxial section check (10.8 Note / 11.8 Note; "
                      "10.7 / 11.7)",
                      "biaxial_section.biaxial_resistance is a section check at fixed P: it does not demonstrate "
                      "compression-zone stability, lateral buckling or span-wise second-order effects. Its demand "
                      "must be the total M_oop at the section with the secondary effects of 10.7.3-10.7.4 / "
                      "11.7.3-11.7.4 (declared by the caller) and at least the minimum primary moment Pf x 0.1t "
                      "(10.7.2, S304-14 PDF p76; 11.7.2, S304:24 PDF p90-91); lateral buckling is met through the "
                      "slenderness in the axial and minor-axis capacities (10.8 Note / 11.8 Note), which the OOP "
                      "record supplies",
                      "P",
                      "biaxial_resistance status incomplete_demand (load factor for information only, verdict "
                      "INCOMPLETE) when |M_oop| < 0.1 t Pf for Pf > 0 or secondary_effects_included is not True",
                      "BX-6, BXV-2"),
    "I-40": _register("Squat-wall biaxial section method (hw/lw < 1 with a bar in tension)",
                      "owner decision 2026-11-04: option (c), keep UNSUPPORTED; no squat method implemented "
                      "(10.2.1 / 10.2.8, S304-14 PDF p72 / p74; 11.2.1 / 11.2.8, S304:24 PDF p87-88)", "G",
                      "biaxial_resistance status unsupported_squat (lam None, SQUAT_DETAIL) for hw/lw < 1 with a bar "
                      "in tension in the solved state or, under an in-plane moment, in the in-plane state at P; "
                      "uniaxial_ip None for such a wall (G12, BX-1; PR #1 returned status 'ok'); an acceptance "
                      "dictionary cannot activate the general model",
                      "F-077, BX-1"),
    # G14 (G8 open point): the method behind the computed Auc of G8 gets its own entry.
    "I-41": _register("Uncracked shear-bond area Auc between courses: the standard defines it (S304-14 7.10.5.1, "
                      "PDF p57; S304:24 3.2, PDF p34, with 8.10.5, PDF p64) but gives no method",
                      "G8 (A6; reverses PR #1 policy F-045, no bond credit unless entered): computed from the "
                      "in-plane state at Pf and Mf (_computed_uncracked_area). Unreinforced, uncracked (tension <= "
                      "phi_m ft, 7.2.4 / 8.2.4) and not declared cracked: Auc = Ae; cracked: compressed length "
                      "3(lw/2 - e), e = Mf/Pf, 0 to lw, times the effective thickness (textbook Example 7.11, PDF "
                      "p97: lw/2 at e = lw/3). Reinforced (10.10.5 Note 1 / 11.10.5 Note 1, the bars not taken into "
                      "account): Auc = Ae while the effective section has no net tension, Mf <= (Pf/Ae) S, with "
                      "the masonry tension neglected as in reinforced design (10.2.4 / 11.2.4, PDF p73 / p87; G8 "
                      "review: the uncracked test was missing); with net tension, Ae within the neutral-axis depth "
                      "c of the strain-compatible section at Pf, the state at Mr(Pf), a lower bound where Mf < "
                      "Mr(Pf). Net axial tension and a flashing at the joint give 0. Out-of-plane "
                      "cracking is not included (R3, OP3). An entered Auc/Ae at or below the computed value is used "
                      "as entered; a larger one only when the designer confirms it (ER-11, ND-M4)", "P",
                      "ip.uncracked_area_above_computed BLOCKED while a larger entry is not confirmed (the computed "
                      "value is used); ip.sliding_auc_out_of_plane INCOMPLETE when the bond route is needed and the "
                      "case's linked OOP record shows out-of-plane action",
                      "F-045, A6, R3, OP3, ER-11, ND-M4, G8 review"),
}

BAR_PROPERTIES = {
    "10M": (100.0, 11.3),
    "15M": (200.0, 16.0),
    "20M": (300.0, 19.5),
    "25M": (500.0, 25.2),
}
BAR_AREAS = {size: values[0] for size, values in BAR_PROPERTIES.items()}

# Concrete masonry values from the edition-specific CSA S304 Table 4 routes.
# Each pair is (ungrouted, fully grouted), in MPa.
_FM_TABLE: dict[Edition, dict[str, dict[float, tuple[float, float]]]] = {
    "S304-14": {
        "Type S": {
            10.0: (6.5, 5.0),
            15.0: (10.0, 7.5),
            20.0: (13.0, 10.0),
            30.0: (17.5, 13.5),
        },
        "Type N": {
            10.0: (6.0, 4.5),
            15.0: (8.0, 6.0),
            20.0: (10.0, 7.5),
            30.0: (12.0, 9.0),
        },
    },
    "S304:24": {
        "Type S": {
            10.0: (7.5, 6.0),
            15.0: (12.0, 9.0),
            20.0: (15.5, 12.0),
            30.0: (20.5, 16.0),
        },
        "Type N": {
            10.0: (7.0, 5.5),
            15.0: (9.5, 7.0),
            20.0: (12.0, 9.0),
            30.0: (14.0, 10.5),
        },
    },
}

# Unreinforced section conditions (audit A3, ND-M3). A "solid concrete block
# unit" is either a full solid unit (net area 100 % of gross) or a semi-solid
# unit (net area at least 75 % but less than 100 %): S304-14 2.2 (PDF p26-27),
# S304:24 3.1 (PDF p31). Only fully solid block takes gamma_g = 1 (S304-14
# 7.10.2.1 a), PDF p56; S304:24 8.10.2.1 a), PDF p63). The pre-2026-12 label
# "Solid units" is kept as an alias of the full solid condition.
URM_HOLLOW = "Hollow ungrouted"
URM_GROUTED = "Fully grouted hollow"
URM_FULL_SOLID = "Full solid units (100 % net)"
URM_SEMI_SOLID = "Semi-solid units (full mortar bedding)"
URM_CONDITION_ALIASES = {"Solid units": URM_FULL_SOLID}

# Table 5, normal to the bed joints (S304-14 PDF p132; S304:24 PDF p150):
# hollow, full solid and semi-solid concrete block take the "Concrete brick and
# block" row (Note 4 names it for grouted semi-solid units too); grouted hollow
# block takes "Grouted hollow block and brick".
_FT_TABLE = {
    URM_HOLLOW: {"Type S": 0.40, "Type N": 0.30},
    URM_GROUTED: {"Type S": 0.65, "Type N": 0.50},
    URM_FULL_SOLID: {"Type S": 0.40, "Type N": 0.30},
    URM_SEMI_SOLID: {"Type S": 0.40, "Type N": 0.30},
}


@dataclass(frozen=True)
class WallInput:
    edition: Edition = "S304-14"
    wall_type: WallType = "Fully grouted reinforced masonry"
    length: float = 5000.0
    height: float = 5000.0
    thickness: float = 190.0
    nominal_unit_strength: float = 15.0
    mortar_type: str = "Type S"
    bond_pattern: str = "Running bond"
    free_standing: bool = False
    unreinforced_condition: str = URM_HOLLOW
    unreinforced_precracked: bool = False
    # Partially grouted flexure: the discrete model of Table 4 Note 3 (grouted
    # and ungrouted parts treated separately) by default; "Smeared" is a tool
    # idealization and "Use lower of discrete and smeared" a tool-side
    # conservative envelope (register I-9, F-071).
    partial_grout_method: str = "Discrete"
    unit_geometry_confirmed: bool = False
    # Mortar-bedded face-shell thickness (mm): S304-14 Ae and the clear-cell
    # bound. S304:24 Ae uses the Clause 3.1 minimum face-shell thickness.
    # None = not declared: the unverified UNIT_FACE_SHELL_REFERENCE value is
    # used and ip.unit_face_shell_declared is INCOMPLETE (register I-14).
    face_shell_thickness: float | None = None
    minimum_face_shell_thickness: float | None = None
    grouted_cell_width: float = 200.0
    bar_size: str = "15M"
    bar_count: int = 5
    end_bar_distance: float = 100.0
    fy: float = 400.0
    compression_reinforcement_tied: bool = False
    tie_arrangement_confirmed: bool = False
    tie_diameter: float = 3.65
    tie_spacing: float = 200.0
    # Number of tie legs perpendicular to t through a compression lap (G6, A8,
    # ER-10): S304-14 12.5.5.4 (PDF p105) / S304:24 13.5.5.4 (PDF p123) allow
    # 0.83 x the 12.5.5.1 / 13.5.5.1 lap where those legs give at least 0.0015 t s.
    # None = not entered: the factor is not applied.
    tie_legs_perpendicular_to_t: int | None = None
    horizontal_reinforcement_type: str = "None"
    horizontal_bar_size: str = "10M"
    horizontal_reinforcement_area: float = 0.0
    horizontal_reinforcement_spacing: float = 200.0
    horizontal_fy: float = 400.0
    horizontal_continuity_confirmed: bool = False
    # Bar-location factor k1 of the bond-beam bars (12.4.2.5(a) / 13.4.2.5 a)):
    # True = more than 300 mm of fresh grout below (1.3); False = 300 mm or less
    # (1.0); None = not declared, 1.3 is used and the text says so (UI-6).
    horizontal_top_bar: bool | None = False
    # Bond-beam declarations (None = straight bars or not declared; no Vs credit
    # without it): end anchorage "standard_hook" (90 degrees or more; 10M / 15M in
    # both editions, 20M / 25M in S304-14 with ldh; see BOND_BEAM_ANCHORAGES) or
    # "mechanical" (F-080). The head-joint force Ch of a stack-pattern wall does
    # not need it (final review, register I-17);
    # bars per bond beam and, for 2 or more, their clear spacing inside the
    # beam in mm, which sets dcs = 2/3 of the c/c spacing (F-074; needed only
    # where a straight ld is a credit condition, see _bond_beam_end_anchored); the
    # bond-beam courses above the checked section for the self-weight: a
    # tuple of course elevations (mm above the section, bottom of course) or
    # a course count, with the course height in mm (F-042).
    bond_beam_anchorage: str | None = None
    # Factors of the hook development length ldh, used only for a 20M or 25M
    # bond-beam bar hooked at the wall end (S304-14 12.4.5.3, PDF p101, for Vs and
    # the seismic minimum; S304:24 13.4.5.3, PDF p117, for the seismic minimum
    # only; registers I-17, I-22). hook_cover_factor_declared: side cover normal to
    # the plane of the hook >= 60 mm and, for a 90-degree hook, cover on the
    # extension >= 50 mm (b), 0.7. hook_ties_factor_declared: the hook enclosed by
    # at least three ties at <= 3 db along its inside diameter, and not the
    # 12.4.5.4 / 13.4.5.4 case (side and top or bottom cover both under 60 mm,
    # where those ties are required and (c) does not apply) (c), 0.8. Not
    # declared: the factor is not applied.
    hook_cover_factor_declared: bool = False
    hook_ties_factor_declared: bool = False
    bars_per_bond_beam: int | None = None
    bond_beam_bar_clear_spacing: float | None = None
    bond_beam_levels_above_section: tuple[float, ...] | int | None = None
    bond_beam_course_height: float | None = None
    # In-mortar f'gr (MPa) for joint-reinforcement development with Type N
    # mortar; Type S uses 10 MPa (12.4.1.3 / 13.4.1.3). None = not declared.
    joint_reinforcement_fgr: float | None = None
    shear_method: str = "Use lower of simplified and general"
    # None = not declared: the S304:24 General method raises; a general route
    # forced by axial tension uses fine grout (ga 1.7) with an INCOMPLETE item;
    # the "lower of" candidate uses ga 1.4, bounded by the simplified route (I-15).
    grout_type: str | None = None
    squat_shear_distribution_confirmed: bool = False
    stack_joint_area: float | None = None
    stack_vertical_shear: float | None = None
    factored_axial: float = 200.0
    factored_moment: float = 1000.0
    factored_shear: float = 200.0
    # Signed case Pd (kN) formed by the case layer: 0.9 D_cnt plus the signed
    # lateral axial load of the case (load_combinations.case_pd). None leaves
    # the Pd-dependent checks INCOMPLETE; there is no fallback (register I-2).
    dead_load_compression: float | None = None
    pd_basis: str = ""
    # Dead-load basis kept for the case layer's D_cnt (direct rows without
    # their own value); the engine itself never forms Pd from it. G11 (loads
    # M-2): no default (was 150 kN); blank leaves those rows' Pd not supplied.
    unfactored_dead_load_above: float | None = None
    include_wall_self_weight_in_pd: bool = True
    height_above_section: float | None = None
    # Unsupported height between lateral supports (mm) for the column test
    # (S304-14 2.2; S304:24 3.1); None = the wall height (single storey).
    unsupported_height: float | None = None
    masonry_density: float = 2100.0
    grout_density: float = 2350.0
    unit_solid_fraction: float = 0.56
    sliding_friction: float = 1.0
    sliding_plane: str = "Base/support joint"
    # Auc/Ae of the shear-bond route between courses (G8: A6, ER-11, ND-M4;
    # reverses PR #1 policy F-045, no bond credit unless entered). None = not
    # entered: Auc is computed from the in-plane section state at Pf and Mf
    # (_computed_uncracked_area; S304-14 7.10.5.1, PDF p57; S304:24 3.2, PDF
    # p34, and 8.10.5, PDF p64). An entered value at or below the computed one
    # is used as entered (for example reduced for out-of-plane cracking, R3). A
    # larger entry is used only with uncracked_area_confirmed (the designer's
    # own analysis); until then the computed value is used and the review item
    # ip.uncracked_area_above_computed is BLOCKED.
    uncracked_area_fraction: float | None = None
    uncracked_area_confirmed: bool = False
    # A flashing goes through the wall at the checked section (audit A4,
    # ERV-3): ft = 0 there (S304-14 5.2.1(a), PDF p47; S304:24 6.2.1 a), PDF
    # p54), no uncracked shear-bond area is credited across it, and the
    # sliding friction is that of the flashing material (Notes to S304-14
    # 7.10.5.1 / 10.10.5, PDF p57 / p81; S304:24 8.10.5 / 11.10.5, PDF p64 /
    # p98). flashing_friction: the entered coefficient of the flashing
    # material; None = not entered, so the sliding check is INCOMPLETE.
    flashing_at_section: bool = False
    flashing_friction: float | None = None
    # Unreinforced walls only (audit B3, ER-6): vertical dowels, size bar_size
    # and strength fy, crossing the wall-to-support joint. At that joint C = Pd
    # plus their factored yield force (S304-14 7.10.5.1 and C in 2.3, PDF p57 /
    # p29; S304:24 8.10.5 and C in 3.2, PDF p64 / p34), with the edition's
    # development rule (register I-13) and the bar fit of 12.1.3 / 13.1.3. Never
    # used between courses or in flexure. Reinforced walls use their own bars.
    urm_dowel_count: int = 0
    vertical_bars_developed_at_base: bool = True
    developed_vertical_bar_count: int | None = None
    in_situ_grout_strength: float = 20.0
    # Least clear dimension of the reinforced cell (mm): declared, no default.
    # Required for reinforced walls and bond beams; it is one cell with the
    # grouted-cell width and lies inside the hollow core t - 2 tf.
    least_clear_cell_dimension: float | None = None
    # Coating factor k2 (12.4.2.5(b) / 13.4.2.5 b)): vertical bars and
    # unreinforced-wall base dowels; bond-beam bars separately (G6, A7, ER-3).
    epoxy_coated_vertical_bars: bool = False
    epoxy_coated_horizontal_bars: bool = False
    available_vertical_development: float = 1200.0
    # What it measures depends on the steel (G5 review): straight embedment
    # beyond the critical section (ld) for joint wire, stack-pattern head-joint
    # steel and unanchored bond-beam bars; the length from the critical section
    # to the outside of the hook (ldh) for a 20M / 25M hooked bond-beam bar in
    # running bond (S304-14: Vs and the seismic minimum; S304:24: the seismic
    # minimum only). Not used for running-bond bars with mechanical anchorage or
    # a 10M / 15M hook (12.4.11.2 / 13.4.11.2).
    available_horizontal_development: float = 600.0
    splice_present: bool = False
    splice_class: str = "B"
    class_a_splice_confirmed: bool = False
    provided_lap_length: float | None = None
    vertical_bars_continuous: bool = True
    # 12.4.8.3 / 13.4.8.3 extension of terminated bars past the flexural
    # cut-off (S304-14 PDF p102, S304:24 PDF p118). No default (G7 review): a
    # blank value is not entered and the item is INCOMPLETE, as for
    # continuing_bar_embedment (the former 5000 mm default passed any wall with
    # d <= 5000 mm without an entry).
    available_termination_extension: float | None = None
    # G7 (A5, ER-9): read only for a reinforced wall whose vertical bars are
    # not continuous over the height (register I-20).
    # minimum_vertical_continuous_confirmed: the designer confirms that the
    # 10.15.1.1 / 11.15.1.1 minimum continues over the height (loadbearing) or
    # between lateral supports (non-loadbearing) and only steel above it stops
    # (S304-14 10.15.1.2 (a)/(b) and Note, PDF p84; S304:24 11.15.1.2 a)/b)
    # and Note, PDF p101).
    # continuing_bar_embedment: embedment of the continuing bars beyond the
    # point where the terminated bars are no longer needed for flexure, mm
    # (12.4.8.4 / 13.4.8.4); None = not entered, the item is INCOMPLETE.
    # cutoff_area_ratio: beta_b = cut-off area / total tension area at the
    # cut-off section (S304-14 2.3, PDF p34; S304:24 3.2, PDF p41), used in
    # s <= d/(8 beta_b) of 12.4.8.5(b) / 13.4.8.5 b); 1.0 is the most
    # restrictive value.
    minimum_vertical_continuous_confirmed: bool = False
    continuing_bar_embedment: float | None = None
    cutoff_area_ratio: float = 1.0
    joint_wire_diameter: float = 3.65
    # Joint wire (G6, A10, ER-2): deformed (knurled) wire, or smooth wire with
    # 2.0 x the deformed-wire ld (S304-14 12.4.2.2, PDF p99; S304:24 13.4.2.2,
    # PDF p115; hot-dip galvanized wire counts as deformed only if tests show
    # it, Note to 12.4.2.1 / 13.4.2.1). provided_wire_lap: the lap of the wire
    # splices in mm; wire counts as horizontal reinforcement only with a Class B
    # lap, max(300 mm, 1.3 ld) (10.15.3 / 11.15.3; 12.5.4.2 / 13.5.4.2). None =
    # not entered: the lap item is INCOMPLETE and the wire is not credited.
    joint_wire_deformed: bool = True
    provided_wire_lap: float | None = None
    mortar_joint_thickness: float = 10.0
    base_connection_confirmed: bool = False
    top_connection_confirmed: bool = False
    oop_check_provided: bool = False
    oop_utilization: float = 0.0
    oop_stability_passed: bool = False
    # S304-14 10.10.2.1: dv need not be less than 0.8 lw only for walls with
    # flexural reinforcement distributed along the length. None = not declared:
    # walls with 3 or more bars are read as distributed; two-bar walls use
    # max(0.9 d, 0.72 lw) of 2.3, with an INCOMPLETE item while that is below
    # 0.8 lw (register I-8, F-101; G5, ER-5 / ND-5).
    flexural_reinforcement_distributed: bool | None = None
    # Seismic declarations (plan WP3). The earthquake flag of a case is a label
    # on load_combinations.LoadCase only (G9, L-3, UI M-2: no check depends on
    # it; the G9 review removed the unread WallInput.earthquake_case).
    # sfrs_wall: True = part of the SFRS, False = declared not part of
    # it, None = undeclared. seismic_exempt_4_1_8_1: NBC 4.1.8.1 simplified
    # procedure with eligibility verified by the caller (API only; the engine
    # never tests eligibility). urm_seismic_permitted: the NBC height and
    # importance limits permit the URM shear wall (Table 4.1.8.9, 4.1.8.10,
    # 4.1.8.1.(4)); since G9 the S304 hazard limit (4.5.1 / 5.5.1) is computed
    # from the hazard below. wall_role: one of WALL_ROLES, None = undeclared.
    sfrs_wall: bool | None = None
    seismic_exempt_4_1_8_1: bool = False
    urm_seismic_permitted: bool = False
    wall_role: str | None = None
    # G9 (A1, ER-1, ER-8, L-3, M-1; register I-22): site hazard, entered for
    # every wall; None = not stated (ip.seismic_basis_declared INCOMPLETE).
    # ie_fa_sa02: S304-14 seismic hazard index IEFaSa(0.2) (4.5.1, 16.2.1,
    # 16.4.5.1, 16.5.2, 12.2.5). seismic_category: S304:24 SC1-SC4 (5.5.1,
    # 17.2.1, 17.4.5.1, 17.5.2, 13.2.5). Each edition reads only its own.
    ie_fa_sa02: float | None = None
    seismic_category: str | None = None
    # SFRS wall of conventional construction, Rd = 1.5 (16.5 / 17.5): the
    # 16.5.2 / 17.5.2 spacing at any hazard; seismic_sfrs_confirmed records
    # that 16.5.3-16.5.4 / 17.5.3-17.5.4 and the other SFRS rules are checked
    # separately (review item ip.seismic_sfrs_requirements).
    seismic_conventional_construction: bool = False
    seismic_sfrs_confirmed: bool = False
    # R2: with bars cut off within the height, the bars that continue alone
    # meet the seismic minimum ratios and spacing (16.4.5.3 / 17.4.5.3).
    seismic_vertical_continuous_confirmed: bool = False
    # ER-1: S304-14 16.4.5.1, one 15M equivalent at the top and bottom of each
    # panel and around each opening over 1000 mm (the end bars are computed).
    seismic_panel_reinforcement_confirmed: bool = False
    # S304-14 4.5.3 / 16.2.2; S304:24 5.5.3 / 17.2.2: a URM shear wall does not
    # share lateral load by rigidity with reinforced shear walls.
    urm_not_combined_confirmed: bool = False
    # G12 review: S304-14 7.8.2 (PDF p54) / S304:24 8.8.2 (PDF p62). Where the
    # unreinforced in-plane resistance uses linear elastic analysis, the
    # designer confirms that the tensile stresses from major- and concurrent
    # minor-axis bending sum to less than phi_m ft; the linked OOP result is a
    # utilization, not a stress (review item ip.urm_tension_zone_stress).
    urm_tension_zone_confirmed: bool = False
    # G9 (A11, ERV-4) construction confirmations: no toothed joints (7.1.4 /
    # 10.1.3; 8.1.4 / 11.1.3); non-contact lapped bars in one cell within
    # min(lap / 5, 150) (12.5.2.2 / 13.5.2.2); ties placed in mortar joints
    # rather than grout (12.2.5 with 12.1.4; 13.2.5 with 13.1.4).
    no_toothed_joints_confirmed: bool = False
    lap_bars_same_cell_confirmed: bool = False
    ties_in_mortar_joints: bool = False
    # G9 (ER-13, UI M-3; register I-21): the A371 clearance and placement
    # requirements confirmed by the designer (the standard is not supplied).
    a371_confirmed: bool = False

    def __post_init__(self) -> None:
        levels = self.bond_beam_levels_above_section
        if isinstance(levels, list):  # keep the frozen input hashable
            object.__setattr__(self, "bond_beam_levels_above_section", tuple(levels))
        # A3: saved inputs with the old label "Solid units" run as full solid
        # units; the result carries the current label.
        condition = self.unreinforced_condition
        if isinstance(condition, str) and condition in URM_CONDITION_ALIASES:
            object.__setattr__(self, "unreinforced_condition", URM_CONDITION_ALIASES[condition])


@dataclass(frozen=True)
class Segment:
    x0: float
    x1: float
    effective_thickness: float
    fm: float
    grouted: bool


@dataclass(frozen=True)
class SectionProperties:
    # face_shell_thickness / face_shell_source: the tf used for the ungrouted
    # segments in this edition (None when the section has none).
    area: float
    gross_area: float
    centroid: float
    inertia: float
    section_modulus: float
    weighted_fm: float
    grout_fraction: float
    grouted_length_fraction: float
    gamma_g: float
    bar_positions: tuple[float, ...]
    bar_spacing: float | None
    fm_ungrouted: float
    fm_grouted: float
    ft: float
    segments: tuple[Segment, ...]
    face_shell_thickness: float | None = None
    face_shell_source: str = ""
    face_shell_declared: bool = True


@dataclass(frozen=True)
class InteractionPoint:
    p: float
    m: float
    c: float | None
    branch: str
    # False where the section model is outside its domain at this neutral
    # axis (e.g. the squat-wall deep-section arm, register I-10).
    valid: bool = True
    # Squat walls (hw/lw < 1): the depth d of the relocated tension resultant
    # (10.2.8 / 11.2.8) and the unclipped reduced-arm moment in kN-m.
    reduced_depth: float | None = None
    reduced_moment: float | None = None
    # Why the point is invalid; on a valid squat point, the a >= d remark (ND-4).
    note: str = ""


@dataclass(frozen=True)
class ShearResult:
    effective_depth: float
    moment_shear_ratio: float
    beta: float | None
    theta_degrees: float | None
    masonry_resistance: float | None
    steel_resistance: float
    uncapped_resistance: float | None
    maximum_resistance: float
    resistance: float | None
    required_horizontal_area: float | None
    # S304:24 11.10.2.7 Av,min: None unless the wall is fully grouted and has
    # horizontal steel entered; the simplified-route Vr: None under net axial
    # tension (11.10.2.4) (audit R4).
    minimum_horizontal_area_2024: float | None
    simplified_resistance: float | None
    general_resistance: float | None
    epsilon_x: float | None
    ze: float | None
    method: str
    stack_vertical_resistance: float | None = None
    ze_basis: str = ""
    grout_assumed: bool = False
    epsilon_x_basis: str = ""
    # dv basis (S304-14 10.10.2.1, register I-8); the horizontal area credited
    # in Vs and why (spacing limit, anchorage, layout, development); Vr with
    # no horizontal steel and whether the steel is required for in-plane
    # shear (F-046, F-066, register I-17).
    effective_depth_basis: str = "0.8 lw"
    horizontal_area_credited: float = 0.0
    horizontal_credit_basis: str = ""
    resistance_without_horizontal_steel: float | None = None
    # None: undecided, the no-steel Vr is unknown (e.g. undeclared case Pd).
    horizontal_steel_required: bool | None = True
    flexural_reinforcement_distribution_assumed: bool = False
    # vm in MPa: S304-14 7.10.2.3 (p56) / 10.10.2.3 (p81); S304:24 8.10.2.3
    # (PDF p63, June 2025 errata) for unreinforced walls; None for the S304:24
    # reinforced-wall 11.10.2 beta routes, which have no vm.
    masonry_shear_strength: float | None = None
    # S304:24 11.10.2.6.3 e) (PDF p97), fully grouted general route under net
    # tension: True when eps_x was doubled (Mf <= |Pf| e_t, register I-7),
    # False when a compression zone remains; None otherwise (audit B4).
    epsilon_x_doubled: bool | None = None
    epsilon_x_doubling_basis: str = ""


@dataclass(frozen=True)
class SlidingResult:
    resistance: float | None
    reinforced_route: float | None
    bond_route: float | None
    uncracked_area: float
    required_dowel_area: float | None
    developed_vertical_area: float
    method: str
    # Development factor kdev applied to the S304:24 dowel force (register I-13).
    development_factor: float = 1.0
    # Basis of uncracked_area (computed, entered fraction, net tension, flashing) (A4, A6).
    uncracked_area_basis: str = ""
    # Auc computed from the in-plane section state at Pf and Mf, mm2 (A6);
    # None at the support joint, where the equation has no Auc.
    computed_uncracked_area: float | None = None


@dataclass(frozen=True)
class DetailingResult:
    vertical_development_required: float
    horizontal_development_required: float | None
    lap_required: float | None
    termination_extension_required: float
    vertical_clearance_limit: float
    vertical_bar_diameter: float
    horizontal_bar_diameter: float | None
    # Equation texts of the development and lap lengths (F-038, F-081, F-095).
    vertical_development_basis: str = ""
    horizontal_development_basis: str = ""
    lap_basis: str = ""
    # G6 (A8, ER-10). vertical_development_required is the tension ld (it
    # sets kdev and the 12.4.8.4 / 13.4.8.4 embedment). The compression
    # values are None unless tied compression steel is credited: ld in
    # compression (12.4.3 / 13.4.3) and the compression lap (12.5.5.1 /
    # 13.5.5.1, x 0.83 when compression_lap_confined, 12.5.5.4 / 13.5.5.4).
    # lap_required above is the larger of the tension and compression laps.
    vertical_compression_development: float | None = None
    tension_lap_required: float | None = None
    compression_lap_required: float | None = None
    compression_lap_confined: bool | None = None
    # G6 (A10, ER-2): joint-wire ld (smooth wire doubled) and its Class B lap
    # max(300, 1.3 ld); None without joint wire or without a mortar f'gr.
    joint_wire_development: float | None = None
    joint_wire_lap_required: float | None = None
    # G7 (A5): 12.4.8.4 / 13.4.8.4 embedment ld + max(d, 12 db) of the
    # continuing bars; None when the vertical bars are continuous or the wall
    # is unreinforced.
    continuing_embedment_required: float | None = None
    # G5 review: ldh of a 20M / 25M bond-beam bar hooked at the wall end of a
    # running-bond wall (12.4.5 / 13.4.5; registers I-17, I-22; S304:24 for the
    # seismic minimum only, final review); None where no hook development is used.
    horizontal_hook_development: float | None = None


@dataclass(frozen=True)
class StabilityResult:
    combined_utilization: float | None
    oop_check_provided: bool
    oop_stability_passed: bool


@dataclass(frozen=True)
class Check:
    level: CheckLevel
    title: str
    detail: str
    clause: str
    category: str = "additional"
    check_id: str = ""
    kind: str = "numeric"
    demand: float | None = None
    limit: float | None = None
    units: str = ""
    comparison: str | None = None
    tolerance: float = 0.0
    unresolved: Unresolved = ""


@dataclass(frozen=True)
class TraceEntry:
    variable: str
    value: str
    unit: str
    equation: str
    clause: str


@dataclass(frozen=True)
class WallResult:
    wall: WallInput
    section: SectionProperties
    curve: tuple[InteractionPoint, ...]
    alternate_curve: tuple[InteractionPoint, ...] | None
    axial_cap: float
    tension_cap: float
    moment_resistance: float | None
    alternate_moment_resistance: float | None
    pm_utilization: float | None
    shear: ShearResult
    sliding: SlidingResult
    detailing: DetailingResult
    stability: StabilityResult
    self_weight: float
    pd: float | None
    sliding_resistance: float | None
    sliding_utilization: float | None
    checks: tuple[Check, ...]
    trace: tuple[TraceEntry, ...]
    curve_method: str = "Discrete"
    alternate_curve_method: str | None = None
    pd_basis: str = ""
    # "ok"; "outside_axial_range" (Pf beyond Pr,max or Tr); or
    # "deep_section_model_outside_range" (squat reduced-arm moment negative,
    # register I-10).
    moment_resistance_reason: str = "ok"
    # Development factor kdev = min(1, available / ld) of the vertical bars
    # (register I-13); bond-beam course grout included in self_weight (F-042).
    development_factor: float = 1.0
    bond_beam_grout_weight: float = 0.0
    # G11 (L-2, ND-2; register I-3): Pd in the checks, min(pd, Pf); None
    # when the case Pd is not supplied.
    pd_used: float | None = None


class CalculationError(ValueError):
    pass


class MissingWeightDeclaration(CalculationError):
    """The existing geometry inputs can describe the interval, but have not."""


class UnsupportedWeightInterval(CalculationError):
    """The above-section course inventory cannot describe a requested interval."""


@dataclass(frozen=True)
class WallWeightInterval:
    weight: float
    uniform_weight: float
    bond_beam_weight: float
    lower_elevation: float
    upper_elevation: float


def beta_one(fm: float) -> float:
    return 0.8 if fm <= 20.0 else 0.8 - 0.01 * (fm - 20.0)


def _interpolate_strength(
    strength: float,
    values: dict[float, tuple[float, float]],
) -> tuple[float, float]:
    ordered = sorted(values.items())
    if not strength >= ordered[0][0]:
        raise CalculationError("Nominal unit strength is outside the supported Table 4 range.")
    if strength >= ordered[-1][0]:
        return ordered[-1][1]  # Table 4 top row is printed "30 or more" (F-041).
    for (x0, y0), (x1, y1) in zip(ordered, ordered[1:]):
        if x0 <= strength <= x1:
            fraction = (strength - x0) / (x1 - x0)
            return tuple(a + fraction * (b - a) for a, b in zip(y0, y1))  # type: ignore[return-value]
    return ordered[-1][1]


def masonry_strengths(wall: WallInput) -> tuple[float, float]:
    return _interpolate_strength(
        wall.nominal_unit_strength,
        _FM_TABLE[wall.edition][wall.mortar_type],
    )


def _reference_face_shell(kind: str, thickness: float) -> float:
    value = UNIT_FACE_SHELL_REFERENCE[kind].get(float(thickness))
    if value is None:
        raise CalculationError(
            f"No reference {kind.replace('_', '-')} face-shell thickness for t = {thickness:g} mm; "
            "declare the unit's face-shell thicknesses.")
    return value


def _section_tf(wall: WallInput) -> tuple[float, str, bool]:
    """(tf, source, declared) used for ungrouted segments in this edition.

    S304-14 takes the mortar-bedded face shell; S304:24 takes the Clause 3.1
    minimum face-shell thickness. A missing value falls back to the unverified
    reference table and is reported as not declared (register I-14).
    """
    if wall.edition == "S304:24":
        value, kind, label = wall.minimum_face_shell_thickness, "minimum", "S304:24 3.1 minimum face-shell thickness"
    else:
        value, kind, label = wall.face_shell_thickness, "mortar_bedded", "mortar-bedded face-shell thickness"
    if value is not None:
        return value, f"declared {label}", True
    return (_reference_face_shell(kind, wall.thickness),
            f"reference {label} for t = {wall.thickness:g} mm (comparison workbook; unverified, register I-14)", False)


def resolved_face_shell_thickness(wall: WallInput) -> float:
    """Face-shell thickness of this edition's ungrouted section, in mm (F-061)."""
    return _section_tf(wall)[0]


def _reference_bedded_tf(wall: WallInput) -> float | None:
    if wall.face_shell_thickness is not None:
        return wall.face_shell_thickness
    return UNIT_FACE_SHELL_REFERENCE["mortar_bedded"].get(float(wall.thickness))


def _validate_cell(wall: WallInput) -> None:
    """The declared clear cell is one cell inside the unit (F-053, F-152, R06)."""
    needs_cell = (wall.wall_type != "Unreinforced masonry" or wall.horizontal_reinforcement_type == "Bond beam bars"
                  or _urm_dowels_entered(wall))
    clear = wall.least_clear_cell_dimension
    if clear is None:
        if needs_cell:
            raise CalculationError("Declare the least clear dimension of the reinforced cell "
                                   "(least_clear_cell_dimension); it has no default.")
        return
    if not math.isfinite(clear) or clear <= 0.0:
        raise CalculationError("Least clear cell dimension must be positive and finite.")
    tf = _reference_bedded_tf(wall)
    if tf is not None and clear > wall.thickness - 2.0 * tf + 1.0e-9:
        raise CalculationError(f"Least clear cell dimension {clear:.1f} mm exceeds the hollow core of the unit, "
                               f"t - 2 tf = {wall.thickness - 2.0 * tf:.1f} mm.")
    if (wall.wall_type == "Partially grouted reinforced masonry"
            and wall.grouted_cell_width < clear - 1.0e-9):
        raise CalculationError(f"Grouted-cell width {wall.grouted_cell_width:.1f} mm is less than the least clear "
                               f"cell dimension {clear:.1f} mm; the two fields describe one cell.")


def _validate(wall: WallInput) -> None:
    positive = {
        "length": wall.length,
        "height": wall.height,
        "thickness": wall.thickness,
        "nominal unit strength": wall.nominal_unit_strength,
        "horizontal reinforcement spacing": wall.horizontal_reinforcement_spacing,
        "steel yield strength": wall.fy,
        "horizontal steel yield strength": wall.horizontal_fy,
        "in-situ grout strength": wall.in_situ_grout_strength,
        "available vertical development": wall.available_vertical_development,
        "available horizontal development": wall.available_horizontal_development,
        "masonry density": wall.masonry_density,
        "grout density": wall.grout_density,
    }
    for name, value in positive.items():
        if not math.isfinite(value) or value <= 0.0:
            raise CalculationError(f"{name.capitalize()} must be positive and finite.")
    for name, value in {
        "factored moment": wall.factored_moment,
        "factored shear": wall.factored_shear,
        "unfactored dead load above wall": wall.unfactored_dead_load_above,
        "horizontal reinforcement area": wall.horizontal_reinforcement_area,
        "OOP utilization": wall.oop_utilization,
        "available termination extension": wall.available_termination_extension,
    }.items():
        if value is None and name in ("available termination extension", "unfactored dead load above wall"):
            continue
        if not math.isfinite(value) or value < 0.0:
            raise CalculationError(f"{name.capitalize()} must be non-negative and finite.")
    if not math.isfinite(wall.factored_axial):
        raise CalculationError("Factored axial load must be finite.")
    if wall.dead_load_compression is not None and not math.isfinite(wall.dead_load_compression):
        raise CalculationError("Case Pd must be finite.")
    # G7 (A5): terminated-bar inputs (12.4.8.4 / 13.4.8.4; 12.4.8.5 / 13.4.8.5).
    if wall.continuing_bar_embedment is not None and (
        not math.isfinite(wall.continuing_bar_embedment) or wall.continuing_bar_embedment < 0.0
    ):
        raise CalculationError("Embedment of continuing bars must be non-negative and finite.")
    if not (math.isfinite(wall.cutoff_area_ratio) and 0.0 < wall.cutoff_area_ratio <= 1.0):
        raise CalculationError("The cut-off area ratio beta_b must be greater than 0 and no greater than 1.")
    if wall.edition not in _FM_TABLE:
        raise CalculationError(f"Unsupported edition: {wall.edition}.")
    if wall.mortar_type not in ("Type S", "Type N"):
        raise CalculationError("Choose Type S or Type N mortar.")
    if wall.bond_pattern not in ("Running bond", "Stack pattern"):
        raise CalculationError("Choose running bond or stack pattern.")
    if wall.unreinforced_condition not in _FT_TABLE:
        raise CalculationError("Choose a supported unreinforced masonry condition.")
    if wall.partial_grout_method not in (
        "Discrete",
        "Smeared",
        "Use lower of discrete and smeared",
    ):
        raise CalculationError("Choose a supported partial-grout method.")
    if wall.horizontal_reinforcement_type not in (
        "None",
        "Bond beam bars",
        "Joint reinforcement",
    ):
        raise CalculationError("Choose a supported horizontal reinforcement type.")
    if wall.shear_method not in (
        "Simplified",
        "General",
        "Use lower of simplified and general",
    ):
        raise CalculationError("Choose a supported S304:24 shear method.")
    if wall.grout_type not in (None, "Coarse", "Fine"):
        raise CalculationError("Choose coarse or fine grout.")
    if wall.provided_lap_length is not None and (
        not math.isfinite(wall.provided_lap_length) or wall.provided_lap_length <= 0.0
    ):
        raise CalculationError("Provided lap length must be positive and finite.")
    if wall.provided_wire_lap is not None and (
        isinstance(wall.provided_wire_lap, bool) or not isinstance(wall.provided_wire_lap, (int, float))
        or not math.isfinite(wall.provided_wire_lap) or wall.provided_wire_lap <= 0.0
    ):
        raise CalculationError("Provided joint-wire lap length must be positive and finite.")
    for name, value in (("Epoxy coating of the vertical bars", wall.epoxy_coated_vertical_bars),
                        ("Epoxy coating of the bond-beam bars", wall.epoxy_coated_horizontal_bars),
                        ("Deformed joint wire", wall.joint_wire_deformed)):
        if type(value) is not bool:
            raise CalculationError(f"{name} must be True or False.")
    if wall.horizontal_top_bar is not None and type(wall.horizontal_top_bar) is not bool:
        raise CalculationError("Fresh grout below the bond-beam bars (horizontal_top_bar) must be true, false or "
                               "not declared.")
    legs = wall.tie_legs_perpendicular_to_t
    if legs is not None and (type(legs) is not int or legs < 0):
        raise CalculationError("The number of tie legs perpendicular to t must be a non-negative integer.")
    if wall.sliding_plane not in ("Base/support joint", "Between masonry courses"):
        raise CalculationError("Choose a supported sliding plane.")
    if wall.wall_type not in (
        "Unreinforced masonry",
        "Fully grouted reinforced masonry",
        "Partially grouted reinforced masonry",
    ):
        raise CalculationError(f"Unsupported wall type: {wall.wall_type}.")
    for name, value in (("Mortar-bedded face-shell thickness", wall.face_shell_thickness),
                        ("Minimum face-shell thickness", wall.minimum_face_shell_thickness)):
        if value is not None and (not math.isfinite(value) or value <= 0.0):
            raise CalculationError(f"{name} must be positive and finite.")
        if value is not None and value * 2.0 >= wall.thickness:
            raise CalculationError(f"{name}: two face shells must leave a positive hollow core width.")
    if (wall.face_shell_thickness is not None and wall.minimum_face_shell_thickness is not None
            and wall.minimum_face_shell_thickness > wall.face_shell_thickness + 1.0e-9):
        raise CalculationError("The minimum face-shell thickness cannot exceed the mortar-bedded face-shell thickness.")
    if not 0.0 < wall.sliding_friction <= 1.0:
        raise CalculationError("Sliding friction must be greater than zero and no greater than 1.0.")
    if type(wall.flashing_at_section) is not bool:
        raise CalculationError("Flashing at the checked section must be True or False.")
    if wall.flashing_friction is not None:
        if not wall.flashing_at_section:
            raise CalculationError("A flashing friction coefficient was entered, but no flashing goes through the "
                                   "wall at the checked section.")
        if (isinstance(wall.flashing_friction, bool) or not isinstance(wall.flashing_friction, (int, float))
                or not math.isfinite(wall.flashing_friction) or not 0.0 < wall.flashing_friction <= 1.0):
            raise CalculationError("The friction coefficient of the flashing material must be greater than zero "
                                   "and no greater than 1.0.")
    if wall.fy > 400.0:
        raise CalculationError("This release limits reinforcement to fy <= 400 MPa.")
    if wall.bar_size not in BAR_AREAS:
        raise CalculationError(f"Unsupported vertical bar size: {wall.bar_size}.")
    if wall.horizontal_bar_size not in BAR_AREAS:
        raise CalculationError(f"Unsupported horizontal bar size: {wall.horizontal_bar_size}.")
    if wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_fy > 400.0:
        raise CalculationError("Bond-beam reinforcing bars are limited to fy <= 400 MPa; wire is a separate material route.")
    if type(wall.bar_count) is not int or wall.bar_count < 0:
        raise CalculationError("Vertical-bar count must be a non-negative integer.")
    if wall.developed_vertical_bar_count is not None and type(wall.developed_vertical_bar_count) is not int:
        raise CalculationError("Developed vertical-bar count must be an integer.")
    if type(wall.urm_dowel_count) is not int or wall.urm_dowel_count < 0:
        raise CalculationError("The number of unreinforced-wall base dowels must be a non-negative integer.")
    if wall.urm_dowel_count > 0 and wall.wall_type != "Unreinforced masonry":
        raise CalculationError("Base dowels (urm_dowel_count) are an unreinforced-wall input; a reinforced wall's "
                               "dowels are its developed vertical bars (developed_vertical_bar_count).")
    for name, value in {
        "tie diameter": wall.tie_diameter,
        "tie spacing": wall.tie_spacing,
        "joint-wire diameter": wall.joint_wire_diameter,
        "mortar-joint thickness": wall.mortar_joint_thickness,
    }.items():
        if not math.isfinite(value) or value <= 0.0:
            raise CalculationError(f"{name.capitalize()} must be positive and finite.")
    for name, value in {
        "stack-joint reinforcement area": wall.stack_joint_area,
        "vertical shear at stack joint": wall.stack_vertical_shear,
        "wall height above checked section": wall.height_above_section,
    }.items():
        if value is not None and (not math.isfinite(value) or value < 0.0):
            raise CalculationError(f"{name.capitalize()} must be non-negative and finite.")
    if wall.height_above_section is not None and wall.height_above_section > wall.height:
        raise CalculationError("Height above the checked section cannot exceed the total wall height.")
    if wall.wall_type != "Unreinforced masonry":
        if wall.bar_count < 2:
            raise CalculationError("A reinforced wall requires at least two vertical bars.")
        if not 0.0 < wall.end_bar_distance < wall.length / 2.0:
            raise CalculationError("End-bar distance must lie inside both ends of the wall.")
        diameter = BAR_PROPERTIES[wall.bar_size][1]
        if wall.end_bar_distance < diameter / 2.0:
            raise CalculationError("Vertical bars must fit inside the wall ends.")
        if (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1) <= diameter:
            raise CalculationError("Vertical bars overlap at the entered spacing.")
    # Final review: net axial tension on an unreinforced wall is a valid input that fails (Tr,max = 0: the
    # axial tensile strength is zero, S304-14 5.2.3 PDF p47 / S304:24 6.2.3 PDF p54), not an input error.
    if wall.wall_type == "Partially grouted reinforced masonry":
        if not math.isfinite(wall.grouted_cell_width) or wall.grouted_cell_width <= 0.0:
            raise CalculationError("Grouted-cell width must be positive and finite.")
        spacing = (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
        if wall.grouted_cell_width > spacing + 1.0e-9:
            raise CalculationError("Grouted cells overlap; reduce their width or the bar count.")
    if not 0.0 < wall.unit_solid_fraction <= 1.0:
        raise CalculationError("Unit solid fraction must be greater than zero and no greater than 1.0.")
    if (wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_SEMI_SOLID
            and not 0.75 <= wall.unit_solid_fraction < 1.0):
        # Definition "semi-solid concrete block unit": S304-14 2.2 (PDF p27),
        # S304:24 3.1 (PDF p31): net area at least 75 %, but less than 100 %.
        raise CalculationError(
            "A semi-solid concrete block unit has a net cross-sectional area of at least 75% but less than 100% of "
            "the gross area (S304-14 2.2; S304:24 3.1): enter its net-area fraction from 0.75 to below 1.0.")
    if wall.uncracked_area_fraction is not None and (
            isinstance(wall.uncracked_area_fraction, bool)
            or not isinstance(wall.uncracked_area_fraction, (int, float))
            or not 0.0 <= wall.uncracked_area_fraction <= 1.0):
        raise CalculationError("Uncracked area fraction must lie between zero and one (blank = computed).")
    if wall.horizontal_reinforcement_type == "None" and wall.horizontal_reinforcement_area > 0.0:
        raise CalculationError("Choose a horizontal reinforcement type when Av is non-zero.")
    if wall.developed_vertical_bar_count is not None and not 0 <= wall.developed_vertical_bar_count <= wall.bar_count:
        raise CalculationError("Developed vertical-bar count must be between zero and the total bar count.")
    if wall.splice_class not in ("A", "B"):
        raise CalculationError("Splice class must be A or B.")
    _validate_declarations(wall)
    _validate_cell(wall)


def _validate_declarations(wall: WallInput) -> None:
    """Bond-beam, joint-wire, dv and seismic declarations (F-042, F-074, F-080, F-095, F-101; WP3)."""
    if wall.bond_beam_anchorage not in (None, *BOND_BEAM_ANCHORAGES):
        raise CalculationError("Bond-beam anchorage must be 'standard_hook' or 'mechanical' (or not declared).")
    n = wall.bars_per_bond_beam
    if n is not None and (type(n) is not int or n < 1):
        raise CalculationError("Bars per bond beam must be an integer of at least 1.")
    for name, value in (("Bond-beam bar clear spacing", wall.bond_beam_bar_clear_spacing),
                        ("Bond-beam course height", wall.bond_beam_course_height),
                        ("Joint-reinforcement f'gr", wall.joint_reinforcement_fgr)):
        if value is not None and (not math.isfinite(value) or value <= 0.0):
            raise CalculationError(f"{name} must be positive and finite.")
    bond_beams = wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_reinforcement_area > 0.0
    if bond_beams and n is not None:
        bar_area = BAR_AREAS[wall.horizontal_bar_size]
        if abs(wall.horizontal_reinforcement_area - n * bar_area) > 1.0e-6 * n * bar_area:
            raise CalculationError(
                f"Av at each level = {wall.horizontal_reinforcement_area:.1f} mm2 does not equal bars per bond beam x Ab "
                f"= {n} x {bar_area:.0f} = {n * bar_area:.1f} mm2.")
    validate_bond_beam_courses(wall)
    if wall.seismic_conventional_construction and (wall.sfrs_wall is not True
                                                   or wall.wall_type == "Unreinforced masonry"):
        raise CalculationError("Conventional construction (Rd = 1.5) is a reinforced SFRS wall type: declare the wall "
                               "part of the SFRS (sfrs_wall True) with a reinforced wall type.")
    if wall.flexural_reinforcement_distributed not in (None, True, False):
        raise CalculationError("flexural_reinforcement_distributed must be true, false or not declared.")
    if wall.sfrs_wall not in (None, True, False):
        raise CalculationError("sfrs_wall must be true, false or not declared.")
    if wall.wall_role is not None and wall.wall_role not in WALL_ROLES:
        raise CalculationError(f"Wall role must be one of {', '.join(WALL_ROLES)}.")
    hazard = wall.ie_fa_sa02
    if hazard is not None and (isinstance(hazard, bool) or not isinstance(hazard, (int, float))
                               or not math.isfinite(hazard) or hazard < 0.0):
        raise CalculationError("IEFaSa(0.2) must be a finite number of at least 0 (or not stated).")
    if wall.seismic_category is not None and wall.seismic_category not in SEISMIC_CATEGORIES:
        raise CalculationError(f"Seismic Category must be one of {', '.join(SEISMIC_CATEGORIES)} (or not stated).")


def validate_bond_beam_courses(wall: WallInput) -> None:
    """Reject contradictory course inventories without changing their order."""
    levels, course = wall.bond_beam_levels_above_section, wall.bond_beam_course_height
    if course is not None and (isinstance(course, bool) or not isinstance(course, (int, float))
                               or not math.isfinite(course) or course <= 0.0):
        raise CalculationError("Bond-beam course height must be positive and finite.")
    if levels is not None:
        if isinstance(levels, bool) or not isinstance(levels, (int, tuple)):
            raise CalculationError("Bond-beam levels above the section: a course count or a list of elevations (mm).")
        if isinstance(levels, int):
            if levels < 0:
                raise CalculationError("Bond-beam course count must be non-negative.")
            height_above = wall.height if wall.height_above_section is None else wall.height_above_section
            if (wall.bond_beam_course_height is not None
                    and levels * wall.bond_beam_course_height > height_above + 1.0e-9):
                raise CalculationError(
                    f"{levels} bond-beam courses of {wall.bond_beam_course_height:g} mm exceed the "
                    f"{height_above:g} mm of wall above the checked section.")
        elif not all(isinstance(z, (int, float)) and not isinstance(z, bool) and math.isfinite(z) for z in levels):
            raise CalculationError("Bond-beam course elevations must be finite numbers (mm above the checked section).")
        else:
            ordered = sorted(enumerate(levels), key=lambda item: item[1])
            for (index_a, a), (index_b, b) in zip(ordered, ordered[1:]):
                if b - a <= 1.0e-9:
                    raise CalculationError(f"Bond-beam courses {index_a + 1} and {index_b + 1} have duplicate "
                                           f"elevations ({a:g}, {b:g} mm).")
                if course is not None and b < a + course - 1.0e-9:
                    raise CalculationError(f"Bond-beam courses {index_a + 1} and {index_b + 1} overlap: "
                                           f"[{a:g}, {a + course:g}] and [{b:g}, {b + course:g}] mm.")


def _bar_positions(wall: WallInput) -> tuple[float, ...]:
    if wall.wall_type == "Unreinforced masonry":
        return ()
    spacing = (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
    return tuple(wall.end_bar_distance + i * spacing for i in range(wall.bar_count))


def _partial_segments(
    wall: WallInput,
    fm_ungrouted: float,
    fm_grouted: float,
    positions: tuple[float, ...],
    face_shell: float,
) -> tuple[Segment, ...]:
    half = wall.grouted_cell_width / 2.0
    intervals = [
        (max(0.0, x - half), min(wall.length, x + half))
        for x in positions
    ]
    boundaries = sorted({0.0, wall.length, *(v for pair in intervals for v in pair)})
    segments: list[Segment] = []
    for x0, x1 in zip(boundaries, boundaries[1:]):
        midpoint = (x0 + x1) / 2.0
        grouted = any(a <= midpoint <= b for a, b in intervals)
        segments.append(
            Segment(
                x0,
                x1,
                wall.thickness if grouted else 2.0 * face_shell,
                fm_grouted if grouted else fm_ungrouted,
                grouted,
            )
        )
    return tuple(segments)


def section_properties(wall: WallInput, method: str | None = None) -> SectionProperties:
    _validate(wall)
    fm_ungrouted, fm_grouted = masonry_strengths(wall)
    positions = _bar_positions(wall)
    uses_face_shell = wall.wall_type == "Partially grouted reinforced masonry" or (
        wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_HOLLOW)
    tf, tf_source, tf_declared = _section_tf(wall) if uses_face_shell else (None, "", True)
    if wall.wall_type == "Fully grouted reinforced masonry":
        discrete_segments = (Segment(0.0, wall.length, wall.thickness, fm_grouted, True),)
    elif wall.wall_type == "Partially grouted reinforced masonry":
        discrete_segments = _partial_segments(wall, fm_ungrouted, fm_grouted, positions, tf)
        if all(s.grouted for s in discrete_segments):
            tf, tf_source, tf_declared = None, "", True  # cells fill the length: no face shell in Ae
    else:
        if wall.unreinforced_condition == URM_HOLLOW:
            discrete_segments = (
                Segment(0.0, wall.length, 2.0 * tf, fm_ungrouted, False),
            )
        elif wall.unreinforced_condition == URM_SEMI_SOLID:
            # Table 4 dagger note (S304-14 PDF p131; S304:24 PDF p149): semi-solid
            # units use the effective cross-sectional area with the f'm of the
            # "Solid units or grouted hollow units" column. With full mortar
            # bedding the bedded area is the unit net area, Ae = fraction x lw x t
            # (7.3, PDF p50 / 8.3, PDF p58). Ungrouted, so gamma_g = min(Ae/Ag,
            # 0.5) below (7.10.2.1 b), PDF p56 / 8.10.2.1 b), PDF p63).
            discrete_segments = (
                Segment(0.0, wall.length, wall.unit_solid_fraction * wall.thickness, fm_grouted, False),
            )
        else:
            # Fully grouted hollow or full solid units: whole thickness, solid /
            # grouted f'm, gamma_g = 1 (7.10.2.1 a) / 8.10.2.1 a)).
            discrete_segments = (
                Segment(0.0, wall.length, wall.thickness, fm_grouted, True),
            )

    discrete_area = sum(
        (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments
    )
    discrete_weighted_fm = sum(
        s.fm * (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments
    ) / discrete_area
    selected_method = method or (
        "Smeared" if wall.partial_grout_method == "Smeared" else "Discrete"
    )
    if wall.wall_type == "Partially grouted reinforced masonry" and selected_method == "Smeared":
        segments = (
            Segment(
                0.0,
                wall.length,
                discrete_area / wall.length,
                discrete_weighted_fm,
                False,
            ),
        )
    else:
        segments = discrete_segments

    area = sum((s.x1 - s.x0) * s.effective_thickness for s in segments)
    weighted_fm = sum(
        s.fm * (s.x1 - s.x0) * s.effective_thickness for s in segments
    ) / area
    centroid = sum(
        (s.x0 + s.x1) / 2.0 * (s.x1 - s.x0) * s.effective_thickness
        for s in segments
    ) / area
    inertia = sum(
        s.effective_thickness
        * (
            (s.x1 - s.x0) ** 3 / 12.0
            + (s.x1 - s.x0) * ((s.x0 + s.x1) / 2.0 - centroid) ** 2
        )
        for s in segments
    )
    section_modulus = inertia / max(centroid, wall.length - centroid)
    grouted_area = sum(
        (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments if s.grouted
    )
    grouted_length = sum(
        s.x1 - s.x0 for s in discrete_segments if s.grouted
    )
    gross_area = wall.length * wall.thickness
    grout_fraction = grouted_area / area
    fully_grouted = grouted_length >= wall.length - 1.0e-8
    gamma_g = 1.0 if fully_grouted else min(area / gross_area, 0.5)
    bar_spacing = (
        (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
        if positions
        else None
    )
    return SectionProperties(
        area=area,
        gross_area=gross_area,
        centroid=centroid,
        inertia=inertia,
        section_modulus=section_modulus,
        weighted_fm=weighted_fm,
        grout_fraction=grout_fraction,
        grouted_length_fraction=grouted_length / wall.length,
        gamma_g=gamma_g,
        bar_positions=positions,
        bar_spacing=bar_spacing,
        fm_ungrouted=fm_ungrouted,
        fm_grouted=fm_grouted,
        ft=_flexural_tensile_strength(wall),
        segments=segments,
        face_shell_thickness=tf,
        face_shell_source=tf_source,
        face_shell_declared=tf_declared,
    )


def _flexural_tensile_strength(wall: WallInput) -> float:
    """ft normal to the bed joints at the checked section, MPa (audit A4, ERV-3).

    Zero where a flashing goes through the wall, as no test value is taken
    (S304-14 5.2.1(a), PDF p47; S304:24 6.2.1 a), PDF p54); this also
    overrides the free-standing limit. Free-standing cantilever walls: 0.1 MPa
    (Table 5 Note 1, PDF p132 / p150). Otherwise Table 5.
    """
    if wall.flashing_at_section:
        return 0.0
    if wall.free_standing:
        return 0.1
    return _FT_TABLE[wall.unreinforced_condition][wall.mortar_type]


def _ft_basis(wall: WallInput) -> str:
    if wall.flashing_at_section:
        text = "0: a flashing goes through the wall at the checked section (no test value)"
    elif wall.free_standing:
        text = "free-standing cantilever wall: limited to 0.1 MPa"
    else:
        row = ("Grouted hollow block and brick" if wall.unreinforced_condition == URM_GROUTED
               else "Concrete brick and block")
        text = f"Table 5, normal to the bed joints, {row}, {wall.mortar_type}"
    if wall.wall_type != "Unreinforced masonry":
        text += " (not used in reinforced flexure)"
    return text


def _ft_clause(wall: WallInput) -> str:
    if wall.flashing_at_section:
        return _edition_clause(wall, "5.2.1(a)", "6.2.1 a)")
    return "Table 5 Note 1" if wall.free_standing else "Table 5"


def _seismic_provisions_apply(wall: WallInput) -> bool | None:
    """G9 (A1): whether the hazard-triggered rules apply; None if not stated.

    S304-14: URM limit 4.5.1 (PDF p39) and 16.2.1 (p115), minimum seismic
    reinforcement 16.4.5.1 (p117): IEFaSa(0.2) >= 0.35. S304:24: 5.5.1 (p45),
    17.2.1 (p132), 17.4.5.1 (p135): Seismic Category SC3 or SC4.
    """
    if wall.edition == "S304-14":
        return None if wall.ie_fa_sa02 is None else wall.ie_fa_sa02 >= 0.35
    return None if wall.seismic_category is None else wall.seismic_category in ("SC3", "SC4")


def _seismic_high_hazard(wall: WallInput) -> bool | None:
    """The upper hazard band of 16.5.2(b) and 12.2.5 (IEFaSa(0.2) >= 0.75; S304-14
    PDF p118, p98) / 17.5.2 b) and 13.2.5 (SC4; S304:24 PDF p136, p114); None if
    not stated."""
    if wall.edition == "S304-14":
        return None if wall.ie_fa_sa02 is None else wall.ie_fa_sa02 >= 0.75
    return None if wall.seismic_category is None else wall.seismic_category == "SC4"


def _seismic_basis(wall: WallInput) -> str:
    if wall.edition == "S304-14":
        return "IEFaSa(0.2) not stated" if wall.ie_fa_sa02 is None else f"IEFaSa(0.2) = {wall.ie_fa_sa02:.3f}"
    return "Seismic Category not stated" if wall.seismic_category is None else f"Seismic Category {wall.seismic_category}"


def _tie_joint_limit(wall: WallInput) -> float:
    """12.1.4 (S304-14 PDF p97) / 13.1.4 (S304:24 PDF p114), applied to ties in
    mortar joints by 12.2.5 / 13.2.5: d <= the lesser of half the joint and 5 mm."""
    return min(5.0, wall.mortar_joint_thickness / 2.0)


def _tie_location_ok(wall: WallInput) -> bool:
    """G9 (A11): ties in grout always qualify by location. Ties in mortar joints
    need 3.0 <= d <= min(joint / 2, 5) (12.1.4 / 13.1.4) and are not permitted
    where IEFaSa(0.2) >= 0.75 (12.2.5, PDF p98) / in SC4 (13.2.5, PDF p114);
    with the hazard not stated they are not credited (ip.tie_location)."""
    if not wall.ties_in_mortar_joints:
        return True
    if _seismic_high_hazard(wall) is not False:
        return False
    return 3.0 <= wall.tie_diameter <= _tie_joint_limit(wall) + 1.0e-9


def _ties_qualify(wall: WallInput) -> bool:
    return (
        wall.compression_reinforcement_tied
        and wall.tie_arrangement_confirmed
        and wall.tie_diameter >= 3.65
        and wall.tie_spacing <= min(16.0 * BAR_PROPERTIES[wall.bar_size][1], 48.0 * wall.tie_diameter, wall.thickness)
        and _tie_location_ok(wall)
    )


def ties_qualify(wall: WallInput) -> bool:
    """Public tie-qualification result shared with the out-of-plane adapter.

    Compression reinforcement is credited only when the tie size, spacing,
    arrangement confirmation and location (G9: ties in mortar joints per
    13.2.5 / 13.1.4) satisfy Clause 13.2 (S304-14 Clause 12.2).
    """

    return _ties_qualify(wall)


def _axial_cap(wall: WallInput, section: SectionProperties) -> float:
    compression = sum(
        0.85 * PHI_M * s.fm * (s.x1 - s.x0) * s.effective_thickness
        for s in section.segments
    )
    if _ties_qualify(wall) and section.bar_positions:
        steel_area = len(section.bar_positions) * BAR_AREAS[wall.bar_size]
        compression += steel_area * (
            PHI_S * wall.fy - 0.85 * PHI_M * section.fm_grouted
        )
    return 0.80 * compression / 1000.0


def _development_factor(wall: WallInput, section: SectionProperties) -> float:
    """kdev = min(1, available / ld) of the vertical bars at the critical section.

    A bar developed over less than ld is relied on only for the stress it can
    develop, kdev fy, in Mr, Tr and the S304:24 dowel force (register I-13,
    F-047; proportional rule of 12.5.4.4(b) / 13.5.4.4(b) and 11.10.2.6.3(c)).
    """
    if not section.bar_positions:
        return 1.0
    ld = _development_length(wall, section, horizontal=False)
    if ld is None or ld <= 0.0:
        return 1.0
    return min(1.0, wall.available_vertical_development / ld)


def _tension_cap(wall: WallInput, section: SectionProperties) -> float:
    return (
        PHI_S
        * len(section.bar_positions)
        * BAR_AREAS[wall.bar_size]
        * _development_factor(wall, section)
        * wall.fy
        / 1000.0
    )


def _bond_beam_grout(wall: WallInput, section: SectionProperties) -> tuple[float, str | None, str]:
    """(kN, status, text) of the bond-beam course grout above the checked section (F-042).

    A bond beam is a grouted course (S304-14 2.2; S304:24 3.1); each declared
    course adds grout over the length not already grouted by vertical cells:
    (1 - s_f)(1 - glf) t lw h_course rho_g g, truncated at the checked section
    and at the top of the wall. status: None (not applicable), "declared" or
    "undeclared" (no default course height: the grout is not added).
    """
    if (wall.horizontal_reinforcement_type != "Bond beam bars" or wall.horizontal_reinforcement_area <= 0.0
            or (wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID)
            or wall.unit_solid_fraction == 1.0 or section.grouted_length_fraction >= 1.0 - 1.0e-8):
        return 0.0, None, ""
    levels, course = wall.bond_beam_levels_above_section, wall.bond_beam_course_height
    if levels is None or course is None:
        return 0.0, "undeclared", ("bond beams on a wall with ungrouted cells: declare the bond-beam courses above the "
                                   "section (bond_beam_levels_above_section) and their course height "
                                   "(bond_beam_course_height); their grout is not included")
    height = wall.height if wall.height_above_section is None else wall.height_above_section
    if isinstance(levels, int):
        grouted_height = min(levels * course, height)
        layout = f"{levels} courses x {course:g} mm"
    else:
        grouted_height = sum(max(0.0, min(z + course, height) - max(z, 0.0)) for z in levels)
        layout = f"{len(levels)} courses of {course:g} mm at {', '.join(f'{z:g}' for z in levels)} mm above the section"
    volume = (1.0 - wall.unit_solid_fraction) * (1.0 - section.grouted_length_fraction) * wall.thickness \
        * wall.length * grouted_height * 1.0e-9
    weight = volume * wall.grout_density * 9.81 / 1000.0
    return weight, "declared", (f"bond-beam grout {weight:.3f} kN = (1 - s_f)(1 - glf) t lw h rho_g g over "
                                f"{grouted_height:.0f} mm of courses ({layout}; truncated at the section and the top)")


def _wall_self_weight(wall: WallInput, section: SectionProperties) -> float:
    height = wall.height if wall.height_above_section is None else wall.height_above_section
    gross_volume = wall.length * height * wall.thickness * 1.0e-9
    if wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID:
        mass = gross_volume * wall.masonry_density
    else:
        # Hollow, grouted and semi-solid units: unit material by the unit solid
        # fraction (for semi-solid units the declared net-area fraction, A3)
        # plus the grout of the grouted cells (none for semi-solid units).
        unit_mass = gross_volume * wall.unit_solid_fraction * wall.masonry_density
        grout_mass = (
            gross_volume
            * (1.0 - wall.unit_solid_fraction)
            * section.grouted_length_fraction
            * wall.grout_density
        )
        mass = unit_mass + grout_mass
    return mass * 9.81 / 1000.0 + _bond_beam_grout(wall, section)[0]


def wall_self_weight(wall: WallInput) -> float:
    """Physical wall weight above the checked section, in kN, including the
    grout of the declared bond-beam courses (F-042)."""
    return _wall_self_weight(wall, section_properties(wall, "Discrete"))


def wall_weight_between(wall: WallInput, lower_elevation: float, upper_elevation: float) -> WallWeightInterval:
    """Exact physical weight (kN) between absolute elevations in the wall.

    Course elevations remain relative to the checked IP section. The existing
    inventory says nothing about courses below that section. A count describes
    the entire above-section total, but not a proper subinterval of it.
    """
    if any(isinstance(z, bool) or not isinstance(z, (int, float)) or not math.isfinite(z)
           for z in (lower_elevation, upper_elevation)):
        raise CalculationError("Weight interval elevations must be finite numbers.")
    if lower_elevation < -1.0e-9 or upper_elevation > wall.height + 1.0e-9 or lower_elevation > upper_elevation:
        raise CalculationError("Weight interval must be ordered and lie within the total wall height.")
    low, high = max(0.0, lower_elevation), min(wall.height, upper_elevation)
    section = section_properties(wall, "Discrete")
    if high - low <= 1.0e-9:
        return WallWeightInterval(0.0, 0.0, 0.0, low, high)
    solid = wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID
    density = (wall.masonry_density if solid else wall.unit_solid_fraction * wall.masonry_density
               + (1.0 - wall.unit_solid_fraction) * section.grouted_length_fraction * wall.grout_density)
    volume_per_mm = wall.length * wall.thickness * 1.0e-9
    uniform = volume_per_mm * (high - low) * density * 9.81 / 1000.0
    supplemental = (wall.horizontal_reinforcement_type == "Bond beam bars"
                    and wall.horizontal_reinforcement_area > 0.0 and not solid
                    and wall.unit_solid_fraction < 1.0 and section.grouted_length_fraction < 1.0 - 1.0e-8)
    if not supplemental:
        return WallWeightInterval(uniform, uniform, 0.0, low, high)
    height_above = wall.height if wall.height_above_section is None else wall.height_above_section
    section_elevation = wall.height - height_above
    if low < section_elevation - 1.0e-9:
        raise UnsupportedWeightInterval("The bond-beam inventory describes only courses above the checked IP "
                                        "section; weight below that section cannot be reconstructed.")
    levels, course = wall.bond_beam_levels_above_section, wall.bond_beam_course_height
    if levels == 0 or levels == ():
        grouted_height = 0.0
    elif levels is None or course is None:
        raise MissingWeightDeclaration("Declare bond_beam_levels_above_section and bond_beam_course_height "
                                       "to calculate weight between the IP section and OOP station.")
    elif isinstance(levels, int):
        if abs(low - section_elevation) > 1.0e-9 or abs(high - wall.height) > 1.0e-9:
            raise MissingWeightDeclaration("A bond-beam course count cannot locate grout within the wall; "
                                           "supply course elevations or a direct p_station.")
        grouted_height = min(levels * course, height_above)
    else:
        grouted_height = sum(max(0.0, min(section_elevation + z + course, high)
                                  - max(section_elevation + z, low)) for z in levels)
    grout = volume_per_mm * (1.0 - wall.unit_solid_fraction) * (1.0 - section.grouted_length_fraction) \
        * grouted_height * wall.grout_density * 9.81 / 1000.0
    return WallWeightInterval(uniform + grout, uniform, grout, low, high)


PD_REQUIRED = ("case Pd required: 0.9 x counteracting dead load plus the signed lateral axial load of "
               "this case (S304-14 2.3 / 10.10.2.1; S304:24 Clause 3); not supplied, so this check is "
               "not evaluated (register I-2)")
# G10 (UI M-4): Pd above Pf by more than this (kN, the 0.001 kN precision of the
# case table) makes ip.case_pd_above_pf INCOMPLETE.
PD_ABOVE_PF_TOLERANCE = 1.0e-3


def _pd(wall: WallInput) -> tuple[float | None, bool, str]:
    """(signed case Pd in kN or None, supplied, basis). No fallback: the engine
    cannot know the case's lateral axial load (register I-2)."""
    if wall.dead_load_compression is None:
        return None, False, "not supplied"
    return wall.dead_load_compression, True, wall.pd_basis or "supplied case Pd"


def _pd_used(wall: WallInput, pd: float | None) -> float | None:
    """Pd in the checks = min(Pd_case, Pf), in kN (G11, L-2, ND-2; register I-3).

    Pd is the "axial compressive load on the section under consideration, based
    on 0.9 times dead load" (S304-14 2.3 / 10.10.2.1, PDF p32 / p80; S304:24
    Clause 3, PDF p38), so it cannot exceed the whole factored axial load Pf of
    the case, and under net tension it is not compressive. A larger supplied Pd
    (an uplift left out of the case composition) is limited to Pf in the 0.25 Pd
    term of Vm, the S304:24 partially grouted beta and the sliding force C;
    ip.case_pd_above_pf stays INCOMPLETE until the case inputs agree."""
    if pd is None:
        return None
    return min(pd, wall.factored_axial)


@dataclass(frozen=True)
class DevelopmentLength:
    """One tension development length with its equation terms (F-038, F-074, F-095)."""

    length: float  # ld, mm, not less than 300 mm (12.4.2.1 / 13.4.2.1)
    formula: float  # 12.4.2.3 / 13.4.2.3 value
    table: float | None  # 12.4.2.4 / 13.4.2.4 value; None when its preconditions fail
    dcs: float  # before the (dcs + Ktr) <= 2.5 db cap
    basis: str


def _edition_clause(wall: WallInput, s304_14: str, s304_24: str) -> str:
    return s304_14 if wall.edition == "S304-14" else s304_24


def _ld(
    wall: WallInput,
    *,
    area: float,
    diameter: float,
    fy: float,
    fgr: float,
    dcs: float,
    dcs_text: str,
    clear_cover: float | None,
    clear_spacing: float | None,
    k1: float,
    k2: float,
    k3: float,
    factor_text: str = "",
) -> DevelopmentLength:
    """ld = max(min(equation, table), 300 mm), Ktr = 0 (Av alone does not
    establish Atr or n across a bond-splitting plane). factor_text: the basis
    of k1 / k2, printed after the factors."""
    k12 = min(k1 * k2, 1.7)
    term = min(dcs, 2.5 * diameter)
    formula = 1.15 * k12 * k3 * fy * area / (term * math.sqrt(fgr))
    table: float | None = None
    clause = _edition_clause(wall, "12.4.2.4", "13.4.2.4 / Table 10")
    if clear_cover is None or clear_spacing is None:
        table_text = f"{clause} table route not used (cover and spacing not known)"
    elif clear_cover >= diameter - 1.0e-9 and clear_spacing >= 1.4 * diameter - 1.0e-9:
        coefficient = (TABLE_LD_COEFFICIENT[wall.edition] if clear_spacing >= 2.0 * diameter - 1.0e-9
                       else TABLE_LD_OTHER_CASES)
        table = coefficient * k12 * k3 * fy * diameter / math.sqrt(fgr)
        table_text = f"{clause} table {coefficient:g} k1k2k3 fy db / sqrt(f'gr) = {table:.1f} mm"
    else:
        table_text = (f"{clause} table route not permitted (clear cover {clear_cover:.1f} mm < db or clear spacing "
                      f"{clear_spacing:.1f} mm < 1.4 db)")
    length = max(formula if table is None else min(formula, table), 300.0)
    basis = (f"ld = max(min(1.15 k1k2k3 fy Ab / ((dcs + Ktr) sqrt(f'gr)) = {formula:.1f} mm, {table_text}), 300) "
             f"= {length:.1f} mm; dcs = {dcs:.2f} mm ({dcs_text}); (dcs + Ktr) = {term:.2f} mm (Ktr = 0, cap 2.5 db); "
             f"k1 = {k1:g}, k2 = {k2:g}, k3 = {k3:g}" + (f" ({factor_text})" if factor_text else "")
             + (f", k1 k2 = {k12:g} (capped at 1.7)" if k1 * k2 > 1.7 + 1.0e-12 else "")
             + f"; f'gr = {fgr:g} MPa")
    return DevelopmentLength(length, formula, table, dcs, basis)


def _coating_factor(epoxy: bool, cover: float | None, clear_spacing: float | None,
                    diameter: float) -> tuple[float, str]:
    """(k2, text): S304-14 12.4.2.5(b) (PDF p100) / S304:24 13.4.2.5 b) (PDF p116).

    1.5 for epoxy-coated reinforcement with clear cover < 3 db or clear spacing
    between the bars being developed < 6 db; 1.2 for other epoxy-coated
    reinforcement; 1.0 uncoated. Cover or spacing unknown: 1.5. The cover is
    taken to the same surface as dcs (register I-12)."""
    if not epoxy:
        return 1.0, ""
    if cover is None or clear_spacing is None:
        return 1.5, "epoxy coated; clear cover or spacing not known: k2 = 1.5"
    if cover < 3.0 * diameter - 1.0e-9:
        return 1.5, f"epoxy coated, clear cover {cover:.1f} mm < 3 db = {3.0 * diameter:.1f} mm: k2 = 1.5"
    if clear_spacing < 6.0 * diameter - 1.0e-9:
        return 1.5, (f"epoxy coated, clear spacing {clear_spacing:.1f} mm < 6 db = {6.0 * diameter:.1f} mm: "
                     "k2 = 1.5")
    return 1.2, (f"epoxy coated, clear cover {cover:.1f} mm >= 3 db and clear spacing {clear_spacing:.1f} mm "
                 ">= 6 db: k2 = 1.2")


def _urm_dowels_entered(wall: WallInput) -> bool:
    return wall.wall_type == "Unreinforced masonry" and wall.urm_dowel_count > 0


def _urm_dowel_ld(wall: WallInput) -> DevelopmentLength:
    """ld of the base dowels of an unreinforced wall (audit B3, ER-6).

    Same equation as the wall bars (12.4.2.3 / 13.4.2.3, not less than 300 mm).
    The dowel positions are not entered: one dowel per grouted cell, centred in
    the cell, is taken. The end distance and 2s/3 then do not limit dcs (an end
    cell centre is about 100 mm from the wall end, and dowels in separate cells
    are about 200 mm or more apart, 2s/3 >= 133 mm; both exceed the 2.5 db cap
    of 25M, 63 mm), and the table route of 12.4.2.4 / 13.4.2.4 is not used
    because the clear spacing of the dowels is not known.
    """
    area, diameter = BAR_PROPERTIES[wall.bar_size]
    if wall.edition == "S304:24":
        dcs = wall.thickness / 2.0
        cover = dcs - diameter / 2.0
        text = ("S304:24 3.2 dcs: outside masonry surface, t/2 for a dowel centred in the wall; unreinforced-wall base "
                "dowels, one per grouted cell (positions not entered: end distance and 2s/3 not limiting; register I-12)")
    else:
        cell = wall.least_clear_cell_dimension
        dcs = min(cell / 2.0, wall.thickness / 2.0)
        cover = (cell - diameter) / 2.0
        text = ("S304-14 12.4.2.3 'closest masonry surface' read as the grouted-cell wall: min(least clear cell / 2, "
                "t/2); unreinforced-wall base dowels, one per grouted cell (positions not entered: end distance and "
                "2s/3 not limiting; provisional, register I-12)")
    # k2 for epoxy-coated dowels: the clear spacing is not known, so 1.5.
    k2, k2_text = _coating_factor(wall.epoxy_coated_vertical_bars, cover, None, diameter)
    k3 = 1.0 if wall.bar_size == "25M" else 0.8
    return _ld(wall, area=area, diameter=diameter, fy=wall.fy, fgr=wall.in_situ_grout_strength, dcs=dcs,
               dcs_text=text, clear_cover=cover, clear_spacing=None, k1=1.0, k2=k2, k3=k3, factor_text=k2_text)


def _vertical_ld(wall: WallInput, section: SectionProperties) -> DevelopmentLength | None:
    if not section.bar_positions:
        # Unreinforced walls: only base dowels, if entered (B3).
        return _urm_dowel_ld(wall) if _urm_dowels_entered(wall) else None
    area, diameter = BAR_PROPERTIES[wall.bar_size]
    spacing = section.bar_spacing or wall.length
    if wall.edition == "S304:24":
        # Clause 3 dcs: distance from the outside masonry surface (the wall face
        # for the centred bar, or the wall end) to the bar centre, and 2s/3.
        face = min(wall.thickness / 2.0, wall.end_bar_distance)
        dcs = min(face, 2.0 * spacing / 3.0)
        cover = face - diameter / 2.0
        text = ("S304:24 3.2 dcs: outside masonry surface, min(t/2 for the centred bar, end distance e), and 2s/3; "
                "clear cover to the same surface (register I-12)")
    else:
        cell = wall.least_clear_cell_dimension
        face = min(cell / 2.0, wall.thickness / 2.0, wall.end_bar_distance)
        dcs = min(face, 2.0 * spacing / 3.0)
        cover = face - diameter / 2.0
        text = ("S304-14 12.4.2.3 'closest masonry surface' read as the grouted-cell wall: min(least clear cell / 2, "
                "t/2, e, 2s/3); clear cover to the nearest of those physical surfaces "
                "(provisional, register I-12)")
    clear_spacing = spacing - diameter
    k2, k2_text = _coating_factor(wall.epoxy_coated_vertical_bars, cover, clear_spacing, diameter)
    k3 = 1.0 if wall.bar_size == "25M" else 0.8
    return _ld(wall, area=area, diameter=diameter, fy=wall.fy, fgr=wall.in_situ_grout_strength, dcs=dcs,
               dcs_text=text, clear_cover=cover, clear_spacing=clear_spacing, k1=1.0, k2=k2, k3=k3,
               factor_text=k2_text)


def _bond_beam_group(wall: WallInput) -> tuple[float, float | None]:
    """(offset of the outer bars from the wall centreline, width of the bar group) in mm (ERV-2).

    Two or more bars in one bond beam sit side by side across the thickness at
    their declared c/c pitch, the group centred in the wall: the outer bars are
    (n - 1) pitch / 2 off the centreline, and the group is (n - 1) pitch + db
    wide. One bar, or an undeclared layout: (0, None)."""
    count, clear = wall.bars_per_bond_beam, wall.bond_beam_bar_clear_spacing
    if wall.horizontal_reinforcement_type != "Bond beam bars" or count is None or count < 2 or clear is None:
        return 0.0, None
    diameter = BAR_PROPERTIES[wall.horizontal_bar_size][1]
    pitch = clear + diameter
    return (count - 1) * pitch / 2.0, (count - 1) * pitch + diameter


def _bond_beam_layout(wall: WallInput) -> tuple[int | None, float | None, str]:
    """(bars per bond beam, c/c spacing of the bars being developed, text) (F-074).

    One bar per level develops against the level pitch; two or more bars in
    one bond beam develop against their own c/c spacing inside the beam
    (dcs(b) = 2/3 of it). Course spacing is never used as bar spacing for 2+
    bars; without the declaration the spacing is None (not credited). A bar
    group wider than the least clear cell does not fit (ERV-2): None.
    """
    area, diameter = BAR_PROPERTIES[wall.horizontal_bar_size]
    count = wall.bars_per_bond_beam
    if count is None:
        if wall.horizontal_reinforcement_area > area * (1.0 + 1.0e-6):
            return None, None, (f"Av = {wall.horizontal_reinforcement_area:.1f} mm2 > Ab = {area:.0f} mm2 per level and "
                                "bars per bond beam not declared: the spacing of the bars inside the beam is unknown")
        count = 1
    if count == 1:
        return 1, wall.horizontal_reinforcement_spacing, "one bar per bond beam: s = bond-beam level pitch"
    if wall.bond_beam_bar_clear_spacing is None:
        return count, None, (f"{count} bars per bond beam and their clear spacing inside the beam not declared "
                             "(bond_beam_bar_clear_spacing)")
    pitch = wall.bond_beam_bar_clear_spacing + diameter
    offset, width = _bond_beam_group(wall)
    cell = wall.least_clear_cell_dimension
    if width is not None and cell is not None and width > cell + 1.0e-9:
        return count, None, (f"{count} bars per bond beam at {pitch:.1f} mm c/c: the bar group (n - 1) pitch + db = "
                             f"{width:.1f} mm is wider than the least clear cell {cell:.1f} mm, so the bars do not fit "
                             "(ERV-2)")
    return count, pitch, (f"{count} bars per bond beam at {pitch:.1f} mm c/c (clear spacing "
                          f"{wall.bond_beam_bar_clear_spacing:g} mm + db); the group is centred in the wall, outer "
                          f"bars {offset:.1f} mm off the centreline (ERV-2)")


def _bond_beam_ld(wall: WallInput) -> DevelopmentLength | None:
    if wall.horizontal_reinforcement_type != "Bond beam bars" or wall.horizontal_reinforcement_area <= 0.0:
        return None
    _, spacing, layout = _bond_beam_layout(wall)
    if spacing is None:
        return None
    area, diameter = BAR_PROPERTIES[wall.horizontal_bar_size]
    # ERV-2: an outer bar of a group sits (n - 1) pitch / 2 off the centreline,
    # that much closer to the masonry surface than a centred bar (0 for one bar).
    offset, _ = _bond_beam_group(wall)
    if wall.edition == "S304:24":
        face = wall.thickness / 2.0 - offset
        dcs = min(face, 2.0 * spacing / 3.0)
        cover = face - diameter / 2.0
        text = (f"S304:24 3.2 dcs: outside masonry surface, t/2 - {offset:g} mm for the outer bar, and 2s/3; {layout}; "
                "clear cover to the same surface (register I-12)")
    else:
        cell = wall.least_clear_cell_dimension
        face = min(cell / 2.0, wall.thickness / 2.0) - offset
        dcs = min(face, 2.0 * spacing / 3.0)
        cover = face - diameter / 2.0
        text = (f"S304-14 grouted-cell wall reading: min(least clear cell / 2, t/2) - {offset:g} mm for the outer bar, "
                f"and 2s/3; {layout}; clear cover to the same surface (provisional, register I-12)")
    k1 = 1.0 if wall.horizontal_top_bar is False else 1.3
    k2, k2_text = _coating_factor(wall.epoxy_coated_horizontal_bars, cover, spacing - diameter, diameter)
    k3 = 1.0 if wall.horizontal_bar_size == "25M" else 0.8
    return _ld(wall, area=area, diameter=diameter, fy=wall.horizontal_fy, fgr=wall.in_situ_grout_strength, dcs=dcs,
               dcs_text=text, clear_cover=cover, clear_spacing=spacing - diameter, k1=k1, k2=k2, k3=k3,
               factor_text=k2_text)


def _joint_wire_fgr(wall: WallInput) -> float | None:
    """f'gr for wire in mortar: 10 MPa for Type S (12.4.1.3 / 13.4.1.3), else declared."""
    return JOINT_WIRE_MORTAR_FGR if wall.mortar_type == "Type S" else wall.joint_reinforcement_fgr


def _joint_wire_ld(wall: WallInput) -> DevelopmentLength | None:
    """Joint wire in mortar (F-095; G6, A10, ER-2).

    12.4.2.3 / 13.4.2.3 (S304-14 PDF p99; S304:24 PDF p115) with Ab = pi d^2 / 4,
    k1 = 1.0 (no grout cast below a wire in a bed joint), k2 = 1.0, k3 = 0.8
    (deformed wire), Ktr = 0, and f'gr = 10 MPa for Type S mortar (12.4.1.3 /
    13.4.1.3, which name both 12.4.2.3 and 12.4.2.4) or the declared value for
    Type N. The side wires lie on the mortar-bedded face shells: dcs = the
    smaller of tf/2 (wire centred on the face shell, to the outside surface)
    and 2/3 of the side-wire spacing t - tf, capped at 2.5 db; clear cover
    tf/2 - db/2 and clear spacing t - tf - db to the same surfaces, so the
    table route applies where its conditions hold, as for bars (P2). Not less
    than 300 mm (12.4.2.1 / 13.4.2.1). Smooth wire: 2.0 x that length (12.4.2.2 /
    13.4.2.2). Replaces PR #1's fixed 2.5 db term (F-095), which stays only where
    no face shell is declared or tabulated for the thickness."""
    if wall.horizontal_reinforcement_type != "Joint reinforcement" or wall.horizontal_reinforcement_area <= 0.0:
        return None
    fgr = _joint_wire_fgr(wall)
    if fgr is None:
        return None
    diameter = wall.joint_wire_diameter
    source = ("Type S mortar, 12.4.1.3" if wall.edition == "S304-14" else "Type S mortar, 13.4.1.3") \
        if wall.mortar_type == "Type S" else "declared in-mortar value for Type N mortar"
    tf = _reference_bedded_tf(wall)
    if tf is None:
        # No declared or reference face shell (thickness outside the table):
        # PR #1's reading, (dcs + Ktr) at the 2.5 db cap, without the table route.
        deformed = _ld(wall, area=math.pi * diameter ** 2 / 4.0, diameter=diameter, fy=wall.horizontal_fy, fgr=fgr,
                       dcs=2.5 * diameter,
                       dcs_text=(f"face shell not known: (dcs + Ktr) taken at the 2.5 db cap, no table route; f'gr "
                                 f"from {source}"),
                       clear_cover=None, clear_spacing=None, k1=1.0, k2=1.0, k3=0.8)
    else:
        side_spacing = wall.thickness - tf
        dcs = min(tf / 2.0, 2.0 * side_spacing / 3.0)
        tf_text = ("declared mortar-bedded" if wall.face_shell_thickness is not None
                   else "reference mortar-bedded (unverified, register I-14)")
        deformed = _ld(wall, area=math.pi * diameter ** 2 / 4.0, diameter=diameter, fy=wall.horizontal_fy, fgr=fgr,
                       dcs=dcs, dcs_text=(f"side wires on the face shells: min(tf/2, 2(t - tf)/3) with tf = {tf:g} mm "
                                          f"({tf_text} face shell); f'gr from {source}"),
                       clear_cover=tf / 2.0 - diameter / 2.0, clear_spacing=side_spacing - diameter,
                       k1=1.0, k2=1.0, k3=0.8)
    if wall.joint_wire_deformed:
        return replace(deformed, basis=f"deformed (knurled) wire: {deformed.basis}")
    smooth = 2.0 * deformed.length
    clause = _edition_clause(wall, "12.4.2.2", "13.4.2.2")
    return replace(deformed, length=smooth,
                   basis=f"smooth wire: 2.0 x the deformed-wire ld ({clause}) = 2.0 x {deformed.length:.1f} = "
                         f"{smooth:.1f} mm; deformed-wire {deformed.basis}")


def _joint_wire_lap(wall: WallInput) -> tuple[float | None, str]:
    """(Class B lap of the joint wire in mm, basis) (G6, A10, ER-2).

    Wire counts as horizontal reinforcement only where continuous and spliced
    with a Class B lap (S304-14 10.15.3, PDF p85; S304:24 11.15.3, PDF p102):
    max(300 mm, 1.3 ld) (12.5.4.2, PDF p105 / 13.5.4.2, PDF p122), ld already
    not less than 300 mm. None where ld cannot be formed (Type N mortar with no
    declared f'gr)."""
    ld = _joint_wire_ld(wall)
    if ld is None:
        return None, (f"Type N mortar: the in-mortar f'gr for wire is given only for Type S mortar "
                      f"({_edition_clause(wall, '12.4.1.3', '13.4.1.3')}); declare joint_reinforcement_fgr")
    lap = max(300.0, 1.3 * ld.length)
    return lap, (f"Class B lap max(300, 1.3 ld) = max(300, 1.3 x {ld.length:.1f}) = {lap:.1f} mm "
                 f"({_edition_clause(wall, '10.15.3; 12.5.4.2', '11.15.3; 13.5.4.2')}); "
                 f"{'deformed (knurled)' if wall.joint_wire_deformed else 'smooth'} wire")


def _wire_fy_check(wall: WallInput, add: Callable[..., None]) -> None:
    """Numeric check of the design yield strength of joint wire (G6, A9, ER-2, ND-M2).

    S304-14 5.5 (PDF p47) / S304:24 6.5 (PDF p54): reinforcing wire as specified
    in CSA G30.3; the Note gives its minimum yield strength, 485 MPa. Applies in
    every wall type with joint reinforcement entered."""
    add(
        wall.horizontal_fy <= WIRE_FY_G30_3 + 1.0e-9,
        "Joint-reinforcement yield strength",
        f"Wire fy = {wall.horizontal_fy:g} MPa; the minimum yield strength of CSA G30.3 wire is "
        f"{WIRE_FY_G30_3:g} MPa (Note to {_edition_clause(wall, '5.5', '6.5')}), so a larger design value is not "
        "supported.",
        _edition_clause(wall, "5.5", "6.5"),
        check_id="ip.joint_reinforcement_yield_strength",
        kind="numeric",
        demand=wall.horizontal_fy,
        limit=WIRE_FY_G30_3,
        units="MPa",
        comparison="<=",
        tolerance=1e-9,
    )


def _compression_development(wall: WallInput) -> tuple[float, str]:
    """ld of the tied vertical bars in compression and its basis (G6, A8).

    S304-14 12.4.3.1-12.4.3.2 (PDF p100) / S304:24 13.4.3.1-13.4.3.2 (PDF p116):
    ldb = 0.24 db fy / sqrt(f'gr), not less than 0.044 db fy; ld not less than
    200 mm. The 12.4.3.3 / 13.4.3.3 excess-steel reduction is not taken
    (conservative). Required on each side of the section where the bars are
    credited in compression (12.4.1.1 / 13.4.1.1)."""
    diameter = BAR_PROPERTIES[wall.bar_size][1]
    root = 0.24 * diameter * wall.fy / math.sqrt(wall.in_situ_grout_strength)
    floor = 0.044 * diameter * wall.fy
    length = max(root, floor, 200.0)
    return length, (f"ld = max(0.24 db fy / sqrt(f'gr) = {root:.1f}, 0.044 db fy = {floor:.1f}, 200) = {length:.1f} mm "
                    f"({_edition_clause(wall, '12.4.3.1-12.4.3.2', '13.4.3.1-13.4.3.2')}; no excess-steel reduction)")


def _compression_tie_area(wall: WallInput) -> tuple[float | None, float]:
    """(effective area of the tie legs perpendicular to t, 0.0015 t s) in mm2 (ER-10).
    None when the number of legs is not entered."""
    needed = 0.0015 * wall.thickness * wall.tie_spacing
    legs = wall.tie_legs_perpendicular_to_t
    if legs is None:
        return None, needed
    return legs * math.pi * wall.tie_diameter ** 2 / 4.0, needed


def _compression_lap(wall: WallInput) -> tuple[float, bool, str]:
    """(compression lap in mm, 0.83 applied, basis) (G6, A8, ER-10).

    S304-14 12.5.5.1 (PDF p105) / S304:24 13.5.5.1 (PDF p122): not less than
    0.073 fy db, (0.133 fy - 24) db for fy > 400 MPa, or 300 mm. 12.5.5.4 /
    13.5.5.4 (PDF p105 / p123): in tied compression members, where the tie legs
    perpendicular to t throughout the lap have an effective area of at least
    0.0015 t s, the 12.5.5.1 / 13.5.5.1 length may be multiplied by 0.83; as
    printed it multiplies that length with its 300 mm floor (the tension lap,
    not less than 300 mm, still applies)."""
    diameter = BAR_PROPERTIES[wall.bar_size][1]
    if wall.fy <= 400.0:
        basic, basic_text = 0.073 * wall.fy * diameter, "0.073 fy db"
    else:
        basic, basic_text = (0.133 * wall.fy - 24.0) * diameter, "(0.133 fy - 24) db"
    lap = max(basic, 300.0)
    clause = _edition_clause(wall, "12.5.5.1", "13.5.5.1")
    factor_clause = _edition_clause(wall, "12.5.5.4", "13.5.5.4")
    text = f"max({basic_text} = {basic:.1f}, 300) = {lap:.1f} mm ({clause})"
    area, needed = _compression_tie_area(wall)
    if area is None:
        return lap, False, (text + f"; tie legs perpendicular to t not entered, so the 0.83 factor of {factor_clause} "
                                   "is not applied")
    legs = wall.tie_legs_perpendicular_to_t
    if area >= needed - 1.0e-9:
        return 0.83 * lap, True, (text + f" x 0.83 = {0.83 * lap:.1f} mm ({factor_clause}: {legs} tie legs = "
                                         f"{area:.1f} mm2 >= 0.0015 t s = {needed:.1f} mm2)")
    return lap, False, (text + f"; {legs} tie legs = {area:.1f} mm2 < 0.0015 t s = {needed:.1f} mm2, so no 0.83 factor "
                               f"({factor_clause})")


def _development_length(
    wall: WallInput,
    section: SectionProperties,
    *,
    horizontal: bool,
) -> float | None:
    """ld in mm of the vertical bars, or of the horizontal steel (bond-beam bars
    or joint wire); None when not applicable or not computable."""
    if not horizontal:
        result = _vertical_ld(wall, section)
    elif wall.horizontal_reinforcement_type == "Bond beam bars":
        result = _bond_beam_ld(wall)
    else:
        result = _joint_wire_ld(wall)
    return None if result is None else result.length


def _detailing_result(
    wall: WallInput,
    section: SectionProperties,
) -> DetailingResult:
    vertical = _vertical_ld(wall, section)
    vertical_ld = vertical.length if vertical is not None else 0.0
    if wall.horizontal_reinforcement_type == "Bond beam bars":
        horizontal = _bond_beam_ld(wall)
    else:
        horizontal = _joint_wire_ld(wall)
    _, vertical_diameter = BAR_PROPERTIES[wall.bar_size]
    # G6 (A8): credited tied compression steel (Pr,max and the P-M curve) is
    # also developed (12.4.1.1, 12.4.3 / 13.4.1.1, 13.4.3) and spliced (12.5.5 /
    # 13.5.5) in compression.
    compression = bool(section.bar_positions) and _ties_qualify(wall)
    compression_ld = _compression_development(wall)[0] if compression else None
    lap_required = None
    tension_lap: float | None = None
    compression_lap: float | None = None
    confined: bool | None = None
    lap_basis = ""
    if wall.splice_present:
        # Class A length (1.0 ld) only when its eligibility is confirmed;
        # otherwise the Class B length 1.3 ld.
        class_a = wall.splice_class == "A" and wall.class_a_splice_confirmed
        tension_lap = max(300.0, vertical_ld * (1.0 if class_a else 1.3))
        lap_required = tension_lap
        lap_basis = (f"tension lap max(300, {'1.0' if class_a else '1.3'} ld) = {tension_lap:.1f} mm "
                     f"({_edition_clause(wall, '12.5.4.2', '13.5.4.2')})")
        if compression:
            # The lap is also a compression lap (12.5.5.1 / 13.5.5.1), x 0.83
            # where the tie legs perpendicular to t give 0.0015 t s (12.5.5.4 /
            # 13.5.5.4; ER-10, formerly never applied).
            compression_lap, confined, compression_text = _compression_lap(wall)
            lap_required = max(tension_lap, compression_lap)
            governing = "compression lap governs" if compression_lap > tension_lap else "tension lap governs"
            lap_basis += f"; credited tied compression steel: compression lap {compression_text}; {governing}"
    joint_wire = _joint_wire_ld(wall) if wall.horizontal_reinforcement_type == "Joint reinforcement" else None
    joint_lap = _joint_wire_lap(wall)[0] if joint_wire is not None else None
    horizontal_diameter = None
    if wall.horizontal_reinforcement_type == "Joint reinforcement":
        horizontal_diameter = wall.joint_wire_diameter
    elif wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_reinforcement_area > 0.0:
        horizontal_diameter = BAR_PROPERTIES[wall.horizontal_bar_size][1]
    extreme_depth = max(section.bar_positions) if section.bar_positions else 0.0
    # G7 (A5): S304-14 12.4.8.4 (PDF p102) / S304:24 13.4.8.4 (PDF p118):
    # continuing bars embedded ld plus the greater of d and 12 db beyond the
    # point where the terminated bars are no longer needed for flexure. ld is
    # the tension ld of the checked bars (continuing bars taken as the same
    # size and fy); d is the depth of the extreme tension bar, as in 12.4.8.3
    # (textbook 7.4.1: "the maximum depth of reinforcement in the wall").
    continuing_embedment = (
        vertical.length + max(extreme_depth, 12.0 * vertical_diameter)
        if not wall.vertical_bars_continuous and wall.wall_type != "Unreinforced masonry"
        and vertical is not None and section.bar_positions
        else None
    )
    return DetailingResult(
        vertical_development_required=vertical_ld,
        horizontal_development_required=None if horizontal is None else horizontal.length,
        lap_required=lap_required,
        termination_extension_required=max(extreme_depth, 12.0 * vertical_diameter),
        vertical_clearance_limit=(wall.least_clear_cell_dimension or 0.0) / 2.0,
        vertical_bar_diameter=vertical_diameter,
        horizontal_bar_diameter=horizontal_diameter,
        vertical_development_basis="" if vertical is None else vertical.basis,
        horizontal_development_basis="" if horizontal is None else horizontal.basis,
        lap_basis=lap_basis,
        vertical_compression_development=compression_ld,
        tension_lap_required=tension_lap,
        compression_lap_required=compression_lap,
        compression_lap_confined=confined,
        joint_wire_development=None if joint_wire is None else joint_wire.length,
        joint_wire_lap_required=joint_lap,
        continuing_embedment_required=continuing_embedment,
        horizontal_hook_development=_hook_development(wall)[0] if _bond_beam_hook_develops_by_ldh(wall) else None,
    )


def _horizontal_spacing_limit(wall: WallInput) -> float:
    """Maximum spacing of horizontal shear reinforcement (S304-14 10.15.1.4(b):
    bond beams min(2400, 0.5 lw); S304:24 11.15.1.4 b): also 0.5 hw; joint
    reinforcement 600 mm)."""
    if wall.horizontal_reinforcement_type == "Bond beam bars":
        limit = min(2400.0, 0.5 * wall.length)
        if wall.edition == "S304:24":
            limit = min(limit, 0.5 * wall.height)
        return limit
    if wall.horizontal_reinforcement_type == "Joint reinforcement":
        return 600.0
    return math.inf


def _bond_beam_hooked_large_bar(wall: WallInput) -> bool:
    """A declared standard hook on 20M or 25M bond-beam bars of a reinforced
    wall, outside 12.4.11.2(a) / 13.4.11.2 a) (15M and smaller; G5 review)."""
    return (wall.horizontal_reinforcement_type == "Bond beam bars" and wall.wall_type != "Unreinforced masonry"
            and wall.bond_beam_anchorage == "standard_hook"
            and wall.horizontal_bar_size not in HOOK_ANCHORED_BAR_SIZES)


def _bond_beam_hook_not_permitted(wall: WallInput) -> bool:
    """S304:24 11.10.2.1 (PDF p95) credits Vs only for steel anchored in
    accordance with Clause 13.4; 13.4.11.2 (PDF p120) allows the hook for 15M
    and smaller bars only, and b) mechanical anchorage otherwise. The 17.7.5 /
    17.8.5.4 / 17.9.5.4 hooks belong to SFRS walls of those classes, which this
    engine does not design (Clause 17 gate). G5 review, reverses ERV-1 for
    S304:24. A rule for Vs only: not used for the head-joint force Ch nor for
    the seismic minimum steel (final review, F4 / F5)."""
    return wall.edition == "S304:24" and _bond_beam_hooked_large_bar(wall)


def _bond_beam_hook_needs_ldh(wall: WallInput) -> bool:
    """S304-14 reading (register I-17, ERV-1): a 20M / 25M bar hooked at the
    wall end of a running-bond wall is accepted as anchored (10.10.2.1 does not
    call up 12.4.11; textbook 7.4.2), but outside 12.4.11 it is a hooked bar in
    tension and needs ldh (12.4.1.1, 12.4.5; G5 review). Stack-pattern head-joint
    steel keeps its straight ld, which is longer than ldh."""
    return (wall.edition == "S304-14" and _bond_beam_hooked_large_bar(wall)
            and wall.bond_pattern != "Stack pattern")


def _bond_beam_hook_develops_by_ldh(wall: WallInput) -> bool:
    """A 20M / 25M bar hooked at the end of a running-bond wall is a deformed bar
    in tension ending in a standard hook, and develops fy over ldh in both
    editions (S304-14 12.4.5.1-12.4.5.3, PDF p100-101; S304:24 13.4.5.1-13.4.5.3,
    PDF p117; the only exception named, 12.4.11 / 13.4.11, is the anchorage of
    shear reinforcement). Used for the seismic minimum horizontal steel (16.4.5.1
    / 17.4.5.1, "detailed to develop the specified yield strength ... according
    to Clause 12 / 13"; final review F5). Vs has its own rule
    (_bond_beam_hook_needs_ldh, _bond_beam_hook_not_permitted). Stack-pattern
    steel keeps its straight ld, which is longer than ldh."""
    return _bond_beam_hooked_large_bar(wall) and wall.bond_pattern != "Stack pattern"


def _bond_beam_end_anchored(wall: WallInput) -> bool:
    """Bond-beam bars of a reinforced running-bond wall anchored at the wall
    ends with no development length: mechanical anchorage developing fy
    (12.4.11.2(b) / 13.4.11.2 b); 12.4.7.1 / 13.4.7.1) or a standard hook of 90
    degrees or more on 10M / 15M bars (12.4.11.2(a) / 13.4.11.2 a); 12.4.5.1 /
    13.4.5.1 "except as provided in" 12.4.11 / 13.4.11). Stack-pattern head-joint
    steel must develop fy on both sides of the joint (S304-14 10.10.4 / 7.10.4,
    PDF p81 / p57; S304:24 11.10.4 / 8.10.4), so it keeps ld (ERV-1, G5 review)."""
    if (wall.horizontal_reinforcement_type != "Bond beam bars" or wall.wall_type == "Unreinforced masonry"
            or wall.bond_pattern == "Stack pattern"):
        return False
    return wall.bond_beam_anchorage == "mechanical" or (
        wall.bond_beam_anchorage == "standard_hook" and wall.horizontal_bar_size in HOOK_ANCHORED_BAR_SIZES)


def _hook_development(wall: WallInput) -> tuple[float, str]:
    """(ldh in mm, basis) of a hooked bond-beam bar in tension (G5 review): S304-14
    12.4.5.1-12.4.5.3 (PDF p100-101) / S304:24 13.4.5.1-13.4.5.3 (PDF p117).
    lhb = 100 db / sqrt(f'gr) for fy = 400 MPa, times (a) fy/400, (b) 0.7 and
    (c) 0.8 where declared, (e) 1.2 for epoxy-coated bars; (d) As,req/As,prov is
    not taken because Vs and the seismic minimum need fy developed; ldh not less
    than 8 db or 150 mm."""
    diameter = BAR_PROPERTIES[wall.horizontal_bar_size][1]
    fgr = wall.in_situ_grout_strength
    basic = 100.0 * diameter / math.sqrt(fgr)
    letter = (lambda item: f"({item})") if wall.edition == "S304-14" else (lambda item: f"{item})")
    factor, parts = 1.0, []
    if abs(wall.horizontal_fy - 400.0) > 1.0e-9:
        factor *= wall.horizontal_fy / 400.0
        parts.append(f"{letter('a')} fy/400 = {wall.horizontal_fy / 400.0:.3f}")
    if wall.hook_cover_factor_declared:
        factor *= 0.7
        parts.append(f"{letter('b')} 0.7 (side cover >= 60 mm, extension cover >= 50 mm, declared)")
    if wall.hook_ties_factor_declared:
        factor *= 0.8
        parts.append(f"{letter('c')} 0.8 (hook enclosed by 3 ties at <= 3 db, declared)")
    if wall.epoxy_coated_horizontal_bars:
        factor *= 1.2
        parts.append(f"{letter('e')} 1.2 (epoxy coated)")
    floor = max(8.0 * diameter, 150.0)
    ldh = max(basic * factor, floor)
    clause = _edition_clause(wall, "12.4.5", "13.4.5")
    return ldh, (f"ldh = max(lhb x factors, 8 db, 150) = max(100 db / sqrt(f'gr) = 100 x {diameter:g} / sqrt({fgr:g}) "
                 f"= {basic:.1f} mm x {factor:.3f}, {floor:.0f}) = {ldh:.1f} mm ({clause}; factors: "
                 + ("; ".join(parts) if parts else f"none applied, {letter('b')} / {letter('c')} not declared")
                 + f"; {letter('d')} not taken, fy is needed)")


def _hook_confinement_note(wall: WallInput) -> str:
    """12.4.5.4 (S304-14 PDF p101) / 13.4.5.4 (S304:24 PDF p117), stated wherever a
    hooked bar is developed by ldh: the covers over the hook are not entered."""
    return (f"{_edition_clause(wall, '12.4.5.4', '13.4.5.4')}: where both the side cover and the top (bottom) cover "
            "over the hook are less than 60 mm, the hook shall be enclosed by at least three ties at <= 3 db, and the "
            "0.8 factor does not apply (covers not entered: the designer's detail)")


def _horizontal_credit(wall: WallInput, section: SectionProperties, *,
                       head_joint: bool = False) -> tuple[float, str]:
    """(Av credited in Vs, basis). Steel spaced beyond the 10.15.1.4 / 11.15.1.4
    limit is not qualifying shear reinforcement (register I-17, F-046); bond-beam
    bars need a declared end anchorage (F-080): mechanical anchorage or a 10M /
    15M hook, which need no length (_bond_beam_end_anchored), an S304-14 20M /
    25M hook with ldh (_bond_beam_hook_needs_ldh); an S304:24 20M / 25M hook does
    not anchor (_bond_beam_hook_not_permitted; G5 review). Otherwise a known
    layout (F-074) and the straight ld; joint wire needs no end anchorage
    (10.15.3 / 11.15.3, ERV-1), only its development length in mortar (F-095)
    and a Class B lap (G6, A10).

    head_joint = True (final review, F2 / F4): the credit of the steel that ties
    the head joints of a stack-pattern wall, whose force is Ch. S304-14 7.10.4
    (PDF p56-57) / 10.10.4 (PDF p81) and S304:24 8.10.4 (PDF p64) / 11.10.4 (PDF
    p98) with Ch in 3.2 (PDF p34) ask for continuous steel detailed to develop
    fy on both sides of the joint, so the two end-anchorage reasons, which come
    from the anchorage of shear reinforcement (12.4.11.2 / 13.4.11.2, PDF p103 /
    p120; 11.10.2.1, PDF p95, for Vs), are left out. Continuity, bar fit and the
    straight ld stay, and so does the 10.15.1.4 / 11.15.1.4 spacing of a
    reinforced wall (open point)."""
    kind = wall.horizontal_reinforcement_type
    area = wall.horizontal_reinforcement_area
    if kind == "None" or area <= 0.0:
        return 0.0, ""
    reasons: list[str] = []
    limit = _horizontal_spacing_limit(wall)
    # B2 / ER-7: 10.15.1.4 / 11.15.1.4 are reinforced-wall rules. In an
    # unreinforced wall only the stack-pattern Ch (head_joint) is used, whose own
    # spacing rule (800 / 400 mm, 7.10.4 / 8.10.4) is the head-joint check.
    if wall.wall_type != "Unreinforced masonry" and wall.horizontal_reinforcement_spacing > limit + 1.0e-8:
        reasons.append(f"s = {wall.horizontal_reinforcement_spacing:.0f} mm exceeds the "
                       f"{_edition_clause(wall, '10.15.1.4(b)', '11.15.1.4 b)')} limit {limit:.0f} mm (register I-17)")
    if not wall.horizontal_continuity_confirmed:
        reasons.append("continuity not confirmed")
    if kind == "Bond beam bars":
        size = wall.horizontal_bar_size
        not_permitted = _bond_beam_hook_not_permitted(wall)
        # Ch needs the ld below on both sides of the joint, not an end anchorage.
        if not head_joint and wall.bond_beam_anchorage is None:
            reasons.append("end anchorage not declared (bond_beam_anchorage)")
        elif not head_joint and not_permitted:
            reasons.append(f"a standard hook does not anchor {size} bars: 13.4.11.2 a) allows it for 15M and smaller "
                           "bars only, so mechanical anchorage is needed (13.4.11.2 b); 11.10.2.1)")
        if _bond_beam_hook_needs_ldh(wall):
            ldh = _hook_development(wall)[0]
            if wall.available_horizontal_development < ldh - 1.0e-8:
                reasons.append(f"available length to the outside of the hook {wall.available_horizontal_development:.0f} "
                               f"mm < ldh {ldh:.1f} mm (12.4.5.1; register I-17)")
        elif not _bond_beam_end_anchored(wall) and not (not_permitted and wall.bond_pattern != "Stack pattern"):
            ld = _bond_beam_ld(wall)
            if ld is None:
                reasons.append(_bond_beam_layout(wall)[2])
            elif wall.available_horizontal_development < ld.length:
                reasons.append(f"available development {wall.available_horizontal_development:.0f} mm < ld "
                               f"{ld.length:.1f} mm ({_edition_clause(wall, '12.4.1.1', '13.4.1.1')})")
        reasons.extend(_bond_beam_fit_reasons(wall))
    elif kind == "Joint reinforcement":
        reasons.extend(_joint_wire_detailing_reasons(wall))
    else:
        return 0.0, ""
    if reasons:
        return 0.0, ("not credited as head-joint steel: " if head_joint else "Vs not credited: ") + "; ".join(reasons)
    return area, f"Av = {area:.1f} mm2 credited at s = {wall.horizontal_reinforcement_spacing:.0f} mm"


def _bond_beam_fit_reasons(wall: WallInput) -> list[str]:
    """Bond-beam bars that are not one bar per level or do not fit the cell (12.1.3 /
    13.1.3; ERV-2), shared by the Vs credit and the seismic area (G9, R1)."""
    size = wall.horizontal_bar_size
    bar_area, diameter = BAR_PROPERTIES[size]
    reasons = []
    if wall.horizontal_reinforcement_area < bar_area:
        reasons.append(f"Av = {wall.horizontal_reinforcement_area:.1f} mm2 is less than one {size} bar")
    if diameter > wall.least_clear_cell_dimension / 2.0:
        reasons.append("bar does not fit the bond-beam space")
    group = _bond_beam_group(wall)[1]
    if group is not None and group > wall.least_clear_cell_dimension + 1.0e-9:
        reasons.append(f"the {wall.bars_per_bond_beam} bars per bond beam ({group:.1f} mm wide) do not fit the "
                       f"least clear cell {wall.least_clear_cell_dimension:.1f} mm (ERV-2)")
    return reasons


def _joint_wire_detailing_reasons(wall: WallInput) -> list[str]:
    """Joint wire outside its own Clause 12 / 13 detailing: size (12.1.4 / 13.1.4),
    development in mortar (F-095) and Class B lap (G6, A10), shared by the Vs
    credit and the seismic area (G9, R1)."""
    reasons = []
    if not 3.0 <= wall.joint_wire_diameter <= min(5.0, wall.mortar_joint_thickness / 2.0):
        reasons.append("wire diameter outside the joint-reinforcement limits")
    ld = _joint_wire_ld(wall)
    if ld is None:
        reasons.append(f"Type N mortar: in-mortar f'gr not declared (joint_reinforcement_fgr; "
                       f"{_edition_clause(wall, '12.4.1.3', '13.4.1.3')})")
    else:
        if wall.available_horizontal_development < ld.length:
            reasons.append(f"available development {wall.available_horizontal_development:.0f} mm < ld "
                           f"{ld.length:.1f} mm")
        # G6 (A10, ER-2): counted only where spliced with a Class B lap
        # (10.15.3 / 11.15.3; 12.5.4.2 / 13.5.4.2).
        lap = _joint_wire_lap(wall)[0]
        lap_clause = _edition_clause(wall, "10.15.3; 12.5.4.2", "11.15.3; 13.5.4.2")
        if wall.provided_wire_lap is None:
            reasons.append(f"wire lap not entered (provided_wire_lap; Class B lap {lap:.1f} mm, {lap_clause})")
        elif wall.provided_wire_lap < lap - 1.0e-8:
            reasons.append(f"wire lap {wall.provided_wire_lap:.0f} mm < Class B lap {lap:.1f} mm ({lap_clause})")
    return reasons


def _horizontal_area_detailed(wall: WallInput) -> tuple[float, str]:
    """G9 (R1): (horizontal area per level counted in the seismic ratio, reason
    when it is not counted).

    16.4.5.1 / 16.4.5.4 (S304-14 PDF p117) and 17.4.5.1 / 17.4.5.4 (S304:24 PDF
    p135-136) ask for steel continuous over the wall length and detailed to
    develop fy at corners and splices to Clause 12 / 13. So the area counts when
    continuity is confirmed and the steel meets its own detailing: bond-beam
    bars developed (end anchorage of _bond_beam_end_anchored, a 20M / 25M hook
    with ldh of 12.4.5 / 13.4.5 in both editions (final review F5), or the
    straight ld) and fitting the cell; joint wire within its
    size limits, developed and lapped (Class B). The 10.15.1.4 / 11.15.1.4
    spacing and the declared shear anchorage of 12.4.11.2 / 13.4.11.2 (PDF
    p103 / p120, "transverse reinforcement provided for shear") are not
    conditions here; they stay with the Vs credit (_horizontal_credit).
    """
    kind = wall.horizontal_reinforcement_type
    area = wall.horizontal_reinforcement_area
    if kind not in ("Bond beam bars", "Joint reinforcement") or area <= 0.0:
        return 0.0, "no horizontal reinforcement entered"
    reasons: list[str] = []
    if not wall.horizontal_continuity_confirmed:
        reasons.append("continuity over the wall length not confirmed")
    if kind == "Bond beam bars":
        if _bond_beam_end_anchored(wall):
            pass
        elif _bond_beam_hook_develops_by_ldh(wall):
            ldh = _hook_development(wall)[0]
            if wall.available_horizontal_development < ldh - 1.0e-8:
                reasons.append(f"available length to the outside of the hook {wall.available_horizontal_development:.0f} "
                               f"mm < ldh {ldh:.1f} mm ({_edition_clause(wall, '12.4.5.1', '13.4.5.1')})")
        else:
            ld = _bond_beam_ld(wall)
            if ld is None:
                reasons.append(_bond_beam_layout(wall)[2])
            elif wall.available_horizontal_development < ld.length:
                reasons.append(f"available development {wall.available_horizontal_development:.0f} mm < ld "
                               f"{ld.length:.1f} mm ({_edition_clause(wall, '12.4.2.3', '13.4.2.3')})")
        reasons.extend(_bond_beam_fit_reasons(wall))
    else:
        reasons.extend(_joint_wire_detailing_reasons(wall))
    return (0.0, "; ".join(reasons)) if reasons else (area, "")


def section_point_at_c(
    wall: WallInput,
    neutral_axis: float,
    section: SectionProperties | None = None,
    *,
    development_factor: float | None = None,
) -> InteractionPoint:
    """Return the strain-compatible strong-axis resistance at one neutral axis.

    Tension bars are stressed to at most kdev fy (register I-13, F-047). For
    squat walls every bar in tension acts at d (10.2.8 / 11.2.8, textbook
    Example 7.1(d), register I-10); S304:24 also limits d to the area centroid
    of the bars in tension (ND-1). The point is flagged invalid when that
    reduced-arm moment is negative; a = beta1 c >= d is only noted (ND-4).
    No eccentricity cap applies to reinforced sections (F-063).
    """

    section = section or section_properties(wall)
    if neutral_axis <= 0.0 or not math.isfinite(neutral_axis):
        raise CalculationError("Neutral-axis depth must be positive and finite.")
    kdev = _development_factor(wall, section) if development_factor is None else development_factor

    compression_force = 0.0
    moment_nmm = 0.0
    for segment in section.segments:
        block_end = min(segment.x1, beta_one(segment.fm) * neutral_axis)
        if block_end <= segment.x0:
            continue
        width = block_end - segment.x0
        force = 0.85 * PHI_M * segment.fm * segment.effective_thickness * width
        x = (segment.x0 + block_end) / 2.0
        compression_force += force
        moment_nmm += force * (section.centroid - x)

    tension: list[tuple[float, float]] = []
    compression_steel_force = 0.0
    compression_steel_moment = 0.0
    bar_area = BAR_AREAS[wall.bar_size]
    tension_stress_limit = kdev * wall.fy
    for position in section.bar_positions:
        strain = EPS_MU * (position - neutral_axis) / neutral_axis
        if strain > 0.0:
            stress = min(tension_stress_limit, E_S * strain)
            force = PHI_S * bar_area * stress
            tension.append((position, force))
        elif _ties_qualify(wall):
            stress = min(wall.fy, E_S * abs(strain))
            force = PHI_S * bar_area * stress
            if position <= beta_one(section.fm_grouted) * neutral_axis:
                force = max(
                    0.0,
                    force - 0.85 * PHI_M * section.fm_grouted * bar_area,
                )
            compression_steel_force += force
            compression_steel_moment += force * (section.centroid - position)

    squat = wall.height / wall.length < 1.0 and bool(tension)
    design_depth: float | None = None
    if squat:
        design_depth = min(0.67 * wall.length, 0.70 * wall.height)
        if wall.edition == "S304:24":
            # S304:24 11.2.8 (PDF p88) and the dew symbol (3.2, PDF p35): the third limit is the
            # distance to the centroid of the reinforcing steel in tension, an area centroid
            # sum(As x) / sum(As). Every vertical bar has the size bar_size, so it is the mean
            # position of the bars in tension (ND-1; replaces the force-weighted resultant of
            # F-068, register I-10).
            tensile_centroid = sum(bar_area * x for x, _ in tension) / (bar_area * len(tension))
            design_depth = min(design_depth, tensile_centroid)

    tension_force = 0.0
    normal_moment = moment_nmm + compression_steel_moment
    reduced_moment = moment_nmm + compression_steel_moment
    for position, force in tension:
        tension_force += force
        normal_moment += force * (position - section.centroid)
        reduced_moment += force * (
            (design_depth if design_depth is not None else position)
            - section.centroid
        )

    moment_nmm = min(normal_moment, reduced_moment) if squat else normal_moment
    axial_force = compression_force + compression_steel_force - tension_force
    branch = "reinforced" if tension else "compression-only"
    valid = True
    note = ""
    if squat:
        assert design_depth is not None
        block = max(beta_one(s.fm) for s in section.segments) * neutral_axis
        if reduced_moment < 0.0:
            valid = False
            note = (f"reduced-arm moment {reduced_moment / 1.0e6:.2f} kN-m < 0 with the tension resultant at "
                    f"d = {design_depth:.0f} mm")
        elif block >= design_depth:
            # S304-14 10.2.8 (PDF p74) and S304:24 11.2.8 (PDF p88) cap the effective depth only;
            # neither limits the compression block, so the point stays valid and is noted (ND-4).
            note = (f"compression block a = beta1 c = {block:.1f} mm >= d = {design_depth:.0f} mm; the clause "
                    "sets no limit on a, so the reduced-arm moment from equilibrium is used")
    return InteractionPoint(
        p=axial_force / 1000.0,
        m=max(moment_nmm, 0.0) / 1_000_000.0,
        c=neutral_axis,
        branch=branch,
        valid=valid,
        reduced_depth=design_depth,
        reduced_moment=reduced_moment / 1_000_000.0 if squat else None,
        note=note,
    )


def _interpolate_point(
    before: InteractionPoint,
    after: InteractionPoint,
    target_p: float,
    branch: str | None = None,
) -> InteractionPoint:
    fraction = (target_p - before.p) / (after.p - before.p)
    c = None
    if before.c is not None and after.c is not None:
        c = before.c + fraction * (after.c - before.c)
    return InteractionPoint(
        p=target_p,
        m=before.m + fraction * (after.m - before.m),
        c=c,
        branch=branch or before.branch,
        valid=before.valid and after.valid,
    )


def _reinforced_curve(
    wall: WallInput,
    section: SectionProperties,
    samples: int,
) -> tuple[tuple[InteractionPoint, ...], float]:
    cap = _axial_cap(wall, section)
    tension_cap = _tension_cap(wall, section)
    kdev = _development_factor(wall, section)
    c_max = wall.length / min(beta_one(s.fm) for s in section.segments)
    if _ties_qualify(wall):
        c_max = max(c_max, max(section.bar_positions) * EPS_MU / (EPS_MU - wall.fy / E_S))
    depths = {c_max * i / samples for i in range(1, samples + 1)}
    # Tension bars yield at kdev fy (register I-13); compression bars at fy.
    tension_yield_strain = kdev * wall.fy / E_S
    compression_yield_strain = wall.fy / E_S
    for position in section.bar_positions:
        depths.update((position, position * EPS_MU / (EPS_MU + tension_yield_strain)))
        if _ties_qualify(wall) and compression_yield_strain < EPS_MU:
            depths.add(position * EPS_MU / (EPS_MU - compression_yield_strain))
    for segment in section.segments:
        depths.update((segment.x0 / beta_one(segment.fm), segment.x1 / beta_one(segment.fm)))
    raw = [section_point_at_c(wall, c, section, development_factor=kdev) for c in sorted(depths) if 0.0 < c <= c_max]
    curve: list[InteractionPoint] = [
        InteractionPoint(-tension_cap, 0.0, 0.0, "tension-cap")
    ]
    for point in raw:
        if point.p < -tension_cap:
            continue
        if point.p <= cap:
            curve.append(point)
            continue
        if curve and curve[-1].p < cap:
            curve.append(_interpolate_point(curve[-1], point, cap, "axial-cap"))
        break
    if not curve:
        raise CalculationError("The reinforced P-M curve could not be generated.")
    if curve[-1].p < cap:
        last = curve[-1]
        curve.append(InteractionPoint(cap, last.m, last.c, "axial-cap"))
    curve.append(InteractionPoint(cap, 0.0, None, "axial-cap"))
    return tuple(curve), cap


def _unreinforced_point(wall: WallInput, section: SectionProperties, p: float) -> InteractionPoint:
    segment = section.segments[0]
    stress = 0.85 * PHI_M * segment.fm
    p_n = p * 1000.0
    compression_limit = (
        0.60 * PHI_M * segment.fm - p_n / section.area
    ) * section.section_modulus
    tension_limit = (
        PHI_M * section.ft + p_n / section.area
    ) * section.section_modulus
    uncracked = 0.0 if wall.unreinforced_precracked else max(0.0, min(compression_limit, tension_limit))
    if p_n == 0.0:
        cracked = 0.0
        c = 0.0
    else:
        block_depth = p_n / (stress * segment.effective_thickness)
        c = block_depth / beta_one(segment.fm)
        raw = p_n * (section.centroid - block_depth / 2.0)
        cracked = min(raw, p_n * ECCENTRICITY_LIMIT * wall.length)
    if not wall.unreinforced_precracked and uncracked >= cracked:
        moment, branch = uncracked, "uncracked"
    else:
        moment, branch = cracked, "cracked"
    return InteractionPoint(p, moment / 1_000_000.0, c, branch)


def _unreinforced_curve(
    wall: WallInput,
    section: SectionProperties,
    samples: int,
) -> tuple[tuple[InteractionPoint, ...], float]:
    cap = _axial_cap(wall, section)
    curve: list[InteractionPoint] = []
    for index in range(samples + 1):
        curve.append(_unreinforced_point(wall, section, cap * index / samples))
    curve.append(InteractionPoint(cap, 0.0, None, "axial-cap"))
    return tuple(curve), cap


def interaction_curve(
    wall: WallInput,
    section: SectionProperties | None = None,
    samples: int = 1200,
) -> tuple[tuple[InteractionPoint, ...], float]:
    if type(samples) is not int or samples < 100:
        raise CalculationError("At least 100 interaction samples are required.")
    section = section or section_properties(wall)
    if wall.wall_type == "Unreinforced masonry":
        return _unreinforced_curve(wall, section, samples)
    return _reinforced_curve(wall, section, samples)


def moment_at_axial_load(
    curve: tuple[InteractionPoint, ...],
    axial_load: float,
) -> float | None:
    candidates = [p.m for p in curve if abs(p.p - axial_load) <= 1.0e-8]
    for before, after in zip(curve, curve[1:]):
        if min(before.p, after.p) <= axial_load <= max(before.p, after.p):
            if abs(after.p - before.p) <= 1.0e-12:
                candidates.extend((before.m, after.m))
            else:
                candidates.append(_interpolate_point(before, after, axial_load).m)
    return max(candidates) if candidates else None


def _tension_centroid_depth(wall: WallInput, section: SectionProperties) -> tuple[float, int]:
    """(d, bar count): d from the flexural compression face to the centroid of
    the bars in the tension half (x >= 0.5 lw, a bar at mid-length included by
    TENSION_HALF_BOUNDARY_BAR; register I-6), the d of S304-14 2.3 (PDF p29:
    "distance from extreme compression fibre to centroid of tension
    reinforcement"). S304-14 only: dv and the 12.4.8.5 cut-off (G7 review).
    S304:24 3.2 (PDF p34) takes d to the centroid of the extreme layer of that
    steel, max(bar_positions) (final review, F6 / F10)."""
    half, tolerance = 0.5 * wall.length, 1.0e-6 * wall.length
    tension = [x for x in section.bar_positions
               if ((x >= half - tolerance) if TENSION_HALF_BOUNDARY_BAR == "include" else (x > half + tolerance))]
    tension = tension or [max(section.bar_positions)]
    return sum(tension) / len(tension), len(tension)


def _effective_depth(wall: WallInput, section: SectionProperties) -> tuple[float, str, bool]:
    """(dv, basis, assumed). S304-14 2.3 (PDF p30): dv is the greater of 0.9d
    and 0.72 hb (hb = lw in plane), and 10.10.2.1 (PDF p80) lets it be taken as
    0.8 lw only for walls with flexural reinforcement distributed along the
    length. Without distributed reinforcement dv = max(0.9 d, 0.72 lw), with d
    to the centroid of the bars in the tension half (x >= 0.5 lw, the I-6
    convention): the far bar of a two-bar wall (register I-8; F-101, ER-5,
    ND-5). S304:24 3.2 (PDF p35) gives 0.8 lw for all walls. assumed = a
    two-bar S304-14 wall whose distribution is not declared and whose
    max(0.9 d, 0.72 lw) is below 0.8 lw (a declaration could change dv)."""
    floor = 0.8 * wall.length
    if wall.edition == "S304:24" or wall.wall_type == "Unreinforced masonry" or not section.bar_positions:
        return floor, "0.8 lw" + (" (S304:24 Clause 3)" if wall.edition == "S304:24" else ""), False
    depth, tension_count = _tension_centroid_depth(wall, section)
    reduced = max(0.9 * depth, 0.72 * wall.length)
    where = ("the far bar of a two-bar wall" if len(section.bar_positions) == 2 else
             f"the centroid of the {tension_count} bars in the tension half (x >= 0.5 lw; register I-6)")
    text = (f"S304-14 2.3 dv: max(0.9 d = {0.9 * depth:.1f}, 0.72 lw = {0.72 * wall.length:.1f}) = {reduced:.1f} mm, "
            f"d = {depth:.1f} mm to {where}")
    declared = wall.flexural_reinforcement_distributed
    if declared is True:
        return floor, "0.8 lw: flexural reinforcement declared distributed along the length (10.10.2.1; register I-8)", False
    if declared is False:
        return reduced, (f"{text}; flexural reinforcement declared not distributed, so the 0.8 lw of 10.10.2.1 "
                         "does not apply (register I-8)"), False
    if len(section.bar_positions) >= 3:
        return floor, ("0.8 lw: 3 or more evenly spaced bars read as distributed along the length (10.10.2.1; "
                       "provisional, register I-8)"), False
    return reduced, (f"{text}; two end bars, distribution not declared, so the 0.8 lw of 10.10.2.1 is not "
                     "credited (register I-8)"), reduced < floor - 1.0e-9


def _tension_eccentricity(section: SectionProperties, length: float) -> float:
    """e_t = sum x (x - lw/2) / sum x over the bar positions, x from the
    flexural compression face (register I-7): below this eccentricity of the
    axial tension the section has no compression zone."""
    positions = section.bar_positions
    return sum(x * (x - 0.5 * length) for x in positions) / sum(positions) if positions else 0.0


# S304:24 8.10.2.3 (PDF p63, printed p57; June 2025 errata, change mark in the
# margin): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), where Mf/(Vf dv) is not less
# than 0.25 nor more than 1. The first April 2024 print had no sqrt(f'm); the
# current print (April 2024, incl. June 2025 errata) governs (register I-5).
# The shear method, the diagonal-shear detail and the vm trace row state it.
S304_24_URM_VM_NOTE = "Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)"


def _shear_result(
    wall: WallInput,
    section: SectionProperties,
    pd_kN: float | None,
    *,
    credit_horizontal: bool = True,
) -> ShearResult:
    dv, dv_basis, dv_assumed = _effective_depth(wall, section)
    if wall.factored_shear > 0.0:
        ratio = wall.factored_moment * 1_000_000.0 / (
            wall.factored_shear * 1000.0 * dv
        )
        ratio = min(1.0, max(0.25, ratio))
    else:
        ratio = 1.0
    fm = section.weighted_fm
    gamma = section.gamma_g
    # Only compression on the joint adds to Vm: 0.25 max(0, Pd), with Pd =
    # min(Pd_case, Pf) from calculate_wall (G11). None when the case Pd is not
    # supplied; the routes that need it then report no Vm.
    pd_term = None if pd_kN is None else 0.25 * max(0.0, pd_kN) * 1000.0
    av, credit_basis = _horizontal_credit(wall, section) if credit_horizontal else (0.0, "horizontal steel not counted")
    spacing = wall.horizontal_reinforcement_spacing
    horizontal_fy = wall.horizontal_fy
    reinforced = wall.wall_type != "Unreinforced masonry"

    beta: float | None = None
    theta: float | None = None
    minimum_av_2024: float | None = None
    simplified_resistance: float | None = None
    general_resistance: float | None = None
    epsilon_x: float | None = None
    ze: float | None = None
    vm: float | None = None
    ze_basis = ""
    epsilon_basis = ""
    doubling_text = ""
    doubling_basis = ""
    epsilon_doubled: bool | None = None
    grout_assumed = False
    if wall.edition == "S304:24" and reinforced:
        # 11.10.2.7 (PDF p97): Av,min = 0.35 t s / fy, used by 11.10.2.5 b) / c)
        # and 11.10.2.6.2 for fully grouted masonry. It is reported (R4) only
        # for a fully grouted wall with horizontal steel entered (it needs that
        # steel's spacing s); the routes below use the internal value.
        minimum_av_2024 = 0.35 * wall.thickness * spacing / horizontal_fy

        def capacity(beta_value: float, theta_value: float) -> tuple[float, float, float, float, float]:
            masonry_value = (
                PHI_M
                * beta_value
                * math.sqrt(fm)
                * wall.thickness
                * dv
                * gamma
            )
            lever_value = min(
                dv / math.tan(math.radians(theta_value)),
                wall.height,
            )
            steel_value = PHI_S * av * horizontal_fy * lever_value / spacing
            uncapped_value = masonry_value + steel_value
            maximum_value = 0.25 * PHI_M * fm * wall.thickness * dv * gamma
            return (
                min(uncapped_value, maximum_value),
                masonry_value,
                steel_value,
                maximum_value,
                lever_value,
            )

        pd_missing = False
        if section.grouted_length_fraction < 1.0 - 1.0e-8:
            # 11.10.2.5 a) (PDF p96, printed p90): for partially grouted regions
            # "beta shall be taken as that specified in Clause 11.10.2.6.1". The
            # June 2025 errata corrected this reference (the first April 2024
            # print said 11.10.2.6.2, which is ze). The 11.10.2.6.1 equation was
            # already used here, so no number changes.
            pd_missing = pd_term is None
            beta_simplified = beta_general = 0.16 * (2.0 - ratio) + (pd_term or 0.0) / (
                math.sqrt(fm) * wall.thickness * dv
            )
            theta_simplified = theta_general = 59.0
        else:
            candidate_zs = min(dv, section.bar_spacing or dv)
            vertical_area = BAR_AREAS[wall.bar_size]
            vertical_ld = _development_length(wall, section, horizontal=False) or 1.0
            developed_fraction = min(1.0, wall.available_vertical_development / vertical_ld)
            # A blank termination extension is not applied here: the
            # 12.4.8.3 / 13.4.8.3 item is INCOMPLETE until it is entered.
            if not wall.vertical_bars_continuous and wall.available_termination_extension is not None:
                developed_fraction = min(developed_fraction, wall.available_termination_extension / vertical_ld)
            # 11.10.2.5(d) / 11.10.2.6.2: the 0.002 t zs proviso is tested on the
            # gross bar area; lack of development reduces only As in eps_x
            # (11.10.2.6.3(c), F-064).
            zs = (
                candidate_zs
                if vertical_area >= 0.002 * wall.thickness * candidate_zs
                else dv
            )
            beta_simplified = (
                0.18
                if av >= minimum_av_2024
                else 230.0 / (1000.0 + 1.4 * zs)
            )
            theta_simplified = 42.0
            if av >= minimum_av_2024:
                ze, ze_basis = 300.0, "Av >= Av,min: ze = 300 mm"
            elif wall.grout_type is not None:
                ga = 1.4 if wall.grout_type == "Coarse" else 1.7
                ze, ze_basis = ga * zs, f"ze = ga zs; {wall.grout_type.lower()} grout, ga = {ga}"
            elif wall.shear_method == "General":
                raise CalculationError("The S304:24 General shear method needs grout_type (ze = ga zs, ga 1.4 coarse / "
                                       "1.7 fine, 11.10.2.6.2): declare the grout type.")
            elif wall.factored_axial < 0.0:
                grout_assumed = True
                ze, ze_basis = 1.7 * zs, ("ze = ga zs; grout type not declared, fine-grout ga = 1.7 used on the general "
                                          "route required by axial tension (register I-15)")
            else:
                ze, ze_basis = 1.4 * zs, ("ze = ga zs; grout type not declared, candidate ga = 1.4, bounded by the "
                                          "simplified route (register I-15)")
            # Bars in the flexural tension half, measured from the geometric
            # mid-length (not the section centroid); a bar at mid-length is
            # included by TENSION_HALF_BOUNDARY_BAR (register I-6, F-057).
            half, tolerance = 0.5 * wall.length, 1.0e-6 * wall.length
            tension_bars = sum(
                (position >= half - tolerance) if TENSION_HALF_BOUNDARY_BAR == "include" else (position > half + tolerance)
                for position in section.bar_positions
            )
            tension_half_area = developed_fraction * BAR_AREAS[wall.bar_size] * tension_bars
            epsilon_basis = (f"As = {tension_half_area:.1f} mm2: {tension_bars} bars in the tension half (x >= 0.5 lw; "
                             f"bar at mid-length {TENSION_HALF_BOUNDARY_BAR}d, tolerance 1e-6 lw, register I-6)")
            if developed_fraction < 1.0:
                epsilon_basis += f"; As x developed fraction {developed_fraction:.4f} (11.10.2.6.3(c))"
            design_moment = max(
                wall.factored_moment * 1_000_000.0,
                wall.factored_shear * 1000.0 * dv,
            )
            axial_n = -wall.factored_axial * 1000.0
            epsilon_x = (
                (design_moment / dv + wall.factored_shear * 1000.0 + 0.5 * axial_n)
                / (2.0 * E_S * tension_half_area)
                if tension_half_area > 0.0
                else 0.003
            )
            epsilon_x = min(0.003, max(0.0, epsilon_x))
            if wall.factored_axial < 0.0:
                # 11.10.2.6.3(e): doubled only when the axial tension cracks the
                # flexural compression face: Mf <= |Pf| e_t (register I-7, F-065).
                e_t = _tension_eccentricity(section, wall.length)
                limit_moment = -wall.factored_axial * e_t / 1000.0
                epsilon_doubled = wall.factored_moment <= limit_moment
                if epsilon_doubled:
                    epsilon_x = min(0.003, 2.0 * epsilon_x)
                    doubling_text = "eps_x doubled: axial tension cracks the compression face (register I-7)"
                    doubling_basis = (f"eps_x doubled: axial tension cracks the compression face, Mf = "
                                      f"{wall.factored_moment:.2f} <= |Pf| e_t = {limit_moment:.2f} kN-m "
                                      f"(e_t = {e_t:.1f} mm; 11.10.2.6.3(e), register I-7)")
                else:
                    doubling_text = "eps_x not doubled: a compression zone remains (register I-7)"
                    doubling_basis = (f"eps_x not doubled: a compression zone remains, Mf = "
                                      f"{wall.factored_moment:.2f} > |Pf| e_t = {limit_moment:.2f} kN-m "
                                      f"(e_t = {e_t:.1f} mm; 11.10.2.6.3(e), register I-7)")
                epsilon_basis += f"; {doubling_basis}"
            beta_general = 0.40 / (1.0 + 1500.0 * epsilon_x) * 1300.0 / (1000.0 + ze)
            theta_general = 29.0 + 7000.0 * epsilon_x

        simplified = capacity(beta_simplified, theta_simplified)
        general = capacity(beta_general, theta_general)
        simplified_resistance = simplified[0] / 1000.0
        general_resistance = general[0] / 1000.0
        if wall.factored_axial < 0.0:
            selected = general
            beta, theta = beta_general, theta_general
            method = "S304:24 general route required by axial tension" + (f"; {doubling_text}" if doubling_text else "")
        elif wall.shear_method == "Simplified":
            selected = simplified
            beta, theta = beta_simplified, theta_simplified
            method = "S304:24 simplified modified-compression-field route"
        elif wall.shear_method == "General":
            selected = general
            beta, theta = beta_general, theta_general
            method = "S304:24 general modified-compression-field route"
        elif simplified[0] <= general[0]:
            selected = simplified
            beta, theta = beta_simplified, theta_simplified
            method = "Lower S304:24 route: simplified"
        else:
            selected = general
            beta, theta = beta_general, theta_general
            method = "Lower S304:24 route: general"
        resistance, masonry, steel, maximum, lever = selected
        uncapped = masonry + steel
        required = max(
            0.0,
            (wall.factored_shear * 1000.0 - masonry)
            * spacing
            / (PHI_S * horizontal_fy * lever),
        )
        if pd_missing:
            # The partially grouted beta has a Pd term: no Vm without the case Pd.
            masonry = uncapped = resistance = required = None
            beta = simplified_resistance = general_resistance = None
            method += "; " + PD_REQUIRED
    else:
        # vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm) in both editions: S304-14 7.10.2.3
        # (p56) / 10.10.2.3 (p81); S304:24 8.10.2.3 (PDF p63, June 2025 errata;
        # see S304_24_URM_VM_NOTE). f'm is the section's weighted value; the
        # ratio above keeps its 0.25 to 1 limits. The 7.10.2.1 / 8.10.2.1 /
        # 10.10.2.1 limit 0.4 phi_m sqrt(f'm) t dv gamma_g and the squat increase
        # (7.10.2.2 / 8.10.2.2 / 10.10.2.2) apply below.
        vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)
        if wall.edition == "S304:24":
            method = "S304:24 unreinforced shear route (" + S304_24_URM_VM_NOTE + ")"
        else:
            method = "S304-14 in-plane shear route"
        masonry = None if pd_term is None else PHI_M * (vm * wall.thickness * dv + pd_term) * gamma
        steel = (
            0.60 * PHI_S * av * horizontal_fy * dv / spacing if reinforced else 0.0
        )
        uncapped = None if masonry is None else masonry + steel
        if masonry is None:
            method += "; " + PD_REQUIRED
        aspect = min(1.0, max(0.5, wall.height / wall.length))
        squat_factor = (
            2.0 - aspect
            if wall.height / wall.length < 1.0 and wall.squat_shear_distribution_confirmed
            else 1.0
        )
        maximum = (
            0.40
            * PHI_M
            * math.sqrt(fm)
            * wall.thickness
            * dv
            * gamma
            * squat_factor
        )
        resistance = None if uncapped is None else min(uncapped, maximum)
        required = (
            max(
                0.0,
                (wall.factored_shear * 1000.0 - masonry)
                * spacing
                / (0.60 * PHI_S * horizontal_fy * dv),
            )
            if reinforced and masonry is not None
            else None
        )
    stack_resistance = None
    if wall.bond_pattern == "Stack pattern":
        # This is a vertical interface action, not the horizontal diagonal Vf.
        # Ch uses the total developed area crossing the assessed head joint. Its
        # credit is its own, not that of Vs (final review, F2 / F4).
        ch = (PHI_S * (wall.stack_joint_area or 0.0) * horizontal_fy
              if _horizontal_credit(wall, section, head_joint=True)[0] > 0.0 else 0.0)
        stack_resistance = (PHI_M * 0.7 if wall.edition == "S304-14" else 1.0) * ch / 1000.0
    if wall.factored_shear * 1000.0 > maximum + 1.0e-8:
        required = None  # More horizontal steel cannot cure the masonry shear cap.
    # R4: Av,min only where 11.10.2.7 applies (fully grouted, horizontal steel
    # entered); the simplified route is not reported under net axial tension,
    # where 11.10.2.4 (PDF p96) bars it and the general route is used.
    reported_minimum_av = (minimum_av_2024 if section.grouted_length_fraction >= 1.0 - 1.0e-8
                           and wall.horizontal_reinforcement_type != "None" else None)
    if wall.factored_axial < 0.0:
        simplified_resistance = None
    return ShearResult(
        effective_depth=dv,
        moment_shear_ratio=ratio,
        beta=beta,
        theta_degrees=theta,
        masonry_resistance=None if masonry is None else masonry / 1000.0,
        steel_resistance=steel / 1000.0,
        uncapped_resistance=None if uncapped is None else uncapped / 1000.0,
        maximum_resistance=maximum / 1000.0,
        resistance=None if resistance is None else resistance / 1000.0,
        required_horizontal_area=required,
        minimum_horizontal_area_2024=reported_minimum_av,
        simplified_resistance=simplified_resistance,
        general_resistance=general_resistance,
        epsilon_x=epsilon_x,
        ze=ze,
        method=method,
        stack_vertical_resistance=stack_resistance,
        ze_basis=ze_basis,
        grout_assumed=grout_assumed,
        epsilon_x_basis=epsilon_basis,
        effective_depth_basis=dv_basis,
        horizontal_area_credited=av,
        horizontal_credit_basis=credit_basis,
        flexural_reinforcement_distribution_assumed=dv_assumed,
        masonry_shear_strength=vm,
        epsilon_x_doubled=epsilon_doubled,
        epsilon_x_doubling_basis=doubling_basis,
    )


@dataclass(frozen=True)
class DowelArea:
    """Dowel steel credited across a sliding plane (register I-13)."""

    raw_area: float
    effective_area: float
    kdev: float
    text: str


_ALL_BARS = object()


def developed_dowel_area(
    wall: WallInput,
    section: SectionProperties | None = None,
    *,
    bars_developed: bool | None = None,
    developed_bar_count: int | None | object = _ALL_BARS,
    available_development: float | None = None,
) -> DowelArea:
    """Developed dowel area across a sliding plane, mm2, with the edition's
    development rule applied once (register I-13, F-047).

    Defaults are the wall's in-plane sliding inputs. S304:24 Clause 3 C
    credits As,dev x kdev below ld; S304-14 10.10.5.1 credits only bars
    detailed to develop fy (none below ld). One helper serves the in-plane
    and the out-of-plane sliding checks, so the reduction is never applied
    twice. ``developed_bar_count`` None means every bar. Unreinforced walls
    count their base dowels (urm_dowel_count) at the wall-to-support joint only
    (B3, ER-6), with the same edition rule.
    """
    section = section if section is not None else section_properties(wall, "Discrete")
    developed = wall.vertical_bars_developed_at_base if bars_developed is None else bars_developed
    count = wall.developed_vertical_bar_count if developed_bar_count is _ALL_BARS else developed_bar_count
    available = wall.available_vertical_development if available_development is None else available_development
    developed_count = 0
    urm = wall.wall_type == "Unreinforced masonry"
    urm_text = ""
    if urm:
        # B3 / ER-6: the base dowels of an unreinforced wall (urm_dowel_count)
        # cross the wall-to-support joint only, where C = Pd plus their factored
        # yield force (S304-14 7.10.5.1 and C in 2.3, PDF p57 / p29; S304:24
        # 8.10.5 and C in 3.2, PDF p64 / p34). The between-course equation has no
        # C. A dowel that does not fit its cell (12.1.3 / 13.1.3) is not counted.
        if _urm_dowels_entered(wall) and bars_developed is not False:
            diameter = BAR_PROPERTIES[wall.bar_size][1]
            half_cell = wall.least_clear_cell_dimension / 2.0
            if wall.sliding_plane != "Base/support joint":
                urm_text = (f"; the {wall.urm_dowel_count} base dowels cross the wall-to-support joint only and are "
                            "not counted between courses")
            elif diameter > half_cell + 1.0e-9:
                urm_text = (f"; base dowels not counted: db = {diameter:.1f} mm > half the least clear cell, "
                            f"{half_cell:.1f} mm ({_edition_clause(wall, '12.1.3', '13.1.3')})")
            else:
                explicit = None if developed_bar_count is _ALL_BARS else developed_bar_count
                developed_count = wall.urm_dowel_count if explicit is None else min(explicit, wall.urm_dowel_count)
    elif developed:
        developed_count = count if count is not None else len(section.bar_positions)
    raw_area = developed_count * BAR_AREAS[wall.bar_size]
    developed_area = raw_area
    ld = _development_length(wall, section, horizontal=False) or 0.0
    kdev = 1.0
    development_text = ""
    if ld > 0.0 and available < ld and developed_area > 0.0:
        kdev = min(1.0, available / ld)
        if wall.edition == "S304:24":
            # Clause 3 C: the factored tensile force that can be developed
            # (register I-13, F-047).
            developed_area *= kdev
            development_text = (f"; dowels developed over {available:.0f} mm < ld "
                                f"{ld:.1f} mm: As,dev x kdev = {kdev:.4f} (S304:24 Clause 3 C, register I-13)")
        else:
            # 10.10.5.1 / 7.10.5.1: only dowels detailed to develop their yield
            # strength. G4 review: the clause comes from _sliding_clause, which
            # follows the edition (only S304-14 reaches this branch today).
            developed_area = 0.0
            development_text = (f"; dowels developed over {available:.0f} mm < ld "
                                f"{ld:.1f} mm are not counted ({_sliding_clause(wall)}: "
                                "dowels detailed to develop fy; register I-13)")
    return DowelArea(raw_area, developed_area, kdev, urm_text + development_text)


# Auc definition, S304-14 7.10.5.1 (PDF p57) / S304:24 3.2 (PDF p34): "the
# uncracked portion of the effective cross-sectional area of the wall that
# provides shear bond capacity (applied out-of-plane loads in addition to the
# applied in-plane loads can cause cracking of the masonry wall)". The app has
# the in-plane actions only (R3, OP3).
AUC_IN_PLANE_ONLY = ("computed from the in-plane Pf and Mf only (out-of-plane cracking not included; "
                     "register I-41)")


def _computed_uncracked_area(wall: WallInput, section: SectionProperties) -> tuple[float, str]:
    """Auc of the between-course shear-bond route from the section state (G8, A6).

    The standard defines Auc (S304-14 7.10.5.1, PDF p57; S304:24 3.2, PDF p34)
    but gives no method. The app uses the in-plane state at Pf and Mf:
    * unreinforced, uncracked (linear elastic tension <= phi_m ft, S304-14
      7.2.4, PDF p50; S304:24 8.2.4, PDF p57) and not declared cracked
      (7.2.1 / 8.2.1 Note 3): Auc = Ae;
    * unreinforced, cracked: linear elastic with no tension, compressed length
      3(lw/2 - e), e = Mf/Pf, between 0 and lw, times the effective thickness;
      at e = lw/3 this is lw/2 (textbook Example 7.11, PDF p97: Auc = 2 tf lw/2);
    * reinforced (reached through 10.10.5 Note 1 / 11.10.5 Note 1, the bars
      not taken into account), uncracked: no net tension on the effective
      section, Mf <= (Pf/Ae) S, with the masonry tension neglected as in
      reinforced design (S304-14 10.2.4, PDF p73; S304:24 11.2.4, PDF p87):
      Auc = Ae (G8 review);
    * reinforced, cracked: Ae within the neutral-axis depth c of the
      strain-compatible section at Pf, the state at Mr(Pf); with Mf below
      Mr(Pf) the true compressed depth is larger, so this is a lower bound.
    Net axial tension gives 0. An entered value may be smaller (WallInput).
    """
    if wall.factored_axial < 0.0:
        return 0.0, "0: net axial tension on the joint"
    p = wall.factored_axial * 1000.0
    m = wall.factored_moment * 1.0e6
    if wall.wall_type == "Unreinforced masonry":
        clause = _edition_clause(wall, "7.2.4", "8.2.4")
        limit = (PHI_M * section.ft + p / section.area) * section.section_modulus
        if not wall.unreinforced_precracked and m <= limit + 1.0e-6:
            return section.area, (f"uncracked under Pf and Mf: Mf = {m / 1.0e6:.2f} kN-m <= (phi_m ft + Pf/Ae) S = "
                                  f"{limit / 1.0e6:.2f} kN-m ({clause}), so Auc = Ae")
        state = ("declared cracked (unreinforced_precracked)" if wall.unreinforced_precracked else
                 f"cracked: Mf = {m / 1.0e6:.2f} kN-m > (phi_m ft + Pf/Ae) S = {limit / 1.0e6:.2f} kN-m ({clause})")
        if p <= 0.0:
            return 0.0, f"{state}; 0 with Pf = 0"
        e = m / p
        compressed = min(max(3.0 * (wall.length / 2.0 - e), 0.0), wall.length)
        thickness = section.segments[0].effective_thickness
        return compressed * thickness, (
            f"{state}; linear elastic with no tension: e = Mf/Pf = {e:.0f} mm, compressed length "
            f"3(lw/2 - e) = {compressed:.0f} mm (0 to lw), Auc = {compressed:.0f} x {thickness:.1f}")
    if wall.factored_axial > _axial_cap(wall, section) + 1.0e-9:
        return 0.0, "0: Pf exceeds Pr,max, no section solution"
    # G8 review: the reinforced wall reaches Auc through 10.10.5 Note 1 / 11.10.5
    # Note 1, with the reinforcement not taken into account. With the bars ignored
    # and the masonry tension neglected (reinforced design, S304-14 10.2.4, PDF
    # p73; S304:24 11.2.4, PDF p87), the joint is uncracked while the effective
    # section has no net tension under Pf and Mf: Auc = Ae.
    no_tension = p / section.area * section.section_modulus
    if m <= no_tension + 1.0e-6:
        return section.area, (f"uncracked under Pf and Mf: no net tension on the effective section with the bars "
                              f"ignored and ft neglected, Mf = {m / 1.0e6:.2f} kN-m <= (Pf/Ae) S = "
                              f"{no_tension / 1.0e6:.2f} kN-m ({_edition_clause(wall, '10.2.4', '11.2.4')}), "
                              "so Auc = Ae")
    c = _neutral_axis_depth(wall, section, wall.factored_axial, _development_factor(wall, section))
    area = sum(s.effective_thickness * max(0.0, min(s.x1, c) - s.x0) for s in section.segments)
    return area, (f"cracked: Mf = {m / 1.0e6:.2f} kN-m > (Pf/Ae) S = {no_tension / 1.0e6:.2f} kN-m (net tension, "
                  f"bars ignored); Ae within the neutral-axis depth c = {c:.0f} mm of the strain-compatible section "
                  "at Pf (the state at Mr(Pf); a lower bound where Mf < Mr(Pf))")


def _sliding_result(
    wall: WallInput,
    section: SectionProperties,
    pd_kN: float | None,
) -> SlidingResult:
    dowels = developed_dowel_area(wall, section)
    developed_area, kdev, development_text = dowels.effective_area, dowels.kdev, dowels.text
    reinforced = wall.wall_type != "Unreinforced masonry"
    edition_factor = PHI_M if wall.edition == "S304-14" else 1.0
    if reinforced:
        basis = ("Vr = mu C without phi_m, as printed in 11.10.5.1 (PDF p98) (register I-4)" if wall.edition == "S304:24"
                 else "Vr = phi_m mu C (10.10.5.1)")
    elif wall.sliding_plane == "Between masonry courses":
        basis = ("Vr = 0.16 phi_m sqrt(f'm) Auc + mu Pd, mu Pd without phi_m as printed in 8.10.5 (PDF p64) "
                 "(register I-4)" if wall.edition == "S304:24"
                 else "Vr = 0.16 phi_m sqrt(f'm) Auc + phi_m mu P1 (7.10.5.1), P1 read as Pd (register I-3)")
    else:
        # ER-6: the support-joint equation of an unreinforced wall is mu C, with
        # C = Pd plus the factored yield force of developed base dowels.
        basis = ("Vr = mu C without phi_m, as printed in 8.10.5 (PDF p64) (register I-4)" if wall.edition == "S304:24"
                 else "Vr = phi_m mu C (7.10.5.1)")
    between_courses = wall.sliding_plane == "Between masonry courses"
    # G8 (A6, ER-11, ND-M4): Auc is computed from the in-plane section state
    # unless entered. The bond route's uncracked area keeps the sign of Pf: a
    # joint under net tension has no uncracked bond area.
    computed_area: float | None = None
    if not between_courses:
        uncracked_area, uncracked_basis = 0.0, "not used at the support joint"
    else:
        computed_area, computed_basis = _computed_uncracked_area(wall, section)
        fraction = wall.uncracked_area_fraction
        if wall.factored_axial < 0.0:
            uncracked_area, uncracked_basis = 0.0, "0: net axial tension on the joint"
        elif fraction is None:
            uncracked_area, uncracked_basis = computed_area, f"{AUC_IN_PLANE_ONLY}: {computed_basis}"
        else:
            entered = fraction * section.area
            computed_text = f"computed in-plane value {computed_area:.0f} mm2: {computed_basis}"
            if entered <= computed_area + 1.0e-6:
                uncracked_area = entered
                uncracked_basis = f"entered Auc/Ae = {fraction:.3f} = {entered:.0f} mm2 ({computed_text})"
            elif wall.uncracked_area_confirmed:
                uncracked_area = entered
                uncracked_basis = (f"entered Auc/Ae = {fraction:.3f} = {entered:.0f} mm2, above the {computed_text}; "
                                   "used as confirmed by the designer's analysis")
            else:
                # ND-M4: an unconfirmed entry above the section state is not used.
                uncracked_area = computed_area
                uncracked_basis = (f"{computed_text}; used because the entered Auc/Ae = {fraction:.3f} "
                                   f"({entered:.0f} mm2) exceeds it and is not confirmed")
    friction, friction_text = wall.sliding_friction, ""
    if wall.flashing_at_section:
        # A4 / ERV-3. A flashing through the wall is a bond break: ft = 0 there
        # (5.2.1(a) / 6.2.1 a)), so no uncracked shear-bond area is credited
        # across it (engineering judgment; 7.10.5.1 / 8.10.5 leave Auc to the
        # designer). The friction coefficient is that of the flashing material
        # (Notes to 7.10.5.1 and 10.10.5 / 8.10.5 and 11.10.5): entered, never
        # defaulted to the masonry value. G8: the computed Auc is 0 there too,
        # and an entered Auc/Ae is not used.
        uncracked_area = 0.0
        computed_area = 0.0 if between_courses else None
        uncracked_basis = ("0: a flashing goes through the wall at this joint; no shear-bond credit across a "
                           f"flashing (engineering judgment; ft = 0 there by {_ft_clause(wall)})")
        notes = _edition_clause(wall, "Notes to 7.10.5.1 and 10.10.5", "Notes to 8.10.5 and 11.10.5")
        friction = wall.flashing_friction
        friction_text = (f"; mu = {friction:.2f} of the flashing material (entered; {notes})" if friction is not None
                         else f"; flashing at the checked section: the friction coefficient of the flashing material "
                              f"is not entered ({notes})")
    method = ("greater of separate reinforced-friction and uncracked-bond routes" if between_courses
              else "support-joint shear friction")
    if pd_kN is None or friction is None:
        return SlidingResult(None, None, None, uncracked_area, None, developed_area,
                             f"{method}{friction_text}" + (f"; {PD_REQUIRED}" if pd_kN is None else "")
                             + development_text, kdev, uncracked_basis, computed_area)
    # The clamping force uses the Pd of the checks, min(Pd_case, Pf) (G11,
    # register I-3): live and snow loads never clamp, and no compression above
    # the case's own Pf does either.
    pd = pd_kN * 1000.0
    clamping = max(0.0, pd + PHI_S * developed_area * wall.fy)
    reinforced_route = edition_factor * friction * clamping
    bond_route: float | None = None
    if between_courses:
        bond_route = (
            0.16 * PHI_M * math.sqrt(section.weighted_fm) * uncracked_area
            + edition_factor * friction * max(0.0, pd)
        )
        resistance = max(reinforced_route, bond_route)
    else:
        resistance = reinforced_route
    required_area: float | None = 0.0
    if not reinforced and between_courses:
        # G10 (C3, UI-4): dowels of an unreinforced wall count only at the
        # support joint (C in 7.10.5.1 / 8.10.5, B3); no dowel crosses a bed
        # joint between courses, so no dowel area is required or reported there.
        required_area = None
    elif bond_route is None or bond_route < wall.factored_shear * 1000.0:
        required_area = max(
            0.0,
            (
                wall.factored_shear * 1000.0
                / (edition_factor * friction)
                - pd
            )
            / (PHI_S * wall.fy),
        )
    return SlidingResult(
        resistance=resistance / 1000.0,
        reinforced_route=reinforced_route / 1000.0,
        bond_route=None if bond_route is None else bond_route / 1000.0,
        uncracked_area=uncracked_area,
        required_dowel_area=required_area,
        developed_vertical_area=developed_area,
        method=f"{method}; {basis}{friction_text}; C = max(0, min(Pd, Pf) + phi_s As,dev fy){development_text}",
        development_factor=kdev,
        uncracked_area_basis=uncracked_basis,
        computed_uncracked_area=computed_area,
    )


@dataclass(frozen=True)
class _Flexure:
    """What the P-M check and trace need to name their basis (F-047, F-055, F-071)."""

    reason: str = "ok"
    point: InteractionPoint | None = None
    curve_method: str = "Discrete"
    alternate_method: str | None = None
    alternate_mr: float | None = None
    kdev: float = 1.0
    vertical_ld: float = 0.0
    bond_beam_grout: tuple[float, str | None, str] = (0.0, None, "")


def _squat_text(wall: WallInput, point: InteractionPoint | None) -> str:
    clause = _edition_clause(wall, "10.2.8", "11.2.8")
    d067, d07 = 0.67 * wall.length, 0.70 * wall.height
    # S304:24 11.2.8 (PDF p88): dew is also limited to the centroid of the steel in tension (ND-1).
    centroid = ", centroid of the bars in tension" if wall.edition == "S304:24" else ""
    reading = "every bar in tension acts at d (textbook Example 7.1(d) reading, register I-10)"
    if point is None or point.reduced_depth is None:
        return (f"Squat wall (hw/lw < 1), deep-section model ({clause}): no bar in tension at this Pf, so the "
                f"plane-section moment applies; d = min(0.67 lw = {d067:.0f}, 0.7 hw = {d07:.0f}{centroid}); "
                f"{reading}.")
    text = (f"Deep-section model ({clause}): tension resultant at d = {point.reduced_depth:.0f} mm = min(0.67 lw = "
            f"{d067:.0f}, 0.7 hw = {d07:.0f}{centroid}); {reading}.")
    if point.valid and point.note:
        text += f" Note: {point.note} (ND-4)."
    return text


def _sliding_clause(wall: WallInput) -> str:
    if wall.wall_type != "Unreinforced masonry":
        return _edition_clause(wall, "10.10.5.1", "11.10.5.1")
    return _edition_clause(wall, "7.10.5.1", "8.10.5")


def shear_governing_term(shear: ShearResult) -> str | None:
    """What sets the diagonal-shear Vr (G10, UI-4): "Vr,max" when the cap governs,
    otherwise "Vm + Vs" (with the S304:24 route); None when Vr is not evaluated."""
    if shear.resistance is None or shear.uncapped_resistance is None:
        return None
    if shear.uncapped_resistance > shear.maximum_resistance + 1.0e-9:
        return "Vr,max"
    route = shear.method.split(";")[0]
    if "simplified" in route:
        return "Vm + Vs (simplified route)"
    if "general" in route:
        return "Vm + Vs (general route)"
    return "Vm + Vs"


def _vr_max_clause(wall: WallInput) -> str:
    """Clause of Vr,max (G10, UI-4): S304-14 7.10.2.1 / 7.10.2.2 (PDF p55-56) and
    10.10.2.1 / 10.10.2.2 (PDF p80); S304:24 8.10.2.1 / 8.10.2.2 (PDF p63) and
    11.10.2.1 (PDF p95, no squat increase)."""
    if wall.wall_type == "Unreinforced masonry":
        return _edition_clause(wall, "7.10.2.1; 7.10.2.2", "8.10.2.1; 8.10.2.2")
    return _edition_clause(wall, "10.10.2.1; 10.10.2.2", "11.10.2.1")


def _vr_max_equation(wall: WallInput) -> str:
    if wall.edition == "S304:24" and wall.wall_type != "Unreinforced masonry":
        return "0.25 phi_m f'm t dv gamma_g"
    text = "0.4 phi_m sqrt(f'm) " + ("bw" if wall.edition == "S304-14" else "t") + " dv gamma_g"
    if wall.height / wall.length < 1.0 and wall.squat_shear_distribution_confirmed:
        text += " x [2 - hw/lw], hw/lw not less than 0.5 (squat wall, shear input distributed along the length)"
    return text


def _bond_route_clause(wall: WallInput) -> str:
    """Between-course shear-bond route and the Auc definition (G8): S304-14
    7.10.5.1 (PDF p57), reached from a reinforced wall through 10.10.5 Note 1
    (PDF p81); S304:24 8.10.5 (PDF p64) with Auc in 3.2 (PDF p34), reached
    through 11.10.5 Note 1 (PDF p98)."""
    if wall.wall_type == "Unreinforced masonry":
        return _edition_clause(wall, "7.10.5.1", "8.10.5; 3.2 (Auc)")
    return _edition_clause(wall, "10.10.5 Note 1; 7.10.5.1", "11.10.5 Note 1; 8.10.5; 3.2 (Auc)")


def _urm_dowel_detail(wall: WallInput, sliding: SlidingResult, detailing: DetailingResult, pd: float | None) -> str:
    """What the base dowels of an unreinforced wall add to C (B3, ER-6)."""
    area = wall.urm_dowel_count * BAR_AREAS[wall.bar_size]
    diameter = BAR_PROPERTIES[wall.bar_size][1]
    dowels = f"{wall.urm_dowel_count} x {wall.bar_size} base dowels (As = {area:.0f} mm2, fy = {wall.fy:.0f} MPa)"
    if wall.sliding_plane != "Base/support joint":
        return (f"{dowels} cross the wall-to-support joint only; they are not credited for sliding between masonry "
                f"courses, whose equation has no C ({_sliding_clause(wall)}).")
    half_cell = wall.least_clear_cell_dimension / 2.0
    if diameter > half_cell + 1.0e-9:
        return (f"{dowels} are not credited: db = {diameter:.1f} mm exceeds half the least clear cell dimension, "
                f"{half_cell:.1f} mm ({_edition_clause(wall, '12.1.3', '13.1.3')}). C = Pd only.")
    ld = detailing.vertical_development_required
    available = wall.available_vertical_development
    credited = sliding.developed_vertical_area
    if credited <= 0.0:
        return (f"{dowels} are not credited: available development {available:.0f} mm < ld = {ld:.1f} mm on each "
                "side of the joint (7.10.5.1: dowels detailed to develop yield strength; register I-13). C = Pd only.")
    steel = PHI_S * credited * wall.fy / 1000.0
    if credited < area - 1.0e-9:
        text = (f"{dowels} developed over {available:.0f} mm < ld = {ld:.1f} mm: As,dev = As x kdev = {area:.0f} x "
                f"{sliding.development_factor:.4f} = {credited:.1f} mm2 (S304:24 3.2 C: the factored tensile force "
                "that can be developed; register I-13)")
    else:
        text = f"{dowels}; ld = {ld:.1f} mm <= available {available:.0f} mm on each side of the joint"
    if pd is None:
        text += f"; phi_s As,dev fy = {steel:.2f} kN (C not formed: the case Pd is not supplied)."
    else:
        text += (f"; C = max(0, min(Pd, Pf) + phi_s As,dev fy) = max(0, {pd:.2f} + {steel:.2f}) = "
                 f"{max(0.0, pd + steel):.2f} kN.")
    return text + " The dowels are not used in flexure."


def _seismic_checks(wall: WallInput, section: SectionProperties) -> list[Check]:
    """G9 (A1, R1, R2, OP7, ER-1, ER-8, L-3, M-1, UI M-2; register I-22).

    The hazard input decides the hazard-driven rules for every wall: the URM
    limit (S304-14 4.5.1, PDF p39, and 16.2.1, p115; S304:24 5.5.1, p45, and
    17.2.1, p132) and, for every reinforced shear wall, loadbearing or not,
    inside the SFRS or not, the minimum seismic reinforcement of 16.4.5.1 /
    17.4.5.1 ("Loadbearing walls, including shear walls"; PDF p117 / p135)
    with the 16.4.5.3-16.4.5.4 / 17.4.5.3-17.4.5.4 spacings (p117 / p136).
    The SFRS declaration decides the SFRS rules: a conventional-construction
    wall (Rd = 1.5) gets the 16.5.2 / 17.5.2 spacing at any hazard (PDF p118 /
    p136) and a review item for the rest; other reinforced SFRS walls are not
    implemented (UNSUPPORTED). An unreinforced SFRS wall needs only 16.1.2 /
    17.1.2 and 16.2 / 17.2, which are checked (G9 review). An earthquake
    factor on the case does not enter (PR #1's gate, reversed here in part).
    """
    checks: list[Check] = []

    def add(ok: bool, title: str, detail: str, clause: str, *, check_id: str, kind: str = "numeric",
            unresolved: Unresolved = "", demand: float | None = None, limit: float | None = None, units: str = "",
            comparison: str | None = None, tolerance: float = 0.0) -> None:
        checks.append(Check("pass" if ok else "blocked", title, detail, clause, "additional", check_id, kind,
                            demand, limit, units, comparison, tolerance, "" if ok else unresolved))

    s14 = wall.edition == "S304-14"
    number = "16" if s14 else "17"
    reinforced = wall.wall_type != "Unreinforced masonry"
    applies = _seismic_provisions_apply(wall)
    high = _seismic_high_hazard(wall)
    basis = _seismic_basis(wall)
    threshold = "IEFaSa(0.2) >= 0.35" if s14 else "Seismic Category SC3 or SC4"
    minimum_clause = f"{number}.4.5.1"
    urm_clause = "4.5.1; 16.2.1" if s14 else "5.5.1; 17.2.1"
    conventional = wall.seismic_conventional_construction

    if wall.seismic_exempt_4_1_8_1:
        checks.append(Check(
            "pass", "Seismic provisions",
            (f"NBC 4.1.8.1 simplified procedure declared with verified eligibility: the seismic requirements of the "
             f"design standard (Clause {number}) do not apply, NBC 4.1.8.1.(15) (register I-22)."),
            "NBC 4.1.8.1.(15)", check_id="ip.seismic_provisions_not_evaluated", kind="info"))
    else:
        if applies is None:
            detail = (f"{basis}. Enter {'IEFaSa(0.2)' if s14 else 'the Seismic Category (NBC Table 4.1.8.5.-B)'} for "
                      f"every wall: where {threshold}, unreinforced masonry is not permitted ({urm_clause}) and every "
                      f"loadbearing wall, shear walls included, needs the minimum seismic reinforcement "
                      f"({minimum_clause}); {'IEFaSa(0.2) >= 0.75' if s14 else 'SC4'} also sets {number}.5.2 "
                      f"{'(b)' if s14 else 'b)'} and the tie location ({'12.2.5' if s14 else '13.2.5'}).")
        elif applies:
            detail = (f"{basis} ({threshold}): unreinforced masonry is not permitted ({urm_clause}) and the minimum "
                      f"seismic reinforcement of {minimum_clause} applies to this wall, inside the SFRS or not.")
        else:
            detail = (f"{basis}, below {threshold}: unreinforced masonry is permitted by {urm_clause} and the minimum "
                      f"seismic reinforcement of {minimum_clause} does not apply.")
        add(applies is not None, "Seismic hazard basis", detail, f"{urm_clause}; {minimum_clause}",
            check_id="ip.seismic_basis_declared", unresolved="incomplete")

        provisions = SEISMIC_PROVISIONS[wall.edition]
        # G9 review: Clause 16 / 17 asks of an unreinforced SFRS wall (NBC Table
        # 4.1.8.9, Rd = 1.0) only 16.1.2 / 17.1.2 (running bond) and 16.2 / 17.2;
        # 16.3-16.11 / 17.3-17.11 are headed "General seismic provisions for
        # reinforced masonry" (S304-14 PDF p115; S304:24 PDF p133). Both are
        # checked here (ip.seismic_running_bond, ip.seismic_urm_limit,
        # ip.urm_not_combined), so no provision is left unevaluated.
        urm_scope = (f"For an unreinforced SFRS wall Clause {number} asks only {number}.1.2 (running bond) and "
                     f"{number}.2 ({number}.2.1 hazard limit, {number}.2.2 not combined with reinforced shear walls), "
                     f"which are checked here; {number}.3-{number}.11 are the provisions for reinforced masonry")
        if wall.sfrs_wall is None:
            add(False, "Seismic provisions not evaluated",
                ((f"The SFRS declaration of the wall is missing: declare whether it is part of the SFRS. For an SFRS "
                  f"wall other than conventional construction these Clause {number} provisions are not implemented: "
                  f"{provisions} (register I-22).") if reinforced else
                 (f"The SFRS declaration of the wall is missing: declare whether it is part of the SFRS. {urm_scope} "
                  "(register I-22).")),
                number, check_id="ip.seismic_provisions_not_evaluated", unresolved="incomplete")
        elif wall.sfrs_wall and not reinforced:
            checks.append(Check(
                "pass", f"Clause {number} provisions for an unreinforced SFRS wall",
                (f"{urm_scope}. The NBC Table 4.1.8.9 / 4.1.8.10 limits are the URM seismic permission item "
                 "(register I-22)."),
                f"{number}.1.2; {number}.2", check_id="ip.seismic_urm_sfrs_scope", kind="info"))
        elif wall.sfrs_wall and not conventional:
            add(False, "Seismic provisions not evaluated",
                (f"The wall is declared part of the SFRS and not as conventional construction (Rd = 1.5): these "
                 f"Clause {number} provisions are not implemented: {provisions}. This is a coverage gap that no "
                 "review record clears (register I-22); the hazard-driven minimum steel is checked separately."),
                number, check_id="ip.seismic_provisions_not_evaluated", unresolved="unsupported")
        elif wall.sfrs_wall:
            rest = ("16.5.3 (axial load limit 0.1 f'm where IEFaSa(0.2) >= 0.35) and 16.5.4 (capacity-design shear), "
                    "the 16.4.1 grade and the other Clause 16 SFRS rules (16.3)" if s14 else
                    "17.5.3 (c/d <= 600/(600 + fy) in SC3 and SC4) and 17.5.4 (capacity-design shear), the 17.4.1 "
                    "grade, the 17.3.5 elastic-performance rules where they apply and the other Clause 17 SFRS rules "
                    "(17.3)")
            add(wall.seismic_sfrs_confirmed, f"Clause {number} SFRS requirements",
                (f"Conventional construction (Rd = 1.5): the {number}.5.2 vertical spacing is checked here; {rest} are "
                 "not computed. " + ("Confirmed as checked separately." if wall.seismic_sfrs_confirmed else
                                     "Confirm that they are checked separately (seismic_sfrs_confirmed).")),
                f"{number}.3; {number}.5.3; {number}.5.4", check_id="ip.seismic_sfrs_requirements", kind="review")

        if applies is not None and not reinforced:
            add(not applies, "Seismic limitation on unreinforced masonry",
                (f"{basis}: unreinforced masonry shall not be used for loadbearing and lateral-load-resisting masonry "
                 f"where {threshold}; use reinforced masonry. 16.2.3 / 16.2.4 (partitions, veneer) do not cover shear "
                 "walls." if applies and s14 else
                 f"{basis}: unreinforced masonry shall not be used for loadbearing and lateral-load-resisting masonry "
                 f"in {threshold}; use reinforced masonry. 17.2.3 / 17.2.4 (partitions, veneer) do not cover shear "
                 "walls." if applies else
                 f"{basis}, below {threshold}: unreinforced masonry may be used."),
                urm_clause, check_id="ip.seismic_urm_limit")

        spacing_rule = reinforced and applies is not None and (applies or conventional)
        if reinforced and applies:
            # 16.4.5.1 / 17.4.5.1: ratio of the gross area taken perpendicular to
            # the reinforcement. Vertical: every bar over t lw. Horizontal: Av per
            # level over t s, counted when continuous and developed (R1).
            bar_area = BAR_AREAS[wall.bar_size]
            count = len(section.bar_positions)
            rho_v = count * bar_area / (wall.thickness * wall.length)
            counted, reason = _horizontal_area_detailed(wall)
            has_steel = wall.horizontal_reinforcement_type != "None" and wall.horizontal_reinforcement_area > 0.0
            rho_h = counted / (wall.thickness * wall.horizontal_reinforcement_spacing) if counted > 0.0 else 0.0
            add(rho_v >= 0.00067 - 1.0e-12, "Seismic minimum vertical reinforcement",
                (f"{basis}. rho_v = n As / (t lw) = {count} x {bar_area:.0f} / ({wall.thickness:g} x {wall.length:g}) "
                 f"= {100.0 * rho_v:.3f}%; minimum = 0.067%."),
                minimum_clause, check_id="ip.seismic_minimum_vertical_steel", demand=rho_v, limit=0.00067,
                units="ratio", comparison=">=", tolerance=1e-12)
            if not has_steel:
                h_text = "No horizontal reinforcement is entered: rho_h = 0.000%; minimum = 0.067%."
            elif counted > 0.0:
                h_text = (f"rho_h = Av / (t s) = {counted:.1f} / ({wall.thickness:g} x "
                          f"{wall.horizontal_reinforcement_spacing:g}) = {100.0 * rho_h:.3f}%; minimum = 0.067%. "
                          "Counted as continuous and developed; the shear anchorage of "
                          f"{'12.4.11.2' if s14 else '13.4.11.2'} is not a condition here (R1).")
                if _bond_beam_hook_develops_by_ldh(wall):
                    h_text += (f" The {wall.horizontal_bar_size} bars are hooked at the wall ends and developed over ldh: "
                               f"available length to the outside of the hook = {wall.available_horizontal_development:.0f} "
                               f"mm; required {_hook_development(wall)[1]}. {_hook_confinement_note(wall)}.")
            else:
                h_text = (f"rho_h = 0.000%; minimum = 0.067%. The entered Av = {wall.horizontal_reinforcement_area:.1f} "
                          f"mm2 is not counted: {reason} (continuous over the wall length and developed to Clause "
                          f"{'12' if s14 else '13'}, {number}.4.5.1 / {number}.4.5.4).")
            add(rho_h >= 0.00067 - 1.0e-12, "Seismic minimum horizontal reinforcement", h_text, minimum_clause,
                check_id="ip.seismic_minimum_horizontal_steel", demand=rho_h, limit=0.00067, units="ratio",
                comparison=">=", tolerance=1e-12)
            add(rho_v + rho_h >= 0.002 - 1.0e-12, "Seismic minimum total reinforcement",
                (f"rho_v + rho_h = {100.0 * rho_v:.3f}% + {100.0 * rho_h:.3f}% = {100.0 * (rho_v + rho_h):.3f}%; "
                 "minimum = 0.200%."),
                minimum_clause, check_id="ip.seismic_total_steel", demand=rho_v + rho_h, limit=0.002, units="ratio",
                comparison=">=", tolerance=1e-12)
            if s14:
                # 16.4.5.1 (S304-14): one 15M equivalent around each masonry panel
                # and each opening over 1000 mm (ER-1). The wall ends are panel
                # edges with one bar each in this model; the top and bottom are
                # confirmed. S304:24 17.4.5.1 keeps only the openings, which are
                # outside the solid-wall scope.
                add(bar_area >= BAR_AREAS["15M"] - 1.0e-8, "Seismic reinforcement at panel edges",
                    (f"End vertical bar {wall.bar_size} = {bar_area:.0f} mm2; at least one 15M equivalent (200 mm2) is "
                     "required around each masonry panel."),
                    "16.4.5.1", check_id="ip.seismic_panel_edge_bars", demand=bar_area, limit=BAR_AREAS["15M"],
                    units="mm2", comparison=">=", tolerance=1e-8)
                add(wall.seismic_panel_reinforcement_confirmed, "Seismic reinforcement at the panel top and bottom",
                    ("Reinforcement equivalent to at least one 15M bar around each masonry panel (top and bottom) and "
                     "around each opening over 1000 mm in width or height, detailed to develop fy at corners and "
                     "splices: " + ("confirmed." if wall.seismic_panel_reinforcement_confirmed else
                                    "confirm (seismic_panel_reinforcement_confirmed).")),
                    "16.4.5.1", check_id="ip.seismic_panel_reinforcement", kind="review")
            # 16.4.5.4 / 17.4.5.4: continuous over the wall length, s <= 400 mm
            # (joint reinforcement only) or 1200 mm (bond beams only); one type
            # at a time here, so item (c) does not arise.
            kind = wall.horizontal_reinforcement_type
            if not has_steel:
                add(False, "Seismic horizontal reinforcement spacing and continuity",
                    "Horizontal seismic reinforcement is required and none is entered.",
                    f"{number}.4.5.4", check_id="ip.seismic_horizontal_spacing")
            else:
                h_limit = 400.0 if kind == "Joint reinforcement" else 1200.0
                spacing = wall.horizontal_reinforcement_spacing
                h_ok = spacing <= h_limit + 1.0e-8 and wall.horizontal_continuity_confirmed
                add(h_ok, "Seismic horizontal reinforcement spacing and continuity",
                    (f"{kind}: s = {spacing:.0f} mm; limit = {h_limit:.0f} mm "
                     f"({'joint reinforcement only' if kind == 'Joint reinforcement' else 'bond beams only'}); "
                     "continuous over the wall length "
                     + ("confirmed." if wall.horizontal_continuity_confirmed else "not confirmed.")
                     + f" The {_edition_clause(wall, '10.15.1.4', '11.15.1.4')} shear spacing still applies where "
                       "the steel is required for shear."),
                    f"{number}.4.5.4", check_id="ip.seismic_horizontal_spacing", demand=spacing, limit=h_limit,
                    units="mm", comparison="<=", tolerance=1e-8)
        if spacing_rule:
            # 16.4.5.3 / 17.4.5.3: s <= min(6(t + 10), 1200), continuous, except as
            # permitted by 16.5.2 / 17.5.2 for conventional construction: less than
            # min(12(t + 10), 2400) below 0.75 / SC1-SC3, min(6(t + 10), 1200) at
            # IEFaSa(0.2) >= 0.75 / SC4.
            spacing = section.bar_spacing
            assert spacing is not None
            t_plus = wall.thickness + 10.0
            general = min(6.0 * t_plus, 1200.0)
            if conventional:
                limit = general if high else min(12.0 * t_plus, 2400.0)
                ok = spacing < limit - 1.0e-9
                exception = f"{number}.5.2"
                clause = f"{number}.4.5.3 / {exception}" if applies else exception
                text = (f"Conventional construction (Rd = 1.5), {basis}: s_v = {spacing:.1f} mm; limit: less than "
                        f"min({'6' if high else '12'}(t + 10), {'1200' if high else '2400'}) = {limit:.0f} mm "
                        f"({exception} {('(b)' if s14 else 'b)') if high else ('(a)' if s14 else 'a)')}).")
                comparison = "<"
            else:
                limit = general
                ok = spacing <= general + 1.0e-8
                clause = f"{number}.4.5.3"
                text = (f"s_v = {spacing:.1f} mm; limit = min(6(t + 10), 1200) = {general:.0f} mm. Conventional "
                        f"construction (Rd = 1.5) may use the {number}.5.2 limit.")
                comparison = "<="
            add(ok, "Seismic vertical reinforcement spacing", text, clause, check_id="ip.seismic_vertical_spacing",
                demand=spacing, limit=limit, units="mm", comparison=comparison, tolerance=1e-8)
            if wall.vertical_bars_continuous:
                add(True, "Seismic vertical reinforcement continuity",
                    "Vertical bars are continuous over the wall height (laps permitted).", clause,
                    check_id="ip.seismic_vertical_continuity", kind="review")
            else:
                # R2 (audit 027ce19): "this reinforcement", the vertical seismic
                # steel at the maximum spacing, shall be continuous; bars beyond it
                # may be cut off under 12.4.8 / 13.4.8. Which bars continue is not
                # modelled, so the designer confirms it.
                continuing = (f"the bars that continue over the full height alone give the {minimum_clause} ratios and "
                              "meet the spacing limit above" if applies else
                              "the bars that continue over the full height meet the spacing limit above")
                confirmed = wall.seismic_vertical_continuous_confirmed
                add(confirmed, "Seismic vertical reinforcement continuity",
                    ("Some vertical bars are cut off within the height. The vertical seismic reinforcement shall be "
                     f"continuous; bars beyond it may be cut off under {'12.4.8' if s14 else '13.4.8'}. Which bars "
                     "continue is not modelled" + (" (the ratios above count every bar at the checked section)"
                                                   if applies else "")
                     + f", so the designer confirms that {continuing}. "
                     + ("Confirmed." if confirmed else "Not yet confirmed (seismic_vertical_continuous_confirmed).")),
                    clause, check_id="ip.seismic_vertical_continuity", kind="review")

        if wall.bond_pattern == "Stack pattern" and (wall.sfrs_wall is not False or applies):
            add(False, "Seismic running bond",
                (f"Stack pattern: shear walls designed to Clause {number} shall be built in 50 % running bond unless "
                 f"testing or analysis shows otherwise ({number}.1.2); record the test or analysis reference that "
                 "permits stack pattern."),
                f"{number}.1.2", check_id="ip.seismic_running_bond", kind="review")
        if reinforced and _ties_qualify(wall) and wall.sfrs_wall is not False and not conventional:
            longitudinal = BAR_PROPERTIES[wall.bar_size][1]
            hinge_limit = min(6.0 * longitudinal, 24.0 * wall.tie_diameter, 0.5 * wall.thickness)
            add(False, "Seismic compression-steel ties",
                (f"Compression steel is credited with ties at {wall.tie_spacing:g} mm "
                 f"({_edition_clause(wall, '12.2.1', '13.2.1')}). In the plastic "
                 f"hinge region of an Rd 2.0 or 3.0 wall, {number}.6.5 requires the {number}.11 buckling-prevention "
                 f"ties (hoops or seismic cross ties) at s <= min(6 db, 24 dt, 0.5 t) = {hinge_limit:.1f} mm with the "
                 f"{number}.11.6 Ash; confirm that the section is outside the hinge region, or that such ties are "
                 "provided."),
                f"{number}.6.5 / {number}.11.4", check_id="ip.seismic_compression_steel_ties", kind="review")

    if not reinforced:
        permitted = wall.urm_seismic_permitted or wall.seismic_exempt_4_1_8_1
        add(permitted, "URM seismic permission",
            ("Unreinforced shear walls declared permitted by the NBC height and importance limits." if
             wall.urm_seismic_permitted else
             "NBC 4.1.8.1 simplified procedure with the 4.1.8.1.(4) URM limits verified." if permitted else
             "Confirm that the NBC limits permit an unreinforced shear wall here: Table 4.1.8.9 (URM: 30 m in SC1, "
             "15 m in SC2, not permitted in SC3 or SC4), 4.1.8.10 (High Importance and post-disaster buildings) and "
             "4.1.8.1.(4) (register I-31). The S304 hazard limit is computed separately "
             "(Seismic limitation on unreinforced masonry)."),
            "NBC Table 4.1.8.9; 4.1.8.10", check_id="ip.urm_seismic_permission", kind="review")
        add(wall.urm_not_combined_confirmed, "Unreinforced shear wall not combined with reinforced shear walls",
            ("Unreinforced shear walls shall not be combined with reinforced shear walls that share the lateral load "
             "as a function of wall rigidity: "
             + ("confirmed." if wall.urm_not_combined_confirmed else "confirm (urm_not_combined_confirmed).")),
            "4.5.3; 16.2.2" if s14 else "5.5.3; 17.2.2", check_id="ip.urm_not_combined", kind="review")
    return checks


def _construction_checks(wall: WallInput, detailing: DetailingResult) -> list[Check]:
    """G9 (A11, ERV-4): construction rules the engine cannot compute.

    Toothed joints: S304-14 7.1.4 (PDF p49) / 10.1.3 (p72); S304:24 8.1.4 (p56)
    / 11.1.3 (p87). Lapped bars in one cell: 12.5.2.2 (p104) / 13.5.2.2 (p121),
    with the governing lap max(tension, compression). Ties in mortar joints:
    12.2.5 with 12.1.4 (p98 / p97) / 13.2.5 with 13.1.4 (p114); a tie shortfall
    only removes the compression-steel credit (F-070), so it is information.
    """
    checks: list[Check] = []
    s14 = wall.edition == "S304-14"
    reinforced = wall.wall_type != "Unreinforced masonry"
    confirmed = wall.no_toothed_joints_confirmed
    checks.append(Check(
        "pass" if confirmed else "blocked", "Toothed joints in shear wall",
        ("Toothed joints shall not be used in shear walls, except in single-storey buildings with the cells at the "
         "toothed joint reinforced with at least a 10M bar and grouted solid: "
         + ("confirmed." if confirmed else "confirm (no_toothed_joints_confirmed).")),
        _edition_clause(wall, "10.1.3", "11.1.3") if reinforced else _edition_clause(wall, "7.1.4", "8.1.4"),
        check_id="ip.toothed_joints", kind="review"))
    if reinforced and wall.splice_present and detailing.lap_required is not None:
        limit = min(detailing.lap_required / 5.0, 150.0)
        same_cell = wall.lap_bars_same_cell_confirmed
        checks.append(Check(
            "pass" if same_cell else "blocked", "Lapped bars in the same cell",
            (f"Non-contact lapped bars shall be in the same cell and not more than min(lap / 5, 150) = "
             f"min({detailing.lap_required:.1f} / 5, 150) = {limit:.0f} mm apart (governing required lap, tension or "
             "compression): " + ("confirmed." if same_cell else "confirm (lap_bars_same_cell_confirmed).")),
            _edition_clause(wall, "12.5.2.2", "13.5.2.2"), check_id="ip.lapped_bars_same_cell", kind="review",
            limit=limit, units="mm"))
    if reinforced and wall.compression_reinforcement_tied and wall.ties_in_mortar_joints:
        high = _seismic_high_hazard(wall)
        limit = _tie_joint_limit(wall)
        if high is None:
            text = (f"Ties in mortar joints with {_seismic_basis(wall)}: they are not permitted where "
                    f"{'IEFaSa(0.2) >= 0.75' if s14 else 'the Seismic Category is SC4'}, so the compression steel is "
                    "not credited until the hazard is entered.")
        elif high:
            text = (f"{_seismic_basis(wall)}: ties shall be in the grout, not in mortar joints "
                    f"({'IEFaSa(0.2) >= 0.75' if s14 else 'SC4'}). Compression steel is not credited.")
        else:
            fits = 3.0 <= wall.tie_diameter <= limit + 1.0e-9
            text = (f"Ties in mortar joints: diameter = {wall.tie_diameter:.2f} mm; permitted 3.0 to min(joint / 2, 5) "
                    f"= min({wall.mortar_joint_thickness:g} / 2, 5) = {limit:.2f} mm"
                    + ("." if fits else ". Compression steel is not credited."))
        checks.append(Check(
            "pass", "Tie location (mortar joint or grout)", text,
            _edition_clause(wall, "12.2.5 / 12.1.4", "13.2.5 / 13.1.4"), check_id="ip.tie_location", kind="info",
            demand=wall.tie_diameter, limit=limit, units="mm", comparison="<="))
    return checks


def _bar_cutoff_checks(
    wall: WallInput,
    section: SectionProperties,
    shear: ShearResult,
    detailing: DetailingResult,
) -> list[Check]:
    """G7 (A5, OP8, ER-9; register I-20): bars terminated within the wall height.

    Only for reinforced walls whose vertical bars are not continuous; the
    10.15.1.2 / 11.15.1.2 continuity of the minimum steel and the 12.4.8.3 /
    13.4.8.3 extension are checked in _checks.
    - 12.4.8.4 (S304-14 PDF p102) / 13.4.8.4 (S304:24 PDF p118): continuing
      bars embedded ld + max(d, 12 db) beyond the point where the terminated
      bars are no longer needed for flexure (_detailing_result). Not entered:
      INCOMPLETE (no default).
    - 12.4.8.5 / 13.4.8.5 (same pages): flexural steel is not terminated in a
      tension zone unless a) the shear at the cut-off <= 2/3 of that
      permitted, including the shear steel provided, or b) stirrup area in
      excess of that required for shear and tension is provided over 3/4 d
      from the cut-off, at least bw s/(3 fy) (S304-14; bw = overall web width
      = t for a wall, 2.3, PDF p29) or t s/(3 fy) (S304:24), with s <=
      d/(8 beta_b) (beta_b: S304-14 2.3, PDF p34; S304:24 3.2, PDF p41).
      Neither edition prints a condition c). Taken: the cut-off is in a
      tension zone (in-plane load reverses); the horizontal steel credited in
      Vs is the stirrup steel, uniform over the height. d in b), for the
      spacing limit and the 3/4 d extent, is the d each edition defines:
      S304-14 2.3 (PDF p29), to the centroid of the tension reinforcement,
      taken as the tension-half centroid used for dv (register I-6; G7
      review); S304:24 3.2 (PDF p34), to the centroid of the extreme layer of
      tension reinforcement, the end bar (final review, F6 / F10). d in
      12.4.8.3 / 12.4.8.4 and 13.4.8.3 / 13.4.8.4 is the depth of the extreme
      tension bar in both editions (textbook 7.4.1). OP8: the case's Vf
      and this section's Vr stand for the cut-off point, which the detail
      says; Vr is not available without the case Pd (INCOMPLETE).
    """

    s14 = wall.edition == "S304-14"
    checks: list[Check] = []
    depth = max(section.bar_positions)
    if s14:
        cutoff_depth, tension_count = _tension_centroid_depth(wall, section)
        cutoff_depth_text = (f"to the centroid of the {tension_count} bars in the tension half (x >= 0.5 lw, register "
                             "I-6; 2.3, PDF p29)")
    else:
        cutoff_depth = depth
        cutoff_depth_text = "= depth of the extreme tension bar (S304:24 3.2, PDF p34)"
    diameter = detailing.vertical_bar_diameter
    ld = detailing.vertical_development_required or 0.0
    required = detailing.continuing_embedment_required
    provided = wall.continuing_bar_embedment
    embedment_ok = provided is not None and provided >= required - 1.0e-8
    checks.append(Check(
        "pass" if embedment_ok else "blocked",
        "Embedment of continuing vertical bars",
        ("Embedment not entered (continuing_bar_embedment)" if provided is None else f"Provided = {provided:.0f} mm")
        + f"; required = ld + max(d, 12 db) = {ld:.1f} + max({depth:.0f}, {12.0 * diameter:.1f}) = {required:.1f} mm "
        "beyond the point where the terminated bars are no longer needed for flexure (continuing bars taken as the "
        f"checked {wall.bar_size} bars, fy = {wall.fy:.0f} MPa; d = depth of the extreme tension bar).",
        _edition_clause(wall, "12.4.8.4", "13.4.8.4"),
        check_id="ip.continuing_bar_embedment",
        kind="numeric",
        demand=provided,
        limit=required,
        units="mm",
        comparison=">=",
        tolerance=1e-8,
        unresolved="incomplete" if provided is None else "",
    ))

    title, clause, check_id = ("Bar cut-off in a tension zone", _edition_clause(wall, "12.4.8.5", "13.4.8.5"),
                               "ip.bar_cutoff_in_tension_zone")
    taken = (" Taken: the cut-off is in a tension zone (in-plane load reverses); the Vf of this case and the Vr of "
             "this section stand for the cut-off point (at the cut-off height Pd and Mf/(Vf dv) differ: where Pd "
             "there is much smaller, check that section as its own case); the horizontal steel credited in Vs is "
             f"uniform over 3/4 d = {0.75 * cutoff_depth:.0f} mm above the cut-off; d = {cutoff_depth:.0f} mm "
             f"{cutoff_depth_text}.")
    vf = wall.factored_shear
    vr = shear.resistance
    if vr is None:
        checks.append(Check("blocked", title, "Vr is not available for this case (see the diagonal shear check), so "
                            "neither a) nor b) can be checked." + taken, clause, check_id=check_id, kind="numeric",
                            unresolved="incomplete"))
        return checks
    condition_a = vf <= 2.0 / 3.0 * vr + 1.0e-9
    spacing = wall.horizontal_reinforcement_spacing
    area = shear.horizontal_area_credited
    needed = shear.required_horizontal_area
    minimum_excess = wall.thickness * spacing / (3.0 * wall.horizontal_fy)
    spacing_limit = cutoff_depth / (8.0 * wall.cutoff_area_ratio)
    width = "bw" if s14 else "t"
    if area <= 0.0:
        excess_ok = False
        b_text = "b) not met: no horizontal steel is credited as shear reinforcement"
    elif needed is None:
        excess_ok = False
        b_text = "b) not met: the shear steel required cannot be computed (Vf exceeds the shear cap Vr,max)"
    else:
        excess = area - needed
        excess_ok = excess >= minimum_excess - 1.0e-9
        b_text = (
            f"b) excess horizontal steel = {area:.1f} - {needed:.1f} = {excess:.1f} mm2 per s "
            f"({'>=' if excess_ok else 'not >='} {width} s/(3 fy) = {wall.thickness:.0f} x {spacing:.0f}/(3 x "
            f"{wall.horizontal_fy:.0f}) = {minimum_excess:.1f} mm2)"
        )
    spacing_ok = spacing <= spacing_limit + 1.0e-8
    if area > 0.0:
        # G7 review: the spacing limit is for horizontal steel that exists.
        b_text += (f"; s = {spacing:.0f} mm {'<=' if spacing_ok else '>'} d/(8 beta_b) = {cutoff_depth:.0f}/(8 x "
                   f"{wall.cutoff_area_ratio:.2f}) = {spacing_limit:.0f} mm")
    condition_b = excess_ok and spacing_ok
    # Demand and limit are those of a) (Vf <= 2/3 Vr), except when the item
    # passes on b) alone, which is not one ratio (G7 review).
    on_a = condition_a or not condition_b
    checks.append(Check(
        "pass" if condition_a or condition_b else "blocked",
        title,
        f"a) Vf = {vf:.1f} kN {'<=' if condition_a else '>'} 2/3 Vr = {2.0 / 3.0 * vr:.1f} kN (Vr = {vr:.1f} kN, "
        f"including the shear steel credited); {b_text}. One of a) or b) is needed: "
        + ("met." if condition_a or condition_b else "neither is met.") + taken,
        clause,
        check_id=check_id,
        kind="numeric",
        demand=vf if on_a else None,
        limit=2.0 / 3.0 * vr if on_a else None,
        units="kN" if on_a else "",
        comparison="<=" if on_a else None,
        tolerance=1e-9 if on_a else 0.0,
    ))
    return checks


def _checks(
    wall: WallInput,
    section: SectionProperties,
    axial_cap: float,
    tension_cap: float,
    moment_resistance: float | None,
    shear: ShearResult,
    sliding: SlidingResult,
    detailing: DetailingResult,
    stability: StabilityResult,
    self_weight: float,
    pd: float | None,
    flexure: _Flexure | None = None,
) -> tuple[Check, ...]:
    flexure = flexure or _Flexure()
    checks: list[Check] = []

    def add_check(level: CheckLevel, title: str, detail: str, clause: str, category: str = "additional",
                  *, check_id: str = "", kind: str = "numeric", demand: float | None = None,
                  limit: float | None = None, units: str = "", comparison: str | None = None,
                  tolerance: float = 0.0, unresolved: Unresolved = "") -> None:
        checks.append(Check(level, title, detail, clause, category, check_id, kind, demand,
                            limit, units, comparison, tolerance, unresolved))

    def add(ok: bool, title: str, detail: str, clause: str, category: str = "additional",
            *, check_id: str = "", kind: str = "numeric", demand: float | None = None,
            limit: float | None = None, units: str = "", comparison: str | None = None,
            tolerance: float = 0.0, unresolved: Unresolved = "") -> None:
        add_check("pass" if ok else "blocked", title, detail, clause, category,
                  check_id=check_id, kind=kind, demand=demand, limit=limit, units=units,
                  comparison=comparison, tolerance=tolerance, unresolved="" if ok else unresolved)

    reinforced = wall.wall_type != "Unreinforced masonry"
    flex_prefix = ("7" if wall.edition == "S304-14" else "8") if not reinforced else ("10" if wall.edition == "S304-14" else "11")
    flex_clause = f"{flex_prefix}.2 / {flex_prefix}.4"
    development_text = ""
    if reinforced and flexure.kdev < 1.0:
        development_text = (f" Bars developed over {wall.available_vertical_development:.0f} mm < ld "
                            f"{flexure.vertical_ld:.1f} mm: tension stress capped at kdev fy = {flexure.kdev:.4f} x "
                            f"{wall.fy:.0f} = {flexure.kdev * wall.fy:.1f} MPa (register I-13).")
    if wall.factored_axial >= 0.0:
        add(
            wall.factored_axial <= axial_cap + 1.0e-8,
            "Maximum compression resistance",
            f"Pf = {wall.factored_axial:.2f} kN; Pr,max = {axial_cap:.2f} kN.",
            flex_clause,
            "resistance",
            check_id="ip.maximum_compression_resistance",
            kind="numeric",
            demand=wall.factored_axial,
            limit=axial_cap,
            units="kN",
            comparison="<=",
            tolerance=1e-8,
        )
    else:
        # Final review: an unreinforced wall has Tr,max = 0, its axial tensile strength being zero (S304-14
        # 5.2.3 PDF p47 / S304:24 6.2.3 PDF p54), so any net axial tension fails here.
        urm_tension_text = ("" if reinforced else
                            f" Unreinforced masonry has no axial tensile strength "
                            f"({_edition_clause(wall, '5.2.3', '6.2.3')}).")
        add(
            -wall.factored_axial <= tension_cap + 1.0e-8,
            "Maximum axial-tension resistance",
            f"|Pf| = {-wall.factored_axial:.2f} kN; Tr,max = {tension_cap:.2f} kN." + urm_tension_text
            + development_text,
            flex_clause if reinforced else f"{flex_clause}; {_edition_clause(wall, '5.2.3', '6.2.3')}",
            "resistance",
            check_id="ip.maximum_axial_tension_resistance",
            kind="numeric",
            demand=-wall.factored_axial,
            limit=tension_cap,
            units="kN",
            comparison="<=",
            tolerance=1e-8,
        )
    squat = reinforced and wall.height / wall.length < 1.0
    pm_clause = flex_clause + ("; " + _edition_clause(wall, "10.2.8", "11.2.8") if squat else "")
    deep_unsupported = moment_resistance is None and flexure.reason == "deep_section_model_outside_range"
    if moment_resistance is not None:
        method_text = ""
        if wall.wall_type == "Partially grouted reinforced masonry" and flexure.alternate_mr is not None:
            if wall.partial_grout_method == "Use lower of discrete and smeared":
                method_text = (f" (lower of Discrete and Smeared: {flexure.curve_method} governs, "
                               f"{flexure.alternate_method} {flexure.alternate_mr:.2f} kN-m; tool-side conservative "
                               "envelope; register I-9)")
            elif flexure.curve_method == "Discrete":
                method_text = (f" (Discrete, Table 4 Note 3: grouted and ungrouted parts treated separately; Smeared "
                               f"{flexure.alternate_mr:.2f} kN-m, a tool idealization; register I-9)")
            else:
                method_text = (f" (Smeared, tool idealization selected; Discrete, Table 4 Note 3, "
                               f"{flexure.alternate_mr:.2f} kN-m; register I-9)")
        resistance_text = f"Mr(Pf) = {moment_resistance:.2f} kN-m{method_text}."
    elif deep_unsupported:
        note = flexure.point.note if flexure.point is not None else ""
        # G14 (G2 open point): only S304:24 11.2.8 has the strut-and-tie Note (PDF p88); S304-14 10.2.8 (PDF
        # p74) has none.
        resistance_text = (f"Mr not defined: the deep-section model ({_edition_clause(wall, '10.2.8', '11.2.8')}) is "
                           f"outside its range at this Pf ({note}); a more detailed analysis (e.g. strut-and-tie"
                           f"{_edition_clause(wall, '', ', 11.2.8 Note')}) is required.")
    elif not reinforced and wall.factored_axial < 0.0:
        resistance_text = (f"no resistance is defined at this axial load: net axial tension on unreinforced "
                           f"masonry, whose axial tensile strength is zero "
                           f"({_edition_clause(wall, '5.2.3', '6.2.3')}).")
    else:
        resistance_text = "no resistance is defined at this axial load."
    pm_detail = f"Mf = {wall.factored_moment:.2f} kN-m; {resistance_text}"
    if not reinforced and wall.flashing_at_section:
        pm_detail += f" ft = 0: a flashing goes through the wall at the checked section ({_ft_clause(wall)})."
    if squat:
        pm_detail += " " + _squat_text(wall, flexure.point)
    pm_detail += development_text
    add(
        moment_resistance is not None
        and wall.factored_moment <= moment_resistance + 1.0e-8,
        "Axial load plus in-plane moment",
        pm_detail,
        pm_clause,
        "resistance",
        check_id="ip.axial_load_plus_in_plane_moment",
        kind="numeric",
        demand=wall.factored_moment,
        limit=moment_resistance,
        units="kNm",
        comparison="<=",
        tolerance=1e-8,
        unresolved="unsupported" if deep_unsupported else "",
    )
    # C1 / C2: unreinforced walls 7.10.2 (S304-14 PDF p55-56) / 8.10.2 (S304:24
    # PDF p63); reinforced walls 10.10.2 (PDF p80-81) / 11.10.2 (PDF p95-96).
    shear_clause = (_edition_clause(wall, "10.10.2", "11.10.2") if reinforced
                    else _edition_clause(wall, "7.10.2", "8.10.2"))
    shear_detail = (f"Vf = {wall.factored_shear:.2f} kN; "
                    + (f"Vr = {shear.resistance:.2f} kN." if shear.resistance is not None else f"Vr not evaluated: {PD_REQUIRED}."))
    if shear_governing_term(shear) == "Vr,max":
        # G10 (UI-4): say when the cap, not Vm + Vs, sets Vr.
        shear_detail += (f" Vr,max governs: Vm + Vs = {shear.uncapped_resistance:.2f} kN > Vr,max = "
                         f"{shear.maximum_resistance:.2f} kN ({_vr_max_clause(wall)}).")
    if not reinforced and wall.edition == "S304:24":
        # 8.10.2.3 (PDF p63, June 2025 errata): the detail names the clause (register I-5).
        shear_detail += f" {S304_24_URM_VM_NOTE} (register I-5)."
    if reinforced and wall.edition == "S304-14":
        shear_detail += f" dv = {shear.effective_depth:.1f} mm: {shear.effective_depth_basis}."
    if reinforced and shear.horizontal_credit_basis.startswith("Vs not credited"):
        # UI-2: an unreinforced wall has no Vs term (7.10.2 / 8.10.2), so no credit text.
        shear_detail += f" {shear.horizontal_credit_basis}."
    add(
        shear.resistance is not None and wall.factored_shear <= shear.resistance + 1.0e-8,
        "Diagonal shear",
        shear_detail,
        shear_clause,
        "resistance",
        check_id="ip.diagonal_shear",
        kind="numeric",
        demand=wall.factored_shear,
        limit=shear.resistance,
        units="kN",
        comparison="<=",
        tolerance=1e-8,
        unresolved="incomplete" if shear.resistance is None else "",
    )
    # G8 (R3, OP3): the computed Auc (none entered) sets Vr,slide when the
    # shear-bond route is the greater route.
    computed_auc_governs = (
        sliding.bond_route is not None
        and sliding.reinforced_route is not None
        and wall.uncracked_area_fraction is None
        and sliding.uncracked_area > 0.0
        and sliding.bond_route >= sliding.reinforced_route - 1.0e-9
    )
    add(
        sliding.resistance is not None and wall.factored_shear <= sliding.resistance + 1.0e-8,
        "Sliding shear",
        f"Vf = {wall.factored_shear:.2f} kN; "
        + (f"Vr,slide = {sliding.resistance:.2f} kN ({sliding.method})." if sliding.resistance is not None
           else f"Vr,slide not evaluated ({sliding.method}).")
        + (f" Auc = {sliding.uncracked_area:.0f} mm2 is {AUC_IN_PLANE_ONLY}; where out-of-plane loads acting "
           "with them crack the wall, enter a reduced Auc/Ae for this case." if computed_auc_governs else ""),
        _sliding_clause(wall),
        "resistance",
        check_id="ip.sliding_shear",
        kind="numeric",
        demand=wall.factored_shear,
        limit=sliding.resistance,
        units="kN",
        comparison="<=",
        tolerance=1e-8,
        unresolved="incomplete" if sliding.resistance is None else "",
    )
    if _urm_dowels_entered(wall):
        # B3 / ER-6: information; the sliding check above carries the number.
        add_check("pass", "Unreinforced-wall base dowels", _urm_dowel_detail(wall, sliding, detailing, _pd_used(wall, pd)),
                  _edition_clause(wall, "7.10.5.1 / 12.4.2.3 / 12.1.3", "8.10.5 / 3.2 (C) / 13.4.2.3 / 13.1.3"),
                  check_id="ip.unreinforced_base_dowels", kind="info")
    computed_auc = sliding.computed_uncracked_area
    entered_auc = (None if wall.uncracked_area_fraction is None
                   else wall.uncracked_area_fraction * section.area)
    if (computed_auc is not None and entered_auc is not None and wall.factored_axial >= 0.0
            and not wall.flashing_at_section and entered_auc > computed_auc + 1.0e-6):
        # G8 (ER-11, ND-M4): an entered Auc above the in-plane section state is
        # used only once the designer confirms it; until then Vr,slide uses the
        # computed value and this review item is BLOCKED.
        stated = (f"Entered Auc/Ae = {wall.uncracked_area_fraction:.3f} ({entered_auc:.0f} mm2) exceeds the computed "
                  f"in-plane value {computed_auc:.0f} mm2 = {computed_auc / section.area:.3f} Ae. ")
        add_check(
            "pass" if wall.uncracked_area_confirmed else "blocked",
            "Entered Auc above the computed in-plane value",
            stated + ("Confirmed by the designer's analysis of in-plane and out-of-plane cracking: the entered value is "
                      "used." if wall.uncracked_area_confirmed else
                      "Until the entry is confirmed by your own analysis of in-plane and out-of-plane cracking, "
                      "Vr,slide uses the computed value; confirm it, or enter a value at or below the computed one."),
            _bond_route_clause(wall),
            check_id="ip.uncracked_area_above_computed",
            kind="review",
        )
    if (computed_auc_governs and sliding.reinforced_route is not None and sliding.bond_route is not None
            and wall.factored_shear > sliding.reinforced_route + 1.0e-8
            and wall.factored_shear <= sliding.bond_route + 1.0e-8
            and wall.oop_check_provided and wall.oop_utilization > 0.0):
        # G8 (R3, OP3): the computed Auc has the in-plane actions only, the
        # sliding check passes only through its shear-bond term, and the linked
        # out-of-plane record of this case shows out-of-plane load. The Auc
        # definition (S304-14 7.10.5.1, PDF p57; S304:24 3.2, PDF p34) names
        # out-of-plane loads as a second cause of cracking, so the case needs
        # its own Auc/Ae.
        add(
            False,
            "Uncracked shear-bond area Auc and out-of-plane loads",
            f"Vf = {wall.factored_shear:.2f} kN exceeds the friction route {sliding.reinforced_route:.2f} kN, so the "
            f"shear-bond term with Auc = {sliding.uncracked_area:.0f} mm2 is needed (Vr,slide = "
            f"{sliding.bond_route:.2f} kN). That Auc is {AUC_IN_PLANE_ONLY}, and the linked out-of-plane record "
            f"of this case has a utilization of {wall.oop_utilization:.2f}: out-of-plane loads acting with the "
            "in-plane loads can crack the wall (Auc definition). Enter this case's Auc/Ae from an analysis of both; "
            f"a value at or below {sliding.uncracked_area / section.area:.3f} Ae is used as entered.",
            _bond_route_clause(wall),
            check_id="ip.sliding_auc_out_of_plane",
            kind="numeric",
            unresolved="incomplete",
        )
    if shear.flexural_reinforcement_distribution_assumed:
        add(
            False,
            "Flexural reinforcement distribution declared",
            f"Two-bar wall with d = {max(section.bar_positions):.1f} mm: dv = max(0.9 d, 0.72 lw) = "
            f"{shear.effective_depth:.1f} mm (S304-14 2.3) < 0.8 lw = {0.8 * wall.length:.1f} mm. Declare whether "
            "the flexural reinforcement is distributed along the length (flexural_reinforcement_distributed); "
            "max(0.9 d, 0.72 lw) is used until then (register I-8).",
            "10.10.2.1",
            check_id="ip.flexural_reinforcement_distribution_declared",
            kind="numeric",
            unresolved="incomplete",
        )

    if reinforced:
        assert section.bar_spacing is not None
        area = BAR_AREAS[wall.bar_size]
        count = len(section.bar_positions)
        spacing_v = section.bar_spacing
        four_t = 4.0 * wall.thickness
        if spacing_v > four_t + 1.0e-9:
            minimum = 0.00125 * wall.thickness * four_t
            minimum_ok = area >= minimum - 1.0e-8
            minimum_numbers = dict(demand=area, limit=minimum)
            minimum_detail = (f"s = {spacing_v:.1f} mm > 4t = {four_t:.0f} mm: each bar As,bar = {area:.1f} mm2 "
                              f"{'>=' if minimum_ok else '<'} 0.00125 (4t x t) = {minimum:.1f} mm2.")
        else:
            # S304-14 10.15.1.1 (PDF p84) / S304:24 11.15.1.1 (PDF p101): total
            # bar area >= 0.00125 Ag for s <= 4t; no end-bar condition (ND-6,
            # register I-18).
            total, total_limit = count * area, 0.00125 * wall.thickness * wall.length
            minimum_ok = total >= total_limit - 1.0e-8
            minimum_numbers = dict(demand=total, limit=total_limit)
            minimum_detail = (f"s = {spacing_v:.1f} mm <= 4t = {four_t:.0f} mm: total As = {total:.1f} mm2 "
                              f"{'>=' if minimum_ok else '<'} 0.00125 t lw = {total_limit:.1f} mm2 (0.00125 Ag; "
                              "register I-18).")
        add(
            minimum_ok,
            "Minimum vertical reinforcement",
            minimum_detail,
            "10.15.1.1" if wall.edition == "S304-14" else "11.15.1.1",
            check_id="ip.minimum_vertical_reinforcement",
            kind="numeric",
            units="mm2",
            comparison=">=",
            tolerance=1e-8,
            **minimum_numbers,
        )
        ratio = area / (
            wall.thickness * min(section.bar_spacing, 4.0 * wall.thickness)
        )
        add(
            ratio <= 0.02 + 1.0e-12,
            "Maximum vertical reinforcement",
            f"Vertical steel ratio = {100.0 * ratio:.3f}%; limit = 2.000%.",
            "10.15.2" if wall.edition == "S304-14" else "11.15.2",
            check_id="ip.maximum_vertical_reinforcement",
            kind="numeric",
            demand=ratio,
            limit=0.02,
            units="ratio",
            comparison="<=",
            tolerance=1e-12,
        )
        add(
            section.bar_spacing <= 2400.0 + 1.0e-8,
            "Maximum vertical-bar spacing",
            f"s_v = {section.bar_spacing:.1f} mm; limit = 2400 mm.",
            "10.15.1.2" if wall.edition == "S304-14" else "11.15.1.2",
            check_id="ip.maximum_vertical_bar_spacing",
            kind="numeric",
            demand=section.bar_spacing,
            limit=2400.0,
            units="mm",
            comparison="<=",
            tolerance=1e-8,
        )
        add(
            wall.end_bar_distance <= 200.0 + 1.0e-8,
            "Vertical reinforcement at wall ends",
            f"End-bar distance = {wall.end_bar_distance:.1f} mm; limit = 200 mm. The 200 mm end-cell limit is this model's interpretation of the end-of-wall requirement, not a value given by the standard.",
            "10.15.1.2" if wall.edition == "S304-14" else "11.15.1.2",
            check_id="ip.vertical_reinforcement_at_wall_ends",
            kind="numeric",
            demand=wall.end_bar_distance,
            limit=200.0,
            units="mm",
            comparison="<=",
            tolerance=1e-8,
        )
        add(
            detailing.vertical_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
            "Vertical bar fit in masonry cell",
            f"Bar diameter = {detailing.vertical_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
            "12.1.3" if wall.edition == "S304-14" else "13.1.3",
            check_id="ip.vertical_bar_fit_in_masonry_cell",
            kind="numeric",
            demand=detailing.vertical_bar_diameter,
            limit=detailing.vertical_clearance_limit,
            units="mm",
            comparison="<=",
            tolerance=1e-8,
        )
        add(
            wall.available_vertical_development >= detailing.vertical_development_required - 1.0e-8,
            "Vertical-bar development at critical section",
            f"Available = {wall.available_vertical_development:.0f} mm; required = "
            f"{detailing.vertical_development_required:.1f} mm ({detailing.vertical_development_basis}).",
            "12.4.2.1 / 12.4.2.3 / 12.4.2.4" if wall.edition == "S304-14" else "13.4.2.1 / 13.4.2.3 / 13.4.2.4",
            check_id="ip.vertical_bar_development_at_critical_section",
            kind="numeric",
            demand=wall.available_vertical_development,
            limit=detailing.vertical_development_required,
            units="mm",
            comparison=">=",
            tolerance=1e-8,
        )
        if detailing.vertical_compression_development is not None:
            # G6 (A8): S304-14 12.4.1.1 (PDF p98) / S304:24 13.4.1.1 (PDF p115):
            # the compression in the credited tied bars is developed on each side
            # of the section; ld per 12.4.3 (PDF p100) / 13.4.3 (PDF p116).
            add(
                wall.available_vertical_development >= detailing.vertical_compression_development - 1.0e-8,
                "Vertical-bar compression development",
                f"Tied compression steel is credited. Available = {wall.available_vertical_development:.0f} mm; "
                f"required = {detailing.vertical_compression_development:.1f} mm ({_compression_development(wall)[1]}).",
                _edition_clause(wall, "12.4.1.1 / 12.4.3", "13.4.1.1 / 13.4.3"),
                check_id="ip.vertical_bar_compression_development",
                kind="numeric",
                demand=wall.available_vertical_development,
                limit=detailing.vertical_compression_development,
                units="mm",
                comparison=">=",
                tolerance=1e-8,
            )
        if wall.splice_present and detailing.lap_required is not None:
            if wall.splice_class == "A":
                add(
                    wall.class_a_splice_confirmed,
                    "Class A splice eligibility",
                    "Requires at least twice the steel area required by analysis and no more than 50% spliced within the lap length.",
                    "12.5.4.1" if wall.edition == "S304-14" else "13.5.4.1 / Table 11",
                    check_id="ip.class_a_splice_eligibility",
                    kind="review",
                )
            lap_basis = ("Class A length 1.0 ld (eligibility confirmed)" if wall.splice_class == "A" and wall.class_a_splice_confirmed
                         else "Class A requested, eligibility not confirmed: Class B length 1.3 ld used" if wall.splice_class == "A"
                         else "Class B length 1.3 ld")
            # G6 (A8): the tension lap is checked on its own; a credited
            # compression lap is the separate item below.
            tension_lap = detailing.tension_lap_required
            class_a_length = wall.splice_class == "A" and wall.class_a_splice_confirmed
            lap_basis += (f"; tension lap max(300, {'1.0' if class_a_length else '1.3'} ld) = {tension_lap:.1f} mm, "
                          f"ld = {detailing.vertical_development_required:.1f} mm")
            add(
                wall.provided_lap_length is not None
                and wall.provided_lap_length >= tension_lap - 1.0e-8,
                f"Class {wall.splice_class} tension lap splice",
                (f"Provided = {wall.provided_lap_length:.0f} mm; required = {tension_lap:.1f} mm ({lap_basis})."
                 if wall.provided_lap_length is not None else
                 f"Lap length not entered; required = {tension_lap:.1f} mm ({lap_basis})."),
                "12.5.4.2" if wall.edition == "S304-14" else "13.5.4.2",
                check_id="ip.class_tension_lap_splice",
                kind="numeric",
                demand=wall.provided_lap_length,
                limit=tension_lap,
                units="mm",
                comparison=">=",
                tolerance=1e-8,
                unresolved="incomplete" if wall.provided_lap_length is None else "",
            )
            if detailing.compression_lap_required is not None:
                # G6 (A8, ER-10): S304-14 12.5.5.1 / 12.5.5.4 (PDF p105); S304:24
                # 13.5.5.1 (PDF p122) / 13.5.5.4 (PDF p123).
                compression_text = _compression_lap(wall)[2]
                add(
                    wall.provided_lap_length is not None
                    and wall.provided_lap_length >= detailing.compression_lap_required - 1.0e-8,
                    "Compression lap splice",
                    "Tied compression steel is credited, so the lap is also a compression lap. "
                    + (f"Provided = {wall.provided_lap_length:.0f} mm; " if wall.provided_lap_length is not None
                       else "Lap length not entered; ")
                    + f"required = {detailing.compression_lap_required:.1f} mm: {compression_text}.",
                    _edition_clause(wall, "12.5.5.1 / 12.5.5.4", "13.5.5.1 / 13.5.5.4"),
                    check_id="ip.compression_lap_splice",
                    kind="numeric",
                    demand=wall.provided_lap_length,
                    limit=detailing.compression_lap_required,
                    units="mm",
                    comparison=">=",
                    tolerance=1e-8,
                    unresolved="incomplete" if wall.provided_lap_length is None else "",
                )
        # G7 (A5, ER-9; register I-20): S304-14 10.15.1.2 and Note (PDF p84) /
        # S304:24 11.15.1.2 and Note (PDF p101): only steel above the 10.15.1.1 /
        # 11.15.1.1 minimum may be terminated (12.4.8 / 13.4.8). The bars above
        # the cut-off are not modelled, so the continuity of the minimum is a
        # review item. This reverses PR #1's UNSUPPORTED result for every wall
        # with terminated bars.
        continuity_clause = _edition_clause(wall, "10.15.1.2(a)/(b)", "11.15.1.2 a)/b)")
        if wall.vertical_bars_continuous:
            add(True, "Minimum vertical reinforcement continuity",
                "Bars are declared continuous over the wall height (register I-20).", continuity_clause,
                check_id="ip.minimum_vertical_reinforcement_continuity", kind="review")
        else:
            item_a, item_b = _edition_clause(wall, "(a)", "a)"), _edition_clause(wall, "(b)", "b)")
            if wall.wall_role == "loadbearing_shear_wall":
                continuity_need = f"continuous over the height of the wall (loadbearing wall, item {item_b})"
            elif wall.wall_role == "non_loadbearing_shear_wall":
                continuity_need = f"continuous between lateral supports (non-loadbearing wall, item {item_a})"
            else:
                continuity_need = (f"continuous over the height of a loadbearing wall (item {item_b}) or between "
                                   f"lateral supports of a non-loadbearing wall (item {item_a})")
            add(
                wall.minimum_vertical_continuous_confirmed,
                "Minimum vertical reinforcement continuity",
                f"Vertical bars are terminated within the wall height. The "
                f"{_edition_clause(wall, '10.15.1.1', '11.15.1.1')} minimum vertical reinforcement shall be "
                f"{continuity_need}; only steel above that minimum may be terminated (Note: "
                f"{_edition_clause(wall, 'Clause 12', 'Clause 13')}). The bars above the cut-off are not modelled, so "
                f"the designer confirms this: "
                + ("confirmed." if wall.minimum_vertical_continuous_confirmed else "not confirmed.")
                + " (register I-20)",
                continuity_clause,
                check_id="ip.minimum_vertical_reinforcement_continuity",
                kind="review",
            )
        if wall.vertical_bars_continuous:
            add(True, "Vertical-bar continuity or termination extension", "Bars are continuous over the wall height.",
                "12.4.8.3" if wall.edition == "S304-14" else "13.4.8.3",
                check_id="ip.vertical_bar_continuity_or_termination_extension", kind="numeric")
        else:
            extension = wall.available_termination_extension
            add(
                extension is not None and extension >= detailing.termination_extension_required - 1.0e-8,
                "Vertical-bar continuity or termination extension",
                ("Extension not entered (available_termination_extension)" if extension is None
                 else f"Available extension = {extension:.0f} mm")
                + f"; required = {detailing.termination_extension_required:.0f} mm = max(d, 12 db) past the "
                "flexural cut-off (d = depth of the extreme tension bar).",
                "12.4.8.3" if wall.edition == "S304-14" else "13.4.8.3",
                check_id="ip.vertical_bar_continuity_or_termination_extension",
                kind="numeric",
                demand=extension,
                limit=detailing.termination_extension_required,
                units="mm",
                comparison=">=",
                tolerance=1e-8,
                unresolved="incomplete" if extension is None else "",
            )
        if not wall.vertical_bars_continuous and detailing.continuing_embedment_required is not None:
            checks.extend(_bar_cutoff_checks(wall, section, shear, detailing))
        if wall.compression_reinforcement_tied:
            _, longitudinal_diameter = BAR_PROPERTIES[wall.bar_size]
            tie_limit = min(
                16.0 * longitudinal_diameter,
                48.0 * wall.tie_diameter,
                wall.thickness,
            )
            credited = _ties_qualify(wall)
            shortfalls = []
            if wall.tie_spacing > tie_limit:
                shortfalls.append(f"spacing {wall.tie_spacing:g} mm > {tie_limit:.1f} mm")
            if wall.tie_diameter < 3.65:
                shortfalls.append(f"tie diameter {wall.tie_diameter:.2f} mm < 3.65 mm")
            if not wall.tie_arrangement_confirmed:
                shortfalls.append("tie arrangement not confirmed")
            if not _tie_location_ok(wall):
                # G9 (A11): 12.2.5 / 13.2.5 with 12.1.4 / 13.1.4 (ip.tie_location).
                shortfalls.append("ties in mortar joints not permitted or outside 3.0 to min(joint / 2, 5) mm "
                                  "(see the tie location)")
            # No clause requires ties; untied compression steel is only not
            # counted (10.2.7 / 11.2.7), so this is information (F-070).
            add_check(
                "pass",
                "Compression-reinforcement ties",
                (f"Compression steel credited: {'yes' if credited else 'no'}"
                 + (f" ({'; '.join(shortfalls)})" if shortfalls else "")
                 + f". Ties {wall.tie_diameter:.2f} mm (minimum 3.65 mm) at {wall.tie_spacing:g} mm; limit "
                 f"min(16 db, 48 dt, t) = {tie_limit:.1f} mm. Without the credit Pr,max and Mr exclude the compression "
                 "steel."),
                "12.2.1 (10.2.7)" if wall.edition == "S304-14" else "13.2.1 (11.2.7)",
                check_id="ip.compression_reinforcement_ties",
                kind="info",
            )
            add(
                wall.tie_arrangement_confirmed,
                "Compression-reinforcement tie arrangement",
                ("Tie arrangement confirmed: lateral support of every bar, hooks and placement." if wall.tie_arrangement_confirmed
                 else "Confirm the tie arrangement (lateral support of every bar, hooks and placement); the compression "
                      "steel is not credited until it is confirmed."),
                "12.2.6 (12.2.2, 12.2.5)" if wall.edition == "S304-14" else "13.2.6 (13.2.2, 13.2.5)",
                check_id="ip.compression_reinforcement_tie_arrangement",
                kind="review",
            )

        horizontal_type = wall.horizontal_reinforcement_type
        maximum_spacing = _horizontal_spacing_limit(wall)
        if horizontal_type != "None":
            required = shear.horizontal_steel_required
            bare = shear.resistance_without_horizontal_steel
            spacing_clause = _edition_clause(wall, "10.15.1.4", "11.15.1.4")
            not_required = ("" if required or bare is None else
                            f"Not required for in-plane shear: Vf = {wall.factored_shear:.2f} kN <= Vr without "
                            f"horizontal steel = {bare:.2f} kN; {spacing_clause} applies only where horizontal "
                            "reinforcement is required (register I-17).")
            undecided = ("" if required is not None else
                         " Vr without horizontal steel cannot be formed from the declared inputs (e.g. the case Pd "
                         f"or the grout type is not declared), so whether {spacing_clause} requires this steel is "
                         "undecided (register I-17).")
            # B1: say why the rule binds where the steel is required.
            if not required:
                required_text = ""
            elif wall.bond_pattern == "Stack pattern":
                required_text = (f"Required for in-plane shear: stack pattern, the horizontal steel ties the head joints "
                                 f"({_edition_clause(wall, '10.10.4', '11.10.4')}).")
            else:
                required_text = (f"Required for in-plane shear: Vf = {wall.factored_shear:.2f} kN > Vr without "
                                 f"horizontal steel = {bare:.2f} kN.")
            need = (not_required, undecided, required_text)
            # Final review (F2 / F4): in stack pattern the steel is required in any
            # case, to tie the head joints, but its end anchorage is a condition of
            # Vs only (12.4.11.2 / 13.4.11.2, "transverse reinforcement provided for
            # shear"), so that item binds only where Vs is needed for Vf.
            vs_need = need
            if wall.bond_pattern == "Stack pattern":
                vs_needed = None if bare is None else wall.factored_shear > bare + 1.0e-8
                anchorage_rule = _edition_clause(wall, "12.4.11.2", "13.4.11.2")
                vs_need = (
                    (f"Not required for Vs: Vf = {wall.factored_shear:.2f} kN <= Vr without horizontal steel = "
                     f"{bare:.2f} kN, and {anchorage_rule} is for transverse reinforcement provided for shear (register "
                     "I-17)." if vs_needed is False else ""),
                    (" Vr without horizontal steel cannot be formed from the declared inputs (e.g. the case Pd or the "
                     "grout type is not declared), so whether Vs, and with it this end anchorage, is needed is "
                     "undecided (register I-17)." if vs_needed is None else ""),
                    (f"Required for in-plane shear: Vf = {wall.factored_shear:.2f} kN > Vr without horizontal steel = "
                     f"{bare:.2f} kN." if vs_needed else ""))

            def requirement(ok: bool, title: str, detail: str, clause: str, *, check_id: str, kind: str = "numeric",
                            unresolved: Unresolved = "", need: tuple[str, str, str] = need,
                            **numbers: object) -> None:
                not_required, undecided, required_text = need
                if not_required:
                    add_check("pass", title, f"{not_required} {detail}", clause, check_id=check_id, kind="info")
                elif undecided and not ok and kind == "numeric" and not unresolved:
                    # Ground rule 2: a detail that binds only where the steel is
                    # required is INCOMPLETE, not FAIL, while that is undecided.
                    add(ok, title, detail + undecided, clause, check_id=check_id, kind=kind,
                        unresolved="incomplete", **numbers)  # type: ignore[arg-type]
                else:
                    add(ok, title, f"{required_text} {detail}" if required_text else detail, clause, check_id=check_id,
                        kind=kind, unresolved=unresolved, **numbers)  # type: ignore[arg-type]

            add(
                wall.horizontal_reinforcement_area > 0.0,
                "Horizontal reinforcement area supplied",
                f"Av = {wall.horizontal_reinforcement_area:.1f} mm2 at each level.",
                "Reinforcement layout",
                check_id="ip.horizontal_reinforcement_area_supplied",
                kind="numeric",
                demand=wall.horizontal_reinforcement_area,
                limit=0.0,
                units="mm2",
                comparison=">",
                tolerance=0.0,
            )
            horizontal_ratio = wall.horizontal_reinforcement_area / (
                wall.thickness * min(wall.horizontal_reinforcement_spacing, 4.0 * wall.thickness)
            )
            add(
                horizontal_ratio <= 0.02 + 1.0e-12,
                "Maximum horizontal reinforcement",
                f"Horizontal steel ratio = {100.0 * horizontal_ratio:.3f}%; limit = 2.000%.",
                "10.15.2" if wall.edition == "S304-14" else "11.15.2",
                check_id="ip.maximum_horizontal_reinforcement",
                kind="numeric",
                demand=horizontal_ratio,
                limit=0.02,
                units="ratio",
                comparison="<=",
                tolerance=1e-12,
            )
            beyond = wall.horizontal_reinforcement_spacing > maximum_spacing + 1.0e-8
            requirement(
                not beyond,
                "Horizontal shear-reinforcement spacing",
                f"Type = {horizontal_type}; s = {wall.horizontal_reinforcement_spacing:.1f} mm; limit = {maximum_spacing:.1f} mm."
                + (" Beyond the limit the steel is not credited (Vs = 0; register I-17)." if beyond else ""),
                spacing_clause,
                check_id="ip.horizontal_shear_reinforcement_spacing",
                demand=wall.horizontal_reinforcement_spacing,
                limit=maximum_spacing,
                units="mm",
                comparison="<=",
                tolerance=1e-8,
            )
            # End anchorage of bond-beam shear bars (F-080, ERV-1, G5 review; see
            # BOND_BEAM_ANCHORAGES): 12.4.11.2 / 13.4.11.2 (PDF p103 / p120)
            # anchor 10M / 15M hooked bars and mechanically anchored bars; an
            # S304-14 20M / 25M hook is accepted with ldh (register I-17); an
            # S304:24 one is not (11.10.2.1, PDF p95, names Clause 13.4). Joint
            # wire needs no end anchorage (10.15.3 / 11.15.3).
            beam_rule = _edition_clause(wall, "12.4.11.2", "13.4.11.2")
            if horizontal_type == "Bond beam bars":
                size = wall.horizontal_bar_size
                anchorage = wall.bond_beam_anchorage
                hook_rule = beam_rule + _edition_clause(wall, "(a)", " a)")
                exception = (f"{_edition_clause(wall, '12.4.5.1', '13.4.5.1')} applies \"except as provided in "
                             f"{_edition_clause(wall, '12.4.11', '13.4.11')}\"")
                not_permitted = _bond_beam_hook_not_permitted(wall)
                if anchorage is None:
                    anchorage_text = ("No end anchorage of the bond-beam bars at the wall ends is declared (straight bars, "
                                      "or not declared), so Vs is not credited. Vs needs mechanical anchorage developing "
                                      "fy, or a standard hook of 90 degrees or more around the end vertical bar for 10M "
                                      "and 15M bars.")
                elif anchorage == "mechanical":
                    anchorage_text = (f"{size} bars anchored at both wall ends by mechanical anchorage developing fy "
                                      f"(declared; {beam_rule}{_edition_clause(wall, '(b)', ' b)')}); no development "
                                      f"length is needed in addition ({_edition_clause(wall, '12.4.7.1', '13.4.7.1')}: a "
                                      "device shown by test to develop the bar).")
                elif size in HOOK_ANCHORED_BAR_SIZES:
                    anchorage_text = (f"{size} bars anchored at both wall ends by a standard stirrup hook of 90 degrees or "
                                      f"more around the end vertical bar (declared; {hook_rule}, 15M and smaller); the "
                                      f"hook needs no development length ldh ({exception}).")
                elif not_permitted:
                    anchorage_text = (f"{size} bars hooked at both wall ends (declared). 11.10.2.1 credits Vs only for "
                                      "horizontal shear reinforcement anchored in accordance with Clause 13.4 (17.7.5 / "
                                      "17.8.5.4 / 17.9.5.4 add hooks for SFRS walls of those classes, which this engine "
                                      "does not design); 13.4.11.2 a) allows a standard stirrup hook only for 15M and "
                                      f"smaller bars, so a {size} bar needs mechanical anchorage developing fy (13.4.11.2 "
                                      "b)). The hooked bars are not anchored and Vs is not credited.")
                else:
                    anchorage_text = (f"{size} bars hooked (90 degrees or more) around the end vertical bar at both wall "
                                      f"ends (declared). {hook_rule} allows the stirrup hook only for 15M and smaller "
                                      "bars; S304-14 10.10.2.1 does not call up 12.4.11 and the textbook (7.4.2) reads "
                                      "12.4.11.2 as the beam rule, so the hook is accepted at the wall end (register "
                                      "I-17, ERV-1). Outside 12.4.11 the hooked bar must be developed (12.4.1.1): "
                                      + ("ldh of 12.4.5 is checked under Bond-beam-bar development."
                                         if _bond_beam_hook_needs_ldh(wall) else
                                         "in stack pattern its straight ld across the head joint is checked (longer than "
                                         "ldh)."))
                if wall.bond_pattern == "Stack pattern":
                    anchorage_text += (f" The head-joint force Ch ({_edition_clause(wall, '10.10.4', '11.10.4')}) does not "
                                       "need this end anchorage: it needs continuous bars with their straight ld on both "
                                       "sides of the joint (Bond-beam-bar development).")
                requirement(
                    anchorage is not None and not not_permitted,
                    "Horizontal shear-reinforcement anchorage",
                    anchorage_text,
                    _edition_clause(wall, "12.4.11.2; 12.4.5", "11.10.2.1; 13.4.11.2"),
                    check_id="ip.horizontal_shear_reinforcement_anchorage",
                    unresolved="incomplete" if anchorage is None else "",
                    need=vs_need,
                )
            else:
                add_check(
                    "pass",
                    "Horizontal shear-reinforcement anchorage",
                    f"Joint reinforcement needs no end hook or mechanical anchorage: "
                    f"{_edition_clause(wall, '10.15.3', '11.15.3')} accepts wire that is continuous, spliced with a "
                    "Class B lap and fitted with prefabricated corner and intersection pieces (continuity and the "
                    "Class B lap are their own items); its development in the mortar is checked separately. "
                    f"{beam_rule}"
                    f"{_edition_clause(wall, '(b)', ' b)')} is the beam stirrup rule (S304-14 11.3.2.2; ERV-1; textbook "
                    "7.4.2: joint reinforcement needs no such anchorage).",
                    _edition_clause(wall, "10.15.3", "11.15.3"),
                    check_id="ip.horizontal_shear_reinforcement_anchorage",
                    kind="info",
                )
            if horizontal_type == "Joint reinforcement":
                continuity_text = ("Joint reinforcement continuous along the wall and at the top connection, with "
                                   "prefabricated corner and intersection pieces "
                                   f"({_edition_clause(wall, '10.15.3', '11.15.3')}): "
                                   + ("confirmed." if wall.horizontal_continuity_confirmed else "not confirmed.")
                                   + " The Class B lap of the wire splices is checked as its own item (G6).")
                continuity_clause = f"{spacing_clause}; {_edition_clause(wall, '10.15.3', '11.15.3')}"
            else:
                continuity_text = ("Continuity along the wall and at the top connection is confirmed."
                                   if wall.horizontal_continuity_confirmed else
                                   "Continuity along the wall and at the top connection has not been confirmed.")
                continuity_clause = spacing_clause
            requirement(
                wall.horizontal_continuity_confirmed,
                "Horizontal reinforcement continuity",
                continuity_text,
                continuity_clause,
                check_id="ip.horizontal_reinforcement_continuity",
                kind="review",
            )
            if horizontal_type == "Bond beam bars":
                add(
                    detailing.horizontal_bar_diameter is not None
                    and detailing.horizontal_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
                    "Bond-beam bar fit in masonry space",
                    f"Bar diameter = {detailing.horizontal_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
                    "12.1.3" if wall.edition == "S304-14" else "13.1.3",
                    check_id="ip.bond_beam_bar_fit_in_masonry_space",
                    kind="numeric",
                    demand=detailing.horizontal_bar_diameter,
                    limit=detailing.vertical_clearance_limit,
                    units="mm",
                    comparison="<=",
                    tolerance=1e-8,
                )
                group_width = _bond_beam_group(wall)[1]
                if group_width is not None:
                    # ERV-2: two or more bars side by side across the bond beam
                    # must fit inside the least clear cell dimension, at the
                    # clear spacing used for dcs. G6 review: cites the clauses,
                    # 12.1.1(c) / 13.1.1 c) (detailing for the geometry and
                    # clearance of reinforced cells) and 12.4.2.3 / 13.4.2.3
                    # (dcs), not "Reinforcement layout".
                    add(
                        group_width <= wall.least_clear_cell_dimension + 1.0e-8,
                        "Bond-beam bar group fit in the cell",
                        f"{wall.bars_per_bond_beam} bars per bond beam at {wall.bond_beam_bar_clear_spacing:g} mm clear: "
                        f"group width (n - 1)(clear spacing + db) + db = {group_width:.1f} mm; least clear cell = "
                        f"{wall.least_clear_cell_dimension:.1f} mm. A group that does not fit is not credited.",
                        _edition_clause(wall, "12.1.1(c); 12.4.2.3", "13.1.1 c); 13.4.2.3"),
                        check_id="ip.bond_beam_bar_group_fit",
                        kind="numeric",
                        demand=group_width,
                        limit=wall.least_clear_cell_dimension,
                        units="mm",
                        comparison="<=",
                        tolerance=1e-8,
                    )
                requirement(
                    wall.horizontal_reinforcement_area >= BAR_AREAS[wall.horizontal_bar_size] - 1.0e-8,
                    "Bond-beam reinforcement area",
                    f"Provided Av = {wall.horizontal_reinforcement_area:.1f} mm2; one {wall.horizontal_bar_size} bar requires {BAR_AREAS[wall.horizontal_bar_size]:.1f} mm2.",
                    "Reinforcement layout",
                    check_id="ip.bond_beam_reinforcement_area",
                    demand=wall.horizontal_reinforcement_area,
                    limit=BAR_AREAS[wall.horizontal_bar_size],
                    units="mm2",
                    comparison=">=",
                    tolerance=1e-8,
                )
                ld_horizontal = detailing.horizontal_development_required
                ld_information = ((f"straight ld = {ld_horizontal:.1f} mm ({detailing.horizontal_development_basis}); "
                                   f"{_k1_text(wall)}" if ld_horizontal is not None else
                                   f"straight ld not formed ({_bond_beam_layout(wall)[2]})"))
                if _bond_beam_end_anchored(wall):
                    # The declared end anchorage develops the bars (12.4.11.2 /
                    # 13.4.11.2; ERV-1, G5 review); ld is information only.
                    means = (f"a standard stirrup hook of 90 degrees or more ({hook_rule}; {exception})"
                             if wall.bond_beam_anchorage == "standard_hook" else
                             f"mechanical anchorage developing fy ({beam_rule}{_edition_clause(wall, '(b)', ' b)')})")
                    add_check(
                        "pass",
                        "Bond-beam-bar development",
                        f"Bars anchored at both wall ends by {means} (declared): no straight or hook development "
                        f"length is required in addition. For information: {ld_information}; available = "
                        f"{wall.available_horizontal_development:.0f} mm.",
                        "12.4.2.3 / 12.4.2.4" if wall.edition == "S304-14" else "13.4.2.3 / 13.4.2.4",
                        check_id="ip.bond_beam_bar_development",
                        kind="info",
                    )
                elif _bond_beam_hook_needs_ldh(wall):
                    # G5 review: S304-14 20M / 25M hook (register I-17): ldh from
                    # the critical section to the outside of the hook (12.4.5).
                    ldh, ldh_basis = _hook_development(wall)
                    requirement(
                        wall.available_horizontal_development >= ldh - 1.0e-8,
                        "Bond-beam-bar development",
                        f"{wall.horizontal_bar_size} bars hooked at the wall ends (S304-14 reading, register I-17): "
                        f"available length from the critical section to the outside of the hook = "
                        f"{wall.available_horizontal_development:.0f} mm; required {ldh_basis}. "
                        f"{_hook_confinement_note(wall)}. For information: {ld_information}.",
                        "12.4.1.1; 12.4.5",
                        check_id="ip.bond_beam_bar_development",
                        demand=wall.available_horizontal_development,
                        limit=ldh,
                        units="mm",
                        comparison=">=",
                        tolerance=1e-8,
                    )
                elif not_permitted and wall.bond_pattern != "Stack pattern":
                    add_check(
                        "pass",
                        "Bond-beam-bar development",
                        f"Not checked for Vs: the hook does not anchor {wall.horizontal_bar_size} bars (13.4.11.2; see the "
                        f"anchorage item), so Vs is not credited. The seismic minimum horizontal steel (17.4.5.1) counts "
                        f"the hooked bars with {_hook_development(wall)[1]}. {_hook_confinement_note(wall)}. For "
                        f"information: {ld_information}; available = {wall.available_horizontal_development:.0f} mm.",
                        "13.4.2.3 / 13.4.2.4",
                        check_id="ip.bond_beam_bar_development",
                        kind="info",
                    )
                elif ld_horizontal is None:
                    requirement(
                        False,
                        "Bond-beam-bar development",
                        f"{_bond_beam_layout(wall)[2]}; the development length cannot be formed and "
                        + ("neither Vs nor the head-joint force Ch is" if wall.bond_pattern == "Stack pattern" else
                           "Vs is not") + " credited "
                        "(dcs(b) = 2/3 of the c/c spacing of the bars being developed; the course spacing is not a "
                        "bar spacing).",
                        "12.4.2.3" if wall.edition == "S304-14" else "13.4.2.3",
                        check_id="ip.bond_beam_bar_development",
                        unresolved="incomplete",
                    )
                else:
                    requirement(
                        wall.available_horizontal_development >= ld_horizontal - 1.0e-8,
                        "Bond-beam-bar development",
                        f"Available = {wall.available_horizontal_development:.0f} mm; required = {ld_horizontal:.1f} mm "
                        f"({detailing.horizontal_development_basis}); {_k1_text(wall)}.",
                        "12.4.2.3 / 12.4.2.4" if wall.edition == "S304-14" else "13.4.2.3 / 13.4.2.4",
                        check_id="ip.bond_beam_bar_development",
                        demand=wall.available_horizontal_development,
                        limit=ld_horizontal,
                        units="mm",
                        comparison=">=",
                        tolerance=1e-8,
                    )
            if horizontal_type == "Joint reinforcement":
                joint_limit = min(5.0, wall.mortar_joint_thickness / 2.0)
                too_small = wall.joint_wire_diameter < 3.0
                add(
                    3.0 <= wall.joint_wire_diameter <= joint_limit + 1.0e-8,
                    "Joint-reinforcement wire diameter",
                    f"Diameter = {wall.joint_wire_diameter:.2f} mm; permitted range = 3.0 to {joint_limit:.2f} mm.",
                    "12.1.4" if wall.edition == "S304-14" else "13.1.4",
                    check_id="ip.joint_reinforcement_wire_diameter",
                    kind="numeric",
                    demand=wall.joint_wire_diameter,
                    limit=3.0 if too_small else joint_limit,
                    units="mm",
                    comparison=">=" if too_small else "<=",
                    tolerance=0.0 if too_small else 1e-8,
                )
                _wire_fy_check(wall, add)
                ld_wire = detailing.horizontal_development_required
                wire_clause = _edition_clause(wall, "12.4.1.3 / 12.4.2.1 / 12.4.2.3", "13.4.1.3 / 13.4.2.1 / 13.4.2.3")
                if not wall.joint_wire_deformed:
                    wire_clause += _edition_clause(wall, " / 12.4.2.2", " / 13.4.2.2")
                if ld_wire is None:
                    requirement(
                        False,
                        "Joint-reinforcement development",
                        "Type N mortar: the in-mortar f'gr for wire development is given only for Type S mortar (10 MPa); "
                        "declare joint_reinforcement_fgr. The joint reinforcement is not credited.",
                        wire_clause,
                        check_id="ip.joint_reinforcement_development",
                        unresolved="incomplete",
                    )
                else:
                    requirement(
                        wall.available_horizontal_development >= ld_wire - 1.0e-8,
                        "Joint-reinforcement development",
                        f"Available = {wall.available_horizontal_development:.0f} mm; required = {ld_wire:.1f} mm "
                        f"({detailing.horizontal_development_basis}).",
                        wire_clause,
                        check_id="ip.joint_reinforcement_development",
                        demand=wall.available_horizontal_development,
                        limit=ld_wire,
                        units="mm",
                        comparison=">=",
                        tolerance=1e-8,
                    )
                lap_wire, lap_text = _joint_wire_lap(wall)
                lap_clause = _edition_clause(wall, "10.15.3 / 12.5.4.2", "11.15.3 / 13.5.4.2")
                crack_note = (" (The Note to " + _edition_clause(wall, "12.5.4.2", "13.5.4.2") + " gives 150 mm for "
                              "knurled and 300 mm for smooth wire where it serves only crack control; that does not "
                              "apply to shear reinforcement.)")
                if lap_wire is None:
                    requirement(
                        False,
                        "Joint-reinforcement Class B lap",
                        f"{lap_text}; the lap length cannot be formed and the joint reinforcement is not credited.",
                        lap_clause,
                        check_id="ip.joint_reinforcement_class_b_lap",
                        unresolved="incomplete",
                    )
                else:
                    requirement(
                        wall.provided_wire_lap is not None and wall.provided_wire_lap >= lap_wire - 1.0e-8,
                        "Joint-reinforcement Class B lap",
                        (f"Provided wire lap = {wall.provided_wire_lap:.0f} mm; " if wall.provided_wire_lap is not None
                         else "Wire lap not entered (provided_wire_lap); ")
                        + f"required = {lap_text}. The wire counts as horizontal reinforcement only where spliced "
                          "with a Class B lap." + crack_note,
                        lap_clause,
                        check_id="ip.joint_reinforcement_class_b_lap",
                        demand=wall.provided_wire_lap,
                        limit=lap_wire,
                        units="mm",
                        comparison=">=",
                        tolerance=1e-8,
                        unresolved="incomplete" if wall.provided_wire_lap is None else "",
                    )
        elif shear.required_horizontal_area is not None and shear.required_horizontal_area > 1.0e-8:
            add(
                False,
                "Required horizontal shear reinforcement",
                f"Av = {shear.required_horizontal_area:.1f} mm2 is required at s = {wall.horizontal_reinforcement_spacing:.0f} mm "
                "(the entered horizontal spacing), but no reinforcement type is selected (Av provided = 0).",
                "10.10.2.1" if wall.edition == "S304-14" else "11.10.2.1",
                check_id="ip.required_horizontal_shear_reinforcement",
                kind="numeric",
                demand=shear.required_horizontal_area,
                limit=0.0,
                units="mm2",
                comparison="<=",
                tolerance=0.0,
            )

    if shear.grout_assumed:
        add(
            False,
            "Grout type declared",
            "The S304:24 general shear route is required by axial tension and the grout type is not declared: "
            "fine grout (ga = 1.7) was used. Declare the grout type (register I-15).",
            "11.10.2.6.2",
            check_id="ip.grout_type_declared",
            kind="numeric",
            unresolved="incomplete",
        )

    # Column definition (S304-14 2.2; S304:24 3.1): h > 5(t + 10) and lw < 3(t + 10).
    # Partially grouted, hollow and ungrouted semi-solid elements are not
    # permitted as columns: 7.1.2 (S304-14 PDF p49) / 8.1.2 (S304:24 PDF p56)
    # allow fully solid block or grout-filled units (A3). A fully grouted or
    # full solid element is checked as a solid wall element (I-19).
    column_t = wall.thickness + 10.0
    column_height = wall.height if wall.unsupported_height is None else wall.unsupported_height
    tall = column_height > 5.0 * column_t + 1.0e-9
    column_sized = tall and wall.length < 3.0 * column_t - 1.0e-9
    restricted = wall.wall_type == "Partially grouted reinforced masonry" or (
        wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition in (URM_HOLLOW, URM_SEMI_SOLID))
    geometry_text = (f"unsupported height h = {column_height:.0f} mm vs 5(t + 10) = {5.0 * column_t:.0f} mm; "
                     f"lw = {wall.length:.0f} mm vs 3(t + 10) = {3.0 * column_t:.0f} mm")
    if not column_sized:
        column_text = f"{geometry_text}: not column-sized."
    elif restricted:
        column_text = (f"{geometry_text}: column-sized element; partially grouted, hollow or ungrouted semi-solid "
                       "elements are not permitted as columns (register I-19).")
    elif wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID:
        column_text = f"{geometry_text}: column-sized; full solid units, checked as a solid wall element."
    else:
        column_text = f"{geometry_text}: column-sized; fully grouted, checked as a grouted-solid wall element."
    if wall.wall_type == "Unreinforced masonry":
        column_clause = "2.2 (column); 7.1.2" if wall.edition == "S304-14" else "3.1 (column); 8.1.2"
    else:
        column_clause = "2.2 (column); 10.15.4.3" if wall.edition == "S304-14" else "3.1 (column); 11.15.4.3"
    add(
        not (column_sized and restricted),
        "Column dimension limits",
        column_text,
        column_clause,
        check_id="ip.column_dimension_limits",
        kind="numeric",
        **(dict(demand=wall.length, limit=3.0 * column_t, units="mm", comparison=">=", tolerance=1e-9)
           if restricted and tall else
           dict(demand=column_height, limit=5.0 * column_t, units="mm", comparison="<=", tolerance=1e-9)
           if restricted else {}),
    )

    if wall.wall_type == "Unreinforced masonry" and wall.horizontal_reinforcement_type != "None":
        # B2 / C2 / ER-7 / UI-2. Clause 7 / 8 set no area, spacing or anchorage
        # limit for horizontal steel in an unreinforced wall: 10.15.1.3-10.15.1.4
        # and 10.15.2 (11.15.1.3-11.15.1.4, 11.15.2) are headed for reinforced
        # walls, and 7.10.1 / 8.10.1 send unreinforced shear to 7.10.2-7.10.5 /
        # 8.10.2-8.10.5 only. Running bond: the steel is not relied upon (7.1.1
        # Note, S304-14 PDF p49; 8.1.1 Note, S304:24 PDF p56), one information
        # item. Stack pattern: the head-joint steel is checked below against
        # 7.10.4 / 8.10.4 (800 / 400 mm, developed on both sides of the head
        # joint). Bar fit and wire size (12.1.3 / 12.1.4, 13.1.3 / 13.1.4) apply
        # to any reinforcement placed in masonry (12.1.6, S304-14 PDF p97).
        stack = wall.bond_pattern == "Stack pattern"
        if not stack:
            add_check(
                "pass",
                "Horizontal reinforcement in unreinforced wall",
                f"{wall.horizontal_reinforcement_type}, Av = {wall.horizontal_reinforcement_area:.1f} mm2 at s = "
                f"{wall.horizontal_reinforcement_spacing:.0f} mm, is not relied upon: the unreinforced diagonal-shear "
                f"and sliding resistances ({_edition_clause(wall, '7.10.2 / 7.10.5.1', '8.10.2 / 8.10.5')}) take no "
                f"horizontal steel (Vs = 0), and Clause {_edition_clause(wall, '7', '8')} sets no area, spacing or "
                "anchorage limit for it in running bond (the reinforced-wall limits of "
                f"{_edition_clause(wall, '10.15.1.3-10.15.1.4 and 10.15.2', '11.15.1.3-11.15.1.4 and 11.15.2')} "
                "do not apply).",
                _edition_clause(wall, "7.1.1 Note", "8.1.1 Note"),
                check_id="ip.horizontal_reinforcement_in_unreinforced_wall",
                kind="info",
            )
        if wall.horizontal_reinforcement_type == "Bond beam bars" and detailing.horizontal_bar_diameter is not None:
            add(
                detailing.horizontal_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
                "Bond-beam bar fit in masonry space",
                f"Bar diameter = {detailing.horizontal_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
                "12.1.3" if wall.edition == "S304-14" else "13.1.3",
                check_id="ip.bond_beam_bar_fit_in_masonry_space",
                kind="numeric",
                demand=detailing.horizontal_bar_diameter,
                limit=detailing.vertical_clearance_limit,
                units="mm",
                comparison="<=",
                tolerance=1e-8,
            )
            if stack and detailing.horizontal_development_required is not None:
                # Ch: yield developed on both sides of the head joint (7.10.4 / 8.10.4).
                add(
                    wall.available_horizontal_development >= detailing.horizontal_development_required - 1.0e-8,
                    "Bond-beam-bar development",
                    f"Available = {wall.available_horizontal_development:.0f} mm; required = "
                    f"{detailing.horizontal_development_required:.1f} mm ({detailing.horizontal_development_basis}); "
                    f"{_k1_text(wall)}; yield developed on both sides of the head joint for Ch "
                    f"({_edition_clause(wall, '7.10.4', '8.10.4')}).",
                    "12.4.2.3" if wall.edition == "S304-14" else "13.4.2.3",
                    check_id="ip.bond_beam_bar_development",
                    kind="numeric",
                    demand=wall.available_horizontal_development,
                    limit=detailing.horizontal_development_required,
                    units="mm",
                    comparison=">=",
                    tolerance=1e-8,
                )
        if wall.horizontal_reinforcement_type == "Joint reinforcement":
            joint_limit = min(5.0, wall.mortar_joint_thickness / 2.0)
            too_small = wall.joint_wire_diameter < 3.0
            add(
                3.0 <= wall.joint_wire_diameter <= joint_limit + 1.0e-8,
                "Joint-reinforcement wire diameter",
                f"Diameter = {wall.joint_wire_diameter:.2f} mm; permitted range = 3.0 to {joint_limit:.2f} mm.",
                "12.1.4" if wall.edition == "S304-14" else "13.1.4",
                check_id="ip.joint_reinforcement_wire_diameter",
                kind="numeric",
                demand=wall.joint_wire_diameter,
                limit=3.0 if too_small else joint_limit,
                units="mm",
                comparison=">=" if too_small else "<=",
                tolerance=0.0 if too_small else 1e-8,
            )
            # G6 (A9): material rule for any reinforcing wire (5.5 / 6.5).
            _wire_fy_check(wall, add)
            if stack:
                # G6 (A10): head-joint wire is "continuous" (7.10.4 / 8.10.4);
                # wire is continuous only with a Class B lap (10.15.3 / 11.15.3;
                # 12.5.4.2 / 13.5.4.2), as for reinforced walls.
                lap_wire, lap_text = _joint_wire_lap(wall)
                lap_clause = _edition_clause(wall, "7.10.4 / 12.5.4.2", "8.10.4 / 13.5.4.2")
                if lap_wire is None:
                    add(False, "Joint-reinforcement Class B lap",
                        f"{lap_text}; the lap length cannot be formed and the wire is not credited as head-joint steel.",
                        lap_clause, check_id="ip.joint_reinforcement_class_b_lap", kind="numeric",
                        unresolved="incomplete")
                else:
                    add(
                        wall.provided_wire_lap is not None and wall.provided_wire_lap >= lap_wire - 1.0e-8,
                        "Joint-reinforcement Class B lap",
                        (f"Provided wire lap = {wall.provided_wire_lap:.0f} mm; " if wall.provided_wire_lap is not None
                         else "Wire lap not entered (provided_wire_lap); ")
                        + f"required = {lap_text}. Head-joint wire must be continuous across the wall.",
                        lap_clause,
                        check_id="ip.joint_reinforcement_class_b_lap",
                        kind="numeric",
                        demand=wall.provided_wire_lap,
                        limit=lap_wire,
                        units="mm",
                        comparison=">=",
                        tolerance=1e-8,
                        unresolved="incomplete" if wall.provided_wire_lap is None else "",
                    )

    if wall.bond_pattern == "Stack pattern":
        # C1 / UI-3: unreinforced walls 7.10.4 (S304-14 PDF p56-57) / 8.10.4
        # (S304:24 PDF p64); reinforced walls 10.10.4 (PDF p81) / 11.10.4 (PDF
        # p98). Same rule: continuous horizontal steel at <= 800 mm (bond beams)
        # or 400 mm (wire), developed on both sides of the head joint.
        stack_clause = (_edition_clause(wall, "7.10.4", "8.10.4") if wall.wall_type == "Unreinforced masonry"
                        else _edition_clause(wall, "10.10.4", "11.10.4"))
        stack_spacing = 800.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 400.0
        # Final review (F2 / F4): the credit of Ch, which needs no end anchorage.
        stack_area, stack_credit_basis = _horizontal_credit(wall, section, head_joint=True)
        stack_credited = stack_area > 0.0
        if stack_credited:
            stack_text = (f" Type = {wall.horizontal_reinforcement_type}; s = {wall.horizontal_reinforcement_spacing:.0f} "
                          f"mm; continuous and developed (ld) on both sides of the head joint, Av = {stack_area:.1f} "
                          "mm2; no end anchorage is needed for Ch.")
        elif wall.horizontal_reinforcement_type == "None" or wall.horizontal_reinforcement_area <= 0.0:
            stack_text = " No horizontal reinforcement is entered."
        else:
            stack_text = (f" Type = {wall.horizontal_reinforcement_type}; s = {wall.horizontal_reinforcement_spacing:.0f} "
                          f"mm; {stack_credit_basis}.")
        add(
            stack_credited
            and wall.horizontal_reinforcement_spacing <= stack_spacing,
            "Stack-pattern head-joint reinforcement",
            f"Continuous developed horizontal reinforcement is required; maximum spacing = {stack_spacing:.0f} mm."
            + stack_text,
            stack_clause,
            check_id="ip.stack_pattern_head_joint_reinforcement",
            kind="numeric",
            **(dict(demand=wall.horizontal_reinforcement_spacing, limit=stack_spacing, units="mm", comparison="<=",
                    tolerance=0.0) if stack_credited else {}),
        )
        if wall.stack_joint_area is not None:
            maximum_crossing_area = wall.horizontal_reinforcement_area * (math.floor(wall.height / wall.horizontal_reinforcement_spacing) + 1)
            add(
                wall.stack_joint_area <= maximum_crossing_area + 1.0e-8,
                "Stack-joint crossing area consistency",
                f"Entered total = {wall.stack_joint_area:.1f} mm2; upper bound from wall height, Av and spacing = {maximum_crossing_area:.1f} mm2.",
                "Reinforcement layout",
                check_id="ip.stack_joint_crossing_area_consistency",
                kind="numeric",
                demand=wall.stack_joint_area,
                limit=maximum_crossing_area,
                units="mm2",
                comparison="<=",
                tolerance=1e-8,
            )
        if wall.wall_type == "Unreinforced masonry":
            stack_basis = ("Vr = phi_m mu Ch, mu = 0.7 (7.10.4)" if wall.edition == "S304-14"
                           else "Vr = mu Ch, mu = 1.0, without phi_m as printed in 8.10.4 (PDF p64) (register I-4)")
        else:
            stack_basis = ("Vr = phi_m 0.7 Ch (10.10.4)" if wall.edition == "S304-14"
                           else "Vr = mu Ch without phi_m, as printed in 11.10.4 (PDF p98) (register I-4)")
        add(
            wall.stack_vertical_shear is not None and wall.stack_joint_area is not None
            and wall.stack_vertical_shear <= (shear.stack_vertical_resistance or 0.0) + 1.0e-8,
            "Stack-pattern vertical joint shear",
            f"Vertical joint demand = {wall.stack_vertical_shear} kN; resistance = {shear.stack_vertical_resistance:.2f} kN "
            f"({stack_basis}). Enter the total area and vertical shear for the same assessed head-joint length.",
            stack_clause,
            "resistance",
            check_id="ip.stack_pattern_vertical_joint_shear",
            kind="numeric",
            demand=wall.stack_vertical_shear,
            limit=shear.stack_vertical_resistance,
            units="kN",
            comparison="<=",
            tolerance=1e-8,
            # G10 (UI M-7): a missing demand or crossing area is INCOMPLETE, as in
            # the case row, not a failed resistance.
            unresolved=("incomplete" if wall.stack_vertical_shear is None or wall.stack_joint_area is None
                        else ""),
        )

    if section.face_shell_thickness is not None:
        add(
            section.face_shell_declared,
            "Unit face-shell thickness declared",
            f"tf = {section.face_shell_thickness:.1f} mm for the ungrouted effective area ({section.face_shell_source})."
            + ("" if section.face_shell_declared else
               " Declare the unit's face-shell thickness: CSA A165.1 was not supplied and the reference value is unverified."),
            ("10.3; Table 4 Note 2" if wall.edition == "S304-14" else "11.3; 3.1 (minimum face-shell thickness)")
            if wall.wall_type != "Unreinforced masonry" else ("7.3" if wall.edition == "S304-14" else "8.3; 3.1"),
            check_id="ip.unit_face_shell_declared",
            kind="numeric",
            unresolved="incomplete",
        )
    if wall.wall_type == "Partially grouted reinforced masonry":
        tf_text = ("" if section.face_shell_thickness is None else
                   f" tf used in this edition = {section.face_shell_thickness:.1f} mm ({section.face_shell_source}).")
        add(
            wall.unit_geometry_confirmed,
            "Partial-grout unit geometry",
            ("Face-shell thickness, cell width, mortar-bedded area, and grout layout are confirmed." if wall.unit_geometry_confirmed else "Confirm face-shell thickness, cell width, mortar-bedded area, and grout layout.")
            + tf_text,
            "Table 4 Notes 2-3" if wall.edition == "S304-14" else "Table 4 Note 3",
            check_id="ip.partial_grout_unit_geometry",
            kind="review",
        )
    if section.bar_positions or wall.horizontal_reinforcement_area > 0.0 or wall.urm_dowel_count > 0:
        # G9 (ER-13, UI M-3): the designer's confirmation clears the item. Final review (F8): the base dowels of
        # an unreinforced wall are reinforcement in the masonry too (12.1.6 PDF p97 / 13.1.6 PDF p114).
        add(wall.a371_confirmed, "A371 reinforcement clearance and placement",
            ("A371 clearance and placement requirements confirmed by the designer (a371_confirmed); the engine "
             "checks only the S304 bar-fit rules (register I-21)." if wall.a371_confirmed else
             "A371 clearance and placement limits are not checked by the engine because that standard was not "
             "supplied; the numeric S304 bar-fit checks do not establish A371 compliance. Confirm the A371 "
             "requirements independently (a371_confirmed; register I-21)."),
            "CSA A371 (not supplied)", check_id="ip.a371_clearance_and_placement", kind="review")
    grout_weight, grout_status, grout_text = flexure.bond_beam_grout
    if grout_status is not None:
        add(
            grout_status == "declared",
            "Self-weight basis",
            (f"Self-weight = {self_weight:.2f} kN including the {grout_text}." if grout_status == "declared" else
             f"Self-weight = {self_weight:.2f} kN without bond-beam grout: {grout_text}. The case layer uses this weight "
             "for D_cnt (Pd) and the factored dead-load rows."),
            "2.2 (bond beam); NBC 4.1.4.1" if wall.edition == "S304-14" else "3.1 (bond beam); NBC 4.1.4.1",
            check_id="ip.self_weight_basis",
            kind="numeric",
            unresolved="incomplete",
        )

    add(
        wall.base_connection_confirmed,
        "Wall-to-foundation connection",
        "Base force transfer and reinforcement continuity are confirmed." if wall.base_connection_confirmed else "Confirm base force transfer, dowels, development, and foundation interface details.",
        "Wall-level connection",
        check_id="ip.wall_to_foundation_connection",
        kind="review",
    )
    if not wall.free_standing:
        add(
            wall.top_connection_confirmed,
            "Wall-to-floor/roof connection",
            "Top lateral-load transfer and vertical continuity are confirmed." if wall.top_connection_confirmed else "Confirm top lateral-load transfer, anchorage, and vertical continuity.",
            "Wall-level connection",
            check_id="ip.wall_to_floor_roof_connection",
            kind="review",
        )
    # G12 (BXV-1, BX-4; register I-38): the 10.8 / 11.8 items are code limits, so a missing, failed or
    # unshown item reaches the blocked-code-limit list and the banner (PR #1: diagnostics no top-line
    # status counted). 10.8 / 11.8 (S304-14 PDF p79, S304:24 PDF p94) give no wall equation; the screen is
    # the linear form of 10.9.3 / 11.9.3 (PDF p80 / p94-95), which the textbook uses for walls (Eq. 7.12).
    # A sum above 1 is "not shown", not FAIL: a more detailed analysis can pass the wall (11.9.3 Note).
    # G12 review: the items follow the wall type. Unreinforced walls: S304-14 7.8.1 (c) with the 7.8.2
    # tension-zone rule (PDF p54) and the 7.9.3.2 column form (PDF p55); S304:24 8.8.1 c), 8.8.2 and
    # 8.9.3.2 with its Note (PDF p62). Reinforced walls keep 10.8 (c) / 11.8 c) and 10.9.3 / 11.9.3.
    s14_oop = wall.edition == "S304-14"
    if reinforced:
        oop_clause = "10.8" if s14_oop else "11.8"
        oop_item = "10.8 (c)" if s14_oop else "11.8 c)"
        screen_form = "10.9.3" if s14_oop else "11.9.3"
        screen_basis = f"linear form of {screen_form}; textbook Eq. 7.12"
        detailed_basis = "10.1.1" if s14_oop else "11.9.3 Note"
        tension_text = ""
    else:
        oop_clause = "7.8" if s14_oop else "8.8"
        oop_item = "7.8.1 (c)" if s14_oop else "8.8.1 c)"
        screen_form = "7.9.3.2" if s14_oop else "8.9.3.2"
        screen_basis = f"linear form of {screen_form}"
        detailed_basis = "7.2" if s14_oop else "8.9.3.2 Note"
        tension_text = (f", nor, where the in-plane resistance uses linear elastic analysis, the "
                        f"{'7.8.2' if s14_oop else '8.8.2'} tension-zone stresses")
    add(
        stability.oop_check_provided,
        "Concurrent minor-axis/OOP check supplied",
        ("OOP utilization is linked to this wall-level result." if stability.oop_check_provided else
         f"No out-of-plane result is linked: the concurrent minor-axis bending and secondary effects of {oop_item} "
         f"are not evaluated{tension_text}. Run the OOP wall tool for the same axial load and section, then enter "
         "its utilization."),
        oop_clause,
        "external",
        check_id="ip.concurrent_minor_axis_oop_check_supplied",
        kind="numeric",
        unresolved="incomplete",
    )
    if stability.oop_check_provided:
        add(
            stability.oop_stability_passed,
            "Weak-axis slenderness and stability",
            "The linked OOP stability check passes." if stability.oop_stability_passed else "The linked OOP stability check does not pass.",
            oop_clause,
            "external",
            check_id="ip.weak_axis_slenderness_and_stability",
            kind="numeric",
        )
        if stability.combined_utilization is None:
            screen_text = "No combined resistance is available at the entered axial load and moment."
        elif stability.combined_utilization <= 1.0 + 1.0e-8:
            screen_text = (f"In-plane utilization + OOP utilization = {stability.combined_utilization:.3f} <= 1.000 "
                           f"({screen_basis}).")
        else:
            screen_text = (f"In-plane utilization + OOP utilization = {stability.combined_utilization:.3f} > 1.000: "
                           f"{oop_item} is not shown by the linear screen ({screen_basis}). A more detailed analysis "
                           f"of the compression zone ({detailed_basis}) can give a sum above 1 and is needed; "
                           "this app does not run one (register I-38).")
        add(
            stability.combined_utilization is not None
            and stability.combined_utilization <= 1.0 + 1.0e-8,
            "Conservative major/minor interaction screen",
            screen_text,
            f"{oop_clause}; {screen_form} form",
            "external",
            check_id="ip.conservative_major_minor_interaction_screen",
            kind="numeric",
        )
        point = flexure.point
        if (not reinforced and point is not None and point.branch == "uncracked"
                and wall.oop_utilization > 0.0):
            # 7.8.2 / 8.8.2 "For linear elastic analysis": the in-plane Mr at Pf
            # is the uncracked (linear elastic) one, so the tension-zone stresses
            # of both axes add; the linked result gives no stress (register I-38).
            tension_clause = "7.8.2" if s14_oop else "8.8.2"
            in_plane = (wall.factored_moment * 1.0e6 / section.section_modulus
                        - wall.factored_axial * 1000.0 / section.area)
            confirmed = wall.urm_tension_zone_confirmed
            add(
                confirmed,
                "Unreinforced tension zone with concurrent minor-axis bending",
                (f"The in-plane Mr at Pf uses linear elastic analysis (uncracked, "
                 f"{_edition_clause(wall, '7.2.4', '8.2.4')}): the sum of the tensile stresses from major-axis and "
                 f"concurrent minor-axis bending, with secondary effects, shall be less than phi_m ft = "
                 f"{PHI_M * section.ft:.3f} MPa ({tension_clause}). In-plane: Mf/S - Pf/Ae = "
                 f"{in_plane:.3f} MPa{' (compression)' if in_plane < 0.0 else ''}. The linked OOP result gives a "
                 f"utilization ({wall.oop_utilization:.3f}), not a stress, so the sum is not computed here. "
                 + ("Confirmed." if confirmed else
                    "Confirm that the sum is below phi_m ft (urm_tension_zone_confirmed).")),
                tension_clause,
                "external",
                check_id="ip.urm_tension_zone_stress",
                kind="review",
            )

    # G9 (A1, R1, R2, A11, ER-1, ER-8, L-3, M-1, UI M-2; register I-22): the
    # seismic items follow the site hazard and the SFRS declaration, never the
    # case's earthquake factor; then the construction confirmations.
    checks.extend(_seismic_checks(wall, section))
    checks.extend(_construction_checks(wall, detailing))
    infill_clause = "10.12; 7.13" if wall.edition == "S304-14" else "11.12; 8.13"
    if wall.wall_role == "infill_shear_wall":
        add(
            False,
            "Infill shear wall role",
            ("Infill shear walls are not evaluated: Pd = 0 in shear, strut sliding Pstrut, frame anchorage, the "
             "no-opening / no-gap condition and the diagonal-strut design are not implemented (register I-30)."),
            infill_clause,
            check_id="ip.infill_shear_wall_role",
            kind="numeric",
            unresolved="unsupported",
        )
    else:
        add(
            wall.wall_role is not None,
            "Infill shear wall role",
            (f"Wall role declared: {wall.wall_role.replace('_', ' ')} (not an infill panel)." if wall.wall_role is not None
             else "Declare the wall role (loadbearing, non-loadbearing or infill shear wall); infill panels are "
                  "evaluated differently (Pd = 0, strut action; register I-30)."),
            infill_clause,
            check_id="ip.infill_shear_wall_role",
            kind="numeric",
            unresolved="incomplete",
        )
    pd_basis = _pd(wall)[2]
    # G10 (UI M-7): the Pd items cite the shear clause of the wall type, 7.10 /
    # 10.10 (S304-14) or 8.10 / 11.10 (S304:24), not both.
    pd_clause = (_edition_clause(wall, "10.10", "11.10") if reinforced
                 else _edition_clause(wall, "7.10", "8.10"))
    checks.append(
        Check(
            "pass",
            "Factored dead-load compression",
            (f"Pd = {pd:.2f} kN ({pd_basis}); dead-load factor {PD_DEAD_LOAD_FACTOR} in every combination "
             "(S304-14 2.3 / 10.10.2.1; S304:24 Clause 3); NBC 2025 4.1.3.2.(5) 1.0D in load case 5 not "
             f"applied (register I-1). Pd in the checks = min(Pd, Pf) = min({pd:.2f}, {wall.factored_axial:.2f}) "
             f"= {_pd_used(wall, pd):.2f} kN (register I-3). Calculated wall self-weight = {self_weight:.2f} kN."
             if pd is not None else
             f"Pd not supplied: {PD_REQUIRED}. Calculated wall self-weight = {self_weight:.2f} kN."),
            pd_clause,
            check_id="ip.factored_dead_load_compression",
            kind="info",
        )
    )
    if pd is not None and pd > wall.factored_axial + PD_ABOVE_PF_TOLERANCE:
        # G10 (UI M-4; ND-2): Pd is the part of the compression on the section
        # from 0.9 x dead load (S304-14 7.10.2.1 / 10.10.2.1, PDF p56 / p80;
        # S304:24 3.2). Every load case carries at least 0.9 x its dead load, and a
        # tensile load of the case lowers Pd and Pf alike, so Pd > Pf means the
        # case inputs disagree: a D_cnt above the dead load in Pf, or a tension
        # left out of Pd. INCOMPLETE until they agree (PR #1: information only).
        checks.append(
            Check(
                "blocked",
                "Case Pd above Pf",
                f"Pd = {pd:.2f} kN exceeds Pf = {wall.factored_axial:.2f} kN. Every load case carries at least "
                "0.9 x its dead load and a tensile load of the case lowers Pd as much as Pf, so Pd cannot exceed "
                "Pf: enter this case's counteracting dead load D_cnt (not more than the dead load in Pf), its "
                "signed lateral axial load N_lat and the uplift of its other loads N_up, or a sourced case Pd, "
                f"consistent with Pf. Until then the checks use Pd = Pf = {wall.factored_axial:.2f} kN (G11, "
                "register I-3).",
                pd_clause,
                check_id="ip.case_pd_above_pf",
                kind="numeric",
                demand=pd,
                limit=wall.factored_axial,
                units="kN",
                comparison="<=",
                tolerance=PD_ABOVE_PF_TOLERANCE,
                unresolved="incomplete",
            )
        )
    # G9 (A11): toothed joints are now a confirmation (ip.toothed_joints).
    # G10 (UI M-7): an unreinforced wall lists the Clause 7 / 8 bearing and column
    # clauses (S304-14 7.14, 7.9; S304:24 8.14, 8.9), not the reinforced ones.
    scope_clauses = (_edition_clause(wall, "bearing 10.13, corner-bar columns 10.9",
                                     "bearing 11.13, corner-bar columns 11.9") if reinforced
                     else _edition_clause(wall, "bearing 7.14, columns 7.9", "bearing 8.14, columns 8.9"))
    checks.append(
        Check(
            "pass",
            "Solid rectangular wall scope",
            (f"Excluded by scope: flanged walls, openings, building-level load distribution, {scope_clauses}. Seismic "
             "items follow the entered hazard and the SFRS declaration (ip.seismic_basis_declared; the reinforced "
             "SFRS rules not implemented are reported by ip.seismic_provisions_not_evaluated)."),
            "Declared scope",
            check_id="ip.solid_rectangular_wall_scope",
            kind="info",
        )
    )
    return tuple(checks)


def _k1_text(wall: WallInput) -> str:
    """Bar-location factor k1 of the bond-beam bars and its basis (register I-16; UI-6:
    three cases, the undeclared one said as such)."""
    if wall.horizontal_top_bar is None:
        return "k1 = 1.3 (fresh grout below the bars not declared: 1.3 used; register I-16)"
    if wall.horizontal_top_bar:
        return "k1 = 1.3 (declared: more than 300 mm of fresh grout below the bars; register I-16)"
    return "k1 = 1.0 (declared: 300 mm or less of fresh grout below the bars; register I-16)"


def _fmt(value: float | None, digits: int = 3) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


def demand_utilization(demand: float, resistance: float | None) -> float | None:
    if resistance is None or resistance < 0.0:
        return None
    return demand / resistance if resistance > 0.0 else (0.0 if demand == 0.0 else None)


def _moment_resistance_at_demand(
    wall: WallInput, section: SectionProperties
) -> tuple[float | None, str, InteractionPoint | None]:
    """(Mr at Pf or None, reason, section point). The reason is "ok",
    "outside_axial_range" or "deep_section_model_outside_range" (register I-10)."""
    axial = wall.factored_axial
    tension_cap = _tension_cap(wall, section)
    if axial < -tension_cap or axial > _axial_cap(wall, section):
        return None, "outside_axial_range", None
    if wall.wall_type == "Unreinforced masonry":
        point = _unreinforced_point(wall, section, axial)
        return point.m, "ok", point
    if axial == -tension_cap:
        return 0.0, "ok", None
    kdev = _development_factor(wall, section)
    point = section_point_at_c(wall, _neutral_axis_depth(wall, section, axial, kdev), section,
                               development_factor=kdev)
    if not point.valid:
        return None, "deep_section_model_outside_range", point
    return point.m, "ok", point


def _neutral_axis_depth(wall: WallInput, section: SectionProperties, axial: float, kdev: float) -> float:
    """Neutral-axis depth c (mm) of the strain-compatible reinforced section at
    the axial load P (kN): the bisection of Mr(Pf), shared with the computed
    Auc (G8, A6). The caller keeps P within -Tr,max .. Pr,max."""
    lower = 1.0e-9
    upper = wall.length / min(beta_one(s.fm) for s in section.segments)
    while section_point_at_c(wall, upper, section, development_factor=kdev).p < axial:
        upper *= 2.0
    for _ in range(70):
        middle = (lower + upper) / 2.0
        if section_point_at_c(wall, middle, section, development_factor=kdev).p < axial:
            lower = middle
        else:
            upper = middle
    return (lower + upper) / 2.0


def calculate_wall(wall: WallInput) -> WallResult:
    physical_section = section_properties(wall, "Discrete")
    discrete_curve, discrete_cap = interaction_curve(wall, physical_section)
    discrete_mr, discrete_reason, discrete_point = _moment_resistance_at_demand(wall, physical_section)
    section = physical_section
    curve = discrete_curve
    cap = discrete_cap
    moment_resistance = discrete_mr
    moment_reason, moment_point = discrete_reason, discrete_point
    alternate_curve: tuple[InteractionPoint, ...] | None = None
    alternate_mr: float | None = None
    curve_method = "Discrete"
    alternate_curve_method = None
    if wall.wall_type == "Partially grouted reinforced masonry":
        alternate_curve_method = "Smeared"
        smeared_section = section_properties(wall, "Smeared")
        smeared_curve, smeared_cap = interaction_curve(wall, smeared_section)
        smeared_mr, smeared_reason, smeared_point = _moment_resistance_at_demand(wall, smeared_section)
        if wall.partial_grout_method == "Smeared":
            curve_method, alternate_curve_method = "Smeared", "Discrete"
            section, curve, cap, moment_resistance = (
                smeared_section,
                smeared_curve,
                smeared_cap,
                smeared_mr,
            )
            moment_reason, moment_point = smeared_reason, smeared_point
            alternate_curve, alternate_mr = discrete_curve, discrete_mr
        elif wall.partial_grout_method == "Discrete":
            alternate_curve, alternate_mr = smeared_curve, smeared_mr
        else:
            alternate_curve, alternate_mr = smeared_curve, smeared_mr
            cap = min(discrete_cap, smeared_cap)
            if discrete_mr is None or smeared_mr is None:
                moment_resistance = None
                if discrete_mr is None:
                    moment_reason, moment_point = discrete_reason, discrete_point
                else:
                    moment_reason, moment_point = smeared_reason, smeared_point
            elif smeared_mr < discrete_mr:
                curve_method, alternate_curve_method = "Smeared", "Discrete"
                section, curve, moment_resistance = smeared_section, smeared_curve, smeared_mr
                moment_reason, moment_point = smeared_reason, smeared_point
                alternate_curve, alternate_mr = discrete_curve, discrete_mr
            else:
                moment_resistance = discrete_mr
    tension_cap = _tension_cap(wall, section)
    kdev = _development_factor(wall, physical_section)
    pm_utilization = demand_utilization(wall.factored_moment, moment_resistance)
    self_weight = _wall_self_weight(wall, physical_section)
    bond_beam_grout = _bond_beam_grout(wall, physical_section)
    pd, _, pd_basis = _pd(wall)
    # G11 (L-2, ND-2; register I-3): the checks use min(Pd_case, Pf).
    pd_used = _pd_used(wall, pd)
    shear = _shear_result(wall, physical_section, pd_used)
    if wall.horizontal_reinforcement_type != "None" and wall.horizontal_reinforcement_area > 0.0:
        # Vr with no horizontal steel decides whether the steel is required
        # for in-plane shear (10.15.1.4 / 11.15.1.4; register I-17, F-066).
        try:
            bare = _shear_result(wall, physical_section, pd_used, credit_horizontal=False).resistance
        except CalculationError:
            # e.g. the S304:24 General route without steel needs the undeclared
            # grout type: the no-steel Vr is unknown and the requirement undecided.
            bare = None
        required = (True if wall.bond_pattern == "Stack pattern" else None if bare is None
                    else wall.factored_shear > bare + 1.0e-8)
    else:
        bare = shear.resistance
        required = None if bare is None else wall.factored_shear > bare + 1.0e-8
    shear = replace(shear, resistance_without_horizontal_steel=bare, horizontal_steel_required=required)
    sliding = _sliding_result(wall, physical_section, pd_used)
    detailing = _detailing_result(wall, physical_section)
    sliding_utilization = demand_utilization(wall.factored_shear, sliding.resistance)
    stability = StabilityResult(
        combined_utilization=(
            pm_utilization + wall.oop_utilization
            if pm_utilization is not None and wall.oop_check_provided
            else None
        ),
        oop_check_provided=wall.oop_check_provided,
        oop_stability_passed=wall.oop_stability_passed,
    )
    flexure = _Flexure(
        reason=moment_reason,
        point=moment_point,
        curve_method=curve_method,
        alternate_method=alternate_curve_method,
        alternate_mr=alternate_mr,
        kdev=kdev,
        vertical_ld=detailing.vertical_development_required,
        bond_beam_grout=bond_beam_grout,
    )
    checks = _checks(
        wall,
        physical_section,
        cap,
        tension_cap,
        moment_resistance,
        shear,
        sliding,
        detailing,
        stability,
        self_weight,
        pd,
        flexure,
    )
    reinforced = wall.wall_type != "Unreinforced masonry"
    flex_clause = ("7" if wall.edition == "S304-14" else "8") if not reinforced else ("10" if wall.edition == "S304-14" else "11")
    shear_clause = (
        "7.10" if wall.wall_type == "Unreinforced masonry" else "10.10"
    ) if wall.edition == "S304-14" else (
        "8.10" if wall.wall_type == "Unreinforced masonry" else "11.10"
    )
    # C1 / C2: the diagonal-shear quantities belong to 7.10.2 / 8.10.2
    # (unreinforced) or 10.10.2 / 11.10.2 (reinforced), as in ip.diagonal_shear.
    diagonal_clause = shear_clause + ".2"
    table4_row = "; Table 4 row '30 or more'" if wall.nominal_unit_strength >= 30.0 else ""
    semi_solid = wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_SEMI_SOLID
    if not reinforced:
        mr_equation = "elastic/cracked section envelope"
    else:
        mr_equation = "strain-compatible P-M curve; reduced arm for squat walls (register I-10)"
        if wall.wall_type == "Partially grouted reinforced masonry":
            mr_equation += (f"; {curve_method} section"
                            + (" (Table 4 Note 3: grouted and ungrouted parts treated separately)" if curve_method == "Discrete"
                               else " (tool idealization)")
                            + ("" if alternate_mr is None else f"; {alternate_curve_method} Mr = {alternate_mr:.3f} kN-m")
                            + ("; lower of the two: tool-side conservative envelope"
                               if wall.partial_grout_method == "Use lower of discrete and smeared" else "")
                            + " (register I-9)")
        if moment_reason == "deep_section_model_outside_range":
            mr_equation += f"; not defined: {moment_point.note if moment_point else ''}"
    squat = reinforced and wall.height / wall.length < 1.0
    grout_weight, grout_status, grout_text = bond_beam_grout
    self_weight_equation = "unit material plus grout volume"
    if grout_status == "declared":
        self_weight_equation += f"; includes the {grout_text}"
    elif grout_status == "undeclared":
        self_weight_equation += "; bond-beam course grout not included (courses not declared)"
    trace = [
        TraceEntry("f'm,ug", f"{section.fm_ungrouted:.3f}", "MPa", "CSA Table 4 concrete-block value" + table4_row, "Table 4"),
        TraceEntry("f'm,g", f"{section.fm_grouted:.3f}", "MPa", "CSA Table 4 grouted-block value" + table4_row, "Table 4"),
        TraceEntry("f'm,eff", f"{section.weighted_fm:.3f}", "MPa", "sum(f'm,i Ai) / Ae", "Table 4 partial-grout note"),
        TraceEntry("Ae", f"{section.area:.1f}", "mm2",
                   "mortar-bedded area plus grouted void area"
                   + (f"; semi-solid units with full mortar bedding: net-area fraction {wall.unit_solid_fraction:g} "
                      "x lw x t, with the solid-unit f'm (Table 4 note dagger)" if semi_solid else ""),
                   f"{flex_clause}.3"),
        TraceEntry("tf (Ae)", _fmt(section.face_shell_thickness, 1), "mm",
                   section.face_shell_source or "no ungrouted segment in this section", f"{flex_clause}.3"),
        TraceEntry("least clear cell", _fmt(wall.least_clear_cell_dimension, 1), "mm", "declared least clear dimension of the reinforced cell",
                   "12.1.3" if wall.edition == "S304-14" else "13.1.3"),
        TraceEntry("gamma_g", f"{section.gamma_g:.4f}", "-",
                   "1.0 fully grouted or full solid block; otherwise (hollow, partially grouted, semi-solid) "
                   "min(Ae/Ag, 0.5)", diagonal_clause),
        TraceEntry("Pr,max", f"{cap:.3f}", "kN", "0.80 [sum(0.85 phi_m f'm,i Ai) + eligible compression-steel net force]", f"{flex_clause}.4"),
        TraceEntry("Mr(Pf)", "-" if moment_resistance is None else f"{moment_resistance:.3f}", "kN-m", mr_equation, f"{flex_clause}.2"),
    ]
    if reinforced:
        trace.append(TraceEntry(
            "kdev", f"{kdev:.4f}", "-",
            f"min(1, available {wall.available_vertical_development:.0f} mm / ld {detailing.vertical_development_required:.1f} mm): "
            "tension-bar stress <= kdev fy in Mr and Tr; S304:24 dowel force x kdev; S304-14 dowels all-or-nothing "
            "(register I-13)",
            "12.4.1.1; 12.5.4.4(b)" if wall.edition == "S304-14" else "13.4.1.1; 13.5.4.4 b); 11.10.2.6.3 c)"))
    if squat:
        trace.append(TraceEntry(
            "d (squat)", _fmt(moment_point.reduced_depth if moment_point is not None else None, 1), "mm",
            _squat_text(wall, moment_point), "10.2.8" if wall.edition == "S304-14" else "11.2.8"))
    trace += [
        TraceEntry("dv", f"{shear.effective_depth:.1f}", "mm", shear.effective_depth_basis, diagonal_clause),
        TraceEntry("M/(Vdv)", f"{shear.moment_shear_ratio:.4f}", "-", "limited to 0.25 through 1.0", diagonal_clause),
        # vm: S304-14 7.10.2.3 (p56) / 10.10.2.3 (p81); S304:24 8.10.2.3 (PDF p63,
        # June 2025 errata); no vm in the S304:24 11.10.2 beta routes.
        TraceEntry("vm", _fmt(shear.masonry_shear_strength, 4), "MPa",
                   S304_24_URM_VM_NOTE if wall.edition == "S304:24" and not reinforced
                   else ("0.16(2 - Mf/(Vf dv)) sqrt(f'm)" if wall.edition == "S304-14"
                         else "not used: S304:24 11.10.2 beta route"),
                   diagonal_clause if shear.masonry_shear_strength is None else diagonal_clause + ".3"),
        TraceEntry("Vm", _fmt(shear.masonry_resistance), "kN", shear.method, diagonal_clause),
        # UI-2: an unreinforced wall has no Vs term, so no horizontal-steel credit text.
        TraceEntry("Vs", f"{shear.steel_resistance:.3f}", "kN",
                   shear.method + (f"; {shear.horizontal_credit_basis}" if shear.horizontal_credit_basis and reinforced
                                   else "; no Vs term for an unreinforced wall" if not reinforced else ""),
                   diagonal_clause),
        TraceEntry("Vr", _fmt(shear.resistance), "kN",
                   "min(Vm + Vs, Vr,max)" + (f": {shear_governing_term(shear)} governs"
                                             if shear_governing_term(shear) is not None else ""),
                   diagonal_clause),
        TraceEntry("Vr (no horizontal steel)", _fmt(shear.resistance_without_horizontal_steel), "kN",
                   ("Vr with Av = 0: horizontal steel required for in-plane shear when Vf exceeds it "
                    f"({ {True: 'required', False: 'not required', None: 'undecided'}[shear.horizontal_steel_required]}; "
                    "register I-17)") if reinforced else
                   ("unreinforced wall: Vr has no Vs term, so horizontal steel is not required for diagonal shear "
                    f"and {_edition_clause(wall, '10.15.1.4', '11.15.1.4')} does not apply (B2); stack-pattern "
                    f"head-joint steel is checked against {_edition_clause(wall, '7.10.4', '8.10.4')}"),
                   _edition_clause(wall, "10.15.1.4", "11.15.1.4") if reinforced else diagonal_clause),
        TraceEntry("self-weight", f"{self_weight:.3f}", "kN", self_weight_equation, "wall-level dead load"),
        TraceEntry("bond-beam grout", f"{grout_weight:.3f}", "kN",
                   grout_text or "no bond-beam course grout (no bond beams, or no ungrouted length)",
                   "2.2 (bond beam)" if wall.edition == "S304-14" else "3.1 (bond beam)"),
        TraceEntry("Pd", _fmt(pd), "kN", f"{pd_basis}; Pd_case = {PD_DEAD_LOAD_FACTOR} D_cnt + min(0, N_lat - N_cb) + N_cb "
                   "+ N_up, factor 0.9 in every combination (register I-1)", diagonal_clause),
        TraceEntry("Pd used", _fmt(pd_used), "kN",
                   ("min(Pd, Pf) = min(" + _fmt(pd) + f", {wall.factored_axial:.3f}): Pd is part of the compression on "
                    "the section, never more than Pf (G11, register I-3); Vm uses 0.25 max(0, Pd used), sliding "
                    "C = max(0, Pd used + phi_s As,dev fy)") if pd is not None else "case Pd not supplied",
                   diagonal_clause),
        TraceEntry("beta", "-" if shear.beta is None else f"{shear.beta:.6f}", "-", shear.method, diagonal_clause),
        TraceEntry("theta", "-" if shear.theta_degrees is None else f"{shear.theta_degrees:.3f}", "deg", shear.method, diagonal_clause),
        TraceEntry("epsilon_x", "-" if shear.epsilon_x is None else f"{shear.epsilon_x:.7f}", "-",
                   "S304:24 general shear method" + (f"; {shear.epsilon_x_basis}" if shear.epsilon_x_basis else ""), diagonal_clause),
        TraceEntry("ze", "-" if shear.ze is None else f"{shear.ze:.3f}", "mm",
                   "S304:24 general shear method" + (f"; {shear.ze_basis}" if shear.ze_basis else ""), diagonal_clause),
        TraceEntry("ft", f"{section.ft:.3f}", "MPa", _ft_basis(wall), _ft_clause(wall)),
        TraceEntry("Vr,slide", _fmt(sliding.resistance), "kN", sliding.method, _sliding_clause(wall)),
        TraceEntry("Auc", "-" if wall.sliding_plane != "Between masonry courses" else f"{sliding.uncracked_area:.1f}",
                   "mm2",
                   ("between-course shear-bond area: " + sliding.uncracked_area_basis
                    if wall.sliding_plane == "Between masonry courses" else "not used at the support joint"),
                   _bond_route_clause(wall)),
        TraceEntry("Vr,vertical joint", "-" if shear.stack_vertical_resistance is None else f"{shear.stack_vertical_resistance:.3f}", "kN", "stack-pattern vertical joint resistance; checked separately from horizontal Vf", shear_clause + ".4"),
        TraceEntry("vertical ld", f"{detailing.vertical_development_required:.3f}", "mm",
                   "CSA straight deformed-bar development" + (f"; {detailing.vertical_development_basis}"
                                                               if detailing.vertical_development_basis else ""),
                   "12.4.2.3" if wall.edition == "S304-14" else "13.4.2.3"),
        TraceEntry("horizontal ld", _fmt(detailing.horizontal_development_required), "mm",
                   (f"joint-wire development in mortar; {detailing.horizontal_development_basis}"
                    if wall.horizontal_reinforcement_type == "Joint reinforcement" else
                    "CSA straight deformed-bar development of the bond-beam bars"
                    + (f"; {detailing.horizontal_development_basis}" if detailing.horizontal_development_basis else "")
                    + f"; {_k1_text(wall)}"
                    if wall.horizontal_reinforcement_type == "Bond beam bars" else
                    # UI-6: no k1 text without bond-beam bars.
                    "no horizontal reinforcement entered"),
                   "12.4.2.3; 12.4.2.5(a)" if wall.edition == "S304-14" else "13.4.2.3; 13.4.2.5(a)"),
    ]
    # G10 (UI-4, C3): shear and sliding values the engine computed but did not
    # report: Vr,max, both S304:24 routes and Av,min, the required horizontal Av,
    # and the developed and required steel across the sliding plane.
    route = shear.method.split(";")[0]
    shear_rows = [TraceEntry("Vr,max", f"{shear.maximum_resistance:.3f}", "kN", _vr_max_equation(wall),
                             _vr_max_clause(wall))]
    if wall.edition == "S304:24" and reinforced:
        for name, value, clause, key in (("Vr (simplified)", shear.simplified_resistance, "11.10.2.5", "simplified"),
                                         ("Vr (general)", shear.general_resistance, "11.10.2.6", "general")):
            if value is not None:
                text = (f"min(Vm + Vs, Vr,max) with beta and theta of {clause}"
                        + ("; selected" if key in route else "; not selected"))
            elif key == "simplified" and wall.factored_axial < 0.0:
                text = "not used under net axial tension (11.10.2.4)"
            else:
                text = f"not evaluated: {PD_REQUIRED}"
            shear_rows.append(TraceEntry(name, _fmt(value), "kN", text, clause))
        shear_rows.append(TraceEntry(
            "Av,min", _fmt(shear.minimum_horizontal_area_2024, 2), "mm2",
            "0.35 t s / fy with the entered s and fy of the horizontal steel"
            if shear.minimum_horizontal_area_2024 is not None else
            "not reported: 11.10.2.7 applies to fully grouted masonry with horizontal steel entered",
            "11.10.2.7"))
    if reinforced:
        if shear.required_horizontal_area is not None:
            required_text = ("(Vf - Vm) s / (0.6 phi_s fy dv): Av at each level for the entered s"
                             if wall.edition == "S304-14" else
                             "(Vf - Vm) s / (phi_s fy dv cot theta), dv cot theta not above hw, on the selected route: "
                             "Av at each level for the entered s")
        elif shear.resistance is not None:
            required_text = "not computed: Vf > Vr,max, so horizontal steel cannot raise Vr enough"
        else:
            required_text = f"not evaluated: {PD_REQUIRED}"
        shear_rows.append(TraceEntry("Av required", _fmt(shear.required_horizontal_area, 2), "mm2", required_text,
                                     _edition_clause(wall, "10.10.2.1", "11.10.2.3")))
    at = next(i for i, row in enumerate(trace) if row.variable == "Vr") + 1
    trace[at:at] = shear_rows
    if not reinforced and wall.sliding_plane == "Between masonry courses":
        dowel_text = "not applicable: no dowel crosses a bed joint between courses of an unreinforced wall"
    elif sliding.required_dowel_area is None:
        dowel_text = "not evaluated (see Vr,slide)"
    else:
        dowel_text = ("As,dev fully developed such that phi_m mu (Pd + phi_s As,dev fy) = Vf" if wall.edition == "S304-14"
                      else "As,dev fully developed such that mu (Pd + phi_s As,dev fy) = Vf (no phi_m, register I-4)")
        if wall.sliding_plane == "Between masonry courses":
            dowel_text += "; 0 when the shear-bond route alone resists Vf"
    at = next(i for i, row in enumerate(trace) if row.variable == "Vr,slide") + 1
    trace[at:at] = [
        TraceEntry("As,dev across sliding plane", f"{sliding.developed_vertical_area:.1f}", "mm2",
                   ("developed vertical bars crossing the plane" if reinforced else
                    "base dowels of an unreinforced wall counted at the support joint (B3)")
                   + "; S304-14 counts fully developed bars only, S304:24 x kdev (register I-13)",
                   _sliding_clause(wall)),
        TraceEntry("As required across sliding plane", _fmt(sliding.required_dowel_area, 2), "mm2", dowel_text,
                   _sliding_clause(wall)),
    ]
    if detailing.vertical_compression_development is not None:
        # G6 (A8): tied compression steel credited.
        trace.insert(
            next(i for i, row in enumerate(trace) if row.variable == "vertical ld") + 1,
            TraceEntry("vertical ld (compression)", f"{detailing.vertical_compression_development:.3f}", "mm",
                       _compression_development(wall)[1], _edition_clause(wall, "12.4.3", "13.4.3")))
    # G7 (A5): 12.4.8.4 / 13.4.8.4 embedment of continuing bars, after the vertical ld rows.
    trace.insert(
        max(i for i, row in enumerate(trace) if row.variable.startswith("vertical ld")) + 1,
        TraceEntry("continuing-bar embedment",
                   "-" if detailing.continuing_embedment_required is None
                   else f"{detailing.continuing_embedment_required:.3f}", "mm",
                   "not used: vertical bars continuous or wall unreinforced"
                   if detailing.continuing_embedment_required is None else
                   "ld + max(d, 12 db) beyond the point where the terminated bars are no longer needed for flexure "
                   "(d = depth of the extreme tension bar)",
                   _edition_clause(wall, "12.4.8.4", "13.4.8.4")))
    if detailing.horizontal_hook_development is not None:
        # G5 review: 20M / 25M hook at the wall end (register I-17); final review
        # (F5): S304:24 counts it in the seismic minimum only (register I-22).
        trace.insert(
            next(i for i, row in enumerate(trace) if row.variable == "horizontal ld") + 1,
            TraceEntry("hook ldh", f"{detailing.horizontal_hook_development:.3f}", "mm",
                       "bond-beam bar hooked at the wall end, from the critical section to the outside of the hook; "
                       + _edition_clause(wall, "", "for the seismic minimum horizontal steel only, Vs = 0 (13.4.11.2 a)); ")
                       + _hook_development(wall)[1], _edition_clause(wall, "12.4.5", "13.4.5")))
    if detailing.joint_wire_lap_required is not None:
        trace.append(TraceEntry("joint-wire lap", f"{detailing.joint_wire_lap_required:.3f}", "mm",
                                _joint_wire_lap(wall)[1],
                                _edition_clause(wall, "10.15.3; 12.5.4.2", "11.15.3; 13.5.4.2")))
    if wall.edition == "S304:24" and reinforced:
        # B4: whether 11.10.2.6.3 e) (PDF p97) doubled eps_x, after the eps_x row.
        doubled = shear.epsilon_x_doubled
        trace.insert(
            next(i for i, row in enumerate(trace) if row.variable == "epsilon_x") + 1,
            TraceEntry("eps_x doubled", "-" if doubled is None else ("yes" if doubled else "no"), "-",
                       shear.epsilon_x_doubling_basis if doubled is not None else
                       "not evaluated: no net axial tension" if wall.factored_axial >= 0.0 else
                       "not evaluated: no eps_x on this route (partially grouted beta of 11.10.2.6.1)"
                       if section.grouted_length_fraction < 1.0 - 1.0e-8 else
                       "not evaluated: the general route is not formed (see the shear method)",
                       "11.10.2.6.3 e)"))
    if detailing.lap_required is not None:
        trace.append(TraceEntry("lap required", f"{detailing.lap_required:.3f}", "mm", detailing.lap_basis,
                                "12.5.4.2; 12.5.5.1" if wall.edition == "S304-14" else "13.5.4.2; 13.5.5.1"))
    return WallResult(
        wall=wall,
        section=section,
        curve=curve,
        alternate_curve=alternate_curve,
        axial_cap=cap,
        tension_cap=tension_cap,
        moment_resistance=moment_resistance,
        alternate_moment_resistance=alternate_mr,
        pm_utilization=pm_utilization,
        shear=shear,
        sliding=sliding,
        detailing=detailing,
        stability=stability,
        self_weight=self_weight,
        pd=pd,
        sliding_resistance=sliding.resistance,
        sliding_utilization=sliding_utilization,
        checks=checks,
        trace=tuple(trace),
        curve_method=curve_method,
        alternate_curve_method=alternate_curve_method,
        pd_basis=pd_basis,
        moment_resistance_reason=moment_reason,
        development_factor=kdev,
        bond_beam_grout_weight=grout_weight,
        pd_used=pd_used,
    )


__all__ = [
    "BAR_AREAS",
    "BAR_PROPERTIES",
    "BOND_BEAM_ANCHORAGES",
    "HOOK_ANCHORED_BAR_SIZES",
    "INTERPRETATIONS",
    "JOINT_WIRE_MORTAR_FGR",
    "PD_DEAD_LOAD_FACTOR",
    "SEISMIC_CATEGORIES",
    "SEISMIC_PROVISIONS",
    "TABLE_LD_COEFFICIENT",
    "TABLE_LD_OTHER_CASES",
    "TENSION_HALF_BOUNDARY_BAR",
    "UNIT_FACE_SHELL_REFERENCE",
    "URM_CONDITION_ALIASES",
    "URM_FULL_SOLID",
    "URM_GROUTED",
    "URM_HOLLOW",
    "URM_SEMI_SOLID",
    "WALL_ROLES",
    "CalculationError",
    "MissingWeightDeclaration",
    "UnsupportedWeightInterval",
    "Check",
    "DetailingResult",
    "DevelopmentLength",
    "DowelArea",
    "developed_dowel_area",
    "InteractionPoint",
    "SectionProperties",
    "ShearResult",
    "SlidingResult",
    "StabilityResult",
    "TraceEntry",
    "WallInput",
    "WallResult",
    "WallWeightInterval",
    "beta_one",
    "calculate_wall",
    "demand_utilization",
    "interaction_curve",
    "masonry_strengths",
    "moment_at_axial_load",
    "resolved_face_shell_thickness",
    "section_point_at_c",
    "section_properties",
    "shear_governing_term",
    "ties_qualify",
    "validate_bond_beam_courses",
    "wall_self_weight",
    "wall_weight_between",
]
