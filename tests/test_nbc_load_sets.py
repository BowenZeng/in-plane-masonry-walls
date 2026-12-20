"""G11 (L-6, T-4, L-1, L-4): the load sets against the printed tables, row by row.

Every expected factor vector below is written from the page, not from nbc_load_sets:
NBC 2025 Division B Table 4.1.3.2.-A (PDF p452) with Sentences 4.1.3.2.(3) (principal loads with the
companions taken as zero), (4) (H at 1.5), (5) (counteracting 0.9D in cases 2 to 4), (7) (companion L
+ 0.5 for storage, equipment areas and service rooms), (8) (soil 1.5, or 1 + 0.6/hs but not less than
1.25 for hs > 1.2 m), (9) (saturated soil 1.5 in case 1); Sentences 4.1.4.1.(5)-(6) (PDF p456: a
counteractive partition allowance, and soil that is not part of the load-resisting system, are left
out); Article 4.1.5.5 (PDF p459: roofs carry either live load or snow, roof parking decks take a
companion snow factor of 0.2 unless they store vehicles long term). H is not reversed and is not
applied in cases 1 and 5 (Note A-4.1.3.2.(4) as read in PR #1, register entry kept).

Legacy set: S304-14 4.2.2.2 (PDF p38): case 2 (1.25D or 0.9D) + 1.5L with 0.5S or 0.4W; case 3
+ 1.5S with 0.5L (Note (4): 1.0L for storage) or 0.4W; case 4 + 1.4W with 0.5L or 0.5S; case 5
1.0D + 1.0E with 0.5L + 0.25S; "the applicable combination being that which results in the most
critical effect" includes the principal loads alone.
"""
from dataclasses import replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import in_plane_engine as engine  # noqa: E402
import load_combinations as lc  # noqa: E402
import nbc_load_sets as nbc  # noqa: E402


def conditions(**values):
    return nbc.LoadConditions(**(dict(importance_category="Normal", uls_specified=True, occupancy="ordinary",
                                      roof_live_load="included_in_L", parking_deck="none") | values))


def vectors(rows):
    """{row id: {load type: factor}} without the zero factors."""
    return {row.row_id: {key: value for key, value in row.factors.items() if value} for row in rows}


def ordinary():
    """Table 4.1.3.2.-A for one L and one S, ordinary occupancy, roof live load inside L, no parts."""
    rows = {"N1": {"D": 1.4}}
    for d, tag in ((1.25, "a"), (0.9, "b")):
        rows.update({
            f"N2{tag}0": {"D": d, "L": 1.5, "H": 1.5},
            f"N2{tag}S": {"D": d, "L": 1.5, "S": 0.7, "H": 1.5},
            f"N2{tag}W": {"D": d, "L": 1.5, "W": 0.3, "H": 1.5},
            f"N3{tag}0": {"D": d, "S": 1.0, "H": 1.5},
            f"N3{tag}L": {"D": d, "S": 1.0, "L": 1.0, "H": 1.5},
            f"N3{tag}W": {"D": d, "S": 1.0, "W": 0.3, "H": 1.5},
            f"N4{tag}0": {"D": d, "W": 1.0, "H": 1.5},
            f"N4{tag}L": {"D": d, "W": 1.0, "L": 0.5, "H": 1.5},
            f"N4{tag}S": {"D": d, "W": 1.0, "S": 0.35, "H": 1.5},
        })
    rows["N50"] = {"D": 1.0, "E": 1.0}
    rows["N5LS"] = {"D": 1.0, "E": 1.0, "L": 0.5, "S": 0.15}
    return rows


