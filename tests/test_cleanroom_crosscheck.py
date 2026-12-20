"""Engine against the clean-room calculator (verification/compare_cleanroom.py).

The clean room (verification/cleanroom.py) was written from CSA S304-14 and S304:24 without seeing the
engine. On a grid of about 3,100 walls (both editions; unreinforced, fully and partially grouted) every
compared resistance must agree within 0.5 %, except where a documented exception X1-X8 (clause and
PDF page in compare_cleanroom.py) says which reading the engine follows; the engine must then match the
clean room recomputed under that reading.

Ported from the audit branch (port group G13). X5 and X2 are restated for PR #1's rules (steel beyond the
10.15.1.4 / 11.15.1.4 spacing is never credited; Pd = min(Pd, Pf), compressive part only), X7 (S304:24
11.10.2.6.3 e) on the cracked section, map item B4) and X8 (squat reduced-arm moment below zero reported
as no Mr, register I-10) are new.

verification/mutation_test.py runs this file as its own stage, after the unit, verify and UI stages, for
the mutants those stages miss. IPW_SKIP_CROSSCHECK=1 skips it in a plain `unittest discover` run.
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERIFICATION = os.path.join(ROOT, "verification")
if VERIFICATION not in sys.path:
    sys.path.insert(0, VERIFICATION)

import compare_cleanroom  # noqa: E402


@unittest.skipIf(os.environ.get("IPW_SKIP_CROSSCHECK") == "1", "fast mutation pass (IPW_SKIP_CROSSCHECK=1)")
class CleanRoomCrossCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tally = compare_cleanroom.run()

    def test_no_unexplained_difference(self) -> None:
        self.assertEqual(self.tally.failures[:20], [], f"{len(self.tally.failures)} unexplained differences")

    def test_grid_covers_a_few_thousand_walls(self) -> None:
        # 3128 engine runs and 28 904 compared values at the port (no engine error on any wall).
        self.assertGreaterEqual(self.tally.cases, 3128)
        self.assertGreaterEqual(self.tally.comparisons, 28000)

    def test_every_documented_exception_is_exercised(self) -> None:
        for key in compare_cleanroom.EXCEPTION_IDS:
            with self.subTest(exception=key):
                self.assertGreater(self.tally.applied[key], 0)

    def test_exceptions_are_real_differences(self) -> None:
        # Each of these readings changes some value by more than 0.5 % against the clean room as
        # written; otherwise the exception would be dead text. X6 (beta1 per part) is within 0.5 %
        # on this grid (0.56 % at most on the audit grid) and is only required to be exercised.
        for key in ("X1", "X2", "X3", "X4", "X5", "X7", "X8"):
            with self.subTest(exception=key):
                self.assertGreater(self.tally.changed[key], 0)


class CleanRoomOptionTests(unittest.TestCase):
    """The clean room's port option for 11.10.2.6.3 e) (cleanroom.py change 6), worked by hand."""

    def test_cracked_section_doubling_option(self) -> None:
        import cleanroom

        # S304:24 fully grouted 3000 x 6000 x 190, Type S, 20 MPa units (f'm 12.0, Table 4 p149), 8-15M at
        # x = 100 + 400 i mm, general method (11.10.2.6, p96-97), no horizontal steel, Vf 100 kN, Pf -200 kN.
        # Cracked section (change 6): sum x = 12 000, sum x^2 = 24 720 000,
        #   e_t = (24 720 000 - 1500 x 12 000) / 12 000 = 560.0 mm, |Pf| e_t = 200 x 0.560 = 112.0 kN-m.
        # Gross section (change 2): Pf/Ae + Mf/S < 0 with Ae = 570 000 mm2, S = 190 x 3000^2 / 6 = 285e6 mm3:
        #   -0.35088 + Mf / 285 < 0 for Mf < 100.0 kN-m.
        # eps_x (11.10.2.6.3 a), b), d)): Mf -> max(Mf, Vf dv) = 100 x 2.4 = 240 kN-m, As = 4 x 200 = 800 mm2,
        #   (240e6 / 2400 + 100e3 + 0.5 x 200e3) / (2 x 200 000 x 800) = 0.0009375; doubled 0.001875.
        # ze = 1.4 zs, zs = 400 mm (bar spacing; 200 >= 0.002 x 190 x 400 = 152 mm2) = 560 mm.
        # beta = 0.40 / (1 + 1500 eps_x) x 1300 / (1000 + 560):
        #   not doubled 0.166234 x 0.833333 = 0.138528, Vr = 0.6 x 0.138528 x sqrt(12) x 190 x 2400 = 131.294 kN;
        #   doubled 0.104918 x 0.833333 = 0.087432, Vr = 82.866 kN (Vr,max 0.25 x 0.6 x 12 x 190 x 2400 = 820.8 kN).
        kw = dict(edition="S304-24", L=3000.0, H=6000.0, t=190.0, unit=20.0, mortar="S", grout="full", Pd=0.0,
                  Pf=-200.0, Vf=100.0, Av=0.0, s=0.0, fyh=400.0, bar_area=200.0, n_bars=8, end_dist=100.0,
                  fy=400.0, method="general")
        for mf, gross_vr, cracked_vr in ((50.0, 82.866, 82.866), (105.0, 131.294, 82.866), (120.0, 131.294, 131.294)):
            with self.subTest(Mf=mf):
                self.assertAlmostEqual(cleanroom.shear_vr(Mf=mf, **kw)["Vr"], gross_vr, places=3)
                self.assertAlmostEqual(cleanroom.shear_vr(Mf=mf, doubling="cracked", **kw)["Vr"], cracked_vr, places=3)
        with self.assertRaises(ValueError):
            cleanroom.shear_vr(Mf=50.0, doubling="other", **kw)

if __name__ == "__main__":
    unittest.main()
