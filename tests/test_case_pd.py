"""G11: the case Pd (PR #1 findings L-2, ND-2, ND-M1, loads M-2, loads M-3, T-1).

Pd is the "axial compressive load on the section under consideration, based on 0.9 times dead load plus
any factored axial load arising from bending in coupling beams" (S304-14 2.3 and 10.10.2.1, PDF p32 / p80;
S304:24 Clause 3, PDF p38). C, the compressive force normal to the sliding plane, is "normally taken as Pd
plus" the yield force of the developed vertical steel (S304-14 10.10.5.1, PDF p81-82; S304:24 11.10.5.1,
PDF p98, symbol C p34). So Pd is part of the compression the case puts on the section: it is 0.9 x the
counteracting dead load reduced by the uplift of every other load of the case (W / E as N_lat, the others
as N_up), and it never exceeds the case Pf. The engine uses min(Pd, Pf) in the 0.25 Pd term of Vm, the
S304:24 partially grouted beta and C (register I-3).

Default wall (the app's sidebar wall): fully grouted 5000 x 5000 x 190 mm, 15 MPa units, Type S, 5-15M at
100, 1300, 2500, 3700 and 4900 mm, all developed at the base, fy 400, mu 1.0; f'm = 7.5 MPa (S304-14) and
9.0 MPa (S304:24). Self-weight = 5 x 5 x 0.19 x (0.56 x 2100 + 0.44 x 2350) x 9.81 = 102.98 kN;
D_cnt = 150 + 102.98 = 252.98 kN; 0.9 D_cnt = 227.682 kN. phi_s As fy = 0.85 x 5 x 200 x 400 = 340 kN.
"""
from dataclasses import replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import batch_reporting as reports  # noqa: E402
import in_plane_engine as engine  # noqa: E402
import load_combinations as lc  # noqa: E402
import nbc_load_sets as nbc  # noqa: E402

PD = 0.9 * (150.0 + 102.980475)  # 227.682 kN


def default_wall(**values):
    return engine.WallInput(**({"least_clear_cell_dimension": 100.0, "unfactored_dead_load_above": 150.0} | values))


def row(case_id, p, m, v, **columns):
    out = {"Case ID": case_id, "Name": case_id, "Enabled": True, "P (kN)": p, "M (kN-m)": m, "V (kN)": v,
           lc.NLAT_COLUMN: 0.0}
    out.update({{"dcnt": lc.DCNT_COLUMN, "nlat": lc.NLAT_COLUMN, "ncb": lc.NCB_COLUMN,
                 "nup": lc.NUP_COLUMN}[key]: value for key, value in columns.items()})
    return out


def members(wall, rows, supplements=None):
    cases = lc.factored_cases_from_rows(rows, section="Base", load_basis="test")
    return {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases, supplements).results}


def resistance(member, name):
    return next(c for c in member.resistance_checks if c.check == name)


def ordinary():
    return nbc.LoadConditions("Normal", True, "ordinary", "included_in_L", "none")