class TableRows(unittest.TestCase):
    def assert_rows(self, actual, expected):
        self.assertEqual(sorted(actual), sorted(expected))
        for row_id, factors in expected.items():
            with self.subTest(row=row_id):
                self.assertEqual(set(actual[row_id]), set(factors))
                for key, value in factors.items():
                    self.assertAlmostEqual(actual[row_id][key], value, places=12, msg=f"{row_id} {key}")

    def test_ordinary_set_is_the_table_with_its_companion_zero_rows(self):
        # 1 + 2 x 9 + 2 = 21 rows, 12 of them with W or E (N2?W, N3?W, N4?0 / L / S, N50, N5LS = 2 + 2 + 6
        # + 2), each checked in both senses: 9 + 2 x 12 = 33 cases.
        rows = nbc.uls_set(conditions())
        self.assert_rows(vectors(rows), ordinary())
        self.assertEqual(sum(len(nbc.expand_directions(r.factors)) for r in rows), 33)

    def test_storage_occupancy_adds_half_to_companion_l_only(self):
        # 4.1.3.2.(7): companion L 1.0 -> 1.5 (case 3), 0.5 -> 1.0 (cases 4 and 5); principal 1.5L unchanged.
        expected = ordinary()
        for tag in ("a", "b"):
            expected[f"N3{tag}L"]["L"] = 1.5
            expected[f"N4{tag}L"]["L"] = 1.0
        expected["N5LS"]["L"] = 1.0
        self.assert_rows(vectors(nbc.uls_set(conditions(occupancy="storage_equipment_or_service_room"))), expected)

    def test_separate_roof_live_load_never_meets_snow(self):
        # 4.1.5.5.(2): the roof carries its live load or snow. L_roof takes the L factor wherever no S acts
        # (principal 1.5 in N2?0 / N2?W, companion 0.5 in N4?L) and is left out where S acts (N2?S, N3?L,
        # N5LS); case 5 gains N5L = 1.0D + 1.0E + 0.5L + 0.5L_roof without S.
        expected = ordinary()
        for tag in ("a", "b"):
            expected[f"N2{tag}0"]["L_roof"] = 1.5
            expected[f"N2{tag}W"]["L_roof"] = 1.5
            expected[f"N4{tag}L"]["L_roof"] = 0.5
        expected["N5L"] = {"D": 1.0, "E": 1.0, "L": 0.5, "L_roof": 0.5}
        cond = conditions(roof_live_load="separate", parts=frozenset({"L_roof"}))
        self.assert_rows(vectors(nbc.uls_set(cond)), expected)

    def test_vehicle_accessible_deck_takes_companion_snow_0_2(self):
        # 4.1.5.5.(4)(a): deck live load with the floor live load, companion deck snow 0.2 (S 0.7 stays on the
        # other areas); (4)(b): snow with the live load taken as zero, so the case 3 companion L is not on the
        # deck. Cases 4 and 5 carry the deck parts as tabulated.
        expected = ordinary()
        for tag in ("a", "b"):
            for row in (f"N2{tag}0", f"N2{tag}W"):
                expected[row]["L_deck"] = 1.5
            expected[f"N2{tag}S"].update(L_deck=1.5, S_deck=0.2)
            for row in (f"N3{tag}0", f"N3{tag}L", f"N3{tag}W"):
                expected[row]["S_deck"] = 1.0
            expected[f"N4{tag}L"]["L_deck"] = 0.5
            expected[f"N4{tag}S"]["S_deck"] = 0.35
        expected["N5LS"].update(L_deck=0.5, S_deck=0.15)
        cond = conditions(parking_deck="vehicle_accessible", parts=frozenset({"L_deck", "S_deck"}))
        self.assert_rows(vectors(nbc.uls_set(cond)), expected)

    def test_long_term_storage_deck_keeps_the_snow_factor(self):
        # 4.1.5.5.(5): the long-term storage deck takes S as in Subsection 4.1.6: companion 0.7 with principal
        # L, and its live load stays the case 3 companion (1.0).
        expected = ordinary()
        for tag in ("a", "b"):
            for row in (f"N2{tag}0", f"N2{tag}W"):
                expected[row]["L_deck"] = 1.5
            expected[f"N2{tag}S"].update(L_deck=1.5, S_deck=0.7)
            for row in (f"N3{tag}0", f"N3{tag}W"):
                expected[row]["S_deck"] = 1.0
            expected[f"N3{tag}L"].update(S_deck=1.0, L_deck=1.0)
            expected[f"N4{tag}L"]["L_deck"] = 0.5
            expected[f"N4{tag}S"]["S_deck"] = 0.35
        expected["N5LS"].update(L_deck=0.5, S_deck=0.15)
        cond = conditions(parking_deck="long_term_storage", parts=frozenset({"L_deck", "S_deck"}))
        self.assert_rows(vectors(nbc.uls_set(cond)), expected)

    def test_partition_allowance_is_never_counteracting(self):
        # 4.1.4.1.(5): the partition allowance takes the D factor (1.4, 1.25, 1.0) but is left out of every
        # 0.9D row; case 5 also gets the sibling without it (_DP0), D staying 1.0.
        expected = ordinary()
        for row_id, factors in expected.items():
            if factors["D"] != 0.9:
                factors["D_partition"] = factors["D"]
        expected["N50_DP0"] = {"D": 1.0, "E": 1.0}
        expected["N5LS_DP0"] = {"D": 1.0, "E": 1.0, "L": 0.5, "S": 0.15}
        self.assert_rows(vectors(nbc.uls_set(conditions(parts=frozenset({"D_partition"})))), expected)

    def test_soil_factors_by_depth_saturation_and_resistance(self):
        # Soil that does not resist: 1.4 (1.5 saturated, 4.1.3.2.(9)) in case 1; with 1.25D, 1.5 for hs <= 1.2 m
        # and max(1.25, 1 + 0.6/hs) above (4.1.3.2.(8)): hs 1.0 -> 1.5, 1.2 -> 1.5, 2.0 -> 1.3, 3.0 -> 1.25
        # (1 + 0.2 = 1.2 < 1.25); none in the 0.9D rows (4.1.4.1.(6)); 1.0 in case 5 with a _DS0 sibling.
        # Soil that is part of the load-resisting system: 0.9 in the 0.9D rows and no _DS0 sibling.
        for depth, upper in ((None, 1.5), (1.0, 1.5), (1.2, 1.5), (2.0, 1.3), (3.0, 1.25)):
            for saturated in (False, True):
                for resisting in (False, True):
                    with self.subTest(depth=depth, saturated=saturated, resisting=resisting):
                        expected = ordinary()
                        for factors in expected.values():
                            factors["D_soil"] = {1.4: 1.5 if saturated else 1.4, 1.25: upper,
                                                 0.9: 0.9 if resisting else 0.0, 1.0: 1.0}[factors["D"]]
                            if not factors["D_soil"]:
                                del factors["D_soil"]
                        if not resisting:
                            expected["N50_DS0"] = {"D": 1.0, "E": 1.0}
                            expected["N5LS_DS0"] = {"D": 1.0, "E": 1.0, "L": 0.5, "S": 0.15}
                        cond = conditions(parts=frozenset({"D_soil"}), soil_depth_m=depth, soil_saturated=saturated,
                                          soil_resisting=resisting)
                        self.assert_rows(vectors(nbc.uls_set(cond)), expected)

    def test_soil_factor_reduction_only_beyond_1_2_m(self):
        # G13 (mutant NB-07). 4.1.3.2.(8): soil takes 1.5 in place of 1.25; for a depth hs above 1.2 m the 1.5
        # may be reduced to 1 + 0.6/hs, not below 1.25. Below 1.2 m the expression exceeds 1.5 (hs 1.1 m:
        # 1 + 0.6/1.1 = 1.545), which is not a reduction, so 1.5 holds: 0.5 -> 1.5, 1.1 -> 1.5, 1.2 -> 1.5,
        # 1.5 -> 1 + 0.4 = 1.4, 2.4 -> 1 + 0.25 = 1.25, 4.0 -> max(1.25, 1.15) = 1.25; no depth -> 1.5.
        for depth, expected in ((None, 1.5), (0.5, 1.5), (1.1, 1.5), (1.2, 1.5), (1.5, 1.4), (2.4, 1.25), (4.0, 1.25)):
            with self.subTest(depth=depth):
                self.assertAlmostEqual(nbc.soil_factor(depth), expected, places=12)

    def test_lateral_earth_pressure_only_in_cases_2_to_4_and_never_reversed(self):
        # 4.1.3.2.(4): H at 1.5; not in case 1 (1.4D) or case 5 (1.0D + 1.0E); W rows reverse W only.
        rows = nbc.uls_set(conditions())
        for row in rows:
            with self.subTest(row=row.row_id):
                self.assertEqual(row.factors.get("H", 0.0), 1.5 if row.case in (2, 3, 4) else 0.0)
                for _, signed in nbc.expand_directions(row.factors):
                    self.assertEqual(signed.get("H", 0.0), row.factors.get("H", 0.0))

    def test_legacy_set_is_the_14_rows_and_their_principal_loads_alone(self):
        # S304-14 4.2.2.2 (PDF p38) with the earlier rows' content (R02/R03 1.0S, R06/R07 1.0L) and, since G11
        # (L-1), R15-R21: 1.25D / 0.9D with 1.5L, 1.5S or 1.4W alone, and 1.0D + 1.0E.
        expected = {
            "R01": {"D": 1.4}, "R02": {"D": 1.25, "L": 1.5, "S": 1.0}, "R03": {"D": 0.9, "L": 1.5, "S": 1.0},
            "R04": {"D": 1.25, "L": 1.5, "W": 0.4}, "R05": {"D": 0.9, "L": 1.5, "W": 0.4},
            "R06": {"D": 1.25, "L": 1.0, "S": 1.5}, "R07": {"D": 0.9, "L": 1.0, "S": 1.5},
            "R08": {"D": 1.25, "S": 1.5, "W": 0.4}, "R09": {"D": 0.9, "S": 1.5, "W": 0.4},
            "R10": {"D": 1.25, "L": 0.5, "W": 1.4}, "R11": {"D": 0.9, "L": 0.5, "W": 1.4},
            "R12": {"D": 1.25, "S": 0.5, "W": 1.4}, "R13": {"D": 0.9, "S": 0.5, "W": 1.4},
            "R14": {"D": 1.0, "L": 0.5, "S": 0.25, "E": 1.0},
            "R15": {"D": 1.25, "L": 1.5}, "R16": {"D": 0.9, "L": 1.5}, "R17": {"D": 1.25, "S": 1.5},
            "R18": {"D": 0.9, "S": 1.5}, "R19": {"D": 1.25, "W": 1.4}, "R20": {"D": 0.9, "W": 1.4},
            "R21": {"D": 1.0, "E": 1.0},
        }
        self.assert_rows(vectors(nbc.LEGACY_REFERENCE), expected)
        self.assertEqual(nbc.LEGACY_REFERENCE[:14], nbc.LEGACY_REFERENCE_14)
        # 21 rows, 12 with W or E: 9 + 2 x 12 = 33 cases (PR #1: 14 rows, 23 cases).
        self.assertEqual(sum(len(nbc.expand_directions(r.factors)) for r in nbc.LEGACY_REFERENCE), 33)
        self.assertEqual([c.combination_id for c in lc.REFERENCE_COMBINATIONS], list(expected))

    def test_every_preset_has_the_principal_only_minimum_axial_rows(self):
        # For each principal load the row with the least dead load and no companion (4.1.3.2.(3); 4.2.2.2):
        # 0.9D + 1.5L / 1.5S (legacy) or 1.0S (NBC) / 1.4W (legacy) or 1.0W (NBC), and 1.0D + 1.0E.
        presets = {"NBC 2025": (nbc.uls_set(conditions()), {"L": 1.5, "S": 1.0, "W": 1.0, "E": 1.0}),
                   "legacy": (nbc.LEGACY_REFERENCE, {"L": 1.5, "S": 1.5, "W": 1.4, "E": 1.0})}
        for name, (rows, principal) in presets.items():
            for load, factor in principal.items():
                with self.subTest(preset=name, load=load):
                    dead = 1.0 if load == "E" else 0.9
                    alone = [r for r in rows if r.factors.get("D") == dead and r.factors.get(load) == factor
                             and not any(v for k, v in r.factors.items() if k not in ("D", "H", load))]
                    self.assertEqual(len(alone), 1, [r.row_id for r in alone])
        # The custom table starts from the legacy set (G11: re-seeded with its principal-only rows).
        r20 = lc.REFERENCE_COMBINATIONS[19]
        self.assertEqual((r20.combination_id, {k: v for k, v in r20.factors.items() if v}), ("R20", {"D": 0.9, "W": 1.4}))


