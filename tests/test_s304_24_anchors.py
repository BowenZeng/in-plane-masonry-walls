"""Fixed S304:24 values worked by hand from the clause text (no engine helper is used for them).

There is no S304:24 textbook, so each S304:24 route gets at least one value worked out from the clauses
of CSA S304:24 (April 2024 print). Page numbers are PDF pages. Constants: phi_m = 0.60, phi_s = 0.85
(5.3.2), Es = 200 000 MPa (7.5.1). Table 4 (p147), Type S: 15 MPa units -> f'm 12.0 ungrouted, 9.0
grouted; 20 MPa units -> 15.5 ungrouted, 12.0 grouted.

The arithmetic is written out in each test so a reader can check it with a calculator.
"""

import unittest

from in_plane_engine import WallInput, calculate_wall


def wall(**overrides) -> WallInput:
    values = dict(
        edition="S304:24",
        unit_geometry_confirmed=True,
        available_vertical_development=3000.0,
        available_horizontal_development=3000.0,
        horizontal_anchorage_confirmed=True,
        horizontal_continuity_confirmed=True,
    )
    values.update(overrides)
    return WallInput(**values)


# Fully grouted 4000 x 6000 x 190 mm, 20 MPa Type S units (f'm = 12.0), 4-20M, 15M bond beams at 400 mm.
FULL_GROUT_A = dict(
    length=4000.0,
    height=6000.0,
    nominal_unit_strength=20.0,
    bar_size="20M",
    bar_count=4,
    factored_axial=300.0,
    factored_moment=600.0,
    factored_shear=250.0,
    dead_load_compression=250.0,
    horizontal_reinforcement_type="Bond beam bars",
    horizontal_bar_size="15M",
    horizontal_reinforcement_area=200.0,
    horizontal_reinforcement_spacing=400.0,
)

# Fully grouted 3000 x 6000 x 190 mm, 20 MPa Type S units (f'm = 12.0), 8-15M at 400 mm, no horizontal steel.
FULL_GROUT_B = dict(
    length=3000.0,
    height=6000.0,
    nominal_unit_strength=20.0,
    bar_size="15M",
    bar_count=8,
    factored_axial=100.0,
    factored_moment=300.0,
    factored_shear=120.0,
    dead_load_compression=80.0,
)

# Hollow unreinforced 3000 x 3000 x 190 mm, 15 MPa Type S units (f'm = 12.0), face shells 36.2 mm.
URM_HOLLOW = dict(
    wall_type="Unreinforced masonry",
    unreinforced_condition="Hollow ungrouted",
    length=3000.0,
    height=3000.0,
    bar_count=0,
    factored_axial=50.0,
    factored_moment=58.4,
    factored_shear=19.5,
    dead_load_compression=31.6,
)


