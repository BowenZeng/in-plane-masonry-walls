"""Detailing items of the audit port, group G6 (A7, A8, A9, A10, B6, P2; ER-2, ER-3, ER-10, ERV-2, UI-6,
ND-M2, ND-M5), and group G7 (A5, OP8, ER-9: class TerminatedVerticalBars).

Ported from the audit branch tests/test_detailing.py (commit 25d2474) onto PR #1's engine, whose
development length is ld = max(min(equation, table), 300 mm):
    equation (S304-14 12.4.2.3, PDF p99; S304:24 13.4.2.3, PDF p115):
        1.15 k1 k2 k3 fy Ab / ((dcs + Ktr) sqrt(f'gr)), (dcs + Ktr) <= 2.5 db, Ktr = 0,
        with sqrt(f'gr) in both editions (the S304-14 print omits the root; register I-12);
    table route (S304-14 12.4.2.4, PDF p99; S304:24 13.4.2.4 Table 10, PDF p153, printed p147), where the
        clear cover >= db and the clear spacing >= 1.4 db: c k1 k2 k3 fy db / sqrt(f'gr) with
        c = 0.45 (S304-14) / 0.40 (S304:24) for a clear spacing >= 2 db, 0.6 otherwise (P2: Table 10 read
        on the page, 0.4 confirmed).
Every expected number is worked by hand from the clause in the comment next to it; none is taken from an
engine helper. The audit fixture (tests/audit_fixture.py) declares the face shells (36.2 mm for 190 mm),
the least clear cell min(100, t - 2 tf) = 100 mm, Coarse grout and a 1200 mm vertical lap.

Bars: 10M db 11.3, Ab 100; 15M db 16.0, Ab 200; 20M db 19.5, Ab 300; 25M db 25.2, Ab 500.
k3 = 0.8 except 25M (1.0). sqrt 20 = 4.47214, sqrt 30 = 5.47723, sqrt 50 = 7.07107, sqrt 10 = 3.16228,
sqrt 5 = 2.23607.
"""

import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from audit_fixture import WallInput, calculate_wall, check, check_by_id, status, trace  # noqa: E402
from in_plane_engine import CalculationError  # noqa: E402

EDITIONS = ("S304-14", "S304:24")


def build(**values):
    """WallInput through the audit fixture (derived face shells and cell follow the thickness)."""
    return WallInput(**values)


def has_check(result, check_id):
    return any(c.check_id == check_id for c in result.checks)


class DcsFromOutsideSurface(unittest.TestCase):
    """B6: dcs to the closest masonry surface (S304-14 2.3, PDF p30; 12.4.2.3) or the outside masonry surface
    (S304:24 3.2, PDF p35; 13.4.2.3). PR #1 already had this (map: "already same"); the audit tests are ported
    with new hand values because PR #1 also offers the table route (P2)."""

    def wall(self, edition, **changes):
        # 5000 mm wall, 5 bars at e = 100: s = (5000 - 200) / 4 = 1200 mm.
        values = dict(edition=edition, bar_size="25M", bar_count=5, available_vertical_development=900.0)
        values.update(changes)
        return build(**values)

    def test_25m_vertical_bar(self):
        # 25M, 2.5 db = 63.0. Cell 100, t 190, e 100, s 1200.
        # S304-14: dcs = min(cell/2 50, t/2 95, e 100, 2s/3 800) = 50 < 63:
        #   equation 1.15 x 1.0 x 400 x 500 / (50 x 4.47214) = 230000 / 223.607 = 1028.59 mm;
        #   clear cover 50 - 12.6 = 37.4 >= db, clear spacing 1174.8 >= 2 db: table
        #   0.45 x 400 x 25.2 / 4.47214 = 4536 / 4.47214 = 1014.28 mm -> ld = 1014.28 mm.
        # S304:24: dcs = min(t/2 95, e 100, 800) = 95 -> cap 63:
        #   equation 230000 / (63 x 4.47214) = 230000 / 281.745 = 816.34 mm;
        #   table 0.4 x 400 x 25.2 / 4.47214 = 4032 / 4.47214 = 901.58 mm -> ld = 816.34 mm.
        r14 = calculate_wall(self.wall("S304-14"))
        r24 = calculate_wall(self.wall("S304:24"))
        self.assertAlmostEqual(r14.detailing.vertical_development_required, 1014.28, places=2)
        self.assertAlmostEqual(r24.detailing.vertical_development_required, 816.34, places=2)
        # 900 mm available: short of 1014.3 (S304-14), enough for 816.3 (S304:24).
        self.assertEqual(status(r14, "ip.vertical_bar_development_at_critical_section"), "BLOCKED")
        self.assertEqual(status(r24, "ip.vertical_bar_development_at_critical_section"), "PASS")
        self.assertIn("outside masonry surface", r24.detailing.vertical_development_basis)
        self.assertIn("dcs = 95.00 mm", r24.detailing.vertical_development_basis)
        self.assertIn("dcs = 50.00 mm", r14.detailing.vertical_development_basis)

    def test_end_distance_still_counts_in_2024(self):
        # e = 50 mm: dcs = 50 in both editions (the wall end is an outside surface); equation 1028.59 mm.
        # S304-14 table 1014.28 mm (as above); S304:24 table 901.58 mm (cover 50 - 12.6 = 37.4 >= db).
        for edition, expected in (("S304-14", 1014.28), ("S304:24", 901.58)):
            result = calculate_wall(self.wall(edition, end_bar_distance=50.0))
            self.assertAlmostEqual(result.detailing.vertical_development_required, expected, places=2)

    def test_small_cell_15m(self):
        # 15M, 2.5 db = 40. Cell 60 mm.
        # S304-14: dcs = cell/2 = 30 < 40: equation 1.15 x 0.8 x 400 x 200 / (30 x 4.47214)
        #   = 73600 / 134.164 = 548.58 mm; cover 30 - 8 = 22 >= 16: table 0.45 x 0.8 x 400 x 16 / 4.47214
        #   = 2304 / 4.47214 = 515.19 mm -> 515.19 mm (audit, equation only: 548.58).
        # S304:24: dcs = 95 -> 40: 73600 / 178.885 = 411.44 mm (table 2048 / 4.47214 = 457.95).
        r14 = calculate_wall(self.wall("S304-14", bar_size="15M", least_clear_cell_dimension=60.0))
        r24 = calculate_wall(self.wall("S304:24", bar_size="15M", least_clear_cell_dimension=60.0))
        self.assertAlmostEqual(r14.detailing.vertical_development_required, 515.19, places=2)
        self.assertAlmostEqual(r24.detailing.vertical_development_required, 411.44, places=2)

    def test_no_change_when_2_5db_governs(self):
        # 15M in a 100 mm cell: cell/2 = 50 > 40, so both editions give 73600 / 178.885 = 411.44 mm.
        for edition in EDITIONS:
            result = calculate_wall(self.wall(edition, bar_size="15M"))
            self.assertAlmostEqual(result.detailing.vertical_development_required, 411.44, places=2)

    def test_25m_bond_beam_bar(self):
        # One 25M per bond beam at s = 600: 2s/3 = 400, k1 = 1.0 (300 mm or less of fresh grout, declared).
        # S304-14: dcs = min(50, 95, 400) = 50: equation 1028.59, table 1014.28 (cover 37.4, clear spacing
        #   574.8 >= 2 db) -> 1014.28 mm. S304:24: dcs = 95 -> 63: 816.34 (table 901.58) -> 816.34 mm.
        for edition, expected in (("S304-14", 1014.28), ("S304:24", 816.34)):
            result = calculate_wall(build(
                edition=edition, horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size="25M",
                horizontal_reinforcement_area=500.0, horizontal_reinforcement_spacing=600.0,
                bond_beam_anchorage="mechanical", bars_per_bond_beam=1, horizontal_continuity_confirmed=True))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2)

    def test_unreinforced_dowel_25m(self):
        # Unreinforced-wall base dowels (G4, B3): equation only (dowel spacing not entered).
        # S304-14 dcs = min(50, 95) = 50 -> 1028.59 mm; S304:24 dcs = 95 -> 63 -> 816.34 mm.
        for edition, expected in (("S304-14", 1028.59), ("S304:24", 816.34)):
            result = calculate_wall(build(edition=edition, wall_type="Unreinforced masonry", bar_count=0,
                                          urm_dowel_count=2, bar_size="25M"))
            self.assertAlmostEqual(result.detailing.vertical_development_required, expected, places=2)


def bond_beam(edition="S304-14", **changes):
    """One 15M per bond beam at s = 200 mm, mechanical end anchorage, continuous, k1 = 1.0 declared."""
    values = dict(edition=edition, horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size="15M",
                  horizontal_reinforcement_area=200.0, horizontal_reinforcement_spacing=200.0,
                  bond_beam_anchorage="mechanical", bars_per_bond_beam=1, horizontal_continuity_confirmed=True)
    values.update(changes)
    return build(**values)


