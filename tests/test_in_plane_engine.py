from dataclasses import replace
import math
import pathlib
import sys
import unittest


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

# WP2: the engine has no Pd fallback. Tests that need Pd supply the case Pd of
# the reference example explicitly: 0.9 (D 150 kN + self-weight 103.0 kN), no
# lateral axial load (Example 7.4 basis).
REFERENCE_PD = 0.9 * (150.0 + 103.0)
REFERENCE_PD_BASIS = "Example 7.4: 0.9 (150 + 103.0) kN; no lateral axial load"

from in_plane_engine import (  # noqa: E402
    BAR_AREAS,
    CalculationError,
    UNIT_FACE_SHELL_REFERENCE,
    calculate_wall,
    interaction_curve,
    moment_at_axial_load,
    section_point_at_c,
    section_properties,
)
from in_plane_engine import WallInput as _EngineWallInput  # noqa: E402


def WallInput(**values):  # noqa: N802 - fixture with the engine's signature
    """WP4: the least clear cell has no engine default; fixtures declare the unit's
    cell, min(100, t - 2 tf) with the reference mortar-bedded face shell."""
    if "least_clear_cell_dimension" not in values:
        t = values.get("thickness", 190.0)
        tf = values.get("face_shell_thickness") or UNIT_FACE_SHELL_REFERENCE["mortar_bedded"][float(t)]
        values["least_clear_cell_dimension"] = min(100.0, t - 2.0 * tf)
    return _EngineWallInput(**values)


class InPlaneEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.example = WallInput(
            horizontal_reinforcement_area=0.0,
            shear_method="Simplified",
            dead_load_compression=REFERENCE_PD,
            pd_basis=REFERENCE_PD_BASIS,
        )

    def test_example_7_1_fully_grouted_flexure(self) -> None:
        curve, _ = interaction_curve(self.example)
        self.assertAlmostEqual(moment_at_axial_load(curve, 0.0), 792.3, delta=0.8)
        self.assertAlmostEqual(moment_at_axial_load(curve, 200.0), 1186.6, delta=0.8)

        point = section_point_at_c(self.example, 2220.0)
        self.assertAlmostEqual(point.p, 1141.8, delta=0.2)
        self.assertAlmostEqual(point.m, 2325.4, delta=0.2)

    def test_example_7_1_squat_wall_reduced_moment_arm(self) -> None:
        point = section_point_at_c(replace(self.example, height=3000.0), 2220.0)
        self.assertAlmostEqual(point.p, 1141.8, delta=0.2)
        self.assertAlmostEqual(point.m, 2021.1, delta=0.2)

    def test_example_7_2_discrete_partial_grout(self) -> None:
        wall = replace(
            self.example,
            wall_type="Partially grouted reinforced masonry",
            partial_grout_method="Discrete",
        )
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.section.area, 479_600.0, delta=1.0)
        self.assertAlmostEqual(result.section.weighted_fm, 9.0, delta=0.02)
        self.assertAlmostEqual(result.moment_resistance, 1102.4, delta=1.0)

    def test_unreinforced_code_eccentricity_limit_is_0_33_length(self) -> None:
        wall = WallInput(
            wall_type="Unreinforced masonry",
            length=1200.0,
            height=3000.0,
            bar_count=0,
            factored_axial=31.5,
            factored_moment=0.0,
            factored_shear=0.0,
            dead_load_compression=0.0,
            horizontal_reinforcement_area=0.0,
        )
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.moment_resistance, 31.5 * 0.33 * 1.2, delta=0.02)

    def test_example_7_4_2014_shear(self) -> None:
        # Ex 7.4 loads the wall with the roof dead load 150 kN, its self-weight 103 kN and Vf = 200 kN only,
        # so the case with Pd = 0.9 (150 + 103) = 227.7 kN has Pf = 227.7 kN too. G11 (L-2, ND-2): the checks
        # use min(Pd, Pf); the fixture's Pf = 200 kN (from Ex 7.1) would give Vm = 234.0 - 0.6 x 0.25 x 27.7
        # = 229.8 kN. Partially grouted: Pf = Pd = 0.9 (150 + 64.4) = 192.96 kN.
        fully_grouted = replace(
            self.example,
            factored_axial=0.9 * (150.0 + 103.0),
            factored_shear=200.0,
            factored_moment=1000.0,
            dead_load_compression=0.9 * (150.0 + 103.0),
        )
        full = calculate_wall(fully_grouted)
        self.assertAlmostEqual(full.shear.masonry_resistance, 234.0, delta=0.2)
        self.assertAlmostEqual(full.shear.maximum_resistance, 499.5, delta=0.2)

        partial = calculate_wall(
            replace(
                fully_grouted,
                wall_type="Partially grouted reinforced masonry",
                factored_axial=0.9 * (150.0 + 64.4),
                dead_load_compression=0.9 * (150.0 + 64.4),
            )
        )
        self.assertAlmostEqual(partial.shear.masonry_resistance, 123.9, delta=0.2)
        self.assertAlmostEqual(partial.shear.required_horizontal_area, 18.6, delta=0.2)
        self.assertAlmostEqual(partial.shear.maximum_resistance, 273.6, delta=0.3)

    def test_2024_reinforced_shear_uses_new_beta_theta_and_limit(self) -> None:
        wall = replace(self.example, edition="S304:24", shear_method="Simplified")
        result = calculate_wall(wall)
        expected_beta = 230.0 / (1000.0 + 1.4 * 4000.0)
        expected_vm = 0.60 * expected_beta * math.sqrt(9.0) * 190.0 * 4000.0 / 1000.0
        self.assertAlmostEqual(result.shear.beta, expected_beta, places=8)
        self.assertEqual(result.shear.theta_degrees, 42.0)
        self.assertAlmostEqual(result.shear.masonry_resistance, expected_vm, places=6)
        self.assertAlmostEqual(
            result.shear.maximum_resistance,
            0.25 * 0.60 * 9.0 * 190.0 * 4000.0 / 1000.0,
            places=6,
        )

    def test_2024_sliding_omits_2014_phi_m_multiplier(self) -> None:
        wall14 = replace(self.example, factored_shear=0.0)
        wall24 = replace(wall14, edition="S304:24")
        result14 = calculate_wall(wall14)
        result24 = calculate_wall(wall24)
        self.assertAlmostEqual(
            result24.sliding_resistance / result14.sliding_resistance,
            1.0 / 0.60,
            places=8,
        )

    def test_2024_unreinforced_vm_has_the_sqrt_fm_of_the_june_2025_errata(self) -> None:
        # G1 (audit E1, PR #1 findings ER-4 / UI-1 / ND-3): replaces the test that pinned the
        # first April 2024 print (vm without sqrt(f'm)).
        # S304:24 8.10.2.3 (PDF p63, printed p57, June 2025 errata): vm = 0.16 (2 - Mf/(Vf dv)) sqrt(f'm).
        # Hollow 5000 x 5000 x 190 wall, 15 MPa Type S units, Pd = 0. Both face shells declared 36.2 mm
        # (the S304:24 Ae otherwise uses the 3.1 minimum face shell), so gamma_g is the same in both editions.
        # dv = 0.8 x 5000 = 4000 mm; Mf/(Vf dv) = 400e6 / (100e3 x 4000) = 1.0.
        # gamma_g = Ae/Ag = 2 x 36.2 x 5000 / (190 x 5000) = 0.381053 (<= 0.5), so t dv gamma_g
        #   = 72.4 x 4000 = 289 600 mm2 (8.10.2.1 / 7.10.2.1).
        # S304:24 Table 4 (PDF p149): f'm = 12.0 MPa; vm = 0.16 x 1 x sqrt(12) = 0.554256 MPa;
        #   Vm = 0.6 x 0.554256 x 289 600 = 96 307.6 N = 96.308 kN.
        # S304-14 Table 4: f'm = 10.0 MPa; 7.10.2.3 (p56): vm = 0.16 x sqrt(10) = 0.505964 MPa;
        #   Vm = 0.6 x 0.505964 x 289 600 = 87 916.4 N = 87.916 kN.
        # Same equation in both editions, so the ratio is sqrt(12 / 10) = 1.095445.
        # (The first April 2024 print gave 0.6 x 0.16 x 289 600 = 27 801.6 N in S304:24.)
        base = WallInput(
            wall_type="Unreinforced masonry",
            bar_count=0,
            face_shell_thickness=36.2,
            minimum_face_shell_thickness=36.2,
            factored_shear=100.0,
            factored_moment=400.0,
            dead_load_compression=0.0,
            horizontal_reinforcement_area=0.0,
        )
        result14 = calculate_wall(base)
        result24 = calculate_wall(replace(base, edition="S304:24"))
        self.assertAlmostEqual(result24.section.gamma_g, 0.381053, places=6)
        self.assertAlmostEqual(result24.shear.masonry_shear_strength, 0.554256, places=6)
        self.assertAlmostEqual(result14.shear.masonry_shear_strength, 0.505964, places=6)
        self.assertAlmostEqual(result24.shear.masonry_resistance, 96.308, places=3)
        self.assertAlmostEqual(result14.shear.masonry_resistance, 87.916, places=3)
        self.assertAlmostEqual(
            result24.shear.masonry_resistance / result14.shear.masonry_resistance, 1.095445, places=6
        )

    def test_supported_grid_produces_finite_ordered_curves(self) -> None:
        for edition in ("S304-14", "S304:24"):
            for wall_type in (
                "Unreinforced masonry",
                "Fully grouted reinforced masonry",
                "Partially grouted reinforced masonry",
            ):
                wall = replace(
                    self.example,
                    edition=edition,
                    wall_type=wall_type,
                    height=3000.0,
                    bar_count=0 if wall_type == "Unreinforced masonry" else 5,
                )
                result = calculate_wall(wall)
                self.assertTrue(result.curve)
                self.assertTrue(all(math.isfinite(p.p) and math.isfinite(p.m) for p in result.curve))
                minimum_p = -result.tension_cap if wall_type != "Unreinforced masonry" else 0.0
                self.assertTrue(all(p.p >= minimum_p - 1.0e-8 and p.m >= -1.0e-8 for p in result.curve))
                self.assertIsNotNone(moment_at_axial_load(result.curve, min(wall.factored_axial, result.axial_cap)))

    def test_partial_grout_overlap_is_rejected(self) -> None:
        with self.assertRaises(CalculationError):
            section_properties(
                replace(
                    self.example,
                    wall_type="Partially grouted reinforced masonry",
                    grouted_cell_width=1300.0,
                )
            )

    def test_near_squat_wall_never_exceeds_normal_flexure(self) -> None:
        normal = calculate_wall(replace(self.example, height=5000.0, factored_axial=0.0))
        squat = calculate_wall(replace(self.example, height=4500.0, factored_axial=0.0))
        self.assertLessEqual(squat.moment_resistance, normal.moment_resistance + 1.0e-8)

    def test_undecided_shear_steel_requirement_leaves_its_details_incomplete(self) -> None:
        # S304-14, 4000 x 3000, Pf 200, Vf 60, Mf 150 kN m, 15M bond beams (Av 200) at 2400 mm.
        # Without the case Pd the no-steel Vr is unknown: the 10.15.1.4 spacing is
        # INCOMPLETE, not FAIL. With Pd 179.49 kN, Vm 221.74 kN >= Vf 60 kN: not required.
        wall = WallInput(edition="S304-14", length=4000.0, height=3000.0, factored_axial=200.0,
                         factored_shear=60.0, factored_moment=150.0, horizontal_reinforcement_type="Bond beam bars",
                         horizontal_bar_size="15M", horizontal_reinforcement_area=200.0,
                         horizontal_reinforcement_spacing=2400.0, bond_beam_anchorage="standard_hook")
        spacing = lambda result: next(c for c in result.checks
                                      if c.check_id == "ip.horizontal_shear_reinforcement_spacing")
        undecided = calculate_wall(wall)
        self.assertIsNone(undecided.shear.horizontal_steel_required)
        self.assertEqual((spacing(undecided).level, spacing(undecided).unresolved), ("blocked", "incomplete"))
        self.assertIn("undecided", spacing(undecided).detail)
        decided = calculate_wall(replace(wall, dead_load_compression=179.49, pd_basis="test: declared case Pd"))
        self.assertFalse(decided.shear.horizontal_steel_required)
        self.assertAlmostEqual(decided.shear.resistance_without_horizontal_steel, 221.74, places=2)
        self.assertEqual((spacing(decided).level, spacing(decided).kind), ("pass", "info"))

    def test_vertical_bar_spacing_over_2400_is_blocked(self) -> None:
        result = calculate_wall(
            replace(
                self.example,
                length=10_000.0,
                height=10_000.0,
                bar_count=2,
                factored_axial=0.0,
                factored_moment=0.0,
                factored_shear=0.0,
            )
        )
        spacing = next(c for c in result.checks if c.title == "Maximum vertical-bar spacing")
        self.assertEqual(spacing.level, "blocked")

    def test_partial_grout_lower_method_selects_smeared_example_result(self) -> None:
        result = calculate_wall(
            replace(
                self.example,
                wall_type="Partially grouted reinforced masonry",
                partial_grout_method="Use lower of discrete and smeared",
            )
        )
        self.assertAlmostEqual(result.moment_resistance, 1073.4, delta=1.0)
        self.assertAlmostEqual(result.alternate_moment_resistance, 1102.4, delta=1.0)

    def test_reinforced_axial_tension_curve_and_demand(self) -> None:
        result = calculate_wall(
            replace(
                self.example,
                factored_axial=-100.0,
                factored_moment=200.0,
            )
        )
        self.assertAlmostEqual(result.tension_cap, 340.0, places=6)
        self.assertIsNotNone(result.moment_resistance)
        self.assertLess(result.curve[0].p, 0.0)

    def test_unreinforced_full_and_solid_routes(self) -> None:
        full = calculate_wall(
            WallInput(
                wall_type="Unreinforced masonry",
                unreinforced_condition="Fully grouted hollow",
                bar_count=0,
            )
        )
        solid = calculate_wall(
            WallInput(
                wall_type="Unreinforced masonry",
                unreinforced_condition="Solid units",
                bar_count=0,
            )
        )
        self.assertEqual(full.section.area, full.section.gross_area)
        self.assertEqual(solid.section.area, solid.section.gross_area)
        self.assertAlmostEqual(full.section.ft, 0.65)
        self.assertAlmostEqual(solid.section.ft, 0.40)

    def test_default_self_weight_reproduces_reference_dead_load(self) -> None:
        result = calculate_wall(self.example)
        self.assertAlmostEqual(result.self_weight, 103.0, delta=0.1)
        self.assertAlmostEqual(result.pd, 0.9 * (150.0 + 103.0), delta=0.1)
        # WP2: without a supplied case Pd the engine forms none (no fallback).
        unsupplied = calculate_wall(replace(self.example, dead_load_compression=None))
        self.assertIsNone(unsupplied.pd)
        self.assertIsNone(unsupplied.sliding.resistance)
        self.assertEqual(next(c.unresolved for c in unsupplied.checks if c.check_id == "ip.sliding_shear"), "incomplete")
        partial = calculate_wall(
            replace(
                self.example,
                wall_type="Partially grouted reinforced masonry",
            )
        )
        self.assertAlmostEqual(partial.self_weight, 64.4, delta=0.1)

    def test_horizontal_shear_steel_requires_anchorage(self) -> None:
        unanchored = calculate_wall(
            replace(
                self.example,
                edition="S304:24",
                horizontal_reinforcement_type="Bond beam bars",
                horizontal_reinforcement_area=200.0,
                horizontal_reinforcement_spacing=200.0,
                # F-074: two 10M bars per level (Av 200 > Ab 100) at a declared
                # 40 mm clear spacing inside the bond beam.
                bars_per_bond_beam=2,
                bond_beam_bar_clear_spacing=40.0,
            )
        )
        # F-080: bond-beam bars are credited in Vs only with a declared end anchorage
        # (mechanical anchorage, or a standard hook of 90 degrees or more on
        # these 10M bars: S304-14 12.4.11.2 / S304:24 13.4.11.2; G5 review).
        self.assertIsNone(unanchored.wall.bond_beam_anchorage)
        anchored = calculate_wall(
            replace(
                unanchored.wall,
                bond_beam_anchorage="standard_hook",
                horizontal_continuity_confirmed=True,
            )
        )
        self.assertEqual(unanchored.shear.steel_resistance, 0.0)
        self.assertGreater(anchored.shear.steel_resistance, 0.0)

    def test_bond_beam_development_is_checked(self) -> None:
        # F-066: the item is a requirement only where the steel is needed for
        # in-plane shear; Vf = 300 kN exceeds Vr without horizontal steel
        # (267.3 kN). 15M bars hooked at both wall ends are anchored by the
        # standard stirrup hook of 12.4.11.2(a) (15M and smaller), and 12.4.5.1
        # applies "except as provided in 12.4.11", so neither a straight ld nor
        # a hook ldh is needed and 100 mm of embedment does not stop the credit
        # (G5, ERV-1; G5 review):
        #   Vs = 0.6 phi_s Av fy dv / s = 0.6 x 0.85 x 200 x 400 x 4000 / 200
        #      = 816 000 N = 816.0 kN (dv = 0.8 lw = 4000 mm, s = 200 mm).
        wall = replace(
            self.example,
            factored_shear=300.0,
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_reinforcement_area=200.0,
            horizontal_bar_size="15M",
            bond_beam_anchorage="standard_hook",
            horizontal_continuity_confirmed=True,
            available_horizontal_development=100.0,
        )
        hooked = calculate_wall(wall)
        check = next(c for c in hooked.checks if c.title == "Bond-beam-bar development")
        self.assertEqual((check.level, check.kind), ("pass", "info"))
        self.assertIn("no straight or hook development length is required", check.detail)
        self.assertAlmostEqual(hooked.shear.steel_resistance, 816.0, places=6)
        # Where ld is still a credit condition the short development blocks:
        # no end anchorage declared, and stack-pattern head-joint steel, which
        # must develop fy on both sides of the joint (10.10.4 / 7.10.4);
        # required ld = 411.4 mm > 100 mm available.
        for changes in ({"bond_beam_anchorage": None}, {"bond_pattern": "Stack pattern"}):
            result = calculate_wall(replace(wall, **changes))
            check = next(c for c in result.checks if c.title == "Bond-beam-bar development")
            self.assertEqual(check.level, "blocked", changes)
            self.assertEqual(result.shear.steel_resistance, 0.0)
        # At Vf = 200 kN <= Vm = 233.96 kN the steel is not required: information only.
        not_required = calculate_wall(replace(wall, factored_shear=200.0, bond_beam_anchorage=None))
        check = next(c for c in not_required.checks if c.title == "Bond-beam-bar development")
        self.assertEqual((check.level, check.kind), ("pass", "info"))
        self.assertIn("Not required for in-plane shear", check.detail)

    def test_joint_reinforcement_uses_600_mm_and_wire_diameter_limits(self) -> None:
        # F-066: the spacing limit applies where the steel is required for
        # in-plane shear (Vf = 300 kN > Vr without it, 267.3 kN); the 12.1.4
        # wire-diameter limit is unconditional.
        result = calculate_wall(
            replace(
                self.example,
                factored_shear=300.0,
                horizontal_reinforcement_type="Joint reinforcement",
                horizontal_reinforcement_area=21.0,
                horizontal_reinforcement_spacing=800.0,
                horizontal_continuity_confirmed=True,
                joint_wire_diameter=5.5,
                mortar_joint_thickness=10.0,
            )
        )
        levels = {c.title: c.level for c in result.checks}
        self.assertEqual(levels["Horizontal shear-reinforcement spacing"], "blocked")
        self.assertEqual(levels["Joint-reinforcement wire diameter"], "blocked")

    def test_2024_general_shear_is_exposed_and_can_govern(self) -> None:
        result = calculate_wall(
            replace(self.example, edition="S304:24", shear_method="Use lower of simplified and general")
        )
        self.assertIsNotNone(result.shear.simplified_resistance)
        self.assertIsNotNone(result.shear.general_resistance)
        self.assertAlmostEqual(
            result.shear.resistance,
            min(result.shear.simplified_resistance, result.shear.general_resistance),
            places=8,
        )
        self.assertAlmostEqual(result.shear.epsilon_x, 0.0014583333333333334, places=12)
        self.assertAlmostEqual(result.shear.ze, 5600.0, places=6)
        self.assertAlmostEqual(result.shear.beta, 0.02471776589423648, places=12)

    def test_between_course_sliding_reports_bond_route_and_dowel_area(self) -> None:
        # Hollow URM default wall: Pd = 0.9 (150 + 54.80) = 184.32 kN. G8 (A6): Auc is computed when not entered
        # (F-045 reversed). Ae = 2 x 36.2 x 5000 = 362 000 mm2, S = 72.4 x 5000^2 / 6 = 301.667e6 mm3;
        # S304-14 7.2.4: (0.6 x 0.40 + 200 000 / 362 000) x 301.667e6 = 239.07 kN-m < Mf = 1000: cracked;
        # e = 1000 / 200 = 5.0 m >= lw/2, so 3(lw/2 - e) < 0 and Auc = 0: Vr = 0.6 x 184.32 = 110.59 kN.
        # G10 (C3, UI-4): no dowel crosses a bed joint between courses of an unreinforced wall (dowels count
        # only at the support joint, C in 7.10.5.1, PDF p57), so no required dowel area is reported (was
        # (400 000 / 0.6 - 184 320) / 340 = 1418.7 mm2).
        result = calculate_wall(
            replace(
                self.example,
                wall_type="Unreinforced masonry",
                bar_count=0,
                sliding_plane="Between masonry courses",
                factored_shear=400.0,
                dead_load_compression=0.9 * (150.0 + 54.80),
            )
        )
        self.assertIsNotNone(result.sliding.bond_route)
        self.assertIsNone(result.sliding.required_dowel_area)
        self.assertIsNone(result.wall.uncracked_area_fraction)
        self.assertEqual(result.sliding.computed_uncracked_area, 0.0)
        self.assertAlmostEqual(result.sliding.resistance, 110.59, delta=0.005)

    def test_development_lap_and_clearance_checks_block_bad_detail(self) -> None:
        result = calculate_wall(
            replace(
                self.example,
                available_vertical_development=100.0,
                splice_present=True,
                provided_lap_length=100.0,
                least_clear_cell_dimension=20.0,
            )
        )
        levels = {c.title: c.level for c in result.checks}
        self.assertEqual(levels["Vertical bar fit in masonry cell"], "blocked")
        self.assertEqual(levels["Vertical-bar development at critical section"], "blocked")
        self.assertEqual(levels["Class B tension lap splice"], "blocked")

    def test_tied_compression_reinforcement_increases_axial_cap_when_ties_pass(self) -> None:
        untied = calculate_wall(self.example)
        tied = calculate_wall(
            replace(
                self.example,
                compression_reinforcement_tied=True,
                tie_arrangement_confirmed=True,
                tie_spacing=150.0,
            )
        )
        self.assertGreater(tied.axial_cap, untied.axial_cap)
        tie_check = next(c for c in tied.checks if c.title == "Compression-reinforcement ties")
        self.assertEqual(tie_check.level, "pass")

    def test_stack_pattern_checks_vertical_joint_separately(self) -> None:
        result = calculate_wall(
            replace(
                self.example,
                bond_pattern="Stack pattern",
                horizontal_reinforcement_type="Bond beam bars",
                horizontal_reinforcement_area=200.0,
                bond_beam_anchorage="standard_hook",  # F-080: declared end anchorage
                bars_per_bond_beam=2, bond_beam_bar_clear_spacing=40.0,  # F-074: two 10M per level
                horizontal_continuity_confirmed=True,
                stack_joint_area=1000.0,
                stack_vertical_shear=150.0,
            )
        )
        expected = 0.60 * 0.70 * 0.85 * 1000.0 * 400.0 / 1000.0
        self.assertAlmostEqual(result.shear.stack_vertical_resistance, expected, places=6)
        self.assertGreater(result.shear.resistance, expected)
        check = next(c for c in result.checks if c.title == "Stack-pattern vertical joint shear")
        self.assertEqual(check.level, "blocked")

    def test_oop_interface_blocks_until_linked_and_checks_combined_utilization(self) -> None:
        missing = calculate_wall(self.example)
        self.assertEqual(
            next(c for c in missing.checks if c.title == "Concurrent minor-axis/OOP check supplied").level,
            "blocked",
        )
        linked = calculate_wall(
            replace(
                self.example,
                oop_check_provided=True,
                oop_stability_passed=True,
                oop_utilization=0.10,
            )
        )
        self.assertAlmostEqual(linked.stability.combined_utilization, linked.pm_utilization + 0.10)

    def test_complete_rectangular_wall_clears_once_confirmed(self) -> None:
        """G9 (ER-1, ER-13, A11): the hazard is stated for every wall, the A371 review is cleared by its
        confirmation, and toothed joints are confirmed. The seismic minimum applies by hazard to this
        non-SFRS loadbearing shear wall (S304-14 16.4.5.1, PDF p117; S304:24 17.4.5.1, PDF p135):
        rho_v = 5 x 200 / (190 x 5000) = 0.105 % >= 0.067 %; 15M bond beams at 200 mm, hooked and
        continuous: rho_h = 200 / (190 x 200) = 0.526 % >= 0.067 %; sum 0.632 % >= 0.2 %; s_v = 4800 / 4 =
        1200 mm <= min(6 x 200, 1200) = 1200 mm (16.4.5.3 / 17.4.5.3); s_h = 200 <= 1200 mm (16.4.5.4 /
        17.4.5.4). S304-14 also asks the 15M-equivalent confirmation at the panel top and bottom."""
        wall = replace(
            self.example,
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            bond_beam_anchorage="standard_hook",  # F-080: declared end anchorage
            horizontal_continuity_confirmed=True,
            base_connection_confirmed=True,
            top_connection_confirmed=True,
            oop_check_provided=True,
            oop_stability_passed=True,
            oop_utilization=0.05,
            # WP3: declared not part of the SFRS and the wall role declared
            # (no SFRS or infill gate applies).
            sfrs_wall=False,
            wall_role="loadbearing_shear_wall",
            no_toothed_joints_confirmed=True,
        )
        # G10 (UI M-4): Pf = 300 kN, not the WallInput default 200 kN, which is below this wall's
        # Pd = 0.9 (150 + 103) = 227.7 kN (ip.case_pd_above_pf INCOMPLETE). The checks listed do not use Pf.
        wall = replace(wall, factored_axial=300.0)
        for edition in ("S304-14", "S304:24"):
            low = replace(wall, edition=edition, ie_fa_sa02=0.2, seismic_category="SC2")
            pending = [c for c in calculate_wall(low).checks if c.level != "pass"]
            self.assertEqual([c.check_id for c in pending], ["ip.a371_clearance_and_placement"])
            self.assertEqual(pending[0].kind, "review")
            self.assertIn("register I-21", pending[0].detail)
            self.assertEqual([c.check_id for c in calculate_wall(replace(low, a371_confirmed=True)).checks
                              if c.level != "pass"], [])
            high = replace(low, ie_fa_sa02=0.4, seismic_category="SC3", a371_confirmed=True)
            pending = [c.check_id for c in calculate_wall(high).checks if c.level != "pass"]
            self.assertEqual(pending, ["ip.seismic_panel_reinforcement"] if edition == "S304-14" else [])
            self.assertEqual([c.check_id for c in calculate_wall(
                replace(high, seismic_panel_reinforcement_confirmed=True)).checks if c.level != "pass"], [])
            # Without the hazard the basis item is INCOMPLETE (a numeric item: no green message).
            missing = calculate_wall(replace(low, ie_fa_sa02=None, seismic_category=None, a371_confirmed=True))
            pending = [c for c in missing.checks if c.level != "pass"]
            self.assertEqual([(c.check_id, c.kind, c.unresolved) for c in pending],
                             [("ip.seismic_basis_declared", "numeric", "incomplete")])


if __name__ == "__main__":
    unittest.main()
