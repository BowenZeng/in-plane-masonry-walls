"""G10: result table, trace rows and status words (map G10: C3; PR #1 findings UI-4, UI M-4, UI M-7).

Hand values are worked from the clauses in each test (S304-14 PDF pages of S/std/S304-14, S304:24 PDF pages of
the current print with the June 2025 errata). None is a recorded engine output.

Common wall (the app's default sidebar wall): fully grouted 5000 x 5000 x 190 mm, 15 MPa units, Type S mortar,
5-15M at 100, 1300, 2500, 3700 and 4900 mm, fy = 400 MPa. Table 4: f'm = 7.5 MPa (S304-14), 9.0 MPa (S304:24).
Self-weight = 5 x 5 x 0.19 x (0.56 x 2100 + 0.44 x 2350) x 9.81 = 102.98 kN; case Pd with N_lat = 0:
Pd = 0.9 (150 + 102.98) = 227.682 kN. G11 (loads M-2): the direct-row dead-load basis has no default, so
the walls of the batch tests declare D_cnt = 150 kN.
"""
import csv
import io
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import batch_reporting as reports  # noqa: E402
import in_plane_engine as engine  # noqa: E402
import load_combinations as lc  # noqa: E402

PD = 0.9 * (150.0 + 102.980475)  # 227.682 kN


def bond_beam_wall(**values):
    """Default wall with one 15M bond-beam bar (Av = 200 mm2) at s = 400 mm, hooked at both ends and
    continuous (running bond: no straight ld needed, G5), vertical bars not developed at the base."""
    fields = dict(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0,
                  horizontal_reinforcement_type="Bond beam bars",
                  horizontal_reinforcement_area=200.0, horizontal_reinforcement_spacing=400.0,
                  horizontal_bar_size="15M", bond_beam_anchorage="standard_hook",
                  horizontal_continuity_confirmed=True, vertical_bars_developed_at_base=False)
    fields.update(values)
    return engine.WallInput(**fields)


def batch(wall, p=300.0, m=1000.0, v=400.0, lateral=0.0, case_id="C"):
    return lc.check_load_cases(wall, [lc.LoadCase(case_id, case_id, lc.Action(p, m, v), lateral_axial=lateral)])


def rows_by_edition(result_batch):
    return {row["Edition"]: row for row in reports.result_rows(result_batch)}


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)


def check(result, check_id):
    return next(c for c in result.checks if c.check_id == check_id)