class PdNeverAbovePfL2(unittest.TestCase):
    """L-2: the three cases of the finding, S304-14 numbers unless stated."""

    def test_direct_row_under_net_tension(self):
        # Case 1: direct row P -50, M 100, V 220 kN, N_lat 0, D_cnt from the sidebar (150 kN): Pd_case = 227.682
        # kN > Pf. Pd used = min(227.682, -50) = -50 kN.
        # Sliding (10.10.5.1): Vr = 0.6 x 1.0 x (-50 + 340) = 174.0 kN < Vf 220: FAIL, 220 / 174 = 1.264
        #   (PR #1: 0.6 (227.682 + 340) = 340.609 kN, PASS).
        # Diagonal (10.10.2.1 / 10.10.2.3): dv = 0.8 x 5000 = 4000 mm; Mf/(Vf dv) = 100e6 / (220e3 x 4000) = 0.114
        #   -> 0.25 (lower limit); vm = 0.16 (2 - 0.25) sqrt(7.5) = 0.766812 MPa; Vm = 0.6 (0.766812 x 190 x 4000
        #   + 0.25 max(0, -50 000)) = 0.6 x 582 776.8 = 349.666 kN (PR #1: + 0.6 x 0.25 x 227 682 = 383.818 kN).
        member = members(default_wall(), [row("U1", -50.0, 100.0, 220.0)])[("U1", "S304-14")]
        self.assertAlmostEqual(member.result.pd, PD, places=6)
        self.assertAlmostEqual(member.result.pd_used, -50.0, places=12)
        self.assertAlmostEqual(member.result.sliding.resistance, 174.0, places=9)
        sliding = resistance(member, "Sliding")
        self.assertEqual(sliding.status, "FAIL")
        self.assertAlmostEqual(sliding.utilization, 220.0 / 174.0, places=9)
        vm = 0.16 * (2.0 - 0.25) * math.sqrt(7.5)
        self.assertAlmostEqual(member.result.shear.masonry_resistance, 0.6 * vm * 190.0 * 4000.0 / 1000.0, places=6)
        self.assertAlmostEqual(member.result.shear.masonry_resistance, 349.666, places=3)
        item = next(c for c in member.result.checks if c.check_id == "ip.case_pd_above_pf")
        self.assertEqual(reports.check_status(item), "INCOMPLETE")
        self.assertIn("the checks use Pd = Pf = -50.00 kN", item.detail)
        trace = next(t for t in member.result.trace if t.variable == "Pd used")
        self.assertEqual(trace.value, "-50.000")

    def test_generated_case_with_live_load_uplift(self):
        # Case 2: generated NBC 2025 (ordinary), D 150 kN + self-weight 102.98 kN, L axial -320 kN, W V 220 kN.
        # N2bW[W+] = 0.9D + 1.5L + 0.3W + 1.5H: Pf = 227.682 - 480 = -252.318 kN; Vf = 0.3 x 220 = 66 kN.
        # N_up = 1.5 x (-320) = -480 kN: Pd_case = 227.682 - 480 = -252.318 kN = Pf (PR #1: Pd 227.682 kN,
        # sliding 340.609 kN). C = -252.318 + 340 = 87.682 kN.
        # S304-14: Vr = 0.6 x 87.682 = 52.609 kN < 66: FAIL, 66 / 52.609 = 1.255. S304:24 (no phi_m, I-4):
        # Vr = 87.682 kN >= 66: PASS.
        wall = default_wall()
        actions = {"D": lc.Action(150.0), "L": lc.Action(-320.0), "W": lc.Action(0.0, 0.0, 220.0)}
        cases = lc.generate_load_cases(actions, lc.NBC2025_COMBINATIONS(ordinary()), conditions=ordinary(),
                                       self_weight=engine.wall_self_weight(wall))
        batch = {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results}
        member = batch[("N2bW[W+]", "S304-14")]
        self.assertAlmostEqual(member.case.actions.p, PD - 480.0, places=6)
        self.assertAlmostEqual(member.case.other_uplift, -480.0, places=9)
        self.assertAlmostEqual(member.result.pd, PD - 480.0, places=6)
        self.assertAlmostEqual(member.result.sliding.resistance, 0.6 * (PD - 480.0 + 340.0), places=6)
        self.assertAlmostEqual(member.result.sliding.resistance, 52.609, places=3)
        self.assertEqual(resistance(member, "Sliding").status, "FAIL")
        self.assertFalse(any(c.check_id == "ip.case_pd_above_pf" for c in member.result.checks))
        s24 = batch[("N2bW[W+]", "S304:24")]
        self.assertAlmostEqual(s24.result.sliding.resistance, PD - 480.0 + 340.0, places=6)
        self.assertEqual(resistance(s24, "Sliding").status, "PASS")
        self.assertEqual(reports.result_rows(lc.BatchResult(tuple(cases), (member,), ()))[0]["Pd source"],
                         "Generated case")

    def test_direct_row_below_its_dead_load(self):
        # Case 3: direct P 100, M 100, V 300 kN, N_lat 0, sidebar D_cnt: Pd used = min(227.682, 100) = 100 kN.
        # S304-14: Vr = 0.6 (100 + 340) = 264.0 kN < 300: FAIL, 300 / 264 = 1.136 (PR #1: 340.609 kN, 0.881).
        # S304:24: Vr = 440.0 kN: PASS.
        batch = members(default_wall(), [row("U3", 100.0, 100.0, 300.0)])
        s14, s24 = batch[("U3", "S304-14")], batch[("U3", "S304:24")]
        self.assertAlmostEqual(s14.result.sliding.resistance, 264.0, places=9)
        self.assertAlmostEqual(resistance(s14, "Sliding").utilization, 300.0 / 264.0, places=9)
        self.assertEqual(resistance(s14, "Sliding").status, "FAIL")
        self.assertAlmostEqual(s24.result.sliding.resistance, 440.0, places=9)
        self.assertEqual(resistance(s24, "Sliding").status, "PASS")


