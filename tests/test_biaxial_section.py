"""Biaxial section resistance (plan WP-E2a/E2c; registers I-38, I-39, I-40; G12 BX-1..BX-6, BXV-2, BXV-3, T-3)."""
from __future__ import annotations

from dataclasses import replace
import math
from pathlib import Path
import unittest
from unittest import mock

import acceptance_records
import biaxial_section as bx
import in_plane_engine as ip


def wall(edition="S304:24", **values):
    """The 3000 x 3000 x 190 fully grouted F-077 wall: 8-15M at 400 (e = 100), 15 MPa units, Type S."""
    defaults = dict(edition=edition, length=3000.0, height=3000.0, thickness=190.0, bar_size="15M", bar_count=8,
                    end_bar_distance=100.0, least_clear_cell_dimension=100.0, face_shell_thickness=36.2,
                    minimum_face_shell_thickness=30.0, available_vertical_development=5000.0)
    return ip.WallInput(**(defaults | values))


# Ties 3.65 mm at 150 mm <= min(16 x 16 = 256, 48 x 3.65 = 175.2, t = 190) = 175.2 mm, arrangement confirmed
# (S304-14 12.2.1 / S304:24 13.2.1): the compression steel is credited (10.2.7 / 11.2.7).
TIES = dict(compression_reinforcement_tied=True, tie_arrangement_confirmed=True, tie_diameter=3.65, tie_spacing=150.0)


class UniaxialIdentityTests(unittest.TestCase):
    def test_in_plane_limit_equals_the_engine(self):
        for edition, expected, c in (("S304:24", 782.9985, 700.9), ("S304-14", 748.316, 803.6)):
            base = wall(edition)
            section = bx.build_section(base)
            engine = ip.calculate_wall(replace(base, factored_axial=120.0, factored_moment=640.0,
                                               factored_shear=10.0)).moment_resistance
            limit = bx.uniaxial_limit(section, 120.0, "ip")
            self.assertAlmostEqual(limit / engine, 1.0, delta=1e-9)
            self.assertAlmostEqual(limit, expected, delta=5e-4)
            self.assertAlmostEqual(bx.neutral_axis_at_axial(section, 0.0, 120.0), c, delta=0.05)
            self.assertAlmostEqual(section.axial_cap, {"S304:24": 2093.04, "S304-14": 1744.20}[edition], places=9)

    def test_out_of_plane_limit_of_the_repeating_layout(self):
        """3200 x 190 fully grouted, 8-15M at 400 (e = 200), P 128 kN: the strip's include-grout route x 3.2 m."""
        for edition, expected in (("S304:24", 48.394), ("S304-14", 41.956)):
            section = bx.build_section(wall(edition, length=3200.0, end_bar_distance=200.0))
            self.assertAlmostEqual(bx.uniaxial_limit(section, 128.0, "oop"), expected, delta=2e-3)

    def test_resultants_balance_at_the_solved_depth(self):
        section = bx.build_section(wall())
        for theta in (0.0, 0.3, 1.4, math.pi / 2, 2.5, 4.0):
            c = bx.neutral_axis_at_axial(section, theta, 300.0)
            self.assertAlmostEqual(bx.resultants(section, theta, c)[0], 300.0, delta=1e-6)