# Case P 300 / M 1000 / V 400 kN on bond_beam_wall(), worked by hand:
# S304-14 (10.10.2.1, 10.10.2.3, PDF p80-81): dv = 0.8 lw = 4000 mm (5 bars read as distributed, register
#   I-8); Mf/(Vf dv) = 1000e6 / (400e3 x 4000) = 0.625; vm = 0.16 (2 - 0.625) sqrt(7.5) = 0.60249 MPa;
#   Vm = 0.6 (0.60249 x 190 x 4000 + 0.25 x 227 682) = 308.890 kN; Vs = 0.6 x 0.85 x 200 x 400 x 4000 / 400
#   = 408.000 kN; Vm + Vs = 716.890 kN > Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 = 499.523 kN: Vr,max
#   governs. Required Av = (400 000 - 308 890) x 400 / (0.6 x 0.85 x 400 x 4000) = 44.66 mm2.
#   Sliding (10.10.5.1, PDF p81), no bar developed: Vr = 0.6 x 1.0 x 227.682 = 136.609 kN; required
#   As = (400 000 / 0.6 - 227 682) / (0.85 x 400) = 1291.13 mm2.
# S304:24 (11.10.2.1-11.10.2.7, PDF p95-97): dv = 4000 mm (3.2); Vr,max = 0.25 x 0.6 x 9 x 190 x 4000 =
#   1026.000 kN. Av,min = 0.35 x 190 x 400 / 400 = 66.50 mm2 <= 200, so beta = 0.18, theta = 42 deg and
#   ze = 300 mm. Simplified: Vm = 0.6 x 0.18 x 3 x 190 x 4000 = 246.240 kN; dv cot 42 = 4000 x 1.110613 =
#   4442.45 mm < hw; Vs = 0.85 x 200 x 400 x 4442.45 / 400 = 755.217 kN; Vr = 1001.457 kN (< Vr,max).
#   General: eps_x = (max(1000e6, 400e3 x 4000) / 4000 + 400e3 + 0.5 x (-300e3)) / (2 x 200 000 x 600)
#   = 650 000 / 240e6 = 0.00270833 (bars at 2500, 3700, 4900 mm in the tension half);
#   beta = 0.40 / (1 + 1500 x 0.00270833) x 1300 / (1000 + 300) = 0.0790123; theta = 29 + 7000 x 0.00270833
#   = 47.958 deg; Vm = 0.6 x 0.0790123 x 3 x 190 x 4000 = 108.089 kN; dv cot theta = 4000 x 0.901722 =
#   3606.89 mm; Vs = 0.85 x 200 x 400 x 3606.89 / 400 = 613.171 kN; Vr = 721.260 kN, the lower route
#   ("Use lower of simplified and general"). Required Av = (400 000 - 108 089) x 400 / (0.85 x 400 x
#   3606.89) = 95.21 mm2. Without the bond beams: beta = 230 / (1000 + 1.4 x 4000) = 0.0348485 (simplified,
#   47.673 kN) and 0.0790123 x 1300 / (1000 + 1.4 x 4000) = 0.0155630 (general, ze = 1.4 zs, grout not
#   declared, register I-15): Vm = 0.6 x 0.0155630 x 3 x 190 x 4000 = 21.290 kN, the lower.
#   Sliding (11.10.5.1, no phi_m, register I-4): Vr = 227.682 kN; required As = (400 000 - 227 682) / 340
#   = 506.82 mm2.
EXPECTED = {
    "S304-14": {"Vr diagonal (kN)": 499.523, "Vr,max (kN)": 499.523, "Diagonal Vr governed by": "Vr,max",
                "vm (MPa)": 0.60249, "S304:24 simplified Vr (kN)": None, "S304:24 general Vr (kN)": None,
                "Av,min (mm2)": None, "Required horizontal Av (mm2)": 44.66,
                "Vr without horizontal steel (kN)": 308.890, "Vr sliding (kN)": 136.609,
                "As required across sliding plane (mm2)": 1291.13, "As,dev across sliding plane (mm2)": 0.0,
                "Computed Auc (mm2)": None},
    "S304:24": {"Vr diagonal (kN)": 721.260, "Vr,max (kN)": 1026.000, "Diagonal Vr governed by": "Vm + Vs (general route)",
                "vm (MPa)": None, "S304:24 simplified Vr (kN)": 1001.457, "S304:24 general Vr (kN)": 721.260,
                "Av,min (mm2)": 66.50, "Required horizontal Av (mm2)": 95.21,
                "Vr without horizontal steel (kN)": 21.290, "Vr sliding (kN)": 227.682,
                "As required across sliding plane (mm2)": 506.82, "As,dev across sliding plane (mm2)": 0.0,
                "Computed Auc (mm2)": None},
}


