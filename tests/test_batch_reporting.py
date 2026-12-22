"""G13 (PR #1 findings T-2 and UI M-6): every batch_reporting export column is pinned to its source.

T-2: 14 of 23 deliberate errors in batch_reporting.py survived PR #1's tests (checks-CSV Status always PASS,
per-check status columns always PASS, governing utilization capped at 1, unranked case IDs hidden, Vr showing
the uncapped Vm + Vs, Mr(Pf) of the other partial-grout method, Pr,max / Tr,max swapped, the stack-joint Vr
showing the diagonal Vr, the combined screen showing P-M only, Case Pd showing D_cnt, N_lat showing the
coupling-beam axial load, P-M curve labels swapped). The verifier added two: the checks CSV keeping only the
first member's engine checks, and the code-limit filter dropping a failed minimum-steel limit. M-6 adds the
governing table with an INVALID case.

The batch below has a PASS, a FAIL, an INCOMPLETE and an INVALID case, a case with a linked OOP result and a
coupling-beam axial load, and a case with a composed (generated) Pd. Each exported value is compared with the
engine result or the case field it must come from (the mapping is written out here, not taken from
batch_reporting), and the values the tests rely on are worked by hand below.

Wall: the app's default fully grouted 5000 x 5000 x 190 mm wall, 15 MPa units, Type S mortar, 5-15M at 100,
1300, 2500, 3700, 4900 mm, fy 400 MPa, with one 15M bond-beam bar at s = 400 mm, hooked and continuous. Table 4:
f'm = 7.5 MPa (S304-14 PDF p131), 9.0 MPa (S304:24 PDF p149). Self-weight 5 x 5 x 0.19 x (0.56 x 2100 + 0.44 x
2350) x 9.81 / 1000 = 102.980 kN; with D_cnt = 150 kN the direct-row Pd with N_lat = 0 is 0.9 (150 + 102.980)
= 227.682 kN (load_combinations.case_pd, register I-1).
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

PD_DEFAULT = 0.9 * (150.0 + 102.980475)  # 227.682 kN


def wall(**values):
    fields = dict(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0,
                  horizontal_reinforcement_type="Bond beam bars", horizontal_reinforcement_area=200.0,
                  horizontal_reinforcement_spacing=400.0, horizontal_bar_size="15M",
                  bond_beam_anchorage="standard_hook", horizontal_continuity_confirmed=True)
    fields.update(values)
    return engine.WallInput(**fields)


# GEN: a generated-style case whose Pd is composed in the case layer:
# Pd = 0.9 x 252.98 + min(0, -30 - 0) + 0 + 0 = 227.682 - 30 = 197.682 kN.
GEN_PD = lc.case_pd(252.98, -30.0)


def mixed_batch():
    base = wall()
    cases = [
        lc.LoadCase("PASS", "passes", lc.Action(300.0, 300.0, 100.0), lateral_axial=0.0),
        lc.LoadCase("FAIL", "P-M fails", lc.Action(300.0, 3000.0, 100.0), lateral_axial=0.0),
        lc.LoadCase("INC", "N_lat blank", lc.Action(300.0, 300.0, 100.0)),
        lc.LoadCase("BAD", "refused row", lc.Action(300.0, 300.0, 100.0), lateral_axial=0.0,
                    error="test: refused row"),
        lc.LoadCase("OOP", "linked OOP, coupling beam", lc.Action(400.0, -300.0, -100.0), lateral_axial=40.0,
                    coupling_axial=25.0, dead_load_for_pd=260.0),
        lc.LoadCase("GEN", "composed Pd", lc.Action(250.0, 200.0, 80.0), dead_load_for_pd=252.98,
                    lateral_axial=-30.0, pd_case=GEN_PD.value, pd_basis=GEN_PD.basis),
    ]
    supplement = lc.review_supplement(base, cases[4], lc.CaseSupplement(
        oop={"S304-14": lc.LinkedOOP(0.3, True, "OOP calc 1")}))
    return lc.check_load_cases(base, cases, {"OOP": supplement})


def member(batch, case_id, edition):
    return next(m for m in batch.results if m.case.case_id == case_id and m.edition == edition)


def row(rows, case_id, edition):
    return next(r for r in rows if r["Case ID"] == case_id and r["Edition"] == edition)


def same(test, got, want, label):
    if want is None or got is None:
        test.assertIs(got, want, label)
    elif isinstance(want, float):
        test.assertTrue(math.isclose(got, want, rel_tol=1e-12, abs_tol=1e-12), f"{label}: {got!r} != {want!r}")
    else:
        test.assertEqual(got, want, label)


# Source of each result_rows column (case field, engine result field or resistance check).
CASE_COLUMNS = {
    "Case ID": lambda m: m.case.case_id, "Case": lambda m: m.case.name, "Edition": lambda m: m.edition,
    "Section": lambda m: m.case.section, "Load basis": lambda m: m.case.load_basis, "Source": lambda m: m.case.source,
    "Direction": lambda m: m.case.direction, "Self-weight treatment": lambda m: m.case.self_weight_treatment,
    "D_cnt (kN)": lambda m: m.case.dead_load_for_pd, "N_lat (kN)": lambda m: m.case.lateral_axial,
    "Coupling axial (kN)": lambda m: m.case.coupling_axial, "N_up (kN)": lambda m: m.case.other_uplift,
    "Case Pd (kN)": lambda m: m.case.pd_case, "Input fingerprint": lambda m: m.fingerprint,
    "Supplement review": lambda m: m.supplement_status, "IP resistance": lambda m: m.resistance_status,
    "Additional checks": lambda m: m.additional_status, "Issues": lambda m: "; ".join(m.issues),
    "P (kN)": lambda m: None if m.case.error else m.case.actions.p,
    "Signed M (kN-m)": lambda m: None if m.case.error else m.case.actions.m,
    "Signed V (kN)": lambda m: None if m.case.error else m.case.actions.v,
}
RESULT_COLUMNS = {
    "Pd (kN)": lambda r: r.pd, "Pd used (kN)": lambda r: r.pd_used,
    "Calculated self-weight (kN)": lambda r: r.self_weight,
    "Pr,max (kN)": lambda r: r.axial_cap, "Tr,max (kN)": lambda r: r.tension_cap,
    "Mr(Pf) (kN-m)": lambda r: r.moment_resistance,
    "Vr diagonal (kN)": lambda r: r.shear.resistance, "Vr,max (kN)": lambda r: r.shear.maximum_resistance,
    "vm (MPa)": lambda r: r.shear.masonry_shear_strength,
    "S304:24 simplified Vr (kN)": lambda r: r.shear.simplified_resistance,
    "S304:24 general Vr (kN)": lambda r: r.shear.general_resistance,
    "Av,min (mm2)": lambda r: r.shear.minimum_horizontal_area_2024,
    "Required horizontal Av (mm2)": lambda r: r.shear.required_horizontal_area,
    "Vr without horizontal steel (kN)": lambda r: r.shear.resistance_without_horizontal_steel,
    "Vr sliding (kN)": lambda r: r.sliding.resistance,
    "As required across sliding plane (mm2)": lambda r: r.sliding.required_dowel_area,
    "As,dev across sliding plane (mm2)": lambda r: r.sliding.developed_vertical_area,
    "Computed Auc (mm2)": lambda r: r.sliding.computed_uncracked_area,
    "Vr stack joint (kN)": lambda r: r.shear.stack_vertical_resistance,
    "Flexural method at Pf": lambda r: r.curve_method,
    "Combined IP/OOP interaction screen": lambda r: r.stability.combined_utilization,
}
CHECK_NAMES = ("Axial compression", "Axial tension", "P-M", "Diagonal shear", "Sliding", "Stack-joint shear")


class ResultRowsT2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = mixed_batch()
        cls.rows = reports.result_rows(cls.batch)

    def test_one_row_per_case_and_edition(self):
        self.assertEqual([(r["Case ID"], r["Edition"]) for r in self.rows],
                         [(m.case.case_id, m.edition) for m in self.batch.results])
        self.assertEqual(len(self.rows), 12)

    def test_statuses_cover_pass_fail_incomplete_and_invalid(self):
        self.assertEqual({r["IP resistance"] for r in self.rows}, {"PASS", "FAIL", "INCOMPLETE", "INVALID"})

    def test_every_column_comes_from_its_source(self):
        for m in self.batch.results:
            r = row(self.rows, m.case.case_id, m.edition)
            for column, source in CASE_COLUMNS.items():
                with self.subTest(case=m.case.case_id, edition=m.edition, column=column):
                    same(self, r[column], source(m), column)
            for column, source in RESULT_COLUMNS.items():
                with self.subTest(case=m.case.case_id, edition=m.edition, column=column):
                    same(self, r[column], None if m.result is None else source(m.result), column)
            for name in CHECK_NAMES:
                check = next((c for c in m.resistance_checks if c.check == name), None)
                with self.subTest(case=m.case.case_id, edition=m.edition, column=name):
                    same(self, r[f"{name} utilization"], check.utilization if check else None, name)
                    self.assertEqual(r[f"{name} status"], check.status if check else "Not evaluated")

    def test_hand_values_of_the_pass_case(self):
        r14, r24 = row(self.rows, "PASS", "S304-14"), row(self.rows, "PASS", "S304:24")
        # Pd: 0.9 (150 + 102.980) = 227.682 kN; Pf 300 kN carries it, so Pd used = 227.682 kN.
        for r in (r14, r24):
            self.assertAlmostEqual(r["Pd (kN)"], PD_DEFAULT, places=3)
            self.assertAlmostEqual(r["Pd used (kN)"], PD_DEFAULT, places=3)
            self.assertIsNone(r["Case Pd (kN)"])  # a direct row has no composed Pd (BR-18: not D_cnt)
            self.assertIsNone(r["Vr stack joint (kN)"])  # running bond (BR-22: not the diagonal Vr)
            self.assertIsNone(r["Combined IP/OOP interaction screen"])  # no linked OOP (BR-20: not P-M alone)
        # Pr,max (10.4.1 / 11.4.1) = 0.80 x 0.85 x 0.6 x f'm x Ae: S304-14 0.408 x 7.5 x 950 000 = 2907.0 kN;
        # S304:24 0.408 x 9.0 x 950 000 = 3488.4 kN. Tr,max = 0.85 x 5 x 200 x 400 = 340.0 kN (BR-08 / BR-09).
        self.assertAlmostEqual(r14["Pr,max (kN)"], 2907.0, places=3)
        self.assertAlmostEqual(r24["Pr,max (kN)"], 3488.4, places=3)
        self.assertAlmostEqual(r14["Tr,max (kN)"], 340.0, places=3)
        # S304-14 diagonal shear (10.10.2.1 / 10.10.2.3, PDF p80-81): dv = 4000 mm, Mf/(Vf dv) = 300e6 /
        # (100e3 x 4000) = 0.75, vm = 0.16 (2 - 0.75) sqrt(7.5) = 0.54772 MPa, Vm = 0.6 (0.54772 x 190 x 4000 +
        # 0.25 x 227 682) = 283.912 kN, Vs = 0.6 x 0.85 x 200 x 400 x 4000 / 400 = 408.0 kN, Vm + Vs = 691.912
        # kN > Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 = 499.523 kN: the column shows the capped Vr (BR-06).
        self.assertAlmostEqual(r14["Vr diagonal (kN)"], 499.523, places=3)
        self.assertAlmostEqual(r14["Vr,max (kN)"], 499.523, places=3)
        self.assertEqual(r14["Diagonal Vr governed by"], "Vr,max")
        self.assertAlmostEqual(r14["vm (MPa)"], 0.16 * 1.25 * math.sqrt(7.5), places=9)
        # Sliding (10.10.5.1 / 11.10.5.1): C = 227.682 + 0.85 x 1000 x 400 / 1000 = 567.682 kN;
        # S304-14 0.6 x 1.0 x 567.682 = 340.609 kN; S304:24 1.0 x 567.682 kN (no phi_m, register I-4).
        self.assertAlmostEqual(r14["Vr sliding (kN)"], 340.609, places=3)
        self.assertAlmostEqual(r24["Vr sliding (kN)"], 567.682, places=3)

    def test_case_pd_coupling_and_lateral_columns(self):
        gen = row(self.rows, "GEN", "S304-14")
        # GEN: composed Pd 197.682 kN (above): exported as Case Pd, and it is the Pd of the checks.
        self.assertAlmostEqual(gen["Case Pd (kN)"], 197.682, places=3)
        self.assertAlmostEqual(gen["Pd (kN)"], 197.682, places=3)
        self.assertAlmostEqual(gen["D_cnt (kN)"], 252.98, places=3)
        oop = row(self.rows, "OOP", "S304-14")
        # OOP: N_lat 40 kN with N_cb 25 kN (BR-23: the columns are not interchangeable); Pd = 0.9 x 260 +
        # min(0, 40 - 25) + 25 = 259.0 kN (case_pd, register I-1).
        self.assertEqual((oop["N_lat (kN)"], oop["Coupling axial (kN)"]), (40.0, 25.0))
        self.assertAlmostEqual(oop["Pd (kN)"], 259.0, places=9)

    def test_combined_screen_adds_the_linked_oop_utilization(self):
        r = row(self.rows, "OOP", "S304-14")
        result = member(self.batch, "OOP", "S304-14").result
        # S304-14 linked OOP 0.3: screen = |Mf| / Mr(Pf) + 0.3 = 300 / Mr(400) + 0.3 (BR-20).
        self.assertAlmostEqual(r["Combined IP/OOP interaction screen"], 300.0 / result.moment_resistance + 0.3,
                               places=12)
        self.assertNotAlmostEqual(r["Combined IP/OOP interaction screen"], r["P-M utilization"], places=3)
        self.assertIsNone(row(self.rows, "OOP", "S304:24")["Combined IP/OOP interaction screen"])

    def test_failed_and_incomplete_statuses_reach_their_columns(self):
        fail = row(self.rows, "FAIL", "S304-14")
        self.assertEqual(fail["P-M status"], "FAIL")  # BR-11
        self.assertGreater(fail["P-M utilization"], 1.0)
        inc = row(self.rows, "INC", "S304-14")
        self.assertEqual((inc["Diagonal shear status"], inc["Sliding status"]), ("INCOMPLETE", "INCOMPLETE"))
        bad = row(self.rows, "BAD", "S304:24")
        self.assertEqual((bad["IP resistance"], bad["P-M status"]), ("INVALID", "Not evaluated"))
        self.assertIsNone(bad["P (kN)"])

    def test_cases_csv_has_the_same_rows(self):
        parsed = list(csv.DictReader(io.StringIO(reports.exports(self.batch)["cases"].decode("utf-8"))))
        self.assertEqual(len(parsed), 12)
        self.assertEqual([(r["Case ID"], r["Edition"], r["IP resistance"], r["P-M status"]) for r in parsed],
                         [(r["Case ID"], r["Edition"], r["IP resistance"], r["P-M status"]) for r in self.rows])


class GoverningRowsT2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = mixed_batch()
        cls.rows = reports.governing_rows(cls.batch)

    def find(self, edition, check):
        return next(r for r in self.rows if r["Edition"] == edition and r["Check"] == check)

    def test_utilization_above_one_is_reported_as_is(self):
        # P-M: FAIL case |Mf| 3000 kN-m against Mr(300) (BR-16: no cap at 1.0).
        for edition in lc.EDITIONS:
            pm = self.find(edition, "P-M")
            fail = member(self.batch, "FAIL", edition)
            self.assertEqual(pm["Governing case IDs"], "FAIL")
            self.assertAlmostEqual(pm["Utilization"], 3000.0 / fail.result.moment_resistance, places=12)
            self.assertGreater(pm["Utilization"], 2.0)

    def test_invalid_and_incomplete_cases_are_listed_as_unranked(self):
        # M-6 / BR-15: the INVALID case is unranked for every check; the INCOMPLETE case (no Pd) for the
        # Pd-dependent ones: S304-14 diagonal shear (0.25 Pd in Vm) and sliding in both editions (C = Pd + ...).
        for edition in lc.EDITIONS:
            for check in ("Axial compression", "P-M"):
                self.assertEqual(self.find(edition, check)["Unranked / incomplete case IDs"], "BAD")
            self.assertEqual(self.find(edition, "Sliding")["Unranked / incomplete case IDs"], "BAD, INC")
        self.assertEqual(self.find("S304-14", "Diagonal shear")["Unranked / incomplete case IDs"], "BAD, INC")
        self.assertEqual(self.find("S304:24", "Diagonal shear")["Unranked / incomplete case IDs"], "BAD")


class ChecksCsvT2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.batch = mixed_batch()
        cls.rows = reports.check_rows(cls.batch)

    def test_every_member_contributes_its_engine_checks_with_their_status(self):
        # Verifier: not only the first member; BR-21: Status is the engine check's status, not PASS.
        for m in self.batch.results:
            engine_rows = [r for r in self.rows if r["Case ID"] == m.case.case_id and r["Edition"] == m.edition
                           and r["Category"] not in ("Batch resistance", "Input / review")]
            expected = [] if m.result is None else [(c.title, reports.check_status(c), c.clause) for c in m.result.checks]
            with self.subTest(case=m.case.case_id, edition=m.edition):
                self.assertEqual([(r["Check"], r["Status"], r["Clause"]) for r in engine_rows], expected)
        statuses = {r["Status"] for r in self.rows}
        self.assertTrue({"PASS", "FAIL", "INCOMPLETE", "INVALID", "BLOCKED"} <= statuses, statuses)

    def test_batch_resistance_rows_and_issues(self):
        fail_pm = next(r for r in self.rows if r["Case ID"] == "FAIL" and r["Category"] == "Batch resistance"
                       and r["Check"] == "P-M" and r["Edition"] == "S304:24")
        self.assertEqual(fail_pm["Status"], "FAIL")
        bad = [r for r in self.rows if r["Case ID"] == "BAD"]
        self.assertEqual([(r["Category"], r["Status"], r["Result"]) for r in bad],
                         [("Input / review", "INVALID", "test: refused row")] * 2)

    def test_checks_csv_carries_the_statuses(self):
        parsed = list(csv.DictReader(io.StringIO(reports.exports(self.batch)["checks"].decode("utf-8"))))
        self.assertEqual([r["Status"] for r in parsed], [r["Status"] for r in self.rows])


class CurveRowsT2(unittest.TestCase):
    def test_partial_grout_curve_labels_match_their_points(self):
        # BR-19 / BR-07: a partially grouted wall (Discrete selected) exports the discrete curve under the label
        # "Discrete" and the smeared one under "Smeared"; Mr(Pf) is the discrete value, not the alternate.
        base = wall(wall_type="Partially grouted reinforced masonry", horizontal_reinforcement_type="None",
                    horizontal_reinforcement_area=0.0, bond_beam_anchorage=None, face_shell_thickness=36.2,
                    minimum_face_shell_thickness=36.2)
        batch = lc.check_load_cases(base, [lc.LoadCase("C", "C", lc.Action(200.0, 500.0, 50.0), lateral_axial=0.0)])
        rows = reports.curve_rows(batch)
        for m in batch.results:
            result = m.result
            self.assertEqual((result.curve_method, result.alternate_curve_method), ("Discrete", "Smeared"))
            for label, curve in (("Discrete", result.curve), ("Smeared", result.alternate_curve)):
                exported = [(r["Moment resistance (kN-m)"], r["Axial resistance (kN)"]) for r in rows
                            if r["Edition"] == m.edition and r["Curve"] == label]
                self.assertEqual(exported, [(p.m, p.p) for p in curve])
            r = row(reports.result_rows(batch), "C", m.edition)
            self.assertEqual(r["Mr(Pf) (kN-m)"], result.moment_resistance)
            self.assertNotAlmostEqual(result.moment_resistance, result.alternate_moment_resistance, places=1)
            self.assertEqual(r["Flexural method at Pf"], "Discrete")

    def test_points_carry_the_case_keys_only(self):
        # F27: the full case context on every curve point made this file 234 MB for the 43 storage cases. Each
        # point keeps the keys that find its case in the all-case results.
        cases = [lc.LoadCase(name, name, lc.Action(p, 500.0, 50.0), lateral_axial=0.0)
                 for name, p in (("A", 300.0), ("B", 400.0))]
        files = {key: list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
                 for key, data in reports.exports(lc.check_load_cases(wall(), cases)).items()}
        points = files["pm_points"]
        self.assertEqual(list(points[0]), ["Case ID", "Edition", "Input fingerprint", "Curve", "Order", "Branch",
                                           "Moment resistance (kN-m)", "Axial resistance (kN)"])
        keys = [(r["Case ID"], r["Edition"], r["Input fingerprint"]) for r in files["cases"]]
        self.assertEqual(len(set(keys)), 4)  # two cases, two editions
        self.assertEqual(sorted({(r["Case ID"], r["Edition"], r["Input fingerprint"]) for r in points}), sorted(keys))


class CodeLimitsT2(unittest.TestCase):
    def test_failed_minimum_vertical_steel_is_a_blocked_code_limit(self):
        # Verifier (T-2): the banner filter must keep a failed numeric minimum-steel limit. 3-10M on the
        # 5000 mm wall: s = (5000 - 200) / 2 = 2400 mm > 4t = 760 mm, so each bar needs 0.00125 x 760 x 190 =
        # 180.5 mm2 (S304-14 10.15.1.1 PDF p84; S304:24 11.15.1.1 PDF p101); a 10M bar has 100 mm2.
        base = wall(bar_size="10M", bar_count=3, horizontal_reinforcement_type="None",
                    horizontal_reinforcement_area=0.0, bond_beam_anchorage=None)
        batch = lc.check_load_cases(base, [lc.LoadCase("C", "C", lc.Action(300.0, 100.0, 20.0), lateral_axial=0.0)])
        limits = reports.blocked_code_limits(batch)
        rows = [r for r in limits if r["Check"] == "Minimum vertical reinforcement"]
        self.assertEqual({(r["Edition"], r["Clause"], r["Status"], r["Case IDs"]) for r in rows},
                         {("S304-14", "10.15.1.1", "BLOCKED", ("C",)), ("S304:24", "11.15.1.1", "BLOCKED", ("C",))})
        check = next(c for c in batch.results[0].result.checks if c.check_id == "ip.minimum_vertical_reinforcement")
        self.assertAlmostEqual(check.limit, 180.5, places=6)
        self.assertEqual(check.demand, 100.0)


class CheckStatusMapping(unittest.TestCase):
    """G13 (mutants BR-01 to BR-04): batch_reporting.check_status, the one mapping the exports and the UI use
    (G10, UI M-7). The engine sets an unresolved tag only on numeric items today, so the review branch is pinned
    on a synthetic item: a review item stays BLOCKED until confirmed, whatever its tag."""

    def test_each_branch(self):
        def item(level, kind="numeric", category="additional", unresolved=""):
            return engine.Check(level, "t", "d", "c", category=category, kind=kind, unresolved=unresolved)

        cases = [
            (item("pass", kind="info"), "INFO"),
            (item("blocked", kind="info"), "INFO"),
            (item("pass"), "PASS"),
            (item("pass", kind="review"), "PASS"),
            (item("blocked", unresolved="incomplete"), "INCOMPLETE"),
            (item("blocked", unresolved="unsupported"), "UNSUPPORTED"),
            (item("blocked", category="resistance"), "FAIL"),
            (item("blocked"), "BLOCKED"),
            (item("blocked", kind="review"), "BLOCKED"),
            (item("blocked", kind="review", unresolved="incomplete"), "BLOCKED"),
            (item("blocked", kind="review", unresolved="unsupported"), "BLOCKED"),
            (item("blocked", kind="diagnostic"), "BLOCKED"),
        ]
        for check, expected in cases:
            with self.subTest(level=check.level, kind=check.kind, category=check.category,
                              unresolved=check.unresolved):
                self.assertEqual(reports.check_status(check), expected)

    def test_oop_interaction_status_order(self):
        """G13 (mutant BRX-03): the 10.8 / 11.8 column (G12, BXV-1) reads BLOCKED before INCOMPLETE. The engine
        never gives both today (the stability and screen items exist only with a linked OOP result, which
        passes the 'supplied' item), so the order is pinned on synthetic items."""
        # G12 review: a fourth item, the unreinforced 7.8.2 / 8.8.2 tension-zone review.
        supplied, stability, screen, tension_zone = reports.OOP_INTERACTION_CHECK_IDS
        self.assertEqual(tension_zone, "ip.urm_tension_zone_stress")

        def result(*checks):
            return type("Result", (), {"checks": checks})()

        incomplete = engine.Check("blocked", "t", "d", "c", check_id=supplied, unresolved="incomplete")
        blocked = engine.Check("blocked", "t", "d", "c", check_id=screen)
        passed = engine.Check("pass", "t", "d", "c", check_id=stability)
        self.assertEqual(reports.interaction_status(result(incomplete, blocked)), "BLOCKED")
        self.assertEqual(reports.interaction_status(result(blocked, incomplete)), "BLOCKED")
        self.assertEqual(reports.interaction_status(result(incomplete, passed)), "INCOMPLETE")
        self.assertEqual(reports.interaction_status(result(passed)), "PASS")
        review = engine.Check("blocked", "t", "d", "c", check_id=tension_zone, kind="review")
        self.assertEqual(reports.interaction_status(result(passed, review)), "BLOCKED")
        self.assertEqual(reports.interaction_status(result()), "Not evaluated")


if __name__ == "__main__":
    unittest.main()
