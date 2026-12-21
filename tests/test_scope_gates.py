"""Seismic and scope gates: audit group 1 (A1 seismic, A2 column-sized members, A11 construction
confirmations, with R1 and R2 from the review) ported onto PR #1 in port group G9, plus the PR #1 findings
ER-1, ER-8, L-3, M-1 (loads and UI), UI M-2 and ERV-4.

Every expected number below is worked by hand from the clause text; none is taken from an engine helper.
PDF page numbers refer to the supplied S304-14 (August 2014) file and to the current CSA S304:24 print
(April 2024, incl. June 2025 errata; 182 PDF pages).

Ported from audit commit 25d2474:tests/test_scope_gates.py (with 027ce19, 7142ccc, f18b71d). WallInput
comes from tests/audit_fixture.py. The audit rules are mapped onto PR #1's check contract:
- audit titles become check IDs (ip.seismic_basis_declared, ip.seismic_urm_limit,
  ip.seismic_minimum_vertical_steel, ip.seismic_minimum_horizontal_steel, ip.seismic_total_steel,
  ip.seismic_vertical_spacing, ip.seismic_vertical_continuity, ip.seismic_horizontal_spacing,
  ip.seismic_panel_edge_bars, ip.seismic_sfrs_requirements, ip.urm_not_combined, ip.toothed_joints,
  ip.lapped_bars_same_cell, ip.tie_location, ip.column_dimension_limits);
- a missing hazard is INCOMPLETE (a missing input), not blocked; a missing tick is a review item, BLOCKED
  until confirmed; the URM limit and the minimum ratios are numeric, so they keep the green message off;
- PR #1 keeps its SFRS declaration: conventional construction (Rd = 1.5) is an SFRS wall type
  (sfrs_wall True), and the "Clause 16 / 17 SFRS requirements" tick is asked only of such a wall; a
  non-SFRS wall gets the hazard-driven minimum steel and nothing of the SFRS rules (the audit asked the
  tick of every wall above the threshold);
- the audit's information-only running-bond warning below the threshold is not ported: PR #1 asks the
  16.1.2 / 17.1.2 review of an SFRS wall or of a wall above the threshold only;
- ties: PR #1 treats a tie shortfall as information (F-070: untied compression steel is only not counted),
  so ip.tie_location is an INFO item and the credit is read from Pr,max; with the hazard not stated, ties
  in mortar joints are not credited (the audit took them as permitted);
- columns (A2): PR #1's ip.column_dimension_limits is kept (unsupported height, URM semi-solid units since
  G3); it has no "member type" trace row and no steel-ratio text.
"""

from dataclasses import replace
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from audit_fixture import WallInput, calculate_wall, check_by_id, status  # noqa: E402
from in_plane_engine import CalculationError  # noqa: E402

EDITIONS = ("S304-14", "S304:24")
BASIS = "ip.seismic_basis_declared"
GATE = "ip.seismic_provisions_not_evaluated"
SFRS = "ip.seismic_sfrs_requirements"
URM_LIMIT = "ip.seismic_urm_limit"
RHO_V = "ip.seismic_minimum_vertical_steel"
RHO_H = "ip.seismic_minimum_horizontal_steel"
TOTAL = "ip.seismic_total_steel"
V_SPACING = "ip.seismic_vertical_spacing"
CONTINUITY = "ip.seismic_vertical_continuity"
H_SPACING = "ip.seismic_horizontal_spacing"
PANEL_BARS = "ip.seismic_panel_edge_bars"
PANEL_REVIEW = "ip.seismic_panel_reinforcement"
SEISMIC_IDS = (BASIS, GATE, SFRS, URM_LIMIT, RHO_V, RHO_H, TOTAL, V_SPACING, CONTINUITY, H_SPACING, PANEL_BARS,
               PANEL_REVIEW, "ip.seismic_running_bond", "ip.seismic_compression_steel_ties")
COLUMN = "ip.column_dimension_limits"


def has(result, check_id):
    return any(c.check_id == check_id for c in result.checks)


def detail(result, check_id):
    return check_by_id(result, check_id).detail


def hazard(edition, high=True):
    return ({"ie_fa_sa02": 0.40 if high else 0.20} if edition == "S304-14"
            else {"seismic_category": "SC3" if high else "SC2"})


def seismic(edition, high=True, **changes):
    """Fully grouted 5000 x 3000 x 190 wall, 5-15M at 100 mm from the ends (s = 4800 / 4 = 1200 mm),
    not part of the SFRS (fixture), IEFaSa(0.2) = 0.40 / SC3 (high) or 0.20 / SC2."""
    values = dict(edition=edition, length=5000.0, height=3000.0, bar_count=5, bar_size="15M",
                  factored_axial=200.0, factored_moment=300.0, factored_shear=40.0, **hazard(edition, high))
    values.update(changes)
    return WallInput(**values)


def conventional(edition, high=True, **changes):
    """The same wall declared an SFRS wall of conventional construction (Rd = 1.5)."""
    return seismic(edition, high, sfrs_wall=True, seismic_conventional_construction=True, **changes)


# 15M bond beams, one bar per level (Av = Ab = 200 mm2), continuous; no end anchorage declared: the
# seismic ratio does not need it (R1). Straight ld (k1 = 1.0, 12.4.2.3 / 13.4.2.3, PDF p99 / p115):
# 1.15 x 0.8 x 400 x 200 / (min(dcs, 2.5 x 16 = 40) x sqrt(20)) = 73 600 / 178.885 = 411.4 mm
# <= 600 mm available (default), so the bars develop fy.
BOND_BEAM_15M = dict(horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size="15M",
                     horizontal_reinforcement_area=200.0, horizontal_continuity_confirmed=True)


