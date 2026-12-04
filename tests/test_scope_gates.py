"""Scope gates from the 2026-12-03 audit (group 1: A1 seismic, A2 column-sized
members, A11 construction confirmations).

Every expected number below is worked by hand from the clause text; none is
taken from an engine helper. PDF page numbers refer to the supplied S304-14
(August 2014) file and to the current CSA S304:24 print (April 2024, incl.
June 2025 errata; 182 PDF pages).
"""

from dataclasses import replace
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from in_plane_engine import CalculationError, WallInput, calculate_wall  # noqa: E402


def level(result, title):
    matches = [c.level for c in result.checks if c.title == title]
    if not matches:
        return None
    assert len(matches) == 1, (title, matches)
    return matches[0]


def detail(result, title):
    return next(c.detail for c in result.checks if c.title == title)


def seismic(edition, high=True, **changes):
    """Fully grouted 5000 x 3000 x 190 wall, 5-15M (s = 4800/4 = 1200 mm)."""
    hazard = (
        {"ie_fa_sa02": 0.40 if high else 0.20}
        if edition == "S304-14"
        else {"seismic_category": "SC3" if high else "SC2"}
    )
    base = WallInput(
        edition=edition,
        length=5000.0,
        height=3000.0,
        bar_count=5,
        bar_size="15M",
        factored_axial=200.0,
        factored_moment=300.0,
        factored_shear=40.0,
        **hazard,
    )
    return replace(base, **changes)


BOND_BEAM_15M = dict(
    horizontal_reinforcement_type="Bond beam bars",
    horizontal_bar_size="15M",
    horizontal_reinforcement_area=200.0,
    horizontal_anchorage_confirmed=True,
    horizontal_continuity_confirmed=True,
)


class SeismicApplicability(unittest.TestCase):
    """A1: 4.5.1 (p39), 16.2.1 (p115) / 5.5.1 (p45), 17.2.1 (p132)."""

    def test_missing_basis_blocks_each_edition(self):
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(WallInput(edition=edition))
            self.assertEqual(level(result, "Seismic applicability not stated"), "blocked")
        # Each edition reads only its own input: S304-14 needs IEFaSa(0.2),
        # S304:24 needs the Seismic Category.
        only_category = calculate_wall(WallInput(edition="S304-14", seismic_category="SC1"))
        self.assertEqual(level(only_category, "Seismic applicability not stated"), "blocked")
        only_index = calculate_wall(WallInput(edition="S304:24", ie_fa_sa02=0.1))
        self.assertEqual(level(only_index, "Seismic applicability not stated"), "blocked")
        stated = calculate_wall(WallInput(edition="S304:24", seismic_category="SC1"))
        self.assertIsNone(level(stated, "Seismic applicability not stated"))

    def test_invalid_seismic_inputs_are_rejected(self):
        for changes in ({"ie_fa_sa02": -0.1}, {"ie_fa_sa02": float("nan")}, {"seismic_category": "SC5"}, {"seismic_category": "sc3"}):
            with self.subTest(changes=changes), self.assertRaises(CalculationError):
                calculate_wall(replace(WallInput(), **changes))

    def test_unreinforced_masonry_ban_at_threshold(self):
        urm = WallInput(wall_type="Unreinforced masonry", bar_count=0, length=3000.0, height=3000.0,
                        factored_axial=60.0, factored_moment=40.0, factored_shear=10.0)
        # 4.5.1: "greater than or equal to 0.35" -> 0.35 is banned, 0.349 is not.
        for value, expected in ((0.35, "blocked"), (0.349, "pass"), (0.80, "blocked")):
            result = calculate_wall(replace(urm, ie_fa_sa02=value))
            self.assertEqual(level(result, "Seismic limitation on unreinforced masonry"), expected, value)
        # 5.5.1: SC3 or SC4 banned; SC1 and SC2 permitted.
        for category, expected in (("SC1", "pass"), ("SC2", "pass"), ("SC3", "blocked"), ("SC4", "blocked")):
            result = calculate_wall(replace(urm, edition="S304:24", seismic_category=category))
            self.assertEqual(level(result, "Seismic limitation on unreinforced masonry"), expected, category)
            # The reinforced-wall seismic rules are not applied to URM.
            self.assertIsNone(level(result, "Seismic minimum vertical reinforcement"))

    def test_unreinforced_not_combined_gate(self):
        # 4.5.3 (p40) / 5.5.3 (p46): applies to URM at any seismic level.
        for edition, hazard in (("S304-14", {"ie_fa_sa02": 0.1}), ("S304:24", {"seismic_category": "SC1"})):
            urm = WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0, **hazard)
            title = "Unreinforced shear wall not combined with reinforced shear walls"
            self.assertEqual(level(calculate_wall(urm), title), "blocked")
            self.assertEqual(level(calculate_wall(replace(urm, urm_not_combined_confirmed=True)), title), "pass")
            clause = next(c.clause for c in calculate_wall(urm).checks if c.title == title)
            self.assertEqual(clause, "4.5.3 / 16.2.2" if edition == "S304-14" else "5.5.3 / 17.2.2")
        reinforced = calculate_wall(WallInput(ie_fa_sa02=0.1))
        self.assertIsNone(level(reinforced, "Unreinforced shear wall not combined with reinforced shear walls"))

    def test_low_seismic_reinforced_wall_has_no_seismic_minimum(self):
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(seismic(edition, high=False))
            self.assertEqual(level(result, "Seismic minimum reinforcement applicability"), "pass")
            self.assertIsNone(level(result, "Seismic minimum horizontal reinforcement"))
            self.assertIsNone(level(result, "Clause 16 SFRS requirements"))
            self.assertIsNone(level(result, "Clause 17 SFRS requirements"))


