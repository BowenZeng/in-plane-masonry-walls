"""Behavior-level Streamlit regressions for the load-case workflow.

Expected values are hand values (derivation in each test) or equalities with
the load layer; none is a recorded engine output. The class is skipped below
the pinned Streamlit 1.61.1 (plan 7.3, F-148).
"""
import json
import math
from pathlib import Path
import unittest

try:
    import streamlit
    from streamlit.testing.v1 import AppTest
except ImportError:
    streamlit = AppTest = None

APP = str(Path(__file__).resolve().parents[1] / "streamlit_app.py")
STREAMLIT_FLOOR = (1, 61, 1)


def installed_streamlit():
    if streamlit is None:
        return (0, 0, 0)
    parts = []
    for piece in streamlit.__version__.split(".")[:3]:
        digits = ""
        for char in piece:
            if not char.isdigit():
                break
            digits += char
        parts.append(int(digits or 0))
    return tuple(parts + [0] * (3 - len(parts)))


def control(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


def table(app, *columns):
    return next(item.value for item in app.dataframe if set(columns) <= set(item.value.columns))


def tables(app, *columns):
    return [item.value for item in app.dataframe if set(columns) <= set(item.value.columns)]


def notices(app):
    return [str(m.value) for kind in ("info", "warning", "error", "success") for m in getattr(app, kind)]


def case_row(case_id, p=200.0, m=50.0, v=20.0, lateral=0.0):
    # WP2: each direct case declares its signed lateral axial load (None = undeclared).
    return {"Case ID": case_id, "Name": case_id, "Enabled": True,
            "P (kN)": p, "M (kN-m)": m, "V (kN)": v,
            "Joint V (kN)": None, "Counteracting dead load D_cnt (kN)": None,
            "Signed lateral axial in this case (kN)": lateral,
            "Coupling-beam axial in this case (kN)": None}


# Hand values (default sidebar wall: lw 5000, t 190, 5-15M at e = 100, fy 400,
# f'gr 20 MPa, unit solid fraction 0.56, masonry 2100 / grout 2350 kg/m3).
PHI_M, PHI_S, FY, AB_15M = 0.60, 0.85, 400.0, 200.0


def self_weight(height_mm, *, glf=1.0, length=5000.0, thickness=190.0):
    """Wall weight above the section in kN: lw h t (sf rho_m + (1 - sf) glf rho_g) g."""
    return length * height_mm * thickness * 1.0e-9 * (0.56 * 2100.0 + 0.44 * glf * 2350.0) * 9.81 / 1000.0


def slide_14(pd, developed_bars):
    """S304-14 10.10.5.1: Vr = phi_m mu (Pd + phi_s As,dev fy), mu = 1.0, in kN."""
    return PHI_M * 1.0 * max(0.0, pd + PHI_S * developed_bars * AB_15M * FY / 1000.0)


def slide_24(pd, developed_bars):
    """S304:24 11.10.5.1 as printed (register I-4): Vr = mu (Pd + phi_s As,dev fy), in kN.

    kdev = 1: ld = 1.15 k3 fy Ab / ((dcs + Ktr) sqrt(f'gr)) with (dcs + Ktr) at
    the 2.5 db = 40 mm cap = 1.15 x 0.8 x 400 x 200 / (40 x sqrt(20)) = 411.4 mm
    < 1200 mm available (S304:24 13.4.2.3; S304-14 12.4.2.3 gives the same).
    """
    return 1.0 * max(0.0, pd + PHI_S * developed_bars * AB_15M * FY / 1000.0)


LEGACY_SET = "Legacy reference set with principal-only rows (not NBC 2025)"
OCCUPANCY = "Occupancy of the area carrying L"
# F15: the legacy set needs the occupancy (S304-14 4.2.2.2 Note (4), NBC 2015 4.1.3.2.(7)); it has no default.
LEGACY_ORDINARY = "Ordinary occupancy (companion L as tabulated)"
LEGACY_STORAGE = "Storage occupancy; under NBC 2015 also an equipment area or service room (larger companion L)"
ORDINARY_CONDITIONS = (("Importance category", "Normal"),
                       ("Occupancy of the area carrying L", "Ordinary (companion L as tabulated)"),
                       ("Roof live load", "Roof live load included in L"),
                       ("Parking deck", "No parking deck"),
                       ("Dead-load parts", "None: D only"),
                       ("Fixed parts of W and E", "None: W and E fully reversible"),
                       ("Basis of the entered S and W",
                        "NBC 2025 ULS-specified S and W (ULS importance factors included)"))
DCNT_SIDEBAR = "Unfactored counteracting dead load above wall D_cnt (kN)"


@unittest.skipIf(AppTest is None or installed_streamlit() < STREAMLIT_FLOOR,
                 "Install requirements.txt (Streamlit 1.61.1) to run UI checks")
class StreamlitRegressionTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(APP).run(timeout=40)
        self.assertFalse(self.app.exception)
        # G11 (loads M-2): the sidebar D_cnt starts blank; the hand values of
        # these tests use D_cnt = 150 kN for rows that leave theirs blank.
        control(self.app, "number_input", DCNT_SIDEBAR).set_value(150.0)
        self.run_app()

    def run_app(self):
        self.app.run(timeout=40)
        self.assertFalse(self.app.exception)

    def set_cases(self, rows):
        self.app.session_state["direct_rows"] = rows
        self.app.session_state["direct_version"] += 1
        self.run_app()

    def set_input(self, kind, label, value):
        control(self.app, kind, label).set_value(value)
        self.run_app()

    def results(self):
        return table(self.app, "IP resistance", "Additional checks")

    def result(self, case_id, edition):
        return self.results().set_index(["Case ID", "Edition"]).loc[(case_id, edition)]

    def declare_seismic(self, system, sfrs_type=None, role="Loadbearing shear wall", hazard=None, category=None,
                        ticks=()):
        """G9: hazard (S304-14 IEFaSa(0.2)) and category (S304:24) are entered when given; ticks are
        checkbox labels of the seismic declaration form."""
        control(self.app, "selectbox", "Seismic force-resisting system (SFRS)").select(system)
        if sfrs_type is not None:
            control(self.app, "selectbox", "SFRS wall type").select(sfrs_type)
        control(self.app, "selectbox", "Shear-wall role").select(role)
        if hazard is not None:
            control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(hazard)
        if category is not None:
            control(self.app, "selectbox", "S304:24: Seismic Category").select(category)
        for label in ticks:
            control(self.app, "checkbox", label).set_value(True)
        control(self.app, "button", "Apply seismic declaration").click()
        self.run_app()

    def statuses(self):
        """Check -> Status of the selected case, one Series per edition (S304-14, S304:24)."""
        return [t.set_index("Check")["Status"] for t in tables(self.app, "Check", "Category", "Clause")]

    def check_results(self):
        return [t.set_index("Check")["Result"] for t in tables(self.app, "Check", "Category", "Clause")]

    def clear_wall_items(self):
        """G9: tick every wall-level review item of the default wall: connections, toothed joints, A371."""
        for label in ("Wall-to-foundation force transfer confirmed", "Wall-to-floor/roof force transfer confirmed",
                      "No toothed joints in this shear wall", "CSA A371 reinforcement clearance and placement confirmed"):
            control(self.app, "checkbox", label).set_value(True)
        self.run_app()

    def generated_mode(self, load_set=None, occupancy=None):
        """occupancy: the declaration of the legacy set (F15); the NBC 2025 set asks for its own in its form."""
        control(self.app, "radio", "Load entry mode").set_value("Generate from unfactored actions")
        self.run_app()
        if load_set is not None:
            self.set_input("selectbox", "ULS load-combination set", load_set)
        if occupancy is not None:
            self.set_input("selectbox", OCCUPANCY, occupancy)

    def contributions(self, values):
        """Apply {load type: (P, M, V)} in the contribution table (rows in LOAD_TYPES order)."""
        version = self.app.session_state["generated_version"]
        order = [row["Load"] for row in self.app.session_state["contribution_rows"]]
        self.app.session_state[f"contribution_editor_{version}"] = {
            "edited_rows": {order.index(key): dict(zip(("P (kN)", "M (kN-m)", "V (kN)"), pmv))
                            for key, pmv in values.items()}, "added_rows": [], "deleted_rows": []}
        control(self.app, "button", "Apply unfactored actions and combinations").click()
        self.run_app()

    def load_sets(self):
        return set(table(self.app, "Load set", "Source", "Input fingerprint")["Load set"])

    def save_oop_results(self):
        for edition in ("S304-14", "S304:24"):
            control(self.app, "checkbox", f"{edition} linked OOP result supplied").set_value(True)
            control(self.app, "number_input", f"{edition} OOP utilization").set_value(0.1)
            control(self.app, "checkbox", f"{edition} OOP stability passes").set_value(True)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()

    def banner(self):
        return [w.value for w in self.app.warning
                if "Seismic provisions not evaluated: S304-14 Clause 16 / S304:24 Clause 17" in w.value]

    def hazard_banner(self):
        return [w.value for w in self.app.warning if "Seismic hazard not stated" in w.value]

    def test_default_case_has_existing_demands_and_all_batch_exports(self):
        frame = self.results()
        self.assertEqual(len(frame), 2)
        self.assertEqual(set(frame["Case ID"]), {"CASE-1"})
        self.assertTrue((frame["P (kN)"] == 300).all())  # G10 (UI M-4): was 200 kN, below Pd 227.68 kN
        self.assertTrue((frame["Signed M (kN-m)"] == 1000).all())
        self.assertTrue((frame["Signed V (kN)"] == 200).all())
        self.assertEqual(set(frame["Edition"]), {"S304-14", "S304:24"})
        self.assertEqual(len(self.app.get("vega_lite_chart")), 1)
        labels = {b.label for b in self.app.get("download_button")}
        self.assertEqual(labels, {"All-case results CSV", "Governing cases CSV", "Checks CSV",
                                 "Calculation traces CSV", "P-M points CSV"})
        self.assertEqual(self.app.get("link_button")[0].proto.url,
                         "https://github.com/BowenZeng/in-plane-masonry-walls")

    def test_page_states_the_standards_and_their_print(self):
        """G10 (E2): the page names both standards and the S304:24 print it follows (April 2024 with the
        June 2025 errata: 8.10.2.3 vm with sqrt(f'm), PDF p63)."""
        self.assertIn("Standards: CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata).",
                      [c.value for c in self.app.caption])

    def test_page_shows_the_build_of_the_audit_port(self):
        """G14 (E2): the footer names the release build of the audit port; PR #1's build is gone."""
        captions = [c.value for c in self.app.caption]
        self.assertIn("Build 2026-12-22.04", captions)
        self.assertNotIn("Build 2026-11-02.01", captions)

    def test_default_row_carries_its_dead_load(self):
        """G10 (UI M-4): the default direct row is P 300 kN. With N_lat 0 the default wall gives Pd =
        0.9 (150 + 102.98) = 227.68 kN <= Pf = 300 kN: no 'Case Pd above Pf' item. A row at P 200 kN
        cannot carry that dead load: the item is INCOMPLETE in both editions (S304-14 10.10, S304:24 11.10)."""
        self.set_cases([case_row("CASE-1", p=300.0, m=1000.0, v=200.0)])
        for checks in tables(self.app, "Check", "Category", "Clause"):
            self.assertNotIn("Case Pd above Pf", set(checks["Check"]))
        self.set_cases([case_row("CASE-1", p=200.0, m=1000.0, v=200.0)])
        pd = 0.9 * (150.0 + self_weight(5000.0))
        self.assertAlmostEqual(pd, 227.682, places=3)
        for checks, clause in zip(tables(self.app, "Check", "Category", "Clause"), ("10.10", "11.10")):
            item = checks.set_index("Check").loc["Case Pd above Pf"]
            self.assertEqual((item["Status"], item["Clause"]), ("INCOMPLETE", clause))
            self.assertIn("Pd = 227.68 kN exceeds Pf = 200.00 kN", item["Result"])
        self.assertTrue((self.results()["Additional checks"] == "OUTSTANDING").all())

    def test_result_table_shows_vr_max_routes_and_sliding_steel(self):
        """G10 (C3, UI-4): default wall, case P 300 / M 1000 / V 200 kN, N_lat 0, no horizontal steel,
        base joint with the five 15M developed. Pd = 0.9 (150 + 102.98) = 227.682 kN; dv = 4000 mm.
        S304-14 (10.10.2.1-10.10.2.3, PDF p80-81): Mf/(Vf dv) = 1000e6 / (200e3 x 4000) = 1.25 -> 1.0;
          vm = 0.16 x 1.0 x sqrt(7.5) = 0.43818 MPa; Vm = 0.6 (0.43818 x 190 x 4000 + 0.25 x 227 682)
          = 233.962 kN < Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 = 499.523 kN: Vm + Vs governs;
          Vf < Vm, so no horizontal Av is required. Sliding (10.10.5.1): Vr = 0.6 (227.682 + 0.85 x 1000 x
          400 / 1000) = 340.609 kN; required As = (200 000 / 0.6 - 227 682) / 340 = 310.74 mm2.
        S304:24 (11.10.2.1-11.10.2.6, PDF p95-96): Vr,max = 0.25 x 0.6 x 9 x 190 x 4000 = 1026.0 kN.
          Av = 0 < Av,min: simplified beta = 230 / (1000 + 1.4 x 4000) = 0.0348485, Vm = 0.6 x 0.0348485 x 3
          x 190 x 4000 = 47.673 kN; general eps_x = (1000e6 / 4000 + 200e3 - 150e3) / (2 x 200 000 x 600)
          = 0.00125, beta = 0.40 / 2.875 x 1300 / 6600 = 0.0274045, Vm = 37.489 kN, the lower (general
          route). theta = 29 + 7000 x 0.00125 = 37.75 deg, dv cot theta = 5166 mm -> hw = 5000 mm; required
          Av at s = 200 mm = (200 000 - 37 489) x 200 / (0.85 x 400 x 5000) = 19.12 mm2. Sliding (11.10.5.1,
          register I-4): Vr = 227.682 + 340 = 567.682 kN >= Vf, required As = 0.
        """
        self.set_cases([case_row("CASE-1", p=300.0, m=1000.0, v=200.0)])
        expected = {
            "S304-14": {"Vr diagonal (kN)": 233.962, "Vr,max (kN)": 499.523, "vm (MPa)": 0.43818,
                        "Required horizontal Av (mm2)": 0.0, "Vr without horizontal steel (kN)": 233.962,
                        "Vr sliding (kN)": 340.609, "As required across sliding plane (mm2)": 310.74,
                        "As,dev across sliding plane (mm2)": 1000.0},
            "S304:24": {"Vr diagonal (kN)": 37.489, "Vr,max (kN)": 1026.0, "S304:24 simplified Vr (kN)": 47.673,
                        "S304:24 general Vr (kN)": 37.489, "Required horizontal Av (mm2)": 19.12,
                        "Vr without horizontal steel (kN)": 37.489, "Vr sliding (kN)": 567.682,
                        "As required across sliding plane (mm2)": 0.0, "As,dev across sliding plane (mm2)": 1000.0},
        }
        for edition, values in expected.items():
            row = self.result("CASE-1", edition)
            for column, value in values.items():
                with self.subTest(edition=edition, column=column):
                    self.assertAlmostEqual(float(row[column]), value, delta=0.006)
        self.assertEqual(self.result("CASE-1", "S304-14")["Diagonal Vr governed by"], "Vm + Vs")
        self.assertEqual(self.result("CASE-1", "S304:24")["Diagonal Vr governed by"], "Vm + Vs (general route)")
        s304_14, s304_24 = (t.set_index("variable") for t in tables(self.app, "variable", "value", "equation"))
        self.assertEqual(s304_14.loc["Vr,max", "value"], "499.523")
        self.assertEqual(s304_24.loc["Vr (general)", "value"], "37.489")
        self.assertIn("selected", s304_24.loc["Vr (general)", "equation"])

    def test_units_above_30_mpa_use_the_30_or_more_row(self):
        """G10 (OP12): Table 4 (S304-14 PDF p131; S304:24 Table 4) stops at the '30 or more' row, so 35 and
        40 MPa units take the 30 MPa values: Type S grouted f'm = 13.5 MPa (S304-14) and 16.0 MPa (S304:24).
        The results do not change from 30 to 40 MPa."""
        label = "Specified unit strength (MPa)"
        self.assertEqual(control(self.app, "selectbox", label).options,
                         ["10.0", "15.0", "20.0", "25.0", "30.0", "35.0", "40.0"])
        self.set_cases([case_row("CASE-1", p=300.0, m=1000.0, v=200.0)])
        frames = {}
        for strength in (30.0, 40.0):
            self.set_input("selectbox", label, strength)
            frames[strength] = self.results().drop(columns=["Input fingerprint"], errors="ignore")
            for trace, fm in zip(tables(self.app, "variable", "value", "equation"), (13.5, 16.0)):
                self.assertAlmostEqual(float(trace.set_index("variable").loc["f'm,g", "value"]), fm)
        self.assertTrue(frames[30.0].equals(frames[40.0]))

    def test_prefilled_face_shell_is_not_a_declaration(self):
        """G10 (UI M-5, register I-14): hollow unreinforced default wall. The prefilled 36.2 mm face shell
        is used, but S304-14 reports it as not declared (INCOMPLETE, 7.3) until it is edited or the unit
        geometry is confirmed. S304:24 uses the 3.1 minimum face shell, declared only by entering it."""
        title = "Unit face-shell thickness declared"
        face = "Mortar-bedded face-shell thickness tf (mm) - reference value, confirm"
        self.set_cases([case_row("U", p=300.0, m=150.0, v=30.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        s304_14, s304_24 = (t.set_index("Check") for t in tables(self.app, "Check", "Category", "Clause"))
        self.assertEqual(s304_14.loc[title, "Status"], "INCOMPLETE")
        self.assertIn("tf = 36.2 mm", s304_14.loc[title, "Result"])
        self.assertIn("reference", s304_14.loc[title, "Result"])
        self.assertEqual(s304_24.loc[title, "Status"], "INCOMPLETE")
        self.set_input("checkbox", "Selected unit geometry is confirmed", True)
        s304_14, s304_24 = (t.set_index("Check") for t in tables(self.app, "Check", "Category", "Clause"))
        self.assertEqual(s304_14.loc[title, "Status"], "PASS")
        self.assertIn("declared", s304_14.loc[title, "Result"])
        self.assertEqual(s304_24.loc[title, "Status"], "INCOMPLETE")
        self.set_input("checkbox", "Selected unit geometry is confirmed", False)
        self.assertEqual(tables(self.app, "Check", "Category", "Clause")[0].set_index("Check").loc[title, "Status"],
                         "INCOMPLETE")
        # An entered value is a declaration: Ae = 2 x 32 x 5000 = 320 000 mm2 (S304-14).
        self.set_input("number_input", face, 32.0)
        self.assertEqual(tables(self.app, "Check", "Category", "Clause")[0].set_index("Check").loc[title, "Status"],
                         "PASS")
        trace = tables(self.app, "variable", "value", "equation")[0].set_index("variable")
        self.assertAlmostEqual(float(trace.loc["Ae", "value"]), 320_000.0)

    def test_reduced_auc_entry_lowers_the_unreinforced_bond_route(self):
        """G10 (R5): a per-case Auc/Ae at or below the computed value is used as entered (no confirmation).

        Hollow unreinforced default wall between courses, case P 200 / M 0 / V 30 kN, N_lat 0.
        SW = 5 x 5 x 0.19 x 0.56 x 2100 x 9.81 = 54.799 kN, Pd = 0.9 (150 + 54.799) = 184.319 kN.
        M = 0: uncracked, computed Auc = Ae.
        S304-14 7.10.5.1 (PDF p57): Ae = 2 x 36.2 x 5000 = 362 000 mm2, f'm = 10 MPa; blank:
          Vr = 0.16 x 0.6 x sqrt(10) x 362 000 + 0.6 x 184 319 = 109.895 + 110.591 = 220.487 kN;
          Auc/Ae = 0.2: 0.096 x sqrt(10) x 72 400 + 110.591 = 21.979 + 110.591 = 132.570 kN.
        S304:24 8.10.5 (mu C without phi_m, register I-4): 3.1 minimum face shell not entered, reference 30 mm:
          Ae = 2 x 30 x 5000 = 300 000 mm2, f'm = 12 MPa; blank: 0.096 x sqrt(12) x 300 000 + 184.319 =
          99.766 + 184.319 = 284.085 kN; Auc/Ae = 0.2: 19.953 + 184.319 = 204.272 kN.
        """
        self.set_cases([case_row("U", p=200.0, m=0.0, v=30.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.set_input("selectbox", "Sliding plane", "Between masonry courses")
        self.assertAlmostEqual(self.result("U", "S304-14")["Vr sliding (kN)"], 220.487, delta=0.001)
        self.assertAlmostEqual(self.result("U", "S304:24")["Vr sliding (kN)"], 284.085, delta=0.001)
        self.assertAlmostEqual(float(self.result("U", "S304-14")["Computed Auc (mm2)"]), 362_000.0, delta=0.5)
        self.assertAlmostEqual(float(self.result("U", "S304:24")["Computed Auc (mm2)"]), 300_000.0, delta=0.5)
        control(self.app, "number_input", "Uncracked effective-area fraction Auc/Ae").set_value(0.2)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        self.assertAlmostEqual(self.result("U", "S304-14")["Vr sliding (kN)"], 132.570, delta=0.001)
        self.assertAlmostEqual(self.result("U", "S304:24")["Vr sliding (kN)"], 204.272, delta=0.001)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            self.assertNotIn("Entered Auc above the computed in-plane value", set(checks["Check"]))
        for edition in ("S304-14", "S304:24"):  # no dowel crosses a bed joint between courses (7.10.5.1 / 8.10.5)
            self.assertIsNone(self.result("U", edition)["As required across sliding plane (mm2)"])

    def test_selection_never_changes_batch_or_governing_and_unselected_failure_counts(self):
        self.set_cases([case_row("SAFE"), case_row("FAIL", m=5000)])
        before = self.results().copy()
        governing = table(self.app, "Governing case IDs", "Utilization").copy()
        self.assertTrue((before[before["Case ID"] == "FAIL"]["IP resistance"] == "FAIL").all())
        self.assertFalse(any(s.value == "All entered IP resistance cases pass." for s in self.app.success))
        control(self.app, "selectbox", "Case to inspect / review").select("FAIL")
        self.run_app()
        self.assertTrue(before.equals(self.results()))
        self.assertTrue(governing.equals(table(self.app, "Governing case IDs", "Utilization")))

    def test_generated_legacy_set_checks_37_cases_and_copy_keeps_totals_and_earthquake_flags(self):
        # Declared not part of the SFRS at a stated low hazard (IEFaSa(0.2) = 0.20, SC2). G9 (L-3, M-1,
        # UI M-2; register I-22): the E rows keep their earthquake flag through the copy, but the flag no
        # longer opens a seismic gate; the seismic items follow the hazard in every row.
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        before = self.results().copy()
        # 25 rows (R15-R21: the principal loads alone, G11; R25-R28: 1.5L + 0.5S and 1.5S + 0.5L, F16), 12 with
        # W or E: 13 + 2 x 12 = 37 cases x 2 editions (PR #1: 14 rows, 23 cases, 46 result rows).
        self.assertEqual(len(before), 74)
        self.assertFalse(self.banner())
        self.assertFalse(self.hazard_banner())
        control(self.app, "button", "Copy generated cases to direct mode").click()
        self.run_app()
        self.assertEqual(control(self.app, "radio", "Load entry mode").value, "Enter factored cases")
        after = self.results()
        for column in ("Case ID", "Edition", "P (kN)", "Signed M (kN-m)", "Signed V (kN)",
                       "Pd (kN)", "Mr(Pf) (kN-m)", "Vr diagonal (kN)", "Vr sliding (kN)", "Additional checks"):
            self.assertEqual(before[column].tolist(), after[column].tolist())
        self.assertTrue(self.app.session_state["copied_origins"])
        flags = {row["Case ID"]: row["Earthquake case"] for row in self.app.session_state["direct_rows"]}
        self.assertEqual(sorted(case_id for case_id, flag in flags.items() if flag),
                         ["R14[E+]", "R14[E-]", "R21[E+]", "R21[E-]"])
        self.assertFalse(self.banner())
        control(self.app, "selectbox", "Case to inspect / review").select("R14[E+]")
        self.run_app()
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic hazard basis"], "PASS")
            self.assertNotIn("Seismic provisions not evaluated", statuses.index)

    def test_legacy_set_needs_the_occupancy_and_storage_has_its_own_rows(self):
        """Final review (F15): S304-14 4.2.2.2 Note (4) (PDF p38) raises the companion 0.5L to 1.0L for storage
        occupancies. The legacy set asks for the occupancy with no default. Both: R01-R21 (33 cases) and
        R25 / R26, 1.5L + 0.5S. Ordinary: also R27 / R28, 1.5S + 0.5L: 37 cases, 74 result rows. Storage: also R22
        1.25D + 1.0L + 1.4W, R23 0.9D + 1.0L + 1.4W and R24 1.0D + 1.0L + 0.25S + 1.0E, each in two directions, and R29 /
        R30, 1.5L + 1.5S (NBC 2015 Table 4.1.3.2.-A case 3 with 4.1.3.2.(7); F19): 33 + 2 + 6 + 2 = 43 cases, 86 result
        rows. D 150 + 102.980475 kN, L 80 kN: R10 Pf = 1.25 x 252.980475 + 0.5 x 80 = 356.22559 kN, R22 Pf = 316.22559 +
        80 = 396.22559 kN, R29 Pf = 316.22559 + 1.5 x 80 = 436.22559 kN."""
        self.generated_mode(LEGACY_SET)
        occupancy = control(self.app, "selectbox", OCCUPANCY)
        self.assertEqual(occupancy.value, "Not declared")
        self.assertIn("Note (4)", occupancy.help)
        # F19: NBC 2015 4.1.3.2.(7) names equipment areas and service rooms too; S304-14 Note (4) does not, so its
        # case 3 with 0.5L is left to custom rows there.
        self.assertIn("Under NBC 2015 the storage answer also applies to equipment areas and service rooms", occupancy.help)
        self.assertIn("add 1.25D / 0.9D + 0.5L + 1.5S as custom rows", occupancy.help)
        # F24: its cases 4 and 5 with 0.5L are rows of the set. F26: the option, the message and the caption name these
        # areas too, not the help alone.
        self.assertIn("rows R10, R11 and R14 of the set, which are required there", occupancy.help)
        self.assertIn(LEGACY_STORAGE, occupancy.options)
        self.assertTrue(any("under NBC 2015, for an equipment area or service room" in e.value for e in self.app.error))
        frame = self.results()
        self.assertEqual(set(frame["Case ID"]), {"legacy reference"})
        self.assertTrue((frame["IP resistance"] == "INVALID").all())
        self.assertFalse(self.app.success)
        self.assertTrue(any("Declare the occupancy of the area carrying L" in e.value for e in self.app.error))
        self.assertEqual(self.app.session_state["factor_rows"], [])
        # F18: the placeholder case names the set, not "Direct factored case".
        self.assertEqual(self.load_sets(),
                         {"Legacy reference set, occupancy not declared (not NBC 2025) (rows not generated)"})
        # F17: soil has its own factor in each row (S304-14 4.2.2.2 Notes (2) and (5)); only P and T can be summed. F22:
        # 1.5 with 1.4D for saturated soil (4.1.3.2.(9) of NBC 2015 and 2025). F20: every 1.0D + 1.0E row needs its
        # copy without soil that does not resist (4.1.4.1.(6)).
        caption = next(c.value for c in self.app.caption if c.value.startswith("Legacy reference set"))
        self.assertIn("unfactored, with its own factor in each row: 1.4 with 1.4D (1.5 if saturated, NBC 4.1.3.2.(9)), "
                      "1.5 with 1.25D, 0.9 with 0.9D and 1.0 with 1.0D + 1.0E", caption)
        self.assertIn("0 with 0.9D, and a copy without soil of every 1.0D + 1.0E row", caption)
        self.assertNotIn("P, T and soil go in there", caption)
        # F19: the caption names the code of the rows that the two codes do not share, and the NBC 2025 set for a
        # project on NBC 2025 (S304:24 5.2.2, PDF p44). It gives no advice to leave out a row.
        for text in ("NBC 2015: 1.0S with 1.5L (R02/R03) and 1.0L with 1.5S (R06/R07), for storage 1.5L with 1.5S (R29/R30",
                     "S304-14: 0.5S with 1.5L (R25/R26) and 0.5L with 1.5S (R27/R28), for storage 1.0L with 1.5S (R06/R07",
                     "An equipment area or service room counts as storage under NBC 2015 4.1.3.2.(7) and not under Note (4): "
                     "choose storage; R10, R11 and R14 are then required S304-14 rows (cases 4 and 5)",
                     "a project on NBC 2025 uses the NBC 2025 set"):
            self.assertIn(text, caption)
        for text in ("not a fail", "disable", "leave them out"):
            self.assertNotIn(text, caption)
        for label in ("Copy these rows to custom factors", "Copy generated cases to direct mode"):
            self.assertTrue(control(self.app, "button", label).disabled)
        self.contributions({"L": (80.0, 0.0, 0.0)})

        self.set_input("selectbox", OCCUPANCY, LEGACY_ORDINARY)
        self.assertFalse([e.value for e in self.app.error])
        self.assertEqual(len(self.results()), 74)
        self.assertEqual([r["Combination ID"] for r in self.app.session_state["factor_rows"]],
                         [f"R{i:02}" for i in range(1, 22)] + ["R25", "R26", "R27", "R28"])
        self.assertTrue(any("each combination is a row of its own" in c.value for c in self.app.caption))
        tags = {row["Combination ID"]: row["Tags"] for row in table(self.app, "Tags", "Combination ID").to_dict("records")}
        self.assertIn("NBC 2015 Table 4.1.3.2.-A case 2 (companion 1.0S)", tags["R02"])
        self.assertIn("NBC 2015 Table 4.1.3.2.-A case 3 (companion 1.0L)", tags["R06"])
        self.assertAlmostEqual(self.result("R10[W+]", "S304-14")["P (kN)"], 356.22559, places=5)
        self.assertEqual({text.split(" (not")[0] for text in self.load_sets()},
                         {"Legacy reference set, ordinary occupancy"})

        # A change takes effect at once: no result of the other occupancy stays on the page.
        self.set_input("selectbox", OCCUPANCY, LEGACY_STORAGE)
        self.assertEqual(len(self.results()), 86)
        rows = {r["Combination ID"]: {k: v for k, v in r.items() if k in ("D", "L", "S", "W", "E", "H") and v}
                for r in self.app.session_state["factor_rows"]}
        self.assertEqual(list(rows), [f"R{i:02}" for i in range(1, 27)] + ["R29", "R30"])
        self.assertEqual([rows[i] for i in ("R22", "R23", "R24", "R25", "R26", "R29", "R30")],
                         [{"D": 1.25, "L": 1.0, "W": 1.4}, {"D": 0.9, "L": 1.0, "W": 1.4},
                          {"D": 1.0, "L": 1.0, "S": 0.25, "E": 1.0}, {"D": 1.25, "L": 1.5, "S": 0.5},
                          {"D": 0.9, "L": 1.5, "S": 0.5}, {"D": 1.25, "L": 1.5, "S": 1.5},
                          {"D": 0.9, "L": 1.5, "S": 1.5}])
        self.assertAlmostEqual(self.result("R22[W+]", "S304:24")["P (kN)"], 396.22559, places=5)
        self.assertAlmostEqual(self.result("R29", "S304-14")["P (kN)"], 436.22559, places=5)
        self.assertEqual({text.split(" (not")[0] for text in self.load_sets()},
                         {"Legacy reference set, storage occupancy"})

        # The answer survives direct mode, where the question is not shown.
        control(self.app, "radio", "Load entry mode").set_value("Enter factored cases")
        self.run_app()
        self.generated_mode()
        self.assertEqual(control(self.app, "selectbox", OCCUPANCY).value, LEGACY_STORAGE)
        self.assertEqual(len(self.results()), 86)

        # The chosen rows go to the custom table, and the copied cases to direct mode with their load set.
        control(self.app, "button", "Copy these rows to custom factors").click()
        self.run_app()
        self.assertEqual(control(self.app, "selectbox", "ULS load-combination set").value, "Custom factors")
        custom = self.app.session_state["custom_factor_rows"]
        self.assertEqual([(r["Combination ID"], r["D"], r["L"], r["S"], r["W"], r["E"]) for r in custom[21:]],
                         [("R22", 1.25, 1.0, 0.0, 1.4, 0.0), ("R23", 0.9, 1.0, 0.0, 1.4, 0.0),
                          ("R24", 1.0, 1.0, 0.25, 0.0, 1.0), ("R25", 1.25, 1.5, 0.5, 0.0, 0.0),
                          ("R26", 0.9, 1.5, 0.5, 0.0, 0.0), ("R29", 1.25, 1.5, 1.5, 0.0, 0.0),
                          ("R30", 0.9, 1.5, 1.5, 0.0, 0.0)])
        self.assertEqual(len(self.results()), 86)
        self.assertTrue(any("a storage occupancy the companion L is larger" in c.value for c in self.app.caption))
        self.set_input("selectbox", "ULS load-combination set", LEGACY_SET)
        control(self.app, "button", "Copy generated cases to direct mode").click()
        self.run_app()
        self.assertEqual({text.split(" (not")[0] for text in self.load_sets()},
                         {"Legacy reference set, storage occupancy"})
        self.assertTrue(all(text.endswith("(copied to direct mode)") for text in self.load_sets()))

        # Back to undeclared: the rows and results go away again.
        self.generated_mode()
        self.set_input("selectbox", OCCUPANCY, "Not declared")
        self.assertEqual(set(self.results()["Case ID"]), {"legacy reference"})
        self.assertEqual(self.app.session_state["factor_rows"], [])

    def test_the_occupancy_is_not_carried_between_the_nbc_and_the_legacy_set(self):
        """F15: S304-14 Note (4) says "storage occupancies"; 4.1.3.2.(7) of NBC 2025 (and NBC 2015) names storage
        areas, equipment areas and service rooms. The two questions keep their own answers."""
        nbc_storage = "Storage, equipment or service room (companion L + 0.5, 4.1.3.2.(7))"
        self.generated_mode()
        for label, value in ORDINARY_CONDITIONS:
            control(self.app, "selectbox", label).select(nbc_storage if label == OCCUPANCY else value)
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        self.assertEqual(len(self.results()), 66)
        self.set_input("selectbox", "ULS load-combination set", LEGACY_SET)
        self.assertEqual(control(self.app, "selectbox", OCCUPANCY).value, "Not declared")
        self.assertEqual(self.app.session_state["factor_rows"], [])
        self.set_input("selectbox", OCCUPANCY, LEGACY_ORDINARY)
        self.set_input("selectbox", "ULS load-combination set",
                       "NBC 2025 Table 4.1.3.2.-A (declare the load conditions)")
        self.assertEqual(control(self.app, "selectbox", OCCUPANCY).value, nbc_storage)

    def test_storage_occupancy_turns_a_pass_into_a_fail(self):
        """F15 on the page: D 150, L -100 kN (uplift), W 780 kN-m / 20 kN. Every row of an ordinary occupancy
        passes in both editions. A storage occupancy adds R23 = 0.9D + 1.0L + 1.4W: Pf = 227.682 - 100 = 127.682
        kN, Mf = 1092 kN-m > Mr = 1052.5 (S304-14) and 1070.8 kN-m (S304:24), by hand in
        tests/test_nbc_load_sets.py (LegacyStorageOccupancy). A result reviewed for the ordinary set is stale."""
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        self.contributions({"L": (-100.0, 0.0, 0.0), "W": (0.0, 780.0, 20.0)})
        self.assertEqual(set(self.results()["IP resistance"]), {"PASS"})
        self.save_oop_results()
        self.assertEqual(self.result("R01", "S304-14")["Supplement review"], "Reviewed")
        self.set_input("selectbox", OCCUPANCY, LEGACY_STORAGE)
        frame = self.results()
        self.assertEqual(sorted(set(frame[frame["IP resistance"] != "PASS"]["Case ID"])), ["R23[W+]", "R23[W-]"])
        for edition, mr in (("S304-14", 1052.5), ("S304:24", 1070.82)):
            for case_id in ("R23[W+]", "R23[W-]"):
                row = self.result(case_id, edition)
                self.assertEqual(row["IP resistance"], "FAIL")
                self.assertAlmostEqual(row["P (kN)"], 127.682, delta=0.001)
                self.assertAlmostEqual(row["Mr(Pf) (kN-m)"], mr, delta=0.05)
                self.assertAlmostEqual(row["P-M utilization"], 1092.0 / mr, delta=0.0001)
        self.assertEqual(self.result("R01", "S304-14")["Supplement review"], "STALE")
        governing = table(self.app, "Governing case IDs", "Utilization").set_index(["Edition", "Check"])
        self.assertEqual(governing.loc[("S304-14", "P-M"), "Governing case IDs"], "R23[W+], R23[W-]")

    def test_generated_factor_and_contribution_edits_are_applied(self):
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        version = self.app.session_state["generated_version"]
        self.app.session_state[f"contribution_editor_{version}"] = {
            "edited_rows": {4: {"P (kN)": 100.0, "M (kN-m)": -50.0, "V (kN)": -10.0}},
            "added_rows": [], "deleted_rows": []}
        control(self.app, "button", "Apply unfactored actions and combinations").click()
        self.run_app()
        frame = self.results().set_index(["Case ID", "Edition"])
        plus, minus = frame.loc[("R14[E+]", "S304:24")], frame.loc[("R14[E-]", "S304:24")]
        self.assertAlmostEqual(plus["P (kN)"] - minus["P (kN)"], 200)
        self.assertAlmostEqual(plus["Signed M (kN-m)"], -50)
        self.assertAlmostEqual(minus["Signed M (kN-m)"], 50)

    def test_nbc_preset_needs_declared_conditions_then_generates_33_cases(self):
        """WP1 step 3: the NBC 2025 set is the default and has no default conditions.

        Ordinary fixture (Normal, ordinary occupancy, roof L included in L, no deck,
        no parts): 21 formulas of NBC 2025 Table 4.1.3.2.-A, 12 with W or E, so
        9 + 2 x 12 = 33 cases. 1.4D row: P = 1.4 (150 + SW) and Pd = 0.9 (150 + SW).
        """
        import load_combinations as lc
        self.generated_mode()
        self.assertEqual(control(self.app, "selectbox", "ULS load-combination set").value,
                         "NBC 2025 Table 4.1.3.2.-A (declare the load conditions)")
        frame = self.results()
        self.assertTrue((frame["IP resistance"] == "INVALID").all())
        self.assertTrue(any("Declare the NBC 2025 load conditions" in e.value for e in self.app.error))
        self.assertEqual(self.load_sets(), {"NBC 2025 Table 4.1.3.2.-A (rows not generated)"})  # F18
        self.assertEqual(self.app.session_state["factor_rows"], [])
        self.assertTrue(control(self.app, "button", "Copy generated cases to direct mode").disabled)
        for label, value in ORDINARY_CONDITIONS:
            control(self.app, "selectbox", label).select(value)
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        frame = self.results()
        conditions = lc.nbc.LoadConditions("Normal", True, "ordinary", "included_in_L", "none")
        rows = lc.NBC2025_COMBINATIONS(conditions)
        expected = {c.case_id for c in lc.generate_load_cases({"D": lc.Action(150.0)}, rows, conditions=conditions)}
        self.assertEqual(len(rows), 21)
        self.assertEqual(len(expected), 9 + 2 * 12)
        self.assertEqual(len(frame), 2 * 33)
        self.assertEqual(set(frame["Case ID"]), expected)
        self.assertFalse((frame["IP resistance"] == "INVALID").any())
        mirrored = self.app.session_state["factor_rows"]
        self.assertEqual([r["Combination ID"] for r in mirrored], [c.combination_id for c in rows])
        self.assertEqual([[r[k] for k in lc.LOAD_TYPES] for r in mirrored],
                         [[c.factors.get(k, 0.0) for k in lc.LOAD_TYPES] for c in rows])
        dead = 150.0 + self_weight(5000.0)
        n1 = frame.set_index(["Case ID", "Edition"]).loc[("N1", "S304-14")]
        self.assertAlmostEqual(n1["P (kN)"], 1.4 * dead, places=6)
        self.assertAlmostEqual(n1["Pd (kN)"], 0.9 * dead, places=6)
        self.assertFalse(control(self.app, "button", "Copy generated cases to direct mode").disabled)

    def test_nbc_rows_need_ulss_specified_snow_and_wind(self):
        """G11 (L-4): Table 4.1.3.2.-A applies 1.0S / 1.0W to NBC 2025 ULS-specified loads; another declared
        basis is refused with a message, and no row is generated."""
        self.generated_mode()
        for label, value in ORDINARY_CONDITIONS:
            control(self.app, "selectbox", label).select(
                "Another basis (e.g. 1-in-50 specified S and W of NBC 2015 / 2020)"
                if label == "Basis of the entered S and W" else value)
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        self.assertTrue(any("ULS-specified" in e.value for e in self.app.error))
        self.assertEqual(self.app.session_state["factor_rows"], [])
        self.assertTrue((self.results()["IP resistance"] == "INVALID").all())

    def test_sidebar_dead_load_starts_blank_and_the_pd_source_is_shown(self):
        """G11 (loads M-2): no default D_cnt. A fresh app leaves the default row's Pd not supplied (sliding
        INCOMPLETE, Pd source 'Not supplied'); with N_lat 0 and the sidebar D_cnt 150 kN, Pd = 0.9 (150 +
        102.98) = 227.68 kN from the sidebar; a row D_cnt of 200 kN gives 0.9 x 200 = 180 kN from the row."""
        fresh = AppTest.from_file(APP).run(timeout=40)
        self.assertIsNone(control(fresh, "number_input", DCNT_SIDEBAR).value)
        fresh.session_state["direct_rows"] = [case_row("CASE-1", p=300.0, m=1000.0, v=200.0)]
        fresh.session_state["direct_version"] += 1
        fresh.run(timeout=40)
        row = table(fresh, "IP resistance", "Additional checks").set_index(["Case ID", "Edition"]).loc[
            ("CASE-1", "S304-14")]
        self.assertEqual(row["Pd source"], "Not supplied (D_cnt blank)")
        self.assertEqual(row["IP resistance"], "INCOMPLETE")
        self.assertTrue(row["Pd (kN)"] is None or math.isnan(row["Pd (kN)"]))
        self.set_cases([case_row("CASE-1", p=300.0, m=1000.0, v=200.0),
                        {**case_row("OWN", p=300.0, m=1000.0, v=200.0), "Counteracting dead load D_cnt (kN)": 200.0}])
        self.assertEqual(self.result("CASE-1", "S304-14")["Pd source"], "Sidebar D_cnt")
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Pd (kN)"], 0.9 * (150.0 + self_weight(5000.0)),
                               places=6)
        self.assertEqual(self.result("OWN", "S304:24")["Pd source"], "Row D_cnt")
        self.assertAlmostEqual(self.result("OWN", "S304:24")["Pd (kN)"], 180.0, places=9)

    def test_copied_row_loses_its_generated_origin_once_edited(self):
        """G11 (loads M-3): a copied case keeps 'copied from generated actions' and its load set only while
        its row is unchanged; an edited row, or a new row typed under a copied ID, is a direct case."""
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        control(self.app, "button", "Copy generated cases to direct mode").click()
        self.run_app()

        def provenance():
            frame = table(self.app, "Load set", "Source", "Input fingerprint")
            return frame.set_index(["Case ID", "Edition"])

        before = provenance()
        self.assertEqual(before.loc[("R20[W+]", "S304-14"), "Source"],
                         "Direct factored case copied from generated actions")
        self.assertIn("(copied to direct mode)", before.loc[("R20[W+]", "S304-14"), "Load set"])
        rows = [dict(r) for r in self.app.session_state["direct_rows"]]
        edited = next(r for r in rows if r["Case ID"] == "R20[W+]")
        edited["P (kN)"] = edited["P (kN)"] + 10.0
        renamed = next(r for r in rows if r["Case ID"] == "R21[E+]")
        renamed["Name"] = "renamed only"
        self.set_cases(rows)
        after = provenance()
        self.assertNotEqual(after.loc[("R20[W+]", "S304-14"), "Source"],
                            "Direct factored case copied from generated actions")
        self.assertEqual(after.loc[("R20[W+]", "S304-14"), "Load set"], "Direct factored case (project load basis)")
        self.assertEqual(after.loc[("R21[E+]", "S304-14"), "Source"],
                         "Direct factored case copied from generated actions")
        self.assertEqual(after.loc[("R13[W+]", "S304-14"), "Source"],
                         "Direct factored case copied from generated actions")
        self.set_cases([case_row("R14[E+]", p=500.0, m=10.0, v=10.0)])
        self.assertNotEqual(provenance().loc[("R14[E+]", "S304-14"), "Source"],
                            "Direct factored case copied from generated actions")
        self.assertFalse(self.app.session_state["direct_rows"][0].get("Earthquake case"))

    def test_soil_saturation_starts_undeclared_and_gates_nbc_rows(self):
        self.generated_mode()
        for label, value in ORDINARY_CONDITIONS:
            control(self.app, "selectbox", label).select("Soil D_soil" if label == "Dead-load parts" else value)
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        selector = control(self.app, "selectbox", "Soil saturation, D_soil only")
        self.assertEqual(selector.value, "Not declared")
        self.assertTrue(any("whether D_soil is saturated" in e.value for e in self.app.error))
        self.assertEqual(self.app.session_state["factor_rows"], [])
        selector.select("Saturated")
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        rows = self.app.session_state["factor_rows"]
        self.assertEqual(next(r for r in rows if r["Combination ID"] == "N1")["D_soil"], 1.5)
        self.assertIn("N50_DS0", [r["Combination ID"] for r in rows])
        control(self.app, "selectbox", "Soil saturation, D_soil only").select("Not saturated")
        control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()
        self.assertEqual(next(r for r in self.app.session_state["factor_rows"]
                              if r["Combination ID"] == "N1")["D_soil"], 1.4)

    def test_unused_nonzero_contribution_is_an_error_naming_the_type(self):
        """F-006: the legacy rows have no H factor, so an entered H makes every case invalid."""
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        version = self.app.session_state["generated_version"]
        self.app.session_state[f"contribution_editor_{version}"] = {
            "edited_rows": {5: {"P (kN)": 10.0}}, "added_rows": [], "deleted_rows": []}
        control(self.app, "button", "Apply unfactored actions and combinations").click()
        self.run_app()
        frame = self.results()
        self.assertTrue((frame["IP resistance"] == "INVALID").all())
        self.assertTrue(all("The H contribution is non-zero" in issue for issue in frame["Issues"]))
        # F18: rows in input error keep the text of their set and occupancy.
        for occupancy, name in ((LEGACY_ORDINARY, "ordinary"), (LEGACY_STORAGE, "storage")):
            self.set_input("selectbox", OCCUPANCY, occupancy)
            self.assertEqual(set(self.results()["IP resistance"]), {"INVALID"})
            self.assertEqual({text.split(" (not")[0] for text in self.load_sets()},
                             {f"Legacy reference set, {name} occupancy"})
        control(self.app, "button", "Copy these rows to custom factors").click()
        self.run_app()
        self.assertEqual(self.load_sets(), {"custom factors"})

    def test_actual_direct_editor_submission_retains_new_row_and_stable_id(self):
        version = self.app.session_state["direct_version"]
        self.app.session_state[f"direct_editor_{version}"] = {
            "edited_rows": {0: {"M (kN-m)": -40.0}},
            "added_rows": [case_row("ADDED", p=-100, m=-50, v=-10)], "deleted_rows": []}
        control(self.app, "button", "Apply factored cases").click()
        self.run_app()
        frame = self.results()
        self.assertEqual(len(frame), 4)
        self.assertEqual(set(frame["Case ID"]), {"CASE-1", "ADDED"})
        self.assertTrue((frame[frame["Case ID"] == "CASE-1"]["Signed M (kN-m)"] == -40).all())

    def test_uplift_and_large_unselected_demands_are_in_chart_domain(self):
        self.set_cases([case_row("FIRST"), case_row("UPLIFT", p=-1000, m=-7000)])
        chart = json.loads(self.app.get("vega_lite_chart")[0].proto.spec)
        enc = chart["layer"][0]["encoding"]
        self.assertLess(enc["y"]["scale"]["domain"][0], -1000)
        self.assertGreater(enc["x"]["scale"]["domain"][1], 7000)

    def test_unreinforced_uplift_row_fails_and_governs(self):
        """Final review (F1): net axial tension on an unreinforced wall is a valid input that fails, its axial
        tensile strength being zero (S304-14 5.2.3 PDF p47 / S304:24 6.2.3 PDF p54). Before: INVALID with no
        checks and no rank in the governing table."""
        # Pd = 0.9 x 20 + min(0, -23) = -5 kN; Pf = -5 kN; Tr,max = phi_s As fy = 0 (no bars); sliding C =
        # max(0, min(Pd, Pf)) = 0, so Vr,slide = 0 < 5 kN too.
        uplift, down = case_row("UP", p=-5.0, m=20.0, v=5.0, lateral=-23.0), case_row("DN", p=25.0, m=20.0, v=5.0)
        for row in (uplift, down):
            row["Counteracting dead load D_cnt (kN)"] = 20.0
        self.set_cases([uplift, down])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        for edition in ("S304-14", "S304:24"):
            with self.subTest(edition=edition):
                row = self.result("UP", edition)
                self.assertEqual(row["IP resistance"], "FAIL")
                self.assertEqual(row["Tr,max (kN)"], 0.0)
                self.assertEqual(row["Axial tension utilization"], math.inf)
                self.assertEqual(row["Vr sliding (kN)"], 0.0)
                self.assertEqual(row["Issues"], "")
                self.assertEqual(self.result("DN", edition)["IP resistance"], "PASS")
        self.assertTrue(any("2 FAIL, 2 PASS" in text for text in notices(self.app)))
        governing = table(self.app, "Governing case IDs", "Utilization").set_index(["Edition", "Check"])
        for edition in ("S304-14", "S304:24"):
            self.assertEqual(governing.loc[(edition, "Axial tension"), "Governing case IDs"], "UP")

    def test_partial_grout_curve_methods_are_explicit_and_all_types_render(self):
        for wall_type in ("Unreinforced masonry", "Partially grouted reinforced masonry", "Fully grouted reinforced masonry"):
            control(self.app, "selectbox", "Wall type").select(wall_type)
            self.run_app()
            self.assertEqual(len(self.results()), 2)
            spec = json.loads(self.app.get("vega_lite_chart")[0].proto.spec)
            self.assertEqual(spec["layer"][0]["encoding"]["strokeDash"]["scale"]["domain"], ["Discrete", "Smeared"])

    def test_oop_values_remain_case_and_edition_specific_then_become_stale(self):
        for edition, value in (("S304-14", .1), ("S304:24", .3)):
            control(self.app, "checkbox", f"{edition} linked OOP result supplied").set_value(True)
            control(self.app, "number_input", f"{edition} OOP utilization").set_value(value)
            control(self.app, "checkbox", f"{edition} OOP stability passes").set_value(True)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        supplements = self.app.session_state["direct_supplements"]
        self.assertEqual(supplements["CASE-1"].oop["S304-14"].utilization, .1)
        self.assertEqual(supplements["CASE-1"].oop["S304:24"].utilization, .3)
        self.assertTrue((self.results()["Supplement review"] == "Reviewed").all())
        control(self.app, "number_input", "Length lw (mm)").set_value(5100)
        self.run_app()
        self.assertTrue((self.results()["Supplement review"] == "STALE").all())
        self.assertTrue(any("stale" in warning.value for warning in self.app.warning))
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        # G12 (BXV-1): a stale link leaves 10.8 / 11.8 not evaluated: an INCOMPLETE code limit (was a BLOCKED diagnostic).
        self.assertEqual(checks.loc["Concurrent minor-axis/OOP check supplied", "Status"], "INCOMPLETE")
        self.assertTrue((self.results()["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] == "INCOMPLETE").all())

    def test_reordering_and_mode_switching_retain_case_inputs(self):
        self.set_cases([case_row("A"), case_row("B")])
        control(self.app, "checkbox", "Use a sourced case Pd instead of the case composition").set_value(True)
        control(self.app, "number_input", "Signed case Pd (kN)").set_value(99)
        control(self.app, "text_input", "Source of the case Pd").set_value("External analysis")
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        self.set_cases([case_row("B"), case_row("A")])
        frame = self.results()
        self.assertTrue((frame[frame["Case ID"] == "A"]["Pd (kN)"] == 99).all())
        self.assertTrue((frame[frame["Case ID"] == "B"]["Pd (kN)"] != 99).all())
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        control(self.app, "radio", "Load entry mode").set_value("Enter factored cases")
        self.run_app()
        self.assertEqual(set(self.results()["Case ID"]), {"A", "B"})
        # The chosen ULS set and its occupancy survive direct mode, where their selectboxes are not rendered.
        self.generated_mode()
        self.assertEqual(control(self.app, "selectbox", "ULS load-combination set").value, LEGACY_SET)
        self.assertEqual(control(self.app, "selectbox", OCCUPANCY).value, LEGACY_ORDINARY)

    def test_invalid_case_does_not_hide_valid_results_or_exports(self):
        bad = case_row("BAD")
        bad["M (kN-m)"] = None
        self.set_cases([case_row("GOOD"), bad])
        frame = self.results()
        self.assertTrue((frame[frame["Case ID"] == "BAD"]["IP resistance"] == "INVALID").all())
        self.assertTrue((frame[frame["Case ID"] == "GOOD"]["IP resistance"] == "PASS").all())
        self.assertEqual(len(self.app.get("download_button")), 5)

    def test_empty_batch_has_no_pass_and_disabled_exports(self):
        self.set_cases([])
        self.assertFalse(self.app.success)
        self.assertTrue(any("No enabled cases" in i.value for i in self.app.info))
        self.assertTrue(all(button.disabled for button in self.app.get("download_button")))
        self.assertIn("Case ID", self.app.dataframe[0].value.columns)
        version = self.app.session_state["direct_version"]
        self.app.session_state[f"direct_editor_{version}"] = {
            "edited_rows": {}, "added_rows": [case_row("RECOVERED")], "deleted_rows": []}
        control(self.app, "button", "Apply factored cases").click()
        self.run_app()
        self.assertEqual(set(self.results()["Case ID"]), {"RECOVERED"})

    def test_switching_horizontal_steel_to_none_clears_engine_credit(self):
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(200)
        self.run_app()
        control(self.app, "selectbox", "Horizontal reinforcement type").select("None")
        self.run_app()
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertEqual(float(trace.loc["Vs", "value"]), 0)

    def test_axial_overload_with_oop_input_does_not_crash(self):
        self.set_cases([case_row("OVER", p=10000)])
        control(self.app, "checkbox", "S304-14 linked OOP result supplied").set_value(True)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        self.assertTrue((self.results()["IP resistance"] == "FAIL").all())
        self.assertTrue(self.results()["P-M utilization"].isna().all())

    # 7.4 keyed inputs (F-028, F-029; AT-LC-57/58 equivalents)

    def test_developed_count_defaults_to_all_bars_and_survives_bar_count_edits(self):
        """AT-LC-58: developed = 2 survives bars 5 -> 6 and 6 -> 4.

        Direct case P 300, M 600, V 250 kN, N_lat 0: Pd = 0.9 (150 + SW) =
        227.68 kN; 2 developed 15M: S304-14 Vr,slide = 0.6 (227.68 + 0.85 x 2 x
        200 x 400 / 1000) = 218.21 kN (utilization 250 / 218.21 = 1.146, FAIL);
        S304:24 Vr,slide = 363.68 kN.
        """
        label = "Developed vertical bars at sliding plane"
        self.set_cases([case_row("C", p=300.0, m=600.0, v=250.0)])
        self.assertIsNone(control(self.app, "number_input", label).value)  # blank = all bars
        self.set_input("number_input", label, 2)
        self.set_input("number_input", "Number of bars", 6)
        self.assertEqual(control(self.app, "number_input", label).value, 2)
        pd = 0.9 * (150.0 + self_weight(5000.0))
        s14, s24 = self.result("C", "S304-14"), self.result("C", "S304:24")
        self.assertAlmostEqual(s14["Pd (kN)"], pd, places=6)
        self.assertAlmostEqual(s14["Vr sliding (kN)"], slide_14(pd, 2), places=6)
        self.assertAlmostEqual(s14["Vr sliding (kN)"], 218.21, places=2)
        self.assertAlmostEqual(s14["Sliding utilization"], 250.0 / slide_14(pd, 2), places=6)
        self.assertAlmostEqual(s14["Sliding utilization"], 1.146, places=3)
        self.assertEqual(s14["IP resistance"], "FAIL")
        self.assertAlmostEqual(s24["Vr sliding (kN)"], slide_24(pd, 2), places=6)
        self.assertAlmostEqual(s24["Vr sliding (kN)"], 363.68, places=2)
        self.set_input("number_input", "Number of bars", 4)
        self.assertEqual(control(self.app, "number_input", label).value, 2)
        self.assertFalse([text for text in notices(self.app) if "Developed vertical bars" in text])

    def test_developed_count_is_reduced_once_and_never_raised(self):
        label = "Developed vertical bars at sliding plane"
        self.set_input("number_input", label, 5)
        self.set_input("number_input", "Number of bars", 4)
        self.assertEqual(control(self.app, "number_input", label).value, 4)
        self.assertEqual(len([i.value for i in self.app.info if "Developed vertical bars" in i.value]), 1)
        self.set_input("number_input", "Number of bars", 6)
        self.assertEqual(control(self.app, "number_input", label).value, 4)
        self.assertFalse([i.value for i in self.app.info if "Developed vertical bars" in i.value])

    def test_blank_developed_count_credits_all_ten_bars(self):
        """AT-LC-58: 10 bars, count blank = all bars: Vr,slide = 0.6 (227.68 + 680) = 544.61 kN and 907.68 kN."""
        self.set_cases([case_row("C", p=300.0, m=600.0, v=250.0)])
        self.set_input("number_input", "Number of bars", 10)
        self.assertIsNone(control(self.app, "number_input", "Developed vertical bars at sliding plane").value)
        pd = 0.9 * (150.0 + self_weight(5000.0))
        self.assertAlmostEqual(self.result("C", "S304-14")["Vr sliding (kN)"], slide_14(pd, 10), places=6)
        self.assertAlmostEqual(self.result("C", "S304-14")["Vr sliding (kN)"], 544.61, places=2)
        self.assertAlmostEqual(self.result("C", "S304:24")["Vr sliding (kN)"], slide_24(pd, 10), places=6)
        self.assertAlmostEqual(self.result("C", "S304:24")["Vr sliding (kN)"], 907.68, places=2)

    def test_height_above_section_survives_hw_edits_and_is_clamped_once(self):
        """AT-LC-57: height 0 survives hw 5000 -> 6000.

        Top section: self-weight 0, Pd = 0.9 x 150 = 135.0 kN (N_lat 0); all 5
        bars developed: Vr,slide = 0.6 (135.0 + 340.0) = 285.0 kN (S304-14) and
        475.0 kN (S304:24); legacy R01 1.4D: P = 1.4 x 150 = 210.0 kN. Then 5500
        mm with hw 6000 -> 5000 is clamped to 5000 mm with one notice naming the height.
        """
        label = "Wall height above checked section (mm)"
        self.set_cases([case_row("C", p=200.0, m=1000.0, v=200.0)])
        self.set_input("number_input", label, 0.0)
        self.set_input("number_input", "Height hw (mm)", 6000.0)
        self.assertEqual(control(self.app, "number_input", label).value, 0.0)
        s14, s24 = self.result("C", "S304-14"), self.result("C", "S304:24")
        self.assertAlmostEqual(s14["Pd (kN)"], 0.9 * 150.0, places=9)
        self.assertAlmostEqual(s14["Vr sliding (kN)"], slide_14(135.0, 5), places=9)
        self.assertAlmostEqual(s14["Vr sliding (kN)"], 285.0, places=9)
        self.assertAlmostEqual(s24["Vr sliding (kN)"], slide_24(135.0, 5), places=9)
        self.assertAlmostEqual(s24["Vr sliding (kN)"], 475.0, places=9)
        self.generated_mode(LEGACY_SET, LEGACY_ORDINARY)
        self.assertAlmostEqual(self.result("R01", "S304-14")["P (kN)"], 1.4 * 150.0, places=9)
        control(self.app, "radio", "Load entry mode").set_value("Enter factored cases")
        self.run_app()
        self.set_input("number_input", label, 5500.0)
        self.set_input("number_input", "Height hw (mm)", 5000.0)
        self.assertEqual(control(self.app, "number_input", label).value, 5000.0)
        self.assertEqual(len([text for text in notices(self.app) if "height" in text.lower()]), 1)

    def test_untouched_base_section_follows_hw(self):
        """The base section stays the base section: Pd = 0.9 (150 + SW(6000 mm)) = 246.22 kN."""
        self.set_cases([case_row("C")])
        self.set_input("number_input", "Height hw (mm)", 6000.0)
        self.assertEqual(control(self.app, "number_input", "Wall height above checked section (mm)").value, 6000.0)
        self.assertAlmostEqual(self.result("C", "S304-14")["Pd (kN)"], 0.9 * (150.0 + self_weight(6000.0)), places=6)
        self.assertFalse([text for text in notices(self.app) if "height" in text.lower()])

    def test_face_shell_and_clear_cell_inputs_are_keyed(self):
        bedded = "Mortar-bedded face-shell thickness tf (mm) - reference value, confirm"
        minimum = "S304:24 minimum face-shell thickness (mm), Clause 3.1"
        cell = "Least clear reinforced-cell dimension (mm) - reference value, confirm"
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Wall type", "Partially grouted reinforced masonry")
        # An untouched reference value follows the unit thickness (36.2 -> 38.6 mm) ...
        self.set_input("selectbox", "Actual thickness t (mm)", 240.0)
        self.assertEqual(control(self.app, "number_input", bedded).value, 38.6)
        self.set_input("selectbox", "Actual thickness t (mm)", 190.0)
        self.assertEqual(control(self.app, "number_input", bedded).value, 36.2)
        # ... an entered value is kept.
        self.set_input("number_input", bedded, 30.0)
        self.set_input("number_input", cell, 90.0)
        self.set_input("selectbox", "Actual thickness t (mm)", 240.0)
        self.assertEqual(control(self.app, "number_input", bedded).value, 30.0)
        self.assertEqual(control(self.app, "number_input", cell).value, 90.0)
        self.set_input("selectbox", "Actual thickness t (mm)", 190.0)
        self.set_input("number_input", minimum, 28.0)
        self.set_input("number_input", bedded, 25.0)
        self.assertEqual(control(self.app, "number_input", minimum).value, 25.0)
        self.assertEqual(len([i.value for i in self.app.info if "minimum face-shell" in i.value]), 1)
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertEqual(float(trace.loc["tf (Ae)", "value"]), 25.0)
        self.assertEqual(float(trace.loc["least clear cell", "value"]), 90.0)
        # t - 2 tf = 190 - 2 x 60 = 70 mm < 90 mm: the clear cell is clamped once.
        self.set_input("number_input", bedded, 60.0)
        self.assertEqual(control(self.app, "number_input", cell).value, 70.0)
        self.assertEqual(len([i.value for i in self.app.info if "Least clear cell" in i.value]), 1)

    # F-126 and the WP3 seismic declaration

    def test_success_only_without_a_blocked_code_limit(self):
        """F-126 / UI-7 / G9: every IP resistance passes, but the undeclared hazard, SFRS and role items block
        the success message; once declared, the missing OOP link (G12: a code limit), then the open review
        items still hold it back until they are cleared, and a failed linked OOP stability result brings the
        warning back.

        G10 (UI M-4): P 300 kN, so Pf >= Pd = 0.9 (150 + 102.98) = 227.68 kN (P 200 kN now leaves 'Case Pd
        above Pf' INCOMPLETE); M 50 / V 20 kN still pass every resistance check."""
        self.set_cases([case_row("SAFE", p=300.0)])
        self.assertTrue((self.results()["IP resistance"] == "PASS").all())
        self.assertFalse(self.app.success)
        warning = next(w.value for w in self.app.warning if "Blocked code limits" in w.value)
        self.assertIn("All entered IP resistance cases pass, but", warning)
        self.assertIn("Seismic hazard basis (S304-14 4.5.1; 16.2.1; 16.4.5.1: INCOMPLETE", warning)
        self.assertIn("Seismic hazard basis (S304:24 5.5.1; 17.2.1; 17.4.5.1: INCOMPLETE", warning)
        self.assertIn("Seismic provisions not evaluated (S304-14 16: INCOMPLETE", warning)
        self.assertIn("Seismic provisions not evaluated (S304:24 17: INCOMPLETE", warning)
        self.assertIn("Infill shear wall role", warning)
        self.assertTrue(self.banner())
        self.assertTrue(self.hazard_banner())
        # M-1 (loads, UI): "Not part of the SFRS" without the hazard no longer reads green.
        self.declare_seismic("Not part of the SFRS")
        self.assertFalse(self.app.success)
        self.assertFalse(self.banner())
        self.assertTrue(self.hazard_banner())
        self.assertIn("Seismic hazard basis", next(w.value for w in self.app.warning if "Blocked code limits" in w.value))
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.assertFalse(self.hazard_banner())
        # G12 (BXV-1): with no linked OOP result 10.8 / 11.8 is not evaluated: a blocked code limit (INCOMPLETE).
        warning = next(w.value for w in self.app.warning if "Blocked code limits" in w.value)
        self.assertNotIn("Seismic hazard basis", warning)
        self.assertIn("Concurrent minor-axis/OOP check supplied (S304-14 10.8: INCOMPLETE, 1 case(s))", warning)
        self.assertIn("Concurrent minor-axis/OOP check supplied (S304:24 11.8: INCOMPLETE, 1 case(s))", warning)
        self.assertFalse(self.app.success)
        self.save_oop_results()
        self.assertFalse([w.value for w in self.app.warning if "Blocked code limits" in w.value])
        warning = next(w.value for w in self.app.warning if "item(s) outstanding" in w.value)
        self.assertIn("IP resistance cases pass; ", warning)
        for title in ("A371 reinforcement clearance and placement", "Toothed joints in shear wall",
                      "Wall-to-foundation connection"):
            self.assertIn(title, warning)
        self.assertNotIn("OOP", warning)
        self.assertFalse(self.app.success)
        self.clear_wall_items()   # the wall changed: the saved OOP link is stale, 10.8 / 11.8 INCOMPLETE again
        warning = next(w.value for w in self.app.warning if "Blocked code limits" in w.value)
        self.assertIn("Concurrent minor-axis/OOP check supplied (S304-14 10.8: INCOMPLETE, 1 case(s))", warning)
        self.assertNotIn("Outstanding review", warning)
        self.save_oop_results()
        self.assertEqual([s.value for s in self.app.success], ["All entered IP resistance cases pass."])
        self.assertTrue((self.results()["Additional checks"] == "CHECKS CLEAR (limited scope)").all())
        self.assertTrue((self.results()["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] == "PASS").all())
        # UI-7 / G12 (BXV-1): a supplied OOP stability result that fails is a failed code limit: no green message.
        for edition in ("S304-14", "S304:24"):
            control(self.app, "checkbox", f"{edition} OOP stability passes").set_value(False)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        self.assertFalse(self.app.success)
        warning = next(w.value for w in self.app.warning if "Blocked code limits" in w.value)
        self.assertIn("Weak-axis slenderness and stability (S304-14 10.8: BLOCKED, 1 case(s))", warning)
        self.assertTrue((self.results()["OOP interaction (7.8 / 10.8; 8.8 / 11.8) status"] == "BLOCKED").all())

    def test_sfrs_wall_never_reads_checks_clear(self):
        """G9 (ER-8): an SFRS wall of conventional construction is checked (16.5.2 / 17.5.2 spacing) and asks
        for the other SFRS rules to be confirmed; any other SFRS wall stays UNSUPPORTED.

        Default wall, 5-15M at s = (5000 - 200) / 4 = 1200 mm, t = 190: less than min(12 x 200, 2400) = 2400 mm
        (S304-14 16.5.2(a), PDF p118; S304:24 17.5.2 a), PDF p136), IEFaSa(0.2) = 0.20 / SC2.
        G10 (UI M-4): P 300 kN >= Pd = 227.68 kN (see test_success_only_without_a_blocked_code_limit)."""
        self.set_cases([case_row("SAFE", p=300.0)])
        self.clear_wall_items()
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.save_oop_results()
        self.assertEqual([s.value for s in self.app.success], ["All entered IP resistance cases pass."])
        conventional = "Part of the SFRS (seismic force-resisting system)"
        self.declare_seismic(conventional, "Conventional construction", hazard=0.20, category="SC2")
        self.save_oop_results()  # review again: the wall changed
        frame = self.results()
        self.assertTrue((frame["Supplement review"] == "Reviewed").all())
        self.assertTrue((frame["IP resistance"] == "PASS").all())
        self.assertTrue((frame["Additional checks"] == "OUTSTANDING").all())
        self.assertFalse(self.app.success)
        self.assertFalse(self.banner())
        titles = ("Clause 16 SFRS requirements", "Clause 17 SFRS requirements")
        for title, statuses, results in zip(titles, self.statuses(), self.check_results()):
            self.assertEqual(statuses["Seismic vertical reinforcement spacing"], "PASS")
            self.assertIn("= 2400 mm", results["Seismic vertical reinforcement spacing"])
            self.assertEqual(set(statuses[~statuses.isin(["PASS", "INFO"])].index), {title})
        self.declare_seismic(conventional, "Conventional construction", hazard=0.20, category="SC2",
                             ticks=("Clause 16 / 17 SFRS requirements checked separately (conventional construction)",))
        self.save_oop_results()
        self.assertEqual([s.value for s in self.app.success], ["All entered IP resistance cases pass."])
        self.declare_seismic(conventional, "Ductile", hazard=0.20, category="SC2")
        self.save_oop_results()
        self.assertFalse(self.app.success)
        banner = self.banner()
        self.assertEqual(len(banner), 1)
        self.assertIn("Clause 16", banner[0])
        self.assertIn("Clause 17", banner[0])
        self.assertIn("declared part of the SFRS (ductile)", banner[0])
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic provisions not evaluated"], "UNSUPPORTED")
            self.assertEqual(set(statuses[~statuses.isin(["PASS", "INFO"])].index), {"Seismic provisions not evaluated"})

    def test_hazard_inputs_reach_the_seismic_minimum(self):
        """G9 (A1, ER-1, M-1): a loadbearing shear wall declared outside the SFRS gets the minimum seismic
        reinforcement from the hazard. Default wall: rho_v = 5 x 200 / (190 x 5000) = 0.105 % >= 0.067 %; no
        horizontal steel: rho_h = 0 < 0.067 % and the sum 0.105 % < 0.2 % (S304-14 16.4.5.1, PDF p117;
        S304:24 17.4.5.1, PDF p135). 15M bond beams at 1000 mm, hooked and continuous: rho_h = 200 / (190 x
        1000) = 0.105 %, sum 0.211 % >= 0.2 %; s_h = 1000 <= 1200 mm (16.4.5.4 / 17.4.5.4)."""
        self.set_cases([case_row("C")])
        self.declare_seismic("Not part of the SFRS", hazard=0.40, category="SC3")
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Seismic minimum vertical reinforcement"], "PASS")
            self.assertIn("= 0.105%", results["Seismic minimum vertical reinforcement"])
            self.assertEqual(statuses["Seismic minimum horizontal reinforcement"], "BLOCKED")
            self.assertEqual(statuses["Seismic minimum total reinforcement"], "BLOCKED")
        self.assertTrue(any("Seismic minimum total reinforcement" in w.value and "Blocked code limits" in w.value
                            for w in self.app.warning))
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("number_input", "Area Av at each level (mm2)", 200.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 1000.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        self.set_input("selectbox", "Bond-beam bar end anchorage", "Standard hook (90 degrees or more) around the end vertical bar")
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Seismic minimum horizontal reinforcement"], "PASS")
            self.assertIn("= 0.211%", results["Seismic minimum total reinforcement"])
            self.assertEqual(statuses["Seismic horizontal reinforcement spacing and continuity"], "PASS")
        # S304-14 only: the 15M equivalent at the panel top and bottom is confirmed (16.4.5.1, ER-1).
        s304_14, s304_24 = self.statuses()
        self.assertEqual(s304_14["Seismic reinforcement at the panel top and bottom"], "BLOCKED")
        self.assertNotIn("Seismic reinforcement at the panel top and bottom", s304_24.index)
        self.declare_seismic("Not part of the SFRS", hazard=0.40, category="SC3", ticks=(
            "S304-14: 15M equivalent at the top and bottom of each panel and around openings over 1000 mm",))
        self.assertEqual(self.statuses()[0]["Seismic reinforcement at the panel top and bottom"], "PASS")

    def test_conventional_sfrs_type_reaches_the_seismic_spacing_limit(self):
        """Audit d3dcc02, mapped to the SFRS type (G9). S304-14 16.4.5.3 (PDF p117) / S304:24 17.4.5.3 (PDF
        p136): s <= min(6(t + 10), 1200) = 1200 mm. 16.5.2(a) (p118) / 17.5.2 a) (p136), Rd = 1.5: less than
        min(12(t + 10), 2400) = 2400 mm. 4 bars, end bars 100 mm from the ends: s = (5000 - 200) / 3 = 1600 mm."""
        self.set_cases([case_row("C")])
        self.set_input("number_input", "Number of bars", 4)
        self.declare_seismic("Not part of the SFRS", hazard=0.40, category="SC3")
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Seismic vertical reinforcement spacing"], "BLOCKED")
            self.assertIn("= 1200 mm", results["Seismic vertical reinforcement spacing"])
        self.declare_seismic("Part of the SFRS (seismic force-resisting system)", "Conventional construction",
                             hazard=0.40, category="SC3")
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Seismic vertical reinforcement spacing"], "PASS")
            self.assertIn("= 2400 mm", results["Seismic vertical reinforcement spacing"])

    def test_cut_off_bars_in_a_seismic_wall_need_the_continuing_bar_confirmation(self):
        """R2 (audit 027ce19). S304-14 16.4.5.3 (PDF p117) / S304:24 17.4.5.3 (PDF p136): only the vertical
        seismic reinforcement must be continuous; other bars may be cut off under 12.4.8 / 13.4.8. Which bars
        continue is not modelled, so the item is BLOCKED until the designer ticks the confirmation."""
        self.set_cases([case_row("C")])
        self.declare_seismic("Not part of the SFRS", hazard=0.40, category="SC3")
        self.set_input("checkbox", "Vertical bars continuous over wall height", False)
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic vertical reinforcement continuity"], "BLOCKED")
        self.set_input("checkbox", "Bars that continue over the full height meet the seismic minimum ratios and spacing", True)
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic vertical reinforcement continuity"], "PASS")

    def test_unreinforced_wall_seismic_limit_and_ticks(self):
        """G9 (A1, ER-1): S304-14 4.5.1 (PDF p39) / S304:24 5.5.1 (PDF p45): no unreinforced masonry at
        IEFaSa(0.2) >= 0.35 / in SC3 or SC4, a numeric item; 4.5.3 / 5.5.3: not combined with reinforced
        shear walls (tick); NBC Table 4.1.8.9 height and importance limits (tick)."""
        self.set_cases([case_row("C", m=10.0, v=5.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.declare_seismic("Not part of the SFRS", hazard=0.40, category="SC3")
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic limitation on unreinforced masonry"], "BLOCKED")
            self.assertEqual(statuses["Unreinforced shear wall not combined with reinforced shear walls"], "BLOCKED")
            self.assertEqual(statuses["URM seismic permission"], "BLOCKED")
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2", ticks=(
            "Unreinforced wall does not share load with reinforced shear walls",
            "Unreinforced shear walls permitted by the NBC height and importance limits (unreinforced walls only)"))
        for statuses in self.statuses():
            self.assertEqual(statuses["Seismic limitation on unreinforced masonry"], "PASS")
            self.assertEqual(statuses["Unreinforced shear wall not combined with reinforced shear walls"], "PASS")
            self.assertEqual(statuses["URM seismic permission"], "PASS")
        # G9 review: declared part of the SFRS, type Unreinforced (NBC Table 4.1.8.9, Rd = 1.0). Clause 16 / 17
        # asks of it only 16.1.2 / 17.1.2 and 16.2 / 17.2 (16.3-16.11 / 17.3-17.11 are for reinforced masonry),
        # all checked: no banner and no UNSUPPORTED item (17d7691: Seismic provisions not evaluated UNSUPPORTED).
        self.declare_seismic("Part of the SFRS (seismic force-resisting system)", "Unreinforced", hazard=0.20,
                             category="SC2")
        self.assertFalse(self.banner())
        for number, statuses in zip(("16", "17"), self.statuses()):
            self.assertNotIn("Seismic provisions not evaluated", statuses.index)
            self.assertNotIn("UNSUPPORTED", set(statuses))
            self.assertEqual(statuses[f"Clause {number} provisions for an unreinforced SFRS wall"], "INFO")
            self.assertEqual(statuses["URM seismic permission"], "PASS")
            self.assertEqual(statuses["Unreinforced shear wall not combined with reinforced shear walls"], "PASS")

    def test_construction_confirmations_reach_their_items(self):
        """G9 (A11, ERV-4, ER-13). S304-14 12.5.2.2 (PDF p104) / S304:24 13.5.2.2 (PDF p121): non-contact
        lapped bars in one cell, not farther apart than min(lap / 5, 150): 15M Class B lap = 1.3 x 411.44 =
        534.9 mm; 534.9 / 5 = 107 mm. Toothed joints 10.1.3 / 11.1.3 and A371 (register I-21): ticks. Ties
        in mortar joints (12.2.5 / 13.2.5 with 12.1.4 / 13.1.4): 3.65 mm <= min(10 / 2, 5) = 5 mm."""
        self.set_cases([case_row("C")])
        self.set_input("checkbox", "Vertical tension lap splice present", True)
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Lapped bars in the same cell"], "BLOCKED")
            self.assertIn("= 107 mm", results["Lapped bars in the same cell"])
            self.assertEqual(statuses["Toothed joints in shear wall"], "BLOCKED")
            self.assertEqual(statuses["A371 reinforcement clearance and placement"], "BLOCKED")
        for label in ("Lapped bars in the same cell, within min(lap / 5, 150 mm)", "No toothed joints in this shear wall",
                      "CSA A371 reinforcement clearance and placement confirmed"):
            control(self.app, "checkbox", label).set_value(True)
        self.run_app()
        for statuses in self.statuses():
            self.assertEqual(statuses["Lapped bars in the same cell"], "PASS")
            self.assertEqual(statuses["Toothed joints in shear wall"], "PASS")
            self.assertEqual(statuses["A371 reinforcement clearance and placement"], "PASS")
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.set_input("checkbox", "Credit tied compression reinforcement", True)
        self.set_input("checkbox", "Ties placed in mortar joints (not in grout)", True)
        for statuses, results in zip(self.statuses(), self.check_results()):
            self.assertEqual(statuses["Tie location (mortar joint or grout)"], "INFO")
            self.assertIn("permitted 3.0 to min(joint / 2, 5) = min(10 / 2, 5) = 5.00 mm.",
                          results["Tie location (mortar joint or grout)"])

    # New engine inputs, F-059 (8.10.2.3 errata, G1), F-070 and the 7.3 floor

    def test_bond_beam_anchorage_declaration_controls_the_vs_credit(self):
        """F-080: no Vs without a declared anchorage. A standard hook anchors 15M bars in both editions
        (12.4.11.2(a) / 13.4.11.2 a)). G5 review: a hook on a 20M bar is accepted in S304-14 with ldh
        (12.4.5; register I-17, ERV-1) and not in S304:24 (11.10.2.1 names Clause 13.4).

        S304-14 10.10.2.1 (PDF p80; UI-9): Vs = 0.6 phi_s Av fy dv / s = 0.6 x 0.85 x 200 x 400 x
        4000 / 400 / 1000 = 408.0 kN (dv = 0.8 lw = 4000 mm); 20M, Av = 300 mm2:
        Vs = 0.6 x 0.85 x 300 x 400 x 4000 / 400 / 1000 = 612.0 kN, with ldh = 100 x 19.5 / sqrt(20)
        = 436.0 mm <= 600 mm available. S304:24 20M hooked: Vs = 0.
        """
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("number_input", "Area Av at each level (mm2)", 200.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertEqual(float(trace.loc["Vs", "value"]), 0.0)
        self.set_input("selectbox", "Bond-beam bar end anchorage", "Standard hook (90 degrees or more) around the end vertical bar")
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertAlmostEqual(float(trace.loc["Vs", "value"]), 408.0, places=3)
        self.set_input("selectbox", "Bond-beam bar size", "20M")
        self.set_input("number_input", "Area Av at each level (mm2)", 300.0)
        s304_14, s304_24 = (t.set_index("variable") for t in tables(self.app, "variable", "value", "equation"))
        self.assertAlmostEqual(float(s304_14.loc["Vs", "value"]), 612.0, places=3)
        self.assertAlmostEqual(float(s304_14.loc["hook ldh", "value"]), 100.0 * 19.5 / math.sqrt(20.0), places=2)
        self.assertEqual(float(s304_24.loc["Vs", "value"]), 0.0)
        anchorage = [t.set_index("Check").loc["Horizontal shear-reinforcement anchorage", "Result"]
                     for t in tables(self.app, "Check", "Category", "Clause")]
        self.assertIn("register I-17", anchorage[0])
        self.assertIn("13.4.11.2 a) allows a standard stirrup hook only for 15M and smaller bars", anchorage[1])

    def test_hook_factor_declarations_reach_the_s304_14_ldh(self):
        """G5 review: S304-14 20M hooked bond-beam bars need ldh (12.4.5.1-12.4.5.3) from the critical section
        to the outside of the hook. 400 mm available < ldh = 100 x 19.5 / sqrt(20) = 436.0 mm: Vs = 0. Side
        cover declared (12.4.5.3(b)): 0.7 x 436.0 = 305.2 mm <= 400: Vs = 0.6 x 0.85 x 300 x 400 x 4000 / 400
        / 1000 = 612.0 kN. The boxes are enabled only for a 20M / 25M hook."""
        cover_label = "20M/25M hook: side cover >= 60 mm, extension cover >= 50 mm (ldh x 0.7)"
        ties_label = "20M/25M hook: enclosed by 3 ties at <= 3 db (ldh x 0.8)"
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("selectbox", "Bond-beam bar end anchorage", "Standard hook (90 degrees or more) around the end vertical bar")
        self.assertTrue(control(self.app, "checkbox", cover_label).disabled)
        self.assertTrue(control(self.app, "checkbox", ties_label).disabled)
        self.set_input("selectbox", "Bond-beam bar size", "20M")
        self.assertFalse(control(self.app, "checkbox", cover_label).disabled)
        self.assertFalse(control(self.app, "checkbox", ties_label).disabled)
        self.set_input("number_input", "Area Av at each level (mm2)", 300.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        self.set_input("number_input", "Available horizontal development (mm): straight, or to the outside of a hook", 400.0)
        vs = lambda: float(table(self.app, "variable", "value", "equation").set_index("variable").loc["Vs", "value"])
        self.assertEqual(vs(), 0.0)
        self.set_input("checkbox", cover_label, True)
        ldh = float(table(self.app, "variable", "value", "equation").set_index("variable").loc["hook ldh", "value"])
        self.assertAlmostEqual(ldh, 0.7 * 100.0 * 19.5 / math.sqrt(20.0), places=2)
        self.assertAlmostEqual(vs(), 612.0, places=3)

    def test_straight_bars_tie_the_head_joints_of_a_stack_pattern_wall(self):
        """Final review (F2, F4): with "Straight bars, or not declared" the head-joint resistance counts the
        continuous bars that have their ld (10.10.4 / 11.10.4), while Vs stays 0 (12.4.11.2 / 13.4.11.2).

        15M at 800 mm: ld = 1.15 x 0.8 x 400 x 200 / (40 x sqrt(20)) = 411.4 mm <= 600 mm (k1 = 1.0, the
        reference wall). 800 mm2 crossing the joint: Ch = 0.85 x 800 x 400 = 272.0 kN; S304-14 Vr = 0.6 x 0.7 x
        272 = 114.24 kN; S304:24 Vr = 272.0 kN.
        """
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("number_input", "Area Av at each level (mm2)", 200.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 800.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        self.set_input("selectbox", "Bond pattern", "Stack pattern")
        self.set_input("checkbox", "Head-joint crossing reinforcement is supplied", True)
        self.set_input("number_input", "Total developed area crossing assessed head joint (mm2)", 800.0)
        anchorage = control(self.app, "selectbox", "Bond-beam bar end anchorage")
        self.assertEqual(anchorage.value, "Straight bars, or not declared (no Vs credit)")
        self.assertIn("straight bars are a valid choice there", anchorage.help)
        traces = [t.set_index("variable") for t in tables(self.app, "variable", "value", "equation")]
        for trace, expected in zip(traces, (0.6 * 0.7 * 272.0, 272.0)):
            self.assertEqual(float(trace.loc["Vs", "value"]), 0.0)
            self.assertAlmostEqual(float(trace.loc["Vr,vertical joint", "value"]), expected, places=2)
        for statuses in self.statuses():
            self.assertEqual(statuses["Stack-pattern head-joint reinforcement"], "PASS")

    def test_two_bars_per_bond_beam_need_their_clear_spacing(self):
        """F-074: where a straight ld is a credit condition, Av = 2 x 200 mm2 per level is credited only with
        the bars per beam and their clear spacing. G5 (ERV-1): in running bond the declared mechanical
        anchorage develops the bars and no ld is needed, so Vs is credited at once; stack-pattern head-joint
        steel must develop fy on both sides of the joint (10.10.4 / 7.10.4) and keeps the F-074 condition.

        Clear spacing 50 mm: c/c 66 mm. G6 (ERV-2): the two bars sit side by side, the outer bar
        66 / 2 = 33 mm off the centreline, so the S304-14 surface distance is min(100/2, 190/2) - 33 = 17 mm
        (PR #1 took the bars as centred: dcs = 2/3 x 66 = 44 -> 40 mm cap, ld = 534.9 mm). dcs = min(17,
        44) = 17 < 2.5 db = 40; clear cover 17 - 8 = 9 mm < db, so no table route. k1 = 1.3 (not declared):
        ld = 1.15 x 1.3 x 0.8 x 400 x 200 / (17 x sqrt 20) = 95680 / 76.026 = 1258.5 mm > 600 mm: no credit;
        with 1300 mm available: S304-14 Vs = 0.6 x 0.85 x 400 x 400 x 4000 / 400 / 1000 = 816.0 kN.
        """
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("number_input", "Area Av at each level (mm2)", 400.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        self.set_input("selectbox", "Bond-beam bar end anchorage", "Mechanical anchorage developing fy")
        vs = lambda: float(table(self.app, "variable", "value", "equation").set_index("variable").loc["Vs", "value"])
        self.assertAlmostEqual(vs(), 816.0, places=3)
        self.set_input("selectbox", "Bond pattern", "Stack pattern")
        self.assertEqual(vs(), 0.0)
        self.set_input("number_input", "Bars per bond beam", 2)
        self.assertEqual(vs(), 0.0)
        self.set_input("number_input", "Clear spacing of the bars inside a bond beam (mm)", 50.0)
        self.assertEqual(vs(), 0.0)
        horizontal_ld = float(table(self.app, "variable", "value", "equation").set_index("variable")
                              .loc["horizontal ld", "value"])
        self.assertAlmostEqual(horizontal_ld, 95680.0 / (17.0 * math.sqrt(20.0)), places=2)
        self.set_input("number_input", "Available horizontal development (mm): straight, or to the outside of a hook", 1300.0)
        self.assertAlmostEqual(vs(), 0.6 * PHI_S * 400.0 * FY * 4000.0 / 400.0 / 1000.0, places=3)

    def test_type_n_joint_reinforcement_needs_its_declared_fgr(self):
        """F-095: Type N mortar: no joint-wire credit until f'gr is declared.

        3.65 mm wire, f'gr 10 MPa: ld = max(1.15 x 0.8 x 400 x 10.46 / (9.125 x sqrt(10)), 300) = 300 mm
        <= 600 mm; S304-14 Vs = 0.6 x 0.85 x 50 x 400 x 4000 / 400 / 1000 = 102.0 kN.
        G6 (A10): and only with the Class B lap entered, max(300, 1.3 x 300) = 390 mm (10.15.3; 12.5.4.2).
        """
        label = "Joint-reinforcement f'gr in Type N mortar (MPa)"
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Horizontal reinforcement type", "Joint reinforcement")
        self.assertTrue(control(self.app, "number_input", label).disabled)
        self.set_input("selectbox", "Mortar", "Type N")
        self.assertFalse(control(self.app, "number_input", label).disabled)
        self.set_input("number_input", "Area Av at each level (mm2)", 50.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        # G5 (ERV-1): no anchorage tick; joint wire needs no end anchorage (10.15.3), only its development.
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        vs = lambda: float(table(self.app, "variable", "value", "equation").set_index("variable").loc["Vs", "value"])
        self.assertEqual(vs(), 0.0)
        self.set_input("number_input", label, 10.0)
        self.assertEqual(vs(), 0.0)
        self.set_input("number_input", "Joint-wire splice lap (mm)", 390.0)
        self.assertAlmostEqual(vs(), 0.6 * PHI_S * 50.0 * FY * 4000.0 / 400.0 / 1000.0, places=3)

    def test_bond_beam_epoxy_box_and_k1_text(self):
        """G6 (A7, ER-3, UI-6): one 15M per bond beam, Av 200 mm2 at s 400 mm, S304-14 trace.

        k1 not declared: 1.3 is used and the text says so: ld = 1.15 x 1.3 x 0.8 x 400 x 200 / (40 x sqrt 20)
        = 95680 / 178.885 = 534.87 mm. Declared 300 mm or less: k1 = 1.0, 73600 / 178.885 = 411.44 mm.
        Epoxy coated: clear cover to the cell face (100 - 16) / 2 = 42 < 3 db = 48 -> k2 = 1.5:
        110400 / 178.885 = 617.15 mm (12.4.2.5(b)).
        """
        label = "Bond-beam bars are epoxy coated"
        self.set_cases([case_row("C")])
        self.assertTrue(control(self.app, "checkbox", label).disabled)
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.assertFalse(control(self.app, "checkbox", label).disabled)
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("number_input", "Area Av at each level (mm2)", 200.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        row = lambda: table(self.app, "variable", "value", "equation").set_index("variable").loc["horizontal ld"]
        self.assertAlmostEqual(float(row()["value"]), 534.87, places=2)
        self.assertIn("not declared: 1.3 used", row()["equation"])
        self.set_input("selectbox", "Fresh grout below the bond-beam bars (bar-location factor k1)",
                       "300 mm or less: k1 = 1.0")
        self.assertAlmostEqual(float(row()["value"]), 411.44, places=2)
        self.assertIn("declared: 300 mm or less", row()["equation"])
        # ER-3: the relabelled vertical-bar box does not cover bond-beam bars.
        self.set_input("checkbox", "Vertical bars and base dowels are epoxy coated (not bond-beam bars)", True)
        self.assertAlmostEqual(float(row()["value"]), 411.44, places=2)
        self.set_input("checkbox", label, True)
        self.assertAlmostEqual(float(row()["value"]), 617.15, places=2)
        self.assertIn("k2 = 1.5", row()["equation"])

    def test_joint_wire_type_and_splice_lap(self):
        """G6 (A10, ER-2): two 3.65 mm wires (Av 50 mm2 entered) at s 400 mm, Type S mortar (f'gr 10 MPa),
        fy 400. S304-14: equation 1.15 x 0.8 x 400 x 10.4635 / (9.125 x sqrt 10) = 133.4 mm, table
        0.45 x 0.8 x 400 x 3.65 / sqrt 10 = 166.2 mm -> 300 mm floor; smooth wire 2 x 300 = 600 mm and Class B
        lap max(300, 1.3 x 600) = 780 mm. Vs = 0.6 x 0.85 x 50 x 400 x 4000 / 400 / 1000 = 102.0 kN only once
        a lap of at least 780 mm is entered.
        """
        deformed_label, lap_label = "Joint wire is deformed (knurled)", "Joint-wire splice lap (mm)"
        self.set_cases([case_row("C")])
        face_label = "Mortar-bedded face-shell thickness tf (mm) - reference value, confirm"
        self.assertTrue(control(self.app, "checkbox", deformed_label).disabled)
        self.assertTrue(control(self.app, "number_input", lap_label).disabled)
        self.assertTrue(control(self.app, "number_input", face_label).disabled)  # fully grouted wall
        self.set_input("selectbox", "Horizontal reinforcement type", "Joint reinforcement")
        self.assertFalse(control(self.app, "number_input", lap_label).disabled)
        # R4 port plan: the wire dcs uses the face shell, so the input is editable with joint wire.
        self.assertFalse(control(self.app, "number_input", face_label).disabled)
        self.set_input("number_input", "Area Av at each level (mm2)", 50.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 400.0)
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        rows = lambda: table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertEqual(float(rows().loc["Vs", "value"]), 0.0)  # lap not entered
        self.assertAlmostEqual(float(rows().loc["joint-wire lap", "value"]), 390.0, places=6)
        self.assertIn("tf = 36.2 mm", rows().loc["horizontal ld", "equation"])
        self.set_input("checkbox", deformed_label, False)
        self.assertAlmostEqual(float(rows().loc["horizontal ld", "value"]), 600.0, places=6)
        self.assertAlmostEqual(float(rows().loc["joint-wire lap", "value"]), 780.0, places=6)
        self.set_input("number_input", lap_label, 400.0)
        self.assertEqual(float(rows().loc["Vs", "value"]), 0.0)
        self.set_input("number_input", lap_label, 780.0)
        self.assertAlmostEqual(float(rows().loc["Vs", "value"]), 0.6 * PHI_S * 50.0 * FY * 4000.0 / 400.0 / 1000.0,
                               places=3)

    def test_tie_legs_input_sets_the_0_83_factor(self):
        """G6 (A8, ER-10): default wall (5-15M, f'gr 20), 6 mm ties at 100 mm, arrangement confirmed, Class B
        lap. Compression lap max(0.073 x 400 x 16 = 467.2, 300) = 467.2 mm; with two legs perpendicular to t,
        2 x pi x 6^2 / 4 = 56.55 mm2 >= 0.0015 x 190 x 100 = 28.5 mm2 -> 0.83 x 467.2 = 387.8 mm. The Class B
        tension lap 1.3 x 411.44 = 534.87 mm governs either way.
        """
        label = "Tie legs perpendicular to t through a compression lap"
        self.set_cases([case_row("C")])
        self.assertTrue(control(self.app, "number_input", label).disabled)
        self.set_input("checkbox", "Credit tied compression reinforcement", True)
        self.assertFalse(control(self.app, "number_input", label).disabled)
        self.set_input("number_input", "Tie diameter (mm)", 6.0)
        self.set_input("number_input", "Tie spacing (mm)", 100.0)
        self.set_input("checkbox", "Compression-steel tie arrangement confirmed: every bar laterally supported, "
                                   "hooks and placement", True)
        self.set_input("checkbox", "Vertical tension lap splice present", True)
        row = lambda: table(self.app, "variable", "value", "equation").set_index("variable").loc["lap required"]
        self.assertAlmostEqual(float(row()["value"]), 534.87, places=2)
        self.assertIn("tie legs perpendicular to t not entered", row()["equation"])
        self.set_input("number_input", label, 2)
        self.assertIn("x 0.83 = 387.8 mm", row()["equation"])

    def test_distributed_flexural_reinforcement_declaration_sets_s304_14_dv(self):
        """F-101 (register I-8), G5 (ER-5, ND-5): two bars at e = 1500 mm, d = 5000 - 1500 = 3500 mm.

        S304-14 2.3 (PDF p30): dv = max(0.9 d, 0.72 lw) = max(0.9 x 3500 = 3150, 0.72 x 5000 = 3600)
        = 3600 mm; 10.10.2.1 (PDF p80) lets it be taken as 0.8 lw = 4000 mm only for walls with the
        flexural reinforcement distributed along the length. (PR #1 used min(0.8 lw, d) = 3500 mm.)
        """
        label = "Flexural reinforcement distributed along the length (S304-14 dv)"
        self.set_cases([case_row("C")])
        self.set_input("number_input", "Number of bars", 2)
        self.set_input("number_input", "End bar to wall end (mm)", 1500.0)
        dv = lambda: float(table(self.app, "variable", "value", "equation").set_index("variable").loc["dv", "value"])
        self.assertEqual(dv(), 3600.0)  # not declared: a two-bar wall gets no 0.8 lw credit
        self.set_input("selectbox", label, "Yes: distributed along the length")
        self.assertEqual(dv(), 0.8 * 5000.0)
        self.set_input("selectbox", label, "No: not distributed along the length")
        self.assertEqual(dv(), 3600.0)

    def test_unsupported_height_feeds_the_column_test(self):
        """S304:24 3.1 / S304-14 2.2: 500 x 3000 x 190 partially grouted is column-sized (3000 > 5 x 200 = 1000,
        500 < 3 x 200 = 600) and not permitted; with 900 mm between lateral supports it is not column-sized."""
        self.set_cases([case_row("C", m=10.0, v=5.0)])
        self.set_input("selectbox", "Wall type", "Partially grouted reinforced masonry")
        self.set_input("number_input", "Length lw (mm)", 500.0)
        self.set_input("number_input", "Height hw (mm)", 3000.0)
        self.set_input("number_input", "Number of bars", 2)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Column dimension limits", "Status"], "BLOCKED")
        self.set_input("number_input", "Unsupported height between lateral supports (mm)", 900.0)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Column dimension limits", "Status"], "PASS")
        self.assertIn("unsupported height h = 900 mm", checks.loc["Column dimension limits", "Result"])

    def test_original_case_is_not_pre_reviewed_with_bond_credit(self):
        """AT-LC-59: no seeded CASE-1 supplement; between courses CASE-1 is evaluated once N_lat is declared.

        G8 (A6, F-045 reversed): with no entry the engine computes Auc from the case Pf and Mf. Pf = 200 kN on
        the default fully grouted wall (5-15M at 100, 1300, ... mm, beta1 0.8): S304-14 (f'm 7.5) 581.4 c -
        102 000 (1300 - c)/c - 204 000 = 200 000 -> c = 803.34 mm, Auc = 152 634 mm2; S304:24 (f'm 9, bar at
        1300 yielding) 697.68 c - 272 000 = 200 000 -> c = 676.53 mm, Auc = 128 540 mm2. G11 (L-2, ND-2): the
        case Pd 227.68 kN exceeds Pf, so the checks use min(Pd, Pf) = 200 kN. Bond routes
        0.096 sqrt(7.5) 152 634 + 0.6 x 200 = 40.13 + 120.00 = 160.13 kN and 0.096 x 3 x 128 540 + 200
        = 37.02 + 200 = 237.02 kN, so the reinforced route still governs: Vr,slide = 0.6 (200 + 340) =
        324.00 kN (S304-14) and 540.00 kN (S304:24) (PR #1 with Pd 227.68: 340.61 / 567.68 kN). The default
        row leaves N_lat blank (WP2), which alone makes it INCOMPLETE.
        """
        self.assertNotIn("CASE-1", dict(self.app.session_state["direct_supplements"]))
        self.assertTrue((self.results()["Supplement review"] == "Not supplied").all())
        self.set_input("selectbox", "Sliding plane", "Between masonry courses")
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertIn("case Pd required", checks.loc["Sliding shear", "Result"])
        self.set_cases([case_row("CASE-1", p=200.0, m=1000.0, v=200.0)])
        frame = self.results()
        self.assertFalse((frame["IP resistance"] == "INCOMPLETE").any())
        self.assertTrue((frame["Supplement review"] == "Not supplied").all())
        pd = min(0.9 * (150.0 + self_weight(5000.0)), 200.0)  # G11: min(227.68, Pf 200) = 200 kN
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Vr sliding (kN)"], slide_14(pd, 5), places=6)
        self.assertAlmostEqual(self.result("CASE-1", "S304:24")["Vr sliding (kN)"], slide_24(pd, 5), places=6)
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Vr sliding (kN)"], 324.0, places=6)
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Pd used (kN)"], 200.0, places=6)
        self.assertEqual(self.result("CASE-1", "S304-14")["Pd source"], "Sidebar D_cnt")
        s304_14, s304_24 = (t.set_index("variable") for t in tables(self.app, "variable", "value", "equation"))
        self.assertAlmostEqual(float(s304_14.loc["Auc", "value"]), 152_634.4, delta=0.1)
        self.assertAlmostEqual(float(s304_24.loc["Auc", "value"]), 128_540.3, delta=0.1)
        self.assertIn("in-plane Pf and Mf only", s304_14.loc["Auc", "equation"])

    def test_case_auc_entry_above_the_computed_value_needs_confirmation(self):
        """G8 (ER-11, ND-M4): a per-case Auc/Ae above the computed value is used only when confirmed.

        Default wall between courses, CASE-1 P 200 / M 1000 / V 200, Pd = 227.68 kN, used as min(Pd, Pf) =
        200 kN (G11, L-2 / ND-2); computed Auc 152 634 mm2 (S304-14) and 128 540 mm2 (S304:24), see the test
        above. Entered Auc/Ae = 1.0 = 950 000 mm2.
        Unconfirmed: the computed value is used, Vr,slide stays 324.00 / 540.00 kN and the review item is BLOCKED.
        Confirmed: S304-14 bond route 0.096 sqrt(7.5) 950 000 + 0.6 x 200 = 249.76 + 120.00 = 369.76 kN
        > 324.00 kN, so it governs; S304:24 0.096 x 3 x 950 000 + 200 = 273.60 + 200 = 473.60 kN
        < 540.00 kN, the reinforced route still governs (PR #1: 386.37 kN and 501.28 kN with Pd 227.68).
        """
        title = "Entered Auc above the computed in-plane value"
        self.set_input("selectbox", "Sliding plane", "Between masonry courses")
        self.set_cases([case_row("CASE-1", p=200.0, m=1000.0, v=200.0)])
        fraction = control(self.app, "number_input", "Uncracked effective-area fraction Auc/Ae")
        # Final review (F3 / F12): the help states the rule used here, Ae without net tension (register I-41).
        self.assertIn("reinforced: Ae while the effective section has no net tension, Mf <= (Pf/Ae) S (bars ignored), "
                      "otherwise Ae within the neutral-axis depth c at Pf", fraction.help)
        self.assertIsNone(fraction.value)
        fraction.set_value(1.0)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        pd = min(0.9 * (150.0 + self_weight(5000.0)), 200.0)  # G11: min(227.68, Pf 200) = 200 kN
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Vr sliding (kN)"], slide_14(pd, 5), places=6)
        self.assertAlmostEqual(self.result("CASE-1", "S304:24")["Vr sliding (kN)"], slide_24(pd, 5), places=6)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            self.assertEqual(checks.set_index("Check").loc[title, "Status"], "BLOCKED")
        self.assertTrue((self.results()["Additional checks"] == "OUTSTANDING").all())
        control(self.app, "checkbox", "Entered Auc/Ae above the computed value is confirmed by analysis").set_value(True)
        control(self.app, "button", "Save and review case inputs").click()
        self.run_app()
        self.assertTrue(self.app.session_state["direct_supplements"]["CASE-1"].uncracked_area_confirmed)
        bond_14 = 0.16 * PHI_M * math.sqrt(7.5) * 950_000.0 / 1000.0 + PHI_M * pd
        self.assertAlmostEqual(self.result("CASE-1", "S304-14")["Vr sliding (kN)"], bond_14, places=6)
        self.assertAlmostEqual(bond_14, 369.76, places=2)
        self.assertAlmostEqual(self.result("CASE-1", "S304:24")["Vr sliding (kN)"], slide_24(pd, 5), places=6)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            self.assertEqual(checks.set_index("Check").loc[title, "Status"], "PASS")

    def test_bond_beam_courses_add_their_grout_to_the_self_weight(self):
        """F-042: partially grouted default wall, glf = 5 x 200 / 5000 = 0.2.

        SW = lw hw t (sf rho_m + (1 - sf) glf rho_g) g = 64.435 kN; four 200 mm
        courses add (1 - sf)(1 - glf) t lw (4 x 200) rho_g g = 6.167 kN.
        """
        self.set_cases([case_row("C")])
        self.set_input("selectbox", "Wall type", "Partially grouted reinforced masonry")
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("number_input", "Area Av at each level (mm2)", 100.0)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Self-weight basis", "Status"], "INCOMPLETE")
        base = self_weight(5000.0, glf=0.2)
        grout = 0.44 * 0.8 * 190.0 * 5000.0 * 800.0 * 1.0e-9 * 2350.0 * 9.81 / 1000.0
        frame = table(self.app, "Calculated self-weight (kN)", "D_cnt (kN)").set_index(["Case ID", "Edition"])
        self.assertAlmostEqual(frame.loc[("C", "S304-14"), "Calculated self-weight (kN)"], base, places=6)
        self.set_input("number_input", "Bond-beam courses above the checked section", 4)
        self.set_input("number_input", "Bond-beam course height (mm)", 200.0)
        frame = table(self.app, "Calculated self-weight (kN)", "D_cnt (kN)").set_index(["Case ID", "Edition"])
        self.assertAlmostEqual(frame.loc[("C", "S304-14"), "Calculated self-weight (kN)"], base + grout, places=6)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Self-weight basis", "Status"], "PASS")

    def test_s304_24_unreinforced_shear_follows_the_8_10_2_3_errata_without_an_option(self):
        """G1 (UI-1, F-059, register I-5): S304:24 8.10.2.3 of the current print (PDF p63, June 2025
        errata) is the only route; the page has no box for the first April 2024 print.

        Default sidebar wall made unreinforced: hollow 5000 x 5000 x 190, 15 MPa Type S, case
        P 300 / M 150 / V 30 kN, N_lat 0. Pd = 0.9 (150 kN + SW), SW = 5000 x 5000 x 190 mm3
        x 0.56 x 2100 kg/m3 x 9.81 = 54.799 kN, so Pd = 184.319 kN. S304:24 Ae uses the 3.1
        minimum face shell 30 mm: gamma_g = 2 x 30 / 190 = 0.315789 (8.10.2.1 b)).
        dv = 0.8 x 5000 = 4000 mm; Mf/(Vf dv) = 150e6 / (30e3 x 4000) = 1.25 -> 1.0.
        vm = 0.16 x (2 - 1.0) x sqrt(12) = 0.554256 MPa (Table 4: f'm = 12.0 MPa).
        Vr = 0.6 (0.554256 x 190 x 4000 + 0.25 x 184 319) x 0.315789 = 88 543.8 N = 88.544 kN,
        below 0.4 x 0.6 x sqrt(12) x 190 x 4000 x 0.315789 = 199 532.3 N. (The first print,
        without sqrt(f'm), gave 0.6 (0.16 x 190 x 4000 + 46 079.8) x 0.315789 = 31 770.9 N.)
        """
        self.assertFalse([box.label for box in self.app.checkbox if "8.10.2.3" in box.label])
        self.set_cases([case_row("U", p=300.0, m=150.0, v=30.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.assertFalse([box.label for box in self.app.checkbox if "8.10.2.3" in box.label])
        self.assertAlmostEqual(self.result("U", "S304:24")["Pd (kN)"], 184.319, places=3)
        self.assertAlmostEqual(self.result("U", "S304:24")["Vr diagonal (kN)"], 88.544, places=3)
        s304_14, s304_24 = (t.set_index("Check") for t in tables(self.app, "Check", "Category", "Clause"))
        self.assertIn("Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)",
                      s304_24.loc["Diagonal shear", "Result"])
        self.assertNotIn("8.10.2.3", s304_14.loc["Diagonal shear", "Result"])

    def test_semi_solid_units_reach_the_engine(self):
        """G3 (A3, ND-M3): S304-14 2.2 / S304:24 3.1; Table 4 note dagger; 7.10.2.1 b) / 8.10.2.1 b).

        Default sidebar wall made unreinforced with semi-solid units, 80 % net: 5000 x 5000 x 190,
        15 MPa Type S, case P 300 / M 150 / V 30 kN, N_lat 0. Ae = 0.80 x 5000 x 190 = 760 000 mm2;
        gamma_g = min(0.80, 0.5) = 0.5. SW = 5000 x 5000 x 190 mm3 x 0.80 x 2100 kg/m3 x 9.81
        = 78.284 kN (the net-area fraction replaces the unit solid fraction, no cell grout);
        Pd = 0.9 (150 + 78.284) = 205.455 kN. dv = 4000 mm; Mf/(Vf dv) = 150e6 / (30e3 x 4000)
        = 1.25 -> 1.0. Solid-column f'm (Table 4): 7.5 MPa (S304-14), 9.0 MPa (S304:24).
        S304-14: vm = 0.16 x 1.0 x sqrt(7.5) = 0.438178 MPa;
          Vr = 0.6 (0.438178 x 190 x 4000 + 0.25 x 205 455) x 0.5 = 115 314 N.
        S304:24: vm = 0.16 x 1.0 x sqrt(9) = 0.48 MPa;
          Vr = 0.6 (0.48 x 190 x 4000 + 0.25 x 205 455) x 0.5 = 124 849 N.
        Caps 0.4 x 0.6 sqrt(f'm) x 190 x 4000 x 0.5 = 249.8 / 273.6 kN do not govern.
        """
        self.set_cases([case_row("U", p=300.0, m=150.0, v=30.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.assertTrue(control(self.app, "number_input", "Semi-solid unit net-area fraction").disabled)
        self.set_input("selectbox", "Unreinforced section condition", "Semi-solid units (full mortar bedding)")
        self.set_input("number_input", "Semi-solid unit net-area fraction", 0.80)
        self.assertTrue(control(self.app, "number_input", "Unit solid fraction").disabled)
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertAlmostEqual(float(trace.loc["gamma_g", "value"]), 0.5)
        self.assertAlmostEqual(float(trace.loc["Ae", "value"]), 0.80 * 5000 * 190)
        sw = 5.0 * 5.0 * 0.19 * 0.80 * 2100.0 * 9.81 / 1000.0
        pd = 0.9 * (150.0 + sw)
        weights = table(self.app, "Calculated self-weight (kN)", "D_cnt (kN)").set_index(["Case ID", "Edition"])
        for edition, fm in (("S304-14", 7.5), ("S304:24", 9.0)):
            row = self.result("U", edition)
            self.assertAlmostEqual(weights.loc[("U", edition), "Calculated self-weight (kN)"], sw, places=6)
            self.assertAlmostEqual(row["Pd (kN)"], pd, places=6)
            vr = 0.6 * (0.16 * math.sqrt(fm) * 190.0 * 4000.0 + 0.25 * pd * 1000.0) * 0.5 / 1000.0
            self.assertAlmostEqual(row["Vr diagonal (kN)"], vr, places=6)
        self.assertAlmostEqual(self.result("U", "S304-14")["Vr diagonal (kN)"], 115.314, places=3)
        self.assertAlmostEqual(self.result("U", "S304:24")["Vr diagonal (kN)"], 124.849, places=3)

    def test_flashing_sets_zero_tension_and_needs_the_flashing_friction(self):
        """G3 (A4, ERV-3): S304-14 5.2.1(a) / S304:24 6.2.1 a): ft = 0 where a flashing goes through the
        wall; Notes to 7.10.5.1 / 10.10.5 and 8.10.5 / 11.10.5: mu of the flashing material, no default.

        Default wall made unreinforced hollow: 5000 x 5000 x 190, 15 MPa Type S, case P 50 / M 30 /
        V 10 kN, N_lat 0. SW = 5 x 5 x 0.19 x 0.56 x 2100 x 9.81 = 54.799 kN; Pd = 0.9 (150 + 54.799)
        = 184.3189 kN. S304-14 Ae = 2 x 36.2 x 5000 = 362 000 mm2, S = 72.4 x 5000^2 / 6 = 301.667e6 mm3;
        S304:24 uses the undeclared 3.1 minimum face shell 30 mm: Ae = 300 000 mm2, S = 250.0e6 mm3.
        No flashing (7.2.4 / 8.2.4): S304-14 Mr = (0.6 x 0.40 + 50 000 / 362 000) x 301.667e6 = 114.067
        kN-m; S304:24 Mr = (0.24 + 50 000 / 300 000) x 250.0e6 = 101.667 kN-m.
        With the flashing ft = 0: uncracked (Pf/Ae) S = 41.67 kN-m in both; the cracked value is capped
        at Pf e_limit = 50 x 0.33 x 5.0 = 82.50 kN-m (7.2.1 / 8.2.1 Note 2), which governs.
        Base joint, mu = 0.5 entered. G11 (L-2, ND-2): Pd in the check = min(184.3189, Pf 50) = 50 kN;
        S304-14 Vr = 0.6 x 0.5 x 50 = 15.000 kN; S304:24 (no phi_m, register I-4) Vr = 0.5 x 50 = 25.000 kN
        (PR #1 with Pd 184.3189: 55.296 / 92.159 kN).
        """
        self.set_cases([case_row("F", p=50.0, m=30.0, v=10.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.assertTrue(control(self.app, "number_input", "Friction coefficient mu of the flashing material").disabled)
        self.assertAlmostEqual(self.result("F", "S304-14")["Mr(Pf) (kN-m)"], 114.067, places=3)
        self.assertAlmostEqual(self.result("F", "S304:24")["Mr(Pf) (kN-m)"], 101.667, places=3)
        self.set_input("checkbox", "Flashing goes through the wall at the checked section", True)
        self.assertTrue(control(self.app, "selectbox", "Sliding surface roughness").disabled)
        for edition in ("S304-14", "S304:24"):
            row = self.result("F", edition)
            self.assertAlmostEqual(row["Mr(Pf) (kN-m)"], 82.50, places=6)
            self.assertEqual(row["IP resistance"], "INCOMPLETE")
        for checks in tables(self.app, "Check", "Category", "Clause"):
            sliding = checks.set_index("Check").loc["Sliding shear"]
            self.assertEqual(sliding["Status"], "INCOMPLETE")
            self.assertIn("friction coefficient of the flashing material is not entered", sliding["Result"])
        trace = table(self.app, "variable", "value", "equation").set_index("variable")
        self.assertEqual(float(trace.loc["ft", "value"]), 0.0)
        self.set_input("number_input", "Friction coefficient mu of the flashing material", 0.5)
        pd = min(0.9 * (150.0 + self_weight(5000.0, glf=0.0)), 50.0)  # G11: min(184.319, Pf 50)
        self.assertAlmostEqual(self.result("F", "S304-14")["Vr sliding (kN)"], 0.6 * 0.5 * pd, places=6)
        self.assertAlmostEqual(self.result("F", "S304:24")["Vr sliding (kN)"], 0.5 * pd, places=6)
        self.assertAlmostEqual(self.result("F", "S304-14")["Vr sliding (kN)"], 15.000, places=3)
        self.assertAlmostEqual(self.result("F", "S304:24")["Vr sliding (kN)"], 25.000, places=3)

    def test_unreinforced_base_dowels_reach_the_engine(self):
        """G4 (B3, ER-6): S304-14 7.10.5.1 / S304:24 8.10.5, C = Pd + phi_s As fy of developed dowels.

        Default wall made unreinforced hollow: 5000 x 5000 x 190, case P 50 / M 30 / V 10 kN, N_lat 0;
        SW = 5 x 5 x 0.19 x 0.56 x 2100 x 9.81 = 54.799 kN; Pd = 0.9 (150 + 54.799) = 184.3189 kN.
        Two 15M dowels (vertical-bar size, fy 400), cell min(100, 190 - 72.4) = 100 mm, available 1200 mm:
        ld = 1.15 x 0.8 x 400 x 200 / (min(50, 40) x sqrt(20)) = 411.4 mm <= 1200, fully developed;
        phi_s As fy = 0.85 x 400 x 400 = 136.0 kN. G11 (L-2, ND-2): C = min(Pd, Pf) + phi_s As fy =
        min(184.3189, 50) + 136.0 = 186.0 kN; mu = 1.0.
        S304-14: Vr = 0.6 x 1.0 x 186.0 = 111.600 kN (without dowels 0.6 x 50 = 30.000 kN);
        S304:24 (no phi_m, register I-4): Vr = 186.000 kN (without dowels 50.000 kN).
        PR #1 with Pd 184.3189: 192.191 / 320.319 kN.
        """
        label = "Unreinforced wall: base dowels crossing the support joint"
        self.set_cases([case_row("D", p=50.0, m=30.0, v=10.0)])
        self.assertTrue(control(self.app, "number_input", label).disabled)
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.assertFalse(control(self.app, "number_input", label).disabled)
        self.assertTrue(control(self.app, "selectbox", "Vertical bar").disabled)
        pd = min(0.9 * (150.0 + self_weight(5000.0, glf=0.0)), 50.0)  # G11: min(184.319, Pf 50)
        self.assertAlmostEqual(self.result("D", "S304-14")["Vr sliding (kN)"], 0.6 * pd, places=6)
        self.assertAlmostEqual(self.result("D", "S304:24")["Vr sliding (kN)"], pd, places=6)
        self.set_input("number_input", label, 2)
        self.assertFalse(control(self.app, "selectbox", "Vertical bar").disabled)
        self.assertFalse(control(self.app, "number_input", "Steel yield strength fy (MPa)").disabled)
        self.assertTrue(control(self.app, "number_input", "Number of bars").disabled)
        c = pd + PHI_S * 2 * AB_15M * FY / 1000.0
        self.assertAlmostEqual(self.result("D", "S304-14")["Vr sliding (kN)"], 0.6 * c, places=6)
        self.assertAlmostEqual(self.result("D", "S304:24")["Vr sliding (kN)"], c, places=6)
        self.assertAlmostEqual(self.result("D", "S304-14")["Vr sliding (kN)"], 111.600, places=3)
        self.assertAlmostEqual(self.result("D", "S304:24")["Vr sliding (kN)"], 186.000, places=3)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            dowels = checks.set_index("Check").loc["Unreinforced-wall base dowels"]
            self.assertEqual(dowels["Status"], "INFO")
            self.assertIn("2 x 15M base dowels", dowels["Result"])
        # Final review (F8): the dowels are reinforcement in the masonry (12.1.6 PDF p97 / 13.1.6 PDF p114), so the
        # A371 review item is asked for and the sidebar tick clears it (before: no item, the tick did nothing).
        a371 = "A371 reinforcement clearance and placement"
        self.assertEqual([s[a371] for s in self.statuses()], ["BLOCKED", "BLOCKED"])
        self.set_input("checkbox", "CSA A371 reinforcement clearance and placement confirmed", True)
        self.assertEqual([s[a371] for s in self.statuses()], ["PASS", "PASS"])

    def test_unreinforced_running_bond_steel_is_information_only(self):
        """G4 (B2, ER-7, UI-2): S304-14 7.1.1 Note / S304:24 8.1.1 Note. Joint reinforcement at 800 mm in a
        running-bond unreinforced wall is not relied upon; the reinforced-wall 600 mm, 2 % and anchorage
        limits (10.15 / 11.15) are not applied to it, and the diagonal shear carries no Vs sentence."""
        self.set_cases([case_row("W", p=50.0, m=30.0, v=10.0)])
        self.set_input("selectbox", "Wall type", "Unreinforced masonry")
        self.set_input("selectbox", "Horizontal reinforcement type", "Joint reinforcement")
        # G5 (ERV-1): the joint-reinforcement anchorage tick is gone (10.15.3 / 11.15.3 need no end anchorage).
        self.assertNotIn("Joint reinforcement anchored at both wall ends", [box.label for box in self.app.checkbox])
        self.set_input("number_input", "Area Av at each level (mm2)", 21.0)
        self.set_input("number_input", "Vertical spacing s (mm)", 800.0)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            checks = checks.set_index("Check")
            self.assertEqual(checks.loc["Horizontal reinforcement in unreinforced wall", "Status"], "INFO")
            self.assertIn("800 mm", checks.loc["Horizontal reinforcement in unreinforced wall", "Result"])
            for title in ("Horizontal reinforcement spacing", "Maximum horizontal reinforcement",
                          "Horizontal reinforcement continuity and anchorage"):
                self.assertNotIn(title, checks.index)
            self.assertNotIn("Vs not credited", checks.loc["Diagonal shear", "Result"])

    def test_tie_arrangement_checkbox_names_the_review_item(self):
        """F-070: the checkbox confirms the 12.2.6 / 13.2.6 arrangement review item."""
        label = "Compression-steel tie arrangement confirmed: every bar laterally supported, hooks and placement"
        self.assertTrue(control(self.app, "checkbox", label).disabled)
        self.set_cases([case_row("C")])
        self.set_input("checkbox", "Credit tied compression reinforcement", True)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Compression-reinforcement tie arrangement", "Status"], "BLOCKED")
        self.set_input("checkbox", label, True)
        checks = table(self.app, "Check", "Category", "Clause").set_index("Check")
        self.assertEqual(checks.loc["Compression-reinforcement tie arrangement", "Status"], "PASS")

    def test_terminated_bars_get_the_cut_off_checks(self):
        """G7 (A5, OP8, ER-9; register I-20). PR #1 gave UNSUPPORTED for every wall with terminated bars.

        Default sidebar wall (5000 x 5000 x 190, 5-15M at e = 100, d = 4900 mm), case P 200 / M 50 / V 20 kN.
        12.4.8.4 / 13.4.8.4: ld + max(d, 12 db) = 411.44 + max(4900, 192) = 5311.44 mm, ld = 1.15 x 0.8 x 400
        x 200 / (40 x sqrt 20) in both editions. 10.15.1.2 / 11.15.1.2: review item, BLOCKED until ticked.
        12.4.8.5 a), S304-14: dv = 4000, Mf/(Vf dv) = 50e6 / (20e3 x 4000) = 0.625, vm = 0.16 x 1.375 x
        sqrt 7.5 = 0.6025 MPa, so Vm >= 0.6 x 0.6025 x 190 x 4000 = 274.7 kN for any Pd >= 0 and 2/3 Vr >=
        2/3 x min(274.7, Vr,max 499.5) = 183.2 kN >= Vf = 20 kN: PASS. 12.4.8.5 b) / 13.4.8.5 b) (G7 review):
        no spacing limit is printed without horizontal steel; with one 15M bond-beam bar at s = 200, s <=
        d/(8 beta_b) at beta_b = 0.5: S304-14 d = (2500 + 3700 + 4900) / 3 = 3700 mm (centroid of the tension
        steel, 2.3): 3700/(8 x 0.5) = 925 mm; S304:24 d = 4900 mm (extreme layer, 3.2; final review):
        4900/(8 x 0.5) = 1225 mm. 12.4.8.3 / 13.4.8.3: the extension starts blank (INCOMPLETE); 4900 mm =
        max(d 4900, 12 db 192) passes.
        """
        minimum = ("Minimum vertical reinforcement continues over the wall height (loadbearing) or between "
                   "lateral supports (non-loadbearing)")
        embedment = "Embedment of continuing bars past the point where the cut-off bars are no longer needed (mm)"
        ratio = "Cut-off area ratio beta_b"
        extension = "Available extension past flexural cutoff (mm)"
        self.set_cases([case_row("C")])
        self.assertTrue(control(self.app, "checkbox", minimum).disabled)
        self.assertTrue(control(self.app, "number_input", embedment).disabled)
        self.assertTrue(control(self.app, "number_input", ratio).disabled)
        self.assertTrue(control(self.app, "number_input", extension).disabled)
        self.assertIsNone(control(self.app, "number_input", extension).value)
        self.set_input("checkbox", "Vertical bars continuous over wall height", False)
        self.assertFalse(control(self.app, "checkbox", minimum).disabled)
        self.assertFalse(control(self.app, "number_input", embedment).disabled)
        self.assertFalse(control(self.app, "number_input", extension).disabled)
        for trace in tables(self.app, "variable", "value", "equation"):
            self.assertAlmostEqual(float(trace.set_index("variable").loc["continuing-bar embedment", "value"]),
                                   5311.44, delta=0.01)
        editions = []
        for checks in tables(self.app, "Check", "Category", "Clause"):
            checks = checks.set_index("Check")
            cut_off = checks.loc["Bar cut-off in a tension zone"]
            editions.append(cut_off["Clause"])
            self.assertEqual(checks.loc["Minimum vertical reinforcement continuity", "Status"], "BLOCKED")
            self.assertEqual(checks.loc["Embedment of continuing vertical bars", "Status"], "INCOMPLETE")
            self.assertEqual(checks.loc["Vertical-bar continuity or termination extension", "Status"], "INCOMPLETE")
            self.assertIn("no horizontal steel is credited", cut_off["Result"])
            self.assertNotIn("d/(8 beta_b)", cut_off["Result"])
            if cut_off["Clause"] == "12.4.8.5":
                self.assertEqual(cut_off["Status"], "PASS")
        self.assertEqual(sorted(editions), ["12.4.8.5", "13.4.8.5"])
        self.set_input("number_input", embedment, 5400.0)
        self.set_input("number_input", extension, 4900.0)
        self.set_input("checkbox", minimum, True)
        self.set_input("number_input", ratio, 0.5)
        self.set_input("selectbox", "Horizontal reinforcement type", "Bond beam bars")
        self.set_input("selectbox", "Bond-beam bar size", "15M")
        self.set_input("selectbox", "Bond-beam bar end anchorage", "Mechanical anchorage developing fy")
        self.set_input("checkbox", "Horizontal reinforcement continuous along wall and at top", True)
        self.set_input("number_input", "Area Av at each level (mm2)", 200.0)
        for checks in tables(self.app, "Check", "Category", "Clause"):
            checks = checks.set_index("Check")
            self.assertEqual(checks.loc["Minimum vertical reinforcement continuity", "Status"], "PASS")
            self.assertEqual(checks.loc["Embedment of continuing vertical bars", "Status"], "PASS")
            self.assertEqual(checks.loc["Vertical-bar continuity or termination extension", "Status"], "PASS")
            cut_off = checks.loc["Bar cut-off in a tension zone"]
            limit = {"12.4.8.5": "3700/(8 x 0.50) = 925 mm", "13.4.8.5": "4900/(8 x 0.50) = 1225 mm"}[cut_off["Clause"]]
            self.assertIn("s = 200 mm <= d/(8 beta_b) = " + limit, cut_off["Result"])

    def test_streamlit_floor_guard_stops_below_the_pin(self):
        import streamlit_app
        self.assertEqual(streamlit_app.STREAMLIT_FLOOR, STREAMLIT_FLOOR)
        self.assertEqual(streamlit_app.streamlit_version("1.61.1"), (1, 61, 1))
        self.assertEqual(streamlit_app.streamlit_version("1.62.0rc1"), (1, 62, 0))
        self.assertLess(streamlit_app.streamlit_version("1.45.1"), STREAMLIT_FLOOR)
        original = streamlit.__version__
        try:
            streamlit.__version__ = "1.45.1"
            old = AppTest.from_file(APP).run(timeout=40)
        finally:
            streamlit.__version__ = original
        self.assertFalse(old.exception)
        self.assertTrue(any("1.61.1" in e.value and "1.45.1" in e.value for e in old.error))
        self.assertFalse(old.dataframe)
        self.assertFalse(old.number_input)


if __name__ == "__main__":
    unittest.main()
