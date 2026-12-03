"""Detailing fixes from the 2026-12-03 audit (group 4: A5, A7, A8, A9, A10, B6).

Every expected number below is worked by hand from the clause text; none is
taken from an engine helper. PDF page numbers refer to the supplied S304-14
(August 2014) and S304:24 (April 2024) files.

Development length, both editions (S304-14 12.4.2.3 p99; S304:24 13.4.2.3
p113), with the square root on f'gr of the S304:24 print (the S304-14 print
omits it; the app keeps the root for both editions, which is conservative):
    ld = 1.15 k1 k2 k3 fy Ab / ((dcs + Ktr) sqrt(f'gr)) >= 300 mm,
    (dcs + Ktr) <= 2.5 db, Ktr = 0.
"""

from dataclasses import replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from in_plane_engine import WallInput, calculate_wall  # noqa: E402


EDITIONS = ("S304-14", "S304:24")
ROOT20 = math.sqrt(20.0)


def level(result, title):
    matches = [c.level for c in result.checks if c.title == title]
    if not matches:
        return None
    assert len(matches) == 1, (title, matches)
    return matches[0]


def detail(result, title):
    return next(c.detail for c in result.checks if c.title == title)


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)


class DcsFromOutsideSurface(unittest.TestCase):
    """B6: dcs (S304-14 2.3 p30 / 12.4.2.3 p99: "closest masonry surface";
    S304:24 3.2 p34 / 13.4.2.3 p113: "outside masonry surface")."""

    def wall(self, edition, **changes):
        # 5000 mm wall, 5 bars at e = 100: s = (5000 - 200) / 4 = 1200 mm.
        base = WallInput(edition=edition, bar_size="25M", bar_count=5, available_vertical_development=900.0)
        return replace(base, **changes)

    def test_25m_vertical_bar(self):
        # 25M: Ab = 500, db = 25.2, k3 = 1.0, 2.5 db = 63.0. Cell 100, t 190.
        # S304-14: dcs = min(cell/2 50, t/2 95, 2s/3 800, e 100) = 50 < 63:
        #   ld = 1.15 x 400 x 500 / (50 x sqrt 20) = 230000 / 223.607 = 1028.59 mm.
        # S304:24: dcs = min(t/2 95, 2s/3 800, e 100) = 95, capped at 63.0:
        #   ld = 230000 / (63 x 4.47214) = 230000 / 281.745 = 816.34 mm.
        r14 = calculate_wall(self.wall("S304-14"))
        r24 = calculate_wall(self.wall("S304:24"))
        self.assertAlmostEqual(r14.detailing.vertical_development_required, 1028.59, places=1)
        self.assertAlmostEqual(r24.detailing.vertical_development_required, 816.34, places=1)
        # 900 mm available: short of 1028.6 (S304-14), enough for 816.3 (S304:24).
        self.assertEqual(level(r14, "Vertical-bar development at critical section"), "blocked")
        self.assertEqual(level(r24, "Vertical-bar development at critical section"), "pass")
        self.assertIn("outside masonry surface", trace(r24, "dcs (vertical bars)").equation)
        self.assertEqual(trace(r24, "dcs (vertical bars)").value, "95.0")
        self.assertEqual(trace(r14, "dcs (vertical bars)").value, "50.0")

    def test_end_distance_still_counts_in_2024(self):
        # e = 50 mm: dcs = 50 in both editions (the end face is an outside
        # surface), so ld = 1028.59 mm in both.
        for edition in EDITIONS:
            result = calculate_wall(self.wall(edition, end_bar_distance=50.0))
            self.assertAlmostEqual(result.detailing.vertical_development_required, 1028.59, places=1)

    def test_small_cell_15m(self):
        # 15M: Ab 200, db 16, k3 0.8, 2.5 db = 40. Cell 60 mm.
        # S304-14: dcs = cell/2 = 30 -> ld = 1.15 x 0.8 x 400 x 200 / (30 x 4.47214)
        #   = 73600 / 134.164 = 548.58 mm.
        # S304:24: dcs = 95 -> 40 -> ld = 73600 / 178.885 = 411.44 mm.
        r14 = calculate_wall(self.wall("S304-14", bar_size="15M", least_clear_cell_dimension=60.0))
        r24 = calculate_wall(self.wall("S304:24", bar_size="15M", least_clear_cell_dimension=60.0))
        self.assertAlmostEqual(r14.detailing.vertical_development_required, 548.58, places=1)
        self.assertAlmostEqual(r24.detailing.vertical_development_required, 411.44, places=1)

    def test_no_change_when_2_5db_governs(self):
        # 15M in a 100 mm cell: cell/2 = 50 > 40, so both editions give 411.44 mm.
        for edition in EDITIONS:
            result = calculate_wall(self.wall(edition, bar_size="15M"))
            self.assertAlmostEqual(result.detailing.vertical_development_required, 411.44, places=1)

    def test_25m_bond_beam_bar(self):
        # Bond beam 25M at s = 600: 2s/3 = 400. S304-14 dcs = 50 -> 1028.59 mm;
        # S304:24 dcs = min(95, 400) = 95 -> 63 -> 816.34 mm.
        for edition, expected in (("S304-14", 1028.59), ("S304:24", 816.34)):
            result = calculate_wall(
                WallInput(
                    edition=edition,
                    horizontal_reinforcement_type="Bond beam bars",
                    horizontal_bar_size="25M",
                    horizontal_reinforcement_area=500.0,
                    horizontal_reinforcement_spacing=600.0,
                )
            )
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=1)

    def test_unreinforced_dowel_25m(self):
        # URM dowels (no bar positions): S304-14 dcs = min(50, 95, 2/3 x 5000) = 50
        # -> 1028.59 mm; S304:24 dcs = min(95, 3333) = 95 -> 63 -> 816.34 mm.
        for edition, expected in (("S304-14", 1028.59), ("S304:24", 816.34)):
            result = calculate_wall(
                WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0, urm_dowel_count=2, bar_size="25M")
            )
            self.assertAlmostEqual(result.detailing.vertical_development_required, expected, places=1)