class SeismicMinimumReinforcement(unittest.TestCase):
    """A1: 16.4.5.1, 16.4.5.3, 16.4.5.4 (p117), 16.5.2 (p118) /
    17.4.5.1 (p135), 17.4.5.3, 17.4.5.4, 17.5.2 (p136)."""

    def test_vertical_only_wall_fails_horizontal_and_total(self):
        # rho_v = 5 x 200 / (190 x 5000) = 1000 / 950000 = 0.105 %  >= 0.067 %
        # rho_h = 0 (no horizontal steel); sum = 0.105 % < 0.200 %.
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(seismic(edition))
            self.assertEqual(level(result, "Seismic minimum vertical reinforcement"), "pass")
            self.assertIn("0.105%", detail(result, "Seismic minimum vertical reinforcement"))
            self.assertEqual(level(result, "Seismic minimum horizontal reinforcement"), "blocked")
            self.assertEqual(level(result, "Seismic minimum total reinforcement"), "blocked")
            self.assertEqual(level(result, "Seismic horizontal reinforcement spacing and continuity"), "blocked")

    def test_bond_beam_ratio_and_sum(self):
        for edition in ("S304-14", "S304:24"):
            # 15M bond beams at 1200: rho_h = 200 / (190 x 1200) = 0.0877 %;
            # sum = 0.1053 + 0.0877 = 0.1930 % < 0.200 % -> total fails.
            at_1200 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1200.0, **BOND_BEAM_15M))
            self.assertEqual(level(at_1200, "Seismic minimum horizontal reinforcement"), "pass")
            self.assertIn("0.088%", detail(at_1200, "Seismic minimum horizontal reinforcement"))
            self.assertEqual(level(at_1200, "Seismic minimum total reinforcement"), "blocked")
            self.assertIn("0.193%", detail(at_1200, "Seismic minimum total reinforcement"))
            self.assertEqual(level(at_1200, "Seismic horizontal reinforcement spacing and continuity"), "pass")
            # At 1000: rho_h = 200 / 190000 = 0.1053 %; sum = 0.2105 % >= 0.2 %.
            at_1000 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1000.0, **BOND_BEAM_15M))
            self.assertEqual(level(at_1000, "Seismic minimum total reinforcement"), "pass")
            self.assertIn("0.211%", detail(at_1000, "Seismic minimum total reinforcement"))
            # 16.4.5.4 (b) / 17.4.5.4 b): bond beams only, s <= 1200 mm.
            at_1400 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1400.0, **BOND_BEAM_15M))
            self.assertEqual(level(at_1400, "Seismic horizontal reinforcement spacing and continuity"), "blocked")

    def test_minimum_ratio_boundaries(self):
        for edition in ("S304-14", "S304:24"):
            # Vertical, 10M bars: rho_v = n x 100 / (190 x 5000).
            # n = 6 -> 0.0632 % < 0.067 %; n = 7 -> 0.0737 % >= 0.067 %.
            six = calculate_wall(seismic(edition, bar_size="10M", bar_count=6))
            seven = calculate_wall(seismic(edition, bar_size="10M", bar_count=7))
            self.assertEqual(level(six, "Seismic minimum vertical reinforcement"), "blocked")
            self.assertIn("0.063%", detail(six, "Seismic minimum vertical reinforcement"))
            self.assertEqual(level(seven, "Seismic minimum vertical reinforcement"), "pass")
            # Horizontal, one 10M bond-beam bar: rho_h = 100 / (190 s).
            # s = 800 -> 0.0658 % < 0.067 %; s = 780 -> 0.0675 % >= 0.067 %.
            ten_m = dict(BOND_BEAM_15M, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0)
            at_800 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=800.0, **ten_m))
            at_780 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=780.0, **ten_m))
            self.assertEqual(level(at_800, "Seismic minimum horizontal reinforcement"), "blocked")
            self.assertIn("0.066%", detail(at_800, "Seismic minimum horizontal reinforcement"))
            self.assertEqual(level(at_780, "Seismic minimum horizontal reinforcement"), "pass")

    def test_vertical_spacing_cap_of_1200(self):
        # t = 240: 6(t + 10) = 1500 > 1200, so the 1200 mm cap governs.
        # L = 4300, 4 bars: s = 4100 / 3 = 1366.7 mm > 1200 mm.
        thick = dict(thickness=240.0, face_shell_thickness=38.6, length=4300.0, bar_count=4)
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(seismic(edition, **thick))
            self.assertEqual(level(result, "Seismic vertical reinforcement spacing"), "blocked")
            self.assertIn("= 1200 mm", detail(result, "Seismic vertical reinforcement spacing"))

    def test_horizontal_steel_counts_only_when_continuous(self):
        for edition in ("S304-14", "S304:24"):
            wall = seismic(edition, horizontal_reinforcement_spacing=1000.0, **BOND_BEAM_15M)
            loose = calculate_wall(replace(wall, horizontal_continuity_confirmed=False))
            self.assertIn("0.000%", detail(loose, "Seismic minimum horizontal reinforcement"))
            self.assertEqual(level(loose, "Seismic minimum horizontal reinforcement"), "blocked")
            self.assertEqual(level(loose, "Seismic horizontal reinforcement spacing and continuity"), "blocked")

    def test_seismic_horizontal_steel_does_not_need_the_shear_anchorage(self):
        # Review 2026-12-03. 16.4.5.1 / 16.4.5.4 (S304-14 p117) and 17.4.5.1
        # (S304:24 p135) / 17.4.5.4 (p136): seismic horizontal steel is
        # continuous over the wall length and develops fy at corners and
        # splices to Clause 12 / 13. The hook or mechanical anchorage of
        # 12.4.11.2 (p103) / 13.4.11.2 (p120) is for "transverse reinforcement
        # provided for shear" only.
        # Reviewer's wall: 5000 x 5000 x 190 fully grouted, 6-15M (s = 4800 / 5
        # = 960 mm), 15M bond beams at 1200 mm, continuous, 600 mm development
        # available (ld = 411 mm), anchorage box not ticked.
        # rho_h = 200 / (190 x 1200) = 0.0877 % >= 0.067 %;
        # rho_v = 6 x 200 / (190 x 5000) = 0.1263 % >= 0.067 %; sum = 0.2140 % >= 0.2 %.
        steel = dict(BOND_BEAM_15M, horizontal_anchorage_confirmed=False, horizontal_reinforcement_spacing=1200.0)
        for edition in ("S304-14", "S304:24"):
            wall = seismic(edition, height=5000.0, bar_count=6, factored_moment=500.0, factored_shear=0.0, **steel)
            result = calculate_wall(wall)
            # Vf = 0: the steel is not required for in-plane shear (10.15.1.4 / 11.15.1.4).
            self.assertFalse(result.shear.horizontal_steel_required)
            self.assertEqual(level(result, "Seismic minimum horizontal reinforcement"), "pass")
            self.assertIn("0.088%", detail(result, "Seismic minimum horizontal reinforcement"))
            self.assertEqual(level(result, "Seismic minimum total reinforcement"), "pass")
            self.assertIn("0.214%", detail(result, "Seismic minimum total reinforcement"))
            self.assertEqual(level(result, "Seismic horizontal reinforcement spacing and continuity"), "pass")
            # The steel is still not credited in Vs without the 12.4.11.2 / 13.4.11.2 anchorage.
            self.assertEqual(result.shear.steel_resistance, 0.0)
            self.assertEqual(level(result, "Horizontal shear-reinforcement anchorage"), "warning")
            # Where the steel is required for shear, the anchorage rule still blocks.
            needed = calculate_wall(replace(wall, factored_shear=2000.0))
            self.assertTrue(needed.shear.horizontal_steel_required)
            self.assertEqual(level(needed, "Horizontal shear-reinforcement anchorage"), "blocked")
            self.assertEqual(level(needed, "Seismic minimum horizontal reinforcement"), "pass")
            # Its own Clause 12 / 13 detailing is still needed: 300 mm available < ld = 411 mm
            # (12.4.2.3 / 13.4.2.3), so the bar does not develop fy and is not counted.
            short = calculate_wall(replace(wall, available_horizontal_development=300.0))
            self.assertEqual(level(short, "Seismic minimum horizontal reinforcement"), "blocked")
            self.assertIn("0.000%", detail(short, "Seismic minimum horizontal reinforcement"))
            self.assertIn("not counted", detail(short, "Seismic minimum horizontal reinforcement"))

    def test_joint_reinforcement_limit_400(self):
        joint = dict(BOND_BEAM_15M, horizontal_reinforcement_type="Joint reinforcement", horizontal_reinforcement_area=21.0)
        for edition in ("S304-14", "S304:24"):
            # 16.4.5.4 (a): joint reinforcement only, s <= 400 mm.
            at_400 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=400.0, **joint))
            self.assertEqual(level(at_400, "Seismic horizontal reinforcement spacing and continuity"), "pass")
            # rho_h = 21 / (190 x 400) = 0.028 % < 0.067 %.
            self.assertIn("0.028%", detail(at_400, "Seismic minimum horizontal reinforcement"))
            self.assertEqual(level(at_400, "Seismic minimum horizontal reinforcement"), "blocked")
            at_600 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=600.0, **joint))
            self.assertEqual(level(at_600, "Seismic horizontal reinforcement spacing and continuity"), "blocked")

    def test_vertical_spacing_general_and_conventional_limits(self):
        # t = 190: 16.4.5.3 limit = min(6 x 200, 1200) = 1200 mm (not exceed).
        # 4 bars: s = (5000 - 200) / 3 = 1600 mm.
        cases = (
            ("S304-14", {"ie_fa_sa02": 0.50}, False, "blocked"),  # 1600 > 1200
            ("S304-14", {"ie_fa_sa02": 0.50}, True, "pass"),  # 16.5.2(a): < min(12 x 200, 2400) = 2400
            ("S304-14", {"ie_fa_sa02": 0.80}, True, "blocked"),  # 16.5.2(b): < 1200
            ("S304:24", {"seismic_category": "SC3"}, False, "blocked"),
            ("S304:24", {"seismic_category": "SC3"}, True, "pass"),  # 17.5.2 a)
            ("S304:24", {"seismic_category": "SC4"}, True, "blocked"),  # 17.5.2 b)
        )
        for edition, hazard, conventional, expected in cases:
            wall = replace(seismic(edition), bar_count=4, seismic_conventional_construction=conventional, **hazard)
            result = calculate_wall(wall)
            self.assertEqual(level(result, "Seismic vertical reinforcement spacing"), expected, (edition, hazard, conventional))

    def test_vertical_spacing_boundaries_follow_the_wording(self):
        # 5 bars at s = 1200 exactly. 16.4.5.3 "shall not exceed" 1200 -> pass.
        # 16.5.2(b) for IEFaSa(0.2) >= 0.75: "less than" 1200 -> blocked.
        general = calculate_wall(seismic("S304-14", ie_fa_sa02=0.75))
        self.assertEqual(level(general, "Seismic vertical reinforcement spacing"), "pass")
        conventional = calculate_wall(seismic("S304-14", ie_fa_sa02=0.75, seismic_conventional_construction=True))
        self.assertEqual(level(conventional, "Seismic vertical reinforcement spacing"), "blocked")
        # t = 140: 6(t + 10) = 900 < 1200, so the limit is 900 mm; 6 bars at
        # s = 4800 / 5 = 960 mm fail; conventional SC3: 12 x 150 = 1800 mm.
        thin = dict(thickness=140.0, face_shell_thickness=26.0, bar_count=6)
        self.assertEqual(level(calculate_wall(seismic("S304:24", **thin)), "Seismic vertical reinforcement spacing"), "blocked")
        self.assertEqual(
            level(calculate_wall(seismic("S304:24", seismic_conventional_construction=True, **thin)), "Seismic vertical reinforcement spacing"),
            "pass",
        )

    def test_conventional_construction_spacing_applies_below_threshold(self):
        # 16.5.2(a) / 17.5.2 a) apply to Rd = 1.5 walls at any hazard level.
        # t = 140: less than min(12 x 150, 2400) = 1800 mm.
        thin = dict(thickness=140.0, face_shell_thickness=26.0, seismic_conventional_construction=True)
        for edition in ("S304-14", "S304:24"):
            four_bars = calculate_wall(seismic(edition, high=False, bar_count=4, **thin))  # s = 1600
            self.assertEqual(level(four_bars, "Seismic vertical reinforcement spacing"), "pass")
            clause = next(c.clause for c in four_bars.checks if c.title == "Seismic vertical reinforcement spacing")
            self.assertEqual(clause, "16.5.2" if edition == "S304-14" else "17.5.2")
            three_bars = calculate_wall(seismic(edition, high=False, bar_count=3, **thin))  # s = 2400
            self.assertEqual(level(three_bars, "Seismic vertical reinforcement spacing"), "blocked")
            # L = 3900, 3 bars: s = 3700 / 2 = 1850 mm, not less than 1800 mm.
            short = calculate_wall(seismic(edition, high=False, bar_count=3, length=3900.0, **thin))
            self.assertEqual(level(short, "Seismic vertical reinforcement spacing"), "blocked")
            cut = calculate_wall(seismic(edition, high=False, bar_count=4, vertical_bars_continuous=False, **thin))
            self.assertEqual(level(cut, "Seismic vertical reinforcement continuity"), "blocked")
            # Without the Rd = 1.5 declaration nothing seismic is checked below the threshold.
            plain = calculate_wall(seismic(edition, high=False, bar_count=3, thickness=140.0, face_shell_thickness=26.0))
            self.assertIsNone(level(plain, "Seismic vertical reinforcement spacing"))

    def test_conventional_spacing_cap_of_2400_governs_for_thick_walls(self):
        # Review 2026-12-03. 16.5.2(a) (S304-14 p118) / 17.5.2 a) (S304:24 p136): less than the
        # lesser of 12(t + 10) and 2400 mm. For t = 240, 12 x 250 = 3000 mm, so 2400 mm governs.
        # L = 5200, 3 bars: s = (5200 - 200) / 2 = 2500 mm, not less than 2400: blocked.
        # L = 4800, 3 bars: s = (4800 - 200) / 2 = 2300 mm: pass. Only the spacing check is read.
        thick = dict(thickness=240.0, face_shell_thickness=38.6, bar_count=3, seismic_conventional_construction=True)
        for edition in ("S304-14", "S304:24"):
            wide = calculate_wall(seismic(edition, length=5200.0, **thick))
            self.assertEqual(level(wide, "Seismic vertical reinforcement spacing"), "blocked")
            self.assertIn("s_v = 2500.0 mm", detail(wide, "Seismic vertical reinforcement spacing"))
            self.assertIn("= 2400 mm", detail(wide, "Seismic vertical reinforcement spacing"))
            narrow = calculate_wall(seismic(edition, length=4800.0, **thick))
            self.assertEqual(level(narrow, "Seismic vertical reinforcement spacing"), "pass")
            # General limit for t = 240: min(6 x 250, 1200) = 1200 mm, so 2300 mm fails without Rd = 1.5.
            general = calculate_wall(seismic(edition, length=4800.0, **dict(thick, seismic_conventional_construction=False)))
            self.assertEqual(level(general, "Seismic vertical reinforcement spacing"), "blocked")

    def test_vertical_seismic_steel_must_be_continuous(self):
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(seismic(edition, vertical_bars_continuous=False))
            self.assertEqual(level(result, "Seismic vertical reinforcement continuity"), "blocked")
            self.assertEqual(level(calculate_wall(seismic(edition)), "Seismic vertical reinforcement continuity"), "pass")

    def test_cut_off_bars_pass_once_the_continuing_bars_are_confirmed(self):
        # Review 2026-12-03. 16.4.5.3 (S304-14 p117) / 17.4.5.3 (S304:24 p136):
        # "this reinforcement shall be continuous" is the seismic reinforcement;
        # bars beyond it may be cut off under 12.4.8 (p102) / 13.4.8 (p118).
        # Wall from the review: 5000 x 5000 x 190, 13-15M at 400 mm, every second
        # bar cut off. The 7 continuing bars are at 800 mm <= min(6 x 200, 1200) =
        # 1200 mm and give rho_v = 7 x 200 / (190 x 5000) = 0.147 % >= 0.067 %;
        # with 15M bond beams at 1200 mm (0.088 %) the sum is 0.235 % >= 0.2 %.
        # The app cannot see which bars continue, so it asks for a confirmation.
        for edition in ("S304-14", "S304:24"):
            wall = seismic(edition, height=5000.0, bar_count=13, vertical_bars_continuous=False,
                           horizontal_reinforcement_spacing=1200.0, **BOND_BEAM_15M)
            title = "Seismic vertical reinforcement continuity"
            unconfirmed = calculate_wall(wall)
            self.assertEqual(level(unconfirmed, title), "blocked")
            self.assertIn("Not yet confirmed", detail(unconfirmed, title))
            self.assertIn("12.4.8" if edition == "S304-14" else "13.4.8", detail(unconfirmed, title))
            confirmed = calculate_wall(replace(wall, seismic_vertical_continuous_confirmed=True))
            self.assertEqual(level(confirmed, title), "pass")
            self.assertIn("16.4.5.1" if edition == "S304-14" else "17.4.5.1", detail(confirmed, title))
            # The confirmation is not used when the bars are continuous.
            continuous = calculate_wall(replace(wall, vertical_bars_continuous=True))
            self.assertEqual(level(continuous, title), "pass")
            # Conventional construction below the threshold (16.5.2 p118 / 17.5.2
            # p136): same rule, same confirmation.
            low = seismic(edition, high=False, bar_count=4, vertical_bars_continuous=False,
                          seismic_conventional_construction=True)
            self.assertEqual(level(calculate_wall(low), title), "blocked")
            self.assertEqual(level(calculate_wall(replace(low, seismic_vertical_continuous_confirmed=True)), title), "pass")

    def test_2014_panel_edge_15m_rule(self):
        # 16.4.5.1 (2014): one 15M equivalent around each masonry panel.
        # S304:24 17.4.5.1 keeps it only around openings > 1000 mm.
        self.assertEqual(level(calculate_wall(seismic("S304-14")), "Seismic reinforcement at panel edges"), "pass")
        small = calculate_wall(seismic("S304-14", bar_size="10M"))
        self.assertEqual(level(small, "Seismic reinforcement at panel edges"), "blocked")
        self.assertIsNone(level(calculate_wall(seismic("S304:24", bar_size="10M")), "Seismic reinforcement at panel edges"))

    def test_sfrs_confirmation_gate(self):
        for edition, title in (("S304-14", "Clause 16 SFRS requirements"), ("S304:24", "Clause 17 SFRS requirements")):
            self.assertEqual(level(calculate_wall(seismic(edition)), title), "blocked")
            self.assertEqual(level(calculate_wall(seismic(edition, seismic_sfrs_confirmed=True)), title), "pass")

    def test_running_bond_for_seismic_shear_walls(self):
        # 16.1.2 (p114) / 17.1.2 (p132).
        for edition in ("S304-14", "S304:24"):
            stack = calculate_wall(seismic(edition, bond_pattern="Stack pattern"))
            self.assertEqual(level(stack, "Running bond for seismic shear wall"), "blocked")
            self.assertEqual(level(calculate_wall(seismic(edition)), "Running bond for seismic shear wall"), "pass")
            # Below the threshold the app cannot tell whether the wall is part
            # of a Clause 16 / 17 SFRS: information only.
            low_stack = calculate_wall(seismic(edition, high=False, bond_pattern="Stack pattern"))
            self.assertEqual(level(low_stack, "Running bond for seismic shear wall"), "warning")

    def test_compliant_seismic_wall_clears_the_seismic_checks(self):
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(
                seismic(edition, horizontal_reinforcement_spacing=1000.0, seismic_sfrs_confirmed=True, **BOND_BEAM_15M)
            )
            seismic_titles = [c for c in result.checks if "eismic" in c.title or "SFRS" in c.title]
            self.assertTrue(seismic_titles)
            self.assertEqual([c.title for c in seismic_titles if c.level != "pass"], [])


