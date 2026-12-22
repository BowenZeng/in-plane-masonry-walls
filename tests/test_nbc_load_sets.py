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
critical effect" includes the principal loads alone. Note (4): the companion 0.5L is 1.0L for storage
occupancies in cases 3, 4 and 5, so the set is generated for a declared occupancy (final review, F15).
NBC 2015 Table 4.1.3.2.-A (read in the BC Building Code 2018, which adopts it, Division B Section 4.1,
PDF p4-5) differs in case 2 (1.0S or 0.4W) and case 3 (1.0L or 0.4W); 4.1.3.2.(3) asks for the principal
loads with the companions taken as zero, and (7) adds 0.5 to the companion L for storage areas, equipment
areas and service rooms: 1.5L in case 3, 1.0L in cases 4 and 5 (F19).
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
        # NBC 2015 Table 4.1.3.2.-A (BC Building Code 2018, PDF p4-5), ordinary occupancy: R01-R14; since G11
        # (L-1) also its Sentence (3), R15-R21: 1.25D / 0.9D with 1.5L, 1.5S or 1.4W alone, and 1.0D + 1.0E.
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
        self.assertEqual([c.combination_id for c in lc.REFERENCE_COMBINATIONS],
                         [*expected, "R25", "R26", "R27", "R28"])  # F16: LegacyTabulatedCompanions

    def test_every_preset_has_the_principal_only_minimum_axial_rows(self):
        # For each principal load the row with the least dead load and no companion (4.1.3.2.(3); 4.2.2.2):
        # 0.9D + 1.5L / 1.5S (legacy) or 1.0S (NBC) / 1.4W (legacy) or 1.0W (NBC), and 1.0D + 1.0E.
        presets = {"NBC 2025": (nbc.uls_set(conditions()), {"L": 1.5, "S": 1.0, "W": 1.0, "E": 1.0}),
                   "legacy": (nbc.legacy_set("ordinary"), {"L": 1.5, "S": 1.5, "W": 1.4, "E": 1.0}),
                   "legacy, storage": (nbc.legacy_set("storage"), {"L": 1.5, "S": 1.5, "W": 1.4, "E": 1.0})}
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


