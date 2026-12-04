"""Group 3 of the 2026-12-03 audit: reinforced shear and sliding.

Every expected value is worked by hand from the clause text (page numbers are
PDF pages of the supplied S304-14 file and of the current CSA S304:24 print:
April 2024, incl. June 2025 errata, 182 PDF pages), not by calling engine
helpers.
"""

from dataclasses import replace
import math
import pathlib
import sys
import unittest


sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from in_plane_engine import WallInput, calculate_wall  # noqa: E402


def level(result, title):
    return next((c.level for c in result.checks if c.title == title), None)


def detail(result, title):
    return next(c.detail for c in result.checks if c.title == title)


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)


class HorizontalSteelRequiredForShear(unittest.TestCase):
    """B1: 10.15.1.4 (S304-14 p84) and 11.15.1.4 (S304:24 p101) apply "where
    horizontal reinforcement is required to resist in-plane shear forces";
    12.4.11.2 (p103) / 13.4.11.2 (p120) to "transverse reinforcement provided
    for shear". Bar fit 12.1.3 / 13.1.3, wire size 12.1.4 / 13.1.4 (all
    reinforcement, 12.1.6 p97 / 13.1.6 p114) and the 2 % limit 10.15.2 /
    11.15.2 apply whether or not the steel is required.

    Audit wall: lw = hw = 4000, t = 190, fully grouted, 15 MPa units, Type S,
    4-15M at 100 mm from the ends, Pf = 200 kN, Pd = 227.7 kN, Mf = 400 kN-m.
    """

    def setUp(self):
        self.wall = WallInput(
            length=4000.0,
            height=4000.0,
            bar_count=4,
            factored_axial=200.0,
            factored_moment=400.0,
            factored_shear=100.0,
            dead_load_compression=227.7,
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=2400.0,
            horizontal_anchorage_confirmed=False,
            horizontal_continuity_confirmed=False,
        )
        # S304-14 10.10.2.1 (p80), 10.10.2.3 (p81): f'm = 7.5 MPa (Table 4
        # p131, 15 MPa, Type S, grouted); dv = 0.8 lw = 3200 mm (4 distributed
        # bars); Mf/(Vf dv) = 400e6 / (100e3 x 3200) = 1.25 -> 1.0;
        # vm = 0.16 (2 - 1) sqrt(7.5) = 0.438178 MPa.
        vm = 0.16 * (2.0 - 1.0) * math.sqrt(7.5)
        self.vm_14 = 0.6 * (vm * 190.0 * 3200.0 + 0.25 * 227_700.0) / 1000.0  # 194.002 kN
        self.vrmax_14 = 0.4 * 0.6 * math.sqrt(7.5) * 190.0 * 3200.0 / 1000.0  # 399.618 kN

    def test_hand_value_of_vr_without_horizontal_steel(self):
        self.assertAlmostEqual(self.vm_14, 194.002, places=3)
        result = calculate_wall(self.wall)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertAlmostEqual(result.shear.resistance_without_horizontal, self.vm_14, places=6)
        self.assertEqual(trace(result, "Vr without Av").clause, "10.15.1.4")
        self.assertIn("not required", trace(result, "Vr without Av").equation)

    def test_rules_of_unneeded_steel_are_information_and_steel_is_not_credited(self):
        # Vf = 100 kN <= 194.0 kN: bond beams at 2400 mm (> min(2400, 0.5 x 4000)
        # = 2000 mm), not anchored and not continuous. The audit (B1) found
        # three blocks here; none of the three rules applies.
        result = calculate_wall(self.wall)
        for title in (
            "Horizontal shear-reinforcement spacing",
            "Horizontal shear-reinforcement anchorage",
            "Horizontal reinforcement continuity",
        ):
            self.assertEqual(level(result, title), "warning", title)
            self.assertIn("Not required for in-plane shear", detail(result, title))
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(result.shear.resistance, self.vm_14, places=6)
        self.assertEqual(level(result, "Diagonal shear"), "pass")
        # The 2 % maximum and the bar fit still apply (and pass here).
        self.assertEqual(level(result, "Maximum horizontal reinforcement"), "pass")
        self.assertEqual(level(result, "Bond-beam bar fit in masonry space"), "pass")

    def test_same_rules_block_when_the_steel_is_required(self):
        # Vf = 200 kN, Mf = 800 kN-m: Mf/(Vf dv) = 800e6 / (200e3 x 3200) =
        # 1.25 -> 1.0, so Vr without steel is again 194.0 kN < Vf.
        result = calculate_wall(replace(self.wall, factored_shear=200.0, factored_moment=800.0))
        self.assertTrue(result.shear.horizontal_steel_required)
        self.assertAlmostEqual(result.shear.resistance_without_horizontal, self.vm_14, places=6)
        for title in (
            "Horizontal shear-reinforcement spacing",
            "Horizontal shear-reinforcement anchorage",
            "Horizontal reinforcement continuity",
        ):
            self.assertEqual(level(result, title), "blocked", title)
        self.assertIn("Required for in-plane shear", detail(result, "Horizontal shear-reinforcement spacing"))

    def test_boundary_vf_equal_to_vr_without_steel_is_not_required(self):
        result = calculate_wall(replace(self.wall, factored_shear=self.vm_14))
        # Mf/(Vf dv) = 400e6 / (194002 x 3200) = 0.644: vm changes with Vf,
        # so recompute: vm = 0.16 (2 - 0.644) sqrt(7.5).
        ratio = 400e6 / (self.vm_14 * 1000.0 * 3200.0)
        vm = 0.16 * (2.0 - ratio) * math.sqrt(7.5)
        vr0 = 0.6 * (vm * 190.0 * 3200.0 + 0.25 * 227_700.0) / 1000.0
        self.assertAlmostEqual(result.shear.resistance_without_horizontal, vr0, places=6)
        self.assertFalse(result.shear.horizontal_steel_required)

    def test_unneeded_steel_that_meets_every_rule_is_credited(self):
        # Bond beams 15M at 1200 mm (<= 2000), anchored, continuous, developed
        # (ld = 411 mm <= 600 mm). Vs = 0.60 phi_s Av fy dv / s
        # = 0.60 x 0.85 x 200 x 400 x 3200 / 1200 = 108.8 kN (10.10.2.1 p80).
        result = calculate_wall(
            replace(
                self.wall,
                horizontal_reinforcement_spacing=1200.0,
                horizontal_anchorage_confirmed=True,
                horizontal_continuity_confirmed=True,
            )
        )
        vs = 0.60 * 0.85 * 200.0 * 400.0 * 3200.0 / 1200.0 / 1000.0
        self.assertAlmostEqual(result.shear.steel_resistance, vs, places=6)
        self.assertAlmostEqual(result.shear.resistance, min(self.vm_14 + vs, self.vrmax_14), places=6)
        for title in (
            "Horizontal shear-reinforcement spacing",
            "Horizontal shear-reinforcement anchorage",
            "Horizontal reinforcement continuity",
            "Bond-beam-bar development",
        ):
            self.assertEqual(level(result, title), "pass", title)

    def test_unneeded_steel_at_too_wide_spacing_is_not_credited(self):
        # Anchored, continuous and developed, but s = 2400 > 2000 mm.
        result = calculate_wall(
            replace(self.wall, horizontal_anchorage_confirmed=True, horizontal_continuity_confirmed=True)
        )
        self.assertEqual(level(result, "Horizontal shear-reinforcement spacing"), "warning")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(result.shear.resistance, self.vm_14, places=6)

    def test_unneeded_bond_beam_development_is_information(self):
        result = calculate_wall(
            replace(
                self.wall,
                horizontal_reinforcement_spacing=1200.0,
                horizontal_anchorage_confirmed=True,
                horizontal_continuity_confirmed=True,
                available_horizontal_development=100.0,
            )
        )
        self.assertEqual(level(result, "Bond-beam-bar development"), "warning")
        self.assertEqual(result.shear.steel_resistance, 0.0)

    def test_wire_size_and_two_percent_still_block_when_not_required(self):
        # Joint wire 5.5 mm in a 10 mm joint: 12.1.4 limit min(10/2, 5) = 5.0 mm.
        wire = replace(
            self.wall,
            horizontal_reinforcement_type="Joint reinforcement",
            horizontal_reinforcement_area=21.0,
            horizontal_reinforcement_spacing=800.0,
            joint_wire_diameter=5.5,
            mortar_joint_thickness=10.0,
        )
        result = calculate_wall(wire)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertEqual(level(result, "Joint-reinforcement wire diameter"), "blocked")
        self.assertEqual(level(result, "Horizontal shear-reinforcement spacing"), "warning")
        # 2 %: Av / (t min(s, 4t)) = 1000 / (190 x 200) = 2.63 % > 2 % (10.15.2 p85).
        heavy = calculate_wall(replace(self.wall, horizontal_reinforcement_area=1000.0, horizontal_reinforcement_spacing=200.0))
        self.assertFalse(heavy.shear.horizontal_steel_required)
        self.assertEqual(level(heavy, "Maximum horizontal reinforcement"), "blocked")

    def test_s304_24_needs_the_steel_on_the_same_wall(self):
        # S304:24: f'm = 9.0 MPa (Table 4 p149). Fully grouted, Av = 0 <
        # Av,min, so 11.10.2.5 c) (p96): zs = dv = 3200 mm because one 15M
        # (200 mm2) < 0.002 x 190 x 1266.7 = 481 mm2 (11.10.2.6.2 p96-97);
        # beta = 230 / (1000 + 1.4 x 3200) = 0.041971; Vm = phi_m beta sqrt(f'm)
        # t dv = 0.6 x 0.041971 x 3 x 190 x 3200 = 45.93 kN (11.10.2.2 p95).
        # General: As = 2 bars = 400 mm2 (bars at 2633 and 3900 mm);
        # eps_x = (400e6/3200 + 100e3 + 0.5 x (-200e3)) / (2 x 200000 x 400)
        # = 0.00078125; ze = 1.4 x 3200 = 4480; beta = 0.40/(1 + 1.171875) x
        # 1300/5480 = 0.043691; Vm = 47.82 kN. Lower route: 45.93 kN < Vf = 100.
        beta = 230.0 / (1000.0 + 1.4 * 3200.0)
        vm_simplified = 0.6 * beta * 3.0 * 190.0 * 3200.0 / 1000.0
        eps = (400e6 / 3200.0 + 100e3 - 0.5 * 200e3) / (2.0 * 200_000.0 * 400.0)
        beta_general = 0.40 / (1.0 + 1500.0 * eps) * 1300.0 / (1000.0 + 4480.0)
        vm_general = 0.6 * beta_general * 3.0 * 190.0 * 3200.0 / 1000.0
        self.assertAlmostEqual(vm_simplified, 45.933, places=3)
        result = calculate_wall(replace(self.wall, edition="S304:24"))
        self.assertAlmostEqual(result.shear.resistance_without_horizontal, min(vm_simplified, vm_general), places=6)
        self.assertTrue(result.shear.horizontal_steel_required)
        for title in (
            "Horizontal shear-reinforcement spacing",
            "Horizontal shear-reinforcement anchorage",
            "Horizontal reinforcement continuity",
        ):
            self.assertEqual(level(result, title), "blocked", title)
        self.assertEqual(trace(result, "Vr without Av").clause, "11.15.1.4")

    def test_stack_pattern_always_needs_the_steel(self):
        # 10.10.4 (p81): continuous horizontal steel ties the head joints for
        # in-plane shear, so 10.15.1.4 applies even though Vf <= Vr without it.
        result = calculate_wall(replace(self.wall, bond_pattern="Stack pattern"))
        self.assertTrue(result.shear.horizontal_steel_required)
        self.assertEqual(level(result, "Horizontal shear-reinforcement spacing"), "blocked")
        self.assertIn("stack pattern", detail(result, "Horizontal shear-reinforcement spacing"))

    def test_unreinforced_walls_are_not_routed_into_the_rule(self):
        urm = WallInput(wall_type="Unreinforced masonry", bar_count=0, factored_shear=20.0, factored_moment=50.0)
        result = calculate_wall(urm)
        self.assertIsNone(result.shear.horizontal_steel_required)
        self.assertIsNone(result.shear.resistance_without_horizontal)

    def test_seismic_minimum_still_counts_steel_not_required_for_shear(self):
        # lw = 2000: 10.15.1.4 bond-beam limit min(2400, 1000) = 1000 mm, but
        # the seismic minimum 16.4.5.4 (p117) allows 1200 mm. Bond beams 15M at
        # 1100 mm: not required for shear (warning, Vs = 0), still counted in
        # rho_h = 200 / (190 x 1100) = 0.096 % >= 0.067 % (16.4.5.1).
        wall = replace(
            self.wall,
            length=2000.0,
            height=3000.0,
            bar_count=3,
            factored_moment=50.0,
            factored_shear=30.0,
            horizontal_reinforcement_spacing=1100.0,
            horizontal_anchorage_confirmed=True,
            horizontal_continuity_confirmed=True,
            ie_fa_sa02=0.4,
        )
        result = calculate_wall(wall)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertEqual(level(result, "Horizontal shear-reinforcement spacing"), "warning")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertEqual(level(result, "Seismic minimum horizontal reinforcement"), "pass")
        self.assertIn(f"{100.0 * 200.0 / (190.0 * 1100.0):.3f}%", detail(result, "Seismic minimum horizontal reinforcement"))


