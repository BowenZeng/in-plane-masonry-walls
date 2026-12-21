"""G14: clause and page citations of the current S304:24 print, register entries, docs.

PR #1 findings ER-12, UI-5 and ND-M6. PR #1's S304:24 texts cited first-print pages: "11.10.5.1 (p.91)" and
"11.10.4 (p.91)". They cited dcs as "S304:24 3.1". Read on the current print (April 2024, incl. June 2025
errata; 182 PDF pages):
- 11.10.4 (Vr = mu Ch, mu = 1.0) and 11.10.5.1 (Vr = mu C) are on PDF p98, printed p92;
- 8.10.4 (Vr = mu Ch) and 8.10.5 (0.16 phi_m sqrt(f'm) Auc + mu Pd; mu C at the support) are on PDF p64,
  printed p58;
- none of these has phi_m on the friction term, and none carries a change mark;
- dcs is a symbol of 3.2 (PDF p35); 3.1 holds the definitions.
S304-14 10.2.8 (PDF p74) has no Note. S304:24 11.2.8 (PDF p88) has the strut-and-tie Note.
Page numbers are PDF pages of the supplied files (README, "Page references").

Only texts change in G14. No resistance value changes, so these tests pin texts, not numbers.
The final review of the branch (2026-12-21) adds the tie clause of each edition (F7) and the status words of
the register entries I-19 and I-22 (F9).
"""

import pathlib
import re
import sys
import unittest
from dataclasses import replace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from audit_fixture import WallInput, calculate_wall, check, check_by_id, status, trace  # noqa: E402
from in_plane_engine import INTERPRETATIONS  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[1]

STACK = dict(
    bond_pattern="Stack pattern",
    horizontal_reinforcement_type="Bond beam bars",
    horizontal_bar_size="15M",
    horizontal_reinforcement_area=200.0,
    horizontal_reinforcement_spacing=800.0,
    horizontal_continuity_confirmed=True,
    bond_beam_anchorage="mechanical",
    available_horizontal_development=2000.0,
    stack_joint_area=800.0,
    stack_vertical_shear=50.0,
)


class S304_24FrictionTextsCiteTheCurrentPrint(unittest.TestCase):
    """ER-12 / UI-5 / ND-M6 (verifier: three places, register I-4 included)."""

    def test_reinforced_sliding_cites_11_10_5_1_on_pdf_p98(self):
        result = calculate_wall(WallInput(edition="S304:24"))
        self.assertIn("Vr = mu C without phi_m, as printed in 11.10.5.1 (PDF p98) (register I-4)",
                      result.sliding.method)
        self.assertNotIn("p.91", result.sliding.method)

    def test_unreinforced_sliding_cites_8_10_5_on_pdf_p64(self):
        base = WallInput(edition="S304:24", wall_type="Unreinforced masonry")
        joint = calculate_wall(base)
        courses = calculate_wall(replace(base, sliding_plane="Between masonry courses"))
        self.assertIn("Vr = mu C without phi_m, as printed in 8.10.5 (PDF p64) (register I-4)", joint.sliding.method)
        self.assertIn("mu Pd without phi_m as printed in 8.10.5 (PDF p64) (register I-4)", courses.sliding.method)
        for result in (joint, courses):
            self.assertNotIn("p.58", result.sliding.method)

    def test_stack_pattern_joint_cites_11_10_4_and_8_10_4(self):
        reinforced = calculate_wall(WallInput(edition="S304:24", **STACK))
        unreinforced = calculate_wall(WallInput(edition="S304:24", wall_type="Unreinforced masonry", **STACK))
        self.assertIn("Vr = mu Ch without phi_m, as printed in 11.10.4 (PDF p98) (register I-4)",
                      check(reinforced, "Stack-pattern vertical joint shear").detail)
        self.assertIn("Vr = mu Ch, mu = 1.0, without phi_m as printed in 8.10.4 (PDF p64) (register I-4)",
                      check(unreinforced, "Stack-pattern vertical joint shear").detail)

    def test_s304_14_friction_texts_keep_phi_m(self):
        # S304-14 10.10.5.1 / 7.10.5.1 (PDF p81 / p57) carry phi_m; nothing changes there.
        result = calculate_wall(WallInput(edition="S304-14"))
        self.assertIn("Vr = phi_m mu C (10.10.5.1)", result.sliding.method)

    def test_no_first_print_page_or_wording_is_left_in_the_app(self):
        # The first-print cites and the "printed without sqrt(f'm)" wording PR #1 had (ER-12, ND-M6).
        stale = ("p.91", "(p.58)", "printed April 2024 8.10.2.3", "without sqrt(f'm), p.57",
                 "S304:24 3.1: outside masonry surface")  # 3.1 stays for the definitions (Column, units)
        for name in ("in_plane_engine.py", "streamlit_app.py", "batch_ui.py", "batch_reporting.py",
                     "load_combinations.py", "biaxial_section.py"):
            text = (REPO / name).read_text(encoding="utf-8")
            for pattern in stale:
                with self.subTest(file=name, pattern=pattern):
                    self.assertNotIn(pattern, text)


