"""Materials and unreinforced walls from the 2026-12-03 audit, ported onto PR #1.

G1 ports the S304:24 8.10.2.3 errata class (audit E1/E3 and C4). G3 ports the
semi-solid units (A3), flashing (A4) and units above 30 MPa (B7) classes and adds
the PR #1 findings ND-M3 and ERV-3. G4 ports the unreinforced base dowels (B3)
and horizontal steel (B2, C1, C2) classes and adds the PR #1 findings ER-6,
ER-7, UI-2 and UI-3. G8 ports the uncracked shear-bond area class (A6, R3) and
adds the PR #1 findings ER-11 and ND-M4.

Every expected number below is worked by hand from the clause text and the CSA
tables; none is taken from an engine helper. PDF page numbers refer to the
supplied S304-14 (August 2014) file and to the current CSA S304:24 print
(April 2024, incl. June 2025 errata; 182 PDF pages).

PR #1 inputs: both face shells are declared 36.2 mm (S304:24 Ae otherwise uses the
3.1 minimum face shell), the case Pd is supplied with its basis, and reinforced
walls declare the least clear cell, min(100, t - 2 tf).
"""

from dataclasses import replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import batch_reporting  # noqa: E402
from in_plane_engine import UNIT_FACE_SHELL_REFERENCE, CalculationError, calculate_wall  # noqa: E402
from in_plane_engine import WallInput as _EngineWallInput  # noqa: E402

FULL_SOLID = "Full solid units (100 % net)"
SEMI_SOLID = "Semi-solid units (full mortar bedding)"


def WallInput(**values):  # noqa: N802 - fixture with the engine's signature
    """The least clear cell has no engine default: declare the unit's cell,
    min(100, t - 2 tf) with the reference mortar-bedded face shell."""
    if "least_clear_cell_dimension" not in values:
        t = values.get("thickness", 190.0)
        tf = values.get("face_shell_thickness") or UNIT_FACE_SHELL_REFERENCE["mortar_bedded"][float(t)]
        values["least_clear_cell_dimension"] = min(100.0, t - 2.0 * tf)
    return _EngineWallInput(**values)


def check(result, title):
    return next(c for c in result.checks if c.title == title)


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)


def level(result, title):
    matches = [c for c in result.checks if c.title == title]
    if not matches:
        return None
    assert len(matches) == 1, (title, matches)
    return matches[0].level


def status(result, check_id):
    """Batch/UI status (PASS, BLOCKED, INCOMPLETE, UNSUPPORTED, INFO) of one check."""
    return batch_reporting.check_status(next(c for c in result.checks if c.check_id == check_id))


def urm(**changes):
    base = WallInput(
        wall_type="Unreinforced masonry",
        bar_count=0,
        length=5000.0,
        height=3000.0,
        thickness=190.0,
        nominal_unit_strength=15.0,
        mortar_type="Type S",
        face_shell_thickness=36.2,
        minimum_face_shell_thickness=36.2,
        factored_axial=150.0,
        factored_moment=150.0,
        factored_shear=150.0,
        dead_load_compression=100.0,
        pd_basis="audit fixture: case Pd 100 kN",
    )
    return replace(base, **changes)


class S304_24UnreinforcedShearErrata(unittest.TestCase):
    """S304:24 8.10.2.3 (PDF p63, printed p57; June 2025 errata, delta
    mark in the margin): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), where
    Mf/(Vf dv) is not less than 0.25 nor more than 1. This is the same
    expression as S304-14 7.10.2.3 (p56). The first April 2024 print had no
    sqrt(f'm). The result states the clause, the errata and the equation
    (register I-5)."""

    NOTE = "Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)"

    def test_s304_24_unreinforced_uses_sqrt_fm_and_says_so(self):
        # Hollow 5000 x 3000 x 190, 15 MPa Type S: S304:24 Table 4 (PDF p149) f'm = 12.0 MPa.
        # dv = 0.8 x 5000 = 4000 mm; Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25.
        result = calculate_wall(urm(edition="S304:24"))
        # vm = 0.16 (2 - 0.25) sqrt(12) = 0.28 x 3.464102 = 0.969948 MPa.
        self.assertAlmostEqual(result.shear.masonry_shear_strength, 0.969948, places=6)
        vm_row = trace(result, "vm")
        self.assertEqual(vm_row.value, "0.9699")
        self.assertEqual(vm_row.unit, "MPa")
        self.assertEqual(vm_row.equation, self.NOTE)
        self.assertEqual(vm_row.clause, "8.10.2.3")
        self.assertIn(self.NOTE, check(result, "Diagonal shear").detail)
        self.assertEqual(result.shear.method, "S304:24 unreinforced shear route (" + self.NOTE + ")")
        # 8.10.2.1 (PDF p63): hollow Ae = 2 x 36.2 x 5000 = 362 000 mm2, Ag = 950 000 mm2,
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
            self.assertNotIn("proposed", text)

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
        reinforced_14 = calculate_wall(WallInput(edition="S304-14"))
        reinforced_24 = calculate_wall(WallInput(edition="S304:24"))
        for result in (s14, reinforced_14, reinforced_24):
            self.assertNotIn("errata", check(result, "Diagonal shear").detail)
            self.assertNotIn("errata", trace(result, "vm").equation)
        # S304-14 10.10.2.3 (p81): the reinforced wall has a vm, defined with Mf/(Vf dv) alone.
        self.assertEqual(trace(reinforced_14, "vm").clause, "10.10.2.3")
        self.assertIsNotNone(reinforced_14.shear.masonry_shear_strength)
        # S304:24 11.10.2 (beta routes): no vm.
        self.assertIsNone(reinforced_24.shear.masonry_shear_strength)
        self.assertEqual(trace(reinforced_24, "vm").value, "-")


