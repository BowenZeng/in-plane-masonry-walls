"""Squat-wall flexure (hw/lw < 1): PR #1 findings ND-1 and ND-4, port group G2.

S304-14 10.2.8 (PDF p74): squat walls are deep sections with a reduced moment arm; d may be taken
as 0.67 lw but not greater than 0.7 hw.
S304:24 11.2.8 (PDF p88): dew is the lesser of 0.67 lw, 0.7 hw, or the distance from the extreme
compression fibre to the centroid of the tensile reinforcement; symbol dew (3.2, PDF p35): measured
"to the centroid of the reinforcing steel in tension".
Textbook Chapter 7, Example 7.1(d): every bar in tension acts at d (the engine reading, register I-10).

ND-1: the S304:24 third limit is the area centroid of the bars in tension, sum(As x) / sum(As); PR #1
used the force-weighted resultant sum(x T) / sum(T) (F-068), which can only raise Mr.
ND-4: neither clause limits the compression block, so a = beta1 c >= d leaves Mr defined (PR #1
returned no Mr and an UNSUPPORTED P-M check).

Constants: phi_m = 0.6, phi_s = 0.85, Es = 200 000 MPa, eps_mu = 0.003, fy = 400 MPa, beta1 = 0.8
(f'm <= 20 MPa: S304-14 10.2.6, S304:24 11.2.6.1). Bars in compression are untied and not counted
(S304-14 10.2.7, PDF p73; S304:24 11.2.7, PDF p88). Table 4: S304-14 PDF p131, S304:24 PDF p149.
The neutral axis c comes from the force equilibrium written out in each test (a quadratic in c);
Mr is taken about the section centroid lw/2. No engine helper is used for an expected value.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from audit_fixture import WallInput, calculate_wall, check, status, trace  # noqa: E402

PM = "Axial load plus in-plane moment"


def s304_24_two_25m_bars(**changes):
    """S304:24 fully grouted 6000 x 4800 x 190 mm, 15 MPa Type S (f'm grouted 9.0), 2-25M at 100 and
    5900 mm, Pf = -150 kN (net tension). hw/lw = 0.8 < 1: squat."""
    values = dict(edition="S304:24", length=6000.0, height=4800.0, bar_size="25M", bar_count=2,
                  factored_axial=-150.0, factored_moment=100.0, factored_shear=50.0, dead_load_compression=0.0)
    values.update(changes)
    return WallInput(**values)


class S304_24TensionSteelCentroidTests(unittest.TestCase):
    """ND-1: S304:24 11.2.8 dew at the area centroid of the bars in tension."""

    def test_two_bar_wall_in_net_tension(self):
        # Block force per mm of c: 0.85 x 0.6 x 9.0 x 190 x 0.8 = 697.68 N/mm.
        # Bar at 5900 mm yields: 0.85 x 500 x 400 = 170 000 N. Bar at 100 mm in tension, elastic (c < 100):
        #   0.85 x 500 x 200 000 x 0.003 (100 - c) / c = 255 000 (100 - c) / c.
        # Equilibrium: 697.68 c - 255 000 (100 - c) / c - 170 000 = -150 000
        #   -> 697.68 c^2 + 235 000 c - 25 500 000 = 0
        #   -> c = (-235 000 + sqrt(55 225 000 000 + 71 163 360 000)) / 1395.36
        #        = (-235 000 + 355 511.41) / 1395.36 = 86.366 mm; a = 0.8 c = 69.093 mm.
        # C = 697.68 x 86.366 = 60 255.7 N; T1 = 255 000 x 13.634 / 86.366 = 40 255.7 N; T = 210 255.7 N.
        # 11.2.8: dew = least of 0.67 x 6000 = 4020, 0.7 x 4800 = 3360 and the centroid of the bars in
        #   tension (500 x 100 + 500 x 5900) / (500 + 500) = 3000 mm -> dew = 3000 mm.
        # Mr = C (3000 - a/2) + T (dew - 3000) = 60 255.7 x 2965.454 + 0 = 178.685 kN-m.
        # (Plane-section moment 554.944 kN-m. PR #1's force-weighted resultant
        #  (100 x 40 255.7 + 5900 x 170 000) / 210 255.7 = 4789.5 mm gave dew = 3360 mm and
        #  178.685 + 210 255.7 x 0.360 = 254.378 kN-m.)
        result = calculate_wall(s304_24_two_25m_bars())
        self.assertEqual(result.moment_resistance_reason, "ok")
        self.assertAlmostEqual(result.moment_resistance, 178.685, places=3)
        self.assertEqual(trace(result, "d (squat)").value, "3000.0")
        self.assertIn("centroid of the bars in tension", check(result, PM).detail)
        self.assertEqual(status(result, "ip.axial_load_plus_in_plane_moment"), "PASS")

    def test_verdict_follows_the_clause_value(self):
        # Same wall, Mf = 200 kN-m: Mr = 178.685 kN-m < 200 -> the P-M check is not met (level blocked;
        # status FAIL since G10, UI M-7, as in the case row).
        # PR #1's 254.378 kN-m passed it.
        result = calculate_wall(s304_24_two_25m_bars(factored_moment=200.0))
        self.assertAlmostEqual(result.moment_resistance, 178.685, places=3)
        self.assertEqual(check(result, PM).level, "blocked")
        self.assertEqual(status(result, "ip.axial_load_plus_in_plane_moment"), "FAIL")

    def test_two_bar_wall_under_axial_compression(self):
        # S304:24 fully grouted 5000 x 4800 x 190 mm, 30 MPa Type S units: Table 4 "30 or more" row,
        # grouted f'm = 16.0 MPa (beta1 0.8). 2-20M at 200 and 4800 mm, Pf = +129.4 kN.
        # Block force per mm of c: 0.85 x 0.6 x 16.0 x 190 x 0.8 = 1240.32 N/mm.
        # Bar at 4800 mm yields: 0.85 x 300 x 400 = 102 000 N. Bar at 200 mm elastic:
        #   0.85 x 300 x 200 000 x 0.003 (200 - c) / c = 153 000 (200 - c) / c.
        # Equilibrium: 1240.32 c - 153 000 (200 - c) / c - 102 000 = 129 400
        #   -> 1240.32 c^2 - 78 400 c - 30 600 000 = 0
        #   -> c = (78 400 + sqrt(6 146 560 000 + 151 815 168 000)) / 2480.64 = (78 400 + 397 443.99) / 2480.64
        #        = 191.823 mm; a = 153.459 mm; bar at 200 mm: strain 0.003 x 8.177 / 191.823 = 0.000128
        #        < fy/Es = 0.002 (elastic, as assumed).
        # C = 1240.32 x 191.823 = 237 922.0 N; T1 = 153 000 x 8.177 / 191.823 = 6 522.0 N; T = 108 522.0 N.
        # 11.2.8: dew = least of 0.67 x 5000 = 3350, 0.7 x 4800 = 3360, (200 + 4800) / 2 = 2500 -> 2500 mm
        #   = lw/2, so Mr = C (2500 - a/2) = 237 922.0 x 2423.271 = 576.549 kN-m.
        # (PR #1: force-weighted (200 x 6 522.0 + 4800 x 102 000) / 108 522.0 = 4523.6 mm -> dew 3350 mm;
        #  576.549 + 108 522.0 x 0.850 = 668.793 kN-m.)
        result = calculate_wall(WallInput(
            edition="S304:24", length=5000.0, height=4800.0, nominal_unit_strength=30.0, bar_size="20M",
            bar_count=2, end_bar_distance=200.0, factored_axial=129.4, factored_moment=100.0,
            factored_shear=50.0, dead_load_compression=129.4))
        self.assertAlmostEqual(result.section.fm_grouted, 16.0, places=12)
        self.assertAlmostEqual(result.moment_resistance, 576.549, places=3)
        self.assertEqual(trace(result, "d (squat)").value, "2500.0")

    def test_s304_14_has_no_centroid_limit(self):
        # S304-14 10.2.8 (PDF p74) has only 0.67 lw and 0.7 hw. Same wall as the first test in S304-14:
        # 15 MPa Type S grouted f'm = 7.5 MPa; block force per mm of c 0.85 x 0.6 x 7.5 x 190 x 0.8 = 581.4.
        # Equilibrium: 581.4 c^2 + 235 000 c - 25 500 000 = 0
        #   -> c = (-235 000 + sqrt(55 225 000 000 + 59 302 800 000)) / 1162.8 = (-235 000 + 338 419.56) / 1162.8
        #        = 88.940 mm; a = 71.152 mm.
        # C = 581.4 x 88.940 = 51 709.8 N; T1 = 255 000 x 11.060 / 88.940 = 31 709.8 N; T = 201 709.8 N.
        # d = min(0.67 x 6000 = 4020, 0.7 x 4800 = 3360) = 3360 mm (the bar centroid, 3000 mm, is not a limit).
        # Mr = 51 709.8 x (3000 - 35.576) + 201 709.8 x (3360 - 3000) = 153.290 + 72.616 = 225.905 kN-m.
        result = calculate_wall(s304_24_two_25m_bars(edition="S304-14", flexural_reinforcement_distributed=False))
        self.assertAlmostEqual(result.moment_resistance, 225.905, places=3)
        self.assertEqual(trace(result, "d (squat)").value, "3360.0")


class CompressionBlockBeyondDepthTests(unittest.TestCase):
    """ND-4: a = beta1 c >= d is not a limit of 10.2.8 / 11.2.8; Mr stays defined."""

    def test_textbook_example_7_1_d_wall_at_seventy_percent_of_pr_max(self):
        # Example 7.1(d) wall: S304-14 fully grouted 5000 x 3000 x 190 mm, 15 MPa Type S (f'm 7.5 MPa),
        # 5-15M at 100, 1300, 2500, 3700, 4900 mm.
        # 10.4.1 (p74): Pr,max = 0.80 x 0.85 x 0.6 x 7.5 x 190 x 5000 = 2 907 000 N; Pf = 0.7 x 2907.0 = 2034.9 kN.
        # Block force per mm of c: 0.85 x 0.6 x 7.5 x 190 x 0.8 = 581.4 N/mm. Bars at 3700 and 4900 mm in
        # tension, elastic: 0.85 x 200 x 200 000 x 0.003 (x - c) / c = 102 000 (x - c) / c each.
        # Equilibrium: 581.4 c - 102 000 [(3700 - c) + (4900 - c)] / c = 2 034 900
        #   -> 581.4 c^2 - 1 830 900 c - 877 200 000 = 0
        #   -> c = (1 830 900 + sqrt(3 352 194 810 000 + 2 040 016 320 000)) / 1162.8
        #        = (1 830 900 + 2 322 113.50) / 1162.8 = 3571.563 mm; a = 2857.250 mm;
        #   bar at 4900 mm: strain 0.003 x 1328.437 / 3571.563 = 0.001116 < 0.002 (elastic, as assumed).
        # C = 581.4 x 3571.563 = 2 076 506.8 N; T = 3 668.0 + 37 938.7 = 41 606.8 N.
        # 10.2.8: d = min(0.67 x 5000 = 3350, 0.7 x 3000 = 2100) = 2100 mm < a = 2857.3 mm; the clause sets
        #   no limit on a.
        # Mr = C (2500 - a/2) + T (2100 - 2500) = 2 076 506.8 x 1071.375 - 41 606.8 x 400
        #    = 2224.717 - 16.643 = 2208.074 kN-m (plane-section moment 2320.172 kN-m; PR #1: no Mr).
        result = calculate_wall(WallInput(
            edition="S304-14", length=5000.0, height=3000.0, bar_count=5, factored_axial=0.7 * 2907.0,
            factored_moment=500.0, factored_shear=50.0))
        self.assertAlmostEqual(result.axial_cap, 2907.0, places=6)
        self.assertEqual(result.moment_resistance_reason, "ok")
        self.assertAlmostEqual(result.moment_resistance, 2208.074, places=3)
        pm = check(result, PM)
        self.assertEqual(pm.level, "pass")
        self.assertEqual(pm.unresolved, "")
        self.assertIn("a = beta1 c = 2857.3 mm >= d = 2100 mm", pm.detail)

    def test_partially_grouted_wall_under_ordinary_axial_load(self):
        # S304-14 partially grouted 8000 x 3000 x 190 mm, 15 MPa Type S: Table 4 ungrouted f'm = 10.0,
        # grouted 7.5 MPa; face shells 36.2 mm (hollow width 72.4 mm); 7-15M at 100 + 1300 i mm in 200 mm
        # grouted cells; Discrete model (Table 4 Note 3: parts treated separately). Pf = 800 kN
        # (Pf / Pr,max = 0.29).
        # Block force per mm: grouted 0.85 x 0.6 x 7.5 x 190 = 726.75 N/mm; hollow 0.85 x 0.6 x 10.0 x 72.4
        # = 369.24 N/mm. With a in the hollow strip 1500-2600 mm, the bar at 4000 mm elastic and the bars
        # at 5300, 6600, 7900 mm yielded (68 000 N each):
        #   C = 726.75 x 200 + 369.24 x 1100 + 726.75 x 200 + 369.24 (0.8 c - 1500)
        #     = 696 864 + 295.392 c - 553 860.
        # Equilibrium: 696 864 + 295.392 c - 553 860 - 102 000 (4000 - c) / c - 204 000 = 800 000
        #   -> 295.392 c^2 - 758 996 c - 408 000 000 = 0
        #   -> c = (758 996 + sqrt(576 074 928 016 + 482 079 744 000)) / 590.784 = (758 996 + 1 028 666.45) / 590.784
        #        = 3025.915 mm; a = 2420.732 mm (inside 1500-2600, as assumed); bar at 4000 mm: strain
        #   0.003 x 974.085 / 3025.915 = 0.000966 (elastic, 32 835.2 N); bar at 5300 mm: 0.002255 > 0.002.
        # Moments about the centroid (4000 mm) of the block pieces:
        #   145 350 x 3900 + 406 164 x 3250 + 145 350 x 2600 + 339 971.2 x 2039.634
        #   = 566.865 + 1320.033 + 377.910 + 693.417 = 2958.225 kN-m.
        # 10.2.8: d = min(0.67 x 8000 = 5360, 0.7 x 3000 = 2100) = 2100 mm < a = 2420.7 mm.
        # T = 32 835.2 + 3 x 68 000 = 236 835.2 N at d: 236 835.2 x (2100 - 4000) = -449.987 kN-m.
        # Mr = 2958.225 - 449.987 = 2508.238 kN-m (plane-section moment 3488.625 kN-m; PR #1: no Mr).
        result = calculate_wall(WallInput(
            edition="S304-14", wall_type="Partially grouted reinforced masonry", partial_grout_method="Discrete",
            length=8000.0, height=3000.0, bar_count=7, factored_axial=800.0, factored_moment=500.0,
            factored_shear=50.0))
        self.assertEqual(result.moment_resistance_reason, "ok")
        self.assertAlmostEqual(result.moment_resistance, 2508.238, places=3)
        pm = check(result, PM)
        self.assertEqual(pm.level, "pass")
        self.assertIn("a = beta1 c = 2420.7 mm >= d = 2100 mm", pm.detail)
        self.assertEqual(trace(result, "d (squat)").value, "2100.0")


if __name__ == "__main__":
    unittest.main()