class ResultTableC3(unittest.TestCase):
    """Map C3 / PR #1 UI-4: values the engine computed but no table or export showed."""

    def test_result_rows_carry_vr_max_both_routes_and_the_sliding_steel(self):
        rows = rows_by_edition(batch(bond_beam_wall()))
        for edition, expected in EXPECTED.items():
            row = rows[edition]
            self.assertAlmostEqual(row["Pd (kN)"], PD, places=6)
            for column, value in expected.items():
                with self.subTest(edition=edition, column=column):
                    if value is None:
                        self.assertIsNone(row[column])
                    elif isinstance(value, str):
                        self.assertEqual(row[column], value)
                    else:
                        self.assertAlmostEqual(row[column], value, delta=0.006)

    def test_cases_csv_carries_the_same_values(self):
        # The cases CSV is built from result_rows: same hand values; a value that does not apply is blank.
        text = reports.exports(batch(bond_beam_wall()))["cases"].decode("utf-8")
        rows = {row["Edition"]: row for row in csv.DictReader(io.StringIO(text))}
        for edition, expected in EXPECTED.items():
            for column, value in expected.items():
                with self.subTest(edition=edition, column=column):
                    if value is None:
                        self.assertEqual(rows[edition][column], "")
                    elif isinstance(value, str):
                        self.assertEqual(rows[edition][column], value)
                    else:
                        self.assertAlmostEqual(float(rows[edition][column]), value, delta=0.006)

    def test_unreinforced_wall_between_courses_shows_the_computed_auc_and_no_dowel_area(self):
        # Hollow unreinforced 5000 x 5000 x 190 wall between courses, P 200 / M 300 / V 30 kN, N_lat 0.
        # Self-weight 5 x 5 x 0.19 x 0.56 x 2100 x 9.81 = 54.799 kN, Pd = 0.9 (150 + 54.799) = 184.319 kN.
        # S304-14: tf = 36.2 mm (declared), Ae = 2 x 36.2 x 5000 = 362 000 mm2, S = 72.4 x 5000^2 / 6 =
        #   301.667e6 mm3; 7.2.4 (PDF p50): (0.6 x 0.40 + 200 000 / 362 000) x 301.667e6 = 239.07 kN-m < 300:
        #   cracked; e = 300 / 200 = 1.5 m, Auc = 3 (2500 - 1500) x 72.4 = 217 200 mm2.
        # S304:24: 3.1 minimum face shell not declared, reference 30 mm: Ae = 300 000 mm2, S = 60 x 5000^2 / 6
        #   = 250e6 mm3; 8.2.4 (PDF p57): (0.24 + 200 000 / 300 000) x 250e6 = 226.67 kN-m < 300: cracked;
        #   Auc = 3 x 1000 x 60 = 180 000 mm2.
        # Dowels count only at the support joint (7.10.5.1 / 8.10.5, B3): no required dowel area between courses.
        wall = engine.WallInput(wall_type="Unreinforced masonry", bar_count=0, face_shell_thickness=36.2,
                                sliding_plane="Between masonry courses", unfactored_dead_load_above=150.0)
        rows = rows_by_edition(batch(wall, p=200.0, m=300.0, v=30.0))
        for edition, auc in (("S304-14", 217_200.0), ("S304:24", 180_000.0)):
            row = rows[edition]
            self.assertAlmostEqual(row["Pd (kN)"], 0.9 * (150.0 + 54.79866), places=6)
            self.assertAlmostEqual(row["Computed Auc (mm2)"], auc, delta=0.5)
            self.assertIsNone(row["As required across sliding plane (mm2)"])
            self.assertEqual(row["As,dev across sliding plane (mm2)"], 0.0)
            self.assertIsNone(row["Required horizontal Av (mm2)"])
            self.assertEqual(row["Diagonal Vr governed by"], "Vm + Vs")
        result = rows["S304-14"]
        # 7.10.5.1 (PDF p57): Vr = 0.16 x 0.6 x sqrt(10) x 217 200 + 0.6 x 184 319 = 65.937 + 110.591 = 176.53 kN.
        self.assertAlmostEqual(result["Vr sliding (kN)"], 176.53, delta=0.006)