class DcsIsASymbolOfClause3_2(unittest.TestCase):
    """ND-M6: S304:24 defines dcs in 3.2 (PDF p35), not 3.1."""

    def test_vertical_bar_dowel_and_bond_beam_texts(self):
        bars = calculate_wall(WallInput(edition="S304:24"))
        dowels = calculate_wall(WallInput(edition="S304:24", wall_type="Unreinforced masonry", urm_dowel_count=2))
        beams = calculate_wall(WallInput(edition="S304:24", **STACK))
        texts = {
            "vertical bars": bars.detailing.vertical_development_basis,
            "base dowels": trace(dowels, "vertical ld").equation,
            "bond-beam bars": beams.detailing.horizontal_development_basis,
        }
        for label, text in texts.items():
            with self.subTest(steel=label):
                self.assertIn("S304:24 3.2 dcs: outside masonry surface", text)
                self.assertNotIn("3.1", text)


class DeepSectionNoteFollowsTheEdition(unittest.TestCase):
    """G2 open point: the strut-and-tie Note is S304:24 11.2.8's; S304-14 10.2.8 has none.

    Squat wall 5000 x 3000 x 140, 30 MPa units, 5-15M, Pf = Pd = -300 kN, Mf 0.5 kN-m: the reduced-arm
    moment at d = min(0.67 lw, 0.7 hw) = 2100 mm is negative in both editions (register I-10), so Mr is not
    defined and the P-M text asks for a more detailed analysis.
    """

    def test_note_is_cited_for_s304_24_only(self):
        for edition, note in (("S304-14", False), ("S304:24", True)):
            with self.subTest(edition=edition):
                result = calculate_wall(WallInput(edition=edition, length=5000.0, height=3000.0, thickness=140.0,
                                                  nominal_unit_strength=30.0, factored_axial=-300.0,
                                                  factored_moment=0.5, dead_load_compression=-300.0))
                self.assertEqual(result.moment_resistance_reason, "deep_section_model_outside_range")
                text = check(result, "Axial load plus in-plane moment").detail
                self.assertIn("a more detailed analysis (e.g. strut-and-tie", text)
                self.assertEqual("11.2.8 Note" in text, note)


class SeismicTieTextFollowsTheEdition(unittest.TestCase):
    """Final review F7: the size and spacing of the lateral ties are S304-14 12.2.1 (PDF p97) / S304:24 13.2.1
    (PDF p114). S304:24 12.2.1 is a beam clause and S304-14 13.2.1 is in the prestressed chapter, so the text
    names the clause of its own edition only. Hinge-region ties: 16.6.5 (PDF p118) / 17.6.5 (PDF p137)."""

    def test_tie_clause_of_the_edition(self):
        for edition, own, other, hinge in (("S304-14", "12.2.1", "13.2.1", "16.6.5"),
                                           ("S304:24", "13.2.1", "12.2.1", "17.6.5")):
            with self.subTest(edition=edition):
                result = calculate_wall(WallInput(edition=edition, sfrs_wall=True, compression_reinforcement_tied=True,
                                                  tie_arrangement_confirmed=True, tie_diameter=6.0, tie_spacing=150.0))
                item = check_by_id(result, "ip.seismic_compression_steel_ties")
                self.assertIn(f"ties at 150 mm ({own}). In the plastic hinge region", item.detail)
                self.assertNotIn(other, item.detail)
                self.assertIn(hinge, item.detail)
                self.assertIn(hinge, item.clause)