class NBCRowsNeedULSSpecifiedLoads(unittest.TestCase):
    """L-4: Table 4.1.3.2.-A applies 1.0S and 1.0W to the ULS-specified loads of NBC 2025 (importance factors
    of Table 4.1.6.2. and Table 4.1.7.3.); loads on another basis are refused, not combined."""

    def test_rows_are_refused_for_another_basis(self):
        with self.assertRaises(ValueError) as caught:
            lc.NBC2025_COMBINATIONS(conditions(uls_specified=False))
        self.assertIn("ULS-specified", str(caught.exception))
        rows = lc.NBC2025_COMBINATIONS(conditions())
        cases = lc.generate_load_cases({"D": lc.Action(100.0), "W": lc.Action(0.0, 100.0, 10.0)}, rows,
                                       conditions=conditions(uls_specified=False))
        self.assertTrue(cases and all(lc.ULS_SPECIFIED_REQUIRED in c.error for c in cases))

    def test_rows_without_conditions_are_an_error(self):
        # T-1 (LC-36): NBC 2025 rows need their declared conditions.
        rows = lc.NBC2025_COMBINATIONS(conditions())
        cases = lc.generate_load_cases({"D": lc.Action(100.0)}, rows)
        self.assertTrue(cases and all(c.error == "NBC 2025 rows need the declared load conditions." for c in cases))

    def test_generate_has_no_default_set(self):
        # L-1: the caller names the set (no silent legacy default).
        with self.assertRaises(TypeError):
            lc.generate_load_cases({"D": lc.Action(100.0)})  # noqa: the missing argument is the test


