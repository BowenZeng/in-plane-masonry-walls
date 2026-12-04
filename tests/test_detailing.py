"""Detailing fixes from the 2026-12-03 audit (group 4: A5, A7, A8, A9, A10, B6).

Every expected number below is worked by hand from the clause text; none is
taken from an engine helper. PDF page numbers refer to the supplied S304-14
(August 2014) file and to the current CSA S304:24 print (April 2024, incl.
June 2025 errata; 182 PDF pages).

Development length, both editions (S304-14 12.4.2.3 p99; S304:24 13.4.2.3
p115), with the square root on f'gr of the S304:24 print (the S304-14 print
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
    S304:24 3.2 p35 / 13.4.2.3 p115: "outside masonry surface")."""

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
    S304:24 13.4.2.5 b) p116): 1.5 with clear cover < 3 db or clear spacing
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

    def test_close_spacing_gets_1_5(self):
        # Cell 150: clear cover (150 - 16)/2 = 67 >= 3 db = 48, so the spacing
        # decides. s = 100: clear spacing 100 - 16 = 84 < 6 db = 96 -> k2 = 1.5;
        # s = 200: 184 >= 96 -> k2 = 1.2. dcs: S304-14 min(75, 95, 66.7) and
        # S304:24 min(95, 66.7), both > 2.5 db = 40, so 40 governs.
        # ld = 1.15 x 1.5 x 0.8 x 400 x 200 / (40 x 4.47214) = 617.16 mm;
        # 1.2: 88320 / 178.885 = 493.72 mm.
        for edition in EDITIONS:
            close = calculate_wall(
                bond_beam(edition, least_clear_cell_dimension=150.0, horizontal_reinforcement_spacing=100.0, epoxy_coated_horizontal_bars=True)
            )
            wide = calculate_wall(bond_beam(edition, least_clear_cell_dimension=150.0, epoxy_coated_horizontal_bars=True))
            self.assertAlmostEqual(close.detailing.horizontal_development_required, 617.16, places=1)
            self.assertAlmostEqual(wide.detailing.horizontal_development_required, 493.72, places=1)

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


def tied(edition="S304-14", **changes):
    """Fully grouted default wall (5000 x 5000 x 190, 5-15M at s = 1200) with
    tied compression steel credited: 3.65 mm ties at 150 mm <= min(16 db,
    48 tie diameters = 175.2, t = 190) (12.2.1 / 13.2.1), arrangement confirmed."""

    base = WallInput(
        edition=edition,
        compression_reinforcement_tied=True,
        tie_arrangement_confirmed=True,
        tie_diameter=3.65,
        tie_spacing=150.0,
    )
    return replace(base, **changes)


