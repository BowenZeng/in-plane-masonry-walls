"""User-visible regression checks; run with the declared app dependencies."""

import json
from pathlib import Path
import unittest

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None


def control(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


@unittest.skipIf(AppTest is None, "Install requirements.txt to run UI checks")
class StreamlitRegressionTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "streamlit_app.py")).run(timeout=30)

    def run_app(self):
        self.app.run(timeout=30)
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.error)

    def test_clean_layout_keeps_source_chart_checks_trace_and_exports(self):
        app = self.app
        self.assertFalse(app.exception)
        self.assertFalse(app.warning)
        self.assertFalse(app.metric)
        self.assertEqual(app.get("link_button")[0].proto.url, "https://github.com/BowenZeng/in-plane-masonry-walls")
        self.assertNotIn("Shear branch details", [h.value for h in app.subheader])
        self.assertNotIn("What changes between editions", [e.label for e in app.expander])
        self.assertEqual(len(app.get("vega_lite_chart")), 1)
        self.assertEqual(len(app.get("download_button")), 3)
        self.assertIn("Technical calculation trace", [e.label for e in app.expander])

    def test_build_caption_names_the_audit_release(self):
        # docs/audit-2026-12-03.md: the 3 December 2026 audit fixes shipped as build 2026-12-03.01; the
        # build with the S304:24 June 2025 errata applied (8.10.2.3, new PDF p63) is 2026-12-03.02.
        captions = [c.value for c in self.app.caption]
        self.assertIn("Build 2026-12-03.02", captions)
        self.assertNotIn("Build 2026-12-03.01", captions)

    def test_caption_names_the_s304_24_print(self):
        # The S304:24 side follows the current print: the April 2024 edition with the June 2025 errata
        # built in. The page says so under the title, in these words.
        captions = [c.value for c in self.app.caption]
        self.assertIn("Standards: CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata).", captions)

    def test_uplift_is_visible_inside_chart_domain(self):
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(-1000.0)
        self.run_app()
        chart = json.loads(self.app.get("vega_lite_chart")[0].proto.spec)
        domain = chart["layer"][0]["encoding"]["y"]["scale"]["domain"]
        self.assertLess(domain[0], -1000.0)
        self.assertGreater(domain[1], 0.0)

    def test_switching_horizontal_steel_to_none_clears_engine_credit(self):
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(200.0)
        self.run_app()
        control(self.app, "selectbox", "Horizontal reinforcement type").select("None")
        self.run_app()
        trace = self.app.dataframe[4].value.set_index("Variable")
        self.assertEqual(float(trace.loc["Vs", "Value"]), 0.0)

    def test_all_supported_wall_type_transitions_render(self):
        for wall_type in ("Unreinforced masonry", "Partially grouted reinforced masonry", "Fully grouted reinforced masonry"):
            control(self.app, "selectbox", "Wall type").select(wall_type)
            self.run_app()
            self.assertEqual(len(self.app.dataframe), 6)

    def test_oop_values_remain_specific_to_their_edition(self):
        control(self.app, "checkbox", "Linked OOP wall result supplied").set_value(True)
        self.run_app()
        control(self.app, "number_input", "S304-14 OOP utilization").set_value(0.10)
        control(self.app, "number_input", "S304:24 OOP utilization").set_value(0.30)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition, expected in (("S304-14", 0.10), ("S304:24", 0.30)):
            combined = frame.loc["Combined in-plane plus OOP utilization", edition]
            pm = frame.loc["P-M utilization", edition]
            self.assertAlmostEqual(combined - pm, expected)

    def test_seismic_basis_is_required_and_reaches_its_own_edition(self):
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Seismic applicability not stated", "Status"], "BLOCKED")
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(0.40)
        control(self.app, "selectbox", "S304:24: Seismic Category").select("SC2")
        self.run_app()
        s14 = self.app.dataframe[1].value.set_index("Check")
        s24 = self.app.dataframe[2].value.set_index("Check")
        self.assertEqual(s14.loc["Seismic limitation on unreinforced masonry", "Status"], "BLOCKED")
        self.assertEqual(s24.loc["Seismic limitation on unreinforced masonry", "Status"], "PASS")
        self.assertNotIn("Seismic applicability not stated", s14.index)
        self.assertNotIn("Seismic applicability not stated", s24.index)

    def test_tie_location_and_construction_confirmations_reach_engine(self):
        control(self.app, "checkbox", "Credit tied compression reinforcement").set_value(True)
        self.run_app()
        control(self.app, "number_input", "Tie diameter (mm)").set_value(6.0)
        control(self.app, "number_input", "Tie spacing (mm)").set_value(150.0)
        control(self.app, "checkbox", "Tie hooks, placement, and lateral support of bars confirmed").set_value(True)
        control(self.app, "checkbox", "Ties placed in mortar joints (not in grout)").set_value(True)
        control(self.app, "checkbox", "No toothed joints in this shear wall").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            # 6 mm > min(10 / 2, 5) = 5 mm (12.1.4 / 13.1.4).
            self.assertEqual(checks.loc["Tie location (mortar joint or grout)", "Status"], "BLOCKED")
            self.assertEqual(checks.loc["Toothed joints in shear wall", "Status"], "PASS")

    def test_semi_solid_units_reach_engine(self):
        # A3: S304-14 2.2 / S304:24 3.1; Table 4 dagger note; 7.10.2.1 / 8.10.2.1.
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        control(self.app, "selectbox", "Unreinforced section condition").select("Semi-solid units (full mortar bedding)")
        self.run_app()
        control(self.app, "number_input", "Semi-solid unit net-area fraction").set_value(0.80)
        self.run_app()
        for index in (4, 5):
            trace = self.app.dataframe[index].value.set_index("Variable")
            self.assertAlmostEqual(float(trace.loc["gamma_g", "Value"]), 0.5)
            self.assertAlmostEqual(float(trace.loc["Ae", "Value"]), 0.80 * 5000 * 190)

    def test_flashing_friction_option_needs_mu_and_sets_zero_ft(self):
        # A4: 5.2.1(a) / 6.2.1(a); Notes to 7.10.5.1 / 8.10.5 and 10.10.5 / 11.10.5.
        control(self.app, "selectbox", "Sliding surface roughness").select("Flashing at this joint - enter mu")
        self.app.run(timeout=30)
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        control(self.app, "number_input", "Friction coefficient mu at the flashing").set_value(0.4)
        self.run_app()
        for index in (4, 5):
            trace = self.app.dataframe[index].value.set_index("Variable")
            self.assertEqual(float(trace.loc["ft", "Value"]), 0.0)

    def test_unreinforced_base_dowels_reach_sliding(self):
        # B3: 7.10.5.1 / 8.10.5 (C = Pd + phi_s As fy of developed dowels).
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        control(self.app, "number_input", "Unreinforced wall: base dowels crossing the support joint").set_value(2)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Unreinforced-wall base dowels", "Status"], "PASS")

    def test_uncracked_area_defaults_to_computed_value(self):
        # A6: Auc from the section state unless the designer enters a value.
        control(self.app, "selectbox", "Sliding plane").select("Between masonry courses")
        self.run_app()
        for index in (4, 5):
            trace = self.app.dataframe[index].value.set_index("Variable")
            self.assertIn("computed", trace.loc["Auc", "Basis"])

    def test_unreinforced_running_bond_wire_is_information_only(self):
        # B2/C2: 7.1.1 Note / 8.1.1 Note; no 10.15 / 11.15 limits on an unreinforced wall.
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Joint reinforcement")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(21.0)
        control(self.app, "number_input", "Vertical spacing s (mm)").set_value(800.0)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Horizontal reinforcement in unreinforced wall", "Status"], "WARNING")
            self.assertNotIn("Horizontal reinforcement spacing", checks.index)

    def test_axial_overload_with_oop_input_does_not_crash(self):
        control(self.app, "checkbox", "Linked OOP wall result supplied").set_value(True)
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(10000.0)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Maximum compression resistance", "Status"], "BLOCKED")

    def test_uplift_shows_zero_pd_in_diagonal_shear(self):
        # Pd is the axial compressive load on the section (S304-14 10.10.2.1;
        # S304:24 3.2): 0 in diagonal shear under net uplift.
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(-50.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertEqual(frame.loc["Pd used in diagonal shear", edition], 0.0)
            self.assertGreater(frame.loc["Shear dead-load compression Pd", edition], 0.0)

    def test_shear_steel_anchorage_names_the_permitted_means(self):
        # 12.4.11.2 / 13.4.11.2: hook (15M and smaller) or mechanical anchorage.
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(300.0)
        control(self.app, "selectbox", "Bond-beam bar size").select("20M")
        control(
            self.app,
            "checkbox",
            "Horizontal reinforcement anchored at both wall ends (hook around end bar or mechanical anchorage)",
        ).set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Horizontal shear-reinforcement anchorage", "Status"], "PASS")
            self.assertEqual(checks.loc["Anchorage means for bond-beam bars larger than 15M", "Status"], "WARNING")

    def test_epoxy_bond_beam_bars_reach_engine(self):
        # A7: k2 = 1.5 for a 15M bond-beam bar in a 100 mm cell (12.4.2.5(b) /
        # 13.4.2.5 b)): ld = 617 mm instead of 411 mm.
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(200.0)
        # The UI default bond-beam bar is 10M; the hand value above is for 15M.
        control(self.app, "selectbox", "Bond-beam bar size").select("15M")
        control(self.app, "checkbox", "Bond-beam bars are epoxy coated").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertIn("required = 617 mm", checks.loc["Bond-beam-bar development", "Result"])

    def test_credited_tied_steel_needs_the_compression_lap(self):
        # A8: 15M Class A lap 450 mm >= tension lap 411 mm but < compression lap
        # 0.073 x 400 x 16 = 467 mm (12.5.5.1 / 13.5.5.1).
        control(self.app, "checkbox", "Credit tied compression reinforcement").set_value(True)
        self.run_app()
        control(self.app, "number_input", "Tie spacing (mm)").set_value(150.0)
        control(self.app, "checkbox", "Tie hooks, placement, and lateral support of bars confirmed").set_value(True)
        control(self.app, "checkbox", "Vertical tension lap splice present").set_value(True)
        self.run_app()
        control(self.app, "selectbox", "Splice class").select("A")
        control(self.app, "number_input", "Provided lap length (mm)").set_value(450.0)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Class A tension lap splice", "Status"], "PASS")
            self.assertEqual(checks.loc["Compression lap splice", "Status"], "BLOCKED")

    def test_joint_wire_fy_above_485_is_blocked(self):
        # A9: S304-14 5.5 / S304:24 6.5 (CSA G30.3, 485 MPa).
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Joint reinforcement")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(21.0)
        control(self.app, "number_input", "Horizontal steel fy (MPa)").set_value(600.0)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Joint-reinforcement yield strength", "Status"], "BLOCKED")

    def test_joint_wire_class_b_lap_is_computed(self):
        # A10: deformed wire 390 mm, smooth wire 780 mm (10.15.3 / 11.15.3,
        # 12.5.4.2 / 13.5.4.2, f'gr = 10 MPa for Type S mortar).
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Joint reinforcement")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(21.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertEqual(frame.loc["Required joint-wire lap (Class B)", edition], 390.0)
        control(self.app, "checkbox", "Joint wire is deformed (knurled)").set_value(False)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertEqual(frame.loc["Required joint-wire lap (Class B)", edition], 780.0)

    def test_developed_bars_at_sliding_plane_follow_bar_count(self):
        # B5: C = Pd + phi_s As fy of the vertical bars developed on both sides
        # of the sliding plane (S304-14 10.10.5.1, PDF p81-82; S304:24 11.10.5.1
        # and symbol C, p98 / p34). The UI default is every bar, not min(5, n).
        # Default wall: self-weight = 5 x 5 x 0.19 m3 x (0.56 x 2100 + 0.44 x 2350)
        # kg/m3 x 9.81 = 102.980 kN; Pd = 0.9 (150 + 102.980) = 227.682 kN.
        # 10-15M: phi_s As fy = 0.85 x 10 x 200 x 400 = 680.000 kN, C = 907.682 kN.
        # S304-14: Vr = phi_m mu C = 0.6 x 1.0 x 907.682 = 544.609 kN.
        # S304:24: Vr = mu C = 907.682 kN.
        bars = control(self.app, "number_input", "Developed vertical bars at sliding plane")
        self.assertEqual(bars.value, 5)
        control(self.app, "number_input", "Number of bars").set_value(10)
        self.run_app()
        self.assertEqual(control(self.app, "number_input", "Developed vertical bars at sliding plane").value, 10)
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304-14"], 544.609, places=2)
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304:24"], 907.682, places=2)
        # The designer can still lower it; 3 bars: C = 227.682 + 204 = 431.682 kN.
        control(self.app, "number_input", "Developed vertical bars at sliding plane").set_value(3)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304-14"], 0.6 * 431.682, places=2)
        # A new bar count starts again at that count.
        control(self.app, "number_input", "Number of bars").set_value(7)
        self.run_app()
        self.assertEqual(control(self.app, "number_input", "Developed vertical bars at sliding plane").value, 7)

    def test_comparison_table_shows_hidden_shear_and_sliding_values(self):
        # C3, default wall (5000 x 5000 x 190 fully grouted, 15 MPa Type S, 5-15M,
        # Pf 200, Mf 1000, Vf 200, no horizontal steel, Pd = 227.682 kN, see B5).
        # dv = 0.8 x 5000 = 4000 mm; f'm = 7.5 (S304-14) / 9.0 MPa (S304:24), Table 4.
        # S304-14 10.10.2.1 (p80): Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 = 499.523 kN.
        # 10.10.2.3 (p81): Mf/(Vf dv) = 1.25 -> 1.0, vm = 0.16 x 1 x sqrt(7.5) = 0.43818 MPa.
        # Vm = 0.6 (0.43818 x 190 x 4000 + 0.25 x 227682) = 233.962 kN = Vr (no steel).
        # S304:24 11.10.2.1 (p95): Vr,max = 0.25 x 0.6 x 9 x 190 x 4000 = 1026.000 kN.
        # 11.10.2.7 (p97): Av,min = 0.35 t s / fy needs horizontal steel (its spacing s); the default
        # wall has none, so the row is blank (see the Av,min test below).
        # 11.10.2.5 c) (p96): bars at 1200 mm, 200 < 0.002 x 190 x 1200 = 456 mm2,
        # so d) does not apply: beta = 230 / (1000 + 1.4 x 4000) = 0.0348485, and
        # Vm = 0.6 x 0.0348485 x 3 x 190 x 4000 = 47.673 kN (simplified).
        # 11.10.2.6 (p96-97): eps_x = (1000e6/4000 + 200e3 - 0.5 x 200e3) / (2 x 200000
        # x 600) = 0.00145833 (bars at 2500, 3700, 4900 within 0.5 lw of the tension
        # face); ze = 1.4 x 4000 = 5600; beta = 0.40 / 3.1875 x 1300 / 6600 = 0.0247178;
        # Vm = 0.6 x 0.0247178 x 3 x 190 x 4000 = 33.814 kN (general).
        # Sliding, base joint, mu = 1.0, C = Pd + phi_s As fy:
        # S304-14 (10.10.5.1): As = (200000 / 0.6 - 227682) / (0.85 x 400) = 310.74 mm2;
        # S304:24 (11.10.5.1): 200000 / 1.0 < 227682, so 0.
        frame = self.app.dataframe[0].value.set_index("Quantity")
        expected = {
            "Maximum shear resistance Vr,max": (499.523, 1026.000),
            "Masonry shear strength vm": (0.43818, None),
            "S304:24 simplified-method Vr (11.10.2.5)": (None, 47.673),
            "S304:24 general-method Vr (11.10.2.6)": (None, 33.814),
            "S304:24 minimum shear reinforcement Av,min (11.10.2.7)": (None, None),
            "Vr without horizontal steel": (233.962, 33.814),
            "Required developed dowel area for sliding": (310.74, 0.0),
            "Developed vertical steel (or dowels) crossing sliding plane": (1000.0, 1000.0),
        }
        for quantity, values in expected.items():
            for edition, value in zip(("S304-14", "S304:24"), values):
                shown = frame.loc[quantity, edition]
                if value is None:
                    self.assertTrue(shown != shown, (quantity, edition, shown))  # NaN
                else:
                    self.assertAlmostEqual(shown, value, delta=0.01, msg=(quantity, edition))
        # Auc is computed only for the between-course plane.
        self.assertTrue(frame.loc["Computed uncracked area Auc", "S304-14"] != frame.loc["Computed uncracked area Auc", "S304-14"])

    def test_terminated_bars_need_the_cutoff_rules(self):
        # A5: continuing 15M bars need ld + max(d, 12 db) = 411.44 + 4900 =
        # 5311.44 mm (12.4.8.4 / 13.4.8.4); the minimum vertical steel must be
        # confirmed continuous (10.15.1.2 / 11.15.1.2); with no horizontal steel
        # Vf = 200 kN > 2/3 Vr (S304-14: 2/3 x 233.96 = 155.97 kN), so the
        # cut-off fails 12.4.8.5 / 13.4.8.5.
        control(self.app, "checkbox", "Vertical bars continuous over wall height").set_value(False)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Required continuing-bar embedment", edition], 5311.44, delta=0.01)
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Continuity of minimum vertical reinforcement", "Status"], "BLOCKED")
            self.assertEqual(checks.loc["Embedment of continuing vertical bars", "Status"], "BLOCKED")
            self.assertEqual(checks.loc["Bar cut-off in a tension zone", "Status"], "BLOCKED")
        control(
            self.app,
            "number_input",
            "Embedment of continuing bars past the point where the cut-off bars are no longer needed (mm)",
        ).set_value(5400.0)
        control(
            self.app,
            "checkbox",
            "Minimum vertical reinforcement continues over the wall height (loadbearing) or between lateral supports (non-loadbearing)",
        ).set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Continuity of minimum vertical reinforcement", "Status"], "PASS")
            self.assertEqual(checks.loc["Embedment of continuing vertical bars", "Status"], "PASS")

    def test_cut_off_bars_in_a_seismic_wall_need_the_continuing_bar_confirmation(self):
        # Review 2026-12-03. S304-14 16.4.5.3 (p117) / S304:24 17.4.5.3 (p136): only the vertical
        # seismic reinforcement must be continuous; other bars may be cut off under 12.4.8 /
        # 13.4.8. The app cannot tell which bars continue, so it blocks until the designer ticks
        # that the continuing bars alone meet the seismic ratios and spacing.
        control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(0.40)
        control(self.app, "selectbox", "S304:24: Seismic Category").select("SC3")
        control(self.app, "checkbox", "Vertical bars continuous over wall height").set_value(False)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Seismic vertical reinforcement continuity", "Status"], "BLOCKED")
        control(
            self.app,
            "checkbox",
            "Bars that continue over the full height meet the seismic minimum ratios and spacing",
        ).set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Seismic vertical reinforcement continuity", "Status"], "PASS")

    # Display rows and greyed-out inputs (review of 2026-12-03).

    def test_simplified_route_row_is_blank_under_net_axial_tension(self):
        # S304:24 11.10.2.4 (p96): the simplified method shall not be used for walls under
        # significant axial tension; the engine uses the general method for any net tension.
        # Wall: 3000 x 3000 x 190 fully grouted, 15 MPa Type S (f'm = 9 MPa), 8-15M at 400 mm,
        # Pf = -100 kN, Mf = 246.2 kN-m, Vf = 171 kN, no horizontal steel. dv = 2400 mm.
        # General (11.10.2.6, p96-97): Mf >= Vf dv = 410.4 kN-m; eps_x = (171000 + 171000 + 50000)
        # / (2 x 200000 x 800) = 0.001225 (4 bars within 0.5 lw of the tension face); face stress
        # -100000 / 570000 + 246.2e6 / 285e6 = +0.69 MPa, not cracked, not doubled; zs = 400 mm
        # (200 >= 0.002 x 190 x 400 = 152 mm2), ze = 1.4 x 400 = 560 mm;
        # beta = 0.40 / 2.8375 x 1300 / 1560 = 0.117474; Vm = 0.6 x 0.117474 x 3 x 190 x 2400
        # = 96.42 kN. Simplified (11.10.2.5 d)): beta = 230 / 1560, Vm = 121.02 kN: not permitted here.
        control(self.app, "number_input", "Length lw (mm)").set_value(3000.0)
        control(self.app, "number_input", "Height hw (mm)").set_value(3000.0)
        control(self.app, "number_input", "Number of bars").set_value(8)
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(-100.0)
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(246.2)
        control(self.app, "number_input", "In-plane shear Vf (kN)").set_value(171.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        shown = frame.loc["S304:24 simplified-method Vr (11.10.2.5)", "S304:24"]
        self.assertTrue(shown != shown, shown)  # NaN: blank
        self.assertAlmostEqual(frame.loc["S304:24 general-method Vr (11.10.2.6)", "S304:24"], 96.42, delta=0.01)
        self.assertAlmostEqual(frame.loc["Diagonal shear resistance Vr", "S304:24"], 96.42, delta=0.01)
        # In compression the simplified route is permitted and shown again (beta does not depend on Pf).
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(100.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["S304:24 simplified-method Vr (11.10.2.5)", "S304:24"], 121.02, delta=0.01)

    def test_av_min_row_only_for_fully_grouted_walls_with_horizontal_steel(self):
        # S304:24 11.10.2.7 (p97), "for fully-grouted walls": Av = 0.35 t s / fy.
        quantity = "S304:24 minimum shear reinforcement Av,min (11.10.2.7)"
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertTrue(frame.loc[quantity, "S304:24"] != frame.loc[quantity, "S304:24"])  # no horizontal steel
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(200.0)
        control(self.app, "number_input", "Vertical spacing s (mm)").set_value(400.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        # 0.35 x 190 x 400 / 400 = 66.5 mm2.
        self.assertAlmostEqual(frame.loc[quantity, "S304:24"], 66.5, delta=0.001)
        self.assertTrue(frame.loc[quantity, "S304-14"] != frame.loc[quantity, "S304-14"])
        control(self.app, "selectbox", "Wall type").select("Partially grouted reinforced masonry")
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertTrue(frame.loc[quantity, "S304:24"] != frame.loc[quantity, "S304:24"])  # 11.10.2.7 does not apply

    def test_face_shell_stays_editable_with_joint_reinforcement(self):
        # The joint-wire Class B lap takes the wire cover from tf (dcs = tf/2; S304-14 12.4.2.3 p99,
        # 12.5.4.2 p105, 10.15.3 p85; S304:24 13.4.2.3 p115, 13.5.4.2 p122, 11.15.3 p102), also in a
        # fully grouted wall. The input must not be greyed out while it sets a result.
        label = "Effective face-shell thickness tf (mm)"
        self.assertTrue(control(self.app, "number_input", label).disabled)  # fully grouted, no wire: unused
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Joint reinforcement")
        self.run_app()
        self.assertFalse(control(self.app, "number_input", label).disabled)
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(21.0)
        control(self.app, "number_input", "Joint-wire diameter (mm)").set_value(5.0)
        control(self.app, "number_input", "Horizontal steel fy (MPa)").set_value(485.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        # tf = 36.2 mm: dcs = 18.1 mm, capped at 2.5 db = 12.5 mm; Ab = 19.635 mm2;
        # ld = 1.15 x 0.8 x 485 x 19.635 / (12.5 x sqrt(10)) = 221.6 -> 300 mm; lap = 1.3 x 300 = 390 mm.
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Required joint-wire lap (Class B)", edition], 390.0, delta=0.01)
        control(self.app, "number_input", label).set_value(16.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        # tf = 16 mm: dcs = 8 mm; ld = 1.15 x 0.8 x 485 x 19.635 / (8 x sqrt(10)) = 346.3 mm; lap = 450.2 mm.
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Required joint-wire lap (Class B)", edition], 450.21, delta=0.01)
        self.assertFalse(control(self.app, "number_input", label).disabled)
        # No joint wire: tf is not used for a fully grouted wall, so it is greyed out again.
        control(self.app, "selectbox", "Horizontal reinforcement type").select("None")
        self.run_app()
        self.assertTrue(control(self.app, "number_input", label).disabled)

    def test_fy_is_editable_for_an_unreinforced_wall(self):
        # S304-14 7.10.5.1 (p57) / S304:24 8.10.5 (p64): C = Pd + phi_s As fy of developed dowels.
        # The "Required developed dowel area for sliding" row uses fy also with no dowels entered,
        # so fy must be editable. Hollow default wall: self-weight = 5 x 5 x 0.19 x 0.56 x 2100 x
        # 9.81 / 1000 = 54.799 kN; Pd = 0.9 (150 + 54.799) = 184.319 kN; Vf = 200 kN, mu = 1.0.
        # fy = 300: S304-14 (200000 / 0.6 - 184319) / (0.85 x 300) = 584.37 mm2;
        # S304:24 (200000 - 184319) / (0.85 x 300) = 61.49 mm2. fy = 400: 438.28 and 46.12 mm2.
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        fy = control(self.app, "number_input", "Steel yield strength fy (MPa)")
        self.assertFalse(fy.disabled)
        quantity = "Required developed dowel area for sliding"
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc[quantity, "S304-14"], 438.28, delta=0.01)
        self.assertAlmostEqual(frame.loc[quantity, "S304:24"], 46.12, delta=0.01)
        fy.set_value(300.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc[quantity, "S304-14"], 584.37, delta=0.01)
        self.assertAlmostEqual(frame.loc[quantity, "S304:24"], 61.49, delta=0.01)

    # Wiring checks found by verification/mutation_test.py (UI-01, UI-04, UI-09, UI-11): each
    # sidebar value must change the engine result it feeds.

    def test_toothed_joints_block_until_confirmed(self):
        # S304-14 7.1.4 / 10.1.3; S304:24 8.1.4 / 11.1.3: toothed joints shall not be used in shear
        # walls. Unticked (the default), the confirmation blocks in both editions.
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Toothed joints in shear wall", "Status"], "BLOCKED")

    def test_flashing_mu_reaches_sliding_resistance(self):
        # A4: Notes to 10.10.5 / 11.10.5 (mu from the flashing material). Default wall, base joint,
        # 5-15M developed: C = Pd + phi_s As fy = 227.682 + 0.85 x 5 x 200 x 400 / 1000 = 567.682 kN.
        # mu = 0.4: S304-14 Vr = phi_m mu C = 0.6 x 0.4 x 567.682 = 136.244 kN (10.10.5.1);
        # S304:24 Vr = mu C = 0.4 x 567.682 = 227.073 kN (11.10.5.1, printed without phi_m).
        control(self.app, "selectbox", "Sliding surface roughness").select("Flashing at this joint - enter mu")
        self.app.run(timeout=30)
        control(self.app, "number_input", "Friction coefficient mu at the flashing").set_value(0.4)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304-14"], 136.244, places=2)
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304:24"], 227.073, places=2)

    def test_blank_auc_uses_the_computed_area_not_half_ae(self):
        # A6: hollow unreinforced 5000 x 5000 x 190 wall between courses, Pf = 200 kN, Mf = 0:
        # Mf = 0 <= (phi_m ft + P/A) S, so the section is uncracked and Auc = Ae
        # = 2 x 36.2 x 5000 = 362 000 mm2 (7.2.4 / 8.2.4; 7.10.5.1 / 8.10.5), not 0.5 Ae = 181 000.
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()
        control(self.app, "selectbox", "Sliding plane").select("Between masonry courses")
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(0.0)
        self.run_app()
        for index in (4, 5):
            trace = self.app.dataframe[index].value.set_index("Variable")
            self.assertAlmostEqual(float(trace.loc["Auc", "Value"]), 362000.0)

    def test_provided_joint_wire_lap_reaches_the_lap_check(self):
        # A10: Class B lap = max(300, 1.3 ld) = 390 mm for 3.65 mm deformed wire, Type S (12.5.4.2 /
        # 13.5.4.2). A 350 mm lap is short. Default wall, Vf = 200 kN: S304-14 Vr without horizontal
        # steel = 233.96 kN >= Vf, so the wire is not required (10.15.1.4) and the short lap is a
        # warning; S304:24 Vr without it = 33.81 kN < Vf, so it is required and the lap blocks.
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Joint reinforcement")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(21.0)
        control(self.app, "number_input", "Provided joint-wire lap (mm)").set_value(350.0)
        self.run_app()
        s14 = self.app.dataframe[1].value.set_index("Check")
        s24 = self.app.dataframe[2].value.set_index("Check")
        self.assertEqual(s14.loc["Joint-reinforcement Class B lap", "Status"], "WARNING")
        self.assertEqual(s24.loc["Joint-reinforcement Class B lap", "Status"], "BLOCKED")

    # Wiring checks from the review of 2026-12-03: four inputs that change a result, three
    # confirmation ticks and two comparison rows had no UI test. Hand values from the clause text.

    def unreinforced_default_wall(self):
        # Hollow 5000 x 5000 x 190, 15 MPa units, Type S: tf = 36.2 mm, Ae = 2 x 36.2 x 5000
        # = 362 000 mm2, S = 72.4 x 5000^2 / 6 = 301.667e6 mm3, ft = 0.4 MPa (Table 5).
        control(self.app, "selectbox", "Wall type").select("Unreinforced masonry")
        self.run_app()

    def test_flashing_tick_sets_zero_tension_in_flexure(self):
        # S304-14 5.2.1(a) (p47) / S304:24 6.2.1(a) (p54): ft = 0 where flashings go through the wall.
        # Pf = 50 kN, Mf = 30 kN-m. No flashing (7.2.4 / 8.2.4): Mr = (phi_m ft + Pf/Ae) S
        # = (0.6 x 0.4 + 50000 / 362000) x 301.667e6 = 114.07 kN-m.
        # With flashing: uncracked limit (Pf/Ae) S = 41.67 kN-m; the cracked section is limited by
        # e = 0.33 lw (7.2.1 Note 2, p50 / 8.2.1 Note 2, p57): Mr = 50 x 0.33 x 5.0 = 82.50 kN-m.
        self.unreinforced_default_wall()
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(50.0)
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(30.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Moment resistance Mr(Pf)", edition], 114.07, delta=0.01)
        control(self.app, "checkbox", "Flashing goes through the wall at the checked section").set_value(True)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Moment resistance Mr(Pf)", edition], 82.50, delta=0.01)
        for index in (4, 5):
            trace = self.app.dataframe[index].value.set_index("Variable")
            self.assertEqual(float(trace.loc["ft", "Value"]), 0.0)

    def test_entered_auc_fraction_reaches_sliding(self):
        # S304-14 7.10.5.1 (p57) / S304:24 8.10.5 (p64), between courses. Pf = 200 kN, Mf = 0:
        # uncracked, computed Auc = Ae = 362 000 mm2. Self-weight = 5 x 5 x 0.19 x 0.56 x 2100 x 9.81
        # / 1000 = 54.799 kN; Pd = 0.9 (150 + 54.799) = 184.319 kN. f'm = 10 MPa (S304-14) / 12 MPa
        # (S304:24), Table 4 hollow.
        # Blank: S304-14 0.16 x 0.6 x sqrt(10) x 362000 + 0.6 x 184319 = 109.90 + 110.59 = 220.49 kN;
        # S304:24 0.16 x 0.6 x sqrt(12) x 362000 + 184319 = 120.38 + 184.32 = 304.70 kN.
        # Auc/Ae = 0.2 (Auc = 72 400 mm2): S304-14 21.98 + 110.59 = 132.57 kN;
        # S304:24 24.08 + 184.32 = 208.40 kN.
        self.unreinforced_default_wall()
        control(self.app, "selectbox", "Sliding plane").select("Between masonry courses")
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(0.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304-14"], 220.49, delta=0.01)
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304:24"], 304.70, delta=0.01)
        control(self.app, "number_input", "Uncracked effective-area fraction Auc/Ae").set_value(0.2)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304-14"], 132.57, delta=0.01)
        self.assertAlmostEqual(frame.loc["Sliding shear resistance", "S304:24"], 208.40, delta=0.01)

    def test_computed_auc_row_shows_the_between_course_value(self):
        # A6 / C3 row "Computed uncracked area Auc" (7.10.5.1 / 8.10.5 with 7.2.4 / 8.2.4).
        # Pf = 50, Mf = 30: Mf <= (0.24 + 50000/362000) x 301.667e6 = 114.07 kN-m, uncracked:
        # Auc = Ae = 362 000 mm2.
        # Pf = 200, Mf = 300: uncracked limit (0.24 + 200000/362000) x 301.667e6 = 239.07 kN-m < 300,
        # cracked: e = 300/200 = 1.5 m, Auc = 3 (lw/2 - e) x 72.4 = 3 x 1000 x 72.4 = 217 200 mm2.
        self.unreinforced_default_wall()
        control(self.app, "selectbox", "Sliding plane").select("Between masonry courses")
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(50.0)
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(30.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Computed uncracked area Auc", edition], 362_000.0, delta=0.5)
        control(self.app, "number_input", "Axial load Pf (kN; compression +)").set_value(200.0)
        control(self.app, "number_input", "In-plane moment Mf (kN-m)").set_value(300.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        for edition in ("S304-14", "S304:24"):
            self.assertAlmostEqual(frame.loc["Computed uncracked area Auc", edition], 217_200.0, delta=0.5)

    def test_conventional_construction_tick_reaches_the_seismic_spacing_limit(self):
        # S304-14 16.4.5.3 (p117) / S304:24 17.4.5.3 (p136): s <= min(6(t + 10), 1200) = 1200 mm.
        # 16.5.2(a) (p118) / 17.5.2 a) (p136), Rd = 1.5: less than min(12(t + 10), 2400) = 2400 mm.
        # 4 bars, end bars 100 mm from the ends: s = (5000 - 200) / 3 = 1600 mm.
        control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(0.40)
        control(self.app, "selectbox", "S304:24: Seismic Category").select("SC3")
        control(self.app, "number_input", "Number of bars").set_value(4)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Seismic vertical reinforcement spacing", "Status"], "BLOCKED")
        control(self.app, "checkbox", "Conventional construction shear wall (Rd = 1.5)").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Seismic vertical reinforcement spacing", "Status"], "PASS")
            self.assertIn("= 2400 mm", checks.loc["Seismic vertical reinforcement spacing", "Result"])

    def test_cutoff_area_ratio_reaches_the_cutoff_check(self):
        # S304-14 12.4.8.5(b) (p102) / S304:24 13.4.8.5 b) (p118): s <= d / (8 beta_b), d = 4900 mm.
        # beta_b = 1.0: 4900 / 8 = 612 mm; beta_b = 0.5: 4900 / 4 = 1225 mm.
        control(self.app, "checkbox", "Vertical bars continuous over wall height").set_value(False)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertIn("4900/(8 x 1.00) = 612 mm", checks.loc["Bar cut-off in a tension zone", "Result"])
        control(self.app, "number_input", "Cut-off area ratio beta_b").set_value(0.5)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertIn("4900/(8 x 0.50) = 1225 mm", checks.loc["Bar cut-off in a tension zone", "Result"])

    def test_unreinforced_wall_blocks_until_not_combined_is_confirmed(self):
        # S304-14 4.5.3 (p40) / S304:24 5.5.3 (p46): unreinforced shear walls shall not be combined
        # with reinforced shear walls that share lateral load by rigidity.
        title = "Unreinforced shear wall not combined with reinforced shear walls"
        self.unreinforced_default_wall()
        control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(0.20)
        control(self.app, "selectbox", "S304:24: Seismic Category").select("SC1")
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc[title, "Status"], "BLOCKED")
        control(self.app, "checkbox", "Unreinforced wall does not share load with reinforced shear walls").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc[title, "Status"], "PASS")

    def test_lapped_bars_block_until_same_cell_is_confirmed(self):
        # S304-14 12.5.2.2 (p104) / S304:24 13.5.2.2 (p121): non-contact lapped bars in the same cell,
        # not farther apart than 1/5 of the required lap or 150 mm. 15M Class B lap = 1.3 x 411.44
        # = 535 mm; 535 / 5 = 107 mm.
        control(self.app, "checkbox", "Vertical tension lap splice present").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Lapped bars in the same cell", "Status"], "BLOCKED")
            self.assertIn("= 107 mm", checks.loc["Lapped bars in the same cell", "Result"])
        control(self.app, "checkbox", "Lapped bars in the same cell, within min(lap / 5, 150 mm)").set_value(True)
        self.run_app()
        for index in (1, 2):
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc["Lapped bars in the same cell", "Status"], "PASS")

    def test_seismic_wall_blocks_until_the_sfrs_rules_are_confirmed(self):
        # S304-14 16.3 to 16.11 (p115 on) / S304:24 17.3 to 17.11 (p133 on): the SFRS-type rules are
        # outside the app, so a wall above the seismic threshold blocks until they are confirmed.
        control(self.app, "number_input", "S304-14: IEFaSa(0.2)").set_value(0.40)
        control(self.app, "selectbox", "S304:24: Seismic Category").select("SC3")
        self.run_app()
        titles = {1: "Clause 16 SFRS requirements", 2: "Clause 17 SFRS requirements"}
        for index, title in titles.items():
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc[title, "Status"], "BLOCKED")
        control(self.app, "checkbox", "Clause 16 / 17 SFRS requirements checked separately").set_value(True)
        self.run_app()
        for index, title in titles.items():
            checks = self.app.dataframe[index].value.set_index("Check")
            self.assertEqual(checks.loc[title, "Status"], "PASS")

    def test_vr_without_horizontal_steel_row_on_a_wall_with_credited_steel(self):
        # C3 row "Vr without horizontal steel" must not be the full Vr. Default wall, 15M bond beams
        # (Av = 200 mm2) at 600 mm, anchored and continuous, Pf 200, Mf 1000, Vf = 300 kN,
        # Pd = 227.682 kN, dv = 4000 mm.
        # S304-14 10.10.2.3 (p81): Mf/(Vf dv) = 1000 / 1200 = 0.8333; vm = 0.16 (2 - 0.8333) sqrt(7.5)
        # = 0.51121 MPa; Vm = 0.6 (0.51121 x 190 x 4000 + 0.25 x 227682) = 267.26 kN.
        # 10.10.2.1 (p80): Vs = 0.6 x 0.85 x 200 x 400 x 4000 / 600 = 272.00 kN; Vm + Vs = 539.26
        # > Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 4000 = 499.52 kN, so Vr = 499.52 kN.
        # S304:24 11.10.2.6 (p96-97): Mf taken as Vf dv = 1200 kN-m; eps_x = (300000 + 300000 - 100000)
        # / (2 x 200000 x 600) = 0.00208333. Without the bond beams: ze = 1.4 x 4000 = 5600 mm,
        # beta = 0.40 / 4.125 x 1300 / 6600 = 0.0191001, Vm = 0.6 x 0.0191001 x 3 x 190 x 4000 = 26.13 kN.
        # With them (200 >= Av,min = 0.35 x 190 x 600 / 400 = 99.75 mm2): ze = 300 mm,
        # beta = 0.40 / 4.125 = 0.0969697, Vm = 132.65 kN; theta = 29 + 7000 eps_x = 43.583 deg;
        # Vs = 0.85 x 200 x 400 x 4000 / 600 x cot(43.583) = 476.33 kN; Vr = 608.98 kN (general, the lower).
        control(self.app, "selectbox", "Horizontal reinforcement type").select("Bond beam bars")
        self.run_app()
        control(self.app, "number_input", "Area Av at each level (mm2)").set_value(200.0)
        control(self.app, "number_input", "Vertical spacing s (mm)").set_value(600.0)
        control(self.app, "selectbox", "Bond-beam bar size").select("15M")
        control(
            self.app,
            "checkbox",
            "Horizontal reinforcement anchored at both wall ends (hook around end bar or mechanical anchorage)",
        ).set_value(True)
        control(self.app, "checkbox", "Horizontal reinforcement continuous along wall and at top").set_value(True)
        control(self.app, "number_input", "In-plane shear Vf (kN)").set_value(300.0)
        self.run_app()
        frame = self.app.dataframe[0].value.set_index("Quantity")
        self.assertAlmostEqual(frame.loc["Vr without horizontal steel", "S304-14"], 267.26, delta=0.01)
        self.assertAlmostEqual(frame.loc["Vr without horizontal steel", "S304:24"], 26.13, delta=0.01)
        self.assertAlmostEqual(frame.loc["Diagonal shear resistance Vr", "S304-14"], 499.52, delta=0.01)
        self.assertAlmostEqual(frame.loc["Diagonal shear resistance Vr", "S304:24"], 608.98, delta=0.01)


@unittest.skipIf(AppTest is None, "Install requirements.txt to run UI checks")
class ExportTests(unittest.TestCase):
    def test_comparison_csv_carries_the_c3_values(self):
        # C3: the comparison CSV is built from the same summary rows. Hand values as
        # in test_comparison_table_shows_hidden_shear_and_sliding_values (default
        # wall; S304-14 10.10.2.1, 10.10.5.1; S304:24 11.10.2.1, 11.10.2.5-11.10.2.7).
        import csv
        import io
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import in_plane_engine as engine
        import streamlit_app

        results = {
            edition: engine.calculate_wall(engine.WallInput(edition=edition))
            for edition in ("S304-14", "S304:24")
        }
        summary_csv = streamlit_app._downloads(results)[0].decode("utf-8")
        rows = {
            (row["Edition"], row["Quantity"]): row["Value"]
            for row in csv.DictReader(io.StringIO(summary_csv))
        }
        self.assertAlmostEqual(float(rows[("S304-14", "Maximum shear resistance Vr,max")]), 499.523, delta=0.001)
        self.assertAlmostEqual(float(rows[("S304:24", "Maximum shear resistance Vr,max")]), 1026.0, delta=0.001)
        self.assertAlmostEqual(float(rows[("S304:24", "S304:24 simplified-method Vr (11.10.2.5)")]), 47.673, delta=0.001)
        self.assertAlmostEqual(float(rows[("S304:24", "S304:24 general-method Vr (11.10.2.6)")]), 33.814, delta=0.001)
        # No horizontal steel on the default wall: no spacing s, so no Av,min (11.10.2.7).
        self.assertEqual(rows[("S304:24", "S304:24 minimum shear reinforcement Av,min (11.10.2.7)")], "")
        self.assertAlmostEqual(float(rows[("S304-14", "Required developed dowel area for sliding")]), 310.74, delta=0.01)
        self.assertEqual(rows[("S304-14", "S304:24 general-method Vr (11.10.2.6)")], "")
        # With 15M bond beams at 400 mm (fully grouted): Av,min = 0.35 x 190 x 400 / 400 = 66.5 mm2.
        steel = dict(
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=400.0,
        )
        with_steel = {
            edition: engine.calculate_wall(engine.WallInput(edition=edition, **steel))
            for edition in ("S304-14", "S304:24")
        }
        steel_rows = {
            (row["Edition"], row["Quantity"]): row["Value"]
            for row in csv.DictReader(io.StringIO(streamlit_app._downloads(with_steel)[0].decode("utf-8")))
        }
        self.assertAlmostEqual(float(steel_rows[("S304:24", "S304:24 minimum shear reinforcement Av,min (11.10.2.7)")]), 66.5, delta=0.001)
        self.assertEqual(steel_rows[("S304-14", "S304:24 minimum shear reinforcement Av,min (11.10.2.7)")], "")


if __name__ == "__main__":
    unittest.main()