class TraceRowsUI4(unittest.TestCase):
    """PR #1 UI-4: the trace (and so the trace CSV) carries the same values, and the result says when
    Vr,max governs."""

    def setUp(self):
        self.wall = bond_beam_wall(factored_axial=300.0, factored_moment=1000.0, factored_shear=400.0,
                                   dead_load_compression=PD, pd_basis="test case Pd")

    def test_s304_14_trace_and_detail_name_the_cap(self):
        result = engine.calculate_wall(self.wall)
        self.assertEqual(trace(result, "Vr").equation, "min(Vm + Vs, Vr,max): Vr,max governs")
        row = trace(result, "Vr,max")
        self.assertEqual((row.value, row.unit, row.clause), ("499.523", "kN", "10.10.2.1; 10.10.2.2"))
        self.assertEqual(row.equation, "0.4 phi_m sqrt(f'm) bw dv gamma_g")
        row = trace(result, "Av required")
        self.assertEqual((row.value, row.clause), ("44.66", "10.10.2.1"))
        self.assertIn("(Vf - Vm) s / (0.6 phi_s fy dv)", row.equation)
        self.assertEqual(trace(result, "As,dev across sliding plane").value, "0.0")
        row = trace(result, "As required across sliding plane")
        self.assertEqual((row.value, row.clause), ("1291.13", "10.10.5.1"))
        self.assertIn("phi_m mu (Pd + phi_s As,dev fy) = Vf", row.equation)
        # G10 review: the table / cases CSV columns are the trace names with their unit (one name each).
        member = reports.result_rows(batch(self.wall, p=300.0, m=1000.0, v=400.0))[0]
        for variable in ("As required across sliding plane", "As,dev across sliding plane"):
            entry = trace(result, variable)
            self.assertEqual(entry.unit, "mm2")
            self.assertIn(f"{variable} ({entry.unit})", member)
        self.assertFalse(any(t.variable in ("Vr (simplified)", "Vr (general)", "Av,min") for t in result.trace))
        self.assertIn("Vr,max governs: Vm + Vs = 716.89 kN > Vr,max = 499.52 kN (10.10.2.1; 10.10.2.2).",
                      check(result, "ip.diagonal_shear").detail)

    def test_s304_24_trace_reports_both_routes_and_av_min(self):
        result = engine.calculate_wall(self.wall.__class__(**{**self.wall.__dict__, "edition": "S304:24"}))
        self.assertEqual(trace(result, "Vr").equation, "min(Vm + Vs, Vr,max): Vm + Vs (general route) governs")
        self.assertEqual((trace(result, "Vr,max").value, trace(result, "Vr,max").clause), ("1026.000", "11.10.2.1"))
        simplified, general = trace(result, "Vr (simplified)"), trace(result, "Vr (general)")
        self.assertEqual((simplified.value, simplified.clause), ("1001.457", "11.10.2.5"))
        self.assertTrue(simplified.equation.endswith("; not selected"))
        self.assertEqual((general.value, general.clause), ("721.260", "11.10.2.6"))
        self.assertTrue(general.equation.endswith("; selected"))
        self.assertEqual((trace(result, "Av,min").value, trace(result, "Av,min").clause), ("66.50", "11.10.2.7"))
        self.assertEqual((trace(result, "Av required").value, trace(result, "Av required").clause), ("95.21", "11.10.2.3"))
        self.assertEqual(trace(result, "As required across sliding plane").value, "506.82")
        self.assertIn("no phi_m, register I-4", trace(result, "As required across sliding plane").equation)
        self.assertNotIn("Vr,max governs", check(result, "ip.diagonal_shear").detail)

    def test_vm_plus_vs_governs_without_horizontal_steel(self):
        # Default wall, no horizontal steel, P 300 / M 1000 / V 200 kN, Pd 227.682 kN. S304-14 10.10.2.3:
        # Mf/(Vf dv) = 1000e6 / (200e3 x 4000) = 1.25 -> 1.0; vm = 0.16 x sqrt(7.5) = 0.43818 MPa;
        # Vm = 0.6 (0.43818 x 190 x 4000 + 0.25 x 227 682) = 233.962 kN < Vr,max 499.523 kN: Vm + Vs governs.
        # Required Av = (200 000 - 233 962) ... < 0, so 0 mm2 (no horizontal steel needed).
        result = engine.calculate_wall(engine.WallInput(least_clear_cell_dimension=100.0, factored_axial=300.0,
                                                        dead_load_compression=PD, pd_basis="test case Pd"))
        self.assertAlmostEqual(result.shear.resistance, 233.962, places=3)
        self.assertEqual(engine.shear_governing_term(result.shear), "Vm + Vs")
        self.assertEqual(trace(result, "Vr").equation, "min(Vm + Vs, Vr,max): Vm + Vs governs")
        self.assertEqual(trace(result, "Av required").value, "0.00")
        self.assertNotIn("Vr,max governs", check(result, "ip.diagonal_shear").detail)

    def test_vr_not_evaluated_without_pd(self):
        result = engine.calculate_wall(engine.WallInput(least_clear_cell_dimension=100.0, factored_axial=300.0))
        self.assertIsNone(engine.shear_governing_term(result.shear))
        self.assertEqual(trace(result, "Vr").equation, "min(Vm + Vs, Vr,max)")
        self.assertEqual(trace(result, "Av required").value, "-")
        self.assertIn("not evaluated", trace(result, "Av required").equation)

    def test_unreinforced_wall_has_no_dowel_area_between_courses(self):
        wall = engine.WallInput(wall_type="Unreinforced masonry", bar_count=0, face_shell_thickness=36.2,
                                sliding_plane="Between masonry courses", factored_moment=300.0, factored_shear=30.0,
                                dead_load_compression=184.319, pd_basis="test case Pd")
        result = engine.calculate_wall(wall)
        self.assertIsNone(result.sliding.required_dowel_area)
        row = trace(result, "As required across sliding plane")
        self.assertEqual((row.value, row.clause), ("-", "7.10.5.1"))
        self.assertIn("not applicable", row.equation)
        self.assertFalse(any(t.variable == "Av required" for t in result.trace))
        # At the support joint the dowel area is still required: (30 000 / 0.6 - 184 319) / 340 < 0 -> 0.
        base = engine.calculate_wall(engine.WallInput(**{**wall.__dict__, "sliding_plane": "Base/support joint"}))
        self.assertEqual(base.sliding.required_dowel_area, 0.0)


