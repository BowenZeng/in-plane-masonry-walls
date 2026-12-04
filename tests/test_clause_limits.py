"""Clause limits that the 2026-12-03 mutation test (verification/mutation_test.py) found unpinned.

Each test pins one printed limit with a case where that limit, and not a neighbouring one, decides
the result. Expected values are worked by hand from the clause text (PDF page of the supplied
S304-14 file / of the current CSA S304:24 print: April 2024, incl. June 2025 errata, 182 PDF pages),
not from engine helpers.
"""

import unittest

import in_plane_engine as engine


def wall(**overrides):
    return engine.WallInput(**overrides)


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
                      horizontal_anchorage_confirmed=True, horizontal_continuity_confirmed=True)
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
        # = 180.8 mm. 180 mm passes, 200 mm does not (24 db would give min(271.2, 288, 240) = 240).
        for edition in ("S304-14", "S304:24"):
            for spacing, level in ((180.0, "pass"), (200.0, "blocked")):
                with self.subTest(edition=edition, spacing=spacing):
                    result = engine.calculate_wall(wall(
                        edition=edition, thickness=240.0, bar_size="10M", compression_reinforcement_tied=True,
                        tie_arrangement_confirmed=True, tie_diameter=6.0, tie_spacing=spacing))
                    self.assertEqual(check(result, "Compression-reinforcement ties").level, level)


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

    def test_minimum_bar_area_at_spacing_below_four_t(self):
        # S304-14 10.15.1.1 (PDF p84) / S304:24 11.15.1.1 (PDF p101): bar area not less than
        # 0.00125 Ag, or 0.00125 (4t x t) where the spacing exceeds 4t; per bar, 0.00125 t min(s, 4t).
        # 2000 mm wall, t = 190, 10M (100 mm2):
        #   5 bars at 100 mm from the ends: s = 1800 / 4 = 450 mm < 760: 0.00125 x 190 x 450 = 106.9 > 100
        #   end distance 250 mm: s = 1500 / 4 = 375 mm: 0.00125 x 190 x 375 = 89.1 <= 100
        # (0.0010 would give 85.5 at 450 mm and pass.)
        for edition in ("S304-14", "S304:24"):
            for end, level, text in ((100.0, "blocked", "minimum = 106.9 mm2"), (250.0, "pass", "minimum = 89.1 mm2")):
                with self.subTest(edition=edition, end=end):
                    result = engine.calculate_wall(wall(edition=edition, length=2000.0, height=3000.0, bar_count=5,
                                                        bar_size="10M", end_bar_distance=end))
                    minimum = check(result, "Minimum vertical reinforcement")
                    self.assertEqual(minimum.level, level)
                    self.assertIn(text, minimum.detail)


if __name__ == "__main__":
    unittest.main()