class TiedCompressionSteelTests(unittest.TestCase):
    """G12 (T-3): the tied compression-steel branch (phi_s on the steel, displaced grout deducted)."""

    def test_tied_out_of_plane_state_by_hand(self):
        """S304-14 F-077 wall with ties, f'm,g = 7.5 MPa (Table 4, 15 MPa unit, Type S), beta_1 = 0.8, d = 95 mm.

        Pr,max (10.4.2, PDF p74) = 0.80 [0.85 x 0.6 x 7.5 x (570 000 - 1600) + 0.85 x 400 x 1600]
        = 0.80 [2 174 130 + 544 000] = 2 174 504 N = 2174.504 kN.
        Pure out-of-plane bending at c = 150 mm: a = 0.8 x 150 = 120 mm > d = 95 mm, so the bars are in
        compression inside the grout block. eps_s = 0.003 x (150 - 95) / 150 = 0.0011 < 0.002: f_s = 220 MPa.
        Masonry C = 0.85 x 0.6 x 7.5 x 3000 x 120 = 1 377 000 N; bars 8 x 0.85 x 200 x 220 = 299 200 N less the
        displaced grout 8 x 0.85 x 0.6 x 7.5 x 200 = 6 120 N (10.4.2 (Ae - As) form): 293 080 N.
        P = 1 377 000 + 293 080 = 1670.08 kN; M = 1377.0 kN x (95 - 120 / 2) mm = 48.195 kN-m (the bars sit
        at t/2 and add no moment). Without phi_s (BX-17) or without the deduction (BX-05) P(c = 150) changes
        by 52.8 / 6.1 kN and the moment at P = 1670.08 kN moves."""
        section = bx.build_section(wall("S304-14", **TIES))
        self.assertTrue(section.ties)
        self.assertAlmostEqual(section.axial_cap, 2174.504, places=9)
        self.assertAlmostEqual(bx.neutral_axis_at_axial(section, math.pi / 2, 1670.08), 150.0, delta=1e-6)
        self.assertAlmostEqual(bx.uniaxial_limit(section, 1670.08, "oop"), 48.195, delta=1e-6)

    def test_tied_in_plane_limit_equals_the_engine(self):
        """With qualifying ties the in-plane limit is the engine's Mr (independent code in in_plane_engine)
        at high axial load, where end bars are in compression (engine values, kN-m)."""
        for edition, p, expected in (("S304-14", 1200.0, 1137.377), ("S304-14", 2000.0, 768.101),
                                     ("S304:24", 1200.0, 1324.447), ("S304:24", 2000.0, 1099.794)):
            base = wall(edition, **TIES)
            engine = ip.calculate_wall(replace(base, factored_axial=p, factored_moment=100.0,
                                               factored_shear=10.0)).moment_resistance
            limit = bx.uniaxial_limit(bx.build_section(base), p, "ip")
            self.assertAlmostEqual(limit / engine, 1.0, delta=1e-9)
            self.assertAlmostEqual(limit, expected, delta=5e-4)