class SeismicHazardBasis(unittest.TestCase):
    """A1, L-3, M-1, ER-8: 4.5.1 (S304-14 p39), 16.2.1 (p115), 16.4.5.1 (p117) / 5.5.1 (S304:24 p45),
    17.2.1 (p132), 17.4.5.1 (p135). The hazard is asked of every wall; each edition reads its own."""

    def test_missing_basis_is_incomplete_in_each_edition(self):
        for edition in EDITIONS:
            result = calculate_wall(WallInput(edition=edition, ie_fa_sa02=None, seismic_category=None))
            self.assertEqual(status(result, BASIS), "INCOMPLETE")
            self.assertEqual(check_by_id(result, BASIS).kind, "numeric")  # counts against the green message
        only_category = calculate_wall(WallInput(edition="S304-14", ie_fa_sa02=None, seismic_category="SC1"))
        self.assertEqual(status(only_category, BASIS), "INCOMPLETE")
        only_index = calculate_wall(WallInput(edition="S304:24", ie_fa_sa02=0.1, seismic_category=None))
        self.assertEqual(status(only_index, BASIS), "INCOMPLETE")
        stated = calculate_wall(WallInput(edition="S304:24", ie_fa_sa02=None, seismic_category="SC1"))
        self.assertEqual(status(stated, BASIS), "PASS")
        self.assertIn("Seismic Category SC1, below Seismic Category SC3 or SC4", detail(stated, BASIS))

    def test_invalid_seismic_inputs_are_rejected(self):
        for changes in ({"ie_fa_sa02": -0.1}, {"ie_fa_sa02": float("nan")}, {"ie_fa_sa02": True},
                        {"seismic_category": "SC5"}, {"seismic_category": "sc3"}):
            with self.subTest(changes=changes), self.assertRaises(CalculationError):
                calculate_wall(WallInput(**changes))

    def test_unreinforced_masonry_limit_at_threshold(self):
        urm = dict(wall_type="Unreinforced masonry", bar_count=0, length=3000.0, height=3000.0,
                   factored_axial=60.0, factored_moment=40.0, factored_shear=10.0)
        # 4.5.1 / 16.2.1: "greater than or equal to 0.35" -> 0.35 is not permitted, 0.349 is.
        for value, expected in ((0.35, "BLOCKED"), (0.349, "PASS"), (0.80, "BLOCKED")):
            result = calculate_wall(WallInput(ie_fa_sa02=value, **urm))
            self.assertEqual(status(result, URM_LIMIT), expected, value)
            self.assertEqual(check_by_id(result, URM_LIMIT).kind, "numeric")  # ER-1: not a tick
            self.assertEqual(check_by_id(result, URM_LIMIT).clause, "4.5.1; 16.2.1")
        # 5.5.1 / 17.2.1: SC3 or SC4 not permitted; SC1 and SC2 permitted.
        for category, expected in (("SC1", "PASS"), ("SC2", "PASS"), ("SC3", "BLOCKED"), ("SC4", "BLOCKED")):
            result = calculate_wall(WallInput(edition="S304:24", seismic_category=category, **urm))
            self.assertEqual(status(result, URM_LIMIT), expected, category)
            self.assertEqual(check_by_id(result, URM_LIMIT).clause, "5.5.1; 17.2.1")
            # The reinforced-wall seismic rules are not applied to URM.
            self.assertFalse(has(result, RHO_V))

    def test_unreinforced_not_combined_and_nbc_permission_reviews(self):
        # 4.5.3 (p40) / 5.5.3 (p46): at any hazard. The NBC height and importance limits (Table 4.1.8.9,
        # 4.1.8.10) stay a separate review (urm_seismic_permitted).
        for edition in EDITIONS:
            urm = WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0, **hazard(edition, False))
            self.assertEqual(status(calculate_wall(urm), "ip.urm_not_combined"), "BLOCKED")
            self.assertEqual(status(calculate_wall(replace(urm, urm_not_combined_confirmed=True)),
                                    "ip.urm_not_combined"), "PASS")
            self.assertEqual(check_by_id(calculate_wall(urm), "ip.urm_not_combined").clause,
                             "4.5.3; 16.2.2" if edition == "S304-14" else "5.5.3; 17.2.2")
            permission = check_by_id(calculate_wall(urm), "ip.urm_seismic_permission")
            self.assertEqual((permission.level, permission.kind), ("blocked", "review"))
            self.assertIn("Table 4.1.8.9", permission.detail)
            self.assertEqual(status(calculate_wall(replace(urm, urm_seismic_permitted=True)),
                                    "ip.urm_seismic_permission"), "PASS")
        self.assertFalse(has(calculate_wall(WallInput()), "ip.urm_not_combined"))

    def test_low_hazard_reinforced_wall_has_no_seismic_minimum(self):
        for edition in EDITIONS:
            result = calculate_wall(seismic(edition, high=False))
            self.assertEqual(status(result, BASIS), "PASS")
            for check_id in (RHO_V, RHO_H, TOTAL, V_SPACING, H_SPACING, PANEL_BARS, SFRS, GATE):
                self.assertFalse(has(result, check_id), check_id)

    def test_earthquake_flag_is_not_a_wall_input(self):
        # L-3, M-1, UI M-2: the earthquake flag is a label of the load case (load_combinations.LoadCase), not
        # a wall input: the G9 review removed the unread WallInput.earthquake_case. The seismic items follow
        # the hazard alone; a non-SFRS wall above the threshold gets the minimum steel, below it nothing but
        # the basis (the E-row / W-row comparison is test_direct_rows_declare_the_earthquake_case).
        for edition in EDITIONS:
            with self.assertRaises(TypeError):
                WallInput(edition=edition, earthquake_case=True)
            high = calculate_wall(seismic(edition))
            self.assertEqual(status(high, RHO_H), "BLOCKED")
            self.assertFalse(has(high, GATE))
            low = calculate_wall(seismic(edition, high=False))
            self.assertEqual([c.check_id for c in low.checks if c.check_id in SEISMIC_IDS], [BASIS])

    def test_minimum_applies_to_both_shear_wall_roles(self):
        # ER-1: 16.4.5.1 / 17.4.5.1 are headed "Loadbearing walls, including shear walls": a non-loadbearing
        # shear wall gets the same 0.067 % / 0.2 %, never the 16.4.5.2 / 17.4.5.2 0.05 % / 0.033 %.
        # 10M, n = 6: rho_v = 6 x 100 / (190 x 5000) = 600 / 950 000 = 0.0632 % < 0.067 % (passes 0.05 %).
        for edition in EDITIONS:
            for role in ("loadbearing_shear_wall", "non_loadbearing_shear_wall"):
                result = calculate_wall(seismic(edition, bar_size="10M", bar_count=6, wall_role=role))
                self.assertEqual(status(result, RHO_V), "BLOCKED", role)
                self.assertEqual(check_by_id(result, RHO_V).limit, 0.00067)

    def test_sfrs_declaration_gate(self):
        # PR #1's SFRS gate, narrowed (ER-8): undeclared INCOMPLETE; an SFRS wall other than conventional
        # construction UNSUPPORTED; a conventional-construction wall gets the review item instead.
        for edition, title in (("S304-14", "Clause 16 SFRS requirements"), ("S304:24", "Clause 17 SFRS requirements")):
            undeclared = calculate_wall(seismic(edition, sfrs_wall=None))
            self.assertEqual(status(undeclared, GATE), "INCOMPLETE")
            ductile = calculate_wall(seismic(edition, high=False, sfrs_wall=True))
            self.assertEqual(status(ductile, GATE), "UNSUPPORTED")
            self.assertFalse(has(ductile, SFRS))
            rd_15 = calculate_wall(conventional(edition, high=False))
            self.assertFalse(has(rd_15, GATE))
            self.assertEqual(check_by_id(rd_15, SFRS).title, title)
            self.assertEqual(status(rd_15, SFRS), "BLOCKED")
            self.assertEqual(status(calculate_wall(conventional(edition, high=False, seismic_sfrs_confirmed=True)),
                                    SFRS), "PASS")
            self.assertFalse(has(calculate_wall(seismic(edition)), SFRS))  # not part of the SFRS
            for changes in ({"sfrs_wall": False}, {"sfrs_wall": None},
                            {"sfrs_wall": True, "wall_type": "Unreinforced masonry", "bar_count": 0}):
                with self.subTest(changes=changes), self.assertRaises(CalculationError):
                    calculate_wall(seismic(edition, seismic_conventional_construction=True, **changes))

    def test_unreinforced_sfrs_wall_at_low_hazard_is_fully_checked(self):
        # G9 review (ER-8 for URM): Clause 16 / 17 asks of an unreinforced SFRS wall only 16.1.2 / 17.1.2
        # (running bond) and 16.2 / 17.2 (S304-14 PDF p114-115; S304:24 PDF p132); 16.3-16.11 / 17.3-17.11
        # are headed "General seismic provisions for reinforced masonry" (S304-14 PDF p115; S304:24 PDF p133).
        # NBC 2025 Table 4.1.8.9: unreinforced masonry SFRS, Rd = Ro = 1.0, 30 m in SC1, 15 m in SC2, NP in
        # SC3 / SC4. Hollow 3000 x 3000 x 190, SFRS, IEFaSa(0.2) = 0.20 / SC2, both ticks: no UNSUPPORTED
        # item in either edition (17d7691: ip.seismic_provisions_not_evaluated UNSUPPORTED).
        for edition in EDITIONS:
            number = "16" if edition == "S304-14" else "17"
            wall = WallInput(edition=edition, wall_type="Unreinforced masonry", bar_count=0, length=3000.0,
                             height=3000.0, factored_axial=200.0, factored_moment=10.0, factored_shear=10.0,
                             sfrs_wall=True, urm_seismic_permitted=True, urm_not_combined_confirmed=True,
                             **hazard(edition, False))
            result = calculate_wall(wall)
            statuses = {c.check_id: status(result, c.check_id) for c in result.checks}
            self.assertNotIn("UNSUPPORTED", statuses.values())
            self.assertFalse(has(result, GATE))
            for check_id in (BASIS, URM_LIMIT, "ip.urm_seismic_permission", "ip.urm_not_combined"):
                self.assertEqual(statuses[check_id], "PASS", check_id)
            scope = check_by_id(result, "ip.seismic_urm_sfrs_scope")
            self.assertEqual((statuses[scope.check_id], scope.kind, scope.clause), ("INFO", "info", f"{number}.1.2; {number}.2"))
            self.assertIn(f"{number}.3-{number}.11 are the provisions for reinforced masonry", scope.detail)
            # A reinforced SFRS wall other than conventional construction stays UNSUPPORTED.
            self.assertEqual(status(calculate_wall(seismic(edition, high=False, sfrs_wall=True)), GATE), "UNSUPPORTED")
            # Undeclared: INCOMPLETE, and the unreinforced text names no reinforced-masonry provision.
            undeclared = calculate_wall(replace(wall, sfrs_wall=None))
            self.assertEqual(status(undeclared, GATE), "INCOMPLETE")
            self.assertNotIn("grade of reinforcement", detail(undeclared, GATE))
            self.assertIn(f"{number}.1.2 (running bond)", detail(undeclared, GATE))
            self.assertFalse(has(undeclared, "ip.seismic_urm_sfrs_scope"))
            # Not part of the SFRS: no scope item; above the threshold the hazard limit fails the wall.
            self.assertFalse(has(calculate_wall(replace(wall, sfrs_wall=False)), "ip.seismic_urm_sfrs_scope"))
            self.assertEqual(status(calculate_wall(replace(wall, **hazard(edition, True))), URM_LIMIT), "BLOCKED")

    def test_verified_4_1_8_1_exemption_replaces_the_clause_items(self):
        # NBC 4.1.8.1.(15): structures designed to 4.1.8.1 need not comply with the seismic requirements of
        # the design standard (API only; eligibility verified by the caller).
        for edition in EDITIONS:
            result = calculate_wall(seismic(edition, ie_fa_sa02=None, seismic_category=None,
                                            seismic_exempt_4_1_8_1=True))
            self.assertEqual(status(result, GATE), "INFO")
            self.assertEqual([c.check_id for c in result.checks if c.check_id in SEISMIC_IDS], [GATE])