class OneHandCasePerRowFamily(unittest.TestCase):
    """T-4: P, M, V, Pd and the earthquake flag of one generated case per row family, by hand.

    Contributions (P kN, M kN-m, V kN): D (100, 10, 2), L (50, 5, 1), S (40, 4, 3), W (-20, 300, 30),
    E (-30, 400, 40), H (0, 20, 5); self-weight 25 kN added to D. D_cnt = 100 + 25 = 125 kN, 0.9 D_cnt =
    112.5 kN. Pd = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb + N_up (register I-1; N_cb = 0, E not declared
    coupling-beam axial; N_up = sum of min(0, factor x P) of L, S, H = 0 here).
    """

    def setUp(self):
        actions = {"D": lc.Action(100, 10, 2), "L": lc.Action(50, 5, 1), "S": lc.Action(40, 4, 3),
                   "W": lc.Action(-20, 300, 30), "E": lc.Action(-30, 400, 40), "H": lc.Action(0, 20, 5)}
        cond = conditions()
        self.cases = {c.case_id: c for c in lc.generate_load_cases(actions, lc.NBC2025_COMBINATIONS(cond),
                                                                   self_weight=25.0, conditions=cond)}
        self.assertFalse(any(c.error for c in self.cases.values()))

    def check(self, case_id, p, m, v, pd, earthquake):
        case = self.cases[case_id]
        self.assertAlmostEqual(case.actions.p, p, places=9)
        self.assertAlmostEqual(case.actions.m, m, places=9)
        self.assertAlmostEqual(case.actions.v, v, places=9)
        self.assertAlmostEqual(case.pd_case, pd, places=9)
        self.assertIs(case.earthquake_case, earthquake)
        self.assertAlmostEqual(case.dead_load_for_pd, 125.0, places=12)

    def test_case_1(self):
        # N1 = 1.4D: P = 1.4 x 125 = 175, M = 14, V = 2.8; Pd = 112.5.
        self.check("N1", 175.0, 14.0, 2.8, 112.5, False)

    def test_case_2_with_companion_wind(self):
        # N2bW = 0.9D + 1.5L + 0.3W + 1.5H. [W+]: P = 112.5 + 75 - 6 + 0 = 181.5; M = 9 + 7.5 + 90 + 30
        # = 136.5; V = 1.8 + 1.5 + 9 + 7.5 = 19.8; N_lat = 0.3 x (-20) = -6, Pd = 112.5 - 6 = 106.5.
        # [W-]: P = 193.5; M = 9 + 7.5 - 90 + 30 = -43.5; V = 1.8 + 1.5 - 9 + 7.5 = 1.8; N_lat = +6, Pd = 112.5.
        self.check("N2bW[W+]", 181.5, 136.5, 19.8, 106.5, False)
        self.check("N2bW[W-]", 193.5, -43.5, 1.8, 112.5, False)

    def test_case_3_with_companion_live_load(self):
        # N3aL = 1.25D + 1.0S + 1.0L + 1.5H: P = 156.25 + 40 + 50 = 246.25; M = 12.5 + 4 + 5 + 30 = 51.5;
        # V = 2.5 + 3 + 1 + 7.5 = 14.0; Pd = 0.9 D_cnt = 112.5 (live and snow compression never enter Pd).
        self.check("N3aL", 246.25, 51.5, 14.0, 112.5, False)

    def test_case_4_wind_alone(self):
        # N4b0 = 0.9D + 1.0W + 1.5H. [W+]: P = 112.5 - 20 = 92.5; M = 9 + 300 + 30 = 339; V = 1.8 + 30 + 7.5
        # = 39.3; Pd = 112.5 - 20 = 92.5. [W-]: P = 132.5; M = 9 - 300 + 30 = -261; V = 1.8 - 30 + 7.5 = -20.7;
        # Pd = 112.5.
        self.check("N4b0[W+]", 92.5, 339.0, 39.3, 92.5, False)
        self.check("N4b0[W-]", 132.5, -261.0, -20.7, 112.5, False)

    def test_case_5_earthquake_with_companions(self):
        # N5LS = 1.0D + 1.0E + 0.5L + 0.15S. [E+]: P = 125 - 30 + 25 + 6 = 126; M = 10 + 400 + 2.5 + 0.6 =
        # 413.1; V = 2 + 40 + 0.5 + 0.45 = 42.95; Pd = 112.5 - 30 = 82.5 (0.9D, register I-1).
        # [E-]: P = 186; M = 10 - 400 + 3.1 = -386.9; V = 2 - 40 + 0.95 = -37.05; Pd = 112.5.
        self.check("N5LS[E+]", 126.0, 413.1, 42.95, 82.5, True)
        self.check("N5LS[E-]", 186.0, -386.9, -37.05, 112.5, True)

    def test_uplift_of_another_load_lowers_pd(self):
        # ND-M1: L axial -50 kN (uplift). N2b0 = 0.9D + 1.5L + 1.5H: Pf = 112.5 - 75 = 37.5;
        # N_up = 1.5 x (-50) = -75, Pd = 112.5 - 75 = 37.5 = Pf (PR #1: 112.5 > Pf).
        actions = {"D": lc.Action(100, 10, 2), "L": lc.Action(-50, 5, 1)}
        case = next(c for c in lc.generate_load_cases(actions, lc.NBC2025_COMBINATIONS(conditions()),
                                                      self_weight=25.0, conditions=conditions())
                    if c.case_id == "N2b0")
        self.assertAlmostEqual(case.actions.p, 37.5, places=9)
        self.assertAlmostEqual(case.other_uplift, -75.0, places=9)
        self.assertAlmostEqual(case.pd_case, 37.5, places=9)