class EpoxyCoatedBondBeamBars(unittest.TestCase):
    """A7, ER-3, ND-M5, OP10: coating factor k2 of the bond-beam bars (S304-14 12.4.2.5(b), PDF p100; S304:24
    13.4.2.5 b), PDF p116): 1.5 with clear cover < 3 db or clear spacing < 6 db, 1.2 for other epoxy-coated
    bars; k1 k2 need not exceed 1.7. The clear cover is taken to the same surface as dcs (register I-12):
    S304-14 cell face, (cell - db) / 2; S304:24 outside masonry surface, t/2 - db/2 (ER-3 verifier).
    Clear spacing = s - db. PR #1 had k2 = 1.0 for bond-beam bars."""

    def test_15m(self):
        # S304-14: clear cover (100 - 16)/2 = 42 < 3 db = 48 -> k2 = 1.5. dcs + Ktr = 2.5 db = 40.
        #   ld = 1.15 x 1.5 x 0.8 x 400 x 200 / (40 x 4.47214) = 110400 / 178.885 = 617.15 mm
        #   (table 0.45 x 1.2 x 400 x 16 / 4.47214 = 772.78, not lower).
        # S304:24: clear cover 95 - 8 = 87 >= 48 and clear spacing 200 - 16 = 184 >= 6 db = 96 -> k2 = 1.2:
        #   ld = 88320 / 178.885 = 493.72 mm (table 0.4 x 0.96 x 6400 / 4.47214 = 549.54, not lower).
        #   (The audit took the cell-face cover in both editions: 617.16.)
        # Uncoated: 73600 / 178.885 = 411.44 mm.
        for edition, expected, k2 in (("S304-14", 617.15, "k2 = 1.5"), ("S304:24", 493.72, "k2 = 1.2")):
            coated = calculate_wall(bond_beam(edition, epoxy_coated_horizontal_bars=True))
            plain = calculate_wall(bond_beam(edition))
            self.assertAlmostEqual(coated.detailing.horizontal_development_required, expected, places=2)
            self.assertAlmostEqual(plain.detailing.horizontal_development_required, 411.44, places=2)
            self.assertIn(k2, trace(coated, "horizontal ld").equation)
            self.assertIn("epoxy coated", trace(coated, "horizontal ld").equation)

    def test_10m_gets_1_2(self):
        # 10M: S304-14 clear cover (100 - 11.3)/2 = 44.35 >= 3 db = 33.9 (S304:24 95 - 5.65 = 89.35);
        # clear spacing 200 - 11.3 = 188.7 >= 6 db = 67.8 -> k2 = 1.2 in both.
        # dcs + Ktr = 2.5 db = 28.25. ld = 1.15 x 1.2 x 0.8 x 400 x 100 / (28.25 x 4.47214)
        # = 44160 / 126.338 = 349.54 mm (tables 436.62 / 388.10 not lower); uncoated 36800 / 126.338
        # = 291.28 -> 300 mm.
        for edition in EDITIONS:
            coated = calculate_wall(bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0,
                                              epoxy_coated_horizontal_bars=True))
            plain = calculate_wall(bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0))
            self.assertAlmostEqual(coated.detailing.horizontal_development_required, 349.54, places=2)
            self.assertAlmostEqual(plain.detailing.horizontal_development_required, 300.0, places=6)

    def test_small_cell_cover_10m(self):
        # Cell 70: S304-14 clear cover (70 - 11.3)/2 = 29.35 < 33.9 -> k2 = 1.5; dcs = min(35, 95, 133.3)
        #   = 35 > 28.25, so 28.25 governs: ld = 1.15 x 1.5 x 0.8 x 40000 / 126.338 = 55200 / 126.338
        #   = 436.92 mm (table 0.45 x 1.2 x 400 x 11.3 / 4.47214 = 545.78, not lower).
        # S304:24: the cover is to the outside surface, 95 - 5.65 = 89.35 >= 33.9 -> k2 = 1.2 -> 349.54 mm.
        for edition, expected in (("S304-14", 436.92), ("S304:24", 349.54)):
            result = calculate_wall(bond_beam(edition, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0,
                                              least_clear_cell_dimension=70.0, epoxy_coated_horizontal_bars=True))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2)

    def test_close_spacing_gets_1_5(self):
        # 240 mm unit (tf 38.6, hollow core 162.8) with a 150 mm cell: S304-14 clear cover (150 - 16)/2 = 67
        # and S304:24 120 - 8 = 112, both >= 3 db = 48, so the spacing decides. s = 100: clear spacing
        # 100 - 16 = 84 < 6 db = 96 -> k2 = 1.5; s = 200: 184 >= 96 -> k2 = 1.2. dcs: S304-14 min(75, 120,
        # 66.7), S304:24 min(120, 66.7), both > 40, so 40 governs.
        # ld = 110400 / 178.885 = 617.15 mm; 1.2: 88320 / 178.885 = 493.72 mm (tables not lower).
        for edition in EDITIONS:
            close = calculate_wall(bond_beam(edition, thickness=240.0, least_clear_cell_dimension=150.0,
                                             horizontal_reinforcement_spacing=100.0, epoxy_coated_horizontal_bars=True))
            wide = calculate_wall(bond_beam(edition, thickness=240.0, least_clear_cell_dimension=150.0,
                                            epoxy_coated_horizontal_bars=True))
            self.assertAlmostEqual(close.detailing.horizontal_development_required, 617.15, places=2)
            self.assertAlmostEqual(wide.detailing.horizontal_development_required, 493.72, places=2)

    def test_top_bar_product_capped_at_1_7(self):
        # S304-14: k1 = 1.3, k2 = 1.5: k1 k2 = 1.95 -> 1.7.
        #   ld = 1.15 x 1.7 x 0.8 x 400 x 200 / 178.885 = 125120 / 178.885 = 699.44 mm (table 875.83;
        #   the audit comment rounded to 699.45).
        # S304:24: k2 = 1.2: k1 k2 = 1.56. ld = 114816 / 178.885 = 641.84 mm (table 714.41).
        for edition, expected in (("S304-14", 699.44), ("S304:24", 641.84)):
            result = calculate_wall(bond_beam(edition, horizontal_top_bar=True, epoxy_coated_horizontal_bars=True))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2)
        capped = calculate_wall(bond_beam(horizontal_top_bar=True, epoxy_coated_horizontal_bars=True))
        self.assertIn("k1 k2 = 1.7 (capped at 1.7)", capped.detailing.horizontal_development_basis)

    def test_coating_flags_are_independent(self):
        # The vertical-bar box does not change the bond-beam ld and vice versa (S304-14).
        vertical_only = calculate_wall(bond_beam(epoxy_coated_vertical_bars=True))
        horizontal_only = calculate_wall(bond_beam(epoxy_coated_horizontal_bars=True))
        self.assertAlmostEqual(vertical_only.detailing.horizontal_development_required, 411.44, places=2)
        self.assertAlmostEqual(horizontal_only.detailing.vertical_development_required, 411.44, places=2)
        # Vertical 15M, s = 1200: cover 50 - 8 = 42 < 48 -> k2 = 1.5 -> 617.15 mm.
        self.assertAlmostEqual(vertical_only.detailing.vertical_development_required, 617.15, places=2)

    def test_development_check_uses_the_coated_length(self):
        # Stack pattern (head-joint steel keeps its ld, ERV-1), 600 mm available: 411.4 passes, 617.2 fails;
        # the shortfall blocks and removes the steel credit.
        plain = calculate_wall(bond_beam(bond_pattern="Stack pattern"))
        coated = calculate_wall(bond_beam(bond_pattern="Stack pattern", epoxy_coated_horizontal_bars=True))
        self.assertEqual(status(plain, "ip.bond_beam_bar_development"), "PASS")
        self.assertEqual(status(coated, "ip.bond_beam_bar_development"), "BLOCKED")
        self.assertGreater(plain.shear.steel_resistance, 0.0)
        self.assertEqual(coated.shear.steel_resistance, 0.0)

    def test_input_is_validated(self):
        with self.assertRaises(CalculationError):
            calculate_wall(bond_beam(epoxy_coated_horizontal_bars="yes"))


class BondBeamBarGroup(unittest.TestCase):
    """ERV-2: two or more bars in one bond beam sit side by side across the wall, so the outer bar is
    (n - 1) pitch / 2 off the centreline and that much nearer the masonry surface; dcs and the clear cover
    are taken to that bar (S304-14: min(cell/2, t/2) - offset; S304:24: t/2 - offset). PR #1 took the bars
    as centred. Two 15M per beam, cell 100, t 190, f'gr 20, k1 = 1.0, k3 = 0.8; pitch = clear + 16."""

    def wall(self, edition, clear, **changes):
        return bond_beam(edition, horizontal_reinforcement_area=400.0, bars_per_bond_beam=2,
                         bond_beam_bar_clear_spacing=float(clear), **changes)

    def test_s304_14_outer_bar_surface(self):
        # clear 25: pitch 41, offset 20.5, surface 50 - 20.5 = 29.5, 2s/3 = 27.33 -> dcs 27.33 < 40;
        #   cover 21.5 >= 16, clear spacing 25 in [1.4 db, 2 db) -> table 0.6 x 0.8 x 400 x 16 / 4.47214
        #   = 686.93; equation 73600 / (27.333 x 4.47214) = 73600 / 122.239 = 602.10 mm (as PR #1).
        # clear 30: pitch 46, offset 23, surface 27 < 2s/3 30.67 -> dcs 27; cover 19 >= 16, table 686.93;
        #   equation 73600 / (27 x 4.47214) = 73600 / 120.748 = 609.54 mm (PR #1 536.66).
        # clear 40: pitch 56, offset 28, surface 22 -> dcs 22; cover 14 < db: no table;
        #   73600 / (22 x 4.47214) = 73600 / 98.387 = 748.07 mm (PR #1 440.82).
        # clear 50: pitch 66, offset 33, surface 17 -> dcs 17; cover 9 < db;
        #   73600 / (17 x 4.47214) = 73600 / 76.026 = 968.09 mm (PR #1 411.44).
        for clear, expected in ((25, 602.10), (30, 609.54), (40, 748.07), (50, 968.09)):
            result = calculate_wall(self.wall("S304-14", clear))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2, msg=clear)
            self.assertEqual(status(result, "ip.bond_beam_bar_group_fit"), "PASS")

    def test_s304_24_unchanged(self):
        # t/2 = 95 leaves the outer bar far from the surface: 2s/3 or 2.5 db governs, as in PR #1.
        # clear 25: dcs = min(74.5, 27.33) = 27.33 -> 602.10. clear 30: dcs = min(72, 30.67) = 30.67:
        #   73600 / 137.145 = 536.66 (table 0.6: 686.93). clear 40: dcs = min(67, 37.33) = 37.33:
        #   73600 / 166.960 = 440.82 (table 0.4, clear >= 2 db: 2048 / 4.47214 = 457.95).
        # clear 50: dcs = min(62, 44) -> 40 cap: 411.44 mm.
        for clear, expected in ((25, 602.10), (30, 536.66), (40, 440.82), (50, 411.44)):
            result = calculate_wall(self.wall("S304:24", clear))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2, msg=clear)

    def test_group_wider_than_the_cell_is_blocked(self):
        # clear 70: group width (2 - 1)(70 + 16) + 16 = 102 mm > least clear cell 100 mm: the bars do not
        # fit; no ld and no credit even with the declared mechanical anchorage of running bond.
        for edition in EDITIONS:
            result = calculate_wall(self.wall(edition, 70, factored_shear=250.0))
            self.assertEqual(status(result, "ip.bond_beam_bar_group_fit"), "BLOCKED")
            # G6 review: the clauses, not "Reinforcement layout".
            self.assertEqual(check_by_id(result, "ip.bond_beam_bar_group_fit").clause,
                             "12.1.1(c); 12.4.2.3" if edition == "S304-14" else "13.1.1 c); 13.4.2.3")
            self.assertAlmostEqual(check_by_id(result, "ip.bond_beam_bar_group_fit").demand, 102.0, places=6)
            self.assertIsNone(result.detailing.horizontal_development_required)
            self.assertEqual(result.shear.steel_resistance, 0.0)
            fits = calculate_wall(self.wall(edition, 68, factored_shear=250.0))  # 84 + 16 = 100 mm: fits
            self.assertEqual(status(fits, "ip.bond_beam_bar_group_fit"), "PASS")
            self.assertGreater(fits.shear.steel_resistance, 0.0)

    def test_one_bar_has_no_group_item(self):
        self.assertFalse(has_check(calculate_wall(bond_beam()), "ip.bond_beam_bar_group_fit"))


