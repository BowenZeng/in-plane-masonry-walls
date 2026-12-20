"""Regressions from the September 2026 clause and boundary-condition audit."""

from dataclasses import replace
import math
import unittest

from in_plane_engine import CalculationError, INTERPRETATIONS, UNIT_FACE_SHELL_REFERENCE, calculate_wall, ties_qualify, wall_self_weight
from in_plane_engine import WallInput as _EngineWallInput


def WallInput(**values):  # noqa: N802 - fixture with the engine's signature
    """WP4: the least clear cell has no engine default; fixtures declare the unit's
    cell, min(100, t - 2 tf) with the reference mortar-bedded face shell."""
    if "least_clear_cell_dimension" not in values:
        t = values.get("thickness", 190.0)
        tf = values.get("face_shell_thickness") or UNIT_FACE_SHELL_REFERENCE["mortar_bedded"][float(t)]
        values["least_clear_cell_dimension"] = min(100.0, t - 2.0 * tf)
    return _EngineWallInput(**values)


class AuditRegressions(unittest.TestCase):
    def test_squat_uplift_has_no_interpolated_false_positive_moment(self):
        # F-058 (replaces the pinned Mr = 0): the reduced-arm moment of this squat
        # wall in net tension is negative (raw -2.42 kN-m), so the deep-section
        # model is outside its range: no Mr, and the P-M check is a coverage gap
        # citing 10.2.8 instead of a FAIL against a clipped zero (register I-10).
        result = calculate_wall(WallInput(length=5000.0, height=3000.0, thickness=140.0, nominal_unit_strength=30.0, factored_axial=-272.0, factored_moment=0.5))
        self.assertIsNone(result.moment_resistance)
        self.assertEqual(result.moment_resistance_reason, "deep_section_model_outside_range")
        check = next(c for c in result.checks if c.title == "Axial load plus in-plane moment")
        self.assertEqual((check.level, check.unresolved), ("blocked", "unsupported"))
        self.assertIn("10.2.8", check.clause)
        self.assertIn("I-10", check.detail)

    def test_contiguous_grouted_cells_use_fully_grouted_shear_rules(self):
        for edition in ("S304-14", "S304:24"):
            # WP-defaults: the General method needs a declared grout type (F-034).
            full = WallInput(edition=edition, bar_count=25, shear_method="General", grout_type="Coarse")
            packed = replace(full, wall_type="Partially grouted reinforced masonry", grouted_cell_width=200.0)
            a, b = calculate_wall(full), calculate_wall(packed)
            self.assertEqual(b.section.gamma_g, 1.0)
            self.assertAlmostEqual(a.moment_resistance, b.moment_resistance)
            self.assertAlmostEqual(a.shear.resistance, b.shear.resistance)

    def test_axial_overload_with_oop_result_returns_checks(self):
        for axial in (-1000.0, 10000.0):
            result = calculate_wall(WallInput(factored_axial=axial, oop_check_provided=True))
            self.assertIsNone(result.moment_resistance)
            self.assertIsNone(result.stability.combined_utilization)
            self.assertTrue(any(c.level == "blocked" for c in result.checks))

    def test_zero_demand_at_pure_tension_endpoint_is_defined(self):
        # WP2: the case Pd (uplift fully counteracting the dead load) is supplied explicitly.
        result = calculate_wall(WallInput(factored_axial=-340.0, factored_moment=0.0, factored_shear=0.0, oop_check_provided=True,
                                          dead_load_compression=-340.0))
        self.assertEqual(result.pm_utilization, 0.0)
        self.assertEqual(result.sliding_utilization, 0.0)
        self.assertEqual(result.stability.combined_utilization, 0.0)

    def test_invalid_ties_cannot_increase_any_compression_resistance(self):
        base = WallInput(factored_axial=1000.0)
        untied = calculate_wall(base)
        for changes in ({"tie_spacing": 500.0, "tie_arrangement_confirmed": True}, {"tie_spacing": 150.0, "tie_arrangement_confirmed": False}):
            invalid = calculate_wall(replace(base, compression_reinforcement_tied=True, **changes))
            self.assertEqual(invalid.axial_cap, untied.axial_cap)
            self.assertEqual(invalid.moment_resistance, untied.moment_resistance)

    def test_nominal_diameter_and_uncredited_transverse_steel_in_development(self):
        plain = calculate_wall(WallInput())
        transverse = calculate_wall(WallInput(horizontal_reinforcement_type="Bond beam bars", horizontal_reinforcement_area=200.0, horizontal_anchorage_confirmed=True))
        expected = 1.15 * 0.8 * 400 * 200 / (2.5 * 16.0 * math.sqrt(20.0))
        self.assertAlmostEqual(plain.detailing.vertical_development_required, expected)
        self.assertEqual(transverse.detailing.vertical_development_required, plain.detailing.vertical_development_required)

    def test_bond_bar_strength_limit_is_distinct_from_wire(self):
        with self.assertRaises(CalculationError):
            calculate_wall(WallInput(horizontal_reinforcement_type="Bond beam bars", horizontal_fy=500.0))
        calculate_wall(WallInput(horizontal_reinforcement_type="Joint reinforcement", horizontal_fy=485.0))

    def test_short_or_discontinuous_horizontal_steel_is_not_credited(self):
        # F-080 / F-074: two 10M bars per level (Av 200 > Ab 100) with a declared
        # end anchorage (hook) and a declared 40 mm clear spacing inside the beam.
        base = WallInput(edition="S304:24", horizontal_reinforcement_type="Bond beam bars", horizontal_reinforcement_area=200.0, bond_beam_anchorage="standard_hook", bars_per_bond_beam=2, bond_beam_bar_clear_spacing=40.0, horizontal_continuity_confirmed=True)
        self.assertGreater(calculate_wall(base).shear.steel_resistance, 0.0)
        # G5 (ERV-1): the hooked bars need no straight ld (S304:24 11.10.2.1 with
        # 17.7.5), so a short straight embedment alone no longer removes Vs; it
        # does where no end anchorage is declared, and discontinuity always does.
        self.assertGreater(calculate_wall(replace(base, available_horizontal_development=100.0)).shear.steel_resistance, 0.0)
        for changes in ({"available_horizontal_development": 100.0, "bond_beam_anchorage": None}, {"horizontal_continuity_confirmed": False}):
            result = calculate_wall(replace(base, **changes))
            self.assertEqual(result.shear.steel_resistance, 0.0)
            self.assertTrue(any(c.level == "blocked" for c in result.checks))

    def test_simplified_shear_can_use_qualified_vertical_spacing(self):
        wall = WallInput(edition="S304:24", bar_count=21, shear_method="Simplified")
        result = calculate_wall(wall)
        spacing = (5000 - 2 * 100) / 20
        self.assertGreaterEqual(200, 0.002 * 190 * spacing)
        self.assertAlmostEqual(result.shear.beta, 230 / (1000 + 1.4 * spacing))

    def test_general_shear_reduces_underdeveloped_longitudinal_area(self):
        base = WallInput(edition="S304:24", shear_method="General", grout_type="Coarse")
        full = calculate_wall(base)
        short = calculate_wall(replace(base, available_vertical_development=300.0))
        fraction = 300 / full.detailing.vertical_development_required
        self.assertAlmostEqual(short.shear.epsilon_x, min(0.003, full.shear.epsilon_x / fraction))
        self.assertLess(short.shear.resistance, full.shear.resistance)
        # F-047: S304:24 credits the dowel force that can be developed (Clause 3
        # C), As,dev x kdev = 1000 x 300/411.44 mm2; S304-14 stays all-or-nothing.
        self.assertAlmostEqual(short.sliding.developed_vertical_area, 1000.0 * fraction)
        s304_14 = calculate_wall(replace(base, edition="S304-14", available_vertical_development=300.0))
        self.assertEqual(s304_14.sliding.developed_vertical_area, 0.0)

    def test_uplift_is_deducted_from_sliding_clamping(self):
        # WP2 (F-003): the clamping force is the case Pd, never Pf; a case whose
        # uplift exceeds 0.9 D_cnt by 100 kN has Pd_case = -100 kN.
        for edition, factor in (("S304-14", 0.6), ("S304:24", 1.0)):
            result = calculate_wall(WallInput(edition=edition, factored_axial=-100.0, dead_load_compression=-100.0))
            self.assertAlmostEqual(result.sliding.resistance, factor * (0.85 * 1000 * 400 / 1000 - 100))
            no_dowels = calculate_wall(replace(result.wall, vertical_bars_developed_at_base=False, sliding_plane="Between masonry courses", uncracked_area_fraction=1.0))
            self.assertEqual(no_dowels.sliding.resistance, 0.0)

    def test_squat_cap_requires_full_length_load_distribution(self):
        base = WallInput(height=2500.0, horizontal_reinforcement_type="Bond beam bars", horizontal_reinforcement_area=200.0, horizontal_anchorage_confirmed=True, horizontal_continuity_confirmed=True)
        regular = calculate_wall(base)
        confirmed = calculate_wall(replace(base, squat_shear_distribution_confirmed=True))
        self.assertAlmostEqual(confirmed.shear.maximum_resistance / regular.shear.maximum_resistance, 1.5)

    def test_stack_spacing_and_missing_joint_actions_are_blocked(self):
        for kind, spacing in (("Bond beam bars", 1000.0), ("Joint reinforcement", 500.0)):
            result = calculate_wall(WallInput(bond_pattern="Stack pattern", horizontal_reinforcement_type=kind, horizontal_reinforcement_area=200.0, horizontal_reinforcement_spacing=spacing, horizontal_anchorage_confirmed=True, horizontal_continuity_confirmed=True))
            checks = {c.title: c.level for c in result.checks}
            self.assertEqual(checks["Stack-pattern head-joint reinforcement"], "blocked")
            self.assertEqual(checks["Stack-pattern vertical joint shear"], "blocked")

    def test_free_standing_tensile_limit_and_top_connection(self):
        wall = WallInput(wall_type="Unreinforced masonry", unreinforced_condition="Fully grouted hollow", bar_count=0, factored_axial=0.0, factored_moment=0.0, free_standing=True)
        result = calculate_wall(wall)
        self.assertEqual(result.section.ft, 0.1)
        self.assertAlmostEqual(result.moment_resistance, 0.6 * 0.1 * 190 * 5000**2 / 6 / 1e6)
        self.assertNotIn("Wall-to-floor/roof connection", [c.title for c in result.checks])

    def test_precracked_unreinforced_wall_has_no_pure_flexural_tension_credit(self):
        wall = WallInput(wall_type="Unreinforced masonry", bar_count=0, factored_axial=0.0, factored_moment=0.0, factored_shear=0.0, unreinforced_precracked=True)
        result = calculate_wall(wall)
        self.assertEqual(result.moment_resistance, 0.0)
        self.assertEqual(result.pm_utilization, 0.0)

    def test_class_a_requires_area_and_staggering_conditions(self):
        wall = WallInput(splice_present=True, splice_class="A", provided_lap_length=450.0)
        result = calculate_wall(wall)
        self.assertEqual(next(c.level for c in result.checks if c.title == "Class A splice eligibility"), "blocked")
        # WP-defaults: unconfirmed Class A takes the Class B length 1.3 ld = 534.87 mm (ld 411.44 mm).
        self.assertAlmostEqual(result.detailing.lap_required, 534.87, delta=0.005)
        self.assertEqual(next(c.level for c in result.checks if c.check_id == "ip.class_tension_lap_splice"), "blocked")
        confirmed = calculate_wall(replace(wall, class_a_splice_confirmed=True))
        self.assertEqual(next(c.level for c in confirmed.checks if c.title == "Class A splice eligibility"), "pass")
        self.assertAlmostEqual(confirmed.detailing.lap_required, 411.44, delta=0.005)
        self.assertEqual(next(c.level for c in confirmed.checks if c.check_id == "ip.class_tension_lap_splice"), "pass")

    def test_self_weight_is_for_height_above_checked_joint(self):
        base = calculate_wall(WallInput())
        mid = calculate_wall(WallInput(height_above_section=2500.0))
        top = calculate_wall(WallInput(height_above_section=0.0))
        self.assertAlmostEqual(mid.self_weight, base.self_weight / 2)
        self.assertEqual(top.self_weight, 0.0)
        # WP2: Pd is formed by the case layer (load_combinations.case_pd), not here.
        self.assertIsNone(top.pd)

    def test_invalid_counts_and_nonfinite_detailing_are_rejected(self):
        for changes in ({"bar_count": 2.5}, {"bar_count": True}, {"developed_vertical_bar_count": 1.5}, {"tie_spacing": math.nan}, {"tie_diameter": math.inf}, {"height_above_section": 6000.0}):
            with self.subTest(changes=changes), self.assertRaises(CalculationError):
                calculate_wall(replace(WallInput(), **changes))

    def test_no_required_area_is_reported_beyond_masonry_shear_cap(self):
        result = calculate_wall(WallInput(factored_shear=10000.0))
        self.assertIsNone(result.shear.required_horizontal_area)