class FullyGroutedSimplifiedTests(unittest.TestCase):
    def test_simplified_with_minimum_shear_steel(self) -> None:
        # 3.2 dv (p34): dv = 0.8 lw = 3200 mm.
        # 11.10.2.7 (p95): Av,min = 0.35 t s / fy = 0.35 x 190 x 400 / 400 = 66.5 mm2 <= Av = 200 mm2,
        # so 11.10.2.5 b) (p94): beta = 0.18 and theta1 = 42 deg.
        # 11.10.2.2 (p93): Vm = 0.6 x 0.18 x sqrt(12) x 190 x 3200 x 1.0 = 227 466.8 N = 227.467 kN.
        # 11.10.2.3 (p93): dv cot 42 = 3200 x 1.110613 = 3553.96 mm <= hw = 6000;
        #   Vs = 0.85 x 200 x 400 x 3553.96 / 400 = 604 173.2 N = 604.173 kN.
        # 11.10.2.1 (p93): Vr,max = 0.25 x 0.6 x 12 x 190 x 3200 x 1.0 = 1 094 400 N; Vr = 831.640 kN.
        shear = calculate_wall(wall(shear_method="Simplified", **FULL_GROUT_A)).shear
        self.assertEqual(shear.effective_depth, 3200.0)
        self.assertAlmostEqual(shear.minimum_horizontal_area_2024, 66.5, places=6)
        self.assertAlmostEqual(shear.beta, 0.18, places=9)
        self.assertAlmostEqual(shear.theta_degrees, 42.0, places=9)
        self.assertAlmostEqual(shear.masonry_resistance, 227.467, places=3)
        self.assertAlmostEqual(shear.steel_resistance, 604.173, places=3)
        self.assertAlmostEqual(shear.maximum_resistance, 1094.400, places=3)
        self.assertAlmostEqual(shear.resistance, 831.640, places=3)

    def test_minimum_shear_steel_is_reported_only_where_11_10_2_7_applies(self) -> None:
        # Review 2026-12-03. 11.10.2.7 (p95) is headed "Minimum area of shear reinforcement for
        # fully-grouted walls": Av = 0.35 t s / fy "for fully-grouted masonry". It needs the spacing s
        # of the horizontal steel, so there is nothing to report without horizontal steel, and
        # partially grouted masonry takes its beta and theta from 11.10.2.5 a) / 11.10.2.6.1 (p94).
        steel = dict(
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=400.0,
        )
        full = "Fully grouted reinforced masonry"
        partial = "Partially grouted reinforced masonry"
        # Fully grouted, steel at 400 mm: 0.35 x 190 x 400 / 400 = 66.5 mm2.
        self.assertAlmostEqual(calculate_wall(WallInput(edition="S304:24", wall_type=full, **steel)).shear.minimum_horizontal_area_2024, 66.5, places=6)
        # Fully grouted, no horizontal steel: no spacing, nothing to report.
        self.assertIsNone(calculate_wall(WallInput(edition="S304:24", wall_type=full)).shear.minimum_horizontal_area_2024)
        # Partially grouted: 11.10.2.7 does not apply, with or without steel.
        self.assertIsNone(calculate_wall(WallInput(edition="S304:24", wall_type=partial, **steel)).shear.minimum_horizontal_area_2024)
        self.assertIsNone(calculate_wall(WallInput(edition="S304:24", wall_type=partial)).shear.minimum_horizontal_area_2024)
        # S304-14 has no such clause.
        self.assertIsNone(calculate_wall(WallInput(edition="S304-14", wall_type=full, **steel)).shear.minimum_horizontal_area_2024)

    def test_steel_lever_arm_is_capped_at_the_wall_height(self) -> None:
        # 11.10.2.3 (p93): "dv cot theta1 shall not exceed hw". hw = 3000 < 3553.96 mm, so
        # Vs = 0.85 x 200 x 400 x 3000 / 400 = 510 000 N; Vr = 227.467 + 510.000 = 737.467 kN.
        shear = calculate_wall(wall(shear_method="Simplified", **dict(FULL_GROUT_A, height=3000.0))).shear
        self.assertAlmostEqual(shear.steel_resistance, 510.000, places=3)
        self.assertAlmostEqual(shear.resistance, 737.467, places=3)

    def test_simplified_without_shear_steel_uses_vertical_bar_spacing(self) -> None:
        # No horizontal steel: 11.10.2.5 c) (p94) beta = 230 / (1000 + 1.4 dv) = 230 / 4360 = 0.052752.
        # 11.10.2.5 d) may replace dv by zs = bar spacing = (3000 - 2 x 100) / 7 = 400 mm when the vertical
        # bar area >= 0.002 t zs = 0.002 x 190 x 400 = 152 mm2 (15M = 200 mm2: met), so
        # beta = 230 / (1000 + 1.4 x 400) = 230 / 1560 = 0.1474359.
        # Vm = 0.6 x 0.1474359 x sqrt(12) x 190 x 2400 = 139 736.5 N = 139.737 kN; Vs = 0.
        shear = calculate_wall(wall(shear_method="Simplified", **FULL_GROUT_B)).shear
        self.assertAlmostEqual(shear.beta, 230.0 / 1560.0, places=9)
        self.assertAlmostEqual(shear.masonry_resistance, 139.737, places=3)
        self.assertAlmostEqual(shear.steel_resistance, 0.0, places=9)
        # 11.10.2.1: Vr,max = 0.25 x 0.6 x 12 x 190 x 2400 = 820 800 N.
        self.assertAlmostEqual(shear.maximum_resistance, 820.800, places=3)
        self.assertAlmostEqual(shear.resistance, 139.737, places=3)

    def test_both_routes_are_reported_whichever_is_selected(self) -> None:
        # C3: the app shows the simplified and the general Vr side by side (values from the tests above
        # and below: 831.640 kN and 825.394 kN for wall A).
        shear = calculate_wall(wall(shear_method="Simplified", **FULL_GROUT_A)).shear
        self.assertAlmostEqual(shear.simplified_resistance, 831.640, places=3)
        self.assertAlmostEqual(shear.general_resistance, 825.394, places=3)