class BiaxialTests(unittest.TestCase):
    def test_f077_biaxial_verdicts(self):
        """F-077: (640, 20.25) S304:24 passes, (640, 24.30) S304-14 fails, where the additive screen gave 1.23 / 1.43.
        Minimum primary moment Pf x 0.1t = 120 x 0.1 x 190 / 1000 = 2.28 kN-m <= 20.25 / 24.30 (11.7.2 / 10.7.2)."""
        for edition, m_oop, utilization, theta, verdict in (("S304:24", 20.25, 0.98124, 84.023, "PASS"),
                                                            ("S304-14", 24.30, 1.12809, 85.960, "FAIL")):
            result = bx.biaxial_resistance(wall(edition), 120.0, 640.0, m_oop, cover_to_bar_centre=95.0,
                                           secondary_effects_included=True)
            self.assertEqual(result.status, "ok")
            self.assertEqual(result.verdict, verdict)
            self.assertAlmostEqual(1.0 / result.lam, utilization, delta=5e-5)
            self.assertAlmostEqual(math.degrees(result.theta), theta, delta=5e-3)
            self.assertLessEqual(result.residual_direction, 1e-6)
            self.assertLessEqual(result.residual_axial, 1e-6)
            self.assertEqual(result.multiplicity, 1)
            self.assertAlmostEqual(math.hypot(result.mr_ip, result.mr_oop), result.lam * math.hypot(640.0, m_oop),
                                   places=6)

    def test_pure_directions_equal_the_uniaxial_limits(self):
        base = wall()
        for m_ip, m_oop in ((100.0, 0.0), (-150.0, 0.0), (0.0, 20.0), (0.0, -20.0)):
            result = bx.biaxial_resistance(base, 120.0, m_ip, m_oop, cover_to_bar_centre=95.0)
            limit = result.uniaxial_ip if m_oop == 0.0 else result.uniaxial_oop
            self.assertAlmostEqual(result.lam * abs(m_ip or m_oop), limit, places=9)

    def test_mirror_and_reversal_identities(self):
        base = wall()
        a = bx.biaxial_resistance(base, 200.0, 300.0, 15.0, cover_to_bar_centre=70.0)
        b = bx.biaxial_resistance(base, 200.0, 300.0, -15.0, cover_to_bar_centre=120.0)
        self.assertAlmostEqual(a.lam, b.lam, delta=1e-12 * a.lam)
        c = bx.biaxial_resistance(base, 200.0, -300.0, 15.0, cover_to_bar_centre=70.0)
        self.assertAlmostEqual(a.lam, c.lam, delta=1e-9 * a.lam)   # symmetric layout: x -> L - x
        centred = bx.biaxial_resistance(base, 200.0, 300.0, 15.0)
        self.assertAlmostEqual(centred.lam, centred.reversed_lambda, delta=1e-9 * centred.lam)

    def test_statuses(self):
        base = wall()
        zero = bx.biaxial_resistance(base, 120.0, 0.0, 0.0, secondary_effects_included=True)
        self.assertTrue(math.isinf(zero.lam))
        self.assertEqual(zero.status, "incomplete_demand")   # M_oop 0 < 2.28 kN-m
        self.assertEqual(bx.biaxial_resistance(base, 0.0, 0.0, 0.0, secondary_effects_included=True).status, "ok")
        self.assertEqual(bx.biaxial_resistance(base, -10.0, 100.0, 0.0).status, "net_tension")
        self.assertEqual(bx.biaxial_resistance(base, -10.0, 100.0, 0.0).verdict, "UNSUPPORTED")
        over = bx.biaxial_resistance(base, 2100.0, 100.0, 0.0)
        self.assertEqual((over.status, over.verdict), ("over_capacity", "FAIL"))

    def test_corner_triangle_closed_form_gives_a_load_factor_of_one(self):
        """BX-5 clause anchor: S304:24 F-077 wall (f'm,g 9.0 MPa, beta_1 0.8), neutral axis at theta = 85 deg,
        c = 200 mm, eps_mu 0.003, 0.85 phi_m f'm over beta_1 c, untied bars (11.2.2-11.2.7).

        a = 160 mm; block legs a / cos 85 = 160 / 0.0871557 = 1835.79 mm along x and a / sin 85 = 160 / 0.9961947
        = 160.61 mm through t (< 3000 and < 190: a corner triangle). Area 0.5 x 1835.79 x 160.61 = 147 424.5 mm2,
        C = 0.51 x 9.0 x 147 424.5 = 676.679 kN at (611.93, 53.537) mm.
        Bars at y = 95: u = 0.0871557 x + 94.6385. x = 1300: u = 207.941, eps 0.0001191, 23.82 MPa, 4.050 kN;
        1700: 242.803, 0.000642, 128.41 MPa, 21.830 kN; 2100: 277.666, 0.001165, 233.00 MPa, 39.609 kN;
        2500: 312.528, 0.001688, 337.58 MPa, 57.389 kN; 2900: 347.390, 0.002211 > 0.002, 400 MPa, 68.000 kN.
        T = 190.878 kN (5 bars in tension; bars at 100-900 are in compression and carry nothing untied).
        P = 676.679 - 190.878 = 485.800 kN.
        M_ip = 676.679 x (1500 - 611.93) / 1000 - sum T (1500 - x) = 600.937 + 179.911 = 780.848 kN-m.
        M_oop = 676.679 x (95 - 53.537) / 1000 = 28.057 kN-m (the bars add nothing at t/2).
        The demand (P, M_ip, M_oop) is on the surface: lam = 1 at theta 85 deg, c 200 mm, 5 tension bars
        (with 2c instead of c, BX-14, none would count). Pf x 0.1t = 9.23 kN-m <= 28.057."""
        result = bx.biaxial_resistance(wall(), 485.8003755, 780.8478253, 28.0570842, secondary_effects_included=True)
        self.assertEqual(result.status, "ok")
        self.assertAlmostEqual(result.lam, 1.0, delta=1e-8)
        self.assertAlmostEqual(math.degrees(result.theta), 85.0, delta=1e-6)
        self.assertAlmostEqual(result.c, 200.0, delta=1e-5)
        self.assertEqual(result.tension_bars, 5)

    def test_tension_bars_of_the_in_plane_state(self):
        """BX-14: S304:24 F-077, P 120 kN, pure in-plane moment: c = 700.9 mm (C = 0.85 x 0.6 x 9 x 190 x 0.8 c =
        697.68 c N = 489.0 kN, T = 28.97 + 5 x 68.0 = 369.0 kN). Bars at 100 + 400 k: those at 900 to 2900 mm
        have u > c: 6 in tension (with 2c = 1401.7 mm only 4). The demand lacks Pf x 0.1t = 2.28 kN-m:
        incomplete_demand, lam = 783.00 / 640 = 1.2234 for information only."""
        result = bx.biaxial_resistance(wall(), 120.0, 640.0, 0.0, secondary_effects_included=True)
        self.assertEqual(result.status, "incomplete_demand")
        self.assertEqual(result.verdict, "INCOMPLETE")
        self.assertAlmostEqual(result.c, 700.87, delta=0.01)
        self.assertEqual(result.tension_bars, 6)
        self.assertAlmostEqual(result.lam, 782.9985 / 640.0, delta=1e-6)

    def test_the_smallest_load_factor_is_taken_when_several_roots_exist(self):
        """T-3 (BX-11): lam is the smallest |Mr| / |Mf| over the roots with Mr . Mf > 0. A moment curve that is
        a circle of radius 1 about (3, 0) meets the direction (1, 0) at |Mr| = 2 (theta = pi) and 4 (theta = 0):
        lam = 2 / 1 = 2, not 4."""
        section = bx.build_section(wall())

        def circle(section_, theta, p):
            return 3.0 + math.cos(theta), math.sin(theta), 1.0, p

        with mock.patch.object(bx, "moments_at_axial", circle):
            (lam, theta, *_), multiplicity = bx._solve(section, 120.0, 1.0, 0.0, bx.THETA_SAMPLES)
        self.assertAlmostEqual(lam, 2.0, places=9)
        self.assertAlmostEqual(abs(theta), math.pi, places=9)
        self.assertEqual(multiplicity, 1)