class SeismicMinimumReinforcement(unittest.TestCase):
    """A1, R1, R2, ER-1: 16.4.5.1, 16.4.5.3, 16.4.5.4 (S304-14 p117), 16.5.2 (p118) / 17.4.5.1 (S304:24
    p135), 17.4.5.3, 17.4.5.4, 17.5.2 (p136)."""

    def test_vertical_only_wall_fails_horizontal_and_total(self):
        # rho_v = 5 x 200 / (190 x 5000) = 1000 / 950 000 = 0.105 % >= 0.067 %;
        # rho_h = 0 (no horizontal steel); sum = 0.105 % < 0.200 %.
        for edition in EDITIONS:
            result = calculate_wall(seismic(edition))
            self.assertEqual(status(result, RHO_V), "PASS")
            self.assertIn("= 0.105%", detail(result, RHO_V))
            self.assertEqual(status(result, RHO_H), "BLOCKED")
            self.assertEqual(status(result, TOTAL), "BLOCKED")
            self.assertEqual(status(result, H_SPACING), "BLOCKED")
            self.assertEqual(check_by_id(result, RHO_V).clause, "16.4.5.1" if edition == "S304-14" else "17.4.5.1")

    def test_bond_beam_ratio_and_sum(self):
        for edition in EDITIONS:
            # 15M bond beams at 1200: rho_h = 200 / (190 x 1200) = 0.0877 %;
            # sum = 0.1053 + 0.0877 = 0.1930 % < 0.200 % -> total fails.
            at_1200 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1200.0, **BOND_BEAM_15M))
            self.assertEqual(status(at_1200, RHO_H), "PASS")
            self.assertIn("= 0.088%", detail(at_1200, RHO_H))
            self.assertEqual(status(at_1200, TOTAL), "BLOCKED")
            self.assertIn("= 0.193%", detail(at_1200, TOTAL))
            self.assertEqual(status(at_1200, H_SPACING), "PASS")
            # At 1000: rho_h = 200 / 190 000 = 0.1053 %; sum = 0.2105 % >= 0.2 %.
            at_1000 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1000.0, **BOND_BEAM_15M))
            self.assertEqual(status(at_1000, TOTAL), "PASS")
            self.assertIn("= 0.211%", detail(at_1000, TOTAL))
            # 16.4.5.4 (b) / 17.4.5.4 b): bond beams only, s <= 1200 mm.
            at_1400 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1400.0, **BOND_BEAM_15M))
            self.assertEqual(status(at_1400, H_SPACING), "BLOCKED")

    def test_horizontal_spacing_text_names_the_edition_shear_clause(self):
        # G9 review: S304-14 16.4.5.4 (PDF p117) reads "Except as required for shear reinforcement in Clause
        # 10.15.1.4"; S304:24 17.4.5.4 (PDF p136) names 11.15.1.4.
        for edition, own, other in (("S304-14", "10.15.1.4", "11.15.1.4"), ("S304:24", "11.15.1.4", "10.15.1.4")):
            text = detail(calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1000.0, **BOND_BEAM_15M)),
                          H_SPACING)
            self.assertIn(f"The {own} shear spacing still applies where the steel is required for shear.", text)
            self.assertNotIn(other, text)

    def test_minimum_ratio_boundaries(self):
        for edition in EDITIONS:
            # Vertical, 10M bars: rho_v = n x 100 / (190 x 5000).
            # n = 6 -> 0.0632 % < 0.067 %; n = 7 -> 0.0737 % >= 0.067 %.
            six = calculate_wall(seismic(edition, bar_size="10M", bar_count=6))
            seven = calculate_wall(seismic(edition, bar_size="10M", bar_count=7))
            self.assertEqual(status(six, RHO_V), "BLOCKED")
            self.assertIn("= 0.063%", detail(six, RHO_V))
            self.assertEqual(status(seven, RHO_V), "PASS")
            # Horizontal, one 10M bond-beam bar: rho_h = 100 / (190 s); ld = max(300, 1.15 x 0.8 x 400 x 100 /
            # (2.5 x 11.3 x sqrt(20))) = max(300, 291.3) = 300 mm <= 600 mm (12.4.2.1 / 13.4.2.1).
            # s = 800 -> 0.0658 % < 0.067 %; s = 780 -> 0.0675 % >= 0.067 %.
            ten_m = dict(BOND_BEAM_15M, horizontal_bar_size="10M", horizontal_reinforcement_area=100.0)
            at_800 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=800.0, **ten_m))
            at_780 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=780.0, **ten_m))
            self.assertEqual(status(at_800, RHO_H), "BLOCKED")
            self.assertIn("= 0.066%", detail(at_800, RHO_H))
            self.assertEqual(status(at_780, RHO_H), "PASS")

    def test_vertical_spacing_cap_of_1200(self):
        # t = 240: 6(t + 10) = 1500 > 1200, so the 1200 mm cap governs.
        # L = 4300, 4 bars: s = (4300 - 200) / 3 = 1366.7 mm > 1200 mm.
        thick = dict(thickness=240.0, length=4300.0, bar_count=4)
        for edition in EDITIONS:
            result = calculate_wall(seismic(edition, **thick))
            self.assertEqual(status(result, V_SPACING), "BLOCKED")
            self.assertIn("= 1200 mm", detail(result, V_SPACING))
            self.assertAlmostEqual(check_by_id(result, V_SPACING).demand, 4100.0 / 3.0, places=6)

    def test_horizontal_steel_counts_only_when_continuous(self):
        for edition in EDITIONS:
            wall = seismic(edition, horizontal_reinforcement_spacing=1000.0, **BOND_BEAM_15M)
            loose = calculate_wall(replace(wall, horizontal_continuity_confirmed=False))
            self.assertIn("rho_h = 0.000%", detail(loose, RHO_H))
            self.assertIn("continuity over the wall length not confirmed", detail(loose, RHO_H))
            self.assertEqual(status(loose, RHO_H), "BLOCKED")
            self.assertEqual(status(loose, H_SPACING), "BLOCKED")

    def test_seismic_horizontal_steel_does_not_need_the_shear_anchorage(self):
        # R1 (review 2026-12-03). 16.4.5.1 / 16.4.5.4 (S304-14 p117) and 17.4.5.1 (S304:24 p135) /
        # 17.4.5.4 (p136): seismic horizontal steel is continuous over the wall length and develops fy at
        # corners and splices to Clause 12 / 13. The hook or mechanical anchorage of 12.4.11.2 (p103) /
        # 13.4.11.2 (p120) is for "transverse reinforcement provided for shear" only.
        # Reviewer's wall: 5000 x 5000 x 190 fully grouted, 6-15M (s = 4800 / 5 = 960 mm), 15M bond beams at
        # 1200 mm, continuous, 600 mm development available (ld = 411.4 mm), no anchorage declared.
        # rho_h = 200 / (190 x 1200) = 0.0877 % >= 0.067 %;
        # rho_v = 6 x 200 / (190 x 5000) = 0.1263 % >= 0.067 %; sum = 0.2140 % >= 0.2 %.
        for edition in EDITIONS:
            wall = seismic(edition, height=5000.0, bar_count=6, factored_moment=500.0, factored_shear=0.0,
                           horizontal_reinforcement_spacing=1200.0, **BOND_BEAM_15M)
            result = calculate_wall(wall)
            # Vf = 0: the steel is not required for in-plane shear (10.15.1.4 / 11.15.1.4).
            self.assertFalse(result.shear.horizontal_steel_required)
            self.assertEqual(status(result, RHO_H), "PASS")
            self.assertIn("= 0.088%", detail(result, RHO_H))
            self.assertEqual(status(result, TOTAL), "PASS")
            self.assertIn("= 0.214%", detail(result, TOTAL))
            self.assertEqual(status(result, H_SPACING), "PASS")
            # The steel is still not credited in Vs without the 12.4.11.2 / 13.4.11.2 anchorage; the rule
            # itself is information where the steel is not needed for shear (G5 mapping).
            self.assertEqual(result.shear.steel_resistance, 0.0)
            self.assertEqual(status(result, "ip.horizontal_shear_reinforcement_anchorage"), "INFO")
            # Where the steel is required for shear, the undeclared anchorage is INCOMPLETE; the seismic
            # ratio still counts the steel.
            needed = calculate_wall(replace(wall, factored_shear=2000.0))
            self.assertTrue(needed.shear.horizontal_steel_required)
            self.assertEqual(status(needed, "ip.horizontal_shear_reinforcement_anchorage"), "INCOMPLETE")
            self.assertEqual(status(needed, RHO_H), "PASS")
            # Its own Clause 12 / 13 detailing is still needed: 300 mm available < ld = 411.4 mm
            # (12.4.2.3 / 13.4.2.3), so the bar does not develop fy and is not counted.
            short = calculate_wall(replace(wall, available_horizontal_development=300.0))
            self.assertEqual(status(short, RHO_H), "BLOCKED")
            self.assertIn("rho_h = 0.000%", detail(short, RHO_H))
            self.assertIn("not counted", detail(short, RHO_H))
            # A declared end anchorage develops the bar without the straight ld (12.4.11.2(b) / 13.4.11.2 b)).
            anchored = calculate_wall(replace(wall, available_horizontal_development=300.0,
                                              bond_beam_anchorage="mechanical"))
            self.assertEqual(status(anchored, RHO_H), "PASS")

    def test_hooked_20m_and_25m_bars_count_with_ldh_in_both_editions(self):
        # Final review, F5. 16.4.5.1 (S304-14 p117) / 17.4.5.1 (S304:24 p135) ask for steel detailed to develop fy
        # to Clause 12 / 13; a hooked deformed bar in tension develops over ldh, 12.4.5.1-12.4.5.3 (p100-101) /
        # 13.4.5.1-13.4.5.3 (p117), the same text. S304:24 asked for the straight ld of these bars.
        # Wall 5000 x 3000 x 190, 5-15M: rho_v = 1000 / 950 000 = 0.1053 %; f'gr = 20 MPa.
        # 20M at 1000 mm: rho_h = 300 / 190 000 = 0.1579 %, sum 0.2632 % >= 0.2 %; side cover declared:
        #   ldh = 0.7 x 100 x 19.5 / sqrt(20) = 0.7 x 436.03 = 305.22 mm: 306 mm available counts, 305 mm does not.
        # 25M at 1200 mm: rho_h = 500 / 228 000 = 0.2193 %, sum 0.3246 %; no factor:
        #   ldh = 100 x 25.2 / sqrt(20) = 563.49 mm: 564 mm counts, 563 mm does not.
        # The S304:24 straight ld is 1.15 x 0.8 x 400 x 300 / (2.5 x 19.5 x sqrt(20)) = 506.4 mm (20M) and
        # 1.15 x 1.0 x 400 x 500 / (2.5 x 25.2 x sqrt(20)) = 816.3 mm (25M), so these bars were not counted.
        # Vs stays 0 there (13.4.11.2 a)).
        cases = (("20M", 300.0, 1000.0, True, 306.0, 305.0, "305.2", "0.158%", "0.263%"),
                 ("25M", 500.0, 1200.0, False, 564.0, 563.0, "563.5", "0.219%", "0.325%"))
        for edition in EDITIONS:
            clause = "12.4.5.1" if edition == "S304-14" else "13.4.5.1"
            confinement = "12.4.5.4" if edition == "S304-14" else "13.4.5.4"
            for size, area, spacing, cover, enough, short, ldh, rho_h, total in cases:
                with self.subTest(edition=edition, size=size):
                    wall = seismic(edition, factored_moment=60.0, factored_shear=20.0,
                                   horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size=size,
                                   horizontal_reinforcement_area=area, horizontal_reinforcement_spacing=spacing,
                                   horizontal_continuity_confirmed=True, bond_beam_anchorage="standard_hook",
                                   hook_cover_factor_declared=cover, available_horizontal_development=enough)
                    result = calculate_wall(wall)
                    self.assertEqual(status(result, RHO_H), "PASS")
                    self.assertIn(f"= {rho_h}", detail(result, RHO_H))
                    self.assertIn(f"= {ldh} mm", detail(result, RHO_H))
                    self.assertIn(f"{confinement}: where both the side cover", detail(result, RHO_H))
                    self.assertEqual(status(result, TOTAL), "PASS")
                    self.assertIn(f"= {total}", detail(result, TOTAL))
                    if edition == "S304:24":
                        self.assertEqual(result.shear.steel_resistance, 0.0)
                    not_enough = calculate_wall(replace(wall, available_horizontal_development=short))
                    self.assertEqual(status(not_enough, RHO_H), "BLOCKED")
                    self.assertIn(f"{short:.0f} mm < ldh {ldh} mm ({clause})", detail(not_enough, RHO_H))
                    self.assertEqual(status(not_enough, TOTAL), "BLOCKED")
                    # Straight bars of the same size keep the straight ld (not declared as hooked).
                    straight = calculate_wall(replace(wall, bond_beam_anchorage=None))
                    self.assertEqual(status(straight, RHO_H), "BLOCKED")

    def test_joint_reinforcement_limit_400(self):
        # Two 3.65 mm wires (Av = 21 mm2), Type S (f'gr = 10 MPa, 12.4.1.3 / 13.4.1.3): ld = max(300,
        # 1.15 x 0.8 x 400 x 10.46 / (2.5 x 3.65 x sqrt(10))) = max(300, 133.4) = 300 mm (12.4.2.1);
        # Class B lap = max(300, 1.3 x 300) = 390 mm <= 400 mm provided (10.15.3 / 11.15.3).
        joint = dict(horizontal_reinforcement_type="Joint reinforcement", horizontal_reinforcement_area=21.0,
                     horizontal_continuity_confirmed=True, provided_wire_lap=400.0)
        for edition in EDITIONS:
            # 16.4.5.4 (a) / 17.4.5.4 a): joint reinforcement only, s <= 400 mm.
            at_400 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=400.0, **joint))
            self.assertEqual(status(at_400, H_SPACING), "PASS")
            # rho_h = 21 / (190 x 400) = 0.0276 % < 0.067 %.
            self.assertIn("= 0.028%", detail(at_400, RHO_H))
            self.assertEqual(status(at_400, RHO_H), "BLOCKED")
            at_600 = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=600.0, **joint))
            self.assertEqual(status(at_600, H_SPACING), "BLOCKED")
            # Without the Class B lap the wire is not counted (G6, A10).
            unlapped = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=400.0,
                                              **dict(joint, provided_wire_lap=None)))
            self.assertIn("rho_h = 0.000%", detail(unlapped, RHO_H))

    def test_vertical_spacing_general_and_conventional_limits(self):
        # t = 190: 16.4.5.3 limit = min(6 x 200, 1200) = 1200 mm (not exceed).
        # 4 bars: s = (5000 - 200) / 3 = 1600 mm.
        cases = (
            ("S304-14", {"ie_fa_sa02": 0.50}, False, "BLOCKED"),  # 1600 > 1200
            ("S304-14", {"ie_fa_sa02": 0.50}, True, "PASS"),  # 16.5.2(a): < min(12 x 200, 2400) = 2400
            ("S304-14", {"ie_fa_sa02": 0.80}, True, "BLOCKED"),  # 16.5.2(b): < 1200
            ("S304:24", {"seismic_category": "SC3"}, False, "BLOCKED"),
            ("S304:24", {"seismic_category": "SC3"}, True, "PASS"),  # 17.5.2 a)
            ("S304:24", {"seismic_category": "SC4"}, True, "BLOCKED"),  # 17.5.2 b)
        )
        for edition, site, rd_15, expected in cases:
            make = conventional if rd_15 else seismic
            result = calculate_wall(make(edition, bar_count=4, **site))
            self.assertEqual(status(result, V_SPACING), expected, (edition, site, rd_15))

    def test_vertical_spacing_boundaries_follow_the_wording(self):
        # 5 bars at s = 1200 exactly. 16.4.5.3 "shall not exceed" 1200 -> pass.
        # 16.5.2(b) for IEFaSa(0.2) >= 0.75: "less than" 1200 -> blocked.
        self.assertEqual(status(calculate_wall(seismic("S304-14", ie_fa_sa02=0.75)), V_SPACING), "PASS")
        self.assertEqual(status(calculate_wall(conventional("S304-14", ie_fa_sa02=0.75)), V_SPACING), "BLOCKED")
        # t = 140: 6(t + 10) = 900 < 1200, so the limit is 900 mm; 6 bars at s = 4800 / 5 = 960 mm fail;
        # conventional SC3: less than 12 x 150 = 1800 mm.
        thin = dict(thickness=140.0, bar_count=6)
        self.assertEqual(status(calculate_wall(seismic("S304:24", **thin)), V_SPACING), "BLOCKED")
        self.assertEqual(status(calculate_wall(conventional("S304:24", **thin)), V_SPACING), "PASS")

    def test_conventional_construction_spacing_applies_below_threshold(self):
        # 16.5.2(a) / 17.5.2 a) apply to Rd = 1.5 walls at any hazard level.
        # t = 140: less than min(12 x 150, 2400) = 1800 mm.
        for edition in EDITIONS:
            four_bars = calculate_wall(conventional(edition, high=False, bar_count=4, thickness=140.0))  # s = 1600
            self.assertEqual(status(four_bars, V_SPACING), "PASS")
            self.assertEqual(check_by_id(four_bars, V_SPACING).clause, "16.5.2" if edition == "S304-14" else "17.5.2")
            three_bars = calculate_wall(conventional(edition, high=False, bar_count=3, thickness=140.0))  # s = 2400
            self.assertEqual(status(three_bars, V_SPACING), "BLOCKED")
            # L = 3900, 3 bars: s = 3700 / 2 = 1850 mm, not less than 1800 mm.
            short = calculate_wall(conventional(edition, high=False, bar_count=3, length=3900.0, thickness=140.0))
            self.assertEqual(status(short, V_SPACING), "BLOCKED")
            cut = calculate_wall(conventional(edition, high=False, bar_count=4, thickness=140.0,
                                              vertical_bars_continuous=False))
            self.assertEqual(status(cut, CONTINUITY), "BLOCKED")
            # Without the Rd = 1.5 declaration nothing seismic is checked below the threshold.
            plain = calculate_wall(seismic(edition, high=False, bar_count=3, thickness=140.0))
            self.assertFalse(has(plain, V_SPACING))

    def test_conventional_spacing_cap_of_2400_governs_for_thick_walls(self):
        # 16.5.2(a) (S304-14 p118) / 17.5.2 a) (S304:24 p136): less than the lesser of 12(t + 10) and
        # 2400 mm. For t = 240, 12 x 250 = 3000 mm, so 2400 mm governs.
        # L = 5200, 3 bars: s = (5200 - 200) / 2 = 2500 mm, not less than 2400: blocked.
        # L = 4800, 3 bars: s = (4800 - 200) / 2 = 2300 mm: pass.
        thick = dict(thickness=240.0, bar_count=3)
        for edition in EDITIONS:
            wide = calculate_wall(conventional(edition, length=5200.0, **thick))
            self.assertEqual(status(wide, V_SPACING), "BLOCKED")
            self.assertIn("s_v = 2500.0 mm", detail(wide, V_SPACING))
            self.assertIn("= 2400 mm", detail(wide, V_SPACING))
            narrow = calculate_wall(conventional(edition, length=4800.0, **thick))
            self.assertEqual(status(narrow, V_SPACING), "PASS")
            # General limit for t = 240: min(6 x 250, 1200) = 1200 mm, so 2300 mm fails without Rd = 1.5.
            general = calculate_wall(seismic(edition, length=4800.0, **thick))
            self.assertEqual(status(general, V_SPACING), "BLOCKED")

    def test_vertical_seismic_steel_must_be_continuous(self):
        for edition in EDITIONS:
            self.assertEqual(status(calculate_wall(seismic(edition, vertical_bars_continuous=False)), CONTINUITY),
                             "BLOCKED")
            self.assertEqual(status(calculate_wall(seismic(edition)), CONTINUITY), "PASS")

    def test_cut_off_bars_pass_once_the_continuing_bars_are_confirmed(self):
        # R2 (audit 027ce19). 16.4.5.3 (S304-14 p117) / 17.4.5.3 (S304:24 p136): "this reinforcement shall
        # be continuous" is the seismic reinforcement; bars beyond it may be cut off under 12.4.8 (p102) /
        # 13.4.8 (p118). Wall from the review: 5000 x 5000 x 190, 13-15M at 400 mm, every second bar cut off.
        # The 7 continuing bars are at 800 mm <= min(6 x 200, 1200) = 1200 mm and give rho_v = 7 x 200 /
        # (190 x 5000) = 0.147 % >= 0.067 %; with 15M bond beams at 1200 mm (0.088 %) the sum is
        # 0.235 % >= 0.2 %. Which bars continue is not modelled, so a confirmation is asked.
        for edition in EDITIONS:
            wall = seismic(edition, height=5000.0, bar_count=13, vertical_bars_continuous=False,
                           horizontal_reinforcement_spacing=1200.0, **BOND_BEAM_15M)
            unconfirmed = calculate_wall(wall)
            self.assertEqual(status(unconfirmed, CONTINUITY), "BLOCKED")
            self.assertEqual(check_by_id(unconfirmed, CONTINUITY).kind, "review")
            self.assertIn("Not yet confirmed", detail(unconfirmed, CONTINUITY))
            self.assertIn("12.4.8" if edition == "S304-14" else "13.4.8", detail(unconfirmed, CONTINUITY))
            confirmed = calculate_wall(replace(wall, seismic_vertical_continuous_confirmed=True))
            self.assertEqual(status(confirmed, CONTINUITY), "PASS")
            self.assertIn("16.4.5.1" if edition == "S304-14" else "17.4.5.1", detail(confirmed, CONTINUITY))
            # The confirmation is not used when the bars are continuous.
            self.assertEqual(status(calculate_wall(replace(wall, vertical_bars_continuous=True)), CONTINUITY), "PASS")
            # Conventional construction below the threshold (16.5.2 p118 / 17.5.2 p136): same confirmation.
            low = conventional(edition, high=False, bar_count=4, vertical_bars_continuous=False)
            self.assertEqual(status(calculate_wall(low), CONTINUITY), "BLOCKED")
            self.assertEqual(status(calculate_wall(replace(low, seismic_vertical_continuous_confirmed=True)),
                                    CONTINUITY), "PASS")

    def test_2014_panel_edge_15m_rule(self):
        # ER-1. 16.4.5.1 (2014): one 15M equivalent around each masonry panel and each opening over 1000 mm.
        # The end bars are computed: 15M = 200 mm2 >= 200 mm2; 10M = 100 mm2 < 200 mm2. The top and bottom
        # are confirmed. S304:24 17.4.5.1 keeps the rule only around openings, outside the solid-wall scope.
        self.assertEqual(status(calculate_wall(seismic("S304-14")), PANEL_BARS), "PASS")
        self.assertEqual(status(calculate_wall(seismic("S304-14", bar_size="10M", bar_count=7)), PANEL_BARS), "BLOCKED")
        self.assertEqual(status(calculate_wall(seismic("S304-14")), PANEL_REVIEW), "BLOCKED")
        self.assertEqual(status(calculate_wall(seismic("S304-14", seismic_panel_reinforcement_confirmed=True)),
                                PANEL_REVIEW), "PASS")
        for check_id in (PANEL_BARS, PANEL_REVIEW):
            self.assertFalse(has(calculate_wall(seismic("S304:24", bar_size="10M", bar_count=7)), check_id))

    def test_running_bond_for_seismic_shear_walls(self):
        # 16.1.2 (S304-14 p114) / 17.1.2 (S304:24 p132): shear walls designed to Clause 16 / 17 are built in
        # running bond unless testing or analysis shows otherwise. Asked of an SFRS wall at any hazard and of
        # any wall above the threshold (whose minimum steel is designed to Clause 16 / 17).
        stack = dict(bond_pattern="Stack pattern", stack_joint_area=1000.0, stack_vertical_shear=100.0)
        for edition in EDITIONS:
            self.assertEqual(status(calculate_wall(seismic(edition, **stack)), "ip.seismic_running_bond"), "BLOCKED")
            self.assertEqual(status(calculate_wall(conventional(edition, high=False, **stack)),
                                    "ip.seismic_running_bond"), "BLOCKED")
            self.assertFalse(has(calculate_wall(seismic(edition, high=False, **stack)), "ip.seismic_running_bond"))
            self.assertFalse(has(calculate_wall(seismic(edition)), "ip.seismic_running_bond"))

    def test_compliant_seismic_wall_clears_the_seismic_checks(self):
        # 15M bond beams at 1000 (sum 0.211 %), 5-15M at 1200 mm, continuous; S304-14 panel tick.
        for edition in EDITIONS:
            result = calculate_wall(seismic(edition, horizontal_reinforcement_spacing=1000.0,
                                            seismic_panel_reinforcement_confirmed=True, **BOND_BEAM_15M))
            seismic_items = [c for c in result.checks if c.check_id in SEISMIC_IDS]
            self.assertGreaterEqual(len(seismic_items), 7)
            self.assertEqual([c.check_id for c in seismic_items if c.level != "pass"], [])


