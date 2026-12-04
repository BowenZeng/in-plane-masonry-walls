"""Materials and unreinforced walls from the 2026-12-03 audit (group 2: A3, A4,
B3, A6, B7, B2/C1/C2, C4).

Every expected number below is worked by hand from the clause text and the
CSA tables; none is taken from an engine helper. PDF page numbers refer to the
supplied S304-14 (August 2014) file and to the current CSA S304:24 print
(April 2024, incl. June 2025 errata; 182 PDF pages). In that print Cl. 8.10.2.3
has vm with sqrt(f'm) (group C4 below was written for the first April 2024
print and now pins the errata equation).
"""

from dataclasses import replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from in_plane_engine import CalculationError, WallInput, calculate_wall  # noqa: E402


FULL_SOLID = "Full solid units (100 % net)"
SEMI_SOLID = "Semi-solid units (full mortar bedding)"


def level(result, title):
    matches = [c for c in result.checks if c.title == title]
    if not matches:
        return None
    assert len(matches) == 1, (title, matches)
    return matches[0].level


def check(result, title):
    return next(c for c in result.checks if c.title == title)


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)


def urm(**changes):
    base = WallInput(
        wall_type="Unreinforced masonry",
        bar_count=0,
        length=5000.0,
        height=3000.0,
        thickness=190.0,
        nominal_unit_strength=15.0,
        mortar_type="Type S",
        factored_axial=150.0,
        factored_moment=150.0,
        factored_shear=150.0,
        dead_load_compression=100.0,
    )
    return replace(base, **changes)