class LegacyStorageOccupancy(unittest.TestCase):
    """Final review (F15): S304-14 4.2.2.2 Note (4) (PDF p38): "The companion-load factor 0.5 for live load, L,
    shall be increased to 1.0 for storage occupancies." It applies to the companion L of cases 3, 4 and 5. Before,
    the legacy set had 1.0L only in R06 / R07 (case 3) and never asked for the occupancy.

    Hand values use the default wall: 5000 x 5000 x 190 mm, fully grouted, 5-15M at 100, 1300, 2500, 3700 and
    4900 mm, self-weight 102.980475 kN. S304-14 f'm 7.5 MPa: block 0.85 x 0.6 x 7.5 x 190 x 0.8 c = 581.4 c N;
    S304:24 f'm 9.0 MPa: 697.68 c N; at 0.4 c from the compression end. phi_s As fy = 0.85 x 200 x 400 = 68 000 N
    per bar; steel strain 0.003 (x - c)/c, yield at 0.002; untied bars in compression are not counted.
    """

    STORAGE_ROWS = {
        # case 4: (1.25D or 0.9D) + 1.4W with L; case 5: 1.0D + 1.0E with L + 0.25S; L at 1.0, not 0.5 (Note (4))
        "R22": {"D": 1.25, "L": 1.0, "W": 1.4},
        "R23": {"D": 0.9, "L": 1.0, "W": 1.4},
        "R24": {"D": 1.0, "L": 1.0, "S": 0.25, "E": 1.0},
    }

    def test_storage_adds_its_companion_rows_and_leaves_r01_to_r21_as_they_were(self):
        ordinary_rows, storage_rows = nbc.legacy_set("ordinary"), nbc.legacy_set("storage")
        common = [f"R{i:02}" for i in range(1, 22)]
        self.assertEqual([r.row_id for r in ordinary_rows], common + ["R25", "R26", "R27", "R28"])
        self.assertEqual([r.row_id for r in storage_rows], common + ["R22", "R23", "R24", "R25", "R26", "R29", "R30"])
        for rows in (ordinary_rows, storage_rows):
            self.assertEqual(vectors(rows[:21]), vectors(nbc.LEGACY_REFERENCE))
        self.assertEqual(vectors(storage_rows[21:24]), self.STORAGE_ROWS)
        self.assertEqual([r.name for r in storage_rows[21:24]],
                         ["1.25D + 1.0L + 1.4W", "0.9D + 1.0L + 1.4W", "1.0D + 1.0L + 0.25S + 1.0E"])
        for row, case in zip(storage_rows[21:24], (4, 4, 5)):
            self.assertEqual(row.tags[1], f"S304-14 4.2.2.2 case {case} with the Note (4) companion 1.0L and NBC 2015 "
                                          f"Table 4.1.3.2.-A case {case} with 4.1.3.2.(7)")
        # R01-R21 give 33 cases. R22-R24 have W or E, so two directions each; R25-R30 have neither: storage
        # 33 + 3 x 2 + 4 = 43 cases, ordinary 33 + 4 = 37.
        self.assertEqual(sum(len(nbc.expand_directions(r.factors)) for r in storage_rows), 43)
        self.assertEqual(sum(len(nbc.expand_directions(r.factors)) for r in ordinary_rows), 37)
        # The load layer has the same rows; REFERENCE_COMBINATIONS is the ordinary set only.
        self.assertEqual(lc.REFERENCE_COMBINATIONS, lc.LEGACY_COMBINATIONS("ordinary"))
        storage = lc.LEGACY_COMBINATIONS("storage")
        self.assertEqual([(c.combination_id, {k: v for k, v in c.factors.items() if v}) for c in storage],
                         [(r.row_id, {k: v for k, v in r.factors.items() if v}) for r in storage_rows])

    def test_the_occupancy_has_no_default_and_unknown_words_are_refused(self):
        for function in (nbc.legacy_set, lc.LEGACY_COMBINATIONS):
            with self.assertRaises(TypeError):
                function()  # noqa: the missing argument is the test
            for value in (None, "", "Not declared", "Storage", "storage_equipment_or_service_room"):
                with self.subTest(function=function.__name__, value=value):
                    with self.assertRaises(ValueError) as caught:
                        function(value)
                    self.assertIn("S304-14 4.2.2.2 Note (4)", str(caught.exception))

    def test_each_combination_of_the_clause_is_a_row(self):
        """The coverage that the caption and docs/load-combinations.md state. The 4.2.2.2 table by hand (PDF p38),
        companion L 0.5, or 1.0 for a storage occupancy (Note (4)). Each is a row of its own (F16), and each
        principal load also has its row without a companion."""
        for occupancy, companion_l in (("ordinary", 0.5), ("storage", 1.0)):
            table = [({"D": 1.4}, {}), ({"D": 1.0, "E": 1.0}, {"L": companion_l, "S": 0.25})]
            for dead in (1.25, 0.9):
                table += [({"D": dead, "L": 1.5}, {"S": 0.5}), ({"D": dead, "L": 1.5}, {"W": 0.4}),
                          ({"D": dead, "S": 1.5}, {"L": companion_l}), ({"D": dead, "S": 1.5}, {"W": 0.4}),
                          ({"D": dead, "W": 1.4}, {"L": companion_l}), ({"D": dead, "W": 1.4}, {"S": 0.5})]
            rows = list(vectors(nbc.legacy_set(occupancy)).values())
            self.assertEqual(len(table), 14)
            for principal, companion in table:
                with self.subTest(occupancy=occupancy, principal=principal, companion=companion):
                    self.assertEqual(rows.count({**principal, **companion}), 1)
                    self.assertIn(principal, rows)

    def test_the_load_set_text_and_the_exports_name_the_occupancy(self):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        for occupancy, other in (("ordinary", "storage"), ("storage", "ordinary")):
            with self.subTest(occupancy=occupancy):
                cases = lc.generate_load_cases({"D": lc.Action(150.0)}, lc.LEGACY_COMBINATIONS(occupancy))
                for case in cases:
                    self.assertTrue(case.provenance["load_set"].startswith(
                        f"Legacy reference set, {occupancy} occupancy (not NBC 2025): "))
                    self.assertIn(f"{occupancy} occupancy", case.provenance["row_tags"])
                self.assertEqual("(R01-R26, R29, R30)" in cases[0].provenance["load_set"], occupancy == "storage")
                self.assertIn("S304-14 4.2.2.2 and of NBC 2015 Table 4.1.3.2.-A", cases[0].provenance["load_set"])
                exported = reports.exports(lc.check_load_cases(wall, cases))["cases"].decode("utf-8")
                self.assertIn(f"Legacy reference set, {occupancy} occupancy", exported)
                self.assertNotIn(f"Legacy reference set, {other} occupancy", exported)
                self.assertEqual("R22[W+]" in exported, occupancy == "storage")
                r07 = next(case for case in cases if case.case_id == "R07")
                self.assertEqual("NBC 2015 Table 4.1.3.2.-A case 3 (companion 1.0L)" in r07.provenance["row_tags"],
                                 occupancy == "ordinary")
        self.assertIn("not for a storage occupancy or, under NBC 2015, an equipment area or service room",
                      lc.generate_load_cases({"D": lc.Action(1.0)}, lc.REFERENCE_COMBINATIONS)[0].provenance["load_set"])

    def batch(self, actions):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        weight = engine.wall_self_weight(wall)
        self.assertAlmostEqual(weight, 102.980475, places=6)
        cases = lc.generate_load_cases(actions, lc.LEGACY_COMBINATIONS("storage"), self_weight=weight)
        results = {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results}
        for (case_id, edition), member in results.items():
            if case_id[:3] not in self.STORAGE_ROWS:  # the rows without the companion 1.0L with 1.4W or 1.0E
                self.assertEqual(member.resistance_status, "PASS", (case_id, edition))
        return results

    def assert_flexure_fails(self, member, pf, mf, mr):
        check = next(c for c in member.resistance_checks if c.check == "P-M")
        self.assertAlmostEqual(member.case.actions.p, pf, delta=0.001)
        self.assertAlmostEqual(check.demand, mf, delta=0.001)
        self.assertAlmostEqual(check.resistance, mr, delta=0.05)
        self.assertAlmostEqual(check.utilization, mf / mr, delta=0.0001)
        self.assertEqual((check.status, member.resistance_status), ("FAIL", "FAIL"))

    def test_storage_wind_row_fails_a_heavily_loaded_wall_that_the_21_rows_pass(self):
        """R22, compression side. D 1400 kN (+ self-weight = 1502.980475), L 650 kN, W 1450 kN-m / 20 kN.
        R10 = 1.25D + 0.5L + 1.4W: Pf = 1878.726 + 325 = 2203.726 kN passes. R22 = 1.25D + 1.0L + 1.4W: Pf =
        1878.726 + 650 = 2528.726 kN, Mf = 1.4 x 1450 = 2030 kN-m. S304-14: only the bar at 4900 mm is in tension,
        elastic, 0.85 x 200 x 600 (4900 - c)/c N:
          581.4 c - 102 000 (4900 - c)/c = 2 528 726 -> 581.4 c^2 - 2 426 726 c - 499.8e6 = 0,
          c = (2 426 726 + sqrt(2 426 726^2 + 4 x 581.4 x 499.8e6)) / 1162.8 = 4370.6 mm.
          Block 2 541 080 N x (2500 - 1748.2) = 1910.3 kN-m; bar 600 x 529.4 / 4370.6 = 72.7 MPa, 12 354 N x 2400
          = 29.6 kN-m. Mr = 1939.9 kN-m; 2030 / 1939.9 = 1.046: FAIL.
        S304:24 (f'm 9.0) passes the row."""
        results = self.batch({"D": lc.Action(1400.0), "L": lc.Action(650.0), "W": lc.Action(0.0, 1450.0, 20.0)})
        for direction in ("[W+]", "[W-]"):
            self.assert_flexure_fails(results[("R22" + direction, "S304-14")], 2528.726, 2030.0, 1939.9)
            self.assertEqual(results[("R22" + direction, "S304:24")].resistance_status, "PASS")

    def test_storage_wind_row_fails_a_wall_that_its_live_load_lifts(self):
        """R23, both editions. D 150 kN (+ self-weight = 252.980475), L -100 kN (uplift, e.g. the back span of a
        cantilever storage floor), W 780 kN-m / 20 kN: Mf = 1.4 x 780 = 1092 kN-m. R11 = 0.9D + 0.5L + 1.4W has Pf =
        227.682 - 50 = 177.682 kN and passes. R23 = 0.9D + 1.0L + 1.4W has Pf = 227.682 - 100 = 127.682 kN. The four
        bars from 1300 mm yield, so C = 127 682 + 4 x 68 000 = 399 682 N and the bars give 68 000 x (-1200 + 0 +
        1200 + 2400) = 163.2 kN-m about the centre:
          S304-14: c = 399 682 / 581.4 = 687.4 mm (strain at 1300 mm 0.00267 > 0.002); 399 682 x (2500 - 275.0)
            = 889.3; Mr = 1052.5 kN-m; 1092 / 1052.5 = 1.038: FAIL.
          S304:24: c = 399 682 / 697.68 = 572.9 mm; 399 682 x (2500 - 229.1) = 907.6; Mr = 1070.8 kN-m;
            1092 / 1070.8 = 1.020: FAIL."""
        results = self.batch({"D": lc.Action(150.0), "L": lc.Action(-100.0), "W": lc.Action(0.0, 780.0, 20.0)})
        for direction in ("[W+]", "[W-]"):
            self.assert_flexure_fails(results[("R23" + direction, "S304-14")], 127.682, 1092.0, 1052.5)
            self.assert_flexure_fails(results[("R23" + direction, "S304:24")], 127.682, 1092.0, 1070.82)

    def test_storage_earthquake_row_fails_in_axial_compression(self):
        """R24, S304-14. D 1300 kN (+ self-weight = 1402.980475), L 700 kN, S 40 kN, E +900 kN / 300 kN-m / 20 kN.
        Pr,max = 0.80 x 0.85 x 0.6 x 7.5 x 950 000 = 2907.0 kN (10.4.1). R14 = 1.0D + 0.5L + 0.25S + 1.0E: Pf =
        1402.980 + 350 + 10 + 900 = 2662.980 kN passes. R24 = 1.0D + 1.0L + 0.25S + 1.0E: 1402.980 + 700 + 10 +
        900 = 3012.980 kN; 3012.98 / 2907.0 = 1.036: FAIL. S304:24: f'm 9.0, Pr,max = 3488.4 kN, passes."""
        results = self.batch({"D": lc.Action(1300.0), "L": lc.Action(700.0), "S": lc.Action(40.0),
                              "E": lc.Action(900.0, 300.0, 20.0)})
        failed = results[("R24[E+]", "S304-14")]
        check = next(c for c in failed.resistance_checks if c.check == "Axial compression")
        self.assertAlmostEqual(check.demand, 3012.980475, places=6)
        self.assertAlmostEqual(check.resistance, 2907.0, places=6)
        self.assertAlmostEqual(check.utilization, 1.0365, delta=0.0001)
        self.assertEqual((check.status, failed.resistance_status), ("FAIL", "FAIL"))
        self.assertTrue(failed.case.earthquake_case)
        for key in (("R24[E-]", "S304-14"), ("R24[E+]", "S304:24"), ("R24[E-]", "S304:24")):
            self.assertEqual(results[key].resistance_status, "PASS", key)