class EpsilonXDoublingUnderTension(unittest.TestCase):
    """B4: S304:24 11.10.2.6.3 e) (p97) doubles eps_x only if the axial
    tension is large enough to crack the flexural compression face. The
    general method stays required for any net tension (11.10.2.4, p96).

    Audit wall: 3000 x 3000 x 190, fully grouted, 15 MPa units, Type S
    (f'm = 9.0 MPa, Table 4 p149), 8-15M at 100 mm from the ends (s = 400),
    Pf = -100 kN, Pd = 60 kN, Vf = 171 kN, no horizontal steel.
    """

    def setUp(self):
        self.wall = WallInput(
            edition="S304:24",
            length=3000.0,
            height=3000.0,
            bar_count=8,
            factored_axial=-100.0,
            factored_moment=246.2,
            factored_shear=171.0,
            dead_load_compression=60.0,
            horizontal_reinforcement_type="None",
            horizontal_reinforcement_area=0.0,
        )
        # dv = 0.8 x 3000 = 2400 (3.2 p35). zs = min(dv, 400) = 400 because
        # 200 >= 0.002 x 190 x 400 = 152 mm2; ze = 1.4 x 400 = 560 (11.10.2.6.2).
        # As = 4 bars within 0.5 lw of the tension face (1700, 2100, 2500,
        # 2900 mm) = 800 mm2 (11.10.2.6.3 b). Mf is taken not less than
        # Vf dv = 171e3 x 2400 = 410.4e6 N-mm (a), Nf = +100e3 N (tension +):
        # eps_x = (410.4e6/2400 + 171e3 + 0.5 x 100e3) / (2 x 200000 x 800)
        #       = 392000 / 320e6 = 0.001225.
        self.eps = (410.4e6 / 2400.0 + 171e3 + 0.5 * 100e3) / (2.0 * 200_000.0 * 800.0)

    @staticmethod
    def vm(eps):
        # 11.10.2.6.1 (p96) and 11.10.2.2 (p95): beta = 0.40/(1 + 1500 eps) x
        # 1300/(1000 + ze); Vm = phi_m beta sqrt(f'm) t dv gamma_g.
        beta = 0.40 / (1.0 + 1500.0 * eps) * 1300.0 / (1000.0 + 560.0)
        return 0.6 * beta * math.sqrt(9.0) * 190.0 * 2400.0 / 1000.0

    def test_compression_face_still_in_compression_is_not_doubled(self):
        # Pf/Ae + Mf/S = -100e3/570e3 + 246.2e6/(190 x 3000^2 / 6 = 285e6)
        #             = -0.1754 + 0.8639 = +0.6884 MPa: not cracked.
        face = -100e3 / 570e3 + 246.2e6 / 285e6
        self.assertAlmostEqual(face, 0.6884, places=4)
        result = calculate_wall(self.wall)
        self.assertAlmostEqual(self.eps, 0.001225, places=9)
        self.assertAlmostEqual(result.shear.epsilon_x, self.eps, places=12)
        self.assertFalse(result.shear.epsilon_x_doubled)
        self.assertAlmostEqual(result.shear.compression_face_stress, face, places=9)
        self.assertAlmostEqual(result.shear.theta_degrees, 29.0 + 7000.0 * 0.001225, places=9)  # 37.575 deg
        self.assertAlmostEqual(self.vm(self.eps), 96.423, places=3)
        self.assertAlmostEqual(result.shear.resistance, self.vm(self.eps), places=6)
        self.assertIn("not doubled", trace(result, "epsilon_x").equation)
        self.assertEqual(trace(result, "epsilon_x").clause, "11.10.2.6.3")

    def test_cracked_compression_face_is_doubled(self):
        # Mf = 30 kN-m: -0.1754 + 30e6/285e6 = -0.0702 MPa < 0, cracked.
        # eps_x before doubling is the same (Vf dv governs a), so 2 x 0.001225
        # = 0.00245 <= 0.003; Vm = 58.52 kN (the audit's engine value).
        result = calculate_wall(replace(self.wall, factored_moment=30.0))
        self.assertTrue(result.shear.epsilon_x_doubled)
        self.assertLess(result.shear.compression_face_stress, 0.0)
        self.assertAlmostEqual(result.shear.epsilon_x, 2.0 * self.eps, places=12)
        self.assertAlmostEqual(self.vm(2.0 * self.eps), 58.524, places=3)
        self.assertAlmostEqual(result.shear.resistance, self.vm(2.0 * self.eps), places=6)
        self.assertIn("doubled", trace(result, "epsilon_x").equation)

    def test_threshold_is_the_zero_stress_face(self):
        # Mf/S = Pf/Ae at Mf = 0.17544 x 285e6 = 50.0 kN-m.
        self.assertFalse(calculate_wall(replace(self.wall, factored_moment=51.0)).shear.epsilon_x_doubled)
        self.assertTrue(calculate_wall(replace(self.wall, factored_moment=49.0)).shear.epsilon_x_doubled)

    def test_any_net_tension_still_uses_the_general_method(self):
        # 11.10.2.4: "significant" axial tension is not defined; kept
        # conservative: the simplified route is not used for any Pf < 0.
        result = calculate_wall(replace(self.wall, shear_method="Simplified"))
        self.assertAlmostEqual(result.shear.resistance, result.shear.general_resistance, places=9)
        self.assertIn("11.10.2.4", result.shear.method)

    def test_compression_is_not_evaluated(self):
        result = calculate_wall(replace(self.wall, factored_axial=100.0))
        self.assertIsNone(result.shear.epsilon_x_doubled)
        self.assertIsNone(result.shear.compression_face_stress)