class SquatWallTests(unittest.TestCase):
    """G12 (BX-1; register I-40): squat walls with a bar in tension are refused."""

    def test_squat_wall_with_tension_steel_is_unsupported(self):
        """3000 x 2000 x 190: hw/lw = 0.667 < 1 (S304-14 10.2.8, PDF p74; S304:24 11.2.8, PDF p88). In plane at
        P 120 kN: c = 700.9 mm (S304:24) / 803.6 mm (S304-14); bars at 900 to 2900 mm are in tension: 6. PR #1
        returned "ok" with the plane-section 783.00 / 748.32 kN-m, where the reduced-arm Mr is 559.49 / 515.93
        kN-m (engine); for (640, 20) it gave lam 1.0228 (a pass) on a wall the engine fails in plane."""
        for edition, m_oop, engine_mr in (("S304:24", 20.25, 559.49), ("S304-14", 24.30, 515.93)):
            squat = wall(edition, height=2000.0)
            mr = ip.calculate_wall(replace(squat, factored_axial=120.0, factored_moment=640.0,
                                           factored_shear=10.0)).moment_resistance
            self.assertAlmostEqual(mr, engine_mr, delta=5e-3)
            for m_ip, moop in ((640.0, m_oop), (640.0, 0.0), (-640.0, m_oop)):
                result = bx.biaxial_resistance(squat, 120.0, m_ip, moop, cover_to_bar_centre=95.0,
                                               secondary_effects_included=True)
                self.assertEqual(result.status, "unsupported_squat")
                self.assertEqual(result.verdict, "UNSUPPORTED")
                self.assertIsNone(result.lam)
                self.assertIsNone(result.uniaxial_ip)
                self.assertEqual(result.tension_bars, 6)
                self.assertIn(bx.SQUAT_DETAIL, result.detail)
                self.assertIn("10.2.8" if edition == "S304-14" else "11.2.8", result.detail)

    def test_squat_wall_without_tension_steel_is_solved(self):
        """S304-14 3000 x 2000 squat wall, P 1000 kN, pure out-of-plane moment 24 kN-m (>= Pf x 0.1t = 19.0):
        C = 0.85 x 0.6 x 7.5 x 3000 x 0.8 c = 9180 c N, untied bars in compression carry nothing, so
        c = 1 000 000 / 9180 = 108.93 mm > d = 95 mm: no bar in tension, the plane-section state applies.
        M = 1000 x (95 - 0.4 x 108.93) / 1000 = 51.427 kN-m, lam = 51.427 / 24 = 2.1428. The in-plane state at
        P has bars in tension, so uniaxial_ip is not reported."""
        result = bx.biaxial_resistance(wall("S304-14", height=2000.0), 1000.0, 0.0, 24.0,
                                       secondary_effects_included=True)
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.tension_bars, 0)
        self.assertAlmostEqual(result.c, 108.932, delta=1e-3)
        self.assertAlmostEqual(result.lam, 51.4270 / 24.0, delta=1e-5)
        self.assertIsNone(result.uniaxial_ip)

    def test_gate_reads_the_solved_state_and_the_in_plane_state(self):
        """BX-1 corrected fix: test the solved state and the in-plane state at P.

        Solved state: S304:24 squat wall, P 120 kN, pure out-of-plane (0, 20). All bars sit at y = 95 mm; at
        c = 95 mm their strain is zero and P = 0.85 x 0.6 x 9.0 x 3000 x 0.8 x 95 = 1046.5 kN > 120 kN, so the
        solved c is below 95 mm and all 8 bars are in tension: unsupported (the in-plane gate does not apply,
        M_ip = 0).
        In-plane state: S304-14 squat wall, P 1000 kN, (1, 24). The solved state is the out-of-plane one above
        (theta 89.99 deg, c 109.4 mm, no bar in tension), but the in-plane state at P has
        C = 0.85 x 0.6 x 7.5 x 190 x 0.8 c = 581.4 c N and, at c = 1889.9 mm, bars at 2100 / 2500 / 2900 mm with
        eps 0.000334 / 0.000968 / 0.001603: T = 0.17 x (66.7 + 193.7 + 320.7) = 98.8 kN, c = 1 098 770 / 581.4 =
        1889.9 mm: 3 bars in tension, so any in-plane moment is refused."""
        result = bx.biaxial_resistance(wall("S304:24", height=2000.0), 120.0, 0.0, 20.0,
                                       secondary_effects_included=True)
        self.assertEqual((result.status, result.tension_bars), ("unsupported_squat", 8))
        self.assertIn("solved state", result.detail)
        squat = wall("S304-14", height=2000.0)
        section = bx.build_section(squat)
        c_ip = bx.neutral_axis_at_axial(section, 0.0, 1000.0)
        self.assertAlmostEqual(c_ip, 1889.9, delta=0.05)
        self.assertEqual(bx.tension_bar_count(section, 0.0, c_ip), 3)
        result = bx.biaxial_resistance(squat, 1000.0, 1.0, 24.0, secondary_effects_included=True)
        self.assertEqual((result.status, result.tension_bars), ("unsupported_squat", 3))
        self.assertIn("in-plane state at P", result.detail)