class BarLocationFactorText(unittest.TestCase):
    """UI-6: k1 of the bond-beam bars (12.4.2.5(a) / 13.4.2.5 a)) has three states; the undeclared one uses
    1.3 and says so, and no k1 text is printed without bond-beam bars."""

    def test_three_states(self):
        # 15M, dcs + Ktr = 40: k1 = 1.3: 1.15 x 1.3 x 0.8 x 400 x 200 / 178.885 = 95680 / 178.885 = 534.87 mm;
        # k1 = 1.0: 411.44 mm.
        for value, expected, text in ((None, 534.87, "not declared: 1.3 used"),
                                      (True, 534.87, "declared: more than 300 mm"),
                                      (False, 411.44, "declared: 300 mm or less")):
            result = calculate_wall(bond_beam(horizontal_top_bar=value))
            self.assertAlmostEqual(result.detailing.horizontal_development_required, expected, places=2)
            self.assertIn(text, trace(result, "horizontal ld").equation)
        undeclared = trace(calculate_wall(bond_beam(horizontal_top_bar=None)), "horizontal ld").equation
        self.assertNotIn("(declared", undeclared)

    def test_no_k1_text_without_bond_beams(self):
        for wall in (build(), build(horizontal_reinforcement_type="Joint reinforcement",
                                     horizontal_reinforcement_area=21.0, provided_wire_lap=390.0)):
            self.assertNotIn("k1 = 1.3 (", trace(calculate_wall(wall), "horizontal ld").equation)
            self.assertNotIn("register I-16", trace(calculate_wall(wall), "horizontal ld").equation)

    def test_input_is_validated(self):
        with self.assertRaises(CalculationError):
            calculate_wall(bond_beam(horizontal_top_bar=1))


def tied(edition="S304-14", **changes):
    """Default wall (5000 x 5000 x 190, 5-15M at s = 1200) with tied compression steel credited: 3.65 mm
    ties at 150 mm <= min(16 db, 48 x 3.65 = 175.2, t = 190) (12.2.1 / 13.2.1), arrangement confirmed."""
    values = dict(edition=edition, compression_reinforcement_tied=True, tie_arrangement_confirmed=True,
                  tie_diameter=3.65, tie_spacing=150.0)
    values.update(changes)
    return build(**values)


class CompressionDevelopmentAndLap(unittest.TestCase):
    """A8, ER-10: where tied compression steel is credited, the bars are also developed in compression
    (S304-14 12.4.1.1 PDF p98, 12.4.3.1-12.4.3.2 PDF p100; S304:24 13.4.1.1 PDF p115, 13.4.3.1-13.4.3.2
    PDF p116): ld = max(0.24 db fy / sqrt(f'gr), 0.044 db fy, 200 mm); and spliced in compression
    (S304-14 12.5.5.1 / 12.5.5.4, PDF p105; S304:24 13.5.5.1 PDF p122 / 13.5.5.4 PDF p123):
    max(0.073 fy db, 300) for fy <= 400, x 0.83 where the tie legs perpendicular to t give 0.0015 t s.
    PR #1 had the compression lap without the 0.83 factor and no compression ld. The tension ld keeps its
    PR #1 meaning (vertical_development_required, which sets kdev); the compression ld is its own item."""

    def test_20m_compression_development_at_high_grout_strength(self):
        # 20M, f'gr 50, fy 400. Tension: dcs = min(50, 95, 100) = 50 > 2.5 db = 48.75:
        #   1.15 x 0.8 x 400 x 300 / (48.75 x 7.07107) = 110400 / 344.715 = 320.26 mm (table
        #   0.45 x 0.8 x 400 x 19.5 / 7.07107 = 397.11, not lower).
        # Compression: max(0.24 x 19.5 x 400 / 7.07107 = 264.74, 0.044 x 19.5 x 400 = 343.2, 200) = 343.2 mm.
        # Available 330 mm: tension passes, compression fails.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, bar_size="20M", in_situ_grout_strength=50.0,
                                         available_vertical_development=330.0))
            # G7 review: the duplicate key vertical_tension_development is gone; vertical_development_required
            # is the tension ld.
            self.assertFalse(hasattr(result.detailing, "vertical_tension_development"))
            self.assertAlmostEqual(result.detailing.vertical_development_required, 320.26, places=2)
            self.assertAlmostEqual(result.detailing.vertical_compression_development, 343.2, places=6)
            self.assertEqual(status(result, "ip.vertical_bar_development_at_critical_section"), "PASS")
            self.assertEqual(status(result, "ip.vertical_bar_compression_development"), "BLOCKED")
            self.assertEqual(check_by_id(result, "ip.vertical_bar_compression_development").clause,
                             "12.4.1.1 / 12.4.3" if edition == "S304-14" else "13.4.1.1 / 13.4.3")
            self.assertEqual(trace(result, "vertical ld (compression)").value, "343.200")
            untied = calculate_wall(tied(edition, bar_size="20M", in_situ_grout_strength=50.0,
                                         available_vertical_development=330.0, compression_reinforcement_tied=False))
            self.assertIsNone(untied.detailing.vertical_compression_development)
            self.assertFalse(has_check(untied, "ip.vertical_bar_compression_development"))
            self.assertAlmostEqual(untied.detailing.vertical_development_required, 320.26, places=2)

    def test_15m_compression_development_at_20_mpa(self):
        # 15M, f'gr 20: max(0.24 x 16 x 400 / 4.47214 = 1536 / 4.47214 = 343.46, 0.044 x 16 x 400 = 281.6)
        # = 343.46 mm <= 1200 available; tension ld 411.44 mm.
        result = calculate_wall(tied())
        self.assertAlmostEqual(result.detailing.vertical_compression_development, 343.46, places=2)
        self.assertAlmostEqual(result.detailing.vertical_development_required, 411.44, places=2)
        self.assertEqual(status(result, "ip.vertical_bar_compression_development"), "PASS")

    def test_200_mm_floor_on_compression_development(self):
        # 10M, fy 300, f'gr 20: max(0.24 x 11.3 x 300 / 4.47214 = 813.6 / 4.47214 = 181.93,
        # 0.044 x 11.3 x 300 = 149.16) = 181.93 < 200 -> 200 mm (12.4.3.1 / 13.4.3.1).
        # Tension: 1.15 x 0.8 x 300 x 100 / (28.25 x 4.47214) = 27600 / 126.338 = 218.46 -> 300 mm.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, bar_size="10M", fy=300.0))
            self.assertAlmostEqual(result.detailing.vertical_compression_development, 200.0, places=6)
            self.assertAlmostEqual(result.detailing.vertical_development_required, 300.0, places=6)

    def test_ties_just_short_of_0_0015_t_s(self):
        # 4.8 mm ties at 150, two legs perpendicular to t: 2 x pi x 4.8^2 / 4 = 36.19 mm2 < 0.0015 x 190 x 150
        # = 42.75 mm2 -> no 0.83: compression lap stays max(0.073 x 400 x 16 = 467.2, 300) = 467.2 mm.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, tie_diameter=4.8, tie_legs_perpendicular_to_t=2,
                                         splice_present=True, splice_class="A", class_a_splice_confirmed=True,
                                         provided_lap_length=450.0))
            self.assertFalse(result.detailing.compression_lap_confined)
            self.assertAlmostEqual(result.detailing.compression_lap_required, 467.2, places=6)
            self.assertIn("2 tie legs = 36.2 mm2 < 0.0015 t s = 42.8 mm2",
                          check_by_id(result, "ip.compression_lap_splice").detail)

    def test_class_a_lap_fails_compression_lap(self):
        # 15M Class A, f'gr 20: tension lap = max(300, 1.0 x 411.44) = 411.44 mm.
        # Compression lap = max(0.073 x 400 x 16 = 467.2, 300) = 467.2 mm; two 3.65 mm legs:
        # 2 x 10.46 = 20.93 mm2 < 42.75 mm2, no 0.83. Provided 450: tension passes, compression fails.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, tie_legs_perpendicular_to_t=2, splice_present=True,
                                         splice_class="A", class_a_splice_confirmed=True, provided_lap_length=450.0))
            self.assertAlmostEqual(result.detailing.tension_lap_required, 411.44, places=2)
            self.assertAlmostEqual(result.detailing.compression_lap_required, 467.2, places=6)
            self.assertFalse(result.detailing.compression_lap_confined)
            self.assertAlmostEqual(result.detailing.lap_required, 467.2, places=6)
            self.assertEqual(status(result, "ip.class_tension_lap_splice"), "PASS")
            self.assertEqual(check_by_id(result, "ip.class_tension_lap_splice").clause,
                             "12.5.4.2" if edition == "S304-14" else "13.5.4.2")
            self.assertEqual(status(result, "ip.compression_lap_splice"), "BLOCKED")
            self.assertEqual(check_by_id(result, "ip.compression_lap_splice").clause,
                             "12.5.5.1 / 12.5.5.4" if edition == "S304-14" else "13.5.5.1 / 13.5.5.4")
            self.assertIn("no 0.83 factor", check_by_id(result, "ip.compression_lap_splice").detail)

    def test_class_b_lap_at_30_mpa_fails_compression_lap(self):
        # 15M Class B, f'gr 30: tension ld = 73600 / (40 x 5.47723) = 73600 / 219.089 = 335.94 mm (table
        # 2304 / 5.47723 = 420.65, not lower); Class B = 1.3 x 335.94 = 436.72 mm < compression lap 467.2 mm.
        result = calculate_wall(tied(in_situ_grout_strength=30.0, splice_present=True, provided_lap_length=450.0))
        self.assertAlmostEqual(result.detailing.tension_lap_required, 436.72, places=2)
        self.assertAlmostEqual(result.detailing.lap_required, 467.2, places=6)
        self.assertEqual(status(result, "ip.class_tension_lap_splice"), "PASS")
        self.assertEqual(status(result, "ip.compression_lap_splice"), "BLOCKED")

    def test_same_cell_limit_follows_the_governing_lap(self):
        # G9 (A11; deferred from G6): 12.5.2.2 (S304-14 PDF p104) / 13.5.2.2 (S304:24 PDF p121): non-contact
        # lapped bars in one cell, not more than min(lap / 5, 150) apart, with the governing required lap.
        # Class A tension lap 411.44 mm; tied, so the compression lap max(0.073 x 400 x 16, 300) = 467.2 mm
        # governs: min(467.2 / 5, 150) = min(93.44, 150) = 93 mm.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, splice_present=True, splice_class="A",
                                         class_a_splice_confirmed=True, provided_lap_length=500.0))
            self.assertAlmostEqual(result.detailing.lap_required, 467.2, places=6)
            item = check_by_id(result, "ip.lapped_bars_same_cell")
            self.assertIn("= 93 mm apart", item.detail)
            self.assertAlmostEqual(item.limit, 93.44, places=6)
            self.assertEqual(status(result, "ip.lapped_bars_same_cell"), "BLOCKED")
            self.assertEqual(item.clause, "12.5.2.2" if edition == "S304-14" else "13.5.2.2")

    def test_confining_ties_allow_0_83(self):
        # 6 mm ties at 100 mm (<= min(16 x 16 = 256, 48 x 6 = 288, 190)), two legs: 2 x 28.274 = 56.55 mm2
        # >= 0.0015 x 190 x 100 = 28.5 mm2 -> 0.83 x 467.2 = 387.776 mm. The Class A tension lap 411.44 governs.
        result = calculate_wall(tied(tie_diameter=6.0, tie_spacing=100.0, tie_legs_perpendicular_to_t=2,
                                     splice_present=True, splice_class="A", class_a_splice_confirmed=True,
                                     provided_lap_length=420.0))
        self.assertAlmostEqual(result.detailing.compression_lap_required, 387.776, places=3)
        self.assertTrue(result.detailing.compression_lap_confined)
        self.assertAlmostEqual(result.detailing.lap_required, 411.44, places=2)
        self.assertEqual(status(result, "ip.compression_lap_splice"), "PASS")
        self.assertIn("x 0.83 = 387.8 mm", trace(result, "lap required").equation)

    def test_tie_legs_must_be_entered(self):
        # ER-10 (verifier): the number of legs perpendicular to t is asked for, not assumed to be two.
        # Same 6 mm ties at 100: not entered -> no factor, 467.2 mm; one leg 28.27 mm2 < 28.5 mm2 -> 467.2 mm;
        # two legs -> 387.776 mm.
        common = dict(tie_diameter=6.0, tie_spacing=100.0, splice_present=True, splice_class="A",
                      class_a_splice_confirmed=True, provided_lap_length=420.0)
        for legs, expected, confined in ((None, 467.2, False), (1, 467.2, False), (2, 387.776, True)):
            result = calculate_wall(tied(tie_legs_perpendicular_to_t=legs, **common))
            self.assertAlmostEqual(result.detailing.compression_lap_required, expected, places=3, msg=legs)
            self.assertIs(result.detailing.compression_lap_confined, confined)
        missing = calculate_wall(tied(**common))
        self.assertIn("tie legs perpendicular to t not entered", check_by_id(missing, "ip.compression_lap_splice").detail)
        for bad in (-1, 1.5, True):
            with self.assertRaises(CalculationError):
                calculate_wall(tied(tie_legs_perpendicular_to_t=bad))

    def test_0_83_applies_to_the_printed_12_5_5_1_length(self):
        # 10M: max(0.073 x 400 x 11.3 = 329.96, 300) = 329.96 mm; x 0.83 = 273.867 mm (as printed, the factor
        # multiplies the 12.5.5.1 / 13.5.5.1 length). The Class A tension lap max(300, 300) = 300 mm governs.
        result = calculate_wall(tied(bar_size="10M", tie_diameter=6.0, tie_spacing=100.0,
                                     tie_legs_perpendicular_to_t=2, splice_present=True, splice_class="A",
                                     class_a_splice_confirmed=True))
        self.assertAlmostEqual(result.detailing.compression_lap_required, 273.867, places=3)
        self.assertAlmostEqual(result.detailing.lap_required, 300.0, places=6)

    def test_uncredited_ties_add_no_compression_rules(self):
        # Ties not confirmed: compression steel is not credited, so only the tension ld and lap apply.
        result = calculate_wall(tied(tie_arrangement_confirmed=False, splice_present=True, splice_class="A",
                                     class_a_splice_confirmed=True, provided_lap_length=450.0))
        self.assertIsNone(result.detailing.compression_lap_required)
        self.assertIsNone(result.detailing.vertical_compression_development)
        self.assertAlmostEqual(result.detailing.lap_required, 411.44, places=2)
        self.assertFalse(has_check(result, "ip.compression_lap_splice"))
        self.assertFalse(has_check(result, "ip.vertical_bar_compression_development"))