class PdUnderNetUplift(unittest.TestCase):
    """Pd is the "axial compressive load on the section under consideration,
    based on 0.9 times dead load" (S304-14 10.10.2.1 where-list, p80; S304:24
    3.2 symbol, p38). Under net uplift (Pf < 0) there is none, so diagonal
    shear uses Pd = 0 in both editions; sliding keeps C = Pf + phi_s As fy.

    Textbook Ex 7.4(a) wall: 5000 x 5000 x 190, 15 MPa, Type S, 5-15M,
    Pd = 227.7 kN, Vf = 200 kN, Mf = 600 kN-m.
    """

    def setUp(self):
        self.wall = WallInput(
            factored_moment=600.0,
            factored_shear=200.0,
            dead_load_compression=227.7,
            horizontal_reinforcement_type="None",
            horizontal_reinforcement_area=0.0,
        )

    def test_s304_14_fully_grouted(self):
        # dv = 4000; Mf/(Vf dv) = 600e6 / (200e3 x 4000) = 0.75;
        # vm = 0.16 (2 - 0.75) sqrt(7.5) = 0.547723 MPa (10.10.2.3 p81).
        vm = 0.16 * (2.0 - 0.75) * math.sqrt(7.5)
        with_pd = 0.6 * (vm * 190.0 * 4000.0 + 0.25 * 227_700.0) / 1000.0  # 283.92 kN
        without_pd = 0.6 * (vm * 190.0 * 4000.0) / 1000.0  # 249.76 kN
        self.assertAlmostEqual(with_pd, 283.92, places=2)
        self.assertAlmostEqual(without_pd, 249.76, places=2)
        compression = calculate_wall(replace(self.wall, factored_axial=50.0))
        uplift = calculate_wall(replace(self.wall, factored_axial=-50.0))
        self.assertAlmostEqual(compression.shear.masonry_resistance, with_pd, places=6)
        self.assertAlmostEqual(compression.shear.diagonal_shear_pd, 227.7, places=9)
        self.assertAlmostEqual(uplift.shear.masonry_resistance, without_pd, places=6)
        self.assertEqual(uplift.shear.diagonal_shear_pd, 0.0)
        self.assertAlmostEqual(uplift.pd, 227.7, places=9)  # the 0.9D value itself is unchanged
        self.assertIn("Pd = 0", detail(uplift, "Factored dead-load compression"))
        self.assertTrue(trace(uplift, "Pd (diagonal shear)").equation.startswith("0: net uplift"))
        # Sliding (10.10.5.1 p82): C = Pf + phi_s As fy = -50e3 + 0.85 x 1000 x 400
        # = 290 kN; Vr = phi_m mu C = 0.6 x 1.0 x 290 = 174.0 kN.
        self.assertAlmostEqual(uplift.sliding.resistance, 0.6 * (-50.0 + 0.85 * 1000.0 * 400.0 / 1000.0), places=9)

    def test_zero_axial_load_keeps_pd(self):
        # Pf = 0 is not net tension: Pd = 0.9D stays in diagonal shear.
        result = calculate_wall(replace(self.wall, factored_axial=0.0))
        self.assertAlmostEqual(result.shear.diagonal_shear_pd, 227.7, places=9)

    def test_s304_24_partially_grouted_beta(self):
        # Discrete section: 5 grouted cells 200 mm wide (1000 mm x 190) at
        # f'm 9.0 and 4000 mm of face shells (2 x 36.2 = 72.4 mm) at 12.0 MPa
        # (Table 4 p149): Ae = 190000 + 289600 = 479600 mm2, f'm,eff =
        # (190000 x 9 + 289600 x 12) / 479600 = 10.8115 MPa, gamma_g = min(
        # 479600 / 950000, 0.5) = 0.5. 11.10.2.6.1 (p96): beta = 0.16 (2 -
        # 0.75) + 0.25 Pd / (sqrt(f'm) t dv); Vm = phi_m beta sqrt(f'm) t dv
        # gamma_g (11.10.2.2 p95).
        wall = replace(self.wall, edition="S304:24", wall_type="Partially grouted reinforced masonry")
        fm = (190_000.0 * 9.0 + 289_600.0 * 12.0) / 479_600.0
        base = math.sqrt(fm) * 190.0 * 4000.0
        beta_pd = 0.16 * 1.25 + 0.25 * 227_700.0 / base
        beta_0 = 0.16 * 1.25
        compression = calculate_wall(replace(wall, factored_axial=50.0))
        uplift = calculate_wall(replace(wall, factored_axial=-50.0))
        self.assertAlmostEqual(compression.shear.beta, beta_pd, places=9)
        self.assertAlmostEqual(uplift.shear.beta, beta_0, places=12)
        self.assertAlmostEqual(uplift.shear.masonry_resistance, 0.6 * beta_0 * base * 0.5 / 1000.0, places=6)  # 149.94 kN
        self.assertAlmostEqual(0.6 * beta_0 * base * 0.5 / 1000.0, 149.937, places=3)


