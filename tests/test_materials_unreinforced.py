"""Materials and unreinforced walls from the 2026-12-03 audit (group 2: A3, A4,
B3, A6, B7, B2/C1/C2, C4).

Every expected number below is worked by hand from the clause text and the
CSA tables; none is taken from an engine helper. PDF page numbers refer to the
supplied S304-14 (August 2014) and S304:24 (April 2024) files.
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
    """A3. Definitions S304-14 2.2 (p26-27) / S304:24 3.1 (p30); Table 4 dagger
    note (p131 / p147); Table 5 (p132 / p148); 7.10.2.1 (p55-56) /
    8.10.2.1 (p62); 7.4 (p50) / 8.4 (p57)."""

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
        # Table 4 (p147), Type S, 15 MPa, solid column: 9 MPa.
        self.assertAlmostEqual(result.section.weighted_fm, 9.0)
        self.assertAlmostEqual(result.section.gamma_g, 0.5)
        # 8.4: 0.80 x 0.85 x 0.6 x 9 x 760000 = 2 790 720 N.
        self.assertAlmostEqual(result.axial_cap, 2790.72, places=6)
        # 8.10.2.3 as printed: vm = 0.16 (2 - 0.25) = 0.28 MPa.
        # Vr = 0.6 (0.28 x 190 x 4000 + 25000) x 0.5 = 71 340 N.
        self.assertAlmostEqual(result.shear.resistance, 71.34, places=6)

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
        # 7.1.2 (p49) / 8.1.2 (p55): columns of fully solid block or grout-filled
        # units. 400 x 3000 x 190: h > 5(190 + 10) = 1000, l < 3(200) = 600.
        for edition in ("S304-14", "S304:24"):
            base = urm(edition=edition, length=400.0, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            semi = calculate_wall(replace(base, unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.8))
            full = calculate_wall(replace(base, unreinforced_condition=FULL_SOLID))
            self.assertEqual(level(semi, "Column-sized member"), "blocked")
            self.assertEqual(level(full, "Column-sized member"), "pass")


if __name__ == "__main__":
    unittest.main()
