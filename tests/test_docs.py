"""G14 (map DOC, E6, E7): the release docs describe this build.

The README states the page convention once and links the audit note and the PR #1 review. The build it names is
the page's BUILD_MARKER, and its mutant count is the mutation script's. docs/pr1-review-2026-12.md lists every
finding of the PR #1 review once, each with the port group and commit that fixed it, and in its last table the
findings F1 to F13 and F15 to F28 of the final review of the branch, each with severity, clause and commit. docs/audit-2026-12-03.md has
its "Ported onto PR #1" section (B4 now reads Mf <= |Pf| e_t) and names the three further change marks of the
current S304:24 print (11.10.3.2 PDF p98, 13.4.3.2 p116, 13.4.5.2 p117). The September 2026 validation note marks
its errata deferral superseded. No calculation is involved.
"""

import importlib.util
import pathlib
import re
import sys
import unittest

REPO = pathlib.Path(__file__).resolve().parents[1]

# The 70 findings of the PR #1 review (w1 checks: five topics, finder plus verifier). The loads topic and the UI
# topic both have M-1 to M-3; the review note writes them "loads M-n" and "UI M-n".
FINDINGS = (
    [f"L-{i}" for i in range(1, 7)] + [f"loads M-{i}" for i in range(1, 4)]
    + [f"ER-{i}" for i in range(1, 14)] + [f"ERV-{i}" for i in range(1, 5)]
    + [f"UI-{i}" for i in range(1, 10)] + [f"T-{i}" for i in range(1, 8)] + [f"UI M-{i}" for i in range(1, 8)]
    + [f"BX-{i}" for i in range(1, 7)] + [f"BXV-{i}" for i in range(1, 4)]
    + [f"ND-{i}" for i in range(1, 7)] + [f"ND-M{i}" for i in range(1, 7)]
)


FINAL_REVIEW = "## Final review of the whole branch (2026-12-21)"


def read(relative: str) -> str:
    return (REPO / relative).read_text(encoding="utf-8")


def build_marker() -> str:
    match = re.search(r'^BUILD_MARKER = "([^"]+)"', read("streamlit_app.py"), re.MULTILINE)
    assert match is not None
    return match.group(1)