class LegacyPrincipalOnlyRegression(unittest.TestCase):
    """L-1: the default wall with D 150 kN + self-weight 102.98 kN, L 200, S 150 and a wind moment 928.57 /
    shear 20 kN. Before G11 the legacy set had no 0.9D + 1.4W row: its least axial wind case was R13 = 0.9D
    + 0.5S + 1.4W (Pf = 0.9 x 252.98 + 75 = 302.68 kN, Mf = 1300 kN-m), which passes. R20 = 0.9D + 1.4W:
    Pf = 0.9 x 252.98 = 227.68 kN, Mf = 1.4 x 928.57 = 1300.0 kN-m, Vf = 28 kN.

    Mr at Pf = 227.68 kN by hand (rectangular block, S304-14 10.2 / S304:24 11.2; 5-15M at 100, 1300, 2500,
    3700, 4900 mm; the bar at 100 mm is in compression and untied, so not counted; eps_mu 0.003, beta1 0.8,
    phi_m 0.6, phi_s 0.85, As 200, fy 400, Es 200 000):
      S304-14, f'm 7.5: block 0.85 x 0.6 x 7.5 x 190 x 0.8 c = 581.4 c N; bars at 2500 / 3700 / 4900 yield
        (3 x 0.85 x 200 x 400 = 204 000 N); bar at 1300 elastic, 0.85 x 200 x 600 (1300 - c)/c N.
        581.4 c - 102 000 (1300 - c)/c - 204 000 = 227 680 -> 581.4 c^2 - 329 680 c - 132.6e6 = 0,
        c = (329 680 + sqrt(329 680^2 + 4 x 581.4 x 132.6e6)) / 1162.8 = 838.9 mm.
        About the centre (2500 mm): block 581.4 x 838.9 = 487 737 N at a/2 = 335.6 mm -> x 2164.4 = 1055.7
        kN-m; bar 1300: 600 x 461.1 / 838.9 = 329.8 MPa, 56 066 N x (1300 - 2500) = -67.3; bars 3700 / 4900:
        68 000 x 1200 + 68 000 x 2400 = 81.6 + 163.2. Mr = 1233.2 kN-m; 1300 / 1233.2 = 1.054: FAIL.
      S304:24, f'm 9.0: block 697.68 c; bar at 1300 yields too: 697.68 c - 272 000 = 227 680 -> c = 716.2 mm
        (eps at 1300 = 0.003 x 583.8 / 716.2 = 0.00245 > 0.002); block 499 680 N at 286.5 mm -> x 2213.5 =
        1106.06 kN-m; bars: -81.6 + 81.6 + 163.2. Mr = 1269.26 kN-m; 1300 / 1269.26 = 1.024: FAIL.
    """

    def test_0_9d_plus_wind_alone_fails_where_every_companion_row_passes(self):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        weight = engine.wall_self_weight(wall)
        self.assertAlmostEqual(weight, 102.980475, places=6)
        actions = {"D": lc.Action(150.0), "L": lc.Action(200.0), "S": lc.Action(150.0),
                   "W": lc.Action(0.0, 928.57, 20.0)}
        cases = lc.generate_load_cases(actions, lc.REFERENCE_COMBINATIONS, self_weight=weight)
        batch = lc.check_load_cases(wall, cases)
        flexure = {(m.case.case_id, m.edition): next(c for c in m.resistance_checks if c.check == "P-M")
                   for m in batch.results}
        for edition, mr in (("S304-14", 1233.2), ("S304:24", 1269.26)):
            with self.subTest(edition=edition):
                for direction in ("[W+]", "[W-]"):
                    check = flexure[("R20" + direction, edition)]
                    self.assertEqual(check.status, "FAIL")
                    self.assertAlmostEqual(check.demand, 1300.0, delta=0.01)
                    self.assertAlmostEqual(check.resistance, mr, delta=0.05)
                    self.assertAlmostEqual(check.utilization, 1300.0 / mr, delta=0.0005)
                for row in ("R10", "R11", "R12", "R13"):
                    for direction in ("[W+]", "[W-]"):
                        self.assertEqual(flexure[(row + direction, edition)].status, "PASS", row)
        r20 = next(m for m in batch.results if m.case.case_id == "R20[W+]")
        self.assertAlmostEqual(r20.case.actions.p, 0.9 * (150.0 + weight), places=9)


if __name__ == "__main__":
    unittest.main()
