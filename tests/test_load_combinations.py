"""Independent arithmetic and end-to-end invariants for the batch layer."""
from dataclasses import replace
import csv
import io
import math
import unittest

import in_plane_engine as engine
import load_combinations as lc
import batch_reporting as reports


def wall_input(**values):
    """WP4: fixtures declare the 190 mm unit's least clear cell (no engine default).
    G11 (loads M-2): and the direct-row dead-load basis D_cnt = 150 kN (no default)."""
    values.setdefault("least_clear_cell_dimension", 100.0)
    values.setdefault("unfactored_dead_load_above", 150.0)
    return engine.WallInput(**values)


class CombinationTests(unittest.TestCase):
    def test_reference_earthquake_factor_includes_axial_and_both_directions(self):
        cases = lc.generate_load_cases(
            {"D": lc.Action(100, 10, 2), "L": lc.Action(20, 8, 4),
             "S": lc.Action(40, 12, 8), "E": lc.Action(200, -50, -30)},
            [next(c for c in lc.REFERENCE_COMBINATIONS if c.combination_id == "R14")], self_weight=10)
        self.assertEqual([c.case_id for c in cases], ["R14[E+]", "R14[E-]"])
        self.assertEqual(cases[0].actions, lc.Action(330, -33, -24))
        self.assertEqual(cases[1].actions, lc.Action(-70, 67, 36))
        self.assertEqual(cases[0].dead_load_for_pd, 110)

    def test_wind_reversal_preserves_cancellation_before_absolute_value(self):
        cases = lc.generate_load_cases({"D": lc.Action(100, 60, 20), "W": lc.Action(200, -60, -20)},
                                       [lc.Combination("DW", "D +/- W", {"D": 1, "W": 1})])
        self.assertEqual(cases[0].actions, lc.Action(300, 0, 0))
        self.assertEqual(cases[1].actions, lc.Action(-100, 120, 40))

    def test_custom_wind_earthquake_gets_four_complete_vector_pairings(self):
        cases = lc.generate_load_cases({"D": lc.Action(40, -5, 8), "W": lc.Action(10, 20, -4),
                                        "E": lc.Action(-12, 8, 6), "Other": lc.Action(3, 2, 1)},
                                       [lc.Combination("CUSTOM", "Project formula", {"D": 1, "W": 2, "E": 0.5, "Other": 3})])
        expected = [(63, 45, 6), (75, 37, 0), (23, -35, 22), (35, -43, 16)]
        self.assertEqual([(c.actions.p, c.actions.m, c.actions.v) for c in cases], expected)
        self.assertEqual(len({c.case_id for c in cases}), 4)

    def test_reference_set_expands_to_37_cases_and_ids_survive_reordering(self):
        # WP1 / G11 (L-1): the legacy set has 14 rows (23 cases) plus the principal-only
        # rows R15-R21 (4 single cases + 3 W/E rows x 2 = 10 cases) and R25-R28 (F16: 1.5L with
        # 0.5S and 1.5S with 0.5L, no W or E, 4 cases): 37 cases for the base load types; the
        # NBC 2025 set of the ordinary fixture (one L, one S, no parts) has 33.
        # C02: every non-zero contribution must be applied by an enabled row, so
        # the legacy set gets D, L, S, W, E and the NBC run also H.
        actions = {key: lc.Action(1, 2, 3) for key in ("D", "L", "S", "W", "E")}
        forward = lc.generate_load_cases(actions, lc.REFERENCE_COMBINATIONS)
        backward = lc.generate_load_cases(actions, tuple(reversed(lc.REFERENCE_COMBINATIONS)))
        self.assertEqual(len(forward), 37)
        self.assertFalse(any(c.error for c in forward))
        self.assertEqual({c.case_id: c.actions for c in forward}, {c.case_id: c.actions for c in backward})
        conditions = lc.nbc.LoadConditions("Normal", True, "ordinary", "included_in_L", "none")
        nbc_cases = lc.generate_load_cases(actions | {"H": lc.Action(1, 2, 3)},
                                           lc.NBC2025_COMBINATIONS(conditions), conditions=conditions)
        self.assertEqual(len(nbc_cases), 33)
        self.assertFalse(any(c.error for c in nbc_cases))

    def test_self_weight_is_included_once_with_same_dead_basis_for_pd(self):
        wall = wall_input()
        weight = engine.wall_self_weight(wall)
        definitions = [lc.Combination("D14", "1.4D", {"D": 1.4}), lc.Combination("D09", ".9D", {"D": .9})]
        added = lc.generate_load_cases({"D": lc.Action(150, 0, 0)}, definitions, self_weight=weight)
        included = lc.generate_load_cases({"D": lc.Action(150 + weight, 0, 0)}, definitions,
                                         self_weight=weight, self_weight_treatment=lc.SELF_WEIGHT_INCLUDED)
        for a, b in zip(added, included):
            self.assertEqual(a.actions, b.actions)
        results = lc.check_load_cases(wall, added).results
        for r in results:
            self.assertAlmostEqual(r.result.pd, .9 * (150 + weight))
            self.assertAlmostEqual(r.result.wall.factored_axial, r.case.actions.p)
            self.assertAlmostEqual(r.result.self_weight, weight)

    def test_stack_joint_actions_use_factors_and_signs_and_missing_is_not_zero(self):
        definition = [lc.Combination("DW", "D+W", {"D": 1.25, "W": 1.4})]
        cases = lc.generate_load_cases({"D": lc.Action(10, 0, 0, 8), "W": lc.Action(0, 0, 1, -5)}, definition)
        self.assertEqual([c.actions.stack_v for c in cases], [3, 17])
        missing = lc.generate_load_cases({"D": lc.Action(10, 0, 0), "W": lc.Action(0, 0, 1, -5)}, definition)
        self.assertIsNone(missing[0].actions.stack_v)

    def test_invalid_formula_is_visible_and_does_not_suppress_valid_formula(self):
        cases = lc.generate_load_cases({"D": lc.Action(100)},
                                       [lc.Combination("BAD", "bad", {"D": math.nan}), lc.REFERENCE_COMBINATIONS[0]])
        batch = lc.check_load_cases(wall_input(), cases)
        self.assertEqual([r.resistance_status for r in batch.results], ["INVALID", "INVALID", "PASS", "PASS"])
        self.assertFalse(batch.all_ip_pass)

    def test_duplicate_formula_ids_and_unknown_load_factors_are_rejected(self):
        definitions = [lc.Combination("X", "first", {"D": 1}), lc.Combination("X", "second", {"W": 1})]
        self.assertTrue(all(c.error for c in lc.generate_load_cases({}, definitions)))
        self.assertTrue(lc.generate_load_cases({}, [lc.Combination("Z", "unknown", {"Rain": 1})])[0].error)

    def test_invalid_contribution_only_blocks_formulas_that_use_it(self):
        rows = [{"Load": key, "P (kN)": 0, "M (kN-m)": 0, "V (kN)": 0} for key in lc.LOAD_TYPES]
        rows[3]["M (kN-m)"] = "invalid"
        cases = lc.generate_load_cases(lc.contributions_from_rows(rows),
                                       [lc.REFERENCE_COMBINATIONS[0], lc.REFERENCE_COMBINATIONS[3]])
        self.assertFalse(cases[0].error)
        self.assertTrue(cases[1].error)


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.wall = wall_input()
        # WP2: direct cases declare their signed lateral axial load (here none);
        # Pd = 0.9 (D 150 kN + self-weight) from the wall's dead-load basis.
        self.case = lc.LoadCase("C1", "Low demand", lc.Action(200, 50, 20), lateral_axial=0.0)

    def test_default_single_case_matches_existing_engine_in_both_editions(self):
        case = replace(self.case, actions=lc.Action(200, 1000, 200))
        # G8 (A6, F-045 reversed): a blank Auc/Ae is computed by the engine; the engine default is None too.
        supplement = lc.review_supplement(self.wall, case, lc.CaseSupplement())
        batch = lc.check_load_cases(self.wall, [case], {case.case_id: supplement})
        weight = engine.wall_self_weight(self.wall)
        for member in batch.results:
            self.assertAlmostEqual(member.result.pd, .9 * (150 + weight))
            expected = engine.calculate_wall(replace(self.wall, edition=member.edition,
                                                     dead_load_compression=member.result.pd,
                                                     pd_basis=member.result.pd_basis))
            self.assertEqual(member.result, expected)

    def test_generated_direct_and_standalone_agree_and_signed_actions_survive(self):
        generated = lc.generate_load_cases({"D": lc.Action(150, 20, 5), "W": lc.Action(-10, -300, -50)},
                                           [lc.REFERENCE_COMBINATIONS[9]], self_weight=engine.wall_self_weight(self.wall))
        direct = lc.factored_cases_from_rows(lc.direct_rows_from_cases(generated), section="Base", load_basis="Same basis")
        gen_results = lc.check_load_cases(self.wall, generated).results
        direct_results = lc.check_load_cases(self.wall, direct).results
        for a, b in zip(gen_results, direct_results):
            self.assertEqual(a.result, b.result)
            # WP2: Pd_case = 0.9 D_cnt + min(0, N_lat); W axial -10 kN x 1.4 in R10.
            self.assertAlmostEqual(a.case.pd_case, .9 * a.case.dead_load_for_pd + min(0, a.case.lateral_axial))
            standalone = engine.calculate_wall(replace(self.wall, edition=a.edition,
                factored_axial=a.case.actions.p, factored_moment=abs(a.case.actions.m), factored_shear=abs(a.case.actions.v),
                dead_load_compression=a.case.pd_case, pd_basis=a.case.pd_basis,
                uncracked_area_fraction=None))
            self.assertEqual(a.result, standalone)
        self.assertLess(generated[0].actions.m, 0)

    def test_direct_pf_is_not_increased_by_self_weight_or_refactored(self):
        result = lc.check_load_cases(self.wall, [self.case]).results[0].result
        self.assertEqual(result.wall.factored_axial, 200)
        self.assertAlmostEqual(result.pd, .9 * (150 + result.self_weight))

    def test_each_case_recomputes_demand_dependent_resistances(self):
        # WP2: the uplift case declares its tensile lateral axial load, which reduces its Pd.
        cases = [self.case, replace(self.case, case_id="OTHER", actions=lc.Action(-100, 500, 150), lateral_axial=-300.0)]
        batch = lc.check_load_cases(self.wall, cases)
        a, b = batch.results[1].result, batch.results[3].result
        self.assertNotEqual(a.moment_resistance, b.moment_resistance)
        self.assertNotEqual(a.shear.resistance, b.shear.resistance)
        self.assertNotEqual(a.sliding.resistance, b.sliding.resistance)

    def test_different_cases_govern_flexure_and_shear_and_any_failure_counts(self):
        cases = [replace(self.case, case_id="M", actions=lc.Action(200, 2000, 1)),
                 replace(self.case, case_id="V", actions=lc.Action(200, 1, 300))]
        batch = lc.check_load_cases(self.wall, cases)
        for edition in lc.EDITIONS:
            by_check = {g.check: g for g in batch.governing if g.edition == edition}
            self.assertEqual(by_check["P-M"].case_ids, ("M",))
            self.assertEqual(by_check["Diagonal shear"].case_ids, ("V",))
        self.assertFalse(batch.all_ip_pass)

    def test_invalid_duplicate_and_nonfinite_cases_do_not_abort_valid_cases(self):
        cases = [self.case, replace(self.case, case_id="DUP"), replace(self.case, case_id="DUP"),
                 replace(self.case, case_id="NAN", actions=lc.Action(math.nan))]
        batch = lc.check_load_cases(self.wall, cases)
        self.assertEqual(batch.results[0].resistance_status, "PASS")
        self.assertTrue(all(r.resistance_status == "INVALID" for r in batch.results[2:]))
        self.assertFalse(batch.all_ip_pass)

    def test_direct_rows_declare_the_earthquake_case(self):
        # WP3: a direct row records whether it is an earthquake case; copying keeps the flag.
        # G9 (L-3, M-1, UI M-2; register I-22): the flag is a case label only. On a wall declared outside
        # the SFRS the seismic items follow the site hazard, the same in the E and W rows: Seismic Category
        # SC2 (below SC3, 17.4.5.1, S304:24 PDF p135) gives no seismic item but the stated basis; SC3 gives
        # the 17.4.5.1 minimum in both rows (no horizontal steel: rho_h = 0 < 0.067 %, BLOCKED).
        wall = replace(self.wall, sfrs_wall=False, wall_role="loadbearing_shear_wall")
        rows = [{"Case ID": "E1", "P (kN)": 200, "M (kN-m)": 50, "V (kN)": 20, lc.NLAT_COLUMN: 0, lc.EQ_COLUMN: True},
                {"Case ID": "W1", "P (kN)": 200, "M (kN-m)": 50, "V (kN)": 20, lc.NLAT_COLUMN: 0}]
        cases = lc.factored_cases_from_rows(rows, section="Base", load_basis="Analysis")
        self.assertEqual([c.earthquake_case for c in cases], [True, False])
        self.assertEqual([r[lc.EQ_COLUMN] for r in lc.direct_rows_from_cases(cases)], [True, False])

        def seismic_items(category):
            batch = lc.check_load_cases(replace(wall, seismic_category=category), cases, editions=("S304:24",))
            return {m.case.case_id: [(c.check_id, reports.check_status(c)) for c in m.result.checks
                                     if c.check_id.startswith("ip.seismic")] for m in batch.results}

        low = seismic_items("SC2")
        self.assertEqual(low["E1"], [("ip.seismic_basis_declared", "PASS")])
        self.assertEqual(low["E1"], low["W1"])
        high = seismic_items("SC3")
        self.assertIn(("ip.seismic_minimum_horizontal_steel", "BLOCKED"), high["E1"])
        self.assertEqual(high["E1"], high["W1"])
        self.assertNotIn("ip.seismic_provisions_not_evaluated", [check_id for check_id, _ in high["E1"]])
        missing = seismic_items(None)
        self.assertEqual(missing["W1"], [("ip.seismic_basis_declared", "INCOMPLETE")])

    def test_editor_flags_are_parsed_strictly(self):
        # G9 (L-5): Enabled and the earthquake flag accept bool, numpy.bool_, 0 / 1 and "true" / "false"
        # text; blank uses the default; anything else makes the row INVALID instead of a silent default.
        import numpy as np

        def row(**flags):
            return {"Case ID": "R", "P (kN)": 200, "M (kN-m)": 50, "V (kN)": 20, lc.NLAT_COLUMN: 0, **flags}

        accepted = ((True, True), (False, False), (np.bool_(True), True), (np.bool_(False), False),
                    (1, True), (0, False), (np.int64(1), True), (1.0, True), ("TRUE", True), (" false ", False))
        for value, expected in accepted:
            with self.subTest(value=value):
                case = lc.factored_cases_from_rows([row(**{lc.EQ_COLUMN: value, "Enabled": value})],
                                                   section="Base", load_basis="Analysis")[0]
                self.assertEqual(case.error, "")
                self.assertIs(case.earthquake_case, expected)
                self.assertIs(case.enabled, expected)
        blank = lc.factored_cases_from_rows([row(**{lc.EQ_COLUMN: None, "Enabled": math.nan})],
                                            section="Base", load_basis="Analysis")[0]
        self.assertEqual((blank.error, blank.earthquake_case, blank.enabled), ("", False, True))
        # G9 review: empty or whitespace text and pandas.NA (a nullable-boolean editor column) are blank
        # too, as the docstring says (17d7691 made those rows INVALID).
        import pandas as pd
        for value in ("", "   ", pd.NA, np.float32("nan")):
            with self.subTest(blank=value):
                blank = lc.factored_cases_from_rows([row(**{lc.EQ_COLUMN: value, "Enabled": value})],
                                                    section="Base", load_basis="Analysis")[0]
                self.assertEqual((blank.error, blank.earthquake_case, blank.enabled), ("", False, True))
        for value in (2, -1, 0.5, "yes", "1", [], math.inf):
            for column in (lc.EQ_COLUMN, "Enabled"):
                with self.subTest(value=value, column=column):
                    case = lc.factored_cases_from_rows([row(**{column: value})], section="Base",
                                                       load_basis="Analysis")[0]
                    self.assertIn(f"{column} must be true or false", case.error)
                    self.assertTrue(case.enabled)  # an invalid row stays in the evaluated batch
        combination = {"Combination ID": "C", "Name": "C", **{key: 1.0 for key in lc.BASE_TYPES}}
        self.assertIs(lc.combinations_from_rows([dict(combination, Enabled=np.bool_(False))])[0].enabled, False)
        bad = lc.combinations_from_rows([dict(combination, Enabled="maybe")])[0]
        self.assertIn("Enabled must be true or false", bad.error)

    def test_malformed_editor_row_is_retained_and_blank_is_not_zero(self):
        rows = [{"Case ID": "bad", "P (kN)": "abc", "M (kN-m)": 0, "V (kN)": 0},
                {"Case ID": "blank", "P (kN)": 0, "M (kN-m)": None, "V (kN)": 0},
                {"Case ID": "good", "P (kN)": 200, "M (kN-m)": 0, "V (kN)": 0}]
        cases = lc.factored_cases_from_rows(rows, section="Base", load_basis="External analysis")
        self.assertEqual([bool(c.error) for c in cases], [True, True, False])
        self.assertEqual(len(lc.check_load_cases(self.wall, cases).results), 6)

    def test_axial_overload_has_no_fake_zero_pm_utilization(self):
        case = replace(self.case, actions=lc.Action(10000, 0, 0))
        batch = lc.check_load_cases(self.wall, [case, replace(self.case, case_id="OK")])
        member = batch.results[0]
        pm = next(c for c in member.resistance_checks if c.check == "P-M")
        self.assertEqual(member.resistance_status, "FAIL")
        self.assertIsNone(pm.utilization)
        self.assertEqual(pm.status, "FAIL")
        self.assertIn(case.case_id, next(g for g in batch.governing if g.check == "P-M").unranked_case_ids)

    def test_zero_resistance_positive_demand_is_infinite_failure(self):
        wall = replace(self.wall, vertical_bars_developed_at_base=False)
        # WP2: zero clamping comes from a case Pd below zero (uplift 300 kN > 0.9 D_cnt).
        case = replace(self.case, actions=lc.Action(-10, 0, 1), lateral_axial=-300.0)
        batch = lc.check_load_cases(wall, [case])
        sliding = next(c for c in batch.results[0].resistance_checks if c.check == "Sliding")
        self.assertTrue(math.isinf(sliding.utilization))
        self.assertEqual(sliding.status, "FAIL")
        self.assertEqual(next(g for g in batch.governing if g.check == "Sliding").case_ids, ("C1",))

    def test_missing_stack_demand_is_incomplete_and_never_all_pass(self):
        wall = replace(self.wall, bond_pattern="Stack pattern", stack_joint_area=200)
        batch = lc.check_load_cases(wall, [self.case])
        self.assertEqual(batch.results[0].resistance_status, "INCOMPLETE")
        self.assertFalse(batch.all_ip_pass)

    def test_missing_oop_keeps_ip_results_but_additional_checks_outstanding(self):
        batch = lc.check_load_cases(self.wall, [self.case])
        self.assertTrue(batch.all_ip_pass)
        self.assertEqual(batch.results[0].additional_status, "OUTSTANDING")
        self.assertIsNone(batch.results[0].result.stability.combined_utilization)

    def test_interaction_screen_limit_is_one(self):
        """G13 (mutant G12-03): the linear screen (10.9.3 form; textbook Eq. 7.12) passes only at a sum <= 1.0.
        P 300 / M 300 / V 20 kN, S304-14: P-M utilization 300 / 1353.0735 = 0.221717 (as below). Linked OOP
        utilization 0.78: 0.221717 + 0.78 = 1.001717 > 1, BLOCKED; 0.77: 0.991717 <= 1, PASS."""
        case = replace(self.case, actions=lc.Action(300, 300, 20))
        for oop, expected in ((0.78, "BLOCKED"), (0.77, "PASS")):
            with self.subTest(oop=oop):
                supplement = lc.review_supplement(self.wall, case, lc.CaseSupplement(oop={
                    "S304-14": lc.LinkedOOP(oop, True), "S304:24": lc.LinkedOOP(.10, True)}))
                s14 = lc.check_load_cases(self.wall, [case], {"C1": supplement}).results[0].result
                self.assertAlmostEqual(s14.stability.combined_utilization, 300 / 1353.0735 + oop, places=6)
                screen = next(c for c in s14.checks if c.check_id == "ip.conservative_major_minor_interaction_screen")
                self.assertEqual(reports.check_status(screen), expected)

    def test_oop_items_are_code_limits_with_their_own_column(self):
        """G12 (BXV-1; register I-38): the 10.8 / 11.8 items (S304-14 PDF p79, S304:24 PDF p94) reach the
        blocked-code-limit list, which keeps the banner from reading green, and the case row's own column.

        P 300 / M 300 / V 20 kN (Pf 300 >= Pd = 0.9 (150 + 102.98) = 227.68 kN). Mr(Pf) = 1353.07 kN-m (S304-14,
        engine, unchanged by G12): P-M utilization 300 / 1353.07 = 0.2217. With a linked OOP utilization of 0.95
        the linear screen (10.9.3 form; textbook Eq. 7.12) reads 0.2217 + 0.95 = 1.172 > 1: not shown, BLOCKED
        (PR #1: a diagnostic no top-line status counted). S304:24 with a failed linked stability check: BLOCKED.
        No linked result: INCOMPLETE. 0.10 with stability: PASS and no row."""
        oop_items = set(reports.OOP_INTERACTION_CHECK_IDS)
        case = replace(self.case, actions=lc.Action(300, 300, 20))

        def oop_limits(batch):
            titles = {"Concurrent minor-axis/OOP check supplied", "Weak-axis slenderness and stability",
                      "Conservative major/minor interaction screen"}
            return {(r["Edition"], r["Check"]): r["Status"] for r in reports.blocked_code_limits(batch)
                    if r["Check"] in titles}

        missing = lc.check_load_cases(self.wall, [case])
        self.assertEqual(oop_limits(missing), {("S304-14", "Concurrent minor-axis/OOP check supplied"): "INCOMPLETE",
                                               ("S304:24", "Concurrent minor-axis/OOP check supplied"): "INCOMPLETE"})
        self.assertEqual({row["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] for row in reports.result_rows(missing)},
                         {"INCOMPLETE"})
        self.assertFalse([r for r in reports.outstanding_items(missing) if "OOP" in r["Check"]])
        self.assertTrue(all(c.kind == "numeric" for m in missing.results for c in m.result.checks
                            if c.check_id in oop_items))
        supplement = lc.review_supplement(self.wall, case, lc.CaseSupplement(oop={
            "S304-14": lc.LinkedOOP(.95, True), "S304:24": lc.LinkedOOP(.10, False)}))
        failed = lc.check_load_cases(self.wall, [case], {"C1": supplement})
        s14 = failed.results[0].result
        self.assertAlmostEqual(s14.pm_utilization, 300 / 1353.0735, places=6)
        self.assertAlmostEqual(s14.stability.combined_utilization, 1.1717, places=4)
        screen = next(c for c in s14.checks if c.check_id == "ip.conservative_major_minor_interaction_screen")
        self.assertIn("1.172 > 1.000: 10.8 (c) is not shown by the linear screen", screen.detail)
        # G12 review: a reinforced wall cites 10.8 alone (S304-14 PDF p79; 7.8 is the unreinforced clause).
        self.assertEqual(screen.clause, "10.8; 10.9.3 form")
        self.assertEqual(oop_limits(failed), {("S304-14", "Conservative major/minor interaction screen"): "BLOCKED",
                                              ("S304:24", "Weak-axis slenderness and stability"): "BLOCKED"})
        self.assertEqual([row["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] for row in reports.result_rows(failed)],
                         ["BLOCKED", "BLOCKED"])
        self.assertTrue(failed.all_ip_pass)   # the IP resistance status stays the in-plane checks
        passing = lc.review_supplement(self.wall, case, lc.CaseSupplement(oop={
            "S304-14": lc.LinkedOOP(.10, True), "S304:24": lc.LinkedOOP(.10, True)}))
        clear = lc.check_load_cases(self.wall, [case], {"C1": passing})
        self.assertEqual(oop_limits(clear), {})
        self.assertEqual({row["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] for row in reports.result_rows(clear)}, {"PASS"})

    def test_oop_is_specific_to_case_and_edition_and_stale_on_changed_actions(self):
        supplement = lc.review_supplement(self.wall, self.case, lc.CaseSupplement(oop={
            "S304-14": lc.LinkedOOP(.1, True), "S304:24": lc.LinkedOOP(.3, False)}))
        cases = [self.case, replace(self.case, case_id="C2")]
        batch = lc.check_load_cases(self.wall, cases, {"C1": supplement})
        self.assertAlmostEqual(batch.results[0].result.stability.combined_utilization - batch.results[0].result.pm_utilization, .1)
        self.assertAlmostEqual(batch.results[1].result.stability.combined_utilization - batch.results[1].result.pm_utilization, .3)
        self.assertFalse(batch.results[1].result.stability.oop_stability_passed)
        self.assertIsNone(batch.results[2].result.stability.combined_utilization)
        changed = replace(self.case, actions=lc.Action(201, 50, 20))
        stale = lc.check_load_cases(self.wall, [changed], {"C1": supplement}).results[0]
        self.assertEqual(stale.supplement_status, "STALE")
        self.assertEqual(stale.resistance_status, "PASS")
        self.assertIsNone(stale.result.stability.combined_utilization)

    def test_pd_override_and_uncracked_credit_are_case_specific_and_require_review(self):
        # G8 (A6, ER-11, ND-M4): C1 enters Auc/Ae = 0.75 (712 500 mm2 of Ae = 5000 x 190 = 950 000) and confirms
        # it; OTHER enters nothing, so the engine computes Auc from its Pf = 200 kN and Mf = 50 kN-m.
        # G8 review: the reinforced section has no net tension with the bars ignored (10.10.5 Note 1; masonry
        # tension neglected, 10.2.4 PDF p73): (Pf/Ae) S = 200 000 / 950 000 x 190 x 5000^2 / 6 = 0.21053 x
        # 791.667e6 N-mm = 166.67 kN-m >= Mf = 50 kN-m, so Auc = Ae = 950 000 mm2 (was 152 634 mm2, c at Mr(Pf)).
        wall = replace(self.wall, sliding_plane="Between masonry courses")
        supplement = lc.review_supplement(wall, self.case, lc.CaseSupplement(pd_override=10, pd_override_source="Analysis X",
                                                                             uncracked_area_fraction=.75,
                                                                             uncracked_area_confirmed=True))
        cases = [self.case, replace(self.case, case_id="OTHER")]
        members = lc.check_load_cases(wall, cases, {"C1": supplement}).results
        self.assertEqual(members[0].result.pd, 10)
        self.assertAlmostEqual(members[0].result.sliding.uncracked_area, 712_500.0, places=6)
        self.assertTrue(members[0].result.wall.uncracked_area_confirmed)
        self.assertAlmostEqual(members[2].result.sliding.uncracked_area, 950_000.0, delta=0.5)
        self.assertIsNone(members[2].result.wall.uncracked_area_fraction)
        self.assertFalse(members[2].result.wall.uncracked_area_confirmed)
        changed_wall = replace(wall, length=5100)
        stale = lc.check_load_cases(changed_wall, cases, {"C1": supplement}).results[0]
        self.assertEqual(stale.resistance_status, "INCOMPLETE")
        # G13 (mutant LC-37): nothing of a stale supplement reaches the engine. Between courses a stale Auc
        # entry withholds the result (above); at the support joint the case is calculated, and the engine input
        # carries no Auc entry, no confirmation and no linked OOP result of the stale supplement.
        support = lc.review_supplement(self.wall, self.case, lc.CaseSupplement(
            uncracked_area_fraction=.10, uncracked_area_confirmed=True, oop={"S304-14": lc.LinkedOOP(.1, True)}))
        moved = replace(self.case, actions=lc.Action(201, 50, 20))
        stale_support = lc.check_load_cases(self.wall, [moved], {"C1": support}).results[0]
        self.assertEqual(stale_support.supplement_status, "STALE")
        self.assertIsNone(stale_support.result.wall.uncracked_area_fraction)
        self.assertFalse(stale_support.result.wall.uncracked_area_confirmed)
        self.assertFalse(stale_support.result.wall.oop_check_provided)
        renewed = lc.review_supplement(changed_wall, self.case, supplement)
        self.assertIsNotNone(lc.check_load_cases(changed_wall, [self.case], {"C1": renewed}).results[0].result)

    def test_case_auc_entry_above_the_computed_value_is_capped_until_confirmed(self):
        # G8 (ER-11, ND-M4). Between courses, C1 at Pf 200, Mf 600, Vf 20 (G8 review: Mf 600 instead of 50, so
        # that the section has net tension: (Pf/Ae) S = 166.67 kN-m < 600 kN-m, see the test above; at Mf 50 the
        # computed Auc is Ae and the entry below it is used). Cracked: Auc = Ae within c at Mr(Pf), which
        # depends on Pf only. S304-14 (f'm 7.5, beta1 0.8, bar at 1300 mm elastic): 581.4 c - 102 000 (1300 -
        # c)/c - 204 000 = 200 000 -> c = 803.34 mm, Auc = 803.34 x 190 = 152 634 mm2. S304:24 (f'm 9 MPa):
        # 697.68 c - 4 x 68 000 = 200 000 with the bar at 1300 mm yielding (0.003 x 623.5 / 676.5 = 0.00276 >
        # 0.002) -> c = 472 000 / 697.68 = 676.53 mm, Auc = 676.53 x 190 = 128 540 mm2. An unconfirmed entry
        # of 0.75 Ae = 712 500 mm2 is not used.
        wall = replace(self.wall, sliding_plane="Between masonry courses")
        case = replace(self.case, actions=lc.Action(200, 600, 20))
        entry = lc.review_supplement(wall, case, lc.CaseSupplement(uncracked_area_fraction=.75))
        s14, s24 = lc.check_load_cases(wall, [case], {"C1": entry}).results
        self.assertEqual(s14.supplement_status, "Reviewed")
        for member, computed in ((s14, 152_634.4), (s24, 128_540.3)):
            self.assertAlmostEqual(member.result.sliding.uncracked_area, computed, delta=0.5)
            item = next(c for c in member.result.checks if c.check_id == "ip.uncracked_area_above_computed")
            self.assertEqual(reports.check_status(item), "BLOCKED")
            self.assertEqual(member.additional_status, "OUTSTANDING")
        # The confirmation without an entered fraction is not a supplied input; Auc stays computed.
        bare = lc.CaseSupplement(uncracked_area_confirmed=True)
        member = lc.check_load_cases(wall, [case], {"C1": bare}).results[0]
        self.assertEqual(member.supplement_status, "Not supplied")
        self.assertAlmostEqual(member.result.sliding.uncracked_area, 152_634.4, delta=0.5)
        # A stale supplement is not used: the case is INCOMPLETE until reviewed again (PR #1 rule kept).
        confirmed = lc.review_supplement(wall, case, replace(entry, uncracked_area_confirmed=True))
        stale = lc.check_load_cases(replace(wall, length=5100), [case], {"C1": confirmed}).results[0]
        self.assertEqual(stale.resistance_status, "INCOMPLETE")
        # The confirmation is case-specific: it does not enter the wall part of the fingerprint.
        self.assertEqual(lc.case_fingerprint(replace(wall, uncracked_area_confirmed=True), self.case),
                         lc.case_fingerprint(wall, self.case))
        for bad in (1.5, -0.1, math.nan):
            bad_entry = lc.review_supplement(wall, self.case, lc.CaseSupplement(uncracked_area_fraction=bad))
            self.assertEqual(lc.check_load_cases(wall, [self.case], {"C1": bad_entry}).results[0].resistance_status,
                             "INVALID")

    def test_reordering_preserves_supplements_governors_and_fingerprints(self):
        second = replace(self.case, case_id="SECOND", actions=lc.Action(200, 400, 40))
        sup = lc.review_supplement(self.wall, self.case, lc.CaseSupplement(pd_override=1, pd_override_source="Analysis X"))
        a = lc.check_load_cases(self.wall, [self.case, second], {"C1": sup})
        b = lc.check_load_cases(self.wall, [second, self.case], {"C1": sup})
        self.assertEqual(a.governing, b.governing)
        self.assertEqual(a.results[0].fingerprint, b.results[2].fingerprint)
        self.assertEqual(b.results[2].result.pd, 1)

    def test_source_changes_invalidate_even_when_summed_actions_match(self):
        formula = [lc.Combination("X", "D+L", {"D": 1, "L": 1})]
        a = lc.generate_load_cases({"D": lc.Action(100, 20, 0), "L": lc.Action(50, 10, 0)}, formula)[0]
        b = lc.generate_load_cases({"D": lc.Action(100, 10, 0), "L": lc.Action(50, 20, 0)}, formula)[0]
        self.assertEqual(a.actions, b.actions)
        self.assertNotEqual(lc.case_fingerprint(self.wall, a), lc.case_fingerprint(self.wall, b))

    def test_negative_dead_basis_requires_explicit_compressive_pd_override(self):
        case = replace(self.case, dead_load_for_pd=-1)
        self.assertEqual(lc.check_load_cases(self.wall, [case]).results[0].resistance_status, "INVALID")
        sup = lc.review_supplement(self.wall, case, lc.CaseSupplement(pd_override=0, pd_override_source="Analysis X"))
        self.assertEqual(lc.check_load_cases(self.wall, [case], {case.case_id: sup}).results[0].result.pd, 0)

    def test_disabled_or_empty_batches_cannot_claim_all_cases_pass(self):
        self.assertFalse(lc.check_load_cases(self.wall, []).all_ip_pass)
        self.assertFalse(lc.check_load_cases(self.wall, [replace(self.case, enabled=False)]).all_ip_pass)
        self.assertEqual(len(lc.check_load_cases(self.wall, [self.case, replace(self.case, enabled=False)]).results), 2)

    def test_partial_grout_names_and_resistances_are_correct_for_each_pf(self):
        # F-071: the engine default is now "Discrete" (register I-9); this test
        # selects the "lower of" envelope explicitly.
        wall = replace(self.wall, wall_type="Partially grouted reinforced masonry",
                       partial_grout_method="Use lower of discrete and smeared")
        cases = [replace(self.case, case_id=f"P{p}", actions=lc.Action(p, 10, 1)) for p in (-100, 0, 200, 1000)]
        for member in lc.check_load_cases(wall, cases).results:
            result = member.result
            discrete = engine.calculate_wall(replace(result.wall, partial_grout_method="Discrete"))
            smeared = engine.calculate_wall(replace(result.wall, partial_grout_method="Smeared"))
            self.assertAlmostEqual(result.moment_resistance, min(discrete.moment_resistance, smeared.moment_resistance))
            self.assertEqual({result.curve_method, result.alternate_curve_method}, {"Discrete", "Smeared"})
            expected = discrete if result.curve_method == "Discrete" else smeared
            self.assertEqual(result.curve, expected.curve)

    def test_exports_include_all_cases_signed_actions_errors_and_engine_inputs(self):
        cases = [replace(self.case, actions=lc.Action(200, -50, -20)),
                 replace(self.case, case_id="BAD", error="Missing M")]
        batch = lc.check_load_cases(self.wall, cases)
        files = reports.exports(batch)
        self.assertEqual(set(files), {"cases", "governing", "checks", "trace", "pm_points"})
        rows = list(csv.DictReader(io.StringIO(files["cases"].decode())))
        self.assertEqual(len(rows), 4)
        self.assertEqual(float(rows[0]["Signed M (kN-m)"]), -50)
        self.assertEqual(rows[2]["IP resistance"], "INVALID")
        self.assertEqual(rows[2]["P-M utilization"], "")
        self.assertIn("WallInput", files["trace"].decode())
        self.assertIn("Input fingerprint", files["pm_points"].decode())

    def test_oop_reference_and_review_basis_are_exported(self):
        supplement = lc.review_supplement(self.wall, self.case, lc.CaseSupplement(oop={
            "S304:24": lc.LinkedOOP(.12, True, "Analysis ABC, case 17")}))
        batch = lc.check_load_cases(self.wall, [self.case], {self.case.case_id: supplement})
        payload = reports.exports(batch)["cases"].decode()
        self.assertIn("Analysis ABC, case 17", payload)
        self.assertIn(supplement.reviewed_for, payload)

    def test_invalid_actions_are_not_exported_as_zero_demands(self):
        cases = lc.factored_cases_from_rows([{"Case ID": "BAD", "P (kN)": "bad"}],
                                            section="Base", load_basis="Analysis")
        batch = lc.check_load_cases(self.wall, cases)
        rows = list(csv.DictReader(io.StringIO(reports.exports(batch)["cases"].decode())))
        self.assertEqual(rows[0]["P (kN)"], "")
        self.assertEqual(rows[0]["IP resistance"], "INVALID")


if __name__ == "__main__":
    unittest.main()