class PR1ReviewNote(unittest.TestCase):
    def setUp(self):
        self.text = read("docs/pr1-review-2026-12.md")
        self.rows = [line for line in self.text.split(FINAL_REVIEW)[0].splitlines()
                     if line.startswith("| ") and not line.startswith("| Id ") and not line.startswith("| ---")]

    def test_every_finding_has_one_row(self):
        self.assertEqual(len(FINDINGS), 70)
        self.assertEqual(len(set(FINDINGS)), 70)
        ids = [row.split(" | ")[0][2:] for row in self.rows]
        self.assertEqual(sorted(ids), sorted(FINDINGS))

    def test_every_row_names_its_group_commit_and_fix(self):
        for row in self.rows:
            cells = [c.strip() for c in row.strip("|").split(" | ")]
            with self.subTest(finding=cells[0]):
                self.assertEqual(len(cells), 5)
                self.assertIn(cells[1], ("high", "medium", "low"))
                self.assertRegex(cells[3], r"^G1?\d `[0-9a-f]{7}`")
                self.assertGreaterEqual(len(cells[4]), len("As ER-4."))

    def test_no_text_calls_a_row_of_nbc_2015_optional(self):
        """F19: R02 / R03 (1.5L + 1.0S) and R06 / R07 (1.5S + 1.0L) are cases 2 and 3 of NBC 2015 Table 4.1.3.2.-A (BC
        Building Code 2018, Division B Section 4.1, PDF p4). No text says that a fail there does not count, how to leave
        them out, or that they match no table; the guide names the source of the NBC 2015 table."""
        texts = {name: read(name) for name in ("README.md", "docs/load-combinations.md", "batch_ui.py",
                                               "nbc_load_sets.py", "load_combinations.py")}
        texts["open points"] = self.text.split("\n## Open points")[1]
        for name, text in texts.items():
            for phrase in ("not a fail", "disable them", "leave them out", "no supplied table", "Removing them"):
                with self.subTest(text=name, phrase=phrase):
                    self.assertNotIn(phrase, " ".join(text.split()))
        guide = " ".join(texts["docs/load-combinations.md"].split())
        self.assertIn("https://free.bcpublications.ca/civix/document/id/public/bcbc2018/bcbc_2018dbp4s41", guide)
        self.assertIn("a copy without soil of **every** 1.0D + 1.0E row", guide)
        self.assertIn("1.5 if the soil is saturated (4.1.3.2.(9)", guide)
        # The guide's table and the row tags name the same codes (the tags are checked by hand in
        # tests/test_nbc_load_sets.py, LegacyRowsOfBothCodes).
        spec = importlib.util.spec_from_file_location("ipw_load_sets", REPO / "nbc_load_sets.py")
        nbc = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = nbc  # its dataclasses look the module up
        self.addCleanup(sys.modules.pop, spec.name)
        spec.loader.exec_module(nbc)
        table = [[cell.strip() for cell in line.strip("|").split(" | ")]
                 for line in texts["docs/load-combinations.md"].splitlines() if re.match(r"\| R\d\d(-| )", line)]
        for column, occupancy in ((2, "ordinary"), (3, "storage")):
            tags = {int(row.row_id[1:]): row.tags[1] for row in nbc.legacy_set(occupancy)}
            listed = {}
            for cells in table:
                numbers = [int(n) for n in re.findall(r"R(\d\d)", cells[0])]
                if "-" in cells[0]:
                    numbers = list(range(numbers[0], numbers[1] + 1))
                listed.update({n: cells[column] for n in numbers})
            self.assertEqual(sorted(listed), list(range(1, 31)))
            for number, cell in listed.items():
                with self.subTest(occupancy=occupancy, row=number, cell=cell):
                    self.assertEqual(cell == "not in the set", number not in tags)
                    if number in tags:
                        both = cell.startswith("both codes")
                        self.assertEqual(both or "S304-14" in cell, "S304-14" in tags[number])
                        self.assertEqual(both or "NBC 2015" in cell, "NBC 2015" in tags[number])
                        self.assertEqual(cell.startswith("neither code"), "neither code" in tags[number])
                        for part in ("for an equipment area or service room", "case 4", "case 5"):  # F24
                            if "neither code" in tags[number]:
                                self.assertEqual(part in cell, part in tags[number])

    def test_the_guide_says_what_an_equipment_area_needs(self):
        """F24, F25: NBC 2015 4.1.3.2.(7) names equipment areas and service rooms (BC Building Code 2018, PDF p4), S304-14
        4.2.2.2 Note (4) (PDF p38) does not. R10, R11 and R14 are S304-14 rows there, and a run without the storage answer
        lacks 1.0L with 1.4W and 1.0E (R22-R24), which needs no snow."""
        guide = " ".join(read("docs/load-combinations.md").split())
        self.assertIn("Cases 4 and 5: R10, R11 and R14. They are in the set and are required for these areas", guide)
        self.assertIn("without the storage answer needs a new run where live load acts together with wind, earthquake or "
                      "snow", guide)
        self.assertIn("for them R10, R11 and R14 are required S304-14 rows", self.text.split("\n## Open points")[1])

    def test_open_points_and_the_bx4_decision_are_stated(self):
        self.assertIn("## Open points", self.text)
        self.assertIn("BX-4, biaxial module not connected", self.text)
        # 10.9.3 / 11.9.3 are the column rule; 10.8 / 11.8 give no equation for walls (register I-38).
        self.assertNotIn("permitted method", self.text)
        self.assertEqual(self.text.count("column rule"), 3)
        self.assertIn("**Bar cut-off (OP8 of the audit note).**", self.text)
        self.assertIn(f"`{build_marker()}`", self.text)