class EffectiveWidthTests(unittest.TestCase):
    """G12 (BX-2): S304-14 10.6.1 (PDF p74) / S304:24 11.6.1 (PDF p89) width acting with each bar."""

    @staticmethod
    def long_wall(edition, bars, **values):
        return wall(edition, length=5000.0, height=5000.0, bar_size="20M", bar_count=bars, nominal_unit_strength=20.0,
                    **values)

    def test_spacing_beyond_4t_or_6t_is_unsupported(self):
        """5000 x 190, 20M, e = 100. 5 bars: s = 4800 / 4 = 1200 mm > 4t = 760 (S304-14) and > 6t = 1140 (S304:24):
        refused in both (the BX-2 wall: full-length 43.35 kN-m against 40.17 kN-m with the 10.6.1 widths).
        6 bars: s = 4800 / 5 = 960 mm > 760 (S304-14, refused) but <= 1140 with e = 100 <= s/2 = 480
        (S304:24, solved)."""
        for edition, bars, status in (("S304-14", 5, "unsupported_effective_width"),
                                      ("S304:24", 5, "unsupported_effective_width"),
                                      ("S304-14", 6, "unsupported_effective_width"), ("S304:24", 6, "ok")):
            result = bx.biaxial_resistance(self.long_wall(edition, bars), 300.0, 500.0, 40.0,
                                           secondary_effects_included=True)
            self.assertEqual(result.status, status, (edition, bars))
            if status != "ok":
                self.assertIsNone(result.lam)
                self.assertIn("10.6.1(b)(i)" if edition == "S304-14" else "11.6.1 b) i)", result.detail)

    def test_supported_wall_keeps_its_out_of_plane_value(self):
        """S304:24 6-20M at 960 mm, f'm,g 12.0 MPa (Table 4, 20 MPa unit, Type S), P 300 kN, pure out-of-plane:
        bars yield, T = 6 x 0.85 x 300 x 400 = 612 000 N; C = 0.85 x 0.6 x 12 x 5000 x 0.8 c = 24 480 c = 912 000 N,
        c = 37.255 mm (eps_s = 0.003 x 57.745 / 37.255 = 0.0047 > 0.002); a = 29.804 mm;
        M = 912.0 x (95 - 14.902) / 1000 = 73.049 kN-m."""
        result = bx.biaxial_resistance(self.long_wall("S304:24", 6), 300.0, 0.0, 40.0, secondary_effects_included=True)
        self.assertEqual(result.status, "ok")
        self.assertAlmostEqual(result.uniaxial_oop, 73.049, delta=5e-4)
        self.assertAlmostEqual(result.lam, 73.0494 / 40.0, delta=1e-5)

    def test_end_distance_beyond_half_the_spacing_is_unsupported(self):
        """3000 x 190, 8 bars, e = 200: s = 2600 / 7 = 371.4 mm, s/2 = 185.7 < e: the width s centred on the end
        bar does not reach the wall end. F-077 (e = 100 <= 400 / 2) is solved."""
        for edition in ("S304-14", "S304:24"):
            result = bx.biaxial_resistance(wall(edition, end_bar_distance=200.0), 120.0, 300.0, 20.0,
                                           secondary_effects_included=True)
            self.assertEqual(result.status, "unsupported_effective_width")
            self.assertIn("s/2 = 185.7", result.detail)
            self.assertIsNone(bx.effective_width_reason(wall(edition)))

    def test_stack_pattern_uses_the_unit_length_unless_s304_24_bond_beams_at_1200(self):
        """Stack pattern: the reinforced unit length (10.6.1(b)(ii); 11.6.1 b) ii)) is not modelled. S304:24
        11.6.1 b) i) takes 6t for stack pattern with reinforced bond beams at <= 1200 mm."""
        beams = dict(horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size="15M",
                     horizontal_reinforcement_area=200.0)
        for edition, extra, status in (
                ("S304-14", {}, "unsupported_effective_width"),
                ("S304-14", dict(beams, horizontal_reinforcement_spacing=1200.0), "unsupported_effective_width"),
                ("S304:24", {}, "unsupported_effective_width"),
                ("S304:24", dict(beams, horizontal_reinforcement_spacing=1400.0), "unsupported_effective_width"),
                ("S304:24", dict(beams, horizontal_reinforcement_spacing=1200.0), "ok")):
            result = bx.biaxial_resistance(wall(edition, bond_pattern="Stack pattern", **extra), 120.0, 300.0, 20.0,
                                           secondary_effects_included=True)
            self.assertEqual(result.status, status, (edition, extra))