def wire(edition="S304-14", **changes):
    """Two 3.65 mm wires (Av = 2 x 10.46 = 20.9 mm2) every 200 mm, fy 485, Type S mortar, continuous, with a
    390 mm splice lap entered (the Class B lap of the deformed wire, worked in JointWireClassBLap)."""
    values = dict(edition=edition, horizontal_reinforcement_type="Joint reinforcement",
                  horizontal_reinforcement_area=21.0, horizontal_reinforcement_spacing=200.0, horizontal_fy=485.0,
                  horizontal_continuity_confirmed=True, provided_wire_lap=390.0)
    values.update(changes)
    return build(**values)


class JointWireYieldStrength(unittest.TestCase):
    """A9, ND-M2: S304-14 5.5 (PDF p47) / S304:24 6.5 (PDF p54): fy of reinforcing wire as specified in CSA
    G30.3; the Note gives 485 MPa. A larger design value fails the check (PR #1 had no limit)."""

    def test_limit_is_485_mpa_in_both_editions(self):
        for edition in EDITIONS:
            for fy, expected in ((400.0, "PASS"), (485.0, "PASS"), (485.5, "BLOCKED"), (486.0, "BLOCKED"),
                                 (600.0, "BLOCKED")):
                result = calculate_wall(wire(edition, horizontal_fy=fy))
                self.assertEqual(status(result, "ip.joint_reinforcement_yield_strength"), expected, (edition, fy))
            item = check_by_id(result, "ip.joint_reinforcement_yield_strength")
            self.assertEqual(item.clause, "5.5" if edition == "S304-14" else "6.5")
            self.assertEqual((item.demand, item.limit), (600.0, 485.0))
            self.assertEqual(check(result, "Joint-reinforcement yield strength").check_id,
                             "ip.joint_reinforcement_yield_strength")

    def test_unreinforced_walls_and_bond_beams(self):
        # Material rule for any reinforcing wire (unreinforced running bond and stack pattern too).
        for pattern in ("Running bond", "Stack pattern"):
            result = calculate_wall(wire(wall_type="Unreinforced masonry", bar_count=0, bond_pattern=pattern,
                                         horizontal_fy=600.0, horizontal_reinforcement_spacing=400.0))
            self.assertEqual(status(result, "ip.joint_reinforcement_yield_strength"), "BLOCKED", pattern)
        # Bond-beam bars are not wire: no wire check (their fy above 400 is an input error).
        self.assertFalse(has_check(calculate_wall(bond_beam()), "ip.joint_reinforcement_yield_strength"))