class FinalReviewSection(unittest.TestCase):
    """The final review of the whole branch: F1 to F13 and F15 to F28 once each, F14 refuted."""

    def setUp(self):
        text = read("docs/pr1-review-2026-12.md")
        self.assertEqual(text.count(FINAL_REVIEW), 1)
        self.section = text.split(FINAL_REVIEW)[1].split("\n## ")[0]
        self.rows = [[cell.strip() for cell in line.strip("|").split(" | ")] for line in self.section.splitlines()
                     if line.startswith("| F")]

    def test_every_finding_is_in_one_row_with_clause_and_commit(self):
        ids = [fid for row in self.rows for fid in row[0].split(", ")]
        self.assertEqual(sorted(ids, key=lambda fid: int(fid[1:])), [f"F{i}" for i in range(1, 29) if i != 14])
        for row in self.rows:
            with self.subTest(finding=row[0]):
                self.assertEqual(len(row), 7)
                self.assertIn(row[1], ("high", "medium", "low"))
                self.assertRegex(row[5], r"^`[0-9a-f]{7}`$")
                if row[0] not in ("F13", "F18", "F27", "F28"):  # counts, a label, running the app: no clause
                    self.assertRegex(row[3], r"\d+\.\d.* p\d+")
                self.assertTrue(row[2] and row[4] and row[6])

    def test_the_unsafe_findings_are_recorded_with_their_values(self):
        # S304-14 4.2.2.2 Note (4), PDF p38; the values are worked by hand in tests/test_nbc_load_sets.py.
        row = next(row for row in self.rows if row[0] == "F15")
        self.assertEqual(row[1], "high")
        self.assertIn("4.2.2.2 Note (4) p38", row[3])
        for value in ("1052.5 / 1070.8", "1939.9", "3013.0", "2907.0"):
            self.assertIn(value, row[6])
        self.assertIn("F15, F16, F17, F19, F20, F22 and F26 are the findings with an unsafe result", self.section)
        self.assertNotIn("None of them gave", self.section)
        # F16, F17, F19, F20 and F21: worked by hand in tests/test_nbc_load_sets.py (LegacyTabulatedCompanions,
        # SoilInCustomRows, LegacyRowsOfBothCodes). F22: 1.4 x 252.980 + 1.4 x 300 = 774.2 kN, + 1.5 x 300 = 804.2 kN.
        # F24: LegacyRowsOfBothCodes. F25 and F26: LegacyStorageOccupancy; R24 without snow: 1402.980 + 700 + 900 =
        # 3002.98 kN.
        for finding, clause, values in (("F16", "4.2.2.2 cases 2 and 3 p38", ("54.5", "48.19 / 52.13")),
                                        ("F17", "Notes (2) and (5) p38", ("1478.3 -> 1381.9", "377.7 -> 317.7")),
                                        ("F19", "BC 2018 p4-5", ("1233.2 / 1269.3", "3016.2", "2907.0")),
                                        ("F20", "4.1.4.1.(6), BC 2018 p7", ("1308.6 / 1355.2",)),
                                        ("F21", "10.10.2.3 p81", ("49.65 against Vr 48.19",)),
                                        ("F22", "4.1.3.2.(9), BC 2018 p5", ("774.2 -> 804.2",)),
                                        ("F24", "4.2.2.2 cases 4 and 5, Note (4) p38", ("49.79 against Vr 48.19",)),
                                        ("F25", "4.1.3.2.(7), BC 2018 p4-5", ("1052.5 / 1070.8", "3003.0", "2907.0")),
                                        ("F26", "4.1.3.2.(7), BC 2018 p4", ("2030 against Mr 1939.9",))):
            row = next(row for row in self.rows if row[0] == finding)
            self.assertIn(clause, row[3])
            for value in values:
                self.assertIn(value, row[6])
        self.assertIn("where live load acts together with wind, earthquake or snow, not only with snow", self.section)
        # The source of the NBC 2015 table is named with its address and pages (F19).
        self.assertIn("https://free.bcpublications.ca/civix/document/id/public/bcbc2018/bcbc_2018dbp4s41", self.section)
        # No text of the release calls a printed combination covered because it lies between two rows (F16).
        for name in ("README.md", "docs/load-combinations.md", "batch_ui.py", "docs/pr1-review-2026-12.md"):
            self.assertNotIn("not calculated itself", read(name))

    def test_f14_is_recorded_as_refuted(self):
        self.assertRegex(self.section, r"\nF14 .* was checked and refuted")

    def test_the_face_shell_basis_of_the_errata_values_is_stated(self):
        # F11: 36.2 mm declared / 30 mm app default; the values are pinned by tests/test_s304_24_anchors.py.
        readme = read("README.md")
        self.assertIn("have both face shells declared as 36.2 mm", readme)
        self.assertIn("49.4 kN (passes), 88.5 kN (fails) and 121.0 kN", readme)
        note = read("docs/audit-2026-12-03.md")
        for value in ("49.385 kN", "88.544 kN", "120.998 kN"):
            self.assertIn(value, note)