if __name__ == "__main__":
    unittest.main()


class OctoberReviewRegressions(unittest.TestCase):
    """Regressions from the 21 October 2026 code-alignment review."""

    def _unreinforced(self, **changes):
        values = dict(edition="S304:24", wall_type="Unreinforced masonry", length=3000.0, height=3000.0, thickness=190.0,
                      nominal_unit_strength=15.0, unreinforced_condition="Hollow ungrouted", face_shell_thickness=36.2,
                      # WP-unit: S304:24 Ae uses the 3.1 minimum face shell; this regression keeps 36.2 mm for both.
                      minimum_face_shell_thickness=36.2,
                      factored_axial=100.0, factored_moment=50.0, factored_shear=40.0, unfactored_dead_load_above=80.0,
                      bar_count=0)
        values.update(changes)
        wall = WallInput(**values)
        # WP2: the case Pd the pre-patch engine formed, 0.9 (80 kN + self-weight), supplied explicitly.
        return replace(wall, dead_load_compression=0.9 * (80.0 + wall_self_weight(wall)))

    ERRATA_NOTE = "Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)"

    def test_8_10_2_3_june_2025_errata_is_the_only_s304_24_route(self):
        # G1 (audit E1/E3 and C4; PR #1 findings ER-4, UI-1, ND-3; register I-5 rewritten): replaces the
        # test that made the first April 2024 print (no sqrt(f'm)) the default and the square root opt-in.
        # S304:24 8.10.2.3 (PDF p63, printed p57, change mark): vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm).
        # Wall: hollow 3000 x 3000 x 190, 15 MPa Type S, both face shells 36.2 mm, Pf 100, Mf 50, Vf 40 kN.
        # SW (hollow: unit material only) = 3000 x 3000 x 190 mm3 x 0.56 x 2100 kg/m3 x 9.81 = 19.7275 kN;
        # Pd = 0.9 (80 + 19.7275) = 89.7548 kN.
        # dv = 0.8 x 3000 = 2400 mm; Mf/(Vf dv) = 50e6 / (40e3 x 2400) = 0.520833 (between 0.25 and 1).
        # gamma_g = 2 x 36.2 / 190 = 0.381053 (8.10.2.1 b)).
        # S304:24, f'm = 12.0 MPa (Table 4, PDF p149): vm = 0.16 x 1.479167 x sqrt(12) = 0.819837 MPa;
        #   Vm = 0.6 (0.819837 x 190 x 2400 + 0.25 x 89 754.8) x 0.381053
        #      = 0.6 x (373 845.7 + 22 438.7) x 0.381053 = 90 603.2 N = 90.6032 kN.
        # S304-14 7.10.2.3 (p56), f'm = 10.0 MPa: vm = 0.16 x 1.479167 x sqrt(10) = 0.748406 MPa;
        #   Vm = 0.6 (0.748406 x 456 000 + 22 438.7) x 0.381053 = 83 156.0 N = 83.1560 kN.
        # (The first April 2024 print gave 0.6 (0.16 x 1.479167 x 456 000 + 22 438.7) x 0.381053 = 29 804.1 N.)
        s24 = calculate_wall(self._unreinforced())
        s14 = calculate_wall(self._unreinforced(edition="S304-14"))
        self.assertAlmostEqual(s24.pd, 89.7548, places=4)
        self.assertAlmostEqual(s24.shear.masonry_shear_strength, 0.819837, places=6)
        self.assertAlmostEqual(s24.shear.masonry_resistance, 90.6032, places=3)
        self.assertAlmostEqual(s14.shear.masonry_shear_strength, 0.748406, places=6)
        self.assertAlmostEqual(s14.shear.masonry_resistance, 83.1560, places=3)
        self.assertEqual(s24.shear.method, "S304:24 unreinforced shear route (" + self.ERRATA_NOTE + ")")
        self.assertEqual(s14.shear.method, "S304-14 in-plane shear route")
        detail = next(c for c in s24.checks if c.check_id == "ip.diagonal_shear").detail
        self.assertIn(self.ERRATA_NOTE, detail)
        self.assertIn("I-5", detail)
        for text in (s24.shear.method, detail):
            self.assertNotIn("printed", text)
            self.assertNotIn("proposed", text)
        # The option is gone: WallInput no longer takes it.
        with self.assertRaises(TypeError):
            _EngineWallInput(apply_proposed_8_10_2_3_correction=True)
        self.assertIn("errata applied", INTERPRETATIONS["I-5"]["reading"])

    def test_er4_nd3_unreinforced_hand_values_follow_the_errata(self):
        # PR #1 findings ER-4 and ND-3, S304:24 8.10.2.1 and 8.10.2.3 (PDF p63, June 2025 errata).
        # Hollow 3000 x 3000 x 190, 15 MPa Type S (f'm 12.0), face shells 36.2 mm: gamma_g = 0.381053;
        # dv = 2400 mm, t dv = 456 000 mm2; Pd = 90 kN, so 0.25 Pd = 22 500 N.
        # Upper limit 0.4 x 0.6 x sqrt(12) x 456 000 x 0.381053 = 144 461.4 N (does not govern below).
        # ER-4, Mf 50, Vf 20: Mf/(Vf dv) = 50e6 / (20e3 x 2400) = 1.0417 -> 1.0;
        #   vm = 0.16 x 1.0 x sqrt(12) = 0.554256 MPa;
        #   Vr = 0.6 (0.554256 x 456 000 + 22 500) x 0.381053 = 0.6 x 275 240.9 x 0.381053 = 62 928.8 N.
        #   (first print: 21 825.2 N)
        # ER-4, Mf 50, Vf 40: Mf/(Vf dv) = 0.520833; vm = 0.16 x 1.479167 x sqrt(12) = 0.819837 MPa;
        #   Vr = 0.6 (0.819837 x 456 000 + 22 500) x 0.381053 = 90 617.2 N, so Vf = 40 kN passes.
        #   (first print: 29 818.1 N, BLOCKED)
        # ND-3, Mf 30, Vf 60: Mf/(Vf dv) = 30e6 / (60e3 x 2400) = 0.2083 -> 0.25;
        #   vm = 0.16 x 1.75 x sqrt(12) = 0.969948 MPa;
        #   Vr = 0.6 (0.969948 x 456 000 + 22 500) x 0.381053 = 0.6 x 464 796.3 x 0.381053 = 106 267.2 N.
        #   (first print: 34 335.9 N, BLOCKED)
        # ND-3 fully grouted (8.10.2.1 a): gamma_g = 1; Table 4 grouted f'm = 9.0 MPa):
        #   vm = 0.16 x 1.75 x 3 = 0.84 MPa; Vr = 0.6 (0.84 x 456 000 + 22 500) = 243 324 N,
        #   below 0.4 x 0.6 x 3 x 456 000 = 328 320 N. (first print: 90 108 N)
        # Fully grouted, Pd = 800 kN: 0.6 (383 040 + 200 000) = 349 824 N > 328 320 N: the 8.10.2.1
        #   limit governs, Vr = 328.320 kN.
        def run(**changes):
            wall = self._unreinforced(**changes)
            return calculate_wall(replace(wall, dead_load_compression=changes.get("dead_load_compression", 90.0)))

        er4 = run(factored_moment=50.0, factored_shear=20.0)
        self.assertAlmostEqual(er4.shear.moment_shear_ratio, 1.0, places=12)
        self.assertAlmostEqual(er4.shear.resistance, 62.9288, places=3)
        self.assertAlmostEqual(er4.shear.maximum_resistance, 144.4614, places=3)
        er4_40 = run(factored_moment=50.0, factored_shear=40.0)
        self.assertAlmostEqual(er4_40.shear.resistance, 90.6172, places=3)
        diagonal = next(c for c in er4_40.checks if c.check_id == "ip.diagonal_shear")
        self.assertEqual(diagonal.level, "pass")
        nd3 = run(factored_axial=100.0, factored_moment=30.0, factored_shear=60.0)
        self.assertAlmostEqual(nd3.shear.moment_shear_ratio, 0.25, places=12)
        self.assertAlmostEqual(nd3.shear.masonry_shear_strength, 0.969948, places=6)
        self.assertAlmostEqual(nd3.shear.resistance, 106.2672, places=3)
        self.assertEqual(next(c for c in nd3.checks if c.check_id == "ip.diagonal_shear").level, "pass")
        grouted = run(unreinforced_condition="Fully grouted hollow", factored_axial=100.0,
                      factored_moment=30.0, factored_shear=60.0)
        self.assertEqual(grouted.section.gamma_g, 1.0)
        self.assertAlmostEqual(grouted.shear.resistance, 243.324, places=6)
        self.assertAlmostEqual(grouted.shear.maximum_resistance, 328.320, places=6)
        heavy = run(unreinforced_condition="Fully grouted hollow", factored_axial=800.0,
                    factored_moment=100.0, factored_shear=300.0, dead_load_compression=800.0)
        self.assertAlmostEqual(heavy.shear.masonry_resistance, 349.824, places=6)
        self.assertAlmostEqual(heavy.shear.resistance, 328.320, places=6)

    def test_ties_qualify_is_public_and_matches_the_crediting_rule(self):
        self.assertFalse(ties_qualify(WallInput(compression_reinforcement_tied=True)))
        self.assertTrue(ties_qualify(WallInput(compression_reinforcement_tied=True, tie_arrangement_confirmed=True, tie_spacing=150.0)))