class CasePdAbovePfM4(unittest.TestCase):
    """PR #1 UI M-4 (with ND-2): Pd is the 0.9 D part of the compression on the section (S304-14 7.10.2.1 /
    10.10.2.1, PDF p56 / p80; S304:24 3.2). A case carries at least 0.9 D and its tensile loads lower Pd and Pf
    alike, so Pd > Pf means inconsistent inputs: INCOMPLETE, not information."""

    def test_engine_item_is_incomplete_when_pd_exceeds_pf(self):
        # Pf = 200 < Pd = 227.682 kN.
        for edition, clause in (("S304-14", "10.10"), ("S304:24", "11.10")):
            result = engine.calculate_wall(engine.WallInput(edition=edition, least_clear_cell_dimension=100.0,
                                                            dead_load_compression=PD, pd_basis="test case Pd"))
            item = check(result, "ip.case_pd_above_pf")
            self.assertEqual(reports.check_status(item), "INCOMPLETE")
            self.assertEqual((item.kind, item.demand, item.limit, item.comparison), ("numeric", PD, 200.0, "<="))
            self.assertEqual(item.clause, clause)
            self.assertIn("Pd = 227.68 kN exceeds Pf = 200.00 kN", item.detail)
            self.assertEqual(check(result, "ip.factored_dead_load_compression").clause, clause)

    def test_no_item_when_pf_carries_pd(self):
        # Pf 0.0009 kN below Pd (inside the 0.001 kN tolerance), equal to Pd, or above it: no item.
        for pf in (PD - 0.0009, PD, 300.0):
            result = engine.calculate_wall(engine.WallInput(least_clear_cell_dimension=100.0, factored_axial=pf,
                                                            dead_load_compression=PD, pd_basis="test case Pd"))
            self.assertFalse(any(c.check_id == "ip.case_pd_above_pf" for c in result.checks), pf)
        just_above = engine.calculate_wall(engine.WallInput(least_clear_cell_dimension=100.0, factored_axial=PD - 0.002,
                                                            dead_load_compression=PD, pd_basis="test case Pd"))
        self.assertEqual(reports.check_status(check(just_above, "ip.case_pd_above_pf")), "INCOMPLETE")

    def test_direct_row_below_its_dead_load_is_a_blocked_code_limit(self):
        # Direct row P 200 kN, N_lat 0, D_cnt from the wall: Pd = 227.682 kN > Pf. The item is a numeric code
        # limit outside the resistance checks: the row is OUTSTANDING and no green message is possible.
        low = batch(engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0),
                    p=200.0, m=1000.0, v=200.0)
        for member in low.results:
            self.assertEqual(member.additional_status, "OUTSTANDING")
        limits = {(row["Edition"], row["Check"]): row["Status"] for row in reports.blocked_code_limits(low)}
        self.assertEqual(limits[("S304-14", "Case Pd above Pf")], "INCOMPLETE")
        self.assertEqual(limits[("S304:24", "Case Pd above Pf")], "INCOMPLETE")
        ok = batch(engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0),
                   p=300.0, m=1000.0, v=200.0)
        self.assertFalse(any(row["Check"] == "Case Pd above Pf" for row in reports.blocked_code_limits(ok)))

    def test_unreinforced_wall_cites_clause_7_or_8(self):
        # Hollow unreinforced wall, Pf 100 < Pd 184.319 kN.
        for edition, clause in (("S304-14", "7.10"), ("S304:24", "8.10")):
            result = engine.calculate_wall(engine.WallInput(edition=edition, wall_type="Unreinforced masonry",
                                                            bar_count=0, factored_axial=100.0, factored_moment=10.0,
                                                            factored_shear=10.0, dead_load_compression=184.319,
                                                            pd_basis="test case Pd"))
            self.assertEqual(check(result, "ip.case_pd_above_pf").clause, clause)
            self.assertEqual(check(result, "ip.factored_dead_load_compression").clause, clause)