class UnreinforcedWallTests(unittest.TestCase):
    def test_unreinforced_wall_is_refused(self):
        """G12 (BX-3): hollow 3000 x 3000 x 190, S304-14, Pf 200 kN. PR #1 returned "ok" with a plane-section
        245.83 kN-m in plane, where Clause 7 limits Mr to Pf x 0.33 lw = 200 x 0.33 x 3.0 = 198.0 kN-m
        (7.2.1 Note 2 - 7.2.3, PDF p49-50)."""
        urm = ip.WallInput(edition="S304-14", wall_type="Unreinforced masonry", length=3000.0, height=3000.0,
                           face_shell_thickness=36.2)
        result = bx.biaxial_resistance(urm, 200.0, 100.0, 2.0, secondary_effects_included=True)
        self.assertEqual((result.status, result.verdict), ("unsupported_unreinforced", "UNSUPPORTED"))
        self.assertIsNone(result.lam)
        self.assertIn("7.2.1 Note 2", result.detail)
        with self.assertRaises(ip.CalculationError):
            bx.build_section(urm)


class DemandTests(unittest.TestCase):
    """G12 (BXV-2; register I-39): the minimum primary moment and declared secondary effects."""

    def test_minor_axis_moment_below_the_minimum_is_incomplete(self):
        """S304:24 F-077 wall at P = 0.4 Pr,max = 0.4 x 2093.04 = 837.216 kN with M_ip = 0.95 Mr,ip(P).
        M_oop = 0: lam = 1 / 0.95 = 1.0526 but the demand lacks Pf x 0.1t = 837.216 x 0.1 x 190 / 1000 =
        15.907 kN-m (11.7.2, PDF p90-91): incomplete_demand. With M_oop = 15.907 kN-m the wall fails,
        lam = 0.9617 (BXV-2 finding: 0.962)."""
        base = wall()
        p = 0.4 * 2093.04
        m_ip = 0.95 * bx.uniaxial_limit(bx.build_section(base), p, "ip")
        bare = bx.biaxial_resistance(base, p, m_ip, 0.0, secondary_effects_included=True)
        self.assertEqual((bare.status, bare.verdict), ("incomplete_demand", "INCOMPLETE"))
        self.assertAlmostEqual(bare.lam, 1.0 / 0.95, delta=1e-6)
        self.assertIn("15.907 kN-m", bare.detail)
        self.assertIn("11.7.2", bare.detail)
        m_min = 0.1 * 190.0 * p / 1000.0   # 15.907 kN-m
        minimum = bx.biaxial_resistance(base, p, m_ip, m_min, secondary_effects_included=True)
        self.assertEqual((minimum.status, minimum.verdict), ("ok", "FAIL"))
        self.assertAlmostEqual(minimum.lam, 0.9617, delta=5e-4)
        short = bx.biaxial_resistance(base, p, m_ip, 15.90, secondary_effects_included=True)
        self.assertEqual(short.status, "incomplete_demand")

    def test_secondary_effects_must_be_declared(self):
        result = bx.biaxial_resistance(wall("S304-14"), 120.0, 640.0, 24.30, cover_to_bar_centre=95.0)
        self.assertEqual(result.status, "incomplete_demand")
        self.assertIn("10.7.3-10.7.4", result.detail)
        self.assertAlmostEqual(1.0 / result.lam, 1.12809, delta=5e-5)   # still computed, for information