def bond_beam(edition="S304-14", **changes):
    base = WallInput(
        edition=edition,
        horizontal_reinforcement_type="Bond beam bars",
        horizontal_bar_size="15M",
        horizontal_reinforcement_area=200.0,
        horizontal_reinforcement_spacing=200.0,
        horizontal_anchorage_confirmed=True,
        horizontal_continuity_confirmed=True,
    )
    return replace(base, **changes)


class EpoxyCoatedBondBeamBars(unittest.TestCase):
    """A7: coating factor k2 for bond-beam bars (S304-14 12.4.2.5(b) p100;
    S304:24 13.4.2.5 b) p114): 1.5 with clear cover < 3 db or clear spacing
    < 6 db, 1.2 for other epoxy-coated bars; k1 k2 need not exceed 1.7.
    Clear cover to the cell face = (cell - db)/2, clear spacing = s - db."""

    def test_15m_gets_1_5(self):
        # 15M, cell 100: clear cover (100 - 16)/2 = 42 < 3 db = 48 -> k2 = 1.5.
        # dcs + Ktr = 2.5 db = 40 (both editions). k3 = 0.8.
        # ld = 1.15 x 1.5 x 0.8 x 400 x 200 / (40 x 4.47214) = 110400 / 178.885 = 617.16 mm.
        # Uncoated: 73600 / 178.885 = 411.44 mm.
        for edition in EDITIONS:
            coated = calculate_wall(bond_beam(edition, epoxy_coated_horizontal_bars=True))
            plain = calculate_wall(bond_beam(edition))
            self.assertAlmostEqual(coated.detailing.horizontal_development_required, 617.16, places=1)
            self.assertAlmostEqual(plain.detailing.horizontal_development_required, 411.44, places=1)
            self.assertIn("k2 = 1.5 (epoxy coated)", trace(coated, "bond-beam ld").equation)

    def test_10m_gets_1_2(self):
        # 10M (Ab 100, db 11.3): clear cover (100 - 11.3)/2 = 44.35 >= 3 db = 33.9;
        # clear spacing 200 - 11.3 = 188.7 >= 6 db = 67.8 -> k2 = 1.2.
        # dcs + Ktr = 2.5 db = 28.25. ld = 1.15 x 1.2 x 0.8 x 400 x 100 / (28.25 x 4.47214)
        # = 44160 / 126.338 = 349.54 mm (uncoated: 36800 / 126.338 = 291.28 -> 300 mm).
        for edition in EDITIONS:
            coated = calculate_wall(bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0, epoxy_coated_horizontal_bars=True))
            plain = calculate_wall(bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0))
            self.assertAlmostEqual(coated.detailing.horizontal_development_required, 349.54, places=1)
            self.assertAlmostEqual(plain.detailing.horizontal_development_required, 300.0, places=6)

    def test_small_cover_10m_gets_1_5(self):
        # Cell 70: clear cover (70 - 11.3)/2 = 29.35 < 33.9 -> k2 = 1.5;
        # S304-14 dcs = min(35, 95, 133.3) = 35 > 28.25, so 28.25 governs in both.
        # ld = 1.15 x 1.5 x 0.8 x 40000 / 126.338 = 55200 / 126.338 = 436.92 mm.
        for edition in EDITIONS:
            result = calculate_wall(
                bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0, least_clear_cell_dimension=70.0, epoxy_coated_horizontal_bars=True)
            )
            self.assertAlmostEqual(result.detailing.horizontal_development_required, 436.92, places=1)

    def test_top_bar_product_capped_at_1_7(self):
        # k1 = 1.3 (more than 300 mm of fresh grout below), k2 = 1.5: k1 k2 = 1.95 -> 1.7.
        # ld = 1.15 x 1.7 x 0.8 x 400 x 200 / 178.885 = 125120 / 178.885 = 699.45 mm.
        result = calculate_wall(bond_beam(horizontal_top_bar=True, epoxy_coated_horizontal_bars=True))
        self.assertAlmostEqual(result.detailing.horizontal_development_required, 699.45, places=1)

    def test_coating_flags_are_independent(self):
        # The vertical-bar flag does not change bond-beam ld and vice versa.
        vertical_only = calculate_wall(bond_beam(epoxy_coated_vertical_bars=True))
        horizontal_only = calculate_wall(bond_beam(epoxy_coated_horizontal_bars=True))
        self.assertAlmostEqual(vertical_only.detailing.horizontal_development_required, 411.44, places=1)
        self.assertAlmostEqual(horizontal_only.detailing.vertical_development_required, 411.44, places=1)
        # Vertical 15M, s = 1200: cover 42 < 48 -> k2 = 1.5 -> 617.16 mm.
        self.assertAlmostEqual(vertical_only.detailing.vertical_development_required, 617.16, places=1)

    def test_development_check_uses_the_coated_length(self):
        # 600 mm available: 411.4 passes, 617.2 fails. Vf = 250 kN > Vr without
        # horizontal steel (S304-14 233.96 kN), so the steel is required (B1) and
        # the shortfall blocks and removes the steel credit.
        plain = calculate_wall(bond_beam(factored_shear=250.0))
        coated = calculate_wall(bond_beam(factored_shear=250.0, epoxy_coated_horizontal_bars=True))
        self.assertEqual(level(plain, "Bond-beam-bar development"), "pass")
        self.assertEqual(level(coated, "Bond-beam-bar development"), "blocked")
        self.assertGreater(plain.shear.steel_resistance, 0.0)
        self.assertEqual(coated.shear.steel_resistance, 0.0)


if __name__ == "__main__":
    unittest.main()