class ColumnSizedMembers(unittest.TestCase):
    """A2: definition "Column" 2.2 (S304-14 p24) / 3.1 (S304:24 p28); 7.1.2 (p49) / 8.1.2 (p56); 10.15.4.3
    (p85) / 11.15.4.3 (p102). PR #1's ip.column_dimension_limits is kept (G3 added semi-solid units)."""

    URM = dict(wall_type="Unreinforced masonry", bar_count=0, factored_axial=50.0, factored_moment=5.0,
               factored_shear=5.0)

    def test_definition_uses_strict_limits(self):
        # t = 190: 5(t + 10) = 1000 mm, 3(t + 10) = 600 mm; both strict, as printed.
        for edition in EDITIONS:
            hollow = WallInput(edition=edition, length=500.0, height=3000.0, **self.URM)
            self.assertEqual(status(calculate_wall(hollow), COLUMN), "BLOCKED")
            self.assertIn("column-sized element", detail(calculate_wall(hollow), COLUMN))
            self.assertEqual(status(calculate_wall(replace(hollow, length=600.0)), COLUMN), "PASS")  # 600 not < 600
            self.assertIn("not column-sized", detail(calculate_wall(replace(hollow, length=600.0)), COLUMN))
            self.assertEqual(status(calculate_wall(replace(hollow, height=1000.0)), COLUMN), "PASS")  # 1000 not > 1000
            self.assertEqual(status(calculate_wall(replace(hollow, length=599.0, height=1001.0)), COLUMN), "BLOCKED")
        # t = 140: 5(t + 10) = 750 mm, 3(t + 10) = 450 mm.
        thin = WallInput(length=440.0, height=800.0, thickness=140.0, **self.URM)
        self.assertEqual(status(calculate_wall(thin), COLUMN), "BLOCKED")
        self.assertEqual(status(calculate_wall(replace(thin, length=450.0)), COLUMN), "PASS")

    def test_unreinforced_column_must_be_solid_or_grouted(self):
        for edition, clause in (("S304-14", "2.2 (column); 7.1.2"), ("S304:24", "3.1 (column); 8.1.2")):
            base = WallInput(edition=edition, length=500.0, height=3000.0, **self.URM)
            for condition, expected in (("Hollow ungrouted", "BLOCKED"), ("Fully grouted hollow", "PASS"),
                                        ("Full solid units (100 % net)", "PASS"),
                                        ("Semi-solid units (full mortar bedding)", "BLOCKED")):
                wall = replace(base, unreinforced_condition=condition,
                               unit_solid_fraction=0.8 if condition.startswith("Semi") else 0.56)
                result = calculate_wall(wall)
                self.assertEqual(status(result, COLUMN), expected, condition)
                self.assertEqual(check_by_id(result, COLUMN).clause, clause)

    def test_partially_grouted_column_size_is_blocked(self):
        # 2-15M at 100 mm from each end of a 580 mm pier: s = 380 mm.
        for edition in EDITIONS:
            pier = WallInput(edition=edition, wall_type="Partially grouted reinforced masonry", length=580.0,
                             height=3000.0, bar_count=2, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            self.assertEqual(status(calculate_wall(pier), COLUMN), "BLOCKED")
            # A 600 mm partially grouted pier is a wall, not a column.
            self.assertEqual(status(calculate_wall(replace(pier, length=600.0)), COLUMN), "PASS")

    def test_fully_grouted_column_size_is_a_wall_element(self):
        # 10.15.4.2 / 11.15.4.2 need a bar at each corner; the centred-bar model has none, so 10.15.4.3 /
        # 11.15.4.3 apply: a wall element, grouted solid (fully grouted).
        for edition, clause in (("S304-14", "2.2 (column); 10.15.4.3"), ("S304:24", "3.1 (column); 11.15.4.3")):
            pier = WallInput(edition=edition, length=580.0, height=3000.0, bar_count=2,
                             factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            check = check_by_id(calculate_wall(pier), COLUMN)
            self.assertEqual(check.level, "pass")
            self.assertEqual(check.clause, clause)
            self.assertIn("checked as a grouted-solid wall element", check.detail)


class InfillShearWallRole(unittest.TestCase):
    """G13 (mutant G9-04): infill shear walls (S304-14 10.12 and 7.13, PDF p82 / p59; S304:24 11.12 and 8.13)
    are designed with Pd = 0 in shear, the diagonal strut and the frame anchorage, none of which the app
    implements (register I-30). An infill role is UNSUPPORTED, a missing role INCOMPLETE, the two other
    shear-wall roles pass."""

    def test_roles(self):
        expected = {"infill_shear_wall": "UNSUPPORTED", None: "INCOMPLETE",
                    "loadbearing_shear_wall": "PASS", "non_loadbearing_shear_wall": "PASS"}
        for edition, clause in (("S304-14", "10.12; 7.13"), ("S304:24", "11.12; 8.13")):
            for role, word in expected.items():
                with self.subTest(edition=edition, role=role):
                    result = calculate_wall(WallInput(edition=edition, wall_role=role))
                    self.assertEqual(status(result, "ip.infill_shear_wall_role"), word)
                    self.assertEqual(check_by_id(result, "ip.infill_shear_wall_role").clause, clause)
                    self.assertEqual(check_by_id(result, "ip.infill_shear_wall_role").level,
                                     "pass" if word == "PASS" else "blocked")


class ConstructionConfirmations(unittest.TestCase):
    """A11, ERV-4: 7.1.4 (S304-14 p49), 10.1.3 (p72), 12.5.2.2 (p104), 12.2.5 (p98) -> 12.1.4 (p97) /
    8.1.4 (S304:24 p56), 11.1.3 (p87), 13.5.2.2 (p121), 13.2.5 -> 13.1.4 (p114)."""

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
            self.assertEqual(status(result, "ip.toothed_joints"), "BLOCKED")
            self.assertEqual(check_by_id(result, "ip.toothed_joints").kind, "review")
            self.assertEqual(check_by_id(result, "ip.toothed_joints").clause, clause)
            self.assertEqual(status(calculate_wall(replace(wall, no_toothed_joints_confirmed=True)),
                                    "ip.toothed_joints"), "PASS")

    def test_toothed_joints_left_the_scope_note(self):
        for edition in EDITIONS:
            scope = check_by_id(calculate_wall(WallInput(edition=edition)), "ip.solid_rectangular_wall_scope").detail
            self.assertNotIn("toothed joints", scope)
            self.assertIn("ip.seismic_basis_declared", scope)

    def test_lapped_bars_same_cell_confirmation(self):
        # Default 15M, Class B: ld = 1.15 x 0.8 x 400 x 200 / (min(50, 2.5 x 16 = 40) x sqrt(20))
        # = 73 600 / 178.89 = 411.4 mm; lap = 1.3 x 411.4 = 534.9 mm (no tied compression steel);
        # limit = min(534.9 / 5, 150) = min(107.0, 150) = 107 mm (12.5.2.2 / 13.5.2.2).
        for edition in EDITIONS:
            self.assertFalse(has(calculate_wall(WallInput(edition=edition)), "ip.lapped_bars_same_cell"))
            spliced = calculate_wall(WallInput(edition=edition, splice_present=True))
            self.assertEqual(status(spliced, "ip.lapped_bars_same_cell"), "BLOCKED")
            self.assertIn("= 107 mm", detail(spliced, "ip.lapped_bars_same_cell"))
            ticked = calculate_wall(WallInput(edition=edition, splice_present=True, lap_bars_same_cell_confirmed=True))
            self.assertEqual(status(ticked, "ip.lapped_bars_same_cell"), "PASS")
        # 25M (S304-14): ld = 1.15 x 1.0 x 400 x 500 / (min(50, 2.5 x 25.2 = 63) x sqrt(20)) = 230 000 /
        # 223.6 = 1028.6 mm (k3 = 1.0 above 20M); Class B lap = 1.3 x 1028.6 = 1337.2 mm; 1337.2 / 5 =
        # 267.4 mm > 150 mm, so 150 mm governs.
        big = calculate_wall(WallInput(bar_size="25M", splice_present=True, provided_lap_length=1400.0))
        self.assertIn("= 150 mm", detail(big, "ip.lapped_bars_same_cell"))

    def test_ties_in_mortar_joints_use_the_joint_wire_limit(self):
        # Fixture hazard 0.20 / SC2: ties in joints are permitted by 12.2.5 / 13.2.5.
        base = WallInput(factored_axial=1000.0, compression_reinforcement_tied=True, tie_arrangement_confirmed=True,
                         tie_spacing=150.0)
        untied = calculate_wall(replace(base, compression_reinforcement_tied=False, tie_arrangement_confirmed=False))
        # 6 mm tie: 12.2.1 spacing limit = min(16 x 16, 48 x 6, 190) = 190 >= 150.
        in_grout = calculate_wall(replace(base, tie_diameter=6.0))
        self.assertGreater(in_grout.axial_cap, untied.axial_cap)
        self.assertFalse(has(in_grout, "ip.tie_location"))
        # In a 10 mm joint: limit = min(10 / 2, 5) = 5 mm < 6 mm -> not credited (information, F-070).
        in_joint = calculate_wall(replace(base, tie_diameter=6.0, ties_in_mortar_joints=True))
        self.assertEqual(status(in_joint, "ip.tie_location"), "INFO")
        self.assertIn("not credited", detail(in_joint, "ip.tie_location"))
        self.assertIn("Compression steel credited: no", detail(in_joint, "ip.compression_reinforcement_ties"))
        self.assertEqual(in_joint.axial_cap, untied.axial_cap)
        self.assertEqual(in_joint.moment_resistance, untied.moment_resistance)
        # 4 mm tie in a 10 mm joint: spacing limit min(256, 192, 190) = 190; 3.0 <= 4 <= 5 -> credited.
        small = calculate_wall(replace(base, tie_diameter=4.0, ties_in_mortar_joints=True))
        self.assertNotIn("not credited", detail(small, "ip.tie_location"))
        self.assertGreater(small.axial_cap, untied.axial_cap)
        # 5.5 mm tie in a 12 mm joint: limit = min(12 / 2, 5) = 5 mm -> not credited.
        thick_joint = calculate_wall(replace(base, tie_diameter=5.5, ties_in_mortar_joints=True,
                                             mortar_joint_thickness=12.0))
        self.assertIn("= 5.00 mm. Compression steel is not credited", detail(thick_joint, "ip.tie_location"))
        self.assertEqual(thick_joint.axial_cap, untied.axial_cap)
        # 4 mm tie in a 6 mm joint: limit = min(3, 5) = 3 mm -> not credited.
        thin_joint = calculate_wall(replace(base, tie_diameter=4.0, ties_in_mortar_joints=True,
                                            mortar_joint_thickness=6.0))
        self.assertEqual(thin_joint.axial_cap, untied.axial_cap)

    def test_high_seismic_requires_ties_in_grout(self):
        base = WallInput(factored_axial=1000.0, compression_reinforcement_tied=True, tie_arrangement_confirmed=True,
                         tie_spacing=150.0, tie_diameter=4.0, ties_in_mortar_joints=True)
        # 12.2.5: in grout where IEFaSa(0.2) >= 0.75; 13.2.5: in grout for SC4. Not stated: not credited.
        for changes, credited in (
            ({"ie_fa_sa02": 0.74}, True),
            ({"ie_fa_sa02": 0.75}, False),
            ({"ie_fa_sa02": None}, False),
            ({"edition": "S304:24", "seismic_category": "SC3"}, True),
            ({"edition": "S304:24", "seismic_category": "SC4"}, False),
            ({"edition": "S304:24", "seismic_category": None}, False),
        ):
            wall = replace(base, **changes)
            result = calculate_wall(wall)
            reference = calculate_wall(replace(wall, compression_reinforcement_tied=False, ties_in_mortar_joints=False))
            self.assertEqual(status(result, "ip.tie_location"), "INFO")
            if credited:
                self.assertGreater(result.axial_cap, reference.axial_cap, changes)
            else:
                self.assertEqual(result.axial_cap, reference.axial_cap, changes)
                # The same ties in grout are credited.
                in_grout = calculate_wall(replace(wall, ties_in_mortar_joints=False))
                self.assertGreater(in_grout.axial_cap, reference.axial_cap, changes)


if __name__ == "__main__":
    unittest.main()