class FullyGroutedGeneralTests(unittest.TestCase):
    def test_general_method_with_minimum_shear_steel(self) -> None:
        # 11.10.2.6.3 (p95): eps_x = (Mf/dv + Vf + 0.5 Nf) / (2 Es As).
        # a) Mf not less than Vf dv = 250 x 3.2 = 800 kN-m > 600, so Mf = 800 kN-m; Nf = -300 kN.
        #    Mf/dv + Vf + 0.5 Nf = 250 000 + 250 000 - 150 000 = 350 000 N.
        # b) bars within 0.5 lw = 2000 mm of the tension face: 20M at 2633.3 and 3900 mm, As = 600 mm2.
        # eps_x = 350 000 / (2 x 200 000 x 600) = 0.00145833 (between 0 and 0.003, d)).
        # 11.10.2.6.2 (p95): Av >= Av,min, so ze = 300 mm.
        # 11.10.2.6.1 (p94): beta = 0.40 / (1 + 1500 x 0.00145833) x 1300 / (1000 + 300) = 0.40 / 3.1875
        #   = 0.1254902.  11.10.2.6.4 (p95): theta1 = 29 + 7000 x 0.00145833 = 39.20833 deg.
        # Vm = 0.6 x 0.1254902 x sqrt(12) x 190 x 3200 = 158 582.5 N = 158.582 kN.
        # dv cot theta1 = 3200 x 1.225757 = 3922.42 mm <= 6000; Vs = 0.85 x 200 x 400 x 3922.42 / 400
        #   = 666 811.9 N; Vr = 825.394 kN (< Vr,max 1094.4).
        shear = calculate_wall(wall(shear_method="General", **FULL_GROUT_A)).shear
        self.assertAlmostEqual(shear.epsilon_x, 0.35 / 240.0, places=12)
        self.assertEqual(shear.ze, 300.0)
        self.assertAlmostEqual(shear.beta, 0.40 / 3.1875, places=9)
        self.assertAlmostEqual(shear.theta_degrees, 29.0 + 7000.0 * 0.35 / 240.0, places=9)
        self.assertAlmostEqual(shear.masonry_resistance, 158.582, places=3)
        self.assertAlmostEqual(shear.steel_resistance, 666.812, places=3)
        self.assertAlmostEqual(shear.resistance, 825.394, places=3)

    def test_general_method_without_shear_steel_coarse_and_fine_grout(self) -> None:
        # Wall B: Mf = max(300, 120 x 2.4 = 288) = 300 kN-m; Mf/dv + Vf + 0.5 Nf
        #   = 125 000 + 120 000 - 50 000 = 195 000 N.
        # As: 15M bars at 1700, 2100, 2500, 2900 mm (within 1500 mm of the tension face) = 800 mm2.
        # eps_x = 195 000 / (2 x 200 000 x 800) = 0.000609375; theta1 = 29 + 4.265625 = 33.265625 deg.
        # 11.10.2.6.2 (p95): no Av, so ze = ga zs with zs = lesser of dv and the bar spacing 400 mm
        #   (area 200 >= 0.002 x 190 x 400 = 152 mm2). Coarse grout ga = 1.4: ze = 560;
        #   beta = 0.40 / 1.9140625 x 1300 / 1560 = 0.1741497; Vm = 0.6 x beta x sqrt(12) x 190 x 2400
        #   = 165 055.3 N. Fine grout ga = 1.7: ze = 680; beta = 0.40 / 1.9140625 x 1300 / 1680
        #   = 0.1617104; Vm = 153 265.6 N.
        coarse = calculate_wall(wall(shear_method="General", grout_type="Coarse", **FULL_GROUT_B)).shear
        fine = calculate_wall(wall(shear_method="General", grout_type="Fine", **FULL_GROUT_B)).shear
        self.assertAlmostEqual(coarse.epsilon_x, 0.000609375, places=12)
        self.assertAlmostEqual(coarse.theta_degrees, 33.265625, places=9)
        self.assertAlmostEqual(coarse.ze, 560.0, places=9)
        self.assertAlmostEqual(fine.ze, 680.0, places=9)
        self.assertAlmostEqual(coarse.beta, 0.1741497, places=7)
        self.assertAlmostEqual(fine.beta, 0.1617104, places=7)
        self.assertAlmostEqual(coarse.masonry_resistance, 165.055, places=3)
        self.assertAlmostEqual(fine.masonry_resistance, 153.266, places=3)