class CompressionDevelopmentAndLap(unittest.TestCase):
    """A8: where tied compression steel is credited, the bars are also
    developed in compression (S304-14 12.4.1.1 p98, 12.4.3.1-12.4.3.2 p100;
    S304:24 13.4.1.1 p115, 13.4.3.1-13.4.3.2 p116) and spliced in compression
    (S304-14 12.5.5.1, 12.5.5.4 p105; S304:24 13.5.5.1 p122, 13.5.5.4 p123)."""

    def test_20m_compression_development_governs_at_high_grout_strength(self):
        # 20M (db 19.5, Ab 300), f'gr 50, fy 400.
        # Tension: dcs + Ktr = 2.5 db = 48.75 (cell/2 = 50 and t/2 = 95 are larger).
        #   ld = 1.15 x 0.8 x 400 x 300 / (48.75 x sqrt 50) = 110400 / 344.715 = 320.26 mm.
        # Compression: ldb = max(0.24 x 19.5 x 400 / 7.07107 = 264.74, 0.044 x 19.5 x 400 = 343.2)
        #   = 343.2 mm >= 200 -> ld = 343.2 mm.
        # Available 330 mm: tension passes, compression fails.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, bar_size="20M", in_situ_grout_strength=50.0, available_vertical_development=330.0))
            self.assertAlmostEqual(result.detailing.vertical_tension_development, 320.26, places=1)
            self.assertAlmostEqual(result.detailing.vertical_compression_development, 343.2, places=6)
            self.assertAlmostEqual(result.detailing.vertical_development_required, 343.2, places=6)
            self.assertEqual(level(result, "Vertical-bar development at critical section"), "pass")
            self.assertEqual(level(result, "Vertical-bar compression development"), "blocked")
            untied = calculate_wall(replace(result.wall, compression_reinforcement_tied=False))
            self.assertIsNone(untied.detailing.vertical_compression_development)
            self.assertIsNone(level(untied, "Vertical-bar compression development"))
            self.assertAlmostEqual(untied.detailing.vertical_development_required, 320.26, places=1)

    def test_15m_compression_development_at_20_mpa(self):
        # 15M, f'gr 20: ldb = max(0.24 x 16 x 400 / 4.47214 = 343.47, 0.044 x 16 x 400 = 281.6)
        # = 343.47 mm; tension ld = 411.44 mm governs.
        result = calculate_wall(tied())
        self.assertAlmostEqual(result.detailing.vertical_compression_development, 343.47, places=1)
        self.assertAlmostEqual(result.detailing.vertical_development_required, 411.44, places=1)
        self.assertEqual(level(result, "Vertical-bar compression development"), "pass")

    def test_200_mm_floor_on_compression_development(self):
        # 10M (db 11.3), fy 300, f'gr 20: ldb = max(0.24 x 11.3 x 300 / 4.47214
        # = 181.93, 0.044 x 11.3 x 300 = 149.16) = 181.93 < 200 -> ld = 200 mm
        # (12.4.3.1 / 13.4.3.1). Tension: 27600 / (28.25 x 4.47214) = 218.46 -> 300.
        for edition in EDITIONS:
            result = calculate_wall(tied(edition, bar_size="10M", fy=300.0))
            self.assertAlmostEqual(result.detailing.vertical_compression_development, 200.0, places=6)
            self.assertAlmostEqual(result.detailing.vertical_development_required, 300.0, places=6)

    def test_ties_just_short_of_0_0015_t_s(self):
        # 4.8 mm ties at 150: two legs 2 x pi x 4.8^2 / 4 = 36.19 mm2 < 0.0015 x
        # 190 x 150 = 42.75 mm2 -> no 0.83: compression lap stays 467.2 mm.
        for edition in EDITIONS:
            result = calculate_wall(
                tied(edition, tie_diameter=4.8, splice_present=True, splice_class="A", class_a_splice_confirmed=True, provided_lap_length=450.0)
            )
            self.assertFalse(result.detailing.compression_lap_confined)
            self.assertAlmostEqual(result.detailing.compression_lap_required, 467.2, places=6)
            self.assertIn("36.2 mm2 < 0.0015 t s = 42.8 mm2", detail(result, "Compression lap splice"))

    def test_class_a_lap_fails_compression_lap(self):
        # 15M Class A, f'gr 20: tension lap = max(300, 1.0 x 411.44) = 411.44 mm.
        # Compression lap = max(0.073 x 400 x 16 = 467.2, 300) = 467.2 mm.
        # Ties: two legs 2 x pi x 3.65^2 / 4 = 20.93 mm2 < 0.0015 x 190 x 150 = 42.75 mm2,
        # so no 0.83 factor. Provided 450 mm: tension passes, compression fails.
        for edition in EDITIONS:
            result = calculate_wall(
                tied(edition, splice_present=True, splice_class="A", class_a_splice_confirmed=True, provided_lap_length=450.0)
            )
            self.assertAlmostEqual(result.detailing.tension_lap_required, 411.44, places=1)
            self.assertAlmostEqual(result.detailing.compression_lap_required, 467.2, places=6)
            self.assertFalse(result.detailing.compression_lap_confined)
            self.assertAlmostEqual(result.detailing.lap_required, 467.2, places=6)
            self.assertEqual(level(result, "Class A tension lap splice"), "pass")
            self.assertEqual(level(result, "Compression lap splice"), "blocked")
            self.assertIn("no 0.83 factor", detail(result, "Compression lap splice"))

    def test_class_b_lap_at_30_mpa_fails_compression_lap(self):
        # 15M Class B, f'gr 30: tension ld = 73600 / (40 x 5.47723) = 335.94 mm;
        # Class B = 1.3 x 335.94 = 436.72 mm < compression lap 467.2 mm.
        result = calculate_wall(tied(in_situ_grout_strength=30.0, splice_present=True, provided_lap_length=450.0))
        self.assertAlmostEqual(result.detailing.tension_lap_required, 436.72, places=1)
        self.assertAlmostEqual(result.detailing.lap_required, 467.2, places=6)
        self.assertEqual(level(result, "Class B tension lap splice"), "pass")
        self.assertEqual(level(result, "Compression lap splice"), "blocked")

    def test_confining_ties_allow_0_83(self):
        # 6 mm ties at 100 mm (<= min(16 x 16 = 256, 48 x 6 = 288, 190)): two legs =
        # 2 x 28.274 = 56.55 mm2 >= 0.0015 x 190 x 100 = 28.5 mm2 -> 0.83 x 467.2 = 387.78 mm.
        # The Class A tension lap of 411.44 mm then governs.
        result = calculate_wall(
            tied(tie_diameter=6.0, tie_spacing=100.0, splice_present=True, splice_class="A", class_a_splice_confirmed=True, provided_lap_length=420.0)
        )
        self.assertAlmostEqual(result.detailing.compression_lap_required, 387.776, places=2)
        self.assertTrue(result.detailing.compression_lap_confined)
        self.assertAlmostEqual(result.detailing.lap_required, 411.44, places=1)
        self.assertEqual(level(result, "Compression lap splice"), "pass")

    def test_0_83_applies_to_the_printed_12_5_5_1_length(self):
        # 10M: 0.073 x 400 x 11.3 = 329.96 mm; x 0.83 = 273.87 mm (as printed, the
        # factor multiplies the 12.5.5.1 length). The Class A tension lap is 300 mm.
        result = calculate_wall(
            tied(bar_size="10M", tie_diameter=6.0, tie_spacing=100.0, splice_present=True, splice_class="A", class_a_splice_confirmed=True)
        )
        self.assertAlmostEqual(result.detailing.compression_lap_required, 273.867, places=2)
        self.assertAlmostEqual(result.detailing.lap_required, 300.0, places=6)

    def test_uncredited_ties_add_no_compression_rules(self):
        # Ties not confirmed: compression steel is not credited, so only the
        # tension lap and the tension ld apply.
        result = calculate_wall(
            tied(tie_arrangement_confirmed=False, splice_present=True, splice_class="A", class_a_splice_confirmed=True, provided_lap_length=450.0)
        )
        self.assertIsNone(result.detailing.compression_lap_required)
        self.assertAlmostEqual(result.detailing.lap_required, 411.44, places=1)
        self.assertIsNone(level(result, "Compression lap splice"))

    def test_same_cell_limit_follows_the_governing_lap(self):
        # 12.5.2.2 / 13.5.2.2: min(lap / 5, 150) with the governing lap 467.2 -> 93 mm.
        result = calculate_wall(tied(splice_present=True, splice_class="A", class_a_splice_confirmed=True, provided_lap_length=500.0))
        self.assertIn("= 93 mm apart", detail(result, "Lapped bars in the same cell"))