class ReadmeAndAuditNote(unittest.TestCase):
    def test_readme_states_the_page_convention_once(self):
        readme = read("README.md")
        self.assertEqual(readme.count("## Page references"), 1)
        self.assertIn("PDF pages of the supplied files", readme)
        self.assertIn("April 2024, with the June 2025 errata built in (182 PDF pages)", readme)

    def test_readme_links_the_audit_note_and_the_review(self):
        readme = read("README.md")
        for link in ("docs/audit-2026-12-03.md", "docs/pr1-review-2026-12.md", "docs/validation-2026-09-11.md"):
            with self.subTest(link=link):
                self.assertIn(f"]({link})", readme)
                self.assertTrue((REPO / link).is_file())

    def test_docs_name_the_page_build(self):
        marker = build_marker()
        self.assertEqual(marker, "2026-12-22.04")
        for name in ("README.md", "docs/audit-2026-12-03.md", "docs/pr1-review-2026-12.md"):
            with self.subTest(doc=name):
                self.assertIn(f"`{marker}`", read(name))

    def test_readme_counts_are_the_scripts_counts(self):
        spec = importlib.util.spec_from_file_location("ipw_mutation_test", REPO / "verification" / "mutation_test.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        readme = read("README.md")
        self.assertIn(f"applies {len(module.MUTANTS)} deliberate errors", readme)
        self.assertIn("The 50-case verification matrix", readme)
        self.assertNotIn("42-case", readme)

    def test_audit_note_has_the_port_section(self):
        note = read("docs/audit-2026-12-03.md")
        self.assertEqual(note.count("## Ported onto PR #1"), 1)
        self.assertIn("**B4 now reads Mf <= \\|Pf\\| e_t**", note)
        for clause, page in (("11.10.3.2", "p98"), ("13.4.3.2", "p116"), ("13.4.5.2", "p117")):
            with self.subTest(clause=clause):
                self.assertIn(f"{clause} ({page})", note)
        self.assertNotIn("UNIT_COUNT", note)
        self.assertNotIn("MUTATION_RESULT", note)

    def test_validation_note_marks_the_errata_deferral_superseded(self):
        note = read("docs/validation-2026-09-11.md")
        self.assertTrue(note.splitlines()[2].startswith("> Historical record."))
        self.assertEqual(note.count("(Superseded: the errata were applied on 3 December 2026"), 1)
        self.assertEqual(note.count("(Superseded: closed on 3 December 2026, when the errata were applied"), 1)


if __name__ == "__main__":
    unittest.main()