class SemiSolidUnits(unittest.TestCase):
    """A3. Definitions S304-14 2.2 (p26-27) / S304:24 3.1 (p31); Table 4 dagger
    note (p131 / p149); Table 5 (p132 / p150); 7.10.2.1 (p55-56) /
    8.10.2.1 (p63); 7.4 (p50) / 8.4 (p58)."""

    def test_semi_solid_section_strength_and_shear_s304_14(self):
        result = calculate_wall(urm(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.80))
        # Ae = 0.80 x 5000 x 190 (full mortar bedding of the net area).
        self.assertAlmostEqual(result.section.area, 760_000.0, places=6)
        # Table 4, Type S, 15 MPa, "Solid units or grouted hollow units": 7.5 MPa.
        self.assertAlmostEqual(result.section.weighted_fm, 7.5)
        # 7.10.2.1 (b): gamma_g = Ae/Ag = 0.80, but not greater than 0.5.
        self.assertAlmostEqual(result.section.gamma_g, 0.5)
        # Table 5, concrete brick and block, normal to bed joints, Type S.
        self.assertAlmostEqual(result.section.ft, 0.40)
        # 7.4: Pr,max = 0.80 (0.85 x 0.6 x 7.5 x 760000) = 2 325 600 N.
        self.assertAlmostEqual(result.axial_cap, 2325.6, places=6)
        # Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25.
        # vm = 0.16 (2 - 0.25) sqrt(7.5) = 0.766812 MPa.
        # Vr = 0.6 (0.766812 x 190 x 4000 + 0.25 x 100000) x 0.5 = 182 333 N.
        vm = 0.16 * 1.75 * math.sqrt(7.5)
        self.assertAlmostEqual(result.shear.resistance, 0.6 * (vm * 190 * 4000 + 25_000) * 0.5 / 1000, places=6)
        self.assertAlmostEqual(result.shear.resistance, 182.333, places=3)
        # Cap 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 x 0.5 = 249.76 kN does not govern.
        self.assertAlmostEqual(result.shear.maximum_resistance, 0.4 * 0.6 * math.sqrt(7.5) * 190 * 4000 * 0.5 / 1000, places=6)
        self.assertAlmostEqual(result.shear.maximum_resistance, 249.76, delta=0.01)
        # Self-weight = 5 x 3 x 0.19 m3 x 0.80 x 2100 kg/m3 x 9.81 = 46.97 kN.
        self.assertAlmostEqual(result.self_weight, 2.85 * 0.80 * 2100 * 9.81 / 1000, places=9)
        # Linear elastic uncracked limit at Pf = 150 kN (7.2.4): S/Ae = lw/6 =
        # 833.3 mm, S = 152 x 5000^2 / 6. Mr = (0.6 x 0.40 + 150000/760000) S
        # = 0.24 x 633.33e6 + 150000 x 833.33 = 152.0e6 + 125.0e6 = 277.0 kN-m.
        self.assertAlmostEqual(result.moment_resistance, 277.0, places=6)

    def test_semi_solid_s304_24(self):
        result = calculate_wall(urm(edition="S304:24", unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.80))
        # Table 4 (p149), Type S, 15 MPa, solid column: 9 MPa.
        self.assertAlmostEqual(result.section.weighted_fm, 9.0)
        self.assertAlmostEqual(result.section.gamma_g, 0.5)
        # 8.4: 0.80 x 0.85 x 0.6 x 9 x 760000 = 2 790 720 N.
        self.assertAlmostEqual(result.axial_cap, 2790.72, places=6)
        # 8.10.2.3 (new PDF p63, June 2025 errata): Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25;
        # vm = 0.16 (2 - 0.25) sqrt(9) = 0.28 x 3 = 0.84 MPa.
        # 8.10.2.1 (new PDF p63): Vr = 0.6 (0.84 x 190 x 4000 + 0.25 x 100 000) x 0.5
        #   = 0.6 x (638 400 + 25 000) x 0.5 = 199 020 N.
        self.assertAlmostEqual(result.shear.masonry_shear_strength, 0.84, places=12)
        self.assertAlmostEqual(result.shear.resistance, 199.02, places=6)
        # Upper limit 0.4 x 0.6 x sqrt(9) x 190 x 4000 x 0.5 = 273 600 N does not govern.
        self.assertAlmostEqual(result.shear.maximum_resistance, 273.6, places=6)

    def test_full_solid_keeps_gamma_one_and_the_old_label_is_an_alias(self):
        full = calculate_wall(urm(unreinforced_condition=FULL_SOLID))
        self.assertAlmostEqual(full.section.area, 950_000.0)
        self.assertAlmostEqual(full.section.gamma_g, 1.0)
        # 7.4: 0.80 x 0.85 x 0.6 x 7.5 x 950000 = 2 907 000 N.
        self.assertAlmostEqual(full.axial_cap, 2907.0, places=6)
        # Self-weight of 100 % solid block: 2.85 m3 x 2100 x 9.81 = 58.71 kN.
        self.assertAlmostEqual(full.self_weight, 2.85 * 2100 * 9.81 / 1000, places=9)
        old = WallInput(wall_type="Unreinforced masonry", bar_count=0, unreinforced_condition="Solid units")
        self.assertEqual(old.unreinforced_condition, FULL_SOLID)
        legacy = calculate_wall(urm(unreinforced_condition="Solid units"))
        self.assertEqual(legacy.wall.unreinforced_condition, FULL_SOLID)
        self.assertEqual(legacy.shear.resistance, full.shear.resistance)
        self.assertEqual(legacy.axial_cap, full.axial_cap)

    def test_semi_solid_net_fraction_limits(self):
        for fraction in (0.74, 1.0, 0.56):
            with self.subTest(fraction=fraction), self.assertRaises(CalculationError):
                calculate_wall(urm(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=fraction))
        calculate_wall(urm(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.75))
        calculate_wall(urm(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.99))
        # The fraction rule binds only the semi-solid route.
        calculate_wall(urm(unreinforced_condition=FULL_SOLID, unit_solid_fraction=0.56))

    def test_ungrouted_semi_solid_column_is_not_permitted(self):
        # 7.1.2 (p49) / 8.1.2 (p56): columns of fully solid block or grout-filled
        # units. 400 x 3000 x 190: h > 5(190 + 10) = 1000, l < 3(200) = 600.
        for edition in ("S304-14", "S304:24"):
            base = urm(edition=edition, length=400.0, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            semi = calculate_wall(replace(base, unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.8))
            full = calculate_wall(replace(base, unreinforced_condition=FULL_SOLID))
            self.assertEqual(level(semi, "Column-sized member"), "blocked")
            self.assertEqual(level(full, "Column-sized member"), "pass")


def hollow_3000(**changes):
    """Hollow URM 3000 x 3000 x 190, tf = 36.2: Ae = 72.4 x 3000 = 217 200 mm2,
    S = 72.4 x 3000^2 / 6 = 108.6e6 mm3, S / Ae = lw / 6 = 500 mm."""
    base = WallInput(
        wall_type="Unreinforced masonry",
        bar_count=0,
        length=3000.0,
        height=3000.0,
        thickness=190.0,
        face_shell_thickness=36.2,
        factored_axial=20.0,
        factored_moment=30.0,
        factored_shear=10.0,
    )
    return replace(base, **changes)


class FlashingAtSection(unittest.TestCase):
    """A4. 5.2.1(a) (S304-14 p47) / 6.2.1(a) (S304:24 p54): ft = 0 where
    flashings go through the wall. Notes to 7.10.5.1 (p57), 10.10.5 (p81) /
    8.10.5 (p64), 11.10.5 (p98): mu from the flashing material (informative)."""

    def test_flashing_sets_ft_to_zero_and_cuts_the_uncracked_moment(self):
        for edition in ("S304-14", "S304:24"):
            plain = calculate_wall(hollow_3000(edition=edition))
            flashed = calculate_wall(hollow_3000(edition=edition, flashing_at_section=True))
            self.assertAlmostEqual(plain.section.ft, 0.40)
            self.assertEqual(flashed.section.ft, 0.0)
            # Without flashing (7.2.4): Mr = (0.6 x 0.40 + 20000/217200) S
            # = 0.24 x 108.6e6 + 20000 x 500 = 26.064e6 + 10.0e6 = 36.064 kN-m.
            self.assertAlmostEqual(plain.moment_resistance, 36.064, places=6)
            # With ft = 0: uncracked 10.0 kN-m; cracked (7.2.1 / 7.2.2) capped
            # at Pf x 0.33 lw = 20 x 0.99 = 19.8 kN-m governs.
            self.assertAlmostEqual(flashed.moment_resistance, 19.8, places=6)
            self.assertEqual(level(plain, "Axial load plus in-plane moment"), "pass")
            self.assertEqual(level(flashed, "Axial load plus in-plane moment"), "blocked")
            ft_row = trace(flashed, "ft")
            self.assertEqual(ft_row.clause, "5.2.1(a)" if edition == "S304-14" else "6.2.1(a)")

    def test_flashing_overrides_free_standing_limit(self):
        result = calculate_wall(hollow_3000(free_standing=True, flashing_at_section=True))
        self.assertEqual(result.section.ft, 0.0)
        self.assertAlmostEqual(calculate_wall(hollow_3000(free_standing=True)).section.ft, 0.1)

    def test_no_bond_credit_across_a_flashing_between_courses(self):
        # Textbook Ex 7.11 pier 2 geometry: Pd = 31.6 kN, Auc entered 0.5 Ae.
        # f'm = 10 MPa (Table 4, 15 MPa Type S, ungrouted, S304-14).
        base = hollow_3000(sliding_plane="Between masonry courses", dead_load_compression=31.6, uncracked_area_fraction=0.5)
        plain = calculate_wall(base)
        # 7.10.5.1: 0.16 x 0.6 x sqrt(10) x 108600 + 0.6 x 1.0 x 31600 = 51 929 N.
        self.assertAlmostEqual(plain.sliding.resistance, (0.16 * 0.6 * math.sqrt(10.0) * 108_600 + 0.6 * 31_600) / 1000, places=6)
        self.assertAlmostEqual(plain.sliding.resistance, 51.93, delta=0.01)
        flashed = calculate_wall(replace(base, flashing_at_section=True, sliding_friction=0.5))
        # Across the flashing: Auc = 0 and mu = 0.5 from the flashing material:
        # 0.6 x 0.5 x 31.6 = 9.48 kN.
        self.assertEqual(flashed.sliding.uncracked_area, 0.0)
        self.assertAlmostEqual(flashed.sliding.resistance, 9.48, places=6)
        self.assertIn("flashing", trace(flashed, "Auc").equation)
        # S304:24 8.10.5 has no phi_m on mu Pd: 0.5 x 31.6 = 15.8 kN.
        flashed24 = calculate_wall(replace(base, edition="S304:24", flashing_at_section=True, sliding_friction=0.5))
        self.assertAlmostEqual(flashed24.sliding.resistance, 15.8, places=6)

    def test_flashing_does_not_change_reinforced_flexure(self):
        wall = WallInput(factored_axial=200.0)
        self.assertEqual(
            calculate_wall(wall).moment_resistance,
            calculate_wall(replace(wall, flashing_at_section=True)).moment_resistance,
        )


class UnreinforcedBaseDowels(unittest.TestCase):
    """B3. 7.10.5.1 (S304-14 p57) / 8.10.5 (S304:24 p64), C in the symbols
    (p29 / p34): C = Pd + factored yield force of developed dowels. ld from
    12.4.2.3 (p99) / 13.4.2.3 (p115), not less than 300 mm."""

    def base(self, **changes):
        return hollow_3000(dead_load_compression=40.0, factored_shear=40.0, factored_moment=20.0, factored_axial=40.0, **changes)

    def test_developed_dowel_is_added_to_c(self):
        none = calculate_wall(self.base())
        # 7.10.5.1: Vr = 0.6 x 1.0 x 40 = 24.0 kN < Vf = 40: fails.
        self.assertAlmostEqual(none.sliding.resistance, 24.0, places=9)
        self.assertEqual(level(none, "Sliding shear"), "blocked")
        # Required dowel area: (40000 / 0.6 - 40000) / (0.85 x 400) = 78.43 mm2.
        self.assertAlmostEqual(none.sliding.required_dowel_area, (40_000 / 0.6 - 40_000) / 340.0, places=9)
        one = calculate_wall(self.base(urm_dowel_count=1, bar_size="10M"))
        # 10M: ld = 1.15 x 0.8 x 400 x 100 / (min(50, 2.5 x 11.3) x sqrt(20))
        # = 36800 / 126.34 = 291 mm -> 300 mm minimum; available 1200 mm.
        self.assertAlmostEqual(one.detailing.vertical_development_required, 300.0)
        # C = 40000 + 0.85 x 100 x 400 = 74000 N; Vr = 0.6 x 1.0 x 74000 = 44.4 kN.
        self.assertAlmostEqual(one.sliding.developed_vertical_area, 100.0)
        self.assertAlmostEqual(one.sliding.resistance, 44.4, places=9)
        self.assertEqual(level(one, "Sliding shear"), "pass")
        self.assertEqual(level(one, "Unreinforced-wall base dowels"), "pass")
        # S304:24 8.10.5: Vr = mu C = 74.0 kN.
        one24 = calculate_wall(self.base(edition="S304:24", urm_dowel_count=1, bar_size="10M"))
        self.assertAlmostEqual(one24.sliding.resistance, 74.0, places=9)
        # Two 15M: C = 40000 + 0.85 x 400 x 400 = 176000 N; Vr = 105.6 kN.
        two = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M"))
        self.assertAlmostEqual(two.sliding.resistance, 105.6, places=9)

    def test_short_or_oversized_dowels_are_not_credited(self):
        short = calculate_wall(self.base(urm_dowel_count=1, bar_size="10M", available_vertical_development=250.0))
        self.assertEqual(short.sliding.developed_vertical_area, 0.0)
        self.assertAlmostEqual(short.sliding.resistance, 24.0, places=9)
        self.assertEqual(level(short, "Unreinforced-wall base dowels"), "warning")
        # 12.1.3: 25.2 mm > 40 / 2 = 20 mm.
        big = calculate_wall(self.base(urm_dowel_count=1, bar_size="25M", least_clear_cell_dimension=40.0))
        self.assertEqual(big.sliding.developed_vertical_area, 0.0)
        self.assertIn("12.1.3", check(big, "Unreinforced-wall base dowels").detail)

    def test_dowels_only_at_the_support_joint_and_never_in_flexure(self):
        between = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M", sliding_plane="Between masonry courses", uncracked_area_fraction=0.0))
        # 7.10.5.1 between courses: 0.16 phi sqrt(f'm) Auc + phi mu Pd, no C.
        self.assertAlmostEqual(between.sliding.resistance, 24.0, places=9)
        self.assertEqual(level(between, "Unreinforced-wall base dowels"), "warning")
        plain = calculate_wall(self.base())
        doweled = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M"))
        self.assertEqual(plain.moment_resistance, doweled.moment_resistance)
        self.assertEqual(plain.axial_cap, doweled.axial_cap)
        self.assertEqual(doweled.section.bar_positions, ())

    def test_dowel_count_is_validated(self):
        for value in (-1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(CalculationError):
                calculate_wall(self.base(urm_dowel_count=value))


class UncrackedBondArea(unittest.TestCase):
    """A6. Auc = uncracked portion of Ae (symbols S304-14 p29 / S304:24 p34;
    7.10.5.1 p57 / 8.10.5 p64; 10.10.5 Note 1 p81 / 11.10.5 Note 1 p98).
    Unreinforced: linear elastic, no tension; textbook Ex 7.11 (p97): at
    e = lw/3 the crack depth is lw/2, so Auc = 2 tf lw / 2."""

    def between(self, **changes):
        return hollow_3000(sliding_plane="Between masonry courses", dead_load_compression=31.6, **changes)

    def test_unreinforced_cracked_at_e_lw_over_3_gives_half_ae(self):
        for edition in ("S304-14", "S304:24"):
            # e = 50 / 50 = 1.0 m = lw/3: compressed length 3(1500 - 1000) = 1500
            # mm; Auc = 1500 x 72.4 = 108 600 mm2 = 0.5 Ae.
            result = calculate_wall(self.between(edition=edition, factored_axial=50.0, factored_moment=50.0, unreinforced_precracked=True))
            self.assertAlmostEqual(result.sliding.uncracked_area, 108_600.0, places=6)
        # S304-14: 0.16 x 0.6 x sqrt(10) x 108600 + 0.6 x 31600 = 51.93 kN
        # (the textbook's 48.4 kN uses sqrt(8)).
        self.assertAlmostEqual(result.sliding.resistance, (0.16 * 0.6 * math.sqrt(12.0) * 108_600 + 31_600) / 1000, places=6)

    def test_unreinforced_uncracked_section_gives_full_ae(self):
        # 7.2.4: (0.6 x 0.40 + 50000/217200) S = 26.064 + 25.0 = 51.064 kN-m
        # >= Mf = 50 kN-m: uncracked, Auc = Ae = 217 200 mm2.
        result = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0))
        self.assertAlmostEqual(result.sliding.uncracked_area, 217_200.0, places=6)
        # Mf = 60 > 51.064: cracked; e = 1200 mm, length 3(1500 - 1200) = 900 mm,
        # Auc = 900 x 72.4 = 65 160 mm2.
        cracked = calculate_wall(self.between(factored_axial=50.0, factored_moment=60.0))
        self.assertAlmostEqual(cracked.sliding.uncracked_area, 65_160.0, places=6)
        # e = 100 / 20 = 5 m > lw/2: nothing in compression by this model.
        none = calculate_wall(self.between(factored_axial=20.0, factored_moment=100.0))
        self.assertEqual(none.sliding.uncracked_area, 0.0)
        self.assertAlmostEqual(none.sliding.resistance, 0.6 * 31.6, places=9)

    def test_reinforced_uses_the_compression_zone_at_pf(self):
        # Fully grouted 5000 x 5000 x 190, 5-15M at 100, 1300, ... 4900 mm,
        # S304-14 f'm = 7.5 MPa (Table 4), beta1 = 0.8. At c = 1000 mm:
        # masonry 0.85 x 0.6 x 7.5 x 190 x 800 = 581 400 N; bar at 1300:
        # 0.003 x 300 / 1000 x 200000 = 180 MPa -> 0.85 x 200 x 180 = 30 600 N;
        # bars at 2500, 3700, 4900 yield: 3 x 0.85 x 200 x 400 = 204 000 N;
        # bar at 100 in compression, untied, not counted.
        # P = 581 400 - 30 600 - 204 000 = 346 800 N, so Pf = 346.8 kN gives
        # c = 1000 mm and Auc = 1000 x 190 = 190 000 mm2.
        wall = WallInput(
            sliding_plane="Between masonry courses",
            factored_axial=346.8,
            factored_moment=500.0,
            factored_shear=150.0,
            dead_load_compression=200.0,
            vertical_bars_developed_at_base=False,
        )
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.sliding.uncracked_area, 190_000.0, delta=0.5)
        # 7.10.5.1 by 10.10.5 Note 1: 0.16 x 0.6 x sqrt(7.5) x 190000 + 0.6 x 200000.
        self.assertAlmostEqual(result.sliding.bond_route, (0.16 * 0.6 * math.sqrt(7.5) * 190_000 + 0.6 * 200_000) / 1000, delta=0.001)
        # S304:24, f'm = 9 MPa: P(c = 1000) = 0.85 x 0.6 x 9 x 190 x 800 - 30600
        # - 204000 = 463 080 N.
        result24 = calculate_wall(replace(wall, edition="S304:24", factored_axial=463.08))
        self.assertAlmostEqual(result24.sliding.uncracked_area, 190_000.0, delta=0.5)
        self.assertAlmostEqual(result24.sliding.bond_route, (0.16 * 0.6 * math.sqrt(9.0) * 190_000 + 200_000) / 1000, delta=0.001)

    def test_entered_value_larger_than_computed_is_used_with_a_warning(self):
        title = "Uncracked shear-bond area Auc"
        larger = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0, unreinforced_precracked=True, uncracked_area_fraction=0.8))
        self.assertAlmostEqual(larger.sliding.uncracked_area, 0.8 * 217_200.0, places=6)
        self.assertEqual(level(larger, title), "warning")
        smaller = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0, unreinforced_precracked=True, uncracked_area_fraction=0.3))
        self.assertAlmostEqual(smaller.sliding.uncracked_area, 0.3 * 217_200.0, places=6)
        self.assertIsNone(level(smaller, title))
        computed = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0, unreinforced_precracked=True))
        self.assertIsNone(level(computed, title))
        self.assertIn("computed", trace(computed, "Auc").equation)

    def test_support_joint_ignores_auc(self):
        result = calculate_wall(hollow_3000())
        self.assertIsNone(result.sliding.bond_route)
        self.assertEqual(trace(result, "Auc").value, "-")

    def test_computed_auc_says_in_plane_only_and_warns_with_out_of_plane_load(self):
        # Review 2026-12-03. Auc definition, 7.10.5.1 (S304-14 p57) / 3.2
        # (S304:24 p34): out-of-plane loads acting with the in-plane loads can
        # crack the wall. The computed Auc has the in-plane Pf and Mf only.
        # Wall from the review: hollow 3000 x 3000 x 190, 15 MPa, Type S,
        # Pf 60, Mf 20, Vf 30, D = 50 kN, between courses (S304-14).
        # 7.2.4: (0.6 x 0.4 + 60000 / 217200) x 108.6e6 = 56.06 kN-m >= 20:
        # uncracked in-plane, so Auc = Ae = 217 200 mm2.
        # Self-weight = 3 x 3 x 0.19 x 0.56 x 2100 x 9.81 / 1000 = 19.727 kN;
        # Pd = 0.9 (50 + 19.727) = 62.755 kN.
        # Vr = 0.16 x 0.6 x sqrt(10) x 217200 + 0.6 x 1.0 x 62755 = 65.94 + 37.65
        # = 103.59 kN. With Auc = 0.5 Ae: 32.97 + 37.65 = 70.62 kN.
        title = "Uncracked shear-bond area Auc"
        wall = hollow_3000(
            sliding_plane="Between masonry courses", factored_axial=60.0, factored_moment=20.0, factored_shear=30.0,
            unfactored_dead_load_above=50.0,
        )
        plain = calculate_wall(wall)
        self.assertAlmostEqual(plain.sliding.uncracked_area, 217_200.0, places=6)
        self.assertAlmostEqual(plain.sliding.resistance, 103.59, delta=0.01)
        self.assertIn("in-plane Pf and Mf only", trace(plain, "Auc").equation)
        self.assertIn("in-plane Pf and Mf only", check(plain, "Sliding shear").detail)
        # No out-of-plane utilization entered: the caveat is stated, no warning.
        self.assertIsNone(level(plain, title))
        self.assertIsNone(level(calculate_wall(replace(wall, oop_check_provided=True, oop_utilization=0.0)), title))
        # An out-of-plane utilization is entered: same number, flagged for review.
        loaded = calculate_wall(replace(wall, oop_check_provided=True, oop_utilization=0.30))
        self.assertAlmostEqual(loaded.sliding.resistance, 103.59, delta=0.01)
        self.assertEqual(level(loaded, title), "warning")
        self.assertIn("out-of-plane", check(loaded, title).detail)
        self.assertEqual(check(loaded, title).clause, "7.10.5.1")
        # The designer enters the reduced Auc: used as entered, no warning, no caveat.
        reduced = calculate_wall(replace(wall, oop_check_provided=True, oop_utilization=0.30, uncracked_area_fraction=0.5))
        self.assertAlmostEqual(reduced.sliding.resistance, 70.62, delta=0.01)
        self.assertIsNone(level(reduced, title))
        self.assertNotIn("in-plane Pf and Mf only", check(reduced, "Sliding shear").detail)
        # S304:24 (8.10.5 p64, friction printed without phi_m): 65.94 + 62.755 = 128.70 kN.
        loaded24 = calculate_wall(replace(wall, edition="S304:24", oop_check_provided=True, oop_utilization=0.30))
        self.assertEqual(level(loaded24, title), "warning")
        self.assertEqual(check(loaded24, title).clause, "8.10.5")
        # At the support joint Auc is not used: nothing to flag.
        base = calculate_wall(replace(wall, sliding_plane="Base/support joint", oop_check_provided=True, oop_utilization=0.30))
        self.assertIsNone(level(base, title))
        self.assertNotIn("in-plane Pf and Mf only", check(base, "Sliding shear").detail)

    def test_no_out_of_plane_warning_when_the_friction_route_governs(self):
        # Reinforced default wall between courses (S304-14): 5-15M developed,
        # reinforced route 0.6 x 1.0 x (Pd + 0.85 x 1000 x 400) = 0.6 x (227.682 +
        # 340) = 340.61 kN (10.10.5.1). Shear-bond route (7.10.5.1 by 10.10.5
        # Note 1): 0.16 x 0.6 x sqrt(7.5) x Auc + 0.6 x 227.682 kN; even with
        # Auc = Ae = 950 000 mm2 the first term is 249.8 kN, and with the
        # compression zone at Pf it is far less, so this route is the smaller
        # one here. Auc does not set the resistance: no caveat, no warning.
        wall = WallInput(sliding_plane="Between masonry courses", oop_check_provided=True, oop_utilization=0.30)
        result = calculate_wall(wall)
        self.assertGreater(result.sliding.reinforced_route, result.sliding.bond_route)
        self.assertAlmostEqual(result.sliding.resistance, 340.609, delta=0.01)
        self.assertIsNone(level(result, "Uncracked shear-bond area Auc"))
        self.assertNotIn("in-plane Pf and Mf only", check(result, "Sliding shear").detail)
        # The trace still says what the computed value covers.
        self.assertIn("in-plane Pf and Mf only", trace(result, "Auc").equation)