class SlidingUnderNetTensionND2(unittest.TestCase):
    """ND-2: S304-14 fully grouted 6000 x 3000 x 190, 15 MPa Type S, 4-15M developed, mu 0.7, Pf -108.8 kN,
    supplied Pd +69.8 kN, Vf 100 kN, Mf 300 kN-m."""

    def setUp(self):
        self.wall = engine.WallInput(length=6000.0, height=3000.0, bar_count=4, least_clear_cell_dimension=100.0,
                                     factored_axial=-108.8, factored_moment=300.0, factored_shear=100.0,
                                     dead_load_compression=69.8, pd_basis="test case Pd", sliding_friction=0.7)

    def test_c_and_vm_use_pf(self):
        # C = max(0, min(69.8, -108.8) + 0.85 x 4 x 200 x 400 / 1000) = -108.8 + 272 = 163.2 kN.
        # S304-14 (10.10.5.1): Vr = 0.6 x 0.7 x 163.2 = 68.544 kN < 100: FAIL (PR #1: 0.42 x 341.8 = 143.556).
        # S304:24 (11.10.5.1, no phi_m): Vr = 0.7 x 163.2 = 114.24 kN >= 100: PASS.
        # S304-14 Vm: dv = 0.8 x 6000 = 4800 mm (4 bars distributed, I-8); Mf/(Vf dv) = 300e6 / (100e3 x 4800)
        # = 0.625; vm = 0.16 (2 - 0.625) sqrt(7.5) = 0.602495 MPa; Vm = 0.6 x 0.602495 x 190 x 4800 = 329.685 kN
        # (PR #1: + 0.6 x 0.25 x 69 800 = 340.155 kN).
        s14 = engine.calculate_wall(self.wall)
        s24 = engine.calculate_wall(replace(self.wall, edition="S304:24"))
        self.assertAlmostEqual(s14.sliding.resistance, 0.42 * 163.2, places=9)
        self.assertAlmostEqual(s14.sliding.resistance, 68.544, places=9)
        self.assertEqual(reports.check_status(next(c for c in s14.checks if c.check_id == "ip.sliding_shear")), "FAIL")
        self.assertAlmostEqual(s24.sliding.resistance, 114.24, places=9)
        vm = 0.16 * (2.0 - 0.625) * math.sqrt(7.5)
        self.assertAlmostEqual(s14.shear.masonry_resistance, 0.6 * vm * 190.0 * 4800.0 / 1000.0, places=6)
        self.assertAlmostEqual(s14.shear.masonry_resistance, 329.685, places=3)
        self.assertIn("C = max(0, min(Pd, Pf) + phi_s As,dev fy)", s14.sliding.method)

    def test_c_is_never_below_zero(self):
        """G13 (mutant PD-03): C = max(0, Pd + phi_s As,dev fy). One developed bar (developed_vertical_bar_count 1):
        C = max(0, min(69.8, -108.8) + 0.85 x 200 x 400 / 1000) = max(0, -108.8 + 68.0) = max(0, -40.8) = 0, so
        Vr = 0 in both editions (not 0.42 x -40.8 = -17.136 kN or 0.7 x -40.8 = -28.56 kN). Required dowel area:
        S304-14 (100 000 / (0.6 x 0.7) + 108 800) / (0.85 x 400) = 346 895.2 / 340 = 1020.280 mm2; S304:24
        (100 000 / 0.7 + 108 800) / 340 = 251 657.1 / 340 = 740.168 mm2."""
        for edition, required in (("S304-14", 1020.280112), ("S304:24", 740.168067)):
            with self.subTest(edition=edition):
                result = engine.calculate_wall(replace(self.wall, edition=edition, developed_vertical_bar_count=1))
                self.assertAlmostEqual(result.sliding.developed_vertical_area, 200.0, places=9)
                self.assertEqual(result.sliding.reinforced_route, 0.0)
                self.assertEqual(result.sliding.resistance, 0.0)
                self.assertAlmostEqual(result.sliding.required_dowel_area, required, places=5)

    def test_bond_route_takes_no_tensile_pd(self):
        """G13 (mutant PD-04): between courses the friction term of the bond route is mu max(0, Pd) (S304-14
        7.10.5.1, PDF p57, through 10.10.5 Note 1; S304:24 8.10.5, PDF p64, through 11.10.5 Note 1). Pf +50 kN
        with a tensile case Pd -30 kN (uplift above the counteracting dead load, live load in Pf): Pd used =
        min(-30, 50) = -30 kN, so the friction term is 0. Entered and confirmed Auc/Ae = 0.5: Auc = 0.5 x 190 x
        6000 = 570 000 mm2.
        S304-14: bond = 0.16 x 0.6 x sqrt(7.5) x 570 000 = 149.857 kN (not 149.857 - 0.42 x 30 = 137.257);
        reinforced route 0.6 x 0.7 x (-30 + 272) = 101.64 kN; Vr = 149.857 kN.
        S304:24: bond = 0.16 x 0.6 x sqrt(9.0) x 570 000 = 164.160 kN (not 164.16 - 0.7 x 30 = 143.16);
        reinforced route 0.7 x 242 = 169.40 kN governs."""
        wall = replace(self.wall, factored_axial=50.0, dead_load_compression=-30.0,
                       sliding_plane="Between masonry courses", uncracked_area_fraction=0.5,
                       uncracked_area_confirmed=True)
        for edition, fm, reinforced, governing in (("S304-14", 7.5, 101.64, None), ("S304:24", 9.0, 169.4, 169.4)):
            with self.subTest(edition=edition):
                result = engine.calculate_wall(replace(wall, edition=edition))
                bond = 0.16 * 0.6 * math.sqrt(fm) * 570_000.0 / 1000.0
                self.assertAlmostEqual(result.pd_used, -30.0, places=9)
                self.assertAlmostEqual(result.sliding.uncracked_area, 570_000.0, places=6)
                self.assertAlmostEqual(result.sliding.bond_route, bond, places=9)
                self.assertAlmostEqual(result.sliding.reinforced_route, reinforced, places=9)
                self.assertAlmostEqual(result.sliding.resistance, governing or bond, places=9)
        self.assertAlmostEqual(0.16 * 0.6 * math.sqrt(7.5) * 570.0, 149.857, places=3)

    def test_s304_24_partially_grouted_beta_uses_pf(self):
        # 11.10.2.6.1: beta = 0.16 (2 - 0.625) + 0.25 max(0, min(69.8, -108.8)) / (sqrt(f'm) t dv) = 0.22.
        result = engine.calculate_wall(replace(self.wall, edition="S304:24",
                                               wall_type="Partially grouted reinforced masonry"))
        self.assertAlmostEqual(result.shear.beta, 0.16 * 1.375, places=12)

    def test_unreinforced_wall_uses_pf(self):
        # S304-14 7.10.5.1 at the support joint, hollow URM, no dowels: Vr = phi_m mu max(0, min(Pd, Pf)).
        # Pf 30 kN, Pd 69.8 kN: 0.6 x 0.7 x 30 = 12.6 kN (PR #1: 0.42 x 69.8 = 29.316 kN).
        wall = replace(self.wall, wall_type="Unreinforced masonry", bar_count=0, face_shell_thickness=36.2,
                       minimum_face_shell_thickness=36.2, factored_axial=30.0, factored_moment=10.0,
                       factored_shear=10.0)
        self.assertAlmostEqual(engine.calculate_wall(wall).sliding.resistance, 12.6, places=9)


