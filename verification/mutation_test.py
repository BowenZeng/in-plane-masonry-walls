"""Mutation test: change one clause value or rule at a time and check that the test suite notices.

Run from the repository folder with a Python that has the pinned requirements (Streamlit is needed for
the UI mutants):

    python verification/mutation_test.py            # all mutants, parallel
    python verification/mutation_test.py --jobs 4   # number of parallel workers
    python verification/mutation_test.py --only A10 # mutants whose id starts with A10 (or A10,B1)

Each mutant is a plausible misreading of CSA S304-14 / S304:24 (or a UI wiring slip). It is applied to a
copy of the repository in a temporary folder; the repository itself is never modified. The mutant is
CAUGHT when any of these fail, tried in order (the first failure stops the run):

  1. python -m unittest discover -s tests   (IPW_SKIP_CROSSCHECK=1: the clean-room grid is skipped)
  2. python -m unittest tests.test_cleanroom_crosscheck
  3. python verify_in_plane.py
  4. python verify_independent.py

The goal is that every mutant is caught. The script exits 1 if any mutant survives, if a pattern is not
found exactly once (the code moved: update the pattern), or if UI mutants were skipped because Streamlit
is missing. Progress (one line per finished mutant) goes to stderr; the table goes to stdout at the end.

History: M01-M18 are the audit's 18 mutants (8 of them survived the suite at commit c8f8f1e). The other
ids are the 2026-12-03 audit findings; each fix group checked its own mutants while it worked, and they
are collected here so later changes keep them caught. C4-01, C4-02 and E1-01 to E1-07 belong to the
S304:24 June 2025 errata (8.10.2.3 with sqrt(f'm)): C4-02 puts back the vm of the first April 2024 print.
E2-01 and E2-02 cover the edition name on the page and the build id of the errata release.

Excluded as equivalent (cannot change any result): B1 "steel_required = ... is not False" -> "is True";
horizontal_steel_required is None only for unreinforced walls, which never reach that code.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

REPO = pathlib.Path(__file__).resolve().parents[1]
ENGINE = "in_plane_engine.py"
APP = "streamlit_app.py"

# (id, file, description, old text, new text). The old text must occur exactly once in the file.
MUTANTS: list[tuple[str, str, str, str, str]] = [
    # ---- Audit mutants (IP wall app check, section 9.4) --------------------------------------------
    ("M01", ENGINE, "S304:24 Vs: drop dv cot(theta) <= hw (11.10.2.3)",
     "                wall.height,\n            )\n            steel_value", "                math.inf,\n            )\n            steel_value"),
    ("M02", ENGINE, "S304:24 Vr,max 0.25 -> 0.40 (11.10.2.1)", "maximum_value = 0.25 * PHI_M", "maximum_value = 0.40 * PHI_M"),
    ("M03", ENGINE, "S304:24 simplified theta 42 -> 45 (11.10.2.5)", "theta_simplified = 42.0", "theta_simplified = 45.0"),
    ("M04", ENGINE, "S304:24 partial-grout theta 59 -> 42 (11.10.2.5, 11.10.2.6.4)",
     "theta_simplified = theta_general = 59.0", "theta_simplified = theta_general = 42.0"),
    ("M05", ENGINE, "S304:24 Av,min 0.35 t s / fy -> 0.25 (11.10.2.7)", "minimum_av_2024 = 0.35 *", "minimum_av_2024 = 0.25 *"),
    ("M06", ENGINE, "S304:24 eps_x As = all bars, not the tension half (11.10.2.6.3 b))",
     "position >= section.centroid for position", "position >= 0.0 for position"),
    ("M07", ENGINE, "S304-14 stack mu 0.7 -> 1.0 (10.10.4)", "(PHI_M * 0.7 if wall.edition", "(PHI_M * 1.0 if wall.edition"),
    ("M08", ENGINE, "S304:24 bond-beam spacing: drop 0.5 hw (11.15.1.4 b))",
     "            limit = min(limit, 0.5 * wall.height)", "            limit = limit"),
    ("M09", ENGINE, "joint-reinforcement spacing 600 -> 800 (10.15.1.4 / 11.15.1.4)",
     "        return 600.0\n    return math.inf", "        return 800.0\n    return math.inf"),
    ("M10", ENGINE, "tie spacing 16 db -> 24 db (12.2 / 13.2)", "wall.tie_spacing <= min(16.0 *", "wall.tie_spacing <= min(24.0 *"),
    ("M11", ENGINE, "termination 12 db -> 6 db (12.4.8.3 / 13.4.8.3)",
     "termination_extension_required=max(extreme_depth, 12.0 * vertical_diameter)",
     "termination_extension_required=max(extreme_depth, 6.0 * vertical_diameter)"),
    ("M12", ENGINE, "beta1 slope 0.1 per 10 MPa -> 0.2 (10.2.6 / 11.2.6.1)", "0.8 - 0.01 * (fm - 20.0)", "0.8 - 0.02 * (fm - 20.0)"),
    ("M13", ENGINE, "S304-14 Table 4 S 10 MPa (6.5, 5.0) -> (7.0, 5.0)", "10.0: (6.5, 5.0)", "10.0: (7.0, 5.0)"),
    ("M14", ENGINE, "S304:24 Table 4 S 20 MPa grouted 12 -> 13", "20.0: (15.5, 12.0)", "20.0: (15.5, 13.0)"),
    ("M15", ENGINE, "Table 5 hollow Type N 0.30 -> 0.40",
     'URM_HOLLOW: {"Type S": 0.40, "Type N": 0.30}', 'URM_HOLLOW: {"Type S": 0.40, "Type N": 0.40}'),
    ("M16", ENGINE, "minimum vertical bar 0.00125 -> 0.0010 (10.15.1.1 / 11.15.1.1)",
     "minimum = 0.00125 * wall.thickness", "minimum = 0.0010 * wall.thickness"),
    ("M17", ENGINE, "S304-14 squat shear cap factor removed (10.10.2.2)", "            2.0 - aspect\n", "            1.0\n"),
    ("M18", ENGINE, "S304:24 sliding with phi_m like S304-14 (11.10.5.1)",
     'edition_factor = PHI_M if wall.edition == "S304-14" else 1.0', "edition_factor = PHI_M"),
    # ---- Group 1: scope gates (A1 seismic, A2 column-sized members, A11 confirmations) ------------
    ("A1-01", ENGINE, "S304-14 seismic threshold IEFaSa(0.2) 0.35 -> 0.36 (4.5.1, 16.2.1)",
     "return None if wall.ie_fa_sa02 is None else wall.ie_fa_sa02 >= 0.35",
     "return None if wall.ie_fa_sa02 is None else wall.ie_fa_sa02 >= 0.36"),
    ("A1-02", ENGINE, "S304:24 seismic categories SC3/SC4 -> SC4 only (5.5.1, 17.2.1)",
     'wall.seismic_category in ("SC3", "SC4")', 'wall.seismic_category in ("SC4",)'),
    ("A1-03", ENGINE, "seismic rho_v 0.00067 -> 0.0005 (16.4.5.2 / 17.4.5.2)", "rho_v >= 0.00067 - 1.0e-12", "rho_v >= 0.0005"),
    ("A1-04", ENGINE, "seismic rho_h 0.00067 -> 0.0005", "rho_h >= 0.00067 - 1.0e-12", "rho_h >= 0.0005"),
    ("A1-05", ENGINE, "seismic total 0.002 -> 0.0019", "rho_v + rho_h >= 0.002 - 1.0e-12", "rho_v + rho_h >= 0.0019"),
    ("A1-06", ENGINE, "16.5.2 high-hazard spacing 6(t + 10) -> 7(t + 10)",
     "general_limit = min(6.0 * t_plus, 1200.0)", "general_limit = min(7.0 * t_plus, 1200.0)"),
    ("A1-07", ENGINE, "16.5.2 high-hazard cap 1200 -> 1500",
     "general_limit = min(6.0 * t_plus, 1200.0)", "general_limit = min(6.0 * t_plus, 1500.0)"),
    ("A1-08", ENGINE, "16.5.2 spacing 12(t + 10) -> 13(t + 10)", "min(12.0 * t_plus, 2400.0)", "min(13.0 * t_plus, 2400.0)"),
    ("A1-09", ENGINE, "16.5.2 'less than' -> 'not more than'", "ok = spacing < limit - 1.0e-9", "ok = spacing <= limit + 1.0e-9"),
    ("A1-10", ENGINE, "16.5.2 high hazard IEFaSa 0.75 -> 0.85", "(wall.ie_fa_sa02 or 0.0) >= 0.75", "(wall.ie_fa_sa02 or 0.0) >= 0.85"),
    ("A1-11", ENGINE, "16.4.5.4 joint wire spacing 400 -> 600",
     'horizontal_limit = 400.0 if horizontal_type == "Joint reinforcement" else 1200.0',
     'horizontal_limit = 600.0 if horizontal_type == "Joint reinforcement" else 1200.0'),
    ("A1-12", ENGINE, "16.4.5.4 bond-beam spacing 1200 -> 1500",
     'horizontal_limit = 400.0 if horizontal_type == "Joint reinforcement" else 1200.0',
     'horizontal_limit = 400.0 if horizontal_type == "Joint reinforcement" else 1500.0'),
    ("A1-13", ENGINE, "16.4.5.1 end bar 15M -> 10M", 'end_area >= BAR_AREAS["15M"] - 1.0e-8', 'end_area >= BAR_AREAS["10M"] - 1.0e-8'),
    ("A1-14", ENGINE, "seismic rho_h counts uncredited steel (16.4.5.4 continuous)",
     "counted_av = _horizontal_area_detailed(wall, section)", "counted_av = wall.horizontal_reinforcement_area"),
    ("A1-15", ENGINE, "seismic running-bond rule dropped (16.1.2 / 17.1.2)",
     'if wall.bond_pattern == "Stack pattern":\n        if applies and not unreinforced:',
     'if wall.bond_pattern == "Stack pattern" and False:\n        if applies and not unreinforced:'),
    ("A2-01", ENGINE, "column height test > -> >= (2.2 / 3.1 column)",
     "wall.height > 5.0 * (wall.thickness + 10.0)", "wall.height >= 5.0 * (wall.thickness + 10.0)"),
    ("A2-02", ENGINE, "column length test < -> <=",
     "and wall.length < 3.0 * (wall.thickness + 10.0)", "and wall.length <= 3.0 * (wall.thickness + 10.0)"),
    ("A2-03", ENGINE, "column length 3(t + 10) -> 2.5(t + 10)",
     "and wall.length < 3.0 * (wall.thickness + 10.0)", "and wall.length < 2.5 * (wall.thickness + 10.0)"),
    ("A2-04", ENGINE, "unreinforced hollow columns allowed (7.1.2 / 8.1.2)",
     "URM_COLUMN_CONDITIONS = (URM_GROUTED, URM_FULL_SOLID)", "URM_COLUMN_CONDITIONS = (URM_GROUTED, URM_FULL_SOLID, URM_HOLLOW)"),
    ("A11-01", ENGINE, "12.2.5 ties in grout threshold 0.75 -> 0.80",
     "return wall.ie_fa_sa02 is not None and wall.ie_fa_sa02 >= 0.75",
     "return wall.ie_fa_sa02 is not None and wall.ie_fa_sa02 >= 0.80"),
    ("A11-02", ENGINE, "13.2.5 ties in grout SC4 -> SC3/SC4",
     'return wall.seismic_category == "SC4"\n\n\ndef _tie_joint_limit',
     'return wall.seismic_category in ("SC3", "SC4")\n\n\ndef _tie_joint_limit'),
    ("A11-03", ENGINE, "12.1.4 tie-in-joint limit 5 mm -> 6 mm",
     "return min(5.0, wall.mortar_joint_thickness / 2.0)", "return min(6.0, wall.mortar_joint_thickness / 2.0)"),
    ("A11-04", ENGINE, "12.1.4 tie-in-joint limit joint/2 -> joint/1.5",
     "return min(5.0, wall.mortar_joint_thickness / 2.0)", "return min(5.0, wall.mortar_joint_thickness / 1.5)"),
    ("A11-05", ENGINE, "12.5.2.2 lapped bars spacing ls/5 -> ls/4",
     "spacing_limit = min(detailing.lap_required / 5.0, 150.0)", "spacing_limit = min(detailing.lap_required / 4.0, 150.0)"),
    ("A11-06", ENGINE, "12.5.2.2 lapped bars spacing 150 -> 200",
     "spacing_limit = min(detailing.lap_required / 5.0, 150.0)", "spacing_limit = min(detailing.lap_required / 5.0, 200.0)"),
    ("A11-07", ENGINE, "tie location ignored in tie qualification (12.2.5 / 13.2.5)", "        and _tie_location_ok(wall)\n", "\n"),
    # ---- Group 2: materials and unreinforced walls --------------------------------------------------
    ("A3-01", ENGINE, "semi-solid f'm from the ungrouted column (Table 4 dagger note)",
     "wall.unit_solid_fraction * wall.thickness, fm_grouted, False", "wall.unit_solid_fraction * wall.thickness, fm_ungrouted, False"),
    ("A3-02", ENGINE, "semi-solid Ae = lw t (net area ignored)",
     "wall.unit_solid_fraction * wall.thickness, fm_grouted, False", "wall.thickness, fm_grouted, False"),
    ("A3-03", ENGINE, "semi-solid gamma_g = 1 (7.10.2.1 / 8.10.2.1 b))",
     "wall.unit_solid_fraction * wall.thickness, fm_grouted, False", "wall.unit_solid_fraction * wall.thickness, fm_grouted, True"),
    ("A3-04", ENGINE, "semi-solid lower bound 75 % -> 50 % (2.2 / 3.1)",
     "and not 0.75 <= wall.unit_solid_fraction < 1.0", "and not 0.5 <= wall.unit_solid_fraction < 1.0"),
    ("A3-05", ENGINE, "semi-solid accepts 100 % net", "and not 0.75 <= wall.unit_solid_fraction < 1.0",
     "and not 0.75 <= wall.unit_solid_fraction <= 1.0"),
    ("A3-06", ENGINE, "full solid self-weight uses the hollow-unit fraction",
     'if wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID:', "if False:"),
    ("A3-07", ENGINE, "semi-solid ft from the grouted row of Table 5",
     'URM_SEMI_SOLID: {"Type S": 0.40, "Type N": 0.30}', 'URM_SEMI_SOLID: {"Type S": 0.65, "Type N": 0.50}'),
    ("A4-01", ENGINE, "flashing: ft not set to 0 (5.2.1(a) / 6.2.1(a))",
     "    if wall.flashing_at_section:\n        return 0.0\n", "    if False:\n        return 0.0\n"),
    ("A4-02", ENGINE, "flashing: shear-bond area credited across a flashing",
     "    if wall.flashing_at_section:\n        # Engineering judgment (A4)", "    if False:\n        # Engineering judgment (A4)"),
    ("B3-01", ENGINE, "URM dowels credited without development (12.4.2.3 / 13.4.2.3)",
     "        or wall.available_vertical_development < ld - 1.0e-9\n        or diameter > wall.least_clear_cell_dimension / 2.0 + 1.0e-9\n    ):\n        return 0.0\n    return wall.urm_dowel_count",
     "        or diameter > wall.least_clear_cell_dimension / 2.0 + 1.0e-9\n    ):\n        return 0.0\n    return wall.urm_dowel_count"),
    ("B3-02", ENGINE, "URM dowels credited between courses (7.10.5.1 / 8.10.5 support joint only)",
     'if not _urm_dowels_entered(wall) or wall.sliding_plane != "Base/support joint":', "if not _urm_dowels_entered(wall):"),
    ("B3-03", ENGINE, "URM dowel area of one dowel only",
     "    return wall.urm_dowel_count * BAR_AREAS[wall.bar_size]\n", "    return BAR_AREAS[wall.bar_size]\n"),
    ("A6-01", ENGINE, "cracked URM compressed length 3(lw/2 - e) -> 2(lw/2 - e)",
     "compressed = min(max(3.0 * (wall.length / 2.0 - e), 0.0), wall.length)",
     "compressed = min(max(2.0 * (wall.length / 2.0 - e), 0.0), wall.length)"),
    ("A6-02", ENGINE, "URM uncracked test ignores ft (7.2.4 / 8.2.4)",
     "m <= (PHI_M * section.ft + p / section.area) * section.section_modulus + 1.0e-6",
     "m <= (p / section.area) * section.section_modulus + 1.0e-6"),
    ("A6-03", ENGINE, "no warning when the entered Auc exceeds the computed one",
     "and sliding.uncracked_area > sliding.computed_uncracked_area + 1.0e-6", "and False"),
    ("A6-04", ENGINE, "reinforced Auc taken within a = 0.8 c instead of c",
     "s.effective_thickness * max(0.0, min(s.x1, c) - s.x0)", "s.effective_thickness * max(0.0, min(s.x1, 0.8 * c) - s.x0)"),
    ("B7-01", ENGINE, "units above 30 MPa rejected (Table 4 '30 or more')",
     "    if strength >= ordered[-1][0]:\n", '    if strength > ordered[-1][0]:\n        raise CalculationError("above Table 4")\n    if strength >= ordered[-1][0]:\n'),
    ("B2-01", ENGINE, "URM running-bond horizontal steel blocked (7.1.1 / 8.1.1 Note)",
     'Check(\n                    "warning",\n                    "Horizontal reinforcement in unreinforced wall"',
     'Check(\n                    "blocked",\n                    "Horizontal reinforcement in unreinforced wall"'),
    ("C2-01", ENGINE, "stack-pattern bond-beam spacing 800 -> 600 (7.10.4 / 8.10.4, 10.10.4 / 11.10.4)",
     'stack_spacing = 800.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 400.0',
     'stack_spacing = 600.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 400.0'),
    ("C1-01", ENGINE, "URM stack-pattern clause label 7.10.4 -> 10.10.4",
     'stack_clause = "7.10.4" if wall.edition == "S304-14" else "8.10.4"',
     'stack_clause = "10.10.4" if wall.edition == "S304-14" else "11.10.4"'),
    ("C4-01", ENGINE, "S304:24 URM result does not name the June 2025 errata (8.10.2.3)",
     '"Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f\'m)"',
     '"Cl. 8.10.2.3: vm = 0.16(2 - Mf/(Vf dv)) sqrt(f\'m)"'),
    ("C4-02", ENGINE, "S304:24 URM vm without sqrt(f'm), as in the first April 2024 print (8.10.2.3, June 2025 errata)",
     '            vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)\n            method = "S304:24 unreinforced',
     '            vm = 0.16 * (2.0 - ratio)\n            method = "S304:24 unreinforced'),
    # ---- S304:24 June 2025 errata: 8.10.2.3 vm with sqrt(f'm); 8.10.2.1 upper limit; Mf/(Vf dv) limits --
    ("E1-01", ENGINE, "S304:24 URM vm with f'm instead of sqrt(f'm) (8.10.2.3)",
     '            vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)\n            method = "S304:24 unreinforced',
     '            vm = 0.16 * (2.0 - ratio) * fm\n            method = "S304:24 unreinforced'),
    ("E1-02", ENGINE, "upper limit 0.4 phi_m sqrt(f'm) t dv gamma_g not applied (7.10.2.1, 10.10.2.1 / 8.10.2.1)",
     "        resistance = min(uncapped, maximum)\n", "        resistance = uncapped\n"),
    ("E1-03", ENGINE, "upper-limit coefficient 0.40 -> 0.50 (7.10.2.1, 10.10.2.1 / 8.10.2.1)",
     "            0.40\n            * PHI_M\n            * math.sqrt(fm)", "            0.50\n            * PHI_M\n            * math.sqrt(fm)"),
    ("E1-04", ENGINE, "Mf/(Vf dv) lower limit 0.25 dropped (7.10.2.3, 10.10.2.3 / 8.10.2.3, 11.10.2.6.1)",
     "ratio = min(1.0, max(0.25, ratio))", "ratio = min(1.0, max(0.0, ratio))"),
    ("E1-05", ENGINE, "Mf/(Vf dv) upper limit 1 dropped (7.10.2.3, 10.10.2.3 / 8.10.2.3, 11.10.2.6.1)",
     "ratio = min(1.0, max(0.25, ratio))", "ratio = max(0.25, ratio)"),
    ("E1-06", ENGINE, "S304:24 URM 'Diagonal shear' check detail without the 8.10.2.3 statement",
     '            " " + S304_24_URM_VM_NOTE + "."\n            if wall.edition == "S304:24" and wall.wall_type == "Unreinforced masonry"',
     '            " " + S304_24_URM_VM_NOTE + "."\n            if False'),
    ("E1-07", ENGINE, "S304:24 URM vm trace row without the 8.10.2.3 statement",
     '                S304_24_URM_VM_NOTE\n                if wall.edition == "S304:24" and wall.wall_type == "Unreinforced masonry"',
     '                S304_24_URM_VM_NOTE\n                if False'),
    ("E2-01", APP, "page names the S304:24 print without the June 2025 errata (edition naming)",
     "CSA S304:24 (April 2024, incl. June 2025 errata)", "CSA S304:24 (April 2024)"),
    ("E2-02", APP, "build id not bumped for the errata release", 'BUILD_MARKER = "2026-12-03.02"', 'BUILD_MARKER = "2026-12-03.01"'),
    # ---- Group 3: reinforced shear and sliding --------------------------------------------------------
    ("B1-01", ENGINE, "steel required only above Vr without steel + 50 kN",
     "or wall.factored_shear > without.resistance + 1.0e-8", "or wall.factored_shear > without.resistance + 50.0"),
    ("B1-02", ENGINE, "stack pattern not always 'required' (10.10.4 / 11.10.4)",
     'wall.bond_pattern == "Stack pattern"\n        or wall.factored_shear', 'False\n        or wall.factored_shear'),
    ("B1-03", ENGINE, "horizontal steel always required", "    return required, without.resistance", "    return True, without.resistance"),
    ("B1-04", ENGINE, "horizontal steel never required", "    return required, without.resistance", "    return False, without.resistance"),
    ("B1-05", ENGINE, "non-required steel beyond the spacing limit still credited", "                av = 0.0\n", "                pass\n"),
    ("B1-06", ENGINE, "non-required steel rules stay blocked",
     '                    checks.append(Check("warning", title, detail + not_required_note, clause))',
     '                    checks.append(Check("blocked", title, detail + not_required_note, clause))'),
    ("B4-01", ENGINE, "S304:24 eps_x always doubled under tension (11.10.2.6.3 e))",
     "epsilon_x_doubled = face_stress < 0.0", "epsilon_x_doubled = True"),
    ("B4-02", ENGINE, "S304:24 eps_x never doubled", "epsilon_x_doubled = face_stress < 0.0", "epsilon_x_doubled = False"),
    ("B4-03", ENGINE, "compression-face stress sign of Mf/S",
     "+ wall.factored_moment * 1_000_000.0 / section.section_modulus", "- wall.factored_moment * 1_000_000.0 / section.section_modulus"),
    ("B4-04", ENGINE, "0.003 cap not applied after doubling", "epsilon_x = min(0.003, 2.0 * epsilon_x)", "epsilon_x = 2.0 * epsilon_x"),
    ("PD-01", ENGINE, "Pd kept in diagonal shear under uplift (10.10.2.1; 3.2 Pd)",
     "pd_used_kN = 0.0 if wall.factored_axial < 0.0 else pd_kN", "pd_used_kN = pd_kN"),
    ("PD-02", ENGINE, "Pd = 0 also at Pf = 0",
     "pd_used_kN = 0.0 if wall.factored_axial < 0.0 else pd_kN", "pd_used_kN = 0.0 if wall.factored_axial <= 0.0 else pd_kN"),
    ("DV-01", ENGINE, "S304-14 two-bar dv 0.72 lw -> 0.8 lw (2.3 dv)",
     "dv = max(0.9 * d, 0.72 * wall.length)", "dv = max(0.9 * d, 0.8 * wall.length)"),
    ("DV-02", ENGINE, "S304-14 two-bar dv 0.9 d -> 1.0 d", "dv = max(0.9 * d, 0.72 * wall.length)", "dv = max(1.0 * d, 0.72 * wall.length)"),
    ("DV-03", ENGINE, "S304-14 two-bar dv capped at 0.8 lw",
     "dv = max(0.9 * d, 0.72 * wall.length)", "dv = min(0.8 * wall.length, max(0.9 * d, 0.72 * wall.length))"),
    ("DV-04", ENGINE, "two-bar d measured to the wrong bar",
     "d = wall.length - wall.end_bar_distance", "d = wall.length - 2.0 * wall.end_bar_distance"),
    ("DV-05", ENGINE, "two-bar dv rule applied to S304:24 (3.2 dv has no qualifier)",
     'if wall.edition == "S304-14" and wall.wall_type != "Unreinforced masonry" and wall.bar_count == 2:',
     'if wall.wall_type != "Unreinforced masonry" and wall.bar_count == 2:'),
    ("AN-01", ENGINE, "20M anchorage warning dropped (12.4.11.2 / 13.4.11.2)",
     'wall.horizontal_bar_size in ("20M", "25M")', 'wall.horizontal_bar_size in ("25M",)'),
    # ---- Group 4: detailing -------------------------------------------------------------------------
    ("B6-01", ENGINE, "S304:24 dcs keeps cell/2 (3.2 dcs outside surface)",
     '    if wall.edition == "S304-14":\n        terms.insert(0, ("cell/2"', '    if True:\n        terms.insert(0, ("cell/2"'),
    ("B6-02", ENGINE, "S304-14 dcs drops cell/2 (2.3 dcs closest surface)",
     '    if wall.edition == "S304-14":\n        terms.insert(0, ("cell/2"', '    if False:\n        terms.insert(0, ("cell/2"'),
    ("B6-03", ENGINE, "dcs 2.5 db cap removed (12.4.2.3 / 13.4.2.3)", "denominator = min(dcs, 2.5 * diameter)", "denominator = dcs"),
    ("A7-01", ENGINE, "epoxy flag ignored for bond beams (12.4.2.5(b) / 13.4.2.5 b))",
     "epoxy = wall.epoxy_coated_horizontal_bars\n", "epoxy = False\n"),
    ("A7-02", ENGINE, "k2 1.5 -> 1.2", "k2 = 1.5 if clear_cover", "k2 = 1.2 if clear_cover"),
    ("A7-03", ENGINE, "k1 k2 <= 1.7 cap removed", "* min(k1 * k2, 1.7)\n", "* (k1 * k2)\n"),
    ("A7-04", ENGINE, "k2 clear spacing 6 db -> 3 db", "spacing - diameter < 6.0 * diameter", "spacing - diameter < 3.0 * diameter"),
    ("A8-01", ENGINE, "compression ld 0.24 -> 0.20 (12.4.3.1 / 13.4.3.1)",
     "0.24 * diameter * wall.fy / math.sqrt(wall.in_situ_grout_strength), 0.044",
     "0.20 * diameter * wall.fy / math.sqrt(wall.in_situ_grout_strength), 0.044"),
    ("A8-02", ENGINE, "compression ld 200 mm floor dropped", "    return max(basic, 200.0)\n", "    return basic\n"),
    ("A8-03", ENGINE, "compression lap 0.073 -> 0.060 (12.5.5.1 / 13.5.5.1)", "0.073 * wall.fy * diameter if", "0.060 * wall.fy * diameter if"),
    ("A8-04", ENGINE, "compression lap 0.83 always (12.5.5.4 / 13.5.5.4)",
     "return (0.83 * lap if confined else lap), confined", "return 0.83 * lap, confined"),
    ("A8-05", ENGINE, "compression lap 0.83 never", "return (0.83 * lap if confined else lap), confined", "return lap, confined"),
    ("A8-06", ENGINE, "tie area 0.0015 t s -> 0.0010 t s",
     "0.0015 * wall.thickness * wall.tie_spacing", "0.0010 * wall.thickness * wall.tie_spacing"),
    ("A8-07", ENGINE, "governing development ignores compression",
     "vertical_ld = max(tension_ld, compression_ld or 0.0)", "vertical_ld = tension_ld"),
    ("A9-01", ENGINE, "joint-wire fy limit 485 -> 500 MPa (5.5 / 6.5, G30.3)", "WIRE_FY_G30_3 = 485.0", "WIRE_FY_G30_3 = 500.0"),
    ("A10-01", ENGINE, "Type S mortar f'gr 10 -> 20 MPa (12.4.1.3 / 13.4.1.3)",
     "WIRE_MORTAR_FGR_TYPE_S = 10.0", "WIRE_MORTAR_FGR_TYPE_S = 20.0"),
    ("A10-02", ENGINE, "smooth wire factor 2 dropped (12.4.2.2 / 13.4.2.2)",
     "ld = deformed_ld if wall.joint_wire_deformed else 2.0 * deformed_ld", "ld = deformed_ld"),
    ("A10-03", ENGINE, "Class B lap 1.3 ld -> 1.0 ld (12.5.4.2 / 13.5.4.2)",
     "lap = max(300.0, 1.3 * ld)", "lap = max(300.0, 1.0 * ld)"),
    ("A10-04", ENGINE, "wire lap not a credit condition (10.15.3 / 11.15.3)",
     "        if not _joint_wire_lap_ok(wall):\n            return 0.0\n", ""),
    ("A5-01", ENGINE, "cut-off condition a) 2/3 -> 3/4 Vr (12.4.8.5 / 13.4.8.5)",
     "condition_a = vf <= 2.0 / 3.0 * vr", "condition_a = vf <= 3.0 / 4.0 * vr"),
    ("A5-02", ENGINE, "cut-off condition b) t s/(3 fy) -> t s/(4 fy)", "(3.0 * wall.horizontal_fy)", "(4.0 * wall.horizontal_fy)"),
    ("A5-03", ENGINE, "cut-off spacing d/(8 beta_b) -> d/(6 beta_b)",
     "depth / (8.0 * wall.cutoff_area_ratio)", "depth / (6.0 * wall.cutoff_area_ratio)"),
    ("A5-04", ENGINE, "beta_b ignored", "depth / (8.0 * wall.cutoff_area_ratio)", "depth / 8.0"),
    ("A5-05", ENGINE, "embedment max(ld + d, 12 db) (12.4.8.4 / 13.4.8.4)",
     "tension_ld + max(extreme_depth, 12.0 * vertical_diameter)", "max(tension_ld + extreme_depth, 12.0 * vertical_diameter)"),
    ("A5-06", ENGINE, "embedment 12 db dropped",
     "tension_ld + max(extreme_depth, 12.0 * vertical_diameter)", "tension_ld + extreme_depth"),
    ("A5-07", ENGINE, "cut-off condition b) dropped", "condition_a or condition_b,", "condition_a,"),
    ("A5-08", ENGINE, "cut-off condition a) dropped", "condition_a or condition_b,", "condition_b,"),
    ("A5-09", ENGINE, "cut-off spacing test dropped", "condition_b = excess_ok and spacing_ok", "condition_b = excess_ok"),
    ("A5-10", ENGINE, "minimum vertical continuity confirmation ignored (10.15.1.2 / 11.15.1.2)",
     "        wall.minimum_vertical_continuous_confirmed,\n", "        True,\n"),
    ("A5-11", ENGINE, "blank embedment passes", "provided is not None and provided >= required - 1.0e-8",
     "provided is None or provided >= required - 1.0e-8"),
    ("A5-12", ENGINE, "excess area ignores the area required for shear", "excess = area - needed", "excess = area"),
    # ---- Group 5 and UI wiring (need Streamlit) -------------------------------------------------------
    ("B5-01", APP, "developed bars at the sliding plane default min(5, n) (10.10.5.1 / 11.10.5.1)",
     "                max_value=bar_count if reinforced else 0,\n                value=bar_count if reinforced else 0,",
     "                max_value=bar_count if reinforced else 0,\n                value=min(5, bar_count) if reinforced else 0,"),
    ("C3-01", APP, "Vr,max row shows Vr", 'result.shear.maximum_resistance, "kN"),', 'result.shear.resistance, "kN"),'),
    ("C3-02", APP, "simplified-route row shows the general route",
     "else result.shear.simplified_resistance", "else result.shear.general_resistance"),
    ("C3-03", APP, "Av,min row blank", 'result.shear.minimum_horizontal_area_2024, "mm2"),', 'None, "mm2"),'),
    ("C3-04", APP, "required dowel area row zero", 'result.sliding.required_dowel_area, "mm2"),', '0.0, "mm2"),'),
    ("UI-01", APP, "flashing mu not passed to the engine (10.10.5 / 11.10.5 Note 3)",
     "sliding_friction = float(flashing_mu)", "sliding_friction = 0.7"),
    ("UI-02", APP, "URM dowels not passed", "urm_dowel_count=urm_dowels if not reinforced else 0,", "urm_dowel_count=0,"),
    ("UI-03", APP, "epoxy bond beams not passed",
     'epoxy_coated_horizontal_bars=bool(epoxy_horizontal and horizontal_type == "Bond beam bars"),',
     "epoxy_coated_horizontal_bars=False,"),
    ("UI-04", APP, "Auc always 0.5",
     "uncracked_area_fraction=None if uncracked_fraction is None else float(uncracked_fraction),", "uncracked_area_fraction=0.5,"),
    ("UI-05", APP, "flashing joint not flagged", "flashing_at_section=bool(flashing_checked or flashing_joint),",
     "flashing_at_section=bool(flashing_checked),"),
    ("UI-06", APP, "seismic category not passed", "seismic_category=seismic_category,", "seismic_category=None,"),
    ("UI-07", APP, "IEFaSa(0.2) not passed", "ie_fa_sa02=None if ie_fa_sa02 is None else float(ie_fa_sa02),", "ie_fa_sa02=None,"),
    ("UI-08", APP, "tie location not passed",
     "ties_in_mortar_joints=bool(ties_in_joints and compression_tied and reinforced),", "ties_in_mortar_joints=False,"),
    ("UI-09", APP, "joint-wire lap not passed", "provided_wire_lap=float(wire_lap),", "provided_wire_lap=400.0,"),
    ("UI-10", APP, "continuing-bar embedment not passed",
     "continuing_bar_embedment=None if continuing_embedment is None else float(continuing_embedment),",
     "continuing_bar_embedment=None,"),
    ("UI-11", APP, "toothed-joint confirmation always ticked",
     "no_toothed_joints_confirmed=bool(no_toothed_joints),", "no_toothed_joints_confirmed=True,"),
    # ---- Review of the fix branch (2026-12-03) ----------------------------------------------------------
    ("RV-01", ENGINE, "seismic rho_h needs the shear-anchorage tick (16.4.5.1 / 17.4.5.1 against 12.4.11.2 / 13.4.11.2)",
     "counted_av = _horizontal_area_detailed(wall, section)", "counted_av = _horizontal_area_credited(wall, section)"),
    ("RV-02", ENGINE, "cut-off bars in a seismic wall pass without the confirmation (16.4.5.3 / 17.4.5.3)",
     "continuity_ok = wall.seismic_vertical_continuous_confirmed", "continuity_ok = True"),
    ("RV-03", ENGINE, "cut-off bars in a seismic wall always blocked (16.4.5.3 / 17.4.5.3)",
     "continuity_ok = wall.seismic_vertical_continuous_confirmed", "continuity_ok = False"),
    ("RV-04", APP, "continuing-bar confirmation always ticked",
     "seismic_vertical_continuous_confirmed=bool(seismic_vertical_continuous and not bars_continuous and reinforced),",
     "seismic_vertical_continuous_confirmed=True,"),
    ("RV-05", APP, "continuing-bar confirmation not passed",
     "seismic_vertical_continuous_confirmed=bool(seismic_vertical_continuous and not bars_continuous and reinforced),",
     "seismic_vertical_continuous_confirmed=False,"),
    ("RV-06", ENGINE, "no warning for the computed Auc with out-of-plane load (Auc definition, 7.10.5.1 / 3.2)",
     "if computed_auc_governs and wall.oop_check_provided and wall.oop_utilization > 0.0:", "if False:"),
    ("RV-07", ENGINE, "computed-Auc caveat and warning also when the friction route governs",
     "        and sliding.bond_route >= sliding.reinforced_route - 1.0e-9\n    )\n", "    )\n"),
    ("RV-08", ENGINE, "computed Auc basis does not say in-plane only",
     'uncracked_area, uncracked_basis = computed_area, AUC_IN_PLANE_ONLY + ": " + computed_basis',
     'uncracked_area, uncracked_basis = computed_area, "computed: " + computed_basis'),
    ("RV-09", APP, "simplified-route row shown under net axial tension (11.10.2.4)",
     "return None if result.wall.factored_axial < 0.0 else result.shear.simplified_resistance",
     "return result.shear.simplified_resistance"),
    ("RV-10", ENGINE, "Av,min reported for partially grouted walls (11.10.2.7 is for fully grouted walls)",
     "        minimum_horizontal_area_2024=minimum_av_2024_reported,\n", "        minimum_horizontal_area_2024=minimum_av_2024,\n"),
    ("RV-11", ENGINE, "Av,min reported with no horizontal steel entered (no spacing s)",
     '            if wall.horizontal_reinforcement_type != "None":\n                minimum_av_2024_reported = minimum_av_2024\n',
     "            minimum_av_2024_reported = minimum_av_2024\n"),
    ("RV-12", APP, "face-shell input greyed out for fully grouted walls with joint wire (wire dcs, 12.4.2.3 / 13.4.2.3)",
     'disabled=wall_type == "Fully grouted reinforced masonry" and not joint_wire_selected,',
     'disabled=wall_type == "Fully grouted reinforced masonry",'),
    ("RV-13", APP, "fy greyed out for unreinforced walls without dowels (required dowel area row)",
     "            step=10.0,\n            help=\"For an unreinforced wall: the yield strength of the base dowels",
     "            step=10.0,\n            disabled=not reinforced and not dowel_inputs,\n            help=\"For an unreinforced wall: the yield strength of the base dowels"),
    # The reviewer's extra mutants (UI wiring, comparison rows, engine gates). RV-14 to RV-22 and RV-30
    # survived the suite at commit f933ca5; the tests added with them catch them now.
    ("RV-14", APP, "flashing checkbox ignored (5.2.1(a) / 6.2.1(a))",
     "flashing_at_section=bool(flashing_checked or flashing_joint),", "flashing_at_section=bool(flashing_joint),"),
    ("RV-15", APP, "unreinforced-not-combined confirmation always ticked (4.5.3 / 5.5.3)",
     "urm_not_combined_confirmed=bool(urm_not_combined and not reinforced),", "urm_not_combined_confirmed=True,"),
    ("RV-16", APP, "lap-in-same-cell confirmation always ticked (12.5.2.2 / 13.5.2.2)",
     "lap_bars_same_cell_confirmed=bool(lap_same_cell and splice_present and reinforced),", "lap_bars_same_cell_confirmed=True,"),
    ("RV-17", APP, "SFRS confirmation always ticked (16.3-16.11 / 17.3-17.11)",
     "seismic_sfrs_confirmed=bool(seismic_sfrs_confirmed and reinforced),", "seismic_sfrs_confirmed=True,"),
    ("RV-18", APP, "conventional-construction tick not passed (16.5.2 / 17.5.2)",
     "seismic_conventional_construction=bool(seismic_conventional and reinforced),", "seismic_conventional_construction=False,"),
    ("RV-19", APP, "cut-off area ratio beta_b not passed (12.4.8.5 / 13.4.8.5)",
     "cutoff_area_ratio=float(cutoff_area_ratio),", "cutoff_area_ratio=1.0,"),
    ("RV-20", APP, "entered Auc fraction ignored (7.10.5.1 / 8.10.5)",
     "uncracked_area_fraction=None if uncracked_fraction is None else float(uncracked_fraction),", "uncracked_area_fraction=None,"),
    ("RV-21", APP, "'Vr without horizontal steel' row shows Vr",
     'result.shear.resistance_without_horizontal, "kN"),', 'result.shear.resistance, "kN"),'),
    ("RV-22", APP, "'Computed uncracked area Auc' row blank",
     'result.sliding.computed_uncracked_area, "mm2"),', 'None, "mm2"),'),
    ("RV-23", APP, "minimum-vertical-continuous confirmation always ticked (10.15.1.2 / 11.15.1.2)",
     "minimum_vertical_continuous_confirmed=bool(minimum_vertical_continuous),", "minimum_vertical_continuous_confirmed=True,"),
    ("RV-24", APP, "smooth-wire choice not passed (12.4.2.2 / 13.4.2.2)",
     "joint_wire_deformed=bool(joint_wire_deformed),", "joint_wire_deformed=True,"),
    ("RV-25", APP, "general-route row shows the simplified route",
     'result.shear.general_resistance, "kN"),', 'result.shear.simplified_resistance, "kN"),'),
    ("RV-26", APP, "vm row blank", 'result.shear.masonry_shear_strength, "MPa"),', 'None, "MPa"),'),
    ("RV-27", APP, "joint-wire lap row blank", 'result.detailing.joint_wire_lap_required, "mm"),', 'None, "mm"),'),
    ("RV-28", APP, "continuing-bar embedment row blank", 'result.detailing.continuing_embedment_required, "mm"),', 'None, "mm"),'),
    ("RV-29", APP, "developed steel row blank", 'result.sliding.developed_vertical_area, "mm2"),', 'None, "mm2"),'),
    ("RV-30", ENGINE, "conventional spacing cap 2400 -> 3000 (16.5.2(a) / 17.5.2 a))",
     "min(12.0 * t_plus, 2400.0)", "min(12.0 * t_plus, 3000.0)"),
    ("RV-31", ENGINE, "stack-pattern joint-wire spacing 400 -> 600 (7.10.4 / 10.10.4)",
     'stack_spacing = 800.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 400.0',
     'stack_spacing = 800.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 600.0'),
    ("RV-32", ENGINE, "compression ld floor 0.044 -> 0.040 db fy (12.4.3.1 / 13.4.3.1)",
     "0.044 * diameter * wall.fy)", "0.040 * diameter * wall.fy)"),
    ("RV-33", ENGINE, "wire fy check always passes (5.5 / 6.5)",
     "ok = wall.horizontal_fy <= WIRE_FY_G30_3 + 1.0e-9", "ok = True"),
    ("RV-34", ENGINE, "SFRS confirmation not a gate (16.3-16.11 / 17.3-17.11)",
     "        add(\n            wall.seismic_sfrs_confirmed,", "        add(\n            True,"),
    ("RV-35", ENGINE, "unreinforced-not-combined confirmation not a gate (4.5.3 / 5.5.3)",
     "        add(\n            wall.urm_not_combined_confirmed,", "        add(\n            True,"),
    ("RV-36", ENGINE, "toothed-joint confirmation not a gate (7.1.4, 10.1.3 / 8.1.4, 11.1.3)",
     '"pass" if wall.no_toothed_joints_confirmed else "blocked",', '"pass",'),
    ("RV-37", ENGINE, "lap-same-cell confirmation not a gate (12.5.2.2 / 13.5.2.2)",
     '"pass" if wall.lap_bars_same_cell_confirmed else "blocked",', '"pass",'),
    ("RV-38", ENGINE, "seismic horizontal continuity not a gate (16.4.5.4 / 17.4.5.4)",
     "                and wall.horizontal_continuity_confirmed\n            )\n            horizontal_detail",
     "            )\n            horizontal_detail"),
    ("RV-39", ENGINE, "unreinforced masonry allowed above the seismic limit (4.5.1, 16.2.1 / 5.5.1, 17.2.1)",
     '            not applies,\n            "Seismic limitation on unreinforced masonry",',
     '            True,\n            "Seismic limitation on unreinforced masonry",'),
    ("RV-40", ENGINE, "blank seismic input passes",
     "    if applies is None:\n        add(\n            False,", "    if applies is None:\n        add(\n            True,"),
    ("RV-41", ENGINE, "flashing ft = 0 loses to the free-standing 0.1 MPa branch (5.2.1(a) / 6.2.1(a))",
     "    if wall.flashing_at_section:\n        return 0.0\n    if wall.free_standing:\n        return 0.1",
     "    if wall.free_standing:\n        return 0.1\n    if wall.flashing_at_section:\n        return 0.0"),
    ("RV-42", ENGINE, "wire dcs: face shell / 2 -> full face shell (12.4.2.3 / 13.4.2.3)",
     "dcs = min(wall.face_shell_thickness / 2.0,", "dcs = min(wall.face_shell_thickness,"),
    ("RV-43", ENGINE, "conventional-construction limit not applied below the seismic threshold (16.5.2 / 17.5.2)",
     "        if wall.seismic_conventional_construction:\n            # 16.5.2 / 17.5.2 apply",
     "        if False:\n            # 16.5.2 / 17.5.2 apply"),
]

COMMANDS = (
    ("unittest", ["-B", "-m", "unittest", "discover", "-s", "tests"], {"IPW_SKIP_CROSSCHECK": "1"}),
    ("cross-check", ["-B", "-m", "unittest", "tests.test_cleanroom_crosscheck"], {}),
    ("verify_in_plane", ["-B", "verify_in_plane.py"], {}),
    ("verify_independent", ["-B", "verify_independent.py"], {}),
)


def _read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")  # universal newlines: patterns use "\n"


def run_mutant(mutant, python: str) -> tuple[str, str]:
    mid, filename, _desc, old, new = mutant
    source = _read(REPO / filename)
    count = source.count(old)
    if count != 1:
        return mid, f"PATTERN FOUND {count} TIMES"
    work = pathlib.Path(tempfile.mkdtemp(prefix="ipw_mutant_"))
    try:
        copy = work / "repo"
        shutil.copytree(REPO, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
        (copy / filename).write_text(source.replace(old, new), encoding="utf-8")
        for label, args, extra_env in COMMANDS:
            env = dict(os.environ, **extra_env)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run([python, *args], cwd=copy, env=env, capture_output=True, text=True, timeout=1200)
            if proc.returncode != 0:
                return mid, f"caught by {label}"
        return mid, "SURVIVED"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--only", default="", help="run only mutants whose id starts with this text (comma-separated list allowed)")
    args = parser.parse_args()
    has_streamlit = importlib.util.find_spec("streamlit") is not None
    prefixes = [p.strip() for p in args.only.split(",")]
    selected = [m for m in MUTANTS if any(m[0].startswith(p) for p in prefixes)]
    to_run = [m for m in selected if m[1] == ENGINE or has_streamlit]
    skipped = [m for m in selected if m not in to_run]
    ids = [m[0] for m in MUTANTS]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    results = {}
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(run_mutant, m, sys.executable) for m in to_run]
        for done, future in enumerate(as_completed(futures), start=1):
            mid, result = future.result()
            results[mid] = result
            print(f"[{done}/{len(to_run)}] {mid}: {result}", file=sys.stderr, flush=True)
    survivors = 0
    errors = 0
    print(f"{'id':8s} {'file':18s} {'result':26s} description")
    for mid, filename, desc, _old, _new in selected:
        result = results.get(mid, "SKIPPED (no Streamlit)")
        survivors += result == "SURVIVED"
        errors += result.startswith("PATTERN")
        print(f"{mid:8s} {filename:18s} {result:26s} {desc}")
    print(f"\n{len(to_run)} mutants run, {survivors} survived, {errors} pattern errors, {len(skipped)} skipped "
          f"(Streamlit {'found' if has_streamlit else 'missing: run with the pinned requirements installed'}).")
    if duplicates:
        print("Duplicate ids:", ", ".join(duplicates))
    return 1 if (survivors or errors or skipped or duplicates) else 0


if __name__ == "__main__":
    sys.exit(main())