class UnitStrengthAbove30(unittest.TestCase):
    """B7. Table 4 (S304-14 p131; S304:24 p149): top row "30 or more"."""

    # (ungrouted hollow, solid or grouted hollow) for the "30 or more" row.
    ROW_30 = {
        ("S304-14", "Type S"): (17.5, 13.5),
        ("S304-14", "Type N"): (12.0, 9.0),
        ("S304:24", "Type S"): (20.5, 16.0),
        ("S304:24", "Type N"): (14.0, 10.5),
    }

    def test_stronger_units_use_the_30_or_more_row(self):
        for (edition, mortar), (ug, g) in self.ROW_30.items():
            for strength in (30.0, 35.0, 45.0):
                with self.subTest(edition=edition, mortar=mortar, strength=strength):
                    result = calculate_wall(WallInput(edition=edition, mortar_type=mortar, nominal_unit_strength=strength))
                    self.assertEqual(result.section.fm_ungrouted, ug)
                    self.assertEqual(result.section.fm_grouted, g)
        traced = calculate_wall(WallInput(nominal_unit_strength=35.0))
        self.assertIn("30 or more", trace(traced, "f'm,ug").equation)

    def test_interpolation_and_lower_limit_unchanged(self):
        # 25 MPa, S304-14 Type S: halfway between 20 (13, 10) and 30 (17.5, 13.5).
        result = calculate_wall(WallInput(nominal_unit_strength=25.0))
        self.assertAlmostEqual(result.section.fm_ungrouted, 15.25)
        self.assertAlmostEqual(result.section.fm_grouted, 11.75)
        with self.assertRaises(CalculationError):
            calculate_wall(WallInput(nominal_unit_strength=9.9))