class LegacyTabulatedCompanions(unittest.TestCase):
    """Final review (F16): 1.5L + 0.5S and, for an ordinary occupancy, 1.5S + 0.5L (S304-14 4.2.2.2 cases 2 and 3,
    PDF p38) were not rows; they lay between a row without the companion and a row with 1.0S or 1.0L. A wall can
    pass both and fail the printed combination in diagonal shear, because Vr falls with Mf/(Vf dv), limited to 0.25
    to 1.0 (S304-14 10.10.2.3, PDF p81; S304:24 11.10.2.6.1, PDF p96).

    Wall 1200 x 3000 x 290 mm, partially grouted, 20 MPa units, Type S, 3-20M, dv = 0.8 x 1200 = 960 mm, D 50 kN +
    self-weight 17.339 kN: Pd = 0.9 x 67.339 = 60.605 kN. Principal load 400 kN / -60 kN-m / -31 kN, companion
    load 160 kN / +60 kN-m / -16 kN (neither lowers Pd).
      Principal load 1.5, companion c: Mf = |-90 + 60 c| kN-m, Vf = 46.5 + 16 c kN.
        c = 0:   Mf 90, Vf 46.5, Mf/(Vf dv) = 2.016 -> 1.0
        c = 0.5: Mf 60, Vf 54.5, Mf/(Vf dv) = 60 000 / (54.5 x 960) = 1.147 -> 1.0
        c = 1.0: Mf 30, Vf 62.5, Mf/(Vf dv) = 30 000 / (62.5 x 960) = 0.500
      S304-14 (gamma_g = 0.5, 10.10.2.1): face shells 41.4 mm, 600 mm grouted: Ae = 1200 x 82.8 + 600 x 207.2 =
        223 680 mm2; f'm = (10 x 174 000 + 13 x 49 680) / 223 680 = 10.666 MPa, sqrt = 3.2659;
        Vr = 0.6 x 0.5 x (0.16 (2 - r) x 3.2659 x 290 x 960 + 0.25 x 60 605) N:
        r = 1.0: 0.3 x (145 478 + 15 151) = 48.19 kN; r = 0.5: 0.3 x (218 216 + 15 151) = 70.01 kN.
      S304:24 (11.10.2.2, PDF p95): face shells 35 mm: Ae = 1200 x 70 + 600 x 220 = 216 000 mm2; f'm = (12 x
        174 000 + 15.5 x 42 000) / 216 000 = 12.681 MPa, sqrt = 3.5610; Vm = 0.6 beta sqrt(f'm) t dv gamma_g with
        beta = 0.16 (2 - r) + 0.25 Pd / (sqrt(f'm) t dv) = the same form:
        r = 1.0: 0.3 x (158 620 + 15 151) = 52.13 kN; r = 0.5: 0.3 x (237 931 + 15 151) = 75.92 kN.
      c = 0 and c = 1.0 pass (46.5 and 62.5 kN); c = 0.5 fails: 54.5 / 48.19 = 1.131 and 54.5 / 52.13 = 1.045.
    """

    PRINCIPAL, COMPANION = lc.Action(400.0, -60.0, -31.0), lc.Action(160.0, 60.0, -16.0)
    VR = {"S304-14": {1.0: 48.19, 0.5: 70.01}, "S304:24": {1.0: 52.13, 0.5: 75.92}}

    def shear(self, principal, companion, occupancy):
        wall = engine.WallInput(length=1200.0, height=3000.0, thickness=290.0, nominal_unit_strength=20.0,
                                mortar_type="Type S", wall_type="Partially grouted reinforced masonry", bar_count=3,
                                bar_size="20M", partial_grout_method="Discrete", least_clear_cell_dimension=100.0)
        actions = {"D": lc.Action(50.0), principal: self.PRINCIPAL, companion: self.COMPANION}
        cases = lc.generate_load_cases(actions, lc.LEGACY_COMBINATIONS(occupancy),
                                       self_weight=engine.wall_self_weight(wall))
        results = lc.check_load_cases(wall, cases).results
        failed = sorted({m.case.case_id for m in results if m.resistance_status != "PASS"})
        self.assertTrue(all(m.resistance_status in ("PASS", "FAIL") for m in results))
        return failed, {(m.case.case_id, m.edition): next(c for c in m.resistance_checks if c.check == "Diagonal shear")
                        for m in results}

    def assert_shear(self, checks, row, vf, ratio, status):
        for edition, resistance in self.VR.items():
            with self.subTest(row=row, edition=edition):
                check = checks[(row, edition)]
                self.assertAlmostEqual(check.demand, vf, places=9)
                self.assertAlmostEqual(check.resistance, resistance[ratio], delta=0.01)
                self.assertEqual(check.status, status)

    def test_the_rows_and_their_tags(self):
        expected = {"R25": {"D": 1.25, "L": 1.5, "S": 0.5}, "R26": {"D": 0.9, "L": 1.5, "S": 0.5},
                    "R27": {"D": 1.25, "L": 0.5, "S": 1.5}, "R28": {"D": 0.9, "L": 0.5, "S": 1.5}}
        rows = {r.row_id: r for r in nbc.legacy_set("ordinary")}
        self.assertEqual(vectors([rows[i] for i in expected]), expected)
        for row_id, source in zip(expected, ("case 2 as tabulated (companion 0.5S)",) * 2
                                  + ("case 3 as tabulated (companion 0.5L)",) * 2):
            self.assertEqual(rows[row_id].tags, ("legacy reference", f"S304-14 4.2.2.2 {source}", "ordinary occupancy"))
        self.assertEqual([rows[i].name for i in expected], ["1.25D + 1.5L + 0.5S", "0.9D + 1.5L + 0.5S",
                                                            "1.25D + 0.5L + 1.5S", "0.9D + 0.5L + 1.5S"])
        self.assertIn("principal-only row (companion load taken as zero): NBC 2015 4.1.3.2.(3)", rows["R21"].tags)

    def test_live_load_with_half_snow_fails_where_both_neighbours_pass(self):
        for occupancy in ("ordinary", "storage"):
            with self.subTest(occupancy=occupancy):
                failed, checks = self.shear("L", "S", occupancy)
                self.assertEqual(failed, ["R25", "R26"])
                for none, half, full in (("R15", "R25", "R02"), ("R16", "R26", "R03")):
                    self.assert_shear(checks, none, 46.5, 1.0, "PASS")
                    self.assert_shear(checks, half, 54.5, 1.0, "FAIL")
                    self.assert_shear(checks, full, 62.5, 0.5, "PASS")

    def test_snow_with_half_live_load_fails_where_both_neighbours_pass(self):
        failed, checks = self.shear("S", "L", "ordinary")
        self.assertEqual(failed, ["R27", "R28"])
        for none, half, full in (("R17", "R27", "R06"), ("R18", "R28", "R07")):
            self.assert_shear(checks, none, 46.5, 1.0, "PASS")
            self.assert_shear(checks, half, 54.5, 1.0, "FAIL")
            self.assert_shear(checks, full, 62.5, 0.5, "PASS")
        # Storage: the companion is 1.0L (Note (4)), so 0.5L is not required and the wall passes.
        self.assertEqual(self.shear("S", "L", "storage")[0], [])

    def test_the_companion_load_alone_may_carry_the_moment_and_shear(self):
        """F21: the principal load may be axial only. Same wall; D 50 kN / 48.4 kN-m / 32.4 kN, principal load 200 kN
        axial, companion load 0 kN / -23.8 kN-m / 18.3 kN, W 0 kN / -30.4 kN-m / 8.5 kN. 1.25D + 1.5 principal + c companion:
        Mf = 60.5 - 23.8 c, Vf = 40.5 + 18.3 c.
          c = 0.5: Mf 48.6, Vf 49.65, Mf/(Vf dv) = 48 600 / (49.65 x 960) = 1.020 -> 1.0: Vr = 48.19 kN (S304-14): FAIL.
          c = 0:   Vf 40.5 against 48.19: PASS. c = 1.0: Mf 36.7, Vf 58.8, ratio 0.650: Vr = 0.3 x (0.16 x 1.35 x 3.2659 x
            290 x 960 + 15 151) N = 63.46 kN: PASS."""
        wall = engine.WallInput(length=1200.0, height=3000.0, thickness=290.0, nominal_unit_strength=20.0,
                                mortar_type="Type S", wall_type="Partially grouted reinforced masonry", bar_count=3,
                                bar_size="20M", partial_grout_method="Discrete", least_clear_cell_dimension=100.0)
        for principal, companion, rows in (("L", "S", ("R15", "R25", "R02")), ("S", "L", ("R17", "R27", "R06"))):
            actions = {"D": lc.Action(50.0, 48.4, 32.4), principal: lc.Action(200.0),
                       companion: lc.Action(0.0, -23.8, 18.3), "W": lc.Action(0.0, -30.4, 8.5)}
            cases = lc.generate_load_cases(actions, lc.LEGACY_COMBINATIONS("ordinary"),
                                           self_weight=engine.wall_self_weight(wall))
            results = {m.case.case_id: m for m in lc.check_load_cases(wall, cases).results if m.edition == "S304-14"}
            self.assertEqual([k for k, m in results.items() if m.resistance_status != "PASS"], [rows[1]])
            for row, vf, vr in zip(rows, (40.5, 49.65, 58.8), (48.19, 48.19, 63.46)):
                with self.subTest(principal=principal, row=row):
                    check = next(c for c in results[row].resistance_checks if c.check == "Diagonal shear")
                    self.assertAlmostEqual(check.demand, vf, places=9)
                    self.assertAlmostEqual(check.resistance, vr, delta=0.01)