class JointWireClassBLap(unittest.TestCase):
    """A10, ER-2: wire counts as horizontal reinforcement only where continuous and spliced with a Class B
    lap (S304-14 10.15.3 PDF p85 / S304:24 11.15.3 PDF p102): lap >= max(300, 1.3 ld) (12.5.4.2 PDF p105 /
    13.5.4.2 PDF p122). ld by 12.4.2.3 / 13.4.2.3 with f'gr = 10 MPa for Type S mortar (12.4.1.3 / 13.4.1.3),
    k3 = 0.8, ld >= 300 mm (12.4.2.1 / 13.4.2.1); smooth wire 2.0 x (12.4.2.2 PDF p99 / 13.4.2.2 PDF p115).
    The side wires lie on the face shells: dcs = min(tf/2, 2(t - tf)/3), clear cover tf/2 - db/2 and clear
    spacing t - tf - db, so the table route applies as for bars (P2).

    3.65 mm wire, fy 485, tf 36.2: Ab = pi x 3.65^2 / 4 = 10.4635 mm2; dcs = min(18.1, 2 x 153.8 / 3 = 102.5)
    = 18.1 > 2.5 db = 9.125, so 9.125 governs. Equation 1.15 x 0.8 x 485 x 10.4635 / (9.125 x 3.16228)
    = 4668.8 / 28.856 = 161.80 mm; table (cover 16.275 >= db, clear spacing 150.15 >= 2 db) 0.45 x 0.8 x 485
    x 3.65 / 3.16228 = 201.53 (S304-14) / 0.4: 179.14 (S304:24). ld = max(161.80, 300) = 300 mm; Class B lap
    = 1.3 x 300 = 390 mm; smooth: 2 x 300 = 600 -> 780 mm.
    """

    # Vf = 250 kN > Vr without horizontal steel (S304-14 233.96 kN, S304:24 30.79 kN), so the wire is
    # required for in-plane shear.
    REQUIRED = dict(factored_shear=250.0)

    def test_deformed_and_smooth_lap_lengths(self):
        for edition in EDITIONS:
            deformed = calculate_wall(wire(edition))
            smooth = calculate_wall(wire(edition, joint_wire_deformed=False))
            self.assertAlmostEqual(deformed.detailing.joint_wire_development, 300.0, places=6)
            self.assertAlmostEqual(deformed.detailing.joint_wire_lap_required, 390.0, places=6)
            self.assertAlmostEqual(smooth.detailing.joint_wire_development, 600.0, places=6)
            self.assertAlmostEqual(smooth.detailing.joint_wire_lap_required, 780.0, places=6)
            self.assertEqual(trace(deformed, "joint-wire lap").value, "390.000")
            self.assertIn("deformed (knurled) wire", trace(deformed, "joint-wire lap").equation)
            self.assertIn("smooth wire: 2.0 x the deformed-wire ld", smooth.detailing.horizontal_development_basis)
            self.assertIn("161.8", deformed.detailing.horizontal_development_basis)

    def test_thin_face_shell_and_the_300_mm_floor(self):
        # 5.0 mm wire (Ab = pi x 25 / 4 = 19.635 mm2), tf = 16: dcs = min(8, 2 x 174 / 3 = 116) = 8 < 12.5.
        # Equation 1.15 x 0.8 x 485 x 19.635 / (8 x 3.16228) = 8761.1 / 25.298 = 346.31 mm; cover 8 - 2.5 = 5.5
        # >= db and clear spacing 174 - 5 = 169 >= 2 db, so the table route (12.4.1.3 / 13.4.1.3 name 12.4.2.4
        # / 13.4.2.4 for wire) gives 0.45 x 0.8 x 485 x 5 / 3.16228 = 276.07 (S304-14) / 0.4: 245.39 (S304:24)
        # -> 300 mm floor; lap 390 mm. (The audit used the equation only: 346.31 / 450.21; deviation.)
        for edition in EDITIONS:
            result = calculate_wall(wire(edition, joint_wire_diameter=5.0, horizontal_reinforcement_area=40.0,
                                         face_shell_thickness=16.0, **self.REQUIRED))
            self.assertAlmostEqual(result.detailing.joint_wire_development, 300.0, places=6)
            self.assertAlmostEqual(result.detailing.joint_wire_lap_required, 390.0, places=6)

    def test_lap_above_the_300_mm_floor(self):
        # Type N mortar with a declared in-mortar f'gr of 5 MPa, 5.0 mm wire, tf 36.2: dcs = min(18.1, 102.5)
        # -> 2.5 db = 12.5. Equation 8761.1 / (12.5 x 2.23607) = 8761.1 / 27.951 = 313.45 mm; table 0.45 x 0.8
        # x 485 x 5 / 2.23607 = 390.42 (S304-14) / 0.4: 347.04 (S304:24), not lower -> ld = 313.45 mm;
        # lap = 1.3 x 313.45 = 407.48 mm: 400 mm blocks, 408 mm passes.
        for edition in EDITIONS:
            values = dict(mortar_type="Type N", joint_reinforcement_fgr=5.0, joint_wire_diameter=5.0,
                          horizontal_reinforcement_area=40.0, **self.REQUIRED)
            short = calculate_wall(wire(edition, provided_wire_lap=400.0, **values))
            self.assertAlmostEqual(short.detailing.joint_wire_development, 313.45, places=2)
            self.assertAlmostEqual(short.detailing.joint_wire_lap_required, 407.48, places=2)
            self.assertEqual(status(short, "ip.joint_reinforcement_class_b_lap"), "BLOCKED")
            self.assertEqual(short.shear.steel_resistance, 0.0)
            ok = calculate_wall(wire(edition, provided_wire_lap=408.0, **values))
            self.assertEqual(status(ok, "ip.joint_reinforcement_class_b_lap"), "PASS")

    def test_thin_face_shell_sets_dcs_above_the_floor(self):
        # G6 review: pins dcs = min(tf/2, 2(t - tf)/3) (S304-14 12.4.2.3 PDF p99; S304:24 13.4.2.3 PDF p115).
        # Type N mortar, declared in-mortar f'gr 5 MPa, 5.0 mm deformed wire (Ab = pi x 25 / 4 = 19.635 mm2),
        # fy 485, declared tf = 22 mm (< 5 db = 25): dcs = min(22/2 = 11, 2 x (190 - 22) / 3 = 112) = 11 mm
        # < 2.5 db = 12.5. Equation 1.15 x 0.8 x 485 x 19.635 / (11 x 2.23607) = 8761.12 / 24.5967 = 356.19 mm;
        # clear cover 11 - 2.5 = 8.5 >= db and clear spacing 168 - 5 = 163 >= 2 db: table 0.45 x 0.8 x 485 x 5 /
        # 2.23607 = 390.42 (S304-14, equation governs) / 0.4 x ... = 776 / 2.23607 = 347.04 (S304:24, table
        # governs). ld: S304-14 356.19 mm, lap 1.3 x 356.19 = 463.05 mm; S304:24 347.04 mm, lap 451.15 mm.
        # The 2.5 db cap in place of tf/2, or the no-face-shell route, gives 8761.12 / 27.951 = 313.45 mm in
        # both editions (lap 407.48), so either change fails here.
        values = dict(mortar_type="Type N", joint_reinforcement_fgr=5.0, joint_wire_diameter=5.0,
                      horizontal_reinforcement_area=40.0, face_shell_thickness=22.0, **self.REQUIRED)
        for edition, ld, lap in (("S304-14", 356.190, 463.047), ("S304:24", 347.038, 451.149)):
            result = calculate_wall(wire(edition, provided_wire_lap=470.0, **values))
            self.assertAlmostEqual(result.detailing.joint_wire_development, ld, places=3)
            self.assertAlmostEqual(result.detailing.joint_wire_lap_required, lap, places=3)
            self.assertIn("dcs = 11.00 mm", result.detailing.horizontal_development_basis)
            self.assertIn("with tf = 22 mm (declared mortar-bedded face shell)",
                          result.detailing.horizontal_development_basis)
            self.assertEqual(status(result, "ip.joint_reinforcement_class_b_lap"), "PASS")

    def test_short_or_missing_lap_blocks_required_wire_and_removes_credit(self):
        for edition in EDITIONS:
            ok = calculate_wall(wire(edition, provided_wire_lap=390.0, **self.REQUIRED))
            short = calculate_wall(wire(edition, provided_wire_lap=380.0, **self.REQUIRED))
            missing = calculate_wall(wire(edition, provided_wire_lap=None, **self.REQUIRED))
            self.assertEqual(status(ok, "ip.joint_reinforcement_class_b_lap"), "PASS")
            self.assertGreater(ok.shear.steel_resistance, 0.0)
            self.assertEqual(status(short, "ip.joint_reinforcement_class_b_lap"), "BLOCKED")
            self.assertEqual(short.shear.steel_resistance, 0.0)
            # PR #1 contract: an input not entered is INCOMPLETE (no 400 mm default, unlike the audit).
            self.assertEqual(status(missing, "ip.joint_reinforcement_class_b_lap"), "INCOMPLETE")
            self.assertEqual(missing.shear.steel_resistance, 0.0)
            # Smooth wire with 400 mm (< 780 mm).
            smooth = calculate_wall(wire(edition, joint_wire_deformed=False, provided_wire_lap=400.0, **self.REQUIRED))
            self.assertEqual(status(smooth, "ip.joint_reinforcement_class_b_lap"), "BLOCKED")
            self.assertEqual(check_by_id(smooth, "ip.joint_reinforcement_class_b_lap").clause,
                             "10.15.3 / 12.5.4.2" if edition == "S304-14" else "11.15.3 / 13.5.4.2")

    def test_unneeded_wire_short_lap_is_information(self):
        # S304-14, Vf = 100 kN <= Vr without steel (233.96 kN): information (PR #1 has no WARNING status),
        # not credited; the text names the 150 mm crack-control lap of the Note, which does not apply here.
        result = calculate_wall(wire(provided_wire_lap=200.0, factored_shear=100.0))
        self.assertEqual(status(result, "ip.joint_reinforcement_class_b_lap"), "INFO")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertIn("150 mm", check_by_id(result, "ip.joint_reinforcement_class_b_lap").detail)

    def test_type_n_mortar_needs_its_declared_fgr(self):
        # 12.4.1.3 / 13.4.1.3 give f'gr only for Type S mortar; PR #1 keeps a declared Type N value (OP9).
        # Without it no ld or lap is formed: INCOMPLETE and no credit. With 10 MPa declared: as Type S, 390 mm.
        for edition in EDITIONS:
            result = calculate_wall(wire(edition, mortar_type="Type N", **self.REQUIRED))
            self.assertIsNone(result.detailing.joint_wire_lap_required)
            self.assertEqual(status(result, "ip.joint_reinforcement_class_b_lap"), "INCOMPLETE")
            self.assertIn("given only for Type S mortar", check_by_id(result, "ip.joint_reinforcement_class_b_lap").detail)
            self.assertEqual(result.shear.steel_resistance, 0.0)
            declared = calculate_wall(wire(edition, mortar_type="Type N", joint_reinforcement_fgr=10.0, **self.REQUIRED))
            self.assertAlmostEqual(declared.detailing.joint_wire_lap_required, 390.0, places=6)
            self.assertEqual(status(declared, "ip.joint_reinforcement_class_b_lap"), "PASS")

    def test_unreinforced_stack_pattern_wire_needs_the_lap(self):
        # 7.10.4 / 8.10.4: continuous wire at <= 400 mm; continuous means a Class B lap.
        for edition in EDITIONS:
            values = dict(wall_type="Unreinforced masonry", bar_count=0, bond_pattern="Stack pattern",
                          horizontal_reinforcement_spacing=400.0, factored_shear=20.0)
            self.assertEqual(status(calculate_wall(wire(edition, **values)), "ip.joint_reinforcement_class_b_lap"),
                             "PASS")
            short = calculate_wall(wire(edition, provided_wire_lap=300.0, **values))
            self.assertEqual(status(short, "ip.joint_reinforcement_class_b_lap"), "BLOCKED")
            self.assertEqual(check_by_id(short, "ip.joint_reinforcement_class_b_lap").clause,
                             "7.10.4 / 12.5.4.2" if edition == "S304-14" else "8.10.4 / 13.5.4.2")
            self.assertEqual(status(short, "ip.stack_pattern_head_joint_reinforcement"), "BLOCKED")
            missing = calculate_wall(wire(edition, provided_wire_lap=None, **values))
            self.assertEqual(status(missing, "ip.joint_reinforcement_class_b_lap"), "INCOMPLETE")
            running = calculate_wall(wire(edition, provided_wire_lap=300.0,
                                          **dict(values, bond_pattern="Running bond")))
            self.assertFalse(has_check(running, "ip.joint_reinforcement_class_b_lap"))

    def test_face_shell_not_known(self):
        # t = 200 mm has no reference face shell and none is declared: PR #1's reading, (dcs + Ktr) = 2.5 db
        # = 9.125 mm, no table route: 4668.8 / 28.856 = 161.80 -> 300 mm; lap 390 mm.
        for edition in EDITIONS:
            result = calculate_wall(wire(edition, thickness=200.0, least_clear_cell_dimension=100.0))
            self.assertAlmostEqual(result.detailing.joint_wire_development, 300.0, places=6)
            self.assertAlmostEqual(result.detailing.joint_wire_lap_required, 390.0, places=6)
            self.assertIn("face shell not known", result.detailing.horizontal_development_basis)

    def test_inputs_are_validated(self):
        for bad in (dict(provided_wire_lap=0.0), dict(provided_wire_lap=float("nan")),
                    dict(joint_wire_deformed="no")):
            with self.assertRaises(CalculationError):
                calculate_wall(wire(**bad))



def cut(edition="S304-14", **changes):
    """Reinforced wall whose vertical bars are terminated within the height (fixture wall: 5000 x 5000 x 190,
    5-15M at e = 100, so d = 5000 - 100 = 4900 mm to the extreme tension bar and s = 4800 / 4 = 1200 mm)."""
    return build(edition=edition, vertical_bars_continuous=False, **changes)


BOND_BEAM_15M = dict(horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size="15M",
                     horizontal_reinforcement_area=200.0, bond_beam_anchorage="mechanical",
                     horizontal_continuity_confirmed=True)
CUT_OFF_IDS = ("ip.continuing_bar_embedment", "ip.bar_cutoff_in_tension_zone")