class UpliftOfOtherLoadsNDM1(unittest.TestCase):
    """ND-M1: uplift from L, S, H or Other lowers Pd as the W / E axial load does (N_up)."""

    def test_finding_wall_with_earth_pressure_uplift(self):
        # S304-14 6000 x 3000 x 190, 4-15M, mu 0.7; D 77.56 kN including the self-weight (D_cnt = 77.56,
        # 0.9 D_cnt = 69.804 kN); W: M 300, V 100 kN; H axial -140 kN. NBC 2025 ordinary.
        # N4b0[W+] = 0.9D + 1.0W + 1.5H: Pf = 69.804 - 210 = -140.196 kN; N_up = 1.5 x (-140) = -210 kN,
        #   Pd = 69.804 - 210 = -140.196 kN; C = -140.196 + 272 = 131.804 kN; Vr = 0.42 x 131.804 = 55.358 kN
        #   < 100: FAIL (PR #1: Pd 69.804, Vr = 0.42 x 341.804 = 143.558 kN, PASS).
        # N4a0[W+] = 1.25D + 1.0W + 1.5H: Pf = 96.95 - 210 = -113.05 kN; Pd is 0.9 D_cnt + N_up = -140.196 kN in
        #   every row (S304 Pd is based on 0.9 x dead load), so Vr = 55.358 kN as well.
        wall = engine.WallInput(length=6000.0, height=3000.0, bar_count=4, least_clear_cell_dimension=100.0,
                                sliding_friction=0.7)
        actions = {"D": lc.Action(77.56), "W": lc.Action(0.0, 300.0, 100.0), "H": lc.Action(-140.0)}
        cases = lc.generate_load_cases(actions, lc.NBC2025_COMBINATIONS(ordinary()), conditions=ordinary(),
                                       self_weight=engine.wall_self_weight(wall),
                                       self_weight_treatment=lc.SELF_WEIGHT_INCLUDED)
        batch = {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results}
        for case_id, pf in (("N4b0[W+]", 0.9 * 77.56 - 210.0), ("N4a0[W+]", 1.25 * 77.56 - 210.0)):
            with self.subTest(case=case_id):
                member = batch[(case_id, "S304-14")]
                self.assertAlmostEqual(member.case.actions.p, pf, places=9)
                self.assertAlmostEqual(member.case.pd_case, 0.9 * 77.56 - 210.0, places=9)
                self.assertAlmostEqual(member.result.sliding.resistance, 0.42 * (0.9 * 77.56 - 210.0 + 272.0), places=9)
                self.assertAlmostEqual(member.result.sliding.resistance, 55.358, places=3)
                self.assertEqual(resistance(member, "Sliding").status, "FAIL")

    def test_each_load_type_lowers_pd_by_its_own_tension(self):
        # Custom row 0.9D + 1.5X, D 200 kN, no self-weight: X axial -100 kN gives N_up = -150 kN and
        # Pd = 180 - 150 = 30 kN = Pf; X axial +100 kN gives N_up = 0 and Pd = 180 kN (compression from live,
        # snow, earth pressure or other loads never enters Pd).
        for load in ("L", "S", "H", "Other"):
            for axial, pd in ((-100.0, 30.0), (100.0, 180.0)):
                with self.subTest(load=load, axial=axial):
                    case = lc.generate_load_cases({"D": lc.Action(200.0), load: lc.Action(axial)},
                                                  [lc.Combination("C", "0.9D + 1.5X", {"D": 0.9, load: 1.5})])[0]
                    self.assertFalse(case.error)
                    self.assertAlmostEqual(case.other_uplift, min(0.0, 1.5 * axial), places=12)
                    self.assertAlmostEqual(case.pd_case, pd, places=12)
                    self.assertAlmostEqual(case.actions.p, 180.0 + 1.5 * axial, places=12)

    def test_a_compression_of_one_load_does_not_offset_the_uplift_of_another(self):
        # 0.9D + 1.5L + 1.5S with L -100, S +100: Pf = 180 - 150 + 150 = 180 kN; N_up = min(0, -150) +
        # min(0, +150) = -150 kN, Pd = 30 kN.
        case = lc.generate_load_cases({"D": lc.Action(200.0), "L": lc.Action(-100.0), "S": lc.Action(100.0)},
                                      [lc.Combination("C", "0.9D + 1.5L + 1.5S", {"D": 0.9, "L": 1.5, "S": 1.5})])[0]
        self.assertAlmostEqual(case.actions.p, 180.0, places=12)
        self.assertAlmostEqual(case.pd_case, 30.0, places=12)

    def test_direct_row_uplift_column(self):
        # Direct row D_cnt 200, N_lat 0, N_up -150: Pd = 0.9 x 200 - 150 = 30 kN. A positive N_up is refused.
        batch = members(default_wall(), [row("A", 30.0, 10.0, 10.0, dcnt=200.0, nup=-150.0),
                                         row("B", 30.0, 10.0, 10.0, dcnt=200.0, nup=10.0)])
        self.assertAlmostEqual(batch[("A", "S304-14")].result.pd, 30.0, places=12)
        self.assertEqual(batch[("B", "S304-14")].resistance_status, "INVALID")
        self.assertIn("zero or negative", batch[("B", "S304-14")].issues[0])
        with self.assertRaises(ValueError):
            lc.case_pd(200.0, 0.0, other_uplift=5.0)

    def test_copied_case_keeps_its_uplift_and_its_pd(self):
        wall = default_wall()
        generated = lc.generate_load_cases({"D": lc.Action(150.0), "L": lc.Action(-320.0)},
                                           [lc.Combination("C", "0.9D + 1.5L", {"D": 0.9, "L": 1.5})],
                                           self_weight=engine.wall_self_weight(wall))
        copied = lc.factored_cases_from_rows(lc.direct_rows_from_cases(generated), section="Base", load_basis="test")
        self.assertEqual(copied[0].other_uplift, -480.0)
        for a, b in zip(lc.check_load_cases(wall, generated).results, lc.check_load_cases(wall, copied).results):
            self.assertAlmostEqual(a.result.pd, b.result.pd, places=12)
            self.assertAlmostEqual(a.result.sliding.resistance, b.result.sliding.resistance, places=12)