class StatusWordsM7(unittest.TestCase):
    """PR #1 UI M-7: the checks table and the case row use the same words; an unreinforced wall's scope item
    cites Clause 7 / 8."""

    def test_failed_resistance_check_reads_fail(self):
        # Bond-beam case above: S304-14 sliding 136.609 kN < Vf = 400 kN: FAIL in the row and the checks table.
        member = next(m for m in batch(bond_beam_wall()).results if m.edition == "S304-14")
        self.assertEqual(next(c.status for c in member.resistance_checks if c.check == "Sliding"), "FAIL")
        sliding = check(member.result, "ip.sliding_shear")
        self.assertEqual(sliding.level, "blocked")
        self.assertEqual(reports.check_status(sliding), "FAIL")
        row = next(r for r in reports.check_rows(batch(bond_beam_wall()))
                   if r["Edition"] == "S304-14" and r["Check"] == "Sliding shear")
        self.assertEqual(row["Status"], "FAIL")
        # A code limit outside the resistance checks that is not met, and a review item, stay BLOCKED.
        self.assertEqual(reports.check_status(engine.Check("blocked", "Limit", "not met", "10.15")), "BLOCKED")
        self.assertEqual(reports.check_status(check(member.result, "ip.a371_clearance_and_placement")), "BLOCKED")
        self.assertEqual(check(member.result, "ip.a371_clearance_and_placement").kind, "review")

    def test_stack_joint_without_its_demand_is_incomplete(self):
        result = engine.calculate_wall(engine.WallInput(least_clear_cell_dimension=100.0, bond_pattern="Stack pattern",
                                                        factored_axial=300.0, dead_load_compression=PD,
                                                        pd_basis="test case Pd"))
        item = check(result, "ip.stack_pattern_vertical_joint_shear")
        self.assertEqual((item.level, item.unresolved), ("blocked", "incomplete"))
        self.assertEqual(reports.check_status(item), "INCOMPLETE")

    def test_deep_section_moment_is_unsupported_in_the_row(self):
        # Squat 5000 x 3000 x 140 wall, 30 MPa units, Pf = -272 kN, Mf = 0.5 kN-m: the reduced-arm moment is
        # negative, so 10.2.8 (register I-10) has no Mr (tests/test_audit_regressions.py F-058). N_lat = -450 kN:
        # Pd = 0.9 (150 + 45.528) - 450 = -274.03 kN <= Pf (no Pd item); sliding C = max(0, -274.03 + 0.85 x
        # 1000 x 400 / 1000) = 65.97 kN, Vr = 0.6 x 65.97 = 39.58 kN >= Vf = 10 kN.
        wall = engine.WallInput(length=5000.0, height=3000.0, thickness=140.0, nominal_unit_strength=30.0,
                                least_clear_cell_dimension=88.0)
        member = next(m for m in batch(wall, p=-272.0, m=0.5, v=10.0, lateral=-450.0).results if m.edition == "S304-14")
        self.assertEqual(member.result.moment_resistance_reason, "deep_section_model_outside_range")
        self.assertEqual(next(c.status for c in member.resistance_checks if c.check == "P-M"), "UNSUPPORTED")
        self.assertEqual(member.resistance_status, "UNSUPPORTED")
        self.assertEqual(reports.check_status(check(member.result, "ip.axial_load_plus_in_plane_moment")), "UNSUPPORTED")
        row = rows_by_edition(batch(wall, p=-272.0, m=0.5, v=10.0, lateral=-450.0))["S304-14"]
        self.assertEqual((row["P-M status"], row["IP resistance"]), ("UNSUPPORTED", "UNSUPPORTED"))

    def test_scope_item_cites_the_clauses_of_the_wall_type(self):
        # S304-14 7.14 / 7.9 (PDF p42 / p36 printed, TOC) and S304:24 8.14 / 8.9 for unreinforced walls;
        # 10.13 / 10.9 and 11.13 / 11.9 for reinforced walls.
        for edition, urm, reinforced in (("S304-14", "bearing 7.14, columns 7.9", "bearing 10.13, corner-bar columns 10.9"),
                                         ("S304:24", "bearing 8.14, columns 8.9", "bearing 11.13, corner-bar columns 11.9")):
            plain = engine.calculate_wall(engine.WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0,
                                                           factored_axial=200.0, factored_moment=10.0, factored_shear=10.0,
                                                           dead_load_compression=184.319, pd_basis="test case Pd"))
            self.assertIn(urm, check(plain, "ip.solid_rectangular_wall_scope").detail)
            self.assertNotIn("10.13", check(plain, "ip.solid_rectangular_wall_scope").detail)
            grouted = engine.calculate_wall(engine.WallInput(edition=edition, least_clear_cell_dimension=100.0,
                                                             factored_axial=300.0, dead_load_compression=PD,
                                                             pd_basis="test case Pd"))
            self.assertIn(reinforced, check(grouted, "ip.solid_rectangular_wall_scope").detail)


if __name__ == "__main__":
    unittest.main()