class SemiSolidUnits(unittest.TestCase):
    """A3 (audit 65a37f6, final tests 25d2474). Definitions S304-14 2.2 (PDF
    p26-27) / S304:24 3.1 (PDF p31): a solid concrete block unit is full solid
    (net area 100 % of gross) or semi-solid (at least 75 %, less than 100 %).
    Table 4 dagger note (S304-14 PDF p131 / S304:24 PDF p149): semi-solid units
    use the effective area with the f'm of the solid column. Table 5 (PDF p132 /
    p150): "Concrete brick and block". gamma_g: 7.10.2.1 (PDF p56) / 8.10.2.1
    (PDF p63), item a) only for fully solid block. Pr,max: 7.4 (PDF p50) / 8.4
    (PDF p58). Columns: 7.1.2 (PDF p49) / 8.1.2 (PDF p56)."""

    def test_semi_solid_section_strength_and_shear_s304_14(self):
        result = calculate_wall(urm(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.80))
        # Ae = 0.80 x 5000 x 190 = 760 000 mm2 (full mortar bedding of the net area).
        self.assertAlmostEqual(result.section.area, 760_000.0, places=6)
        # Table 4, Type S, 15 MPa, "Solid units or grouted hollow units": 7.5 MPa.
        self.assertAlmostEqual(result.section.weighted_fm, 7.5)
        # 7.10.2.1 b): gamma_g = Ae/Ag = 0.80, but not greater than 0.5.
        self.assertAlmostEqual(result.section.gamma_g, 0.5)
        # Table 5, concrete brick and block, normal to bed joints, Type S.
        self.assertAlmostEqual(result.section.ft, 0.40)
        # 7.4: Pr,max = 0.80 (0.85 x 0.6 x 7.5 x 760 000) = 2 325 600 N.
        self.assertAlmostEqual(result.axial_cap, 2325.6, places=6)
        # Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25.
        # vm = 0.16 (2 - 0.25) sqrt(7.5) = 0.766812 MPa.
        # Vr = 0.6 (0.766812 x 190 x 4000 + 0.25 x 100 000) x 0.5 = 182 333 N.
        vm = 0.16 * 1.75 * math.sqrt(7.5)
        self.assertAlmostEqual(result.shear.resistance, 0.6 * (vm * 190 * 4000 + 25_000) * 0.5 / 1000, places=6)
        self.assertAlmostEqual(result.shear.resistance, 182.333, places=3)
        # Cap 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 x 0.5 = 249.76 kN does not govern.
        self.assertAlmostEqual(result.shear.maximum_resistance, 0.4 * 0.6 * math.sqrt(7.5) * 190 * 4000 * 0.5 / 1000, places=6)
        self.assertAlmostEqual(result.shear.maximum_resistance, 249.76, delta=0.01)
        # Self-weight = 5 x 3 x 0.19 m3 x 0.80 x 2100 kg/m3 x 9.81 = 46.97 kN (no cell grout).
        self.assertAlmostEqual(result.self_weight, 2.85 * 0.80 * 2100 * 9.81 / 1000, places=9)
        # Linear elastic uncracked limit at Pf = 150 kN (7.2.4): S/Ae = lw/6 =
        # 833.3 mm, S = 152 x 5000^2 / 6. Mr = (0.6 x 0.40 + 150000/760000) S
        # = 0.24 x 633.33e6 + 150000 x 833.33 = 152.0e6 + 125.0e6 = 277.0 kN-m
        # (the cracked value is capped at Pf x 0.33 lw = 247.5 kN-m).
        self.assertAlmostEqual(result.moment_resistance, 277.0, places=6)
        self.assertIn("semi-solid", trace(result, "Ae").equation)
        self.assertIn("semi-solid", trace(result, "gamma_g").equation)

    def test_semi_solid_s304_24(self):
        result = calculate_wall(urm(edition="S304:24", unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.80))
        # Table 4 (PDF p149), Type S, 15 MPa, solid column: 9 MPa.
        self.assertAlmostEqual(result.section.weighted_fm, 9.0)
        self.assertAlmostEqual(result.section.gamma_g, 0.5)
        # 8.4: 0.80 x 0.85 x 0.6 x 9 x 760 000 = 2 790 720 N.
        self.assertAlmostEqual(result.axial_cap, 2790.72, places=6)
        # 8.10.2.3 (PDF p63, June 2025 errata): Mf/(Vf dv) = 150e6 / (150e3 x 4000) = 0.25;
        # vm = 0.16 (2 - 0.25) sqrt(9) = 0.28 x 3 = 0.84 MPa.
        # 8.10.2.1 (PDF p63): Vr = 0.6 (0.84 x 190 x 4000 + 0.25 x 100 000) x 0.5
        #   = 0.6 x (638 400 + 25 000) x 0.5 = 199 020 N.
        self.assertAlmostEqual(result.shear.masonry_shear_strength, 0.84, places=12)
        self.assertAlmostEqual(result.shear.resistance, 199.02, places=6)
        # Upper limit 0.4 x 0.6 x sqrt(9) x 190 x 4000 x 0.5 = 273 600 N does not govern.
        self.assertAlmostEqual(result.shear.maximum_resistance, 273.6, places=6)

    def test_full_solid_keeps_gamma_one_and_the_old_label_is_an_alias(self):
        full = calculate_wall(urm(unreinforced_condition=FULL_SOLID))
        self.assertAlmostEqual(full.section.area, 950_000.0)
        self.assertAlmostEqual(full.section.gamma_g, 1.0)
        # 7.4: 0.80 x 0.85 x 0.6 x 7.5 x 950 000 = 2 907 000 N.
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
        # 7.1.2 (PDF p49) / 8.1.2 (PDF p56): columns of solid brick, fully solid
        # block, grout-filled hollow or grout-filled semi-solid units.
        # 400 x 3000 x 190: h = 3000 > 5(190 + 10) = 1000 and lw = 400 < 3(200) = 600.
        # PR #1 check: ip.column_dimension_limits (audit title "Column-sized member").
        for edition in ("S304-14", "S304:24"):
            base = urm(edition=edition, length=400.0, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            semi = calculate_wall(replace(base, unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.8))
            full = calculate_wall(replace(base, unreinforced_condition=FULL_SOLID))
            self.assertEqual(status(semi, "ip.column_dimension_limits"), "BLOCKED")
            self.assertIn("semi-solid", check(semi, "Column dimension limits").detail)
            self.assertEqual(status(full, "ip.column_dimension_limits"), "PASS")
            self.assertIn("full solid units", check(full, "Column dimension limits").detail)


class SemiSolidFindingNDM3(unittest.TestCase):
    """PR #1 finding ND-M3: the one "Solid units" option gave semi-solid block
    the full-solid values. Verifier's wall: S304-14 unreinforced 5000 x 3000 x
    190, 15 MPa Type S, Pf 200, Pd 180, Mf 300, Vf 150 kN. 7.10.2.1 (PDF
    p55-56), 7.10.2.3 (PDF p56), 7.4 (PDF p50); f'm = 7.5 MPa (Table 4 solid
    column, PDF p131)."""

    def wall(self, **changes):
        return urm(factored_axial=200.0, factored_moment=300.0, factored_shear=150.0, dead_load_compression=180.0,
                   **changes)

    def test_semi_solid_block_gets_half_the_full_solid_shear(self):
        # Mf/(Vf dv) = 300e6 / (150e3 x 4000) = 0.5; vm = 0.16 (2 - 0.5) sqrt(7.5)
        # = 0.24 x 2.738613 = 0.657267 MPa; vm t dv = 0.657267 x 190 x 4000 = 499 523 N.
        vm_t_dv = 0.16 * 1.5 * math.sqrt(7.5) * 190 * 4000
        full = calculate_wall(self.wall(unreinforced_condition=FULL_SOLID))
        semi = calculate_wall(self.wall(unreinforced_condition=SEMI_SOLID, unit_solid_fraction=0.80))
        # Full solid: Ae = 950 000 mm2, gamma_g = 1 (7.10.2.1 a));
        # Vr = 0.6 (499 523 + 0.25 x 180 000) x 1.0 = 326 714 N (cap 499.5 kN does not govern).
        self.assertAlmostEqual(full.section.area, 950_000.0)
        self.assertAlmostEqual(full.section.gamma_g, 1.0)
        self.assertAlmostEqual(full.shear.resistance, 0.6 * (vm_t_dv + 45_000) / 1000, places=6)
        self.assertAlmostEqual(full.shear.resistance, 326.714, places=3)
        self.assertAlmostEqual(full.axial_cap, 2907.0, places=6)
        # Semi-solid, 80 % net: Ae = 760 000 mm2, gamma_g = min(0.8, 0.5) = 0.5 (7.10.2.1 b));
        # Vr = 0.6 (499 523 + 45 000) x 0.5 = 163 357 N (cap 249.8 kN does not govern);
        # Pr,max = 0.80 x 0.85 x 0.6 x 7.5 x 760 000 = 2 325 600 N.
        self.assertAlmostEqual(semi.section.gamma_g, 0.5)
        self.assertAlmostEqual(semi.shear.resistance, 0.6 * (vm_t_dv + 45_000) * 0.5 / 1000, places=6)
        self.assertAlmostEqual(semi.shear.resistance, 163.357, places=3)
        self.assertAlmostEqual(semi.axial_cap, 2325.6, places=6)


def hollow_3000(**changes):
    """Hollow URM 3000 x 3000 x 190, tf = 36.2 declared in both editions:
    Ae = 72.4 x 3000 = 217 200 mm2, S = 72.4 x 3000^2 / 6 = 108.6e6 mm3,
    S / Ae = lw / 6 = 500 mm. f'm = 10 MPa (S304-14) / 12 MPa (S304:24), Table 4
    hollow, 15 MPa Type S. Case Pd 18 kN unless a test gives another."""
    base = WallInput(
        wall_type="Unreinforced masonry",
        bar_count=0,
        length=3000.0,
        height=3000.0,
        thickness=190.0,
        face_shell_thickness=36.2,
        minimum_face_shell_thickness=36.2,
        factored_axial=20.0,
        factored_moment=30.0,
        factored_shear=10.0,
        dead_load_compression=18.0,
        pd_basis="audit fixture: case Pd given by the test",
    )
    return replace(base, **changes)


class UnreinforcedOutOfPlaneClauses(unittest.TestCase):
    """G12 review: an unreinforced wall cites its own biaxial clauses, not the reinforced 10.8 / 11.8.

    S304-14 7.8.1 (c) and 7.8.2 (PDF p54), 7.9.3.2 (PDF p55, "shall be designed to satisfy Clause 7.2");
    S304:24 8.8.1 c), 8.8.2 and 8.9.3.2 with its Note (PDF p62). 7.8.2 / 8.8.2: "For linear elastic
    analysis" the tensile stresses of minor- and major-axis bending sum to less than phi_m ft.

    hollow_3000 at Pf 20 kN, Mf 30 kN-m: Pf/Ae = 20 000 / 217 200 = 0.0921 MPa, Mf/S = 30e6 / 108.6e6
    = 0.2762 MPa; in-plane tension 0.2762 - 0.0921 = 0.184 MPa < phi_m ft = 0.6 x 0.40 = 0.240 MPa, so
    the section is uncracked and Mr = (0.240 + 0.0921) x 108.6e6 = 36.06 kN-m (7.2.4 / 8.2.4), P-M
    utilization 30 / 36.06 = 0.832. Linked OOP utilization 0.10: 0.832 + 0.10 = 0.932 <= 1."""

    ids = batch_reporting.OOP_INTERACTION_CHECK_IDS

    def items(self, result):
        return {c.check_id: c for c in result.checks if c.check_id in self.ids}

    def test_unreinforced_wall_cites_7_8_and_8_8(self):
        cases = (("S304-14", "7.8", "7.8.1 (c)", "7.8.2", "7.9.3.2", "7.2.4"),
                 ("S304:24", "8.8", "8.8.1 c)", "8.8.2", "8.9.3.2", "8.2.4"))
        for edition, clause, item, tension, form, elastic in cases:
            with self.subTest(edition=edition):
                missing = self.items(calculate_wall(hollow_3000(edition=edition)))
                supplied = missing["ip.concurrent_minor_axis_oop_check_supplied"]
                self.assertEqual(supplied.clause, clause)
                self.assertIn(f"secondary effects of {item} are not evaluated", supplied.detail)
                self.assertIn(f"the {tension} tension-zone stresses", supplied.detail)
                self.assertEqual(batch_reporting.check_status(supplied), "INCOMPLETE")
                wall = hollow_3000(edition=edition, oop_check_provided=True, oop_utilization=0.10,
                                   oop_stability_passed=True)
                linked = calculate_wall(wall)
                found = self.items(linked)
                self.assertAlmostEqual(linked.stability.combined_utilization, 30 / 36.064 + 0.10, places=3)
                screen = found["ip.conservative_major_minor_interaction_screen"]
                self.assertEqual(screen.clause, f"{clause}; {form} form")
                self.assertIn(f"<= 1.000 (linear form of {form}).", screen.detail)
                self.assertEqual(found["ip.weak_axis_slenderness_and_stability"].clause, clause)
                zone = found["ip.urm_tension_zone_stress"]
                self.assertEqual((zone.clause, zone.kind), (tension, "review"))
                self.assertIn(f"uncracked, {elastic}", zone.detail)
                self.assertIn(f"phi_m ft = 0.240 MPa ({tension})", zone.detail)
                self.assertIn("In-plane: Mf/S - Pf/Ae = 0.184 MPa.", zone.detail)
                self.assertIn("utilization (0.100), not a stress", zone.detail)
                self.assertEqual(batch_reporting.check_status(zone), "BLOCKED")
                self.assertEqual(batch_reporting.interaction_status(linked), "BLOCKED")
                for c in (*missing.values(), *found.values()):
                    for text in ("10.8", "11.8", "10.9.3", "11.9.3", "Eq. 7.12"):
                        self.assertNotIn(text, c.clause + " " + c.detail)
                confirmed = calculate_wall(replace(wall, urm_tension_zone_confirmed=True))
                self.assertEqual(status(confirmed, "ip.urm_tension_zone_stress"), "PASS")
                self.assertEqual(batch_reporting.interaction_status(confirmed), "PASS")
                # Not linear elastic (declared cracked, 7.2.1 Note 3): 7.8.2 / 8.8.2 does not apply.
                cracked = calculate_wall(replace(wall, unreinforced_precracked=True))
                self.assertNotIn("ip.urm_tension_zone_stress", self.items(cracked))
                # No concurrent minor-axis bending (linked utilization 0): no item.
                self.assertNotIn("ip.urm_tension_zone_stress",
                                 self.items(calculate_wall(replace(wall, oop_utilization=0.0))))

    def test_reinforced_wall_keeps_10_8_and_11_8(self):
        for edition, clause, form in (("S304-14", "10.8", "10.9.3"), ("S304:24", "11.8", "11.9.3")):
            with self.subTest(edition=edition):
                result = calculate_wall(WallInput(edition=edition, factored_axial=300.0, factored_moment=300.0,
                                                  oop_check_provided=True, oop_utilization=0.10,
                                                  oop_stability_passed=True,
                                                  urm_tension_zone_confirmed=False))
                found = self.items(result)
                self.assertEqual(found["ip.concurrent_minor_axis_oop_check_supplied"].clause, clause)
                self.assertEqual(found["ip.conservative_major_minor_interaction_screen"].clause,
                                 f"{clause}; {form} form")
                self.assertIn(f"(linear form of {form}; textbook Eq. 7.12)",
                              found["ip.conservative_major_minor_interaction_screen"].detail)
                self.assertNotIn("ip.urm_tension_zone_stress", found)


class FlashingAtSection(unittest.TestCase):
    """A4 (audit e7d3bf6, final tests 25d2474). S304-14 5.2.1(a) (PDF p47) /
    S304:24 6.2.1 a) (PDF p54): ft = 0 where flashings go through the wall.
    Notes to 7.10.5.1 (PDF p57), 10.10.5 (PDF p81) / 8.10.5 (PDF p64), 11.10.5
    (PDF p98): mu from the flashing material. PR #1 port: the flashing mu is the
    separate input flashing_friction (no default), not sliding_friction."""

    def test_flashing_sets_ft_to_zero_and_cuts_the_uncracked_moment(self):
        for edition in ("S304-14", "S304:24"):
            plain = calculate_wall(hollow_3000(edition=edition))
            flashed = calculate_wall(hollow_3000(edition=edition, flashing_at_section=True))
            self.assertAlmostEqual(plain.section.ft, 0.40)
            self.assertEqual(flashed.section.ft, 0.0)
            # Without flashing (7.2.4 / 8.2.4): Mr = (0.6 x 0.40 + 20000/217200) S
            # = 0.24 x 108.6e6 + 20000 x 500 = 26.064e6 + 10.0e6 = 36.064 kN-m.
            self.assertAlmostEqual(plain.moment_resistance, 36.064, places=6)
            # With ft = 0: uncracked 20000 x 500 = 10.0 kN-m; cracked (7.2.2 / 8.2.2)
            # capped at Pf e_limit = 20 x 0.33 x 3.0 = 19.8 kN-m (7.2.1 / 8.2.1 Note 2) governs.
            self.assertAlmostEqual(flashed.moment_resistance, 19.8, places=6)
            self.assertEqual(level(plain, "Axial load plus in-plane moment"), "pass")
            self.assertEqual(level(flashed, "Axial load plus in-plane moment"), "blocked")
            ft_row = trace(flashed, "ft")
            self.assertEqual(ft_row.clause, "5.2.1(a)" if edition == "S304-14" else "6.2.1 a)")
            self.assertEqual(ft_row.value, "0.000")
            self.assertEqual(trace(plain, "ft").clause, "Table 5")
            self.assertIn("ft = 0", check(flashed, "Axial load plus in-plane moment").detail)

    def test_flashing_overrides_free_standing_limit(self):
        # Table 5 Note 1: 0.1 MPa for free-standing walls; 5.2.1(a) sets 0 at a flashing.
        result = calculate_wall(hollow_3000(free_standing=True, flashing_at_section=True))
        self.assertEqual(result.section.ft, 0.0)
        self.assertAlmostEqual(calculate_wall(hollow_3000(free_standing=True)).section.ft, 0.1)

    def test_no_bond_credit_across_a_flashing_between_courses(self):
        # Textbook Ex 7.11 pier 2 geometry: Pd = 31.6 kN, Auc entered 0.5 Ae = 108 600 mm2.
        # f'm = 10 MPa (Table 4, 15 MPa Type S, ungrouted, S304-14). The pier carries dead load only, so the
        # case of Pd = 0.9 D = 31.6 kN has Pf = 31.6 kN (G11: the checks use min(Pd, Pf); the fixture's
        # Pf = 20 kN would give 0.6 x 20 = 12.0 kN of friction).
        base = hollow_3000(sliding_plane="Between masonry courses", dead_load_compression=31.6, factored_axial=31.6,
                           uncracked_area_fraction=0.5)
        plain = calculate_wall(base)
        # 7.10.5.1: 0.16 x 0.6 x sqrt(10) x 108600 + 0.6 x 1.0 x 31600 = 32 969 + 18 960 = 51 929 N.
        self.assertAlmostEqual(plain.sliding.resistance, (0.16 * 0.6 * math.sqrt(10.0) * 108_600 + 0.6 * 31_600) / 1000, places=6)
        self.assertAlmostEqual(plain.sliding.resistance, 51.93, delta=0.01)
        flashed = calculate_wall(replace(base, flashing_at_section=True, flashing_friction=0.5))
        # Across the flashing: Auc = 0 and mu = 0.5 from the flashing material:
        # 0.6 x 0.5 x 31.6 = 9.48 kN.
        self.assertEqual(flashed.sliding.uncracked_area, 0.0)
        self.assertAlmostEqual(flashed.sliding.resistance, 9.48, places=6)
        self.assertIn("flashing", trace(flashed, "Auc").equation)
        self.assertEqual(trace(flashed, "Auc").value, "0.0")
        self.assertEqual(trace(plain, "Auc").value, "108600.0")
        # S304:24 8.10.5 has no phi_m on mu Pd: 0.5 x 31.6 = 15.8 kN.
        flashed24 = calculate_wall(replace(base, edition="S304:24", flashing_at_section=True, flashing_friction=0.5))
        self.assertAlmostEqual(flashed24.sliding.resistance, 15.8, places=6)

    def test_flashing_does_not_change_reinforced_flexure(self):
        wall = WallInput(factored_axial=200.0)
        self.assertEqual(
            calculate_wall(wall).moment_resistance,
            calculate_wall(replace(wall, flashing_at_section=True)).moment_resistance,
        )


class FlashingFrictionERV3(unittest.TestCase):
    """PR #1 finding ERV-3 (no flashing input) with the PR #1 no-silent-default
    rule: a flashing at the checked section with no friction coefficient for the
    flashing material leaves the sliding check INCOMPLETE; the masonry mu (1.0 /
    0.7) is never used across a flashing. Notes to S304-14 7.10.5.1 / 10.10.5
    (PDF p57 / p81), S304:24 8.10.5 / 11.10.5 (PDF p64 / p98)."""

    def test_flashing_without_its_friction_coefficient_is_incomplete(self):
        for edition, notes in (("S304-14", "Notes to 7.10.5.1 and 10.10.5"), ("S304:24", "Notes to 8.10.5 and 11.10.5")):
            for wall in (hollow_3000(edition=edition, flashing_at_section=True),
                         WallInput(edition=edition, dead_load_compression=200.0, pd_basis="test case Pd",
                                   flashing_at_section=True)):
                result = calculate_wall(wall)
                self.assertIsNone(result.sliding.resistance)
                self.assertIsNone(result.sliding.required_dowel_area)
                self.assertEqual(status(result, "ip.sliding_shear"), "INCOMPLETE")
                self.assertIn("friction coefficient of the flashing material is not entered",
                              check(result, "Sliding shear").detail)
                self.assertIn(notes, check(result, "Sliding shear").detail)

    def test_entered_flashing_friction_sets_the_reinforced_base_route(self):
        # Default reinforced wall, 5-15M developed at the base (kdev = 1: ld 411 mm < 1200 mm),
        # case Pd 200 kN, Vf 200 kN, mu = 0.5 of the flashing material.
        # C = Pd + phi_s As fy = 200 + 0.85 x 1000 x 400 / 1000 = 540 kN.
        # S304-14 10.10.5.1: Vr = 0.6 x 0.5 x 540 = 162.0 kN;
        #   required As = (200 000 / (0.6 x 0.5) - 200 000) / (0.85 x 400) = 1372.549 mm2.
        # S304:24 11.10.5.1 (no phi_m, register I-4): Vr = 0.5 x 540 = 270.0 kN;
        #   required As = (200 000 / 0.5 - 200 000) / 340 = 588.235 mm2.
        # G10 (UI M-7): a resistance check that is not met reads FAIL, as in the case row.
        for edition, vr, required, verdict in (("S304-14", 162.0, 1372.549, "FAIL"),
                                               ("S304:24", 270.0, 588.235, "PASS")):
            wall = WallInput(edition=edition, dead_load_compression=200.0, pd_basis="test case Pd",
                             flashing_at_section=True, flashing_friction=0.5)
            result = calculate_wall(wall)
            self.assertAlmostEqual(result.sliding.resistance, vr, places=6)
            self.assertAlmostEqual(result.sliding.required_dowel_area, required, places=3)
            self.assertEqual(status(result, "ip.sliding_shear"), verdict)  # Vf = 200 kN
            self.assertIn("mu = 0.50 of the flashing material", check(result, "Sliding shear").detail)
            # Without the flashing the masonry mu = 1.0 gives 0.6 x 540 = 324 kN / 540 kN.
            plain = calculate_wall(replace(wall, flashing_at_section=False, flashing_friction=None))
            self.assertAlmostEqual(plain.sliding.resistance, vr / 0.5, places=6)

    def test_flashing_friction_needs_a_flashing_and_a_valid_value(self):
        with self.assertRaises(CalculationError):
            calculate_wall(hollow_3000(flashing_friction=0.5))
        for value in (0.0, -0.2, 1.2, float("nan"), True):
            with self.subTest(value=value), self.assertRaises(CalculationError):
                calculate_wall(hollow_3000(flashing_at_section=True, flashing_friction=value))
        calculate_wall(hollow_3000(flashing_at_section=True, flashing_friction=1.0))


class UnitStrengthAbove30(unittest.TestCase):
    """B7 (audit 446d3e5; PR #1 already the same, F-041). Table 4 (S304-14
    PDF p131; S304:24 PDF p149): top row "30 or more"."""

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


class UnreinforcedBaseDowels(unittest.TestCase):
    """B3 and finding ER-6 (audit fcf40a7, final tests 25d2474). S304-14 7.10.5.1
    (PDF p57) / S304:24 8.10.5 (PDF p64): at the wall-to-support joint
    Vr = phi_m mu C (2014) or mu C (2024), C = Pd + the factored yield force of the
    vertical dowels detailed to develop yield on both sides (symbols, S304-14 2.3
    p29 / S304:24 3.2 p34). ld from 12.4.2.3 (p99) / 13.4.2.3 (p115), not less
    than 300 mm; 12.1.3 / 13.1.3 (p97 / p113) bar fit; both apply to any
    reinforcement in masonry (12.1.6). PR #1 port: urm_dowel_count is a new input,
    the dowel size and fy are the vertical-bar inputs, the result is the INFO check
    ip.unreinforced_base_dowels, and S304:24 credits a short dowel in proportion
    (3.2 C "factored tensile force that can be developed", register I-13) while
    S304-14 is all or nothing (dowels detailed to develop yield).

    Fixture: hollow_3000 with Pd = 40 kN, Vf = 40 kN, cell 100 mm, available
    vertical development 1200 mm, f'gr = 20 MPa (WallInput default)."""

    def base(self, **changes):
        return hollow_3000(dead_load_compression=40.0, factored_shear=40.0, factored_moment=20.0, factored_axial=40.0,
                           **changes)

    def test_developed_dowel_is_added_to_c(self):
        none = calculate_wall(self.base())
        # 7.10.5.1: Vr = phi_m mu C = 0.6 x 1.0 x 40 = 24.0 kN < Vf = 40: not met (FAIL since G10, UI M-7).
        self.assertAlmostEqual(none.sliding.resistance, 24.0, places=9)
        self.assertEqual(status(none, "ip.sliding_shear"), "FAIL")
        # Required dowel area: (40000 / 0.6 - 40000) / (0.85 x 400) = 26666.7 / 340 = 78.431 mm2.
        self.assertAlmostEqual(none.sliding.required_dowel_area, (40_000 / 0.6 - 40_000) / 340.0, places=9)
        self.assertFalse(any(c.check_id == "ip.unreinforced_base_dowels" for c in none.checks))
        for edition, expected in (("S304-14", 44.4), ("S304:24", 74.0)):
            with self.subTest(edition=edition):
                one = calculate_wall(self.base(edition=edition, urm_dowel_count=1, bar_size="10M"))
                # 10M, db = 11.3 mm, Ab = 100 mm2, k3 = 0.8 (not 25M), k1 = k2 = 1, Ktr = 0:
                # (dcs + Ktr) = min(dcs, 2.5 db) = min(50 (S304-14: cell/2) or 95 (S304:24: t/2), 28.25) = 28.25 mm;
                # ld = 1.15 x 0.8 x 400 x 100 / (28.25 x sqrt(20)) = 36800 / 126.338 = 291.3 mm -> 300 mm minimum.
                self.assertAlmostEqual(one.detailing.vertical_development_required, 300.0)
                self.assertAlmostEqual(one.sliding.developed_vertical_area, 100.0)
                # C = 40000 + phi_s As fy = 40000 + 0.85 x 100 x 400 = 74000 N.
                # S304-14: Vr = 0.6 x 1.0 x 74.0 = 44.4 kN; S304:24: Vr = 1.0 x 74.0 = 74.0 kN (ER-6; PR #1: 24.0 / 40.0).
                self.assertAlmostEqual(one.sliding.resistance, expected, places=9)
                self.assertEqual(status(one, "ip.sliding_shear"), "PASS")
                self.assertEqual(status(one, "ip.unreinforced_base_dowels"), "INFO")
                detail = check(one, "Unreinforced-wall base dowels").detail
                # G11: C uses min(Pd, Pf) = min(40, 40) = 40 kN.
                self.assertIn("C = max(0, min(Pd, Pf) + phi_s As,dev fy) = max(0, 40.00 + 34.00) = 74.00 kN", detail)
                self.assertIn("not used in flexure", detail)
        # Two 15M (db = 16.0, Ab = 200): (dcs + Ktr) = min(50, 40) = 40 mm;
        # ld = 1.15 x 0.8 x 400 x 200 / (40 x 4.47214) = 73600 / 178.885 = 411.4 mm <= 1200.
        # C = 40000 + 0.85 x 400 x 400 = 176000 N; S304-14 Vr = 0.6 x 176.0 = 105.6 kN.
        two = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M"))
        self.assertAlmostEqual(two.detailing.vertical_development_required, 73_600 / (40.0 * math.sqrt(20.0)), places=6)
        self.assertAlmostEqual(two.sliding.resistance, 105.6, places=9)

    def test_sliding_label_names_c(self):
        # ER-6 label: the support-joint method states phi_m mu C (7.10.5.1) / mu C (8.10.5).
        method14 = calculate_wall(self.base(urm_dowel_count=1, bar_size="10M")).sliding.method
        self.assertIn("Vr = phi_m mu C (7.10.5.1)", method14)
        self.assertNotIn("phi_m mu P1", method14)
        method24 = calculate_wall(self.base(edition="S304:24", urm_dowel_count=1, bar_size="10M")).sliding.method
        self.assertIn("Vr = mu C without phi_m", method24)
        self.assertIn("8.10.5", method24)

    def test_short_dowel_follows_the_edition_rule(self):
        # Available 250 mm < ld = 300 mm (10M, above).
        short = self.base(urm_dowel_count=1, bar_size="10M", available_vertical_development=250.0)
        r14 = calculate_wall(short)
        # S304-14 7.10.5.1: only dowels detailed to develop yield count: As,dev = 0, Vr = 0.6 x 40 = 24.0 kN.
        self.assertEqual(r14.sliding.developed_vertical_area, 0.0)
        self.assertAlmostEqual(r14.sliding.resistance, 24.0, places=9)
        # G4 review: the text cites the unreinforced-wall clause of the edition.
        self.assertIn("dowels developed over 250 mm < ld 300.0 mm are not counted (7.10.5.1: dowels detailed to "
                      "develop fy; register I-13)", r14.sliding.method)
        self.assertEqual(status(r14, "ip.unreinforced_base_dowels"), "INFO")
        self.assertIn("not credited", check(r14, "Unreinforced-wall base dowels").detail)
        r24 = calculate_wall(replace(short, edition="S304:24"))
        # S304:24 3.2 C: kdev = 250 / 300 = 0.83333; As,dev = 100 x 0.83333 = 83.333 mm2;
        # C = 40000 + 0.85 x 83.333 x 400 = 40000 + 28333.3 = 68333.3 N; Vr = mu C = 68.333 kN
        # (the audit gave 0 here; the PR #1 proportional rule, register I-13, governs).
        self.assertAlmostEqual(r24.sliding.developed_vertical_area, 100.0 * 250.0 / 300.0, places=9)
        self.assertAlmostEqual(r24.sliding.resistance, 40.0 + 0.85 * (100.0 * 250.0 / 300.0) * 400.0 / 1000.0, places=9)
        self.assertAlmostEqual(r24.sliding.resistance, 68.333333, places=5)
        self.assertIn("3.2 C", check(r24, "Unreinforced-wall base dowels").detail)

    def test_oversized_dowel_is_not_credited(self):
        # 12.1.3 / 13.1.3: 25M, db = 25.2 mm > 40 / 2 = 20 mm: not counted; Vr = Pd route only.
        for edition, clause, expected in (("S304-14", "12.1.3", 24.0), ("S304:24", "13.1.3", 40.0)):
            with self.subTest(edition=edition):
                big = calculate_wall(self.base(edition=edition, urm_dowel_count=1, bar_size="25M",
                                               least_clear_cell_dimension=40.0))
                self.assertEqual(big.sliding.developed_vertical_area, 0.0)
                self.assertAlmostEqual(big.sliding.resistance, expected, places=9)
                self.assertIn(clause, check(big, "Unreinforced-wall base dowels").detail)

    def test_dowels_only_at_the_support_joint_and_never_in_flexure(self):
        between = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M", sliding_plane="Between masonry courses",
                                           uncracked_area_fraction=0.0))
        # 7.10.5.1 between courses: 0.16 phi_m sqrt(f'm) Auc + phi_m mu P1 with Auc = 0 (no C):
        # Vr = 0.6 x 1.0 x 40 = 24.0 kN.
        self.assertEqual(between.sliding.developed_vertical_area, 0.0)
        self.assertAlmostEqual(between.sliding.resistance, 24.0, places=9)
        self.assertEqual(status(between, "ip.unreinforced_base_dowels"), "INFO")
        self.assertIn("between masonry courses", check(between, "Unreinforced-wall base dowels").detail)
        plain = calculate_wall(self.base())
        doweled = calculate_wall(self.base(urm_dowel_count=2, bar_size="15M"))
        self.assertEqual(plain.moment_resistance, doweled.moment_resistance)
        self.assertEqual(plain.axial_cap, doweled.axial_cap)
        self.assertEqual(doweled.section.bar_positions, ())

    def test_dowels_raise_the_a371_review(self):
        # Final review (F8). S304-14 12.1.6 (PDF p97) / S304:24 13.1.6 (PDF p114): "Reinforcement used in masonry
        # construction shall be detailed, fabricated, and installed in accordance with CSA A371". Base dowels are
        # such reinforcement, and their S304 bar fit does not show A371 compliance (register I-21), so the review
        # item is asked for until the designer confirms it. Before: no item. No resistance depends on it: 2-15M,
        # C = 40 + 0.85 x 400 x 400 / 1000 = 176.0 kN, Vr = 0.6 x 176.0 = 105.6 kN (S304-14), 176.0 kN (S304:24).
        for edition, slide in (("S304-14", 105.6), ("S304:24", 176.0)):
            with self.subTest(edition=edition):
                plain = calculate_wall(self.base(edition=edition))
                self.assertFalse([c for c in plain.checks if c.check_id == "ip.a371_clearance_and_placement"])
                for confirmed, expected in ((False, "BLOCKED"), (True, "PASS")):
                    dowels = calculate_wall(self.base(edition=edition, urm_dowel_count=2, bar_size="15M",
                                                      a371_confirmed=confirmed))
                    self.assertEqual(status(dowels, "ip.a371_clearance_and_placement"), expected)
                    self.assertEqual(check(dowels, "A371 reinforcement clearance and placement").kind, "review")
                    self.assertAlmostEqual(dowels.sliding.resistance, slide, places=9)

    def test_dowel_count_is_validated(self):
        for value in (-1, 1.5, True):
            with self.subTest(value=value), self.assertRaises(CalculationError):
                calculate_wall(self.base(urm_dowel_count=value))
        # A reinforced wall's dowels are its developed vertical bars: no silent second input.
        with self.assertRaises(CalculationError):
            calculate_wall(WallInput(urm_dowel_count=1))