class RegisterAndAcceptanceTests(unittest.TestCase):
    def test_readings_and_squat_gate(self):
        for key in ("I-38", "I-39", "I-40"):
            self.assertTrue({"question", "reading", "class", "blocking"} <= set(ip.INTERPRETATIONS[key]))
        self.assertEqual(set(bx.BIAXIAL_INTERPRETATIONS), {"I-38", "I-39", "I-40"})
        self.assertIn("does not call", ip.INTERPRETATIONS["I-38"]["reading"])        # BX-4 / UI-8
        self.assertIn("0.1t", ip.INTERPRETATIONS["I-39"]["reading"])                 # BX-6 / BXV-2
        self.assertIn("unsupported_squat", ip.INTERPRETATIONS["I-40"]["blocking"])   # BX-1
        self.assertIsNone(acceptance_records.SQUAT_BIAXIAL_METHOD_ACCEPTANCE)
        accepted, reason = acceptance_records.squat_method_status()
        self.assertFalse(accepted)
        self.assertIn("WP-E2d", reason)
        record = dict(version="MOCK", method="MOCK - test only", applicability={"hw_over_lw": [0.5, 1.0]},
                      decision_date="2026-11-03", decided_by="MOCK",
                      evidence={n: acceptance_records.file_sha256(n) for n in ("biaxial_section.py", "in_plane_engine.py")})
        with mock.patch.object(acceptance_records, "SQUAT_BIAXIAL_METHOD_ACCEPTANCE", record):
            self.assertFalse(acceptance_records.squat_method_status()[0])
        stale = dict(record, evidence={"biaxial_section.py": "0" * 64})
        self.assertFalse(acceptance_records.squat_method_status(stale)[0])

    def test_no_dangling_references(self):
        """BX-6: no pointer to a document that does not exist; SQUAT_DETAIL is used by the squat status."""
        root = Path(__file__).resolve().parents[1]
        self.assertNotIn("doc/squat_biaxial_method.md", (root / "acceptance_records.py").read_text(encoding="utf-8"))
        source = (root / "biaxial_section.py").read_text(encoding="utf-8")
        self.assertGreater(source.count("SQUAT_DETAIL"), 2)