class PartiallyGroutedShearTests(unittest.TestCase):
    def test_partially_grouted_beta_theta_and_gamma(self) -> None:
        # 5000 x 5000 x 190 mm, 15 MPa Type S units: ungrouted f'm 12.0, grouted 9.0 (Table 4 p147).
        # 5-15M at 1200 mm, grouted cells 200 mm wide; face shells 36.2 mm.
        # 11.3 (p86) Ae = 5 x 200 x 190 + 4000 x 2 x 36.2 = 190 000 + 289 600 = 479 600 mm2.
        # Area-weighted f'm = (190 000 x 9 + 289 600 x 12) / 479 600 = 10.811510 MPa.
        # 11.10.2.2 (p93): gamma_g = Ae/Ag = 479 600 / 950 000 = 0.5048, not more than 0.5 -> 0.5.
        # dv = 4000; Mf/(Vf dv) = 1000 / (200 x 4) = 1.25 -> 1.0 (11.10.2.6.1 where-list, p94).
        # 11.10.2.5 a) -> 11.10.2.6.1 (p94): beta = 0.16 (2 - 1.0) + 0.25 x 193 000 / (sqrt(10.81151) x 190 x 4000)
        #   = 0.16 + 0.0193081 = 0.1793081.
        # Vm = 0.6 x 0.1793081 x 3.288086 x 190 x 4000 x 0.5 = 134 424.4 N.
        # theta1 = 59 deg (11.10.2.5, 11.10.2.6.4): dv cot 59 = 2403.44 mm; 15M bond beams at 800 mm:
        #   Vs = 0.85 x 200 x 400 x 2403.44 / 800 = 204 292.6 N.
        # Vr,max = 0.25 x 0.6 x 10.81151 x 190 x 4000 x 0.5 = 616 256.0 N; Vr = 338.717 kN.
        result = calculate_wall(
            wall(
                wall_type="Partially grouted reinforced masonry",
                partial_grout_method="Discrete",
                length=5000.0,
                height=5000.0,
                bar_count=5,
                factored_axial=200.0,
                factored_moment=1000.0,
                factored_shear=200.0,
                dead_load_compression=193.0,
                horizontal_reinforcement_type="Bond beam bars",
                horizontal_bar_size="15M",
                horizontal_reinforcement_area=200.0,
                horizontal_reinforcement_spacing=800.0,
            )
        )
        self.assertAlmostEqual(result.section.area, 479600.0, places=6)
        self.assertAlmostEqual(result.section.weighted_fm, 5185200.0 / 479600.0, places=9)
        self.assertEqual(result.section.gamma_g, 0.5)
        shear = result.shear
        self.assertAlmostEqual(shear.beta, 0.1793081, places=7)
        self.assertEqual(shear.theta_degrees, 59.0)
        self.assertAlmostEqual(shear.masonry_resistance, 134.424, places=3)
        self.assertAlmostEqual(shear.steel_resistance, 204.293, places=3)
        self.assertAlmostEqual(shear.maximum_resistance, 616.256, places=3)
        self.assertAlmostEqual(shear.resistance, 338.717, places=3)