class NoDefaultDeadLoadM2(unittest.TestCase):
    """loads M-2: the direct-row dead-load basis has no default; the result says where each Pd came from."""

    def test_blank_dead_load_leaves_pd_not_supplied(self):
        self.assertIsNone(engine.WallInput().unfactored_dead_load_above)
        wall = engine.WallInput(least_clear_cell_dimension=100.0)
        member = members(wall, [row("C", 300.0, 100.0, 100.0)])[("C", "S304-14")]
        self.assertIsNone(member.result.pd)
        self.assertIsNone(member.result.pd_used)
        self.assertIsNone(member.result.sliding.resistance)
        self.assertEqual(resistance(member, "Sliding").status, "INCOMPLETE")
        self.assertEqual(lc._resolve_pd(wall, member.case, None),
                         (None, "not supplied: D_cnt is blank in the row and in the sidebar"))
        rows = reports.result_rows(lc.BatchResult((member.case,), (member,), ()))
        self.assertEqual(rows[0]["Pd source"], "Not supplied (D_cnt blank)")

    def test_pd_source_names_each_route(self):
        # Row D_cnt 200: Pd = 180 kN; sidebar 150 with self-weight off (T-1, LC-28): Pd = 0.9 x 150 = 135 kN;
        # a sourced override: 50 kN; N_lat blank: not supplied.
        wall = default_wall(include_wall_self_weight_in_pd=False)
        rows = [row("ROW", 300.0, 10.0, 10.0, dcnt=200.0), row("SIDE", 300.0, 10.0, 10.0),
                row("OVR", 300.0, 10.0, 10.0), row("NONE", 300.0, 10.0, 10.0, nlat=None)]
        cases = lc.factored_cases_from_rows(rows, section="Base", load_basis="test")
        override = lc.CaseSupplement(pd_override=50.0, pd_override_source="project frame analysis")
        override = replace(override, reviewed_for=lc.case_fingerprint(wall, cases[2]))
        batch = lc.check_load_cases(wall, cases, {"OVR": override})
        found = {r["Case ID"]: (r["Pd (kN)"], r["Pd source"]) for r in reports.result_rows(batch)
                 if r["Edition"] == "S304-14"}
        self.assertEqual(found["ROW"], (180.0, "Row D_cnt"))
        self.assertEqual(found["SIDE"], (135.0, "Sidebar D_cnt"))
        self.assertEqual(found["OVR"], (50.0, "Sourced override"))
        self.assertEqual(found["NONE"], (None, "Not supplied (N_lat blank)"))

    def test_override_without_a_source_is_invalid(self):
        # T-1 (LC-32): a Pd override is a signed case Pd from an external source.
        wall = default_wall()
        cases = lc.factored_cases_from_rows([row("C", 300.0, 10.0, 10.0)], section="Base", load_basis="test")
        supplement = lc.CaseSupplement(pd_override=50.0, pd_override_source="  ")
        supplement = replace(supplement, reviewed_for=lc.case_fingerprint(wall, cases[0]))
        for member in lc.check_load_cases(wall, cases, {"C": supplement}).results:
            self.assertEqual(member.resistance_status, "INVALID")
            self.assertIn("enter its source", member.issues[0])