def wire(edition="S304-14", **changes):
    """Two 3.65 mm wires (Av = 2 x 10.46 = 20.9 mm2) every 200 mm, confirmed
    continuous and anchored."""

    base = WallInput(
        edition=edition,
        horizontal_reinforcement_type="Joint reinforcement",
        horizontal_reinforcement_area=21.0,
        horizontal_reinforcement_spacing=200.0,
        horizontal_fy=485.0,
        horizontal_anchorage_confirmed=True,
        horizontal_continuity_confirmed=True,
    )
    return replace(base, **changes)


class JointWireYieldStrength(unittest.TestCase):
    """A9: S304-14 5.5 (p47) / S304:24 6.5 (p54): fy of reinforcing wire as
    specified in CSA G30.3; the Note gives 485 MPa. Above it: blocked."""

    def test_limit_is_485_mpa_in_both_editions(self):
        for edition in EDITIONS:
            for fy, expected in ((400.0, "pass"), (485.0, "pass"), (485.5, "blocked"), (600.0, "blocked")):
                result = calculate_wall(wire(edition, horizontal_fy=fy))
                self.assertEqual(level(result, "Joint-reinforcement yield strength"), expected, (edition, fy))
            self.assertEqual(
                next(c.clause for c in result.checks if c.title == "Joint-reinforcement yield strength"),
                "5.5" if edition == "S304-14" else "6.5",
            )

    def test_unreinforced_walls_and_bond_beams(self):
        # Material rule for any reinforcing wire (unreinforced running bond and stack pattern).
        for pattern in ("Running bond", "Stack pattern"):
            result = calculate_wall(wire(wall_type="Unreinforced masonry", bar_count=0, bond_pattern=pattern, horizontal_fy=600.0))
            self.assertEqual(level(result, "Joint-reinforcement yield strength"), "blocked", pattern)
        # Bond-beam bars are not wire: no wire check (their fy <= 400 is an input error).
        bars = calculate_wall(WallInput(horizontal_reinforcement_type="Bond beam bars", horizontal_reinforcement_area=200.0))
        self.assertIsNone(level(bars, "Joint-reinforcement yield strength"))