class LegacyRowsOfBothCodes(unittest.TestCase):
    """Final review (F19). The set holds two codes for each occupancy, written here by hand from the pages:

    S304-14 4.2.2.2 (PDF p38): companions 0.5S / 0.4W with 1.5L; 0.5L / 0.4W with 1.5S; 0.5L / 0.5S with 1.4W; 0.5L +
    0.25S with 1.0E; Note (4): 1.0L in place of 0.5L for storage occupancies.
    NBC 2015 Table 4.1.3.2.-A (BC Building Code 2018, Division B Section 4.1, PDF p4-5): 1.0S / 0.4W with 1.5L; 1.0L /
    0.4W with 1.5S; 0.5L / 0.5S with 1.4W; 0.5L + 0.25S with 1.0E. Sentence (3): the principal loads with the companions
    taken as zero. Sentence (7): companion L "increased by 0.5" for storage areas, equipment areas and service rooms:
    1.5L with 1.5S, 1.0L with 1.4W and with 1.0E. Crane loads (Table 4.1.3.2.-B) are not in the set.

    Before F19 the set had no 1.5S + 1.5L, tagged R02 / R03 "matches no supplied table", and its texts said how to leave
    out R02 / R03 and R06 / R07, which NBC 2015 asks for.
    """

    @staticmethod
    def tables(occupancy):
        """({code: rows of the code}, the principal-only rows of NBC 2015 Sentence (3)), without zero factors."""
        storage = occupancy == "storage"
        s304 = [{"D": 1.4}, {"D": 1.0, "E": 1.0, "L": 1.0 if storage else 0.5, "S": 0.25}]
        nbc2015 = [{"D": 1.4}, {"D": 1.0, "E": 1.0, "L": 1.0 if storage else 0.5, "S": 0.25}]
        alone = [{"D": 1.0, "E": 1.0}]
        for d in (1.25, 0.9):
            s304 += [{"D": d, "L": 1.5, "S": 0.5}, {"D": d, "L": 1.5, "W": 0.4},
                     {"D": d, "S": 1.5, "L": 1.0 if storage else 0.5}, {"D": d, "S": 1.5, "W": 0.4},
                     {"D": d, "W": 1.4, "L": 1.0 if storage else 0.5}, {"D": d, "W": 1.4, "S": 0.5}]
            nbc2015 += [{"D": d, "L": 1.5, "S": 1.0}, {"D": d, "L": 1.5, "W": 0.4},
                        {"D": d, "S": 1.5, "L": 1.5 if storage else 1.0}, {"D": d, "S": 1.5, "W": 0.4},
                        {"D": d, "W": 1.4, "L": 1.0 if storage else 0.5}, {"D": d, "W": 1.4, "S": 0.5}]
            alone += [{"D": d, "L": 1.5}, {"D": d, "S": 1.5}, {"D": d, "W": 1.4}]
        return {"S304-14": s304, "NBC 2015": nbc2015}, alone

    def test_the_rows_are_the_combinations_of_both_codes(self):
        """Each combination of either code is one row. No other row, but R10, R11 and R14 (0.5L) for storage, which
        S304-14 asks for in an equipment area or service room (F24, below)."""
        for occupancy, count, others in (("ordinary", 25, []), ("storage", 28, ["R10", "R11", "R14"])):
            codes, alone = self.tables(occupancy)
            rows = vectors(nbc.legacy_set(occupancy))
            self.assertEqual(len(rows), count)
            for table in (*codes.values(), alone):
                for combination in table:
                    with self.subTest(occupancy=occupancy, combination=combination):
                        self.assertEqual(list(rows.values()).count(combination), 1)
            asked = [*codes["S304-14"], *codes["NBC 2015"], *alone]
            self.assertEqual([row_id for row_id, factors in rows.items() if factors not in asked], others)

    def test_the_tag_of_a_row_names_the_codes_that_ask_for_it(self):
        for occupancy in ("ordinary", "storage"):
            codes, alone = self.tables(occupancy)
            for row in nbc.legacy_set(occupancy):
                factors = {key: value for key, value in row.factors.items() if value}
                source = row.tags[1]
                if occupancy == "storage" and row.row_id in ("R10", "R11", "R14"):
                    continue  # test_an_equipment_area_needs_the_half_live_load_rows_of_s304_14
                with self.subTest(occupancy=occupancy, row=row.row_id, tag=source):
                    self.assertEqual("S304-14 4.2.2.2" in source, factors in codes["S304-14"])
                    self.assertEqual("NBC 2015" in source, factors in codes["NBC 2015"] or factors in alone)
                    self.assertEqual("Note (4)" in source, occupancy == "storage" and factors in codes["S304-14"]
                                     and factors.get("L") == 1.0)
                    self.assertNotIn("neither code", source)
        tags = {r.row_id: r.tags[1] for r in nbc.legacy_set("storage")}
        self.assertEqual(tags["R02"], "NBC 2015 Table 4.1.3.2.-A case 2 (companion 1.0S)")
        self.assertEqual(tags["R29"], "NBC 2015 Table 4.1.3.2.-A case 3 with the 4.1.3.2.(7) companion 1.5L")

    def test_an_equipment_area_needs_the_half_live_load_rows_of_s304_14(self):
        """Final review (F24). NBC 2015 4.1.3.2.(7) (BC Building Code 2018, PDF p4) raises the companion L for equipment areas
        and service rooms too; S304-14 4.2.2.2 Note (4) (PDF p38) names storage occupancies only. Such an area needs the
        S304-14 table with 0.5L and the NBC 2015 table with + 0.5. The storage answer has all of it but 1.25D / 0.9D +
        0.5L + 1.5S, which the help and the guide leave to custom rows. R10, R11 (case 4) and R14 (case 5) are required
        there; the tag said "asked for by neither code for a storage occupancy" and no more."""
        rows = nbc.legacy_set("storage")
        have = list(vectors(rows).values())
        s304 = self.tables("ordinary")[0]["S304-14"]
        codes, alone = self.tables("storage")
        self.assertEqual([c for c in (*s304, *codes["NBC 2015"], *alone) if c not in have],
                         [{"D": 1.25, "S": 1.5, "L": 0.5}, {"D": 0.9, "S": 1.5, "L": 0.5}])
        by_id = {row.row_id: row for row in rows}
        for row_id, case in (("R10", 4), ("R11", 4), ("R14", 5)):
            with self.subTest(row=row_id):
                self.assertIn({key: value for key, value in by_id[row_id].factors.items() if value}, s304)
                self.assertEqual(by_id[row_id].tags[1],
                                 f"companion 0.5L: S304-14 4.2.2.2 case {case} for an equipment area or service room (not named "
                                 "in its Note (4)); neither code asks for it for a storage occupancy")

    def test_an_equipment_area_wall_fails_only_in_r10(self):
        """F24. Wall of LegacyTabulatedCompanions (dv 960 mm, Pd 60.605 kN), storage rows plus the two custom rows 1.25D / 0.9D
        + 0.5L + 1.5S: 43 + 2 = 45 cases. D 50 kN / 48.4 kN-m / 32.4 kN, L 0 / -23.8 kN-m / 18.3 kN, S 0 / 0 / -3 kN, W 0 /
        0.5 kN-m / 0.1 kN. 1.25D + c L + 1.4W: Mf = 60.5 - 23.8 c + 0.7, Vf = 40.5 + 18.3 c + 0.14.
          R10, c = 0.5: Mf 49.3, Vf 49.79, Mf/(Vf dv) = 49 300 / (49.79 x 960) = 1.031 -> 1.0: S304-14 Vr = 0.3 x (145 478 +
            15 151) N = 48.19 kN (10.10.2.3, PDF p81): 49.79 / 48.19 = 1.033, FAIL. S304:24: 52.13 kN, PASS.
          R19, c = 0: Vf 40.64 against 48.19 kN: PASS.
          R22, c = 1.0: Mf 37.4, Vf 58.94, ratio 37 400 / (58.94 x 960) = 0.66099: Vr = 0.3 x (0.16 x 1.33901 x 3.2659 x 290 x
            960 + 15 151) N = 0.3 x (194 794 + 15 151) N = 62.98 kN: PASS."""
        wall = engine.WallInput(length=1200.0, height=3000.0, thickness=290.0, nominal_unit_strength=20.0,
                                mortar_type="Type S", wall_type="Partially grouted reinforced masonry", bar_count=3,
                                bar_size="20M", partial_grout_method="Discrete", least_clear_cell_dimension=100.0)
        rows = [*lc.LEGACY_COMBINATIONS("storage"),
                lc.Combination("EQ1", "1.25D + 0.5L + 1.5S", {"D": 1.25, "L": 0.5, "S": 1.5}),
                lc.Combination("EQ2", "0.9D + 0.5L + 1.5S", {"D": 0.9, "L": 0.5, "S": 1.5})]
        cases = lc.generate_load_cases({"D": lc.Action(50.0, 48.4, 32.4), "L": lc.Action(0.0, -23.8, 18.3),
                                        "S": lc.Action(0.0, 0.0, -3.0), "W": lc.Action(0.0, 0.5, 0.1)}, rows,
                                       self_weight=engine.wall_self_weight(wall))
        self.assertEqual(len(cases), 45)
        results = {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results}
        self.assertEqual({key for key, m in results.items() if m.resistance_status != "PASS"},
                         {("R10[W+]", "S304-14"), ("R10[W-]", "S304-14")})
        for row, vf, vr in (("R19", 40.64, 48.19), ("R10", 49.79, 48.19), ("R22", 58.94, 62.98)):
            with self.subTest(row=row):
                check = next(c for c in results[(row + "[W+]", "S304-14")].resistance_checks if c.check == "Diagonal shear")
                self.assertAlmostEqual(check.demand, vf, places=9)
                self.assertAlmostEqual(check.resistance, vr, delta=0.01)
        self.assertIn("S304-14 4.2.2.2 case 4 for an equipment area or service room",
                      results[("R10[W+]", "S304-14")].case.provenance["row_tags"][1])

    def test_the_nbc_2015_storage_rows(self):
        rows = nbc.legacy_set("storage")[-2:]
        self.assertEqual(vectors(rows), {"R29": {"D": 1.25, "L": 1.5, "S": 1.5}, "R30": {"D": 0.9, "L": 1.5, "S": 1.5}})
        self.assertEqual([r.name for r in rows], ["1.25D + 1.5L + 1.5S", "0.9D + 1.5L + 1.5S"])
        self.assertFalse({"R29", "R30"} & {r.row_id for r in nbc.legacy_set("ordinary")})

    def storage_results(self, actions):
        """{(case, edition): member} of the default wall for a storage occupancy, D 150 kN + self-weight 102.980475."""
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        cases = lc.generate_load_cases({"D": lc.Action(150.0), **actions}, lc.LEGACY_COMBINATIONS("storage"),
                                       self_weight=engine.wall_self_weight(wall))
        self.assertEqual(len(cases), 43)
        return {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results}

    def test_a_storage_wall_passes_the_26_earlier_rows_and_fails_r30_in_flexure(self):
        """L and S each 0 kN / 430 kN-m / 5 kN (eccentric floors and roof). R30 = 0.9D + 1.5L + 1.5S: Pf = 0.9 x
        252.980475 = 227.682 kN, Mf = 1.5 x 430 + 1.5 x 430 = 1290 kN-m, Vf = 15 kN. Mr at this Pf is worked by hand in
        LegacyPrincipalOnlyRegression: 1233.2 kN-m (S304-14) and 1269.26 kN-m (S304:24). 1290 / 1233.2 = 1.046 and 1290 /
        1269.26 = 1.016: FAIL in both. The largest moment of the 26 earlier rows is R02 / R03 / R06 / R07: 1.5 x 430 +
        1.0 x 430 = 1075 kN-m, below both. R29 = 1.25D + 1.5L + 1.5S has Pf = 316.226 kN and passes:
          S304-14: 581.4 c^2 - (316 226 + 102 000) c - 132.6e6 = 0, c = 957.5 mm; block 556.7 kN x (2500 - 383.0) =
            1178.5; bar at 1300 mm 600 x 342.5 / 957.5 = 214.6 MPa, 36.5 kN x -1.2 = -43.8; + 244.8: Mr = 1379.5 kN-m."""
        results = self.storage_results({"L": lc.Action(0.0, 430.0, 5.0), "S": lc.Action(0.0, 430.0, 5.0)})
        self.assertEqual({key for key, m in results.items() if m.resistance_status != "PASS"},
                         {("R30", "S304-14"), ("R30", "S304:24")})
        for edition, mr in (("S304-14", 1233.2), ("S304:24", 1269.26)):
            member = results[("R30", edition)]
            check = next(c for c in member.resistance_checks if c.check == "P-M")
            self.assertAlmostEqual(member.case.actions.p, 227.682, delta=0.001)
            self.assertAlmostEqual(check.demand, 1290.0, places=6)
            self.assertAlmostEqual(check.resistance, mr, delta=0.05)
            self.assertEqual(check.status, "FAIL")
        r29 = next(c for c in results[("R29", "S304-14")].resistance_checks if c.check == "P-M")
        self.assertAlmostEqual(r29.resistance, 1379.5, delta=0.3)
        self.assertAlmostEqual(next(c for c in results[("R06", "S304-14")].resistance_checks if c.check == "P-M").demand,
                               1075.0, places=6)

    def test_a_storage_wall_passes_the_26_earlier_rows_and_fails_r29_in_compression(self):
        """L and S each 900 kN axial. R29 = 1.25D + 1.5L + 1.5S: Pf = 316.2256 + 1350 + 1350 = 3016.226 kN. S304-14 Pr,max =
        0.80 x 0.85 x 0.6 x 7.5 x 950 000 = 2907.0 kN (10.4.1): 3016.226 / 2907.0 = 1.0376, FAIL. R02 and R06: 316.226 +
        1350 + 900 = 2566.226 kN, PASS. R30: 227.682 + 2700 = 2927.682 kN, 1.0071, FAIL too. S304:24 (Pr,max 3488.4 kN)
        passes every row."""
        results = self.storage_results({"L": lc.Action(900.0), "S": lc.Action(900.0)})
        self.assertEqual({key for key, m in results.items() if m.resistance_status != "PASS"},
                         {("R29", "S304-14"), ("R30", "S304-14")})
        for row, pf in (("R29", 3016.226), ("R30", 2927.682), ("R02", 2566.226), ("R06", 2566.226)):
            check = next(c for c in results[(row, "S304-14")].resistance_checks if c.check == "Axial compression")
            self.assertAlmostEqual(check.demand, pf, delta=0.001)
            self.assertAlmostEqual(check.resistance, 2907.0, places=6)