class ColumnSizedMembers(unittest.TestCase):
    """A2: definition 'Column' 2.2 (S304-14 p24) / 3.1 (S304:24 p28);
    7.1.2 (p49) / 8.1.2 (p56); 10.1.2 (p72), 10.15.4 (p85) / 11.1.2 (p86),
    11.15.4 (p102)."""

    URM = dict(wall_type="Unreinforced masonry", bar_count=0, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)

    def test_definition_uses_strict_limits(self):
        # t = 190: 5(t + 10) = 1000 mm, 3(t + 10) = 600 mm.
        for edition in ("S304-14", "S304:24"):
            hollow = WallInput(edition=edition, length=500.0, height=3000.0, **self.URM)
            self.assertEqual(level(calculate_wall(hollow), "Column-sized member"), "blocked")
            self.assertIsNone(level(calculate_wall(replace(hollow, length=600.0)), "Column-sized member"))  # 600 is not < 600
            self.assertIsNone(level(calculate_wall(replace(hollow, height=1000.0)), "Column-sized member"))  # 1000 is not > 1000
            self.assertEqual(level(calculate_wall(replace(hollow, length=599.0, height=1001.0)), "Column-sized member"), "blocked")
            trace = {t.variable: t.value for t in calculate_wall(hollow).trace}
            self.assertEqual(trace["member type"], "column-sized")
        # t = 140: 5(t + 10) = 750 mm, 3(t + 10) = 450 mm.
        thin = WallInput(length=440.0, height=800.0, thickness=140.0, face_shell_thickness=26.0, **self.URM)
        self.assertEqual(level(calculate_wall(thin), "Column-sized member"), "blocked")
        self.assertIsNone(level(calculate_wall(replace(thin, length=450.0)), "Column-sized member"))

    def test_unreinforced_column_must_be_solid_or_grouted(self):
        for edition, clause in (("S304-14", "2.2 / 7.1.2"), ("S304:24", "3.1 / 8.1.2")):
            base = WallInput(edition=edition, length=500.0, height=3000.0, **self.URM)
            for condition, expected in (("Hollow ungrouted", "blocked"), ("Fully grouted hollow", "pass"), ("Solid units", "pass")):
                result = calculate_wall(replace(base, unreinforced_condition=condition))
                self.assertEqual(level(result, "Column-sized member"), expected, condition)
                self.assertEqual(next(c.clause for c in result.checks if c.title == "Column-sized member"), clause)

    def test_partially_grouted_column_size_is_blocked(self):
        # 2-15M at 100 mm from each end of a 580 mm pier: s = 380 mm.
        for edition in ("S304-14", "S304:24"):
            pier = WallInput(edition=edition, wall_type="Partially grouted reinforced masonry", length=580.0, height=3000.0,
                             bar_count=2, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            self.assertEqual(level(calculate_wall(pier), "Column-sized member"), "blocked")
            # A 600 mm partially grouted pier is a wall, not a column.
            self.assertIsNone(level(calculate_wall(replace(pier, length=600.0)), "Column-sized member"))

    def test_fully_grouted_column_size_is_a_wall_element(self):
        # 10.15.4.2 needs a bar at each corner; the centred-bar model has none,
        # so 10.15.4.3 applies: wall element, grouted solid (fully grouted).
        # rho = 2 x 200 / (190 x 580) = 0.36 %.
        for edition, clause in (("S304-14", "2.2 / 10.1.2 / 10.15.4.3"), ("S304:24", "3.1 / 11.1.2 / 11.15.4.3")):
            pier = WallInput(edition=edition, length=580.0, height=3000.0, bar_count=2,
                             factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            result = calculate_wall(pier)
            self.assertEqual(level(result, "Column-sized member"), "pass")
            check = next(c for c in result.checks if c.title == "Column-sized member")
            self.assertEqual(check.clause, clause)
            self.assertIn("0.36%", check.detail)


class ConstructionConfirmations(unittest.TestCase):
    """A11: 7.1.4 (p49), 10.1.3 (p72), 12.5.2.2 (p104), 12.2.5 (p98) -> 12.1.4
    (p97) / 8.1.4 (p56), 11.1.3 (p87), 13.5.2.2 (p121), 13.2.5 -> 13.1.4 (p114)."""

    def test_toothed_joint_confirmation_for_every_wall_type(self):
        cases = (
            ("S304-14", "Fully grouted reinforced masonry", "10.1.3"),
            ("S304-14", "Unreinforced masonry", "7.1.4"),
            ("S304:24", "Partially grouted reinforced masonry", "11.1.3"),
            ("S304:24", "Unreinforced masonry", "8.1.4"),
        )
        for edition, wall_type, clause in cases:
            wall = WallInput(edition=edition, wall_type=wall_type, bar_count=0 if wall_type == "Unreinforced masonry" else 5)
            result = calculate_wall(wall)
            self.assertEqual(level(result, "Toothed joints in shear wall"), "blocked")
            self.assertEqual(next(c.clause for c in result.checks if c.title == "Toothed joints in shear wall"), clause)
            confirmed = calculate_wall(replace(wall, no_toothed_joints_confirmed=True))
            self.assertEqual(level(confirmed, "Toothed joints in shear wall"), "pass")

    def test_lapped_bars_same_cell_confirmation(self):
        # Default 15M: ld = 1.15 x 0.8 x 400 x 200 / (min(50, 2.5 x 16 = 40) x sqrt(20))
        #             = 73600 / 178.89 = 411.4 mm; Class B lap = 1.3 x 411.4 = 534.9 mm;
        # limit = min(534.9 / 5, 150) = 107 mm (12.5.2.2 / 13.5.2.2).
        for edition in ("S304-14", "S304:24"):
            plain = calculate_wall(WallInput(edition=edition))
            self.assertIsNone(level(plain, "Lapped bars in the same cell"))
            spliced = calculate_wall(WallInput(edition=edition, splice_present=True))
            self.assertEqual(level(spliced, "Lapped bars in the same cell"), "blocked")
            self.assertIn("= 107 mm", detail(spliced, "Lapped bars in the same cell"))
            ticked = calculate_wall(WallInput(edition=edition, splice_present=True, lap_bars_same_cell_confirmed=True))
            self.assertEqual(level(ticked, "Lapped bars in the same cell"), "pass")
        # 25M (S304-14): ld = 1.15 x 400 x 500 / (min(50, 63) x sqrt(20)) = 1028.6 mm;
        # Class B lap = 1337 mm; 1337 / 5 = 267 mm > 150 mm, so 150 mm governs.
        big = calculate_wall(WallInput(bar_size="25M", splice_present=True, provided_lap_length=1400.0))
        self.assertIn("= 150 mm", detail(big, "Lapped bars in the same cell"))

    def test_ties_in_mortar_joints_use_joint_wire_limit(self):
        base = WallInput(factored_axial=1000.0, compression_reinforcement_tied=True, tie_arrangement_confirmed=True, tie_spacing=150.0)
        untied = calculate_wall(replace(base, compression_reinforcement_tied=False, tie_arrangement_confirmed=False))
        # 6 mm tie: 12.2.1 spacing limit = min(16 x 16, 48 x 6, 190) = 190 >= 150.
        in_grout = calculate_wall(replace(base, tie_diameter=6.0))
        self.assertGreater(in_grout.axial_cap, untied.axial_cap)
        self.assertIsNone(level(in_grout, "Tie location (mortar joint or grout)"))
        # In a 10 mm joint: limit = min(10 / 2, 5) = 5 mm < 6 mm -> not credited.
        in_joint = calculate_wall(replace(base, tie_diameter=6.0, ties_in_mortar_joints=True))
        self.assertEqual(level(in_joint, "Tie location (mortar joint or grout)"), "blocked")
        self.assertEqual(level(in_joint, "Compression-reinforcement ties"), "blocked")
        self.assertEqual(in_joint.axial_cap, untied.axial_cap)
        self.assertEqual(in_joint.moment_resistance, untied.moment_resistance)
        # 4 mm tie in a 10 mm joint: spacing limit min(256, 192, 190) = 190; 4 <= 5 -> credited.
        small = calculate_wall(replace(base, tie_diameter=4.0, ties_in_mortar_joints=True))
        self.assertEqual(level(small, "Tie location (mortar joint or grout)"), "pass")
        self.assertGreater(small.axial_cap, untied.axial_cap)
        # 5.5 mm tie in a 12 mm joint: limit = min(12 / 2, 5) = 5 mm -> not credited.
        thick_joint = calculate_wall(replace(base, tie_diameter=5.5, ties_in_mortar_joints=True, mortar_joint_thickness=12.0))
        self.assertEqual(level(thick_joint, "Tie location (mortar joint or grout)"), "blocked")
        self.assertIn("5.00 mm", detail(thick_joint, "Tie location (mortar joint or grout)"))
        # 4 mm tie in a 6 mm joint: limit = min(3, 5) = 3 mm -> not credited.
        thin_joint = calculate_wall(replace(base, tie_diameter=4.0, ties_in_mortar_joints=True, mortar_joint_thickness=6.0))
        self.assertEqual(level(thin_joint, "Tie location (mortar joint or grout)"), "blocked")
        self.assertEqual(thin_joint.axial_cap, untied.axial_cap)

    def test_high_seismic_requires_ties_in_grout(self):
        base = WallInput(factored_axial=1000.0, compression_reinforcement_tied=True, tie_arrangement_confirmed=True,
                         tie_spacing=150.0, tie_diameter=4.0, ties_in_mortar_joints=True)
        untied = calculate_wall(replace(base, compression_reinforcement_tied=False, ties_in_mortar_joints=False))
        # 12.2.5: in grout where IEFaSa(0.2) >= 0.75; 13.2.5: in grout for SC4.
        for changes, credited in (
            ({"ie_fa_sa02": 0.74}, True),
            ({"ie_fa_sa02": 0.75}, False),
            ({"edition": "S304:24", "seismic_category": "SC3"}, True),
            ({"edition": "S304:24", "seismic_category": "SC4"}, False),
        ):
            wall = replace(base, **changes)
            result = calculate_wall(wall)
            reference = calculate_wall(replace(untied.wall, **changes))
            self.assertEqual(level(result, "Tie location (mortar joint or grout)"), "pass" if credited else "blocked", changes)
            if credited:
                self.assertGreater(result.axial_cap, reference.axial_cap)
            else:
                self.assertEqual(result.axial_cap, reference.axial_cap)
                # The same ties in grout are credited.
                in_grout = calculate_wall(replace(wall, ties_in_mortar_joints=False))
                self.assertGreater(in_grout.axial_cap, reference.axial_cap)


if __name__ == "__main__":
    unittest.main()