class S304_14ShearDepthForTwoBarWalls(unittest.TestCase):
    """S304-14 10.10.2.1 where-list (p80): dv "need not be taken as less than
    0.8 lw for walls with flexural reinforcement distributed along the
    length". With only the two end bars that floor does not apply, and dv is
    the effective depth of 2.3 (p30): the greater of 0.9d and 0.72hb (hb = lw,
    d to the tension bar = lw - end distance). S304:24 3.2 (p35) has no
    qualifier: 0.8 lw for every wall.
    """

    def setUp(self):
        # 800 mm pier (3(t + 10) = 600, so a wall, not a column), 2-15M at 200 mm
        # from the ends, f'm = 7.5 MPa, Pd = 30 kN, Vf = 40 kN, Mf = 20 kN-m.
        self.pier = WallInput(
            length=800.0,
            height=2400.0,
            bar_count=2,
            end_bar_distance=200.0,
            factored_axial=50.0,
            factored_moment=20.0,
            factored_shear=40.0,
            dead_load_compression=30.0,
            horizontal_reinforcement_type="None",
            horizontal_reinforcement_area=0.0,
        )

    def test_short_pier_uses_0_72_lw(self):
        # d = 600; 0.9d = 540; 0.72 lw = 576 -> dv = 576 mm (was 0.8 lw = 640).
        # Mf/(Vf dv) = 20e6 / (40e3 x 576) = 0.86806; vm = 0.16 (2 - 0.86806)
        # sqrt(7.5) = 0.495991 MPa; Vm = 0.6 (vm x 190 x 576 + 0.25 x 30000)
        # = 37.07 kN; Vr,max = 0.4 x 0.6 sqrt(7.5) x 190 x 576 = 71.93 kN.
        dv = max(0.9 * 600.0, 0.72 * 800.0)
        ratio = 20e6 / (40e3 * dv)
        vm = 0.16 * (2.0 - ratio) * math.sqrt(7.5)
        vm_kn = 0.6 * (vm * 190.0 * dv + 0.25 * 30_000.0) / 1000.0
        cap = 0.4 * 0.6 * math.sqrt(7.5) * 190.0 * dv / 1000.0
        self.assertEqual(dv, 576.0)
        self.assertAlmostEqual(vm_kn, 37.07, places=2)
        result = calculate_wall(self.pier)
        self.assertEqual(result.shear.effective_depth, 576.0)
        self.assertAlmostEqual(result.shear.moment_shear_ratio, ratio, places=12)
        self.assertAlmostEqual(result.shear.masonry_resistance, vm_kn, places=6)
        self.assertAlmostEqual(result.shear.maximum_resistance, cap, places=6)
        row = trace(result, "dv")
        self.assertEqual(row.clause, "2.3 dv / 10.10.2.1")
        self.assertIn("two end bars", row.equation)

    def test_pier_where_0_9d_governs(self):
        # End distance 100: d = 700, 0.9d = 630 > 0.72 lw = 576 -> dv = 630.
        result = calculate_wall(replace(self.pier, end_bar_distance=100.0))
        self.assertAlmostEqual(result.shear.effective_depth, 0.9 * 700.0, places=9)

    def test_long_two_bar_wall_takes_0_9d_as_written(self):
        # lw = 3000, end distance 100: 0.9 x 2900 = 2610 > 0.72 x 3000 = 2160
        # -> dv = 2610 (2.3 has no upper limit).
        result = calculate_wall(replace(self.pier, length=3000.0, height=3000.0, end_bar_distance=100.0))
        self.assertAlmostEqual(result.shear.effective_depth, 2610.0, places=9)

    def test_distributed_bars_keep_0_8_lw(self):
        result = calculate_wall(replace(self.pier, bar_count=3))
        self.assertEqual(result.shear.effective_depth, 0.8 * 800.0)
        self.assertEqual(trace(result, "dv").clause, "10.10.2.1")

    def test_s304_24_keeps_0_8_lw_for_two_bars(self):
        result = calculate_wall(replace(self.pier, edition="S304:24"))
        self.assertEqual(result.shear.effective_depth, 0.8 * 800.0)
        self.assertEqual(trace(result, "dv").clause, "3.2 dv")

    def test_unreinforced_wall_keeps_0_8_lw(self):
        urm = WallInput(wall_type="Unreinforced masonry", bar_count=0, length=800.0, height=2400.0,
                        factored_axial=50.0, factored_moment=5.0, factored_shear=10.0)
        result = calculate_wall(urm)
        self.assertEqual(result.shear.effective_depth, 640.0)
        self.assertEqual(trace(result, "dv").clause, "7.10.2.1")


