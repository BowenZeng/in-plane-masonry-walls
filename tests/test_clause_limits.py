"""Clause limits that the 2026-12-03 mutation test (verification/mutation_test.py) found unpinned.

Each test pins one printed limit with a case where that limit, and not a neighbouring one, decides
the result. Expected values are worked by hand from the clause text (PDF page of the supplied
S304-14 file / of the current CSA S304:24 print: April 2024, incl. June 2025 errata, 182 PDF pages),
not from engine helpers.

Ported onto PR #1 in port group G2 (audit commit 60a1ab2, final text at 25d2474). WallInput comes
from tests/audit_fixture.py (declared cell, face shells, grout, case Pd, not SFRS). Two tests are
rewritten to PR #1 rules that follow the clauses, with the same limit pinned:
- ties (M10): S304-14 10.2.7 / S304:24 11.2.7 do not credit compression steel that is not tied as
  12.2 / 13.2 require; ties beyond the 16 db limit are not a failure, the steel is simply not credited,
  so the test reads the credit and Pr,max, not a blocked level;
- minimum vertical steel (M16): PR #1 checks the printed total 0.00125 Ag for s <= 4t (S304-14
  10.15.1.1; S304:24 11.15.1.1); the audit's per-bar reading 0.00125 t s is not in the clause. The end-
  bar tributary rule PR #1 added (register I-18) was finding ND-6; port group G5 removed it, and the
  case it used to block now passes.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import audit_fixture  # noqa: E402
import in_plane_engine as engine  # noqa: E402


def wall(**overrides):
    return audit_fixture.WallInput(**overrides)


def check(result, title):
    return next(c for c in result.checks if c.title == title)


class HorizontalSpacingHeightLimitTests(unittest.TestCase):
    """Mutant M08: S304:24 bond-beam spacing without the 0.5 hw term."""

    def test_s304_24_bond_beams_are_limited_by_half_the_wall_height(self):
        # S304:24 11.15.1.4 b) (PDF p101): bond beams at not more than the lesser of 2400 mm or the
        # lesser of 0.5 lw or 0.5 hw. 6000 x 3000 wall: min(2400, 3000, 1500) = 1500 mm < 2000 mm.
        # S304-14 10.15.1.4(b) (PDF p84) has no hw term: min(2400, 0.5 x 6000) = 2400 mm >= 2000 mm.
        # Vf = 600 kN is above Vr without horizontal steel in both editions, so the steel is
        # required for in-plane shear and the spacing rule applies in full.
        common = dict(length=6000.0, height=3000.0, factored_shear=600.0, horizontal_reinforcement_type="Bond beam bars",
                      horizontal_reinforcement_area=200.0, horizontal_reinforcement_spacing=2000.0,
                      bond_beam_anchorage="mechanical", bars_per_bond_beam=2, horizontal_continuity_confirmed=True)
        s14 = engine.calculate_wall(wall(edition="S304-14", **common))
        s24 = engine.calculate_wall(wall(edition="S304:24", **common))
        self.assertTrue(s14.shear.horizontal_steel_required)
        self.assertTrue(s24.shear.horizontal_steel_required)
        self.assertEqual(check(s14, "Horizontal shear-reinforcement spacing").level, "pass")
        spacing_24 = check(s24, "Horizontal shear-reinforcement spacing")
        self.assertEqual(spacing_24.level, "blocked")
        self.assertIn("limit = 1500.0 mm", spacing_24.detail)


class TieSpacingTests(unittest.TestCase):
    """Mutant M10: tie spacing limit 16 db read as 24 db."""

    def test_sixteen_bar_diameters_governs_for_10m_bars(self):
        # S304-14 12.2.1 (PDF p97) / S304:24 13.2.1 (PDF p114): tie spacing not more than the least of
        # 16 db, 48 tie diameters and the least dimension of the member.
        # 10M (db = 11.3 mm), 6 mm ties, t = 240 mm: min(16 x 11.3, 48 x 6, 240) = min(180.8, 288, 240)
        # = 180.8 mm. At 180 mm the bars are tied as 12.2 / 13.2 require, at 200 mm they are not
        # (24 db would give min(271.2, 288, 240) = 240 mm and credit both).
        # S304-14 10.2.7 (p73) / S304:24 11.2.7 (p88): untied compression steel is not included, so
        # the check passes either way and only the credit changes. 5000 x 240 mm wall, 5-10M:
        # Ae = 240 x 5000 = 1 200 000 mm2, As' = 5 x 100 = 500 mm2.
        #   S304-14 (f'm 7.5, Table 4 p131): untied 10.4.1 0.80 x 0.85 x 0.6 x 7.5 x 1 200 000 = 3 672 000 N;
        #     tied 10.4.2 0.80 [0.85 x 0.6 x 7.5 (1 200 000 - 500) + 0.85 x 400 x 500]
        #     = 0.80 [4 588 087.5 + 170 000] = 3 806 470 N.
        #   S304:24 (f'm 9.0, Table 4 p149): untied 11.4.1 0.80 x 0.85 x 0.6 x 9.0 x 1 200 000 = 4 406 400 N;
        #     tied 11.4.2 0.80 [0.85 x 0.6 x 9.0 (1 200 000 - 500) + 170 000] = 0.80 [5 505 705 + 170 000]
        #     = 4 540 564 N.
        caps = {"S304-14": {180.0: 3806.470, 200.0: 3672.000}, "S304:24": {180.0: 4540.564, 200.0: 4406.400}}
        for edition in ("S304-14", "S304:24"):
            for spacing, credited in ((180.0, "yes"), (200.0, "no")):
                with self.subTest(edition=edition, spacing=spacing):
                    result = engine.calculate_wall(wall(
                        edition=edition, thickness=240.0, bar_size="10M", compression_reinforcement_tied=True,
                        tie_arrangement_confirmed=True, tie_diameter=6.0, tie_spacing=spacing))
                    ties = check(result, "Compression-reinforcement ties")
                    self.assertEqual(ties.level, "pass")
                    self.assertIn(f"Compression steel credited: {credited}", ties.detail)
                    self.assertIn("min(16 db, 48 dt, t) = 180.8 mm", ties.detail)
                    self.assertAlmostEqual(result.axial_cap, caps[edition][spacing], places=6)


class TerminationExtensionTests(unittest.TestCase):
    """Mutant M11: termination extension 12 db read as 6 db."""

    def test_twelve_bar_diameters_governs_in_a_short_pier(self):
        # S304-14 12.4.8.3 (PDF p102) / S304:24 13.4.8.3 (PDF p118): extend the flexural tension steel
        # d or 12 db, whichever is greater. 400 mm pier, 2-25M at 150 mm from each end: d to the
        # extreme bar = 250 mm; 12 db = 12 x 25.2 = 302.4 mm governs (6 db = 151.2 would leave 250).
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                result = engine.calculate_wall(wall(
                    edition=edition, length=400.0, height=3000.0, bar_count=2, bar_size="25M",
                    end_bar_distance=150.0, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0))
                self.assertAlmostEqual(result.detailing.termination_extension_required, 302.4, places=6)


class BetaOneTests(unittest.TestCase):
    """Mutant M12: beta1 slope 0.1 per 10 MPa read as 0.2."""

    def test_beta_one_as_printed(self):
        # S304-14 10.2.6 (PDF p73) / S304:24 11.2.6.1 (PDF p88): beta1 = 0.8 up to and including
        # 20 MPa, minus 0.1 for each 10 MPa above 20 MPa (linear interpolation permitted).
        for fm, expected in ((12.0, 0.8), (20.0, 0.8), (20.5, 0.795), (25.0, 0.75), (30.0, 0.7)):
            with self.subTest(fm=fm):
                self.assertAlmostEqual(engine.beta_one(fm), expected, places=12)

    def test_hollow_face_shells_above_20_mpa_use_their_own_beta_one(self):
        # S304:24 partially grouted wall, 4000 x 4000 x 190, 30 MPa units, Type S: Table 4 "30 or
        # more" row (PDF p149): ungrouted hollow f'm = 20.5 MPa, grouted 16 MPa. 2-15M at 100 mm from
        # each end, grouted cells 0-200 and 3800-4000 mm, face shells 2 x 36.2 = 72.4 mm between.
        # hw/lw = 1.0, not squat (11.2.8). Neutral axis c = 1000 mm; each part takes its own beta1
        # (11.2.6.1 p88; Table 4 Note 3 p150, documented clean-room exception X6):
        #   grouted 0-200:  a = 0.8 x 1000 = 800 > 200, so 200 mm wide:
        #                   0.85 x 0.6 x 16.0 x 190 x 200 = 310 080 N at x = 100 mm
        #   hollow 200-:    a = 0.795 x 1000 = 795 mm, width 595 mm:
        #                   0.85 x 0.6 x 20.5 x 72.4 x 595 = 450 380.49 N at x = 497.5 mm
        #   bar at 100 mm:  in compression, not tied, not counted (11.2.7 p88)
        #   bar at 3900 mm: eps = 0.003 x 2900 / 1000 = 0.0087 > fy/Es, so 0.85 x 200 x 400 = 68 000 N
        # P = 310 080 + 450 380.49 - 68 000 = 692 460.49 N = 692.460 kN
        # M about the centroid (2000 mm) = 310 080 x 1900 + 450 380.49 x 1502.5 + 68 000 x 1900
        #   = 589 152 000 + 676 696 686.2 + 129 200 000 = 1 395 048 686 N-mm = 1395.049 kN-m
        w = wall(edition="S304:24", wall_type="Partially grouted reinforced masonry", length=4000.0, height=4000.0,
                 bar_count=2, nominal_unit_strength=30.0)
        point = engine.section_point_at_c(w, 1000.0)
        self.assertAlmostEqual(point.p, 692.46049, places=4)
        self.assertAlmostEqual(point.m, 1395.048686, places=4)


class MinimumVerticalSteelTests(unittest.TestCase):
    """Mutant M16: minimum vertical steel 0.00125 read as 0.0010."""

    def test_minimum_total_bar_area_at_spacing_below_four_t(self):
        # S304-14 10.15.1.1 (PDF p84) / S304:24 11.15.1.1 (PDF p101): "the minimum bar area shall be not
        # less than 0.00125 Ag, except that where the bar spacing exceeds 4 times the wall thickness, t,
        # it shall be a minimum of 0.00125(4t x t)". 2000 x 190 mm wall, 10M (100 mm2), bars 100 mm
        # from the ends: 0.00125 Ag = 0.00125 x 190 x 2000 = 475.0 mm2.
        #   5 bars: s = 1800 / 4 = 450 mm <= 4t = 760 mm; As = 500 mm2 >= 475.0 -> pass.
        #   4 bars: s = 1800 / 3 = 600 mm <= 760 mm; As = 400 mm2 < 475.0 -> blocked.
        # (0.0010 would give 380 mm2 and pass the 4-bar wall.) The total alone decides (the end-bar
        # tributary rule of register I-18 was removed in G5, ND-6).
        for edition in ("S304-14", "S304:24"):
            for bars, level in ((5, "pass"), (4, "blocked")):
                with self.subTest(edition=edition, bars=bars):
                    result = engine.calculate_wall(wall(edition=edition, length=2000.0, height=3000.0, bar_count=bars,
                                                        bar_size="10M", end_bar_distance=100.0))
                    minimum = check(result, "Minimum vertical reinforcement")
                    self.assertEqual(minimum.level, level)
                    self.assertIn("0.00125 t lw = 475.0 mm2", minimum.detail)
                    self.assertIn(f"total As = {100.0 * bars:.1f} mm2", minimum.detail)

    # Port group G5 (finding ND-6): PR #1 added an end-bar tributary rule, 0.00125 t (e + s/2) =
    # 0.00125 x 190 x (250 + 187.5) = 103.9 mm2 > 100 mm2, that is not in the clause and blocked this
    # wall. G5 removed it.
    def test_end_distance_does_not_add_a_condition(self):
        # Same clauses. 5-10M with the end bars 250 mm from the ends: s = 1500 / 4 = 375 mm <= 760 mm;
        # As = 500 mm2 >= 0.00125 x 190 x 2000 = 475.0 mm2 -> the clause is met (the audit's own per-bar
        # value, 0.00125 x 190 x 375 = 89.1 <= 100 mm2, also passed it).
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                result = engine.calculate_wall(wall(edition=edition, length=2000.0, height=3000.0, bar_count=5,
                                                    bar_size="10M", end_bar_distance=250.0))
                self.assertEqual(check(result, "Minimum vertical reinforcement").level, "pass")

    def test_nd6_wall_passes_on_the_printed_total(self):
        # ND-6 (G5). 1400 x 3000 x 290 fully grouted, 6-10M with the end bars 200 mm from the ends:
        # s = (1400 - 2 x 200) / 5 = 200 mm <= 4t = 1160 mm; As = 6 x 100 = 600 mm2 >= 0.00125 Ag =
        # 0.00125 x 290 x 1400 = 507.5 mm2 -> pass (PR #1's end-bar rule asked 0.00125 x 290 x (200 + 100)
        # = 108.75 mm2 > 100 mm2 of the end bar and blocked it). 5-10M: s = 250 mm, As = 500 < 507.5 mm2
        # -> blocked, and the failing detail prints "<".
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                base = dict(edition=edition, length=1400.0, height=3000.0, thickness=290.0, bar_size="10M",
                            end_bar_distance=200.0)
                six = check(engine.calculate_wall(wall(bar_count=6, **base)), "Minimum vertical reinforcement")
                self.assertEqual(six.level, "pass")
                self.assertEqual((six.demand, six.limit), (600.0, 507.5))
                self.assertIn("total As = 600.0 mm2 >= 0.00125 t lw = 507.5 mm2", six.detail)
                five = check(engine.calculate_wall(wall(bar_count=5, **base)), "Minimum vertical reinforcement")
                self.assertEqual(five.level, "blocked")
                self.assertIn("total As = 500.0 mm2 < 0.00125 t lw = 507.5 mm2", five.detail)


if __name__ == "__main__":
    unittest.main()
