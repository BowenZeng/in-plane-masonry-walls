"""Materials and unreinforced walls from the 2026-12-03 audit, ported onto PR #1.

G1 ports the S304:24 8.10.2.3 errata class (audit E1/E3 and C4). Later groups add
the other audit classes of this file (semi-solid units, flashing, dowels, Auc,
units above 30 MPa, horizontal steel) with their items.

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

from in_plane_engine import UNIT_FACE_SHELL_REFERENCE, calculate_wall  # noqa: E402
from in_plane_engine import WallInput as _EngineWallInput  # noqa: E402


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


if __name__ == "__main__":
    unittest.main()