class TerminatedVerticalBars(unittest.TestCase):
    """G7 (A5, OP8, ER-9; register I-20): vertical bars that are not continuous over the height. PR #1 marked
    every such wall UNSUPPORTED ("not modelled"); ported from the audit branch tests/test_detailing.py
    (commit 25d2474, class TerminatedVerticalBars) onto PR #1's check ids and ld (table route offered).

    S304-14 10.15.1.2 (a)/(b) and Note (PDF p84) / S304:24 11.15.1.2 a)/b) and Note (PDF p101): the
    10.15.1.1 / 11.15.1.1 minimum is continuous over the height (loadbearing) or between lateral supports
    (non-loadbearing); only steel above it may be terminated. Review item (the bars above are not modelled).
    12.4.8.4 (S304-14 PDF p102) / 13.4.8.4 (S304:24 PDF p118): continuing bars embedded ld + max(d, 12 db)
    beyond the point where the terminated bars are no longer needed for flexure.
    12.4.8.5 / 13.4.8.5 (same pages): no cut-off in a tension zone unless a) Vf <= 2/3 Vr (including the shear
    steel provided), or b) excess stirrup area >= bw s/(3 fy) (S304-14; bw = t, 2.3 PDF p29) or t s/(3 fy)
    (S304:24) with s <= d/(8 beta_b) (beta_b: S304-14 2.3 PDF p34; S304:24 3.2 PDF p41). d: in 12.4.8.3 /
    12.4.8.4 the depth of the extreme tension bar (textbook 7.4.1, as PR #1 already used for 12.4.8.3); in
    12.4.8.5(b) / 13.4.8.5 b) the d each edition defines: S304-14 2.3 (PDF p29) "to centroid of tension
    reinforcement", the tension-half centroid used for dv (register I-6; G7 review); S304:24 3.2 (PDF p34) "to
    centroid of the extreme layer of tension reinforcement", the end bar (final review, F6 / F10). Fixture wall:
    bars at 100 / 1300 / 2500 / 3700 / 4900: S304-14, tension half x >= 2500, d = (2500 + 3700 + 4900) / 3 =
    3700 mm; S304:24 d = 4900 mm.
    12.4.8.3 / 13.4.8.3: extension max(d, 12 db) past the flexural cut-off; no default (G7 review).

    15M ld, both editions: S304-14 dcs = min(cell/2 50, t/2 95, e 100, 2s/3 800) = 50 -> 2.5 db = 40;
    S304:24 dcs = min(95, 100, 800) = 95 -> 40: equation 1.15 x 0.8 x 400 x 200 / (40 x 4.47214) = 73600 /
    178.885 = 411.44 mm (table routes 515.19 / 457.95 mm are longer).
    """

    def test_rules_apply_only_to_terminated_bars_of_reinforced_walls(self):
        for edition in EDITIONS:
            continuous = calculate_wall(build(edition=edition))
            # PR #1 keeps the continuity item for continuous bars (declared continuous: PASS).
            self.assertEqual(status(continuous, "ip.minimum_vertical_reinforcement_continuity"), "PASS")
            urm = calculate_wall(build(edition=edition, wall_type="Unreinforced masonry", bar_count=0,
                                       vertical_bars_continuous=False))
            for check_id in CUT_OFF_IDS:
                self.assertFalse(has_check(continuous, check_id))
                self.assertFalse(has_check(urm, check_id))
            self.assertFalse(has_check(urm, "ip.minimum_vertical_reinforcement_continuity"))
            self.assertIsNone(continuous.detailing.continuing_embedment_required)
            self.assertIsNone(urm.detailing.continuing_embedment_required)
            self.assertEqual(trace(continuous, "continuing-bar embedment").value, "-")
            self.assertEqual(trace(urm, "continuing-bar embedment").value, "-")
            terminated = calculate_wall(cut(edition))
            for check_id in CUT_OFF_IDS:
                self.assertTrue(has_check(terminated, check_id))

    def test_minimum_vertical_steel_continuity_is_a_review_item(self):
        # ER-9: PR #1 gave UNSUPPORTED (numeric, "not modelled") for every wall with terminated bars and
        # quoted S304-14 numbers in the S304:24 text. Now a review tick with each edition's numbers.
        for edition, clause, minimum, note in (("S304-14", "10.15.1.2(a)/(b)", "10.15.1.1", "Clause 12"),
                                               ("S304:24", "11.15.1.2 a)/b)", "11.15.1.1", "Clause 13")):
            unconfirmed = calculate_wall(cut(edition))
            confirmed = calculate_wall(cut(edition, minimum_vertical_continuous_confirmed=True))
            item = check_by_id(unconfirmed, "ip.minimum_vertical_reinforcement_continuity")
            self.assertEqual(item.kind, "review")
            self.assertEqual(status(unconfirmed, "ip.minimum_vertical_reinforcement_continuity"), "BLOCKED")
            self.assertEqual(status(confirmed, "ip.minimum_vertical_reinforcement_continuity"), "PASS")
            self.assertEqual(item.clause, clause)
            self.assertIn(minimum, item.detail)
            self.assertIn(note, item.detail)
            # The fixture wall is loadbearing: item (b), over the height.
            self.assertIn("continuous over the height of the wall", item.detail)
            other = "10.15.1.1" if edition == "S304:24" else "11.15.1.1"
            self.assertNotIn(other, item.detail)
            nonloadbearing = calculate_wall(cut(edition, wall_role="non_loadbearing_shear_wall"))
            self.assertIn("continuous between lateral supports",
                          check_by_id(nonloadbearing, "ip.minimum_vertical_reinforcement_continuity").detail)

    def test_continuing_bar_embedment_15m(self):
        # Required = ld + max(d, 12 db) = 411.44 + max(4900, 12 x 16 = 192) = 5311.44 mm.
        for edition, clause in (("S304-14", "12.4.8.4"), ("S304:24", "13.4.8.4")):
            blank = calculate_wall(cut(edition))
            self.assertAlmostEqual(blank.detailing.continuing_embedment_required, 5311.44, delta=0.01)
            # PR #1 rule: no default, a blank entry is INCOMPLETE (the audit blocked it).
            self.assertEqual(status(blank, "ip.continuing_bar_embedment"), "INCOMPLETE")
            self.assertIn("not entered", check_by_id(blank, "ip.continuing_bar_embedment").detail)
            self.assertEqual(check_by_id(blank, "ip.continuing_bar_embedment").clause, clause)
            self.assertEqual(status(calculate_wall(cut(edition, continuing_bar_embedment=5300.0)),
                                    "ip.continuing_bar_embedment"), "BLOCKED")
            self.assertEqual(status(calculate_wall(cut(edition, continuing_bar_embedment=5312.0)),
                                    "ip.continuing_bar_embedment"), "PASS")
            self.assertAlmostEqual(float(trace(blank, "continuing-bar embedment").value), 5311.44, delta=0.01)
            self.assertEqual(trace(blank, "continuing-bar embedment").clause, clause)

    def test_continuing_bar_embedment_25m_follows_each_edition_ld(self):
        # 25M, d = 4900 (DcsFromOutsideSurface above): S304-14 ld = 1014.28 mm (table route
        # 0.45 x 400 x 25.2 / 4.47214, below the equation's 1028.59 of the audit); S304:24 ld = 816.34 mm
        # (equation with dcs 95 -> 63). Required: 1014.28 + 4900 = 5914.28; 816.34 + 4900 = 5716.34 mm.
        r14 = calculate_wall(cut("S304-14", bar_size="25M"))
        r24 = calculate_wall(cut("S304:24", bar_size="25M"))
        self.assertAlmostEqual(r14.detailing.continuing_embedment_required, 5914.28, delta=0.01)
        self.assertAlmostEqual(r24.detailing.continuing_embedment_required, 5716.34, delta=0.01)

    def test_12db_governs_when_d_is_small(self):
        # lw = 400, 2-25M at e = 100: d = 300 < 12 db = 12 x 25.2 = 302.4 mm. s = 200, 2s/3 = 133.3.
        # S304-14 dcs = 50 < 63: equation 1028.59; cover 50 - 12.6 = 37.4 >= db and clear spacing
        # 200 - 25.2 = 174.8 >= 2 db: table 0.45 x 400 x 25.2 / 4.47214 = 1014.28 -> ld = 1014.28 mm;
        # required 1014.28 + 302.4 = 1316.68 mm (audit, equation only: 1330.99).
        # S304:24 dcs = min(95, 100, 133.3) = 95 -> 63: 816.34 (table 901.58) -> 816.34 + 302.4 = 1118.74 mm.
        r14 = calculate_wall(cut("S304-14", length=400.0, bar_count=2, bar_size="25M"))
        r24 = calculate_wall(cut("S304:24", length=400.0, bar_count=2, bar_size="25M"))
        self.assertAlmostEqual(r14.detailing.continuing_embedment_required, 1316.68, delta=0.01)
        self.assertAlmostEqual(r24.detailing.continuing_embedment_required, 1118.74, delta=0.01)

    def test_condition_a_s304_14(self):
        # Pd = 200 kN, no horizontal steel, Mf = 1000 kN-m. 5 bars: dv = 0.8 lw = 4000 (10.10.2.1);
        # Mf/(Vf dv) >= 1.0 for Vf <= 250 kN, so vm = 0.16 x (2 - 1) x sqrt 7.5 = 0.43818 MPa (10.10.2.3).
        # Vr = 0.6 (0.43818 x 190 x 4000 + 0.25 x 200000) = 0.6 x 383015 = 229.81 kN (< Vr,max 499.52);
        # 2/3 Vr = 153.21 kN: Vf 150 passes a), Vf 155 does not, and b) has no steel.
        within = calculate_wall(cut(dead_load_compression=200.0, factored_shear=150.0))
        above = calculate_wall(cut(dead_load_compression=200.0, factored_shear=155.0))
        self.assertAlmostEqual(within.shear.resistance, 229.81, delta=0.01)
        self.assertEqual(status(within, "ip.bar_cutoff_in_tension_zone"), "PASS")
        self.assertIn("2/3 Vr = 153.2 kN", check_by_id(within, "ip.bar_cutoff_in_tension_zone").detail)
        self.assertEqual(status(above, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("no horizontal steel is credited", check_by_id(above, "ip.bar_cutoff_in_tension_zone").detail)
        self.assertEqual(check_by_id(above, "ip.bar_cutoff_in_tension_zone").clause, "12.4.8.5")

    def test_condition_b_s304_14(self):
        # Pd = 200 kN, one 15M per bond beam, Av = 200 mm2 at s = 200, fy 400 (mechanical end anchorage);
        # Vf = 340, Mf = 1360 (Mf/(Vf dv) = 1.0). Vm = 229.81 kN (above); Vs = 0.6 x 0.85 x 200 x 400 x 4000
        # / 200 = 816.0 kN; Vr,max = 0.4 x 0.6 x sqrt 7.5 x 190 x 4000 = 499.52 kN = Vr.
        # a): 340 > 2/3 x 499.52 = 333.02. b): Av required = (340000 - 229809) x 200 / (0.6 x 0.85 x 400 x
        # 4000) = 27.01 mm2; excess 172.99 >= bw s/(3 fy) = 190 x 200 / 1200 = 31.67; s = 200 <= d/(8 beta_b)
        # = 3700 / 8 = 462.5 (G7 review: d = tension-half centroid 3700 mm; was 4900 / 8 = 612.5). Pass on b)
        # alone: no single demand / limit (those of a) are reported only when a) holds or nothing holds).
        result = calculate_wall(cut(dead_load_compression=200.0, factored_shear=340.0, factored_moment=1360.0,
                                    **BOND_BEAM_15M))
        self.assertAlmostEqual(result.shear.resistance, 499.52, delta=0.01)
        self.assertAlmostEqual(result.shear.required_horizontal_area, 27.01, delta=0.01)
        self.assertEqual(status(result, "ip.bar_cutoff_in_tension_zone"), "PASS")
        text = check_by_id(result, "ip.bar_cutoff_in_tension_zone").detail
        self.assertIn("200.0 - 27.0 = 173.0", text)
        self.assertIn("bw s/(3 fy)", text)
        self.assertIn("s = 200 mm <= d/(8 beta_b) = 3700/(8 x 1.00) = 462 mm", text)
        self.assertIsNone(check_by_id(result, "ip.bar_cutoff_in_tension_zone").demand)
        self.assertIsNone(check_by_id(result, "ip.bar_cutoff_in_tension_zone").limit)
        # Without the horizontal steel neither condition holds.
        bare = calculate_wall(cut(dead_load_compression=200.0, factored_shear=340.0, factored_moment=1360.0))
        self.assertEqual(status(bare, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")

    def test_condition_b_spacing_and_beta_b(self):
        # lw = hw = 2000, 3-15M at 100 / 1000 / 1900 (dv = 0.8 lw = 1600), Pd = 200, Vf = 150, Mf = 240
        # (ratio 1.0). Vm = 0.6 (0.43818 x 190 x 1600 + 50000) = 109.92 kN; Vr,max = 0.24 sqrt 7.5 x 190 x 1600
        # = 199.81 kN = Vr (Vs >= 163.2 kN). a): 150 > 2/3 x 199.81 = 133.21.
        # 12.4.8.5 d (G7 review): tension half x >= 1000 (the mid-length bar included, register I-6):
        # d = (1000 + 1900) / 2 = 1450 mm (the extreme-bar 1900 mm before).
        # s = 400 (<= 10.15.1.4(b) min(2400, 0.5 lw = 1000)): Av required = 40076 x 400 / (0.51 x 400 x 1600)
        # = 49.11; excess 150.89 >= 190 x 400 / 1200 = 63.33, but s = 400 > 1450/8 = 181.25: blocked.
        # beta_b = 0.5: 1450/4 = 362.5 < 400: blocked (PASS before, with 1900/4 = 475); beta_b = 0.45:
        # 1450/3.6 = 402.8 >= 400: pass. s = 200: required 24.56, excess 175.44 >= 31.67, but 200 > 181.25:
        # blocked (PASS before, 200 <= 237.5); beta_b = 0.5: 200 <= 362.5: pass.
        squat = dict(length=2000.0, height=2000.0, bar_count=3, dead_load_compression=200.0,
                     factored_shear=150.0, factored_moment=240.0, **BOND_BEAM_15M)
        wide = calculate_wall(cut(horizontal_reinforcement_spacing=400.0, **squat))
        self.assertAlmostEqual(wide.shear.resistance, 199.81, delta=0.01)
        self.assertAlmostEqual(wide.shear.required_horizontal_area, 49.11, delta=0.01)
        self.assertEqual(status(wide, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("s = 400 mm > d/(8 beta_b) = 1450/(8 x 1.00) = 181 mm",
                      check_by_id(wide, "ip.bar_cutoff_in_tension_zone").detail)
        half = calculate_wall(cut(horizontal_reinforcement_spacing=400.0, cutoff_area_ratio=0.5, **squat))
        self.assertEqual(status(half, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("s = 400 mm > d/(8 beta_b) = 1450/(8 x 0.50) = 362 mm",
                      check_by_id(half, "ip.bar_cutoff_in_tension_zone").detail)
        fewer = calculate_wall(cut(horizontal_reinforcement_spacing=400.0, cutoff_area_ratio=0.45, **squat))
        self.assertEqual(status(fewer, "ip.bar_cutoff_in_tension_zone"), "PASS")
        close = calculate_wall(cut(horizontal_reinforcement_spacing=200.0, **squat))
        self.assertAlmostEqual(close.shear.required_horizontal_area, 24.56, delta=0.01)
        self.assertEqual(status(close, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        close_half = calculate_wall(cut(horizontal_reinforcement_spacing=200.0, cutoff_area_ratio=0.5, **squat))
        self.assertEqual(status(close_half, "ip.bar_cutoff_in_tension_zone"), "PASS")

    def test_s304_24_conditions(self):
        # S304:24 simplified route with Av >= Av,min (11.10.2.7, PDF p97: 0.35 t s / fy = 0.35 x 190 x 200 / 400
        # = 33.25 mm2 at s = 200, 133.0 mm2 at s = 800): beta = 0.18, theta = 42 deg, f'm = 9.0 MPa, dv = 0.8 lw = 4000 (3.2), phi_m 0.6, phi_s 0.85.
        # Vm = 0.6 x 0.18 x 3 x 190 x 4000 = 246.24 kN; cot 42 = 1.110613; Vr,max = 0.25 x 0.6 x 9 x 190 x
        # 4000 = 1026.0 kN.
        # Av 200 @ 200: Vs = 0.85 x 200 x 400 x 4000 x 1.110613 / 200 = 1510.43 -> Vr = 1026.0.
        # Vf = 680 <= 684.0: a) passes. Vf = 700: a) fails; b) Av required = 453760 x 200 / 1510433 = 60.08,
        # excess 139.92 >= t s/(3 fy) = 31.67, s 200 <= 4900 / 8 = 612.5: pass.
        # Av 400 @ 800 (<= 11.15.1.4 b) min(2400, 0.5 lw, 0.5 hw) = 2400): Vs = 755.22, Vr = 1001.46,
        # 2/3 = 667.64 < 700; required = 453760 x 800 / 1510433 = 240.33, excess 159.67 >= 190 x 800 / 1200
        # = 126.67; d = 4900 mm to the extreme layer (3.2, PDF p34; final review, F6 / F10): s = 800 > 4900 / 8 =
        # 612.5: blocked; beta_b = 0.75: 4900 / (8 x 0.75) = 816.7 >= 800: pass (BLOCKED since the G7 review,
        # with the S304-14 centroid 3700 / 6 = 616.7); beta_b = 0.5: 4900 / 4 = 1225 >= 800: pass.
        simplified = dict(shear_method="Simplified", **BOND_BEAM_15M)
        a = calculate_wall(cut("S304:24", factored_shear=680.0, **simplified))
        self.assertAlmostEqual(a.shear.resistance, 1026.0, delta=0.01)
        self.assertEqual(status(a, "ip.bar_cutoff_in_tension_zone"), "PASS")
        self.assertIn("<= 2/3 Vr = 684.0 kN", check_by_id(a, "ip.bar_cutoff_in_tension_zone").detail)
        b = calculate_wall(cut("S304:24", factored_shear=700.0, **simplified))
        self.assertAlmostEqual(b.shear.required_horizontal_area, 60.08, delta=0.01)
        self.assertEqual(status(b, "ip.bar_cutoff_in_tension_zone"), "PASS")
        self.assertIn("t s/(3 fy)", check_by_id(b, "ip.bar_cutoff_in_tension_zone").detail)
        self.assertEqual(check_by_id(b, "ip.bar_cutoff_in_tension_zone").clause, "13.4.8.5")
        sparse = dict(simplified, horizontal_reinforcement_area=400.0, horizontal_reinforcement_spacing=800.0)
        wide = calculate_wall(cut("S304:24", factored_shear=700.0, **sparse))
        self.assertAlmostEqual(wide.shear.resistance, 1001.46, delta=0.01)
        self.assertAlmostEqual(wide.shear.required_horizontal_area, 240.33, delta=0.01)
        self.assertEqual(status(wide, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("s = 800 mm > d/(8 beta_b) = 4900/(8 x 1.00) = 612 mm",
                      check_by_id(wide, "ip.bar_cutoff_in_tension_zone").detail)
        three_quarters = calculate_wall(cut("S304:24", factored_shear=700.0, cutoff_area_ratio=0.75, **sparse))
        self.assertEqual(status(three_quarters, "ip.bar_cutoff_in_tension_zone"), "PASS")
        text = check_by_id(three_quarters, "ip.bar_cutoff_in_tension_zone").detail
        self.assertIn("s = 800 mm <= d/(8 beta_b) = 4900/(8 x 0.75) = 817 mm", text)
        # 3/4 d = 0.75 x 4900 = 3675 mm.
        self.assertIn("3/4 d = 3675 mm above the cut-off; d = 4900 mm = depth of the extreme tension bar "
                      "(S304:24 3.2, PDF p34)", text)
        # S304-14 keeps the centroid: 3/4 d = 0.75 x 3700 = 2775 mm (2.3, PDF p29).
        self.assertIn("3/4 d = 2775 mm above the cut-off; d = 3700 mm to the centroid of the 3 bars",
                      check_by_id(calculate_wall(cut(factored_shear=700.0, **sparse)),
                                  "ip.bar_cutoff_in_tension_zone").detail)
        relaxed = calculate_wall(cut("S304:24", factored_shear=700.0, cutoff_area_ratio=0.5, **sparse))
        self.assertEqual(status(relaxed, "ip.bar_cutoff_in_tension_zone"), "PASS")

    def test_s304_24_excess_area_short(self):
        # Av 200 @ 800 (>= Av,min 133.0, beta = 0.18), beta_b = 0.5: Vs = 0.85 x 200 x 400 x 4000 x 1.110613 /
        # 800 = 377.61 kN; Vr = 246.24 + 377.61 = 623.85 kN; 2/3 Vr = 415.90 kN.
        # Vf = 430: a) fails; Av required = (430000 - 246240) x 800 / (0.85 x 400 x 4000 x 1.110613) = 97.33;
        # excess 102.67 < t s/(3 fy) = 190 x 800 / 1200 = 126.67, although s = 800 <= 4900/4 = 1225 (d to the
        # extreme layer, 3.2; final review): blocked on the area.
        # Vf = 400 <= 415.90: a) passes.
        sparse = dict(BOND_BEAM_15M, shear_method="Simplified", horizontal_reinforcement_spacing=800.0,
                      cutoff_area_ratio=0.5)
        short = calculate_wall(cut("S304:24", factored_shear=430.0, **sparse))
        self.assertAlmostEqual(short.shear.resistance, 623.85, delta=0.01)
        self.assertAlmostEqual(short.shear.required_horizontal_area, 97.33, delta=0.01)
        self.assertEqual(status(short, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("102.7 mm2 per s (not >= t s/(3 fy) = 190 x 800/(3 x 400) = 126.7 mm2); s = 800 mm <= "
                      "d/(8 beta_b) = 4900/(8 x 0.50) = 1225 mm",
                      check_by_id(short, "ip.bar_cutoff_in_tension_zone").detail)
        self.assertEqual(status(calculate_wall(cut("S304:24", factored_shear=400.0, **sparse)),
                                "ip.bar_cutoff_in_tension_zone"), "PASS")

    def test_inputs_are_validated(self):
        for changes in (dict(continuing_bar_embedment=-1.0), dict(continuing_bar_embedment=float("nan")),
                        dict(cutoff_area_ratio=0.0), dict(cutoff_area_ratio=1.2),
                        dict(available_termination_extension=-1.0),
                        dict(available_termination_extension=float("nan"))):
            with self.assertRaises(CalculationError):
                calculate_wall(cut(**changes))

    def test_er9_wall_clears_once_the_cut_off_rules_are_met(self):
        # ER-9 (verifier's run): 5000 x 3000, fully grouted, 5-15M, bars not continuous, extension 5000 mm,
        # Pf 200, Mf 100, Vf 50, Pd 180. PR #1: "Minimum vertical reinforcement continuity" UNSUPPORTED in
        # both editions, so the wall could never clear. Now, with the minimum confirmed continuous, 6000 mm
        # embedment and half the bars cut off (beta_b = 0.5):
        # 12.4.8.3 / 13.4.8.3: 5000 >= max(d 4900, 192) = 4900 mm; 12.4.8.4 / 13.4.8.4: 6000 >= 5311.44 mm.
        # S304-14 12.4.8.5 a): dv = 4000, Mf/(Vf dv) = 100e6 / (50e3 x 4000) = 0.5, vm = 0.16 x 1.5 x sqrt 7.5
        # = 0.65727 MPa; Vr = 0.6 (0.65727 x 190 x 4000 + 0.25 x 180000) = 0.6 x 544523 = 326.71 kN (< Vr,max
        # 499.52, squat increase not declared); 50 <= 2/3 x 326.71 = 217.81 kN: PASS.
        values = dict(length=5000.0, height=3000.0, vertical_bars_continuous=False,
                      available_termination_extension=5000.0, factored_axial=200.0, factored_moment=100.0,
                      factored_shear=50.0, dead_load_compression=180.0)
        settled = dict(minimum_vertical_continuous_confirmed=True, continuing_bar_embedment=6000.0,
                       cutoff_area_ratio=0.5)
        for edition in EDITIONS:
            bare = calculate_wall(build(edition=edition, **values))
            self.assertEqual(status(bare, "ip.minimum_vertical_reinforcement_continuity"), "BLOCKED")
            self.assertEqual(check_by_id(bare, "ip.minimum_vertical_reinforcement_continuity").unresolved, "")
            result = calculate_wall(build(edition=edition, **values, **settled))
            for check_id in ("ip.minimum_vertical_reinforcement_continuity",
                             "ip.vertical_bar_continuity_or_termination_extension", "ip.continuing_bar_embedment"):
                self.assertEqual(status(result, check_id), "PASS", (edition, check_id))
            texts = " ".join(check_by_id(result, check_id).detail + " " + check_by_id(result, check_id).clause
                             for check_id in ("ip.minimum_vertical_reinforcement_continuity",) + CUT_OFF_IDS)
            if edition == "S304:24":
                # ER-9: no S304-14 clause numbers in the S304:24 texts.
                for number in ("10.15.1", "12.4.8"):
                    self.assertNotIn(number, texts)
                self.assertIn("13.4.8.5", texts)
        r14 = calculate_wall(build(edition="S304-14", **values, **settled))
        self.assertAlmostEqual(r14.shear.resistance, 326.71, delta=0.01)
        self.assertEqual(status(r14, "ip.bar_cutoff_in_tension_zone"), "PASS")
        self.assertIn("a) Vf = 50.0 kN <= 2/3 Vr = 217.8 kN", check_by_id(r14, "ip.bar_cutoff_in_tension_zone").detail)

    def test_cut_off_states_its_section_and_needs_vr(self):
        # OP8: the case Vf and this section's Vr stand for the cut-off point; the detail says so. Without the
        # case Pd the S304-14 Vm (Pd term of 10.10.2.1) and so Vr are unknown: INCOMPLETE, not BLOCKED.
        result = calculate_wall(cut(dead_load_compression=200.0, factored_shear=150.0))
        text = check_by_id(result, "ip.bar_cutoff_in_tension_zone").detail
        self.assertIn("this section stand for the cut-off point", text)
        self.assertIn("check that section as its own case", text)
        # G7 review: d of 12.4.8.5 = tension-half centroid (2500 + 3700 + 4900) / 3 = 3700; 0.75 x 3700 = 2775.
        self.assertIn("3/4 d = 2775 mm", text)
        self.assertIn("d = 3700 mm to the centroid of the 3 bars in the tension half", text)
        missing = calculate_wall(cut(dead_load_compression=None))
        self.assertIsNone(missing.shear.resistance)
        self.assertEqual(status(missing, "ip.bar_cutoff_in_tension_zone"), "INCOMPLETE")
        self.assertIn("Vr is not available", check_by_id(missing, "ip.bar_cutoff_in_tension_zone").detail)

    def test_review_spacing_limit_uses_the_tension_centroid_d(self):
        # G7 review evidence wall: S304-14, 5000 x 3000 x 190 fully grouted, 5-20M at 100 / 1300 / 2500 / 3700 /
        # 4900, bars not continuous, minimum confirmed, one 15M bond-beam bar at 800 (mechanical), Pf 200, Mf 100,
        # Vf 430, Pd 180, beta_b 0.75.
        # dv = 0.8 lw = 4000; Mf/(Vf dv) = 100e6 / (430e3 x 4000) = 0.058 -> 0.25; vm = 0.16 x 1.75 x sqrt 7.5
        # = 0.766812 MPa; Vm = 0.6 (0.766812 x 190 x 4000 + 0.25 x 180000) = 376.67 kN; Vs = 0.6 x 0.85 x 200
        # x 400 x 4000 / 800 = 204.0 kN; Vr = min(580.67, Vr,max 499.52) = 499.52 kN.
        # a) 430 > 2/3 x 499.52 = 333.02. b) Av required = (430000 - 376666) x 800 / (0.6 x 0.85 x 400 x 4000)
        # = 52.29; excess 147.71 >= 190 x 800 / 1200 = 126.67, but d = (2500 + 3700 + 4900) / 3 = 3700 and
        # s = 800 > 3700 / (8 x 0.75) = 616.7: BLOCKED (PASS at 4e2f23f with 4900 / 6 = 816.7).
        # beta_b = 0.5: 3700 / 4 = 925 >= 800: PASS.
        values = dict(length=5000.0, height=3000.0, bar_size="20M", vertical_bars_continuous=False,
                      minimum_vertical_continuous_confirmed=True, horizontal_reinforcement_spacing=800.0,
                      factored_axial=200.0, factored_moment=100.0, factored_shear=430.0, dead_load_compression=180.0,
                      cutoff_area_ratio=0.75, available_termination_extension=5000.0, **BOND_BEAM_15M)
        result = calculate_wall(build(edition="S304-14", **values))
        self.assertAlmostEqual(result.shear.masonry_resistance, 376.67, delta=0.01)
        self.assertAlmostEqual(result.shear.resistance, 499.52, delta=0.01)
        self.assertAlmostEqual(result.shear.required_horizontal_area, 52.29, delta=0.01)
        item = check_by_id(result, "ip.bar_cutoff_in_tension_zone")
        self.assertEqual(status(result, "ip.bar_cutoff_in_tension_zone"), "BLOCKED")
        self.assertIn("s = 800 mm > d/(8 beta_b) = 3700/(8 x 0.75) = 617 mm", item.detail)
        # Neither a) nor b): the demand and limit are those of a).
        self.assertEqual((item.demand, item.units, item.comparison), (430.0, "kN", "<="))
        self.assertAlmostEqual(item.limit, 2.0 / 3.0 * 499.5229724, places=5)
        # 12.4.8.3 keeps the extreme-bar depth: required extension max(4900, 12 x 19.5) = 4900 mm.
        self.assertAlmostEqual(result.detailing.termination_extension_required, 4900.0, places=6)
        half = calculate_wall(build(edition="S304-14", **dict(values, cutoff_area_ratio=0.5)))
        self.assertEqual(status(half, "ip.bar_cutoff_in_tension_zone"), "PASS")

    def test_termination_extension_has_no_default(self):
        # G7 review: 12.4.8.3 / 13.4.8.3 extension max(d, 12 db) = max(4900, 192) = 4900 mm (extreme-bar d).
        # Blank (the former 5000 mm default passed this wall unentered): INCOMPLETE; 4900 PASS; 4899 BLOCKED.
        for edition, clause in (("S304-14", "12.4.8.3"), ("S304:24", "13.4.8.3")):
            blank = calculate_wall(cut(edition))
            item = check_by_id(blank, "ip.vertical_bar_continuity_or_termination_extension")
            self.assertEqual(status(blank, "ip.vertical_bar_continuity_or_termination_extension"), "INCOMPLETE")
            self.assertEqual(item.unresolved, "incomplete")
            self.assertIsNone(item.demand)
            self.assertEqual(item.limit, 4900.0)
            self.assertEqual(item.clause, clause)
            self.assertIn("Extension not entered", item.detail)
            for extension, expected in ((4900.0, "PASS"), (4899.0, "BLOCKED")):
                result = calculate_wall(cut(edition, available_termination_extension=extension))
                self.assertEqual(status(result, "ip.vertical_bar_continuity_or_termination_extension"), expected)
        # S304:24 general route: a blank extension does not cap the developed fraction in eps_x (11.10.2.6.3(c)),
        # so Vr equals that with an extension >= ld (411.44 mm); a 200 mm extension gives 200 / 411.44.
        general = dict(shear_method="General", factored_shear=300.0, **BOND_BEAM_15M)
        blank = calculate_wall(cut("S304:24", **general))
        long = calculate_wall(cut("S304:24", available_termination_extension=5000.0, **general))
        short = calculate_wall(cut("S304:24", available_termination_extension=200.0, **general))
        self.assertEqual(blank.shear.resistance, long.shear.resistance)
        self.assertNotIn("developed fraction", trace(blank, "epsilon_x").equation)
        self.assertIn(f"developed fraction {200.0 / 411.4366:.4f}", trace(short, "epsilon_x").equation)

    def test_no_spacing_limit_text_without_horizontal_steel(self):
        # G7 review: 12.4.8.5 b) / 13.4.8.5 b) spacing is for horizontal steel that exists. Vf 50, no steel.
        for edition in EDITIONS:
            result = calculate_wall(cut(edition, dead_load_compression=200.0, factored_shear=50.0))
            text = check_by_id(result, "ip.bar_cutoff_in_tension_zone").detail
            self.assertIn("b) not met: no horizontal steel is credited as shear reinforcement.", text)
            self.assertNotIn("d/(8 beta_b)", text)

    def test_cut_off_reports_the_demand_and_limit_of_condition_a(self):
        # G7 review: S304-14 Vr = 229.81 kN (test_condition_a_s304_14), 2/3 Vr = 153.21 kN.
        for vf in (150.0, 155.0):
            item = check_by_id(calculate_wall(cut(dead_load_compression=200.0, factored_shear=vf)),
                               "ip.bar_cutoff_in_tension_zone")
            self.assertEqual((item.demand, item.units, item.comparison), (vf, "kN", "<="))
            self.assertAlmostEqual(item.limit, 153.21, delta=0.01)


if __name__ == "__main__":
    unittest.main()