class JointWireClassBLap(unittest.TestCase):
    """A10: wire counts as horizontal reinforcement only where spliced with a
    Class B lap (S304-14 10.15.3 p85 / S304:24 11.15.3 p102): lap >= max(300,
    1.3 ld) (12.5.4.2 p105 / 13.5.4.2 p122). ld by 12.4.2.3 / 13.4.2.3 with
    f'gr = 10 MPa for Type S mortar (12.4.1.3 p98 / 13.4.1.3 p115), k3 = 0.8,
    ld >= 300 mm (12.4.2.1 / 13.4.2.1); smooth wire 2 x (12.4.2.2 p99 /
    13.4.2.2 p115).

    3.65 mm wire, fy 485: Ab = pi x 3.65^2 / 4 = 10.4635 mm2; dcs = min(tf/2 =
    18.1, 2(190 - 36.2)/3 = 102.5) = 18.1 > 2.5 db = 9.125, so 9.125 governs.
    ld = 1.15 x 0.8 x 485 x 10.4635 / (9.125 x sqrt 10) = 4668.8 / 28.856
    = 161.8 -> 300 mm. Class B lap = 1.3 x 300 = 390 mm; smooth: 2 x 300 = 600
    -> 780 mm.
    """

    # Vf = 250 kN > Vr without horizontal steel (S304-14 233.96 kN, S304:24
    # 33.8 kN), so the wire is required for in-plane shear (B1).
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

    def test_thin_face_shell_lap_above_the_300_mm_floor(self):
        # 5.0 mm wire (Ab = pi x 25 / 4 = 19.635 mm2), tf = 16: dcs = min(tf/2 = 8,
        # 2(190 - 16)/3 = 116) = 8 < 2.5 db = 12.5. ld = 1.15 x 0.8 x 485 x
        # 19.635 / (8 x sqrt 10) = 8761.1 / 25.298 = 346.31 mm (> 300, so the
        # f'gr = 10 MPa of 12.4.1.3 / 13.4.1.3 counts); lap = 1.3 x 346.31 = 450.21 mm.
        for edition in EDITIONS:
            thin = wire(edition, joint_wire_diameter=5.0, horizontal_reinforcement_area=40.0, face_shell_thickness=16.0, **self.REQUIRED)
            result = calculate_wall(thin)
            self.assertAlmostEqual(result.detailing.joint_wire_development, 346.31, places=2)
            self.assertAlmostEqual(result.detailing.joint_wire_lap_required, 450.21, places=2)
            self.assertEqual(level(result, "Joint-reinforcement Class B lap"), "blocked")
            self.assertEqual(level(calculate_wall(replace(thin, provided_wire_lap=451.0)), "Joint-reinforcement Class B lap"), "pass")

    def test_short_lap_blocks_required_wire_and_removes_credit(self):
        for edition in EDITIONS:
            ok = calculate_wall(wire(edition, provided_wire_lap=390.0, **self.REQUIRED))
            short = calculate_wall(wire(edition, provided_wire_lap=380.0, **self.REQUIRED))
            self.assertEqual(level(ok, "Joint-reinforcement Class B lap"), "pass")
            self.assertGreater(ok.shear.steel_resistance, 0.0)
            self.assertEqual(level(short, "Joint-reinforcement Class B lap"), "blocked")
            self.assertEqual(short.shear.steel_resistance, 0.0)
            # Smooth wire with the default 400 mm lap (< 780 mm).
            smooth = calculate_wall(wire(edition, joint_wire_deformed=False, **self.REQUIRED))
            self.assertEqual(level(smooth, "Joint-reinforcement Class B lap"), "blocked")

    def test_unneeded_wire_short_lap_is_information(self):
        # S304-14, Vf = 100 kN <= Vr without steel (233.96 kN): warning, not counted.
        result = calculate_wall(wire(provided_wire_lap=200.0, factored_shear=100.0))
        self.assertEqual(level(result, "Joint-reinforcement Class B lap"), "warning")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertIn("150 mm", detail(result, "Joint-reinforcement Class B lap"))

    def test_type_n_mortar_has_no_wire_development_value(self):
        # 12.4.1.3 / 13.4.1.3 give f'gr only for Type S mortar: outside scope.
        for edition in EDITIONS:
            result = calculate_wall(wire(edition, mortar_type="Type N", **self.REQUIRED))
            self.assertIsNone(result.detailing.joint_wire_lap_required)
            self.assertEqual(level(result, "Joint-reinforcement Class B lap"), "blocked")
            self.assertIn("Type S mortar only", detail(result, "Joint-reinforcement Class B lap"))
            self.assertEqual(result.shear.steel_resistance, 0.0)

    def test_unreinforced_stack_pattern_wire_needs_the_lap(self):
        # 7.10.4 / 8.10.4: continuous wire at <= 400 mm; Class B lap used.
        for edition in EDITIONS:
            base = wire(edition, wall_type="Unreinforced masonry", bar_count=0, bond_pattern="Stack pattern", factored_shear=20.0)
            self.assertEqual(level(calculate_wall(base), "Joint-reinforcement Class B lap"), "pass")
            short = calculate_wall(replace(base, provided_wire_lap=300.0))
            self.assertEqual(level(short, "Joint-reinforcement Class B lap"), "blocked")
            self.assertEqual(level(short, "Stack-pattern head-joint reinforcement"), "blocked")
            running = calculate_wall(replace(base, bond_pattern="Running bond", provided_wire_lap=300.0))
            self.assertIsNone(level(running, "Joint-reinforcement Class B lap"))