class UnreinforcedShearTests(unittest.TestCase):
    def test_unreinforced_shear_as_printed_without_root_fm(self) -> None:
        # 8.10.2.3 (p62) as printed in April 2024: vm = 0.16 (2 - Mf/(Vf dv)), no sqrt(f'm).
        # dv = 2400; Mf/(Vf dv) = 58.4 / (19.5 x 2.4) = 1.248 -> 1.0, so vm = 0.16 MPa.
        # 8.10.2.1 (p62): gamma_g = Ae/Ag = 2 x 36.2 x 3000 / (190 x 3000) = 0.3810526.
        # Vr = 0.6 x (0.16 x 190 x 2400 + 0.25 x 31 600) x 0.3810526 = 0.6 x 80 860 x 0.3810526 = 18 487.1 N.
        # Upper limit 0.4 x 0.6 x sqrt(12) x 190 x 2400 x 0.3810526 = 144 461.4 N.
        result = calculate_wall(wall(**URM_HOLLOW))
        self.assertAlmostEqual(result.shear.masonry_shear_strength, 0.16, places=12)
        self.assertAlmostEqual(result.shear.resistance, 18.487, places=3)
        self.assertAlmostEqual(result.shear.maximum_resistance, 144.461, places=3)
        # C4: the printed equation is used and the result says so.
        self.assertIn("8.10.2.3 as printed in the April 2024 edition", result.shear.method)
        self.assertIn("June 2025 errata not applied", result.shear.method)

    def test_unreinforced_squat_upper_limit(self) -> None:
        # 8.10.2.2 (p62): hw/lw = 2100/3000 = 0.7 < 1 and the distribution is confirmed:
        # limit x (2 - 0.7) = 144 461.4 x 1.3 = 187 799.8 N.
        result = calculate_wall(wall(**dict(URM_HOLLOW, height=2100.0, squat_shear_distribution_confirmed=True)))
        self.assertAlmostEqual(result.shear.maximum_resistance, 187.800, places=3)


class SlidingTests(unittest.TestCase):
    def test_reinforced_sliding_has_no_phi_m(self) -> None:
        # 11.10.5.1 (p96): Vr = mu C, printed without phi_m. C (3.2, p33) = Pd + phi_s As fy of the vertical
        # steel developed on both sides = 227 700 + 0.85 x 5 x 200 x 400 = 567 700 N.
        # mu = 1.0: 567.7 kN; mu = 0.7: 397.39 kN.
        base = dict(length=5000.0, height=5000.0, bar_count=5, dead_load_compression=227.7)
        self.assertAlmostEqual(calculate_wall(wall(**base)).sliding.resistance, 567.700, places=6)
        self.assertAlmostEqual(
            calculate_wall(wall(sliding_friction=0.7, **base)).sliding.resistance, 397.390, places=6
        )

    def test_unreinforced_sliding_between_courses_and_at_the_base(self) -> None:
        # 8.10.5 (p63): between courses Vr = 0.16 phi_m sqrt(f'm) Auc + mu Pd, with Auc = 0.5 Ae entered
        #   = 0.5 x 2 x 36.2 x 3000 = 108 600 mm2: 0.16 x 0.6 x sqrt(12) x 108 600 + 1.0 x 31 600
        #   = 36 115.3 + 31 600 = 67 715.3 N.
        # At the support: Vr = mu C, C = Pd (no dowels) = 31 600 N; mu = 0.7 -> 22 120 N.
        course = calculate_wall(
            wall(sliding_plane="Between masonry courses", uncracked_area_fraction=0.5, **URM_HOLLOW)
        )
        self.assertAlmostEqual(course.sliding.uncracked_area, 108600.0, places=6)
        self.assertAlmostEqual(course.sliding.resistance, 67.715, places=3)
        support = calculate_wall(wall(sliding_friction=0.7, **URM_HOLLOW))
        self.assertAlmostEqual(support.sliding.resistance, 22.120, places=6)