class CopiedRowProvenanceM3(unittest.TestCase):
    """loads M-3: a copied row keeps its generated provenance only while its values are unchanged."""

    def test_signature_follows_the_case_values(self):
        generated = lc.generate_load_cases({"D": lc.Action(150.0), "E": lc.Action(-30.0, 400.0, 40.0)},
                                           [lc.REFERENCE_COMBINATIONS[20]], self_weight=10.0)
        rows = lc.direct_rows_from_cases(generated)
        signature = lc.direct_row_signature(rows[0])
        # Editor round trip: blanks come back as NaN, numbers as numpy floats, the name may be retyped.
        import numpy as np
        edited = {key: (float("nan") if value is None else np.float64(value) if isinstance(value, float) else value)
                  for key, value in rows[0].items()}
        edited["Name"] = "renamed"
        self.assertEqual(lc.direct_row_signature(edited), signature)
        for column, value in (("P (kN)", rows[0]["P (kN)"] + 1.0), (lc.NLAT_COLUMN, -1.0), (lc.EQ_COLUMN, False),
                              ("Case ID", "OTHER")):
            with self.subTest(column=column):
                self.assertNotEqual(lc.direct_row_signature({**rows[0], column: value}), signature)


class PR1TestGapsT1(unittest.TestCase):
    """T-1: the batch-layer gaps the finding lists (LC-37 is the same as LC-38 and is not repeated)."""

    def test_lc20_tension_between_the_two_caps_fails(self):
        # Tr,max = phi_s As fy = 0.85 x 5 x 200 x 400 = 340 kN < |Pf| = 400 kN < Pr,max: Axial tension FAIL.
        member = members(default_wall(), [row("T", -400.0, 10.0, 10.0)])[("T", "S304-14")]
        check = resistance(member, "Axial tension")
        self.assertEqual((check.status, check.demand), ("FAIL", 400.0))
        self.assertAlmostEqual(check.resistance, 340.0, places=9)
        self.assertGreater(member.result.axial_cap, 400.0)

    def test_lc38_negative_joint_shear_equals_positive(self):
        wall = default_wall(bond_pattern="Stack pattern")
        plus = members(wall, [{**row("J", 300.0, 10.0, 10.0), "Joint V (kN)": 25.0}])
        minus = members(wall, [{**row("J", 300.0, 10.0, 10.0), "Joint V (kN)": -25.0}])
        for edition in lc.EDITIONS:
            a, b = resistance(plus[("J", edition)], "Stack-joint shear"), resistance(minus[("J", edition)], "Stack-joint shear")
            self.assertEqual((a.demand, a.resistance, a.status), (b.demand, b.resistance, b.status))
            self.assertEqual(a.demand, 25.0)

    def test_lc09_demand_5_percent_above_resistance_fails(self):
        # P 300 >= Pd 227.682, M 0: S304-14 Vr,slide = 0.6 (227.682 + 340) = 340.609 kN. Vf = 1.05 x 340.609
        # = 357.640 kN: FAIL; Vf = 340.609 kN: PASS (demand <= resistance).
        vr = 0.6 * (PD + 340.0)
        for factor, status in ((1.05, "FAIL"), (1.0, "PASS")):
            with self.subTest(factor=factor):
                member = members(default_wall(), [row("S", 300.0, 0.0, factor * vr)])[("S", "S304-14")]
                self.assertAlmostEqual(member.result.sliding.resistance, vr, places=9)
                self.assertEqual(resistance(member, "Sliding").status, status)

    def test_lc04_lc05_counteracting_dead_load_leaves_out_partition_and_soil(self):
        # D 100, D_partition 20, D_soil 30 kN, self-weight 25 kN. Soil not resisting: D_cnt = 100 + 25 = 125 kN
        # in every case (4.1.4.1.(5)-(6)); soil resisting: 100 + 30 + 25 = 155 kN.
        actions = {"D": lc.Action(100.0), "D_partition": lc.Action(20.0), "D_soil": lc.Action(30.0)}
        for resisting, dead in ((False, 125.0), (True, 155.0)):
            with self.subTest(resisting=resisting):
                cond = nbc.LoadConditions("Normal", True, "ordinary", "included_in_L", "none",
                                          parts=frozenset({"D_partition", "D_soil"}), soil_saturated=False,
                                          soil_resisting=resisting)
                cases = lc.generate_load_cases(actions, lc.NBC2025_COMBINATIONS(cond), conditions=cond, self_weight=25.0)
                self.assertFalse(any(c.error for c in cases))
                self.assertEqual({c.dead_load_for_pd for c in cases}, {dead})
                self.assertTrue(all(abs(c.pd_case - 0.9 * dead) < 1e-9 for c in cases))

    def test_coupling_beam_axial_in_a_direct_row(self):
        # Pd = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb: D_cnt 200, N_lat -50, N_cb 30: 180 - 80 + 30 = 130 kN;
        # N_lat = N_cb = 80: 180 + 0 + 80 = 260 kN (only the coupling-beam part adds compression).
        batch = members(default_wall(), [row("A", 400.0, 10.0, 10.0, dcnt=200.0, nlat=-50.0, ncb=30.0),
                                         row("B", 400.0, 10.0, 10.0, dcnt=200.0, nlat=80.0, ncb=80.0)])
        self.assertAlmostEqual(batch[("A", "S304-14")].result.pd, 130.0, places=12)
        self.assertAlmostEqual(batch[("B", "S304-14")].result.pd, 260.0, places=12)


if __name__ == "__main__":
    unittest.main()