class ShearSteelAnchorageMeans(unittest.TestCase):
    """12.4.11.2 (S304-14 p103) / 13.4.11.2 (S304:24 p120): transverse
    reinforcement provided for shear shall be anchored by (a) for 15M and
    smaller bars, a standard stirrup hook (12.3 / 13.3) around longitudinal
    reinforcement, or (b) mechanical anchorage developing the yield strength
    of the bar or wire. For 20M and 25M only (b) is listed."""

    def wall(self, edition, size="15M", area=200.0, kind="Bond beam bars"):
        return WallInput(
            edition=edition,
            horizontal_reinforcement_type=kind,
            horizontal_bar_size=size,
            horizontal_reinforcement_area=area,
            horizontal_anchorage_confirmed=True,
            horizontal_continuity_confirmed=True,
        )

    def test_check_names_the_permitted_means_and_clause(self):
        for edition, clause, hook in (("S304-14", "12.4.11.2", "12.3"), ("S304:24", "13.4.11.2", "13.3")):
            result = calculate_wall(self.wall(edition))
            check = next(c for c in result.checks if c.title == "Horizontal shear-reinforcement anchorage")
            self.assertEqual(check.level, "pass")
            self.assertEqual(check.clause, clause)
            self.assertIn(f"standard stirrup hook ({hook}) around the end vertical bar (15M and smaller bars)", check.detail)
            self.assertIn("mechanical anchorage that develops the yield strength", check.detail)
            self.assertIsNone(level(result, "Anchorage means for bond-beam bars larger than 15M"))

    def test_bars_larger_than_15m_get_a_warning(self):
        for edition in ("S304-14", "S304:24"):
            for size, area in (("20M", 300.0), ("25M", 500.0)):
                result = calculate_wall(self.wall(edition, size, area))
                self.assertEqual(level(result, "Anchorage means for bond-beam bars larger than 15M"), "warning", (edition, size))
                self.assertIn("mechanical anchorage", detail(result, "Anchorage means for bond-beam bars larger than 15M"))

    def test_joint_reinforcement_gets_no_bar_size_warning(self):
        result = calculate_wall(self.wall("S304-14", area=21.0, kind="Joint reinforcement"))
        self.assertIsNone(level(result, "Anchorage means for bond-beam bars larger than 15M"))


if __name__ == "__main__":
    unittest.main()
