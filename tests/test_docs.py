"""G14 (map DOC, E6, E7): the release docs describe this build.

The README states the page convention once and links the audit note and the PR #1 review. The build it names is
the page's BUILD_MARKER, and its mutant count is the mutation script's. docs/pr1-review-2026-12.md lists every
finding of the PR #1 review once, each with the port group and commit that fixed it, and in its last table the
findings F1 to F13 and F15 to F18 of the final review of the branch, each with severity, clause and commit. docs/audit-2026-12-03.md has
its "Ported onto PR #1" section (B4 now reads Mf <= |Pf| e_t) and names the three further change marks of the
current S304:24 print (11.10.3.2 PDF p98, 13.4.3.2 p116, 13.4.5.2 p117). The September 2026 validation note marks
its errata deferral superseded. No calculation is involved.
"""

import importlib.util
import pathlib
import re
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

    def test_open_points_and_the_bx4_decision_are_stated(self):
        self.assertIn("## Open points", self.text)
        self.assertIn("BX-4, biaxial module not connected", self.text)
        # 10.9.3 / 11.9.3 are the column rule; 10.8 / 11.8 give no equation for walls (register I-38).
        self.assertNotIn("permitted method", self.text)
        self.assertEqual(self.text.count("column rule"), 3)
        self.assertIn("**Bar cut-off (OP8 of the audit note).**", self.text)
        self.assertIn(f"`{build_marker()}`", self.text)


class FinalReviewSection(unittest.TestCase):
    """The final review of the whole branch: F1 to F13 and F15 to F18 once each, F14 refuted."""

    def setUp(self):
        text = read("docs/pr1-review-2026-12.md")
        self.assertEqual(text.count(FINAL_REVIEW), 1)
        self.section = text.split(FINAL_REVIEW)[1].split("\n## ")[0]
        self.rows = [[cell.strip() for cell in line.strip("|").split(" | ")] for line in self.section.splitlines()
                     if line.startswith("| F")]

    def test_every_finding_is_in_one_row_with_clause_and_commit(self):
        ids = [fid for row in self.rows for fid in row[0].split(", ")]
        self.assertEqual(sorted(ids, key=lambda fid: int(fid[1:])), [f"F{i}" for i in range(1, 19) if i != 14])
        for row in self.rows:
            with self.subTest(finding=row[0]):
                self.assertEqual(len(row), 7)
                self.assertIn(row[1], ("high", "medium", "low"))
                self.assertRegex(row[5], r"^`[0-9a-f]{7}`$")
                if row[0] not in ("F13", "F18"):  # a count and a field list; a label: no clause
                    self.assertRegex(row[3], r"\d+\.\d.* p\d+")
                self.assertTrue(row[2] and row[4] and row[6])

    def test_f15_to_f17_are_recorded_as_the_unsafe_findings(self):
        # S304-14 4.2.2.2 Note (4), PDF p38; the values are worked by hand in tests/test_nbc_load_sets.py.
        row = next(row for row in self.rows if row[0] == "F15")
        self.assertEqual(row[1], "high")
        self.assertIn("4.2.2.2 Note (4) p38", row[3])
        for value in ("1052.5 / 1070.8", "1939.9", "3013.0", "2907.0"):
            self.assertIn(value, row[6])
        self.assertIn("F15, F16 and F17 are the findings with an unsafe result", self.section)
        self.assertNotIn("None of them gave", self.section)
        # F16 and F17: worked by hand in tests/test_nbc_load_sets.py (LegacyTabulatedCompanions, SoilInCustomRows).
        for finding, clause, values in (("F16", "4.2.2.2 cases 2 and 3 p38", ("54.5", "48.19 / 52.13")),
                                        ("F17", "Notes (2) and (5) p38", ("1478.3 -> 1381.9", "377.7 -> 317.7"))):
            row = next(row for row in self.rows if row[0] == finding)
            self.assertIn(clause, row[3])
            for value in values:
                self.assertIn(value, row[6])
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
        self.assertEqual(marker, "2026-12-22.01")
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