class SoilInCustomRows(unittest.TestCase):
    """Final review (F17): soil in custom rows, as the legacy caption and docs/load-combinations.md say: unfactored in
    Other, at 1.5 with 1.25D (S304-14 4.2.2.2 Note (5), PDF p38) and 0.9 with 0.9D (Note (2)). The earlier text asked
    for a factored sum at 1.0, which enters the 0.9D row at 1.5.

    Default wall of LegacyStorageOccupancy, D 150 + 102.980475 kN, soil 100 kN, W 1000 kN-m / 20 kN, S304-14, row 0.9D
    + 1.4W: Mf = 1400 kN-m. Bars at 2500 / 3700 / 4900 mm yield, the bar at 1300 mm is elastic:
    581.4 c^2 - (Pf + 102 000) c - 132.6e6 = 0 (Pf in N; the steps are in LegacyPrincipalOnlyRegression).
      Soil at 0.9: Pf = 227.682 + 90 = 317.682 kN; c = (419 682 + sqrt(419 682^2 + 4 x 581.4 x 132.6e6)) / 1162.8 =
        959.5 mm; block 557.9 kN x (2500 - 383.8) = 1180.6; bar 1300: 212.9 MPa, 36.2 kN x -1.2 = -43.4; + 244.8:
        Mr = 1381.9 kN-m; 1400 / 1381.9 = 1.013: FAIL.
      Soil at 1.5: Pf = 227.682 + 150 = 377.682 kN; c = 1043.6 mm; 606.7 x 2.0826 = 1263.6; bar 1300: 147.4 MPa,
        25.1 x -1.2 = -30.1; + 244.8: Mr = 1478.3 kN-m: PASS, on axial load that Note (2) does not allow.
    """

    def test_soil_takes_the_factor_of_each_row(self):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        weight = engine.wall_self_weight(wall)
        rows = [lc.Combination("SOIL-1.25D", "1.25D + 1.5 soil + 1.4W", {"D": 1.25, "Other": 1.5, "W": 1.4}),
                lc.Combination("SOIL-0.9D", "0.9D + 0.9 soil + 1.4W", {"D": 0.9, "Other": 0.9, "W": 1.4}),
                lc.Combination("WRONG", "0.9D + 1.5 soil + 1.4W", {"D": 0.9, "Other": 1.5, "W": 1.4})]
        cases = lc.generate_load_cases({"D": lc.Action(150.0), "Other": lc.Action(100.0),
                                        "W": lc.Action(0.0, 1000.0, 20.0)}, rows, self_weight=weight)
        checks = {m.case.case_id: (m, next(c for c in m.resistance_checks if c.check == "P-M"))
                  for m in lc.check_load_cases(wall, cases).results if m.edition == "S304-14"}
        # 1.25 x 252.980475 + 150 = 466.226 kN
        for row, pf, mr, status in (("SOIL-1.25D", 466.2256, None, "PASS"), ("SOIL-0.9D", 317.6824, 1381.9, "FAIL"),
                                    ("WRONG", 377.6824, 1478.3, "PASS")):
            with self.subTest(row=row):
                member, check = checks[row + "[W+]"]
                self.assertAlmostEqual(member.case.actions.p, pf, delta=0.001)
                self.assertAlmostEqual(check.demand, 1400.0, places=6)
                if mr is not None:
                    self.assertAlmostEqual(check.resistance, mr, delta=0.2)
                self.assertEqual(check.status, status)

    def test_every_earthquake_row_needs_its_copy_without_soil(self):
        """Final review (F20): soil that is not part of the load-resisting system is left out where it counteracts (NBC
        2015 4.1.4.1.(6), BC Building Code 2018 PDF p7; NBC 2025 PDF p456). The earlier text asked for one soil-free 1.0D +
        1.0E row; case 5 also has 1.0D + 1.0E + 0.5L + 0.25S (S304-14 4.2.2.2, PDF p38).

        Default wall, D 150 + 102.980475 kN, soil 150 kN (Other), L 40 kN / 300 kN-m / 5 kN, E 1220 kN-m / 20 kN. Rows R01-R28
        of an ordinary occupancy with soil 1.4 / 1.5 / 0 / 1.0.
          Copy of R21 without soil: Pf 252.980 kN, Mf 1220 kN-m: PASS (Mr is already 1233.2 / 1269.26 at 227.682 kN).
          Copy of R14 without soil: Pf = 252.980 + 0.5 x 40 = 272.980 kN, Mf = 1220 + 0.5 x 300 = 1370 kN-m.
            S304-14: 581.4 c^2 - (272 980 + 102 000) c - 132.6e6 = 0, c = (374 980 + 670 063) / 1162.8 = 898.7 mm; block
              522.5 kN x (2500 - 359.5) = 1118.4; bar at 1300 mm 600 x 401.3 / 898.7 = 267.9 MPa, 45.5 kN x -1.2 = -54.7;
              + 244.8: Mr = 1308.6 kN-m; 1370 / 1308.6 = 1.047: FAIL.
            S304:24: 697.68 c^2 - 374 980 c - 132.6e6 = 0, c = 780.9 mm; block 544.8 kN x (2500 - 312.4) = 1191.8; bar at
              1300 mm 398.9 MPa, 67.8 kN x -1.2 = -81.4; + 244.8: Mr = 1355.2 kN-m; 1370 / 1355.2 = 1.011: FAIL.
          R14 with the soil: Pf = 422.980 kN, PASS, on axial load that the clause does not allow."""
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        soil = {1.4: 1.4, 1.25: 1.5, 0.9: 0.0, 1.0: 1.0}
        rows = [lc.Combination(c.combination_id, c.name, {**c.factors, "Other": soil[c.factors["D"]]})
                for c in lc.LEGACY_COMBINATIONS("ordinary")]
        copies = [lc.Combination(c.combination_id + "-NO-SOIL", c.name, dict(c.factors))
                  for c in lc.LEGACY_COMBINATIONS("ordinary") if c.factors["D"] == 1.0]
        self.assertEqual([c.combination_id for c in copies], ["R14-NO-SOIL", "R21-NO-SOIL"])
        actions = {"D": lc.Action(150.0), "Other": lc.Action(150.0), "L": lc.Action(40.0, 300.0, 5.0),
                   "E": lc.Action(0.0, 1220.0, 20.0)}

        def failed(definitions):
            cases = lc.generate_load_cases(actions, definitions, self_weight=engine.wall_self_weight(wall))
            return {(m.case.case_id, m.edition): m for m in lc.check_load_cases(wall, cases).results
                    if m.resistance_status != "PASS"}

        self.assertEqual(failed(rows + copies[1:]), {})
        results = failed(rows + copies)
        self.assertEqual(set(results), {("R14-NO-SOIL[E+]", "S304-14"), ("R14-NO-SOIL[E+]", "S304:24")})
        for edition, mr in (("S304-14", 1308.6), ("S304:24", 1355.2)):
            member = results[("R14-NO-SOIL[E+]", edition)]
            check = next(c for c in member.resistance_checks if c.check == "P-M")
            self.assertAlmostEqual(member.case.actions.p, 272.980475, places=6)
            self.assertAlmostEqual(check.demand, 1370.0, places=6)
            self.assertAlmostEqual(check.resistance, mr, delta=0.1)
            self.assertEqual((check.status, member.resistance_status), ("FAIL", "FAIL"))


if __name__ == "__main__":
    unittest.main()