class UnreinforcedHorizontalSteel(unittest.TestCase):
    """B2, C1, C2. 7.1.1 Note (S304-14 p49) / 8.1.1 Note (S304:24 p56): steel
    not relied upon may be ignored. 7.10.4 (p56-57) / 8.10.4 (p64): stack
    pattern needs continuous horizontal steel at <= 800 mm (bond beams) or
    400 mm (wire); Vr = phi_m mu Ch, mu = 0.7 (2014) or Vr = mu Ch, mu = 1.0
    (2024). The 2 %, 600 mm, lw/2 and anchorage limits are reinforced-wall
    rules (10.15 / 11.15) and do not apply. 12.1.3 / 12.1.4 apply to any
    reinforcement in masonry (12.1.6, p97)."""

    REINFORCED_WALL_LIMITS = (
        "Maximum horizontal reinforcement",
        "Horizontal reinforcement spacing",
        "Horizontal reinforcement continuity and anchorage",
    )

    def stack(self, **changes):
        # 1200 mm long, 3000 mm high stack-pattern wall; one 15M bond-beam bar
        # (Ab = 200 mm2) per level; development well over the 300 mm minimum.
        base = urm(
            length=1200.0,
            bond_pattern="Stack pattern",
            factored_shear=20.0,
            factored_moment=20.0,
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=800.0,
            horizontal_anchorage_confirmed=True,
            horizontal_continuity_confirmed=True,
            available_horizontal_development=2000.0,
        )
        return replace(base, **changes)

    def test_running_bond_wire_at_800_is_information_only(self):
        wire = urm(
            horizontal_reinforcement_type="Joint reinforcement",
            horizontal_reinforcement_area=21.0,
            horizontal_reinforcement_spacing=800.0,
        )
        for confirmed in (True, False):
            for edition, note in (("S304-14", "7.1.1 Note"), ("S304:24", "8.1.1 Note")):
                with self.subTest(edition=edition, confirmed=confirmed):
                    result = calculate_wall(
                        replace(
                            wire,
                            edition=edition,
                            horizontal_anchorage_confirmed=confirmed,
                            horizontal_continuity_confirmed=confirmed,
                        )
                    )
                    for title in self.REINFORCED_WALL_LIMITS:
                        self.assertIsNone(level(result, title), title)
                    info = check(result, "Horizontal reinforcement in unreinforced wall")
                    self.assertEqual(info.level, "warning")
                    self.assertEqual(info.clause, note)
                    self.assertIn("800 mm", info.detail)
                    # 3.65 mm wire within 3.0 to min(5, 10/2) = 5 mm (12.1.4 / 13.1.4).
                    self.assertEqual(level(result, "Joint-reinforcement wire diameter"), "pass")
                    self.assertIsNone(level(result, "Stack-pattern head-joint reinforcement"))
                    self.assertEqual(result.shear.steel_resistance, 0.0)

    def test_running_bond_bond_beam_keeps_fit_but_not_development(self):
        result = calculate_wall(
            urm(
                horizontal_reinforcement_type="Bond beam bars",
                horizontal_bar_size="15M",
                horizontal_reinforcement_area=200.0,
                horizontal_reinforcement_spacing=1600.0,
                available_horizontal_development=100.0,
            )
        )
        # 15M: db = 16.0 mm <= 100 / 2 = 50 mm (12.1.3).
        self.assertEqual(level(result, "Bond-beam bar fit in masonry space"), "pass")
        # Not relied upon in running bond: no development gate.
        self.assertIsNone(level(result, "Bond-beam-bar development"))
        self.assertEqual(level(result, "Horizontal reinforcement in unreinforced wall"), "warning")
        for title in self.REINFORCED_WALL_LIMITS:
            self.assertIsNone(level(result, title), title)

    def test_stack_bond_beams_at_800_pass_and_at_1000_are_blocked(self):
        for edition, clause in (("S304-14", "7.10.4"), ("S304:24", "8.10.4")):
            with self.subTest(edition=edition):
                ok = calculate_wall(replace(self.stack(), edition=edition))
                head = check(ok, "Stack-pattern head-joint reinforcement")
                self.assertEqual(head.level, "pass")
                self.assertEqual(head.clause, clause)
                self.assertIn("800 mm", head.detail)
                self.assertIn("200.0 mm2", head.detail)
                self.assertEqual(level(ok, "Bond-beam-bar development"), "pass")
                for title in self.REINFORCED_WALL_LIMITS + ("Horizontal reinforcement in unreinforced wall",):
                    self.assertIsNone(level(ok, title), title)
                wide = calculate_wall(replace(self.stack(horizontal_reinforcement_spacing=1000.0), edition=edition))
                self.assertEqual(level(wide, "Stack-pattern head-joint reinforcement"), "blocked")

    def test_stack_bond_beam_development_is_required(self):
        # 12.4.2.3 / 13.4.2.3: ld is never less than 300 mm, so 100 mm cannot
        # develop yield on both sides of the head joint (7.10.4 Ch definition).
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(self.stack(available_horizontal_development=100.0), edition=edition))
                self.assertEqual(level(result, "Bond-beam-bar development"), "blocked")
                self.assertEqual(level(result, "Stack-pattern head-joint reinforcement"), "blocked")

    def test_stack_wire_at_400_passes_and_at_500_is_blocked(self):
        wire = self.stack(
            horizontal_reinforcement_type="Joint reinforcement",
            horizontal_reinforcement_area=21.0,
            horizontal_reinforcement_spacing=400.0,
        )
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                self.assertEqual(level(calculate_wall(replace(wire, edition=edition)), "Stack-pattern head-joint reinforcement"), "pass")
                wide = replace(wire, edition=edition, horizontal_reinforcement_spacing=500.0)
                self.assertEqual(level(calculate_wall(wide), "Stack-pattern head-joint reinforcement"), "blocked")

    def test_stack_vertical_joint_shear_friction(self):
        # Four levels of one 15M cross the head joint (3000 mm high, s = 800 mm):
        # As = 4 x 200 = 800 mm2; Ch = phi_s As fy = 0.85 x 800 x 400 = 272 000 N.
        # S304-14 7.10.4: Vr = phi_m mu Ch = 0.6 x 0.7 x 272 = 114.24 kN.
        # S304:24 8.10.4: Vr = mu Ch = 1.0 x 272 = 272 kN.
        wall = self.stack(stack_joint_area=800.0, stack_vertical_shear=120.0)
        for edition, expected, status, clause in (
            ("S304-14", 114.24, "blocked", "7.10.4"),
            ("S304:24", 272.0, "pass", "8.10.4"),
        ):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertAlmostEqual(result.shear.stack_vertical_resistance, expected, places=9)
                joint = check(result, "Stack-pattern vertical joint shear")
                self.assertEqual(joint.level, status)
                self.assertEqual(joint.clause, clause)
                self.assertEqual(trace(result, "Vr,vertical joint").clause, clause)

    def test_reinforced_stack_pattern_keeps_its_own_clauses(self):
        wall = WallInput(
            bond_pattern="Stack pattern",
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=800.0,
            horizontal_anchorage_confirmed=True,
            horizontal_continuity_confirmed=True,
            stack_joint_area=800.0,
            stack_vertical_shear=50.0,
        )
        for edition, clause in (("S304-14", "10.10.4"), ("S304:24", "11.10.4")):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertEqual(check(result, "Stack-pattern head-joint reinforcement").clause, clause)
                self.assertEqual(check(result, "Stack-pattern vertical joint shear").clause, clause)

    def test_diagonal_shear_clause_labels(self):
        cases = (
            (urm(), "S304-14", "7.10.2"),
            (urm(), "S304:24", "8.10.2"),
            (WallInput(), "S304-14", "10.10.2"),
            (WallInput(), "S304:24", "11.10.2"),
            (WallInput(wall_type="Partially grouted reinforced masonry"), "S304-14", "10.10.2"),
        )
        for wall, edition, clause in cases:
            with self.subTest(wall=wall.wall_type, edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertEqual(check(result, "Diagonal shear").clause, clause)
                self.assertEqual(trace(result, "Vr").clause, clause)
                self.assertEqual(trace(result, "gamma_g").clause, clause)



class S304_24UnreinforcedShearErrata(unittest.TestCase):
    """S304:24 8.10.2.3 (new PDF p63, printed p57; June 2025 errata, delta
    mark in the margin): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), where
    Mf/(Vf dv) is not less than 0.25 nor more than 1. This is the same
    expression as S304-14 7.10.2.3 (p56). The first April 2024 print had no
    sqrt(f'm). The result states the clause, the errata and the equation."""

    NOTE = "Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)"

    def test_s304_24_unreinforced_uses_sqrt_fm_and_says_so(self):
        # Hollow 5000 x 3000 x 190, 15 MPa Type S: S304:24 Table 4 f'm = 12.0 MPa.
        # dv = 4000 mm; Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25.
        result = calculate_wall(urm(edition="S304:24"))
        # vm = 0.16 (2 - 0.25) sqrt(12) = 0.28 x 3.464102 = 0.969948 MPa.
        self.assertAlmostEqual(result.shear.masonry_shear_strength, 0.969948, places=6)
        vm_row = trace(result, "vm")
        self.assertEqual(vm_row.value, "0.9699")
        self.assertEqual(vm_row.equation, self.NOTE)
        self.assertEqual(vm_row.clause, "8.10.2.3")
        self.assertIn(self.NOTE, check(result, "Diagonal shear").detail)
        self.assertEqual(result.shear.method, "S304:24 unreinforced shear route (" + self.NOTE + ")")
        # 8.10.2.1 (new PDF p63): hollow Ae = 2 x 36.2 x 5000 = 362 000 mm2, Ag = 950 000 mm2,
        # gamma_g = 0.381053 (not greater than 0.5), so t dv gamma_g = 72.4 x 4000 = 289 600 mm2.
        # Vm = 0.6 (0.969948 x 190 x 4000 + 0.25 x 100 000) x 0.381053
        #    = 0.6 x (737 160.8 + 25 000) x 0.381053 = 174 254 N.
        self.assertAlmostEqual(result.shear.masonry_resistance, 174.254, places=3)
        # Upper limit 0.4 x 0.6 x sqrt(12) x 289 600 = 240 768.9 N does not govern.
        self.assertAlmostEqual(result.shear.maximum_resistance, 240.769, places=3)
        self.assertAlmostEqual(result.shear.resistance, 174.254, places=3)

    def test_wording_of_the_first_april_2024_print_is_gone(self):
        result = calculate_wall(urm(edition="S304:24"))
        texts = (
            result.shear.method,
            check(result, "Diagonal shear").detail,
            trace(result, "vm").equation,
        )
        for text in texts:
            self.assertIn("(June 2025 errata)", text)
            self.assertIn("sqrt(f'm)", text)
            self.assertNotIn("as printed", text)
            self.assertNotIn("not applied", text)
            self.assertNotIn("without sqrt", text)

    def test_s304_24_follows_the_same_equation_as_s304_14(self):
        # Same wall in both editions; only Table 4 differs (hollow 15 MPa Type S:
        # 10.0 MPa in S304-14, 12.0 MPa in S304:24). Mf/(Vf dv) = 0.25 in both:
        #   S304-14 7.10.2.3: vm = 0.28 x sqrt(10) = 0.28 x 3.162278 = 0.885438 MPa;
        #   S304:24 8.10.2.3: vm = 0.28 x sqrt(12) = 0.28 x 3.464102 = 0.969948 MPa;
        #   ratio = sqrt(12 / 10) = 1.095445.
        s14 = calculate_wall(urm(edition="S304-14"))
        s24 = calculate_wall(urm(edition="S304:24"))
        self.assertAlmostEqual(s14.shear.masonry_shear_strength, 0.885438, places=6)
        self.assertAlmostEqual(s24.shear.masonry_shear_strength, 0.969948, places=6)
        self.assertAlmostEqual(
            s24.shear.masonry_shear_strength / s14.shear.masonry_shear_strength, 1.095445, places=6
        )

    def test_s304_14_and_reinforced_walls_carry_no_note(self):
        s14 = calculate_wall(urm(edition="S304-14"))
        # Hollow 15 MPa Type S, Table 4 (p131): f'm = 10.0 MPa;
        # vm = 0.16 x 1.75 x sqrt(10) = 0.885438 MPa.
        self.assertAlmostEqual(s14.shear.masonry_shear_strength, 0.28 * math.sqrt(10.0), places=12)
        self.assertEqual(trace(s14, "vm").clause, "7.10.2.3")
        for result in (s14, calculate_wall(WallInput(edition="S304-14")), calculate_wall(WallInput(edition="S304:24"))):
            self.assertNotIn("errata", check(result, "Diagonal shear").detail)
            self.assertNotIn("errata", trace(result, "vm").equation)
        reinforced_24 = calculate_wall(WallInput(edition="S304:24"))
        self.assertIsNone(reinforced_24.shear.masonry_shear_strength)
        self.assertEqual(trace(reinforced_24, "vm").value, "-")


if __name__ == "__main__":
    unittest.main()