class SquatFlexureTests(unittest.TestCase):
    def test_squat_wall_effective_depth_limited_by_height(self) -> None:
        # Fully grouted 6000 x 3000 x 190 mm, 15 MPa Type S (f'm 9.0), 4-15M at 100, 2033.3, 3966.7, 5900;
        # Pf = 0. 11.2.6.1 (p85-86): block force per mm = 0.85 x 0.6 x 9.0 x 190 = 872.1 N/mm, beta1 = 0.8.
        # Three bars yield in tension: T = 3 x 0.85 x 200 x 400 = 204 000 N; a = 204 000 / 872.1 = 233.92;
        # c = a / 0.8 = 292.40 mm (bar at 100 mm in compression, untied, ignored: 11.2.7 p86; bar at
        # 2033.3 mm strain 0.0179 > 0.002, yielded).
        # 11.2.8 (p86): hw/lw = 0.5 < 1; dew = lesser of 0.67 x 6000 = 4020, 0.7 x 3000 = 2100 and the
        # centroid of the tension bars (2033.3 + 3966.7 + 5900) / 3 = 3966.7 -> 2100 mm.
        # Mr = T (dew - a/2) = 204 000 x (2100 - 116.96) = 404.540 kN-m (regular analysis: 785.340).
        result = calculate_wall(
            wall(length=6000.0, height=3000.0, bar_count=4, factored_axial=0.0, factored_moment=100.0,
                 factored_shear=50.0)
        )
        self.assertAlmostEqual(result.moment_resistance, 404.540, places=3)

    def test_squat_wall_effective_depth_at_the_tension_steel_centroid(self) -> None:
        # Fully grouted 6000 x 5800 x 190 mm, 15 MPa Type S (f'm 9.0), 13-15M at 483.33 mm, Pf = 0.
        # Strain compatibility (11.2.1-11.2.7) by trial on c: c = 976.54 mm, a = 781.23 mm,
        # Cm = 872.1 x 781.23 = 681 312 N; 11 bars in tension (1066.7 ... 5900 mm; the first one elastic,
        # 0.85 x 200 x 200 000 x 0.003 x (1066.67 - 976.54) / 976.54 = 9 414 N), sum T = 681 312 N.
        # 11.2.8 (p86): hw/lw = 0.967 < 1; centroid of the tension bars = (1066.67 + 5900) / 2 = 3483.33 mm,
        # less than 0.67 lw = 4020 and 0.7 hw = 4060, so dew = 3483.33 mm (dew symbol, 3.2 p34).
        # Mr = Cm (lw/2 - a/2) + T (dew - lw/2) = 681 312 x (3000 - 390.62) + 681 312 x (3483.33 - 3000)
        #   = 2107.106 kN-m.
        result = calculate_wall(
            wall(length=6000.0, height=5800.0, bar_count=13, factored_axial=0.0, factored_moment=100.0,
                 factored_shear=50.0)
        )
        self.assertAlmostEqual(result.moment_resistance, 2107.106, places=3)


class AxialCapTests(unittest.TestCase):
    def test_maximum_axial_resistance(self) -> None:
        # 11.4.1 (p86): Pr(max) = 0.80 (0.85 phi_m f'm Ae) = 0.80 x 0.85 x 0.6 x 12.0 x 190 x 4000
        #   = 3 720 960 N (untied bars, 11.4.2 not used).
        result = calculate_wall(wall(**FULL_GROUT_A))
        self.assertAlmostEqual(result.axial_cap, 3720.960, places=6)
        self.assertEqual(result.section.fm_grouted, 12.0)


if __name__ == "__main__":
    unittest.main()