class RegisterEntries(unittest.TestCase):
    """Register I-4 (ER-12), I-7 (map B4: the port keeps PR #1's e_t reading) and I-41 (the computed Auc of G8)."""

    def test_i4_cites_the_current_print(self):
        entry = INTERPRETATIONS["I-4"]
        for text in ("8.10.5", "PDF p64", "11.10.5.1", "PDF p98, printed p92", "no change mark"):
            self.assertIn(text, entry["reading"].replace("none with a change mark", "no change mark"))
        self.assertNotIn("p.91", entry["reading"])
        self.assertIn("ER-12", entry["findings"])

    def test_i7_names_the_clause_and_the_audit_difference(self):
        entry = INTERPRETATIONS["I-7"]
        self.assertIn("11.10.2.6.3 e)", entry["question"])
        self.assertIn("Mf <= |Pf| e_t", entry["reading"])
        self.assertIn("B4", entry["findings"])

    def test_i41_states_the_computed_auc_method(self):
        entry = INTERPRETATIONS["I-41"]
        self.assertEqual(entry["class"], "P")
        self.assertIn("3(lw/2 - e)", entry["reading"])
        self.assertIn("F-045", entry["findings"])
        # The Auc trace row of a between-course joint points at the entry.
        result = calculate_wall(WallInput(edition="S304-14", wall_type="Unreinforced masonry",
                                          sliding_plane="Between masonry courses"))
        self.assertIn("register I-41", trace(result, "Auc").equation)

    def test_register_status_words_are_the_reported_ones(self):
        # Final review F9. A code limit that is not met reads BLOCKED (batch_reporting.check_status: FAIL is for
        # category "resistance" only), so the register says BLOCKED. Walls: 400 x 3000 mm semi-solid
        # unreinforced (h = 3000 > 5 (190 + 10), lw = 400 < 3 (190 + 10): 7.1.2 PDF p49 / 8.1.2 PDF p56);
        # unreinforced, and 5-15M with no horizontal steel, at IEFaSa(0.2) = 0.5 / SC3 (4.5.1 PDF p39, 16.4.5.1
        # PDF p117 / 5.5.1 PDF p45, 17.4.5.1 PDF p135).
        for edition in ("S304-14", "S304:24"):
            urm = WallInput(edition=edition, wall_type="Unreinforced masonry", ie_fa_sa02=0.5, seismic_category="SC3")
            column = replace(urm, length=400.0, unreinforced_condition="Semi-solid units (full mortar bedding)",
                             unit_solid_fraction=0.8, factored_axial=50.0, factored_moment=5.0, factored_shear=5.0)
            bars = WallInput(edition=edition, ie_fa_sa02=0.5, seismic_category="SC3")
            for wall, check_id in ((column, "ip.column_dimension_limits"), (urm, "ip.seismic_urm_limit"),
                                   (bars, "ip.seismic_minimum_horizontal_steel"), (bars, "ip.seismic_total_steel")):
                with self.subTest(edition=edition, item=check_id):
                    self.assertEqual(status(calculate_wall(wall), check_id), "BLOCKED")
        self.assertEqual(INTERPRETATIONS["I-19"]["blocking"], "ip.column_dimension_limits BLOCKED")
        self.assertIn("seismic minimum steel, spacing and URM limit BLOCKED when not met",
                      INTERPRETATIONS["I-22"]["blocking"])
        self.assertEqual([key for key, entry in INTERPRETATIONS.items() if "FAIL" in entry["blocking"]], [])

    def test_every_register_id_cited_in_the_engine_exists(self):
        text = (REPO / "in_plane_engine.py").read_text(encoding="utf-8")
        cited = set(re.findall(r"register (I-\d+)", text))
        self.assertTrue(cited)
        self.assertEqual(sorted(cited - set(INTERPRETATIONS)), [])


if __name__ == "__main__":
    unittest.main()