def cut(edition="S304-14", **changes):
    """Reinforced wall whose vertical bars are terminated within the height."""
    return replace(WallInput(edition=edition, vertical_bars_continuous=False), **changes)


BOND_BEAM_15M = dict(
    horizontal_reinforcement_type="Bond beam bars",
    horizontal_bar_size="15M",
    horizontal_reinforcement_area=200.0,
    horizontal_anchorage_confirmed=True,
    horizontal_continuity_confirmed=True,
)


class TerminatedVerticalBars(unittest.TestCase):
    """A5: vertical bars that are not continuous over the height.

    10.15.1.2 (a)/(b) (S304-14 p84) / 11.15.1.2 a)/b) (S304:24 p101): the
    10.15.1.1 / 11.15.1.1 minimum is continuous over the height (loadbearing)
    or between lateral supports (non-loadbearing).
    12.4.8.4 (S304-14 p102) / 13.4.8.4 (S304:24 p118): continuing bars embedded
    ld + max(d, 12 db) past the point where the cut-off bars are not needed.
    12.4.8.5 / 13.4.8.5 (same pages): no cut-off in a tension zone unless
    a) V <= 2/3 Vr, or b) excess stirrup area >= bw s/(3 fy) (S304-14) or
    t s/(3 fy) (S304:24) with s <= d/(8 beta_b) (beta_b: S304-14 2.3 p34;
    S304:24 3.2 p41). Neither edition prints a condition c).

    Default wall: lw = 5000, 5-15M at e = 100, so d = 4900 mm, s = 1200 mm.
    15M: Ab = 200, db = 16.0, k3 = 0.8 (20M and smaller), 2.5 db = 40.
    S304-14 dcs = min(cell/2 50, t/2 95, 2s/3 800, e 100) = 50 -> 40;
    S304:24 dcs = min(95, 800, 100) = 95 -> 40. Both editions:
    ld = 1.15 x 0.8 x 400 x 200 / (40 x sqrt 20) = 73600 / 178.885 = 411.44 mm.
    """

    TITLES = (
        "Continuity of minimum vertical reinforcement",
        "Embedment of continuing vertical bars",
        "Bar cut-off in a tension zone",
    )

    def test_rules_apply_only_to_terminated_bars_of_reinforced_walls(self):
        for edition in EDITIONS:
            continuous = calculate_wall(WallInput(edition=edition))
            urm = calculate_wall(
                WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0, vertical_bars_continuous=False)
            )
            for title in self.TITLES:
                self.assertIsNone(level(continuous, title))
                self.assertIsNone(level(urm, title))
            self.assertIsNone(continuous.detailing.continuing_embedment_required)
            self.assertEqual(trace(continuous, "continuing-bar embedment").value, "-")
            terminated = calculate_wall(cut(edition))
            for title in self.TITLES:
                self.assertIsNotNone(level(terminated, title))

    def test_minimum_vertical_steel_continuity_is_confirmed(self):
        for edition, clause in (("S304-14", "10.15.1.2 (a)/(b)"), ("S304:24", "11.15.1.2 a)/b)")):
            title = "Continuity of minimum vertical reinforcement"
            unconfirmed = calculate_wall(cut(edition))
            confirmed = calculate_wall(cut(edition, minimum_vertical_continuous_confirmed=True))
            self.assertEqual(level(unconfirmed, title), "blocked")
            self.assertEqual(level(confirmed, title), "pass")
            self.assertEqual(next(c.clause for c in confirmed.checks if c.title == title), clause)

    def test_continuing_bar_embedment_15m(self):
        # Required = 411.44 + max(d 4900, 12 x 16 = 192) = 5311.44 mm.
        title = "Embedment of continuing vertical bars"
        for edition, clause in (("S304-14", "12.4.8.4"), ("S304:24", "13.4.8.4")):
            blank = calculate_wall(cut(edition))
            self.assertAlmostEqual(blank.detailing.continuing_embedment_required, 5311.44, delta=0.01)
            self.assertEqual(level(blank, title), "blocked")
            self.assertIn("not entered", detail(blank, title))
            self.assertEqual(next(c.clause for c in blank.checks if c.title == title), clause)
            self.assertEqual(level(calculate_wall(cut(edition, continuing_bar_embedment=5300.0)), title), "blocked")
            self.assertEqual(level(calculate_wall(cut(edition, continuing_bar_embedment=5312.0)), title), "pass")
            self.assertAlmostEqual(float(trace(blank, "continuing-bar embedment").value), 5311.44, delta=0.01)

    def test_continuing_bar_embedment_25m_follows_each_edition_ld(self):
        # 25M (B6 values): S304-14 ld = 1028.59, S304:24 ld = 816.34; d = 4900.
        r14 = calculate_wall(cut("S304-14", bar_size="25M"))
        r24 = calculate_wall(cut("S304:24", bar_size="25M"))
        self.assertAlmostEqual(r14.detailing.continuing_embedment_required, 1028.59 + 4900.0, delta=0.01)
        self.assertAlmostEqual(r24.detailing.continuing_embedment_required, 816.34 + 4900.0, delta=0.01)

    def test_12db_governs_when_d_is_small(self):
        # lw = 400, 2-25M at e = 100: d = 300 < 12 db = 12 x 25.2 = 302.4 mm.
        # s = 200, 2s/3 = 133.3. S304-14 dcs = 50 -> ld = 1028.59;
        # S304:24 dcs = 95 -> 63 -> ld = 816.34.
        r14 = calculate_wall(cut("S304-14", length=400.0, bar_count=2, bar_size="25M"))
        r24 = calculate_wall(cut("S304:24", length=400.0, bar_count=2, bar_size="25M"))
        self.assertAlmostEqual(r14.detailing.continuing_embedment_required, 1028.59 + 302.4, delta=0.01)
        self.assertAlmostEqual(r24.detailing.continuing_embedment_required, 816.34 + 302.4, delta=0.01)

    def test_condition_a_s304_14(self):
        # Pd = 200 kN (override), no horizontal steel, Mf = 1000 kN m. dv = 0.8 lw
        # = 4000; Mf/(Vf dv) >= 1.0 for Vf <= 250 kN, so vm = 0.16 x 1 x sqrt 7.5
        # = 0.43818 MPa (10.10.2.1). Vr = 0.6 (0.43818 x 190 x 4000 + 0.25 x
        # 200000) = 0.6 x 383015 = 229.81 kN; 2/3 Vr = 153.21 kN.
        title = "Bar cut-off in a tension zone"
        within = calculate_wall(cut(dead_load_compression=200.0, factored_shear=150.0))
        above = calculate_wall(cut(dead_load_compression=200.0, factored_shear=155.0))
        self.assertAlmostEqual(within.shear.resistance, 229.81, delta=0.01)
        self.assertEqual(level(within, title), "pass")
        self.assertIn("2/3 Vr = 153.2 kN", detail(within, title))
        self.assertEqual(level(above, title), "blocked")
        self.assertEqual(next(c.clause for c in above.checks if c.title == title), "12.4.8.5")

    def test_condition_b_s304_14(self):
        # Pd = 200 kN, bond beams 15M, Av = 200 mm2 at s = 200, fy 400; Vf = 340,
        # Mf = 1360 (Mf/(Vf dv) = 1.0). Vm = 229.81 kN (above); Vs = 0.6 x 0.85
        # x 200 x 400 x 4000 / 200 = 816.0 kN; Vr,max = 0.4 x 0.6 x sqrt 7.5 x
        # 190 x 4000 = 499.52 kN = Vr. a): 340 > 2/3 x 499.52 = 333.02.
        # b): Av required = (340000 - 229809) x 200 / (0.6 x 0.85 x 400 x 4000)
        # = 27.01 mm2; excess = 172.99 >= bw s/(3 fy) = 190 x 200 / 1200 = 31.67;
        # s = 200 <= d/(8 beta_b) = 4900 / 8 = 612.5. Pass.
        title = "Bar cut-off in a tension zone"
        result = calculate_wall(
            cut(dead_load_compression=200.0, factored_shear=340.0, factored_moment=1360.0, **BOND_BEAM_15M)
        )
        self.assertAlmostEqual(result.shear.resistance, 499.52, delta=0.01)
        self.assertAlmostEqual(result.shear.required_horizontal_area, 27.01, delta=0.01)
        self.assertEqual(level(result, title), "pass")
        self.assertIn("200.0 - 27.0 = 173.0", detail(result, title))
        self.assertIn("bw s/(3 fy)", detail(result, title))
        # Without the horizontal steel neither condition holds.
        bare = calculate_wall(cut(dead_load_compression=200.0, factored_shear=340.0, factored_moment=1360.0))
        self.assertEqual(level(bare, title), "blocked")

    def test_condition_b_spacing_and_beta_b(self):
        # lw = hw = 2000, 3-15M (d = 1900, dv = 1600), Pd = 200, Vf = 150,
        # Mf = 240 (Mf/(Vf dv) = 1.0). Vm = 0.6 (0.43818 x 190 x 1600 + 50000)
        # = 109.92 kN; Vr,max = 0.24 sqrt 7.5 x 190 x 1600 = 199.81 kN = Vr
        # (Vs >= 163.2 kN). a): 150 > 133.21.
        # s = 400: Av required = 40076 x 400 / (0.51 x 400 x 1600) = 49.11;
        # excess 150.89 >= 190 x 400 / 1200 = 63.33, but s = 400 > 1900/8 =
        # 237.5: blocked. beta_b = 0.5: 1900/4 = 475 >= 400: pass.
        # s = 200: required 24.56, excess 175.44 >= 31.67, 200 <= 237.5: pass.
        title = "Bar cut-off in a tension zone"
        squat = dict(length=2000.0, height=2000.0, bar_count=3, dead_load_compression=200.0,
                     factored_shear=150.0, factored_moment=240.0, **BOND_BEAM_15M)
        wide = calculate_wall(cut(horizontal_reinforcement_spacing=400.0, **squat))
        self.assertAlmostEqual(wide.shear.resistance, 199.81, delta=0.01)
        self.assertAlmostEqual(wide.shear.required_horizontal_area, 49.11, delta=0.01)
        self.assertEqual(level(wide, title), "blocked")
        self.assertIn("s = 400 mm > d/(8 beta_b) = 1900/(8 x 1.00) = 238 mm", detail(wide, title))
        half = calculate_wall(cut(horizontal_reinforcement_spacing=400.0, cutoff_area_ratio=0.5, **squat))
        self.assertEqual(level(half, title), "pass")
        close = calculate_wall(cut(horizontal_reinforcement_spacing=200.0, **squat))
        self.assertAlmostEqual(close.shear.required_horizontal_area, 24.56, delta=0.01)
        self.assertEqual(level(close, title), "pass")

    def test_s304_24_conditions(self):
        # S304:24 simplified route (11.10.2) as the app applies it with the
        # minimum Av: beta = 0.18, theta = 42 deg, f'm = 9.0 MPa, dv = 4000,
        # phi_m = 0.6, phi_s = 0.85. Vm = 0.6 x 0.18 x 3 x 190 x 4000 = 246.24 kN;
        # cot 42 = 1.110613; Vr,max = 0.25 x 0.6 x 9 x 190 x 4000 = 1026.0 kN.
        # Av 200 @ 200: Vs = 0.85 x 200 x 400 x 4000 x 1.110613 / 200 = 1510.43
        # -> Vr = 1026.0. Vf = 680 <= 684.0: a) passes. Vf = 700: a) fails;
        # b) Av required = 453760 x 200 / 1510433 = 60.08, excess 139.92 >=
        # t s/(3 fy) = 31.67, s 200 <= 612.5: pass.
        # Av 400 @ 800: Vs = 755.22, Vr = 1001.46, 2/3 = 667.64 < 700;
        # required = 453760 x 800 / 1510433 = 240.33, excess 159.67 >= 190 x
        # 800 / 1200 = 126.67; s = 800 > 612.5: blocked; beta_b = 0.75:
        # 4900 / 6 = 816.7 >= 800: pass.
        title = "Bar cut-off in a tension zone"
        simplified = dict(shear_method="Simplified", **BOND_BEAM_15M)
        a = calculate_wall(cut("S304:24", factored_shear=680.0, **simplified))
        self.assertAlmostEqual(a.shear.resistance, 1026.0, delta=0.01)
        self.assertEqual(level(a, title), "pass")
        self.assertIn("<= 2/3 Vr = 684.0 kN", detail(a, title))
        b = calculate_wall(cut("S304:24", factored_shear=700.0, **simplified))
        self.assertAlmostEqual(b.shear.required_horizontal_area, 60.08, delta=0.01)
        self.assertEqual(level(b, title), "pass")
        self.assertIn("t s/(3 fy)", detail(b, title))
        self.assertEqual(next(c.clause for c in b.checks if c.title == title), "13.4.8.5")
        sparse = dict(simplified, horizontal_reinforcement_area=400.0, horizontal_reinforcement_spacing=800.0)
        wide = calculate_wall(cut("S304:24", factored_shear=700.0, **sparse))
        self.assertAlmostEqual(wide.shear.resistance, 1001.46, delta=0.01)
        self.assertAlmostEqual(wide.shear.required_horizontal_area, 240.33, delta=0.01)
        self.assertEqual(level(wide, title), "blocked")
        relaxed = calculate_wall(cut("S304:24", factored_shear=700.0, cutoff_area_ratio=0.75, **sparse))
        self.assertEqual(level(relaxed, title), "pass")

    def test_s304_24_excess_area_short(self):
        # Av 200 @ 800 (>= the 11.10.2 minimum, beta = 0.18), beta_b = 0.75:
        # Vs = 0.85 x 200 x 400 x 4000 x 1.110613 / 800 = 377.61 kN; Vr =
        # 246.24 + 377.61 = 623.85 kN; 2/3 Vr = 415.90 kN.
        # Vf = 430: a) fails; Av required = (430000 - 246240) x 800 /
        # (0.85 x 400 x 4000 x 1.110613) = 97.33; excess 102.67 < t s/(3 fy)
        # = 190 x 800 / 1200 = 126.67 (s = 800 <= 4900/6 = 816.7): blocked.
        # Vf = 400 <= 415.90: a) passes.
        title = "Bar cut-off in a tension zone"
        sparse = dict(BOND_BEAM_15M, shear_method="Simplified", horizontal_reinforcement_spacing=800.0, cutoff_area_ratio=0.75)
        short = calculate_wall(cut("S304:24", factored_shear=430.0, **sparse))
        self.assertAlmostEqual(short.shear.resistance, 623.85, delta=0.01)
        self.assertAlmostEqual(short.shear.required_horizontal_area, 97.33, delta=0.01)
        self.assertEqual(level(short, title), "blocked")
        self.assertIn("102.7 mm2 per s (not >= t s/(3 fy) = 190 x 800/(3 x 400) = 126.7 mm2)", detail(short, title))
        self.assertEqual(level(calculate_wall(cut("S304:24", factored_shear=400.0, **sparse)), title), "pass")

    def test_inputs_are_validated(self):
        from in_plane_engine import CalculationError

        for changes in (dict(continuing_bar_embedment=-1.0), dict(cutoff_area_ratio=0.0), dict(cutoff_area_ratio=1.2)):
            with self.assertRaises(CalculationError):
                calculate_wall(cut(**changes))

if __name__ == "__main__":
    unittest.main()