class UnreinforcedHorizontalSteel(unittest.TestCase):
    """B2, C1, C2 and findings ER-7, UI-2, UI-3 (audit 152f030, final tests
    25d2474). 7.1.1 Note (S304-14 p49) / 8.1.1 Note (S304:24 p56): reinforcement
    not relied upon may be ignored. 7.10.4 (p56-57) / 8.10.4 (p64): stack pattern
    needs continuous horizontal steel at <= 800 mm (bond beams) or 400 mm (wire);
    Vr = phi_m mu Ch, mu = 0.7 (2014) or Vr = mu Ch, mu = 1.0 (2024). The 2 %,
    600 mm, lw/2 and anchorage limits are reinforced-wall rules (10.15 / 11.15) and
    do not apply. 12.1.3 / 12.1.4 apply to any reinforcement in masonry (12.1.6,
    p97). PR #1 port: checks are looked up by check_id; the audit "warning" is an
    INFO check. Final review (F2, F4): bond-beam bars credited as head-joint
    steel need their ld on both sides of the joint, not PR #1's end anchorage
    declaration (bond_beam_anchorage), which is a condition of Vs."""

    REINFORCED_WALL_LIMITS = (
        "ip.maximum_horizontal_reinforcement",
        "ip.horizontal_reinforcement_spacing",
        "ip.horizontal_reinforcement_continuity_and_anchorage",
    )

    def assertNoCheck(self, result, check_id):  # noqa: N802
        self.assertFalse(any(c.check_id == check_id for c in result.checks), check_id)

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
            horizontal_continuity_confirmed=True,
            available_horizontal_development=2000.0,
            bond_beam_anchorage="mechanical",
        )
        return replace(base, **changes)

    def test_running_bond_wire_at_800_is_information_only(self):
        # ER-7 / UI-2: PR #1 blocked this wall on the 600 mm limit "applied by analogy".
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
                            horizontal_continuity_confirmed=confirmed,
                        )
                    )
                    for check_id in self.REINFORCED_WALL_LIMITS:
                        self.assertNoCheck(result, check_id)
                    info = check(result, "Horizontal reinforcement in unreinforced wall")
                    self.assertEqual(status(result, "ip.horizontal_reinforcement_in_unreinforced_wall"), "INFO")
                    # G13 (mutant B2-01): the item is information that passes. A blocked level would make every
                    # batch case with it OUTSTANDING (load_combinations counts each item not at "pass").
                    self.assertEqual(info.level, "pass")
                    self.assertEqual(info.clause, note)
                    self.assertIn("800 mm", info.detail)
                    # 3.65 mm wire within 3.0 to min(5, 10/2) = 5 mm (12.1.4 / 13.1.4).
                    self.assertEqual(status(result, "ip.joint_reinforcement_wire_diameter"), "PASS")
                    self.assertNoCheck(result, "ip.stack_pattern_head_joint_reinforcement")
                    self.assertEqual(result.shear.steel_resistance, 0.0)
                    # UI-2: no reinforced-wall Vs sentence in the unreinforced diagonal shear.
                    self.assertNotIn("Vs not credited", check(result, "Diagonal shear").detail)
                    self.assertNotIn("not credited", trace(result, "Vs").equation)
                    self.assertNotIn("limit 600 mm", trace(result, "Vs").equation)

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
        self.assertEqual(status(result, "ip.bond_beam_bar_fit_in_masonry_space"), "PASS")
        # Not relied upon in running bond: no development gate.
        self.assertNoCheck(result, "ip.bond_beam_bar_development")
        self.assertEqual(status(result, "ip.horizontal_reinforcement_in_unreinforced_wall"), "INFO")
        for check_id in self.REINFORCED_WALL_LIMITS:
            self.assertNoCheck(result, check_id)

    def test_stack_bond_beams_at_800_pass_and_at_1000_are_blocked(self):
        # 7.10.4 / 8.10.4: bond beams at <= 800 mm (PR #1 blocked 800 mm on the 600 mm limit by analogy).
        for edition, clause in (("S304-14", "7.10.4"), ("S304:24", "8.10.4")):
            with self.subTest(edition=edition):
                ok = calculate_wall(replace(self.stack(), edition=edition))
                head = check(ok, "Stack-pattern head-joint reinforcement")
                self.assertEqual(status(ok, "ip.stack_pattern_head_joint_reinforcement"), "PASS")
                self.assertEqual(head.clause, clause)
                self.assertIn("800 mm", head.detail)
                self.assertIn("200.0 mm2", head.detail)
                self.assertEqual(status(ok, "ip.bond_beam_bar_development"), "PASS")
                for check_id in self.REINFORCED_WALL_LIMITS + ("ip.horizontal_reinforcement_in_unreinforced_wall",):
                    self.assertNoCheck(ok, check_id)
                wide = calculate_wall(replace(self.stack(horizontal_reinforcement_spacing=1000.0), edition=edition))
                self.assertEqual(status(wide, "ip.stack_pattern_head_joint_reinforcement"), "BLOCKED")

    def test_stack_bond_beam_development_is_required(self):
        # 12.4.2.3 / 13.4.2.3: ld is never less than 300 mm, so 100 mm cannot
        # develop yield on both sides of the head joint (7.10.4 Ch definition).
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(self.stack(available_horizontal_development=100.0), edition=edition))
                self.assertEqual(status(result, "ip.bond_beam_bar_development"), "BLOCKED")
                self.assertEqual(status(result, "ip.stack_pattern_head_joint_reinforcement"), "BLOCKED")

    def test_stack_head_joint_steel_needs_no_end_anchorage(self):
        # Final review, F2 / F4. S304-14 7.10.4 (PDF p56-57): Ch is the factored yield force of the
        # horizontal steel crossing the joint that is detailed to develop yield on both sides of it; S304:24
        # 8.10.4 (PDF p64) with Ch in 3.2 (PDF p34). 12.4.11.2 / 13.4.11.2 (PDF p103 / p120) anchor
        # "transverse reinforcement provided for shear", so straight continuous bars tie the head joints.
        # 4000 x 3000 mm, 15M at 800 mm, four levels cross the joint: As = 4 x 200 = 800 mm2; Ch = phi_s As fy
        # = 0.85 x 800 x 400 = 272 000 N. S304-14: Vr = phi_m 0.7 Ch = 0.6 x 0.7 x 272 = 114.24 kN; S304:24:
        # Vr = 1.0 x 272 = 272.0 kN. Before: 0.0 kN, FAIL, with "Straight bars, or not declared".
        # ld (k1 = 1.0, dcs + Ktr = 2.5 x 16 = 40 mm) = 1.15 x 0.8 x 400 x 200 / (40 x sqrt(20)) = 411.4 mm:
        # 412 mm available is enough, 411 mm is not.
        wall = self.stack(length=4000.0, stack_joint_area=800.0, stack_vertical_shear=50.0)
        for edition, expected in (("S304-14", 114.24), ("S304:24", 272.0)):
            for anchorage in (None, "standard_hook", "mechanical"):
                with self.subTest(edition=edition, anchorage=anchorage):
                    result = calculate_wall(replace(wall, edition=edition, bond_beam_anchorage=anchorage,
                                                    available_horizontal_development=412.0))
                    head = check(result, "Stack-pattern head-joint reinforcement")
                    self.assertEqual(status(result, "ip.stack_pattern_head_joint_reinforcement"), "PASS")
                    self.assertIn("developed (ld) on both sides of the head joint", head.detail)
                    self.assertIn("no end anchorage is needed for Ch", head.detail)
                    self.assertAlmostEqual(result.shear.stack_vertical_resistance, expected, places=9)
                    self.assertEqual(status(result, "ip.stack_pattern_vertical_joint_shear"), "PASS")
                    short = calculate_wall(replace(wall, edition=edition, bond_beam_anchorage=anchorage,
                                                   available_horizontal_development=411.0))
                    self.assertEqual(short.shear.stack_vertical_resistance, 0.0)
                    self.assertEqual(status(short, "ip.stack_pattern_head_joint_reinforcement"), "BLOCKED")
                    self.assertIn("not credited as head-joint steel: available development 411 mm < ld 411.4 mm",
                                  check(short, "Stack-pattern head-joint reinforcement").detail)

    def test_stack_wire_at_400_passes_and_at_500_is_blocked(self):
        # G6 (A10): head-joint wire is continuous only with a Class B lap (7.10.4 / 8.10.4 with
        # 10.15.3 / 11.15.3, 12.5.4.2 / 13.5.4.2): 3.65 mm deformed wire, ld = 300 mm (floor),
        # lap = max(300, 1.3 x 300) = 390 mm; 400 mm entered.
        wire = self.stack(
            horizontal_reinforcement_type="Joint reinforcement",
            horizontal_reinforcement_area=21.0,
            horizontal_reinforcement_spacing=400.0,
            bond_beam_anchorage=None,
            provided_wire_lap=400.0,
        )
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                self.assertEqual(status(calculate_wall(replace(wire, edition=edition)),
                                        "ip.stack_pattern_head_joint_reinforcement"), "PASS")
                wide = replace(wire, edition=edition, horizontal_reinforcement_spacing=500.0)
                self.assertEqual(status(calculate_wall(wide), "ip.stack_pattern_head_joint_reinforcement"), "BLOCKED")

    def test_stack_vertical_joint_shear_friction(self):
        # UI-3: clause 7.10.4 / 8.10.4, not the reinforced-wall 10.10.4 / 11.10.4.
        # Four levels of one 15M cross the head joint (3000 mm high, s = 800 mm):
        # As = 4 x 200 = 800 mm2; Ch = phi_s As fy = 0.85 x 800 x 400 = 272 000 N.
        # S304-14 7.10.4: Vr = phi_m mu Ch = 0.6 x 0.7 x 272 = 114.24 kN < 120: not met (FAIL since G10, UI M-7).
        # S304:24 8.10.4: Vr = mu Ch = 1.0 x 272 = 272 kN >= 120: pass.
        # (PR #1: 0.0 kN in both, as the 800 mm spacing was refused by analogy to 10.15.1.4.)
        wall = self.stack(stack_joint_area=800.0, stack_vertical_shear=120.0)
        for edition, expected, expected_status, clause in (
            ("S304-14", 114.24, "FAIL", "7.10.4"),
            ("S304:24", 272.0, "PASS", "8.10.4"),
        ):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertAlmostEqual(result.shear.stack_vertical_resistance, expected, places=9)
                joint = check(result, "Stack-pattern vertical joint shear")
                self.assertEqual(status(result, "ip.stack_pattern_vertical_joint_shear"), expected_status)
                self.assertEqual(joint.clause, clause)
                self.assertEqual(trace(result, "Vr,vertical joint").clause, clause)

    def test_reinforced_stack_pattern_keeps_its_own_clauses(self):
        wall = WallInput(
            bond_pattern="Stack pattern",
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=800.0,
            horizontal_continuity_confirmed=True,
            bond_beam_anchorage="mechanical",
            stack_joint_area=800.0,
            stack_vertical_shear=50.0,
        )
        for edition, clause in (("S304-14", "10.10.4"), ("S304:24", "11.10.4")):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertEqual(check(result, "Stack-pattern head-joint reinforcement").clause, clause)
                self.assertEqual(check(result, "Stack-pattern vertical joint shear").clause, clause)
                self.assertEqual(trace(result, "Vr,vertical joint").clause, clause)

    def test_diagonal_and_sliding_clause_labels(self):
        # C1 / C2: the clause of the check and of the trace rows follows the wall type.
        cases = (
            (urm(), "S304-14", "7.10.2", "7.10.5.1"),
            (urm(), "S304:24", "8.10.2", "8.10.5"),
            (WallInput(), "S304-14", "10.10.2", "10.10.5.1"),
            (WallInput(), "S304:24", "11.10.2", "11.10.5.1"),
            (WallInput(wall_type="Partially grouted reinforced masonry"), "S304-14", "10.10.2", "10.10.5.1"),
        )
        for wall, edition, clause, sliding_clause in cases:
            with self.subTest(wall=wall.wall_type, edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertEqual(check(result, "Diagonal shear").clause, clause)
                for row in ("Vr", "Vm", "Vs", "gamma_g", "dv", "M/(Vdv)", "Pd"):
                    self.assertEqual(trace(result, row).clause, clause, row)
                self.assertEqual(check(result, "Sliding shear").clause, sliding_clause)
                self.assertEqual(trace(result, "Vr,slide").clause, sliding_clause)
        # vm row: 7.10.2.3 for the unreinforced S304-14 wall.
        self.assertEqual(trace(calculate_wall(urm()), "vm").clause, "7.10.2.3")
        # The no-horizontal-steel row of an unreinforced wall cites its own shear clause, not 10.15.1.4.
        row = trace(calculate_wall(urm()), "Vr (no horizontal steel)")
        self.assertEqual(row.clause, "7.10.2")
        self.assertIn("no Vs term", row.equation)
        self.assertEqual(trace(calculate_wall(WallInput()), "Vr (no horizontal steel)").clause, "10.15.1.4")
        # G4 review: the Vs row of an unreinforced wall states that it has no Vs term (UI-2), in both editions.
        for edition in ("S304-14", "S304:24"):
            self.assertTrue(trace(calculate_wall(replace(urm(), edition=edition)), "Vs").equation
                            .endswith("; no Vs term for an unreinforced wall"), edition)
        # G4 review: S304-14 dowels short of ld are not counted, citing the reinforced-wall clause 10.10.5.1
        # (15M, ld = 1.15 x 0.8 x 400 x 200 / (40 x sqrt 20) = 411.4 mm > 300 mm available). S304:24 scales by
        # kdev = 300 / 411.44 = 0.7292 instead (3.2 C, register I-13) and has no "not counted" text.
        short14 = calculate_wall(WallInput(available_vertical_development=300.0))
        self.assertIn("dowels developed over 300 mm < ld 411.4 mm are not counted (10.10.5.1: dowels detailed to "
                      "develop fy; register I-13)", short14.sliding.method)
        short24 = calculate_wall(WallInput(edition="S304:24", available_vertical_development=300.0))
        self.assertNotIn("not counted", short24.sliding.method)
        self.assertIn("As,dev x kdev = 0.7292 (S304:24 Clause 3 C", short24.sliding.method)


class UncrackedBondArea(unittest.TestCase):
    """G8: audit A6 (9537090) and R3 (e0ea7ab, OP3), PR #1 findings ER-11 and ND-M4.

    Auc = "the uncracked portion of the effective cross-sectional area of the wall that provides shear bond
    capacity (applied out-of-plane loads in addition to the applied in-plane loads can cause cracking of the
    masonry wall)" (S304-14 7.10.5.1, PDF p57; S304:24 3.2, PDF p34). Between courses:
    S304-14 7.10.5.1: Vr = 0.16 phi_m sqrt(f'm) Auc + phi_m mu P1 (P1 read as Pd, register I-3);
    S304:24 8.10.5 (PDF p64): Vr = 0.16 phi_m sqrt(f'm) Auc + mu Pd (printed without phi_m, register I-4).
    Reinforced walls use the same route through 10.10.5 Note 1 (PDF p81) / 11.10.5 Note 1 (PDF p98).

    Not entered, Auc is computed from the in-plane state at Pf and Mf (reverses PR #1 policy F-045, zero bond
    credit unless entered): unreinforced Ae when uncracked by linear elastic analysis, tension <= phi_m ft
    (7.2.4, PDF p50 / 8.2.4, PDF p57); otherwise the no-tension compressed length 3(lw/2 - e), e = Mf/Pf,
    0 to lw, times the effective thickness (textbook Example 7.11, PDF p97: at e = lw/3 the crack depth is
    lw/2, Auc = 2 tf lw/2 = 108 600 mm2 for the 3000 mm pier). Reinforced: Ae within the neutral-axis depth
    c of the strain-compatible section at Pf. PR #1 port (ER-11, ND-M4): an entered value above the computed
    one is used only when confirmed (uncracked_area_confirmed); until then the computed value is used and the
    review item ip.uncracked_area_above_computed is BLOCKED.

    hollow_3000: Ae = 72.4 x 3000 = 217 200 mm2, S = 108.6e6 mm3, ft = 0.40 MPa (Table 5, Type S), f'm = 10
    (S304-14) / 12 MPa (S304:24). 0.16 x 0.6 = 0.096."""

    def between(self, **changes):
        return hollow_3000(sliding_plane="Between masonry courses", dead_load_compression=31.6, **changes)

    def test_unreinforced_cracked_at_e_lw_over_3_gives_half_ae(self):
        # Declared cracked (7.2.1 Note 3), e = 50 / 50 = 1.0 m = lw/3: compressed length
        # 3(1500 - 1000) = 1500 mm; Auc = 1500 x 72.4 = 108 600 mm2 = 0.5 Ae (textbook Ex 7.11).
        # S304-14: 0.096 x sqrt(10) x 108 600 + 0.6 x 1.0 x 31 600 = 32 968.7 + 18 960 = 51 928.7 N
        # (the textbook's 48.4 kN uses f'm = 8 MPa).
        # S304:24: 0.096 x sqrt(12) x 108 600 + 1.0 x 31 600 = 36 115.3 + 31 600 = 67 715.3 N.
        for edition, expected in (("S304-14", 51.929), ("S304:24", 67.715)):
            with self.subTest(edition=edition):
                result = calculate_wall(self.between(edition=edition, factored_axial=50.0, factored_moment=50.0,
                                                     unreinforced_precracked=True))
                self.assertAlmostEqual(result.sliding.uncracked_area, 108_600.0, places=6)
                self.assertAlmostEqual(result.sliding.computed_uncracked_area, 108_600.0, places=6)
                self.assertAlmostEqual(result.sliding.resistance, expected, places=3)
                self.assertIn("3(lw/2 - e) = 1500 mm", trace(result, "Auc").equation)
        # Fully grouted hollow: the effective thickness is t = 190 mm, Auc = 1500 x 190 = 285 000 mm2;
        # f'm = 7.5 MPa: 0.096 x sqrt(7.5) x 285 000 + 18 960 = 74 928.4 + 18 960 = 93 888.4 N.
        grouted = calculate_wall(self.between(unreinforced_condition="Fully grouted hollow", factored_axial=50.0,
                                              factored_moment=50.0, unreinforced_precracked=True))
        self.assertAlmostEqual(grouted.sliding.uncracked_area, 285_000.0, places=6)
        self.assertAlmostEqual(grouted.sliding.resistance, 93.888, places=3)

    def test_unreinforced_uncracked_section_gives_full_ae(self):
        # 7.2.4: (phi_m ft + Pf/Ae) S = (0.6 x 0.40 + 50 000/217 200) x 108.6e6 = 26.064 + 25.0
        # = 51.064 kN-m >= Mf = 50 kN-m: uncracked, Auc = Ae = 217 200 mm2;
        # Vr = 0.096 x sqrt(10) x 217 200 + 18 960 = 65 937.3 + 18 960 = 84 897.3 N.
        result = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0))
        self.assertAlmostEqual(result.sliding.uncracked_area, 217_200.0, places=6)
        self.assertAlmostEqual(result.sliding.resistance, 84.897, places=3)
        self.assertIn("uncracked under Pf and Mf", trace(result, "Auc").equation)
        self.assertIn("7.2.4", trace(result, "Auc").equation)
        self.assertIn("8.2.4", trace(calculate_wall(replace(result.wall, edition="S304:24")), "Auc").equation)
        # Mf = 60 > 51.064: cracked; e = 1200 mm, length 3(1500 - 1200) = 900 mm, Auc = 900 x 72.4 = 65 160 mm2;
        # Vr = 0.096 x sqrt(10) x 65 160 + 18 960 = 19 781.2 + 18 960 = 38 741.2 N.
        cracked = calculate_wall(self.between(factored_axial=50.0, factored_moment=60.0))
        self.assertAlmostEqual(cracked.sliding.uncracked_area, 65_160.0, places=6)
        self.assertAlmostEqual(cracked.sliding.resistance, 38.741, places=3)
        # e = 100 / 20 = 5 m > lw/2: nothing in compression by this model; friction only. G11 (L-2, ND-2):
        # Pd in the check = min(Pd 31.6, Pf 20) = 20 kN, Vr = 0.6 x 1.0 x 20 = 12.0 kN (PR #1: 0.6 x 31.6 = 18.96).
        none = calculate_wall(self.between(factored_axial=20.0, factored_moment=100.0))
        self.assertEqual(none.sliding.uncracked_area, 0.0)
        self.assertAlmostEqual(none.pd_used, 20.0, places=12)
        self.assertAlmostEqual(none.sliding.resistance, 0.6 * 20.0, places=9)

    def test_reinforced_uses_the_compression_zone_at_pf(self):
        # Fully grouted 5000 x 5000 x 190, 5-15M at 100, 1300, 2500, 3700, 4900 mm, S304-14 f'm = 7.5 MPa
        # (Table 4), beta1 = 0.8. At c = 1000 mm: masonry 0.85 x 0.6 x 7.5 x 190 x 800 = 581 400 N; bar at
        # 1300: 0.003 x 300 / 1000 x 200 000 = 180 MPa -> 0.85 x 200 x 180 = 30 600 N; bars at 2500, 3700,
        # 4900 yield: 3 x 0.85 x 200 x 400 = 204 000 N; the bar at 100 is in compression, untied, not counted.
        # P = 581 400 - 30 600 - 204 000 = 346 800 N, so Pf = 346.8 kN gives c = 1000 mm and
        # Auc = 1000 x 190 = 190 000 mm2.
        wall = WallInput(sliding_plane="Between masonry courses", factored_axial=346.8, factored_moment=500.0,
                         factored_shear=150.0, dead_load_compression=200.0, pd_basis="test case Pd",
                         vertical_bars_developed_at_base=False)
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.sliding.uncracked_area, 190_000.0, delta=0.5)
        self.assertIn("c = 1000 mm", trace(result, "Auc").equation)
        self.assertEqual(trace(result, "Auc").clause, "10.10.5 Note 1; 7.10.5.1")
        # 7.10.5.1 by 10.10.5 Note 1: 0.096 x sqrt(7.5) x 190 000 + 0.6 x 200 000 = 49 952.3 + 120 000 N.
        self.assertAlmostEqual(result.sliding.bond_route, 169.952, places=3)
        # S304:24, f'm = 9 MPa: P(c = 1000) = 0.85 x 0.6 x 9 x 190 x 800 - 30 600 - 204 000 = 463 080 N;
        # 8.10.5 by 11.10.5 Note 1: 0.096 x 3 x 190 000 + 200 000 = 54 720 + 200 000 = 254 720 N.
        result24 = calculate_wall(replace(wall, edition="S304:24", factored_axial=463.08))
        self.assertAlmostEqual(result24.sliding.uncracked_area, 190_000.0, delta=0.5)
        self.assertAlmostEqual(result24.sliding.bond_route, 254.720, places=3)
        self.assertEqual(trace(result24, "Auc").clause, "11.10.5 Note 1; 8.10.5; 3.2 (Auc)")

    def test_partially_grouted_wall_sums_the_segments_within_c(self):
        # Partially grouted 5000 mm, cells 200 mm wide at the bars (grouted 0-200 mm, f'm 7.5 MPa, t = 190;
        # ungrouted 200-1200 mm, face shells 2 x 36.2 = 72.4 mm, f'm 10 MPa, Table 4). At c = 700 mm the block
        # is 0.8 x 700 = 560 mm: 0.85 x 0.6 x 7.5 x 190 x 200 = 145 350 N plus 0.85 x 0.6 x 10 x 72.4 x 360
        # = 132 926.4 N; the four bars from 1300 mm yield (0.003 x 600 / 700 = 0.00257 > 0.002): 4 x 68 000
        # = 272 000 N. P = 278 276.4 - 272 000 = 6 276.4 N. Auc = 200 x 190 + 500 x 72.4 = 38 000 + 36 200
        # = 74 200 mm2.
        wall = WallInput(wall_type="Partially grouted reinforced masonry", sliding_plane="Between masonry courses",
                         factored_axial=6.2764, factored_moment=100.0, dead_load_compression=50.0,
                         pd_basis="test case Pd", face_shell_thickness=36.2, minimum_face_shell_thickness=36.2)
        self.assertAlmostEqual(calculate_wall(wall).sliding.uncracked_area, 74_200.0, delta=0.5)

    def test_reinforced_section_without_net_tension_is_uncracked(self):
        # G8 review: the reinforced route reaches Auc through 10.10.5 Note 1 (PDF p81) / 11.10.5 Note 1 (PDF
        # p98), the bars not taken into account; with the masonry tension neglected as in reinforced design
        # (S304-14 10.2.4, PDF p73; S304:24 11.2.4, PDF p87) the joint is uncracked while Mf <= (Pf/Ae) S.
        # Fully grouted 5000 x 5000 x 190, 5-15M, bars not developed, Pf = Pd = 200 kN: Ae = 950 000 mm2,
        # S = 190 x 5000^2 / 6 = 791.667e6 mm3, (Pf/Ae) S = 0.210526 x 791.667e6 = 166.67 kN-m.
        # Mf = 10 kN-m (Pf/Ae = 0.211 MPa compression, Mf/S = 0.013 MPa): Auc = Ae = 950 000 mm2.
        # S304-14 (f'm 7.5): 0.096 x sqrt(7.5) x 950 000 + 0.6 x 1.0 x 200 000 = 249 761 + 120 000 = 369 761 N.
        # S304:24 (f'm 9): 0.096 x 3 x 950 000 + 1.0 x 200 000 = 273 600 + 200 000 = 473 600 N.
        # Before (74fad5f to c7cd058): c at Mr(Pf) for any Mf, 152 634 / 128 540 mm2, Vr 160.13 / 237.02 kN.
        wall = WallInput(sliding_plane="Between masonry courses", factored_axial=200.0, factored_moment=10.0,
                         factored_shear=150.0, dead_load_compression=200.0, pd_basis="test case Pd",
                         vertical_bars_developed_at_base=False)
        title = "Entered Auc above the computed in-plane value"
        for edition, expected, cracked_area in (("S304-14", 369.761, 152_634.4), ("S304:24", 473.600, 128_540.3)):
            with self.subTest(edition=edition):
                result = calculate_wall(replace(wall, edition=edition))
                self.assertAlmostEqual(result.sliding.computed_uncracked_area, 950_000.0, delta=0.5)
                self.assertAlmostEqual(result.sliding.uncracked_area, 950_000.0, delta=0.5)
                self.assertAlmostEqual(result.sliding.resistance, expected, places=3)
                self.assertIn("no net tension", trace(result, "Auc").equation)
                self.assertIn("(Pf/Ae) S = 166.67 kN-m", trace(result, "Auc").equation)
                # The reviewer's Vf = 200 kN passes on the computed Auc (S304-14: was FAIL at 160.13 kN).
                self.assertEqual(status(calculate_wall(replace(wall, edition=edition, factored_shear=200.0)),
                                        "ip.sliding_shear"), "PASS")
                # An entry of 1.0 equals the computed value: used without confirmation, no review item.
                self.assertIsNone(level(calculate_wall(replace(wall, edition=edition, uncracked_area_fraction=1.0)),
                                        title))
                # At the limit (166 <= 166.67 kN-m) still Ae; above it (168 kN-m) cracked: c at Mr(Pf),
                # which depends on Pf only (see test_er11_full_area_entered_on_a_cracked_reinforced_wall).
                at_limit = calculate_wall(replace(wall, edition=edition, factored_moment=166.0))
                self.assertAlmostEqual(at_limit.sliding.computed_uncracked_area, 950_000.0, delta=0.5)
                cracked = calculate_wall(replace(wall, edition=edition, factored_moment=168.0))
                self.assertAlmostEqual(cracked.sliding.computed_uncracked_area, cracked_area, delta=0.5)
                self.assertIn("cracked: Mf = 168.00 kN-m > (Pf/Ae) S = 166.67 kN-m", trace(cracked, "Auc").equation)

    def test_entered_value_above_the_computed_one_needs_confirmation(self):
        # Computed (declared cracked, e = lw/3): 108 600 mm2. Entered 0.8 Ae = 173 760 mm2 is larger.
        title = "Entered Auc above the computed in-plane value"
        wall = self.between(factored_axial=50.0, factored_moment=50.0, unreinforced_precracked=True,
                            uncracked_area_fraction=0.8)
        larger = calculate_wall(wall)
        # Not confirmed (ND-M4): the computed value is used, 51.929 kN as above, and the review item blocks.
        self.assertAlmostEqual(larger.sliding.uncracked_area, 108_600.0, places=6)
        self.assertAlmostEqual(larger.sliding.resistance, 51.929, places=3)
        self.assertEqual(status(larger, "ip.uncracked_area_above_computed"), "BLOCKED")
        self.assertEqual(check(larger, title).kind, "review")
        self.assertIn("173760 mm2", check(larger, title).detail)
        self.assertIn("108600 mm2 = 0.500 Ae", check(larger, title).detail)
        self.assertIn("not confirmed", trace(larger, "Auc").equation)
        # Confirmed (ER-11 review item cleared): the entry is used,
        # 0.096 x sqrt(10) x 173 760 + 18 960 = 52 749.8 + 18 960 = 71 709.8 N.
        confirmed = calculate_wall(replace(wall, uncracked_area_confirmed=True))
        self.assertAlmostEqual(confirmed.sliding.uncracked_area, 173_760.0, places=6)
        self.assertAlmostEqual(confirmed.sliding.resistance, 71.710, places=3)
        self.assertEqual(status(confirmed, "ip.uncracked_area_above_computed"), "PASS")
        # At or below the computed value: used as entered, no item; 0.3 Ae = 65 160 mm2 -> 38.741 kN.
        smaller = calculate_wall(replace(wall, uncracked_area_fraction=0.3))
        self.assertAlmostEqual(smaller.sliding.uncracked_area, 65_160.0, places=6)
        self.assertAlmostEqual(smaller.sliding.resistance, 38.741, places=3)
        self.assertIsNone(level(smaller, title))
        self.assertIn("entered Auc/Ae = 0.300", trace(smaller, "Auc").equation)
        computed = calculate_wall(replace(wall, uncracked_area_fraction=None))
        self.assertIsNone(level(computed, title))
        self.assertIn("computed from the in-plane Pf and Mf only", trace(computed, "Auc").equation)

    def test_er11_full_area_entered_on_a_cracked_reinforced_wall(self):
        # ER-11: 5000 x 5000 x 190 fully grouted, 5-15M, S304-14, Pf 200, Mf 600, Pd 180, entered Auc/Ae = 1.0.
        # Section at Pf = 200 kN, bar at 1300 mm elastic: 581.4 c - 0.85 x 200 x 600 (1300 - c)/c - 204 000
        # = 200 000 -> 581.4 c^2 - 302 000 c - 132.6e6 = 0 -> c = 803.34 mm (bar stress 370.9 MPa < 400);
        # Auc = 803.34 x 190 = 152 634 mm2.
        # Friction route (10.10.5.1): 0.6 x (180 000 + 0.85 x 1000 x 400) = 312 000 N.
        # Bond route with the computed Auc: 0.096 x sqrt(7.5) x 152 634 + 0.6 x 180 000 = 40 128.5 + 108 000
        # = 148 128.5 N; with Ae = 950 000 mm2 (PR #1): 249 761.5 + 108 000 = 357 761.5 N.
        wall = WallInput(sliding_plane="Between masonry courses", factored_axial=200.0, factored_moment=600.0,
                         dead_load_compression=180.0, pd_basis="test case Pd", uncracked_area_fraction=1.0)
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.sliding.computed_uncracked_area, 152_634.4, delta=0.5)
        self.assertAlmostEqual(result.sliding.bond_route, 148.129, places=3)
        self.assertAlmostEqual(result.sliding.resistance, 312.0, places=6)  # was 357.76 kN
        self.assertEqual(status(result, "ip.uncracked_area_above_computed"), "BLOCKED")
        confirmed = calculate_wall(replace(wall, uncracked_area_confirmed=True))
        self.assertAlmostEqual(confirmed.sliding.resistance, 357.761, places=3)

    def test_ndm4_over_declared_entry_no_longer_passes_a_failing_wall(self):
        # ND-M4: 5000 x 5000 x 190 fully grouted, 15 MPa, 5-15M not developed at the plane, mu 1.0, Pf 100,
        # Pd 90, Mf 700, Vf 250. Section at Pf = 100 kN with the four bars from 1300 mm yielding:
        # 581.4 c - 4 x 68 000 = 100 000 -> c = 639.83 mm (bar at 1300: 0.003 x 660.2 / 639.8 = 0.0031 > 0.002);
        # Auc = 639.83 x 190 = 121 568.6 mm2.
        # Vr = 0.096 x sqrt(7.5) x 121 568.6 + 0.6 x 90 000 = 31 961.2 + 54 000 = 85 961.2 N < 250 kN.
        # PR #1 with Auc/Ae = 1.0: 249 761.5 + 54 000 = 303 761.5 N, PASS.
        wall = WallInput(sliding_plane="Between masonry courses", factored_axial=100.0, factored_moment=700.0,
                         factored_shear=250.0, dead_load_compression=90.0, pd_basis="test case Pd",
                         vertical_bars_developed_at_base=False, uncracked_area_fraction=1.0)
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.sliding.uncracked_area, 121_568.6, delta=0.5)
        self.assertAlmostEqual(result.sliding.resistance, 85.961, places=3)
        self.assertEqual(status(result, "ip.sliding_shear"), "FAIL")  # G10 (UI M-7): not met = FAIL
        self.assertEqual(status(result, "ip.uncracked_area_above_computed"), "BLOCKED")
        # The designer's confirmed analysis restores the entry: 303.76 kN, PASS.
        confirmed = calculate_wall(replace(wall, uncracked_area_confirmed=True))
        self.assertAlmostEqual(confirmed.sliding.resistance, 303.761, places=3)
        self.assertEqual(status(confirmed, "ip.sliding_shear"), "PASS")
        # 0.1 Ae = 95 000 mm2 <= 121 568.6: used, 0.096 x sqrt(7.5) x 95 000 + 54 000 = 78 976.1 N.
        reduced = calculate_wall(replace(wall, uncracked_area_fraction=0.1))
        self.assertAlmostEqual(reduced.sliding.resistance, 78.976, places=3)

    def test_support_joint_ignores_auc(self):
        result = calculate_wall(hollow_3000(uncracked_area_fraction=0.8))
        self.assertIsNone(result.sliding.bond_route)
        self.assertIsNone(result.sliding.computed_uncracked_area)
        self.assertEqual(result.sliding.uncracked_area, 0.0)
        self.assertEqual(trace(result, "Auc").value, "-")
        self.assertIsNone(level(result, "Entered Auc above the computed in-plane value"))

    def test_net_tension_and_flashing_give_zero_and_ignore_an_entry(self):
        # Net axial tension on the joint: Auc = 0 (computed and used), an entry is not compared.
        uplift = calculate_wall(WallInput(sliding_plane="Between masonry courses", factored_axial=-10.0,
                                          dead_load_compression=-10.0, pd_basis="test case Pd",
                                          uncracked_area_fraction=1.0))
        self.assertEqual(uplift.sliding.uncracked_area, 0.0)
        self.assertEqual(uplift.sliding.computed_uncracked_area, 0.0)
        self.assertIsNone(level(uplift, "Entered Auc above the computed in-plane value"))
        # Flashing at the joint (A4, engineering judgment): no shear bond across it, computed Auc 0 as well.
        flashed = calculate_wall(self.between(factored_axial=50.0, factored_moment=50.0, flashing_at_section=True,
                                              flashing_friction=0.5, uncracked_area_fraction=0.8))
        self.assertEqual(flashed.sliding.uncracked_area, 0.0)
        self.assertEqual(flashed.sliding.computed_uncracked_area, 0.0)
        self.assertIsNone(level(flashed, "Entered Auc above the computed in-plane value"))

    def test_entered_fraction_is_validated(self):
        for value in (-0.1, 1.2, True, float("nan"), "0.5"):
            with self.subTest(value=value):
                with self.assertRaises(CalculationError):
                    calculate_wall(self.between(uncracked_area_fraction=value))

    def test_computed_auc_says_in_plane_only_and_flags_out_of_plane_load(self):
        # R3 / OP3. Wall from the audit review: hollow 3000 x 3000 x 190, Mf 20, between courses,
        # Pd = 0.9 (50 + 19.727) = 62.755 kN (self-weight 3 x 3 x 0.19 x 0.56 x 2100 x 9.81 = 19.727 kN).
        # Pf = 62.755 kN, the 0.9D case of that Pd (G11: the review's Pf 60 kN was below its own 0.9D and
        # would cap Pd at 60 kN in the checks).
        # 7.2.4: (0.24 + 62 755 / 217 200) x 108.6e6 = 26.064 + 31.378 = 57.44 kN-m >= 20: uncracked,
        # Auc = Ae = 217 200 mm2.
        # S304-14: friction route 0.6 x 62.755 = 37.653 kN; Vr = 65.937 + 37.653 = 103.590 kN.
        # S304:24: friction route 62.755 kN; Vr = 0.096 x sqrt(12) x 217 200 + 62 755 = 72 230.7 + 62 755
        # = 134.986 kN. Vf = 70 kN lies between the two routes in both editions, so the bond term is needed.
        title = "Uncracked shear-bond area Auc and out-of-plane loads"
        wall = hollow_3000(sliding_plane="Between masonry courses", factored_axial=62.755, factored_moment=20.0,
                           factored_shear=70.0, dead_load_compression=62.755)
        for edition, vr in (("S304-14", 103.590), ("S304:24", 134.986)):
            with self.subTest(edition=edition):
                plain = calculate_wall(replace(wall, edition=edition))
                self.assertAlmostEqual(plain.sliding.uncracked_area, 217_200.0, places=6)
                self.assertAlmostEqual(plain.sliding.resistance, vr, places=3)
                self.assertIn("in-plane Pf and Mf only", trace(plain, "Auc").equation)
                self.assertIn("in-plane Pf and Mf only", check(plain, "Sliding shear").detail)
                # No linked out-of-plane record, or one with zero utilization: the sentence only (OP3).
                self.assertIsNone(level(plain, title))
                self.assertIsNone(level(calculate_wall(replace(plain.wall, oop_check_provided=True,
                                                               oop_utilization=0.0)), title))
                # A linked record with out-of-plane load: same number, INCOMPLETE until this case's Auc is entered.
                loaded = calculate_wall(replace(plain.wall, oop_check_provided=True, oop_utilization=0.30))
                self.assertAlmostEqual(loaded.sliding.resistance, vr, places=3)
                self.assertEqual(status(loaded, "ip.sliding_auc_out_of_plane"), "INCOMPLETE")
                self.assertIn("utilization of 0.30", check(loaded, title).detail)
                self.assertEqual(check(loaded, title).clause,
                                 "7.10.5.1" if edition == "S304-14" else "8.10.5; 3.2 (Auc)")
        # The designer enters the reduced Auc (0.5 Ae = 108 600 mm2): used, no item, no sentence;
        # S304-14 Vr = 32.969 + 37.653 = 70.622 kN >= 70.
        reduced = calculate_wall(replace(wall, oop_check_provided=True, oop_utilization=0.30,
                                         uncracked_area_fraction=0.5))
        self.assertAlmostEqual(reduced.sliding.resistance, 70.622, places=3)
        self.assertEqual(status(reduced, "ip.sliding_shear"), "PASS")
        self.assertIsNone(level(reduced, title))
        self.assertNotIn("in-plane Pf and Mf only", check(reduced, "Sliding shear").detail)
        # Vf = 30 kN <= friction route 37.653 kN: the bond term is not needed, no item (sentence stays).
        light = calculate_wall(replace(wall, factored_shear=30.0, oop_check_provided=True, oop_utilization=0.30))
        self.assertIsNone(level(light, title))
        self.assertIn("in-plane Pf and Mf only", check(light, "Sliding shear").detail)
        # Vf = 110 kN > 103.590 kN: the check fails on its own; no out-of-plane item is added.
        heavy = calculate_wall(replace(wall, factored_shear=110.0, oop_check_provided=True, oop_utilization=0.30))
        self.assertEqual(status(heavy, "ip.sliding_shear"), "FAIL")  # G10 (UI M-7): not met = FAIL
        self.assertIsNone(level(heavy, title))
        # At the support joint Auc is not used: nothing to flag.
        base = calculate_wall(replace(wall, sliding_plane="Base/support joint", oop_check_provided=True,
                                      oop_utilization=0.30))
        self.assertIsNone(level(base, title))
        self.assertNotIn("in-plane Pf and Mf only", check(base, "Sliding shear").detail)

    def test_no_out_of_plane_item_when_the_friction_route_governs(self):
        # Reinforced default wall between courses (S304-14), Pd 227.682 kN, Pf 200 kN, 5-15M developed.
        # G11 (L-2, ND-2): Pd in the checks = min(227.682, 200) = 200 kN.
        # Friction route 0.6 x (200 000 + 0.85 x 1000 x 400) = 324 000 N (10.10.5.1; PR #1 340 609.2 N).
        # Computed Auc at Pf = 200 kN: c = 803.34 mm (as in the ER-11 test), Auc = 152 634 mm2; bond route
        # 0.096 x sqrt(7.5) x 152 634 + 0.6 x 200 000 = 40 128.6 + 120 000 = 160 128.6 N, the smaller route
        # (PR #1 176 737.7 N).
        wall = WallInput(sliding_plane="Between masonry courses", dead_load_compression=227.682,
                         pd_basis="test case Pd", oop_check_provided=True, oop_utilization=0.30)
        result = calculate_wall(wall)
        self.assertAlmostEqual(result.sliding.bond_route, 160.129, places=3)
        self.assertAlmostEqual(result.sliding.resistance, 324.000, places=3)
        self.assertIsNone(level(result, "Uncracked shear-bond area Auc and out-of-plane loads"))
        self.assertNotIn("in-plane Pf and Mf only", check(result, "Sliding shear").detail)
        # The trace still says what the computed value covers.
        self.assertIn("in-plane Pf and Mf only", trace(result, "Auc").equation)