class IndependentReferenceTests(unittest.TestCase):
    """verify_biaxial_independent.py (plan WP-E2c): a fiber-grid reference with Richardson extrapolation
    and closed-form uniaxial solutions; it imports only the public entry points (run separately, ~3 min)."""

    def test_reference_imports_only_the_public_entry_points(self):
        import ast

        source = Path(__file__).resolve().parents[1] / "verify_biaxial_independent.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        allowed = {"in_plane_engine": {"WallInput", "calculate_wall"}, "biaxial_section": {"biaxial_resistance"}}
        imported = {name: set() for name in allowed}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                module = node.module.rsplit(".", 1)[-1]
                if module in allowed:
                    imported[module].update(alias.name for alias in node.names)
                self.assertNotIn(module, {"load_combinations", "batch_reporting", "acceptance_records"})
            if isinstance(node, ast.Import):
                self.assertFalse({alias.name.rsplit(".", 1)[-1] for alias in node.names} & set(allowed))
        for module, names in imported.items():
            self.assertTrue(names, module)
            self.assertLessEqual(names, allowed[module], module)

    def test_fast_subset_of_the_reference_passes(self):
        """G12 (BX-5): the clause anchors and status gates, the F-077 cases, and one tied, one Type N 240 mm and
        one 3200 mm high layout case (about 2 s)."""
        import verify_biaxial_independent as reference

        check = reference.Validation()
        check.run_clause_anchors()
        check.run_f077_case()
        for wall_id, fraction, degrees in (("F077T-24", 0.9, 45), ("N240-14", 0.3, 85), ("L3200-PG-14", 0.3, 45)):
            p = fraction * check.ref.section(wall_id).axial_cap
            check.biaxial_case("unittest subset", wall_id, p, reference.moment_pair(degrees))
        failures = [c for c in check.comparisons if not c["passed"]]
        self.assertFalse(failures, failures[:3])
        self.assertGreater(len(check.comparisons), 100)


if __name__ == "__main__":
    unittest.main()