class UnreinforcedNetAxialTension(unittest.TestCase):
    """Final review: S304-14 5.2.3 (PDF p47) and S304:24 6.2.3 (PDF p54): "The axial tensile strength shall be
    taken as zero for unreinforced masonry in direct (axial) tension normal to the bed joint." A net-tension
    case on an unreinforced wall (an NBC 0.9D + 1.4W uplift row) is a valid input whose demand exceeds a zero
    resistance: FAIL, not INVALID (INVALID is for input errors). Before, the engine refused it (PR #1)."""

    def test_engine_reports_a_failed_axial_tension_check(self):
        # urm(): 5000 x 3000 x 190 hollow, face shells 36.2 mm. Pf = -5 kN, Mf = 20 kN-m, Vf = 5 kN, case Pd -5 kN.
        # Tr,max = phi_s As fy with As = 0 (no bars) = 0 kN, so |Pf| = 5 kN > 0: FAIL, utilization inf.
        for edition, clause in (("S304-14", "5.2.3"), ("S304:24", "6.2.3")):
            with self.subTest(edition=edition):
                result = calculate_wall(urm(edition=edition, factored_axial=-5.0, factored_moment=20.0,
                                            factored_shear=5.0, dead_load_compression=-5.0))
                tension = next(c for c in result.checks if c.check_id == "ip.maximum_axial_tension_resistance")
                self.assertEqual(status(result, "ip.maximum_axial_tension_resistance"), "FAIL")
                self.assertAlmostEqual(tension.demand, 5.0, places=9)
                self.assertEqual(tension.limit, 0.0)
                self.assertIn(clause, tension.clause)
                self.assertIn(f"no axial tensile strength ({clause})", tension.detail)
                # No moment resistance at a net tension: the P-M check fails and says why.
                self.assertIsNone(result.moment_resistance)
                self.assertEqual(status(result, "ip.axial_load_plus_in_plane_moment"), "FAIL")
                self.assertIn(f"axial tensile strength is zero ({clause})",
                              check(result, "Axial load plus in-plane moment").detail)

    def test_batch_case_fails_and_is_ranked(self):
        import load_combinations as lc
        wall = urm(factored_axial=0.0, factored_moment=0.0, factored_shear=0.0)
        # UP: Pd = 0.9 x D_cnt 20 + min(0, N_lat -23) = 18 - 23 = -5 kN (case_pd); Pf = -5 kN.
        cases = [lc.LoadCase("UP", "0.9D + 1.4W uplift", lc.Action(p=-5.0, m=20.0, v=5.0), lateral_axial=-23.0,
                             dead_load_for_pd=20.0),
                 lc.LoadCase("DN", "1.25D", lc.Action(p=25.0, m=20.0, v=5.0), lateral_axial=0.0,
                             dead_load_for_pd=20.0)]
        batch = lc.check_load_cases(wall, cases)
        uplift = [r for r in batch.results if r.case.case_id == "UP"]
        self.assertEqual(len(uplift), 2)
        for result in uplift:
            with self.subTest(edition=result.edition):
                self.assertEqual(result.resistance_status, "FAIL")
                self.assertEqual(result.issues, ())
                tension = next(c for c in result.resistance_checks if c.check == "Axial tension")
                # Tr,max = 0 (5.2.3 / 6.2.3): demand 5 kN, resistance 0 kN, FAIL.
                self.assertEqual((tension.status, tension.demand, tension.resistance), ("FAIL", 5.0, 0.0))
                self.assertEqual(next(c for c in result.resistance_checks if c.check == "P-M").status, "FAIL")
        for edition in ("S304-14", "S304:24"):
            with self.subTest(governing=edition):
                row = next(g for g in batch.governing if g.edition == edition and g.check == "Axial tension")
                self.assertEqual(row.case_ids, ("UP",))
                self.assertEqual(row.utilization, math.inf)


if __name__ == "__main__":
    unittest.main()
