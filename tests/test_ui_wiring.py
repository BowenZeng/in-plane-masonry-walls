"""G13 (PR #1 findings T-5, T-6 and UI M-6): the sidebar and batch_ui wiring.

T-5: 28 of 30 mis-wired sidebar inputs survived PR #1's tests (and the verifier's continuity tick, vertical bar
size and top connection). SidebarWiringTests changes each sidebar input once and checks that its WallInput field
takes the entered value. The WallInput is caught where streamlit_app hands it to batch_ui.render_batch, so each
case costs a few fast reruns; what the engine does with each field is pinned by the engine tests.

T-6 / M-6: batch_ui mapped the storage occupancy to ordinary, the long-term storage deck to the vehicle-accessible
deck, the E axial load always to coupling-beam axial load, coloured a P-M point by the best status, ordered
INCOMPLETE after PASS, and forced the earthquake tick to False, and no test noticed. PmChartStatusTests and
BatchWorkflowTests pin those paths with hand values. (The URM permission box, BU-04, is already pinned by
test_streamlit_app.test_unreinforced_wall_seismic_limit_and_ticks, ticked and unticked.)

Default wall of the hand values: 5000 x 5000 x 190 mm, fully grouted, 0.56 x 2100 + 0.44 x 2350 = 2210 kg/m3:
self-weight 5 x 5 x 0.19 x 2210 x 9.81 / 1000 = 102.980475 kN; with D = 150 kN, D_cnt = 252.980475 kN and
0.9 D_cnt = 227.6824275 kN (load_combinations.case_pd, register I-1).
"""
from dataclasses import replace
import importlib
import json
import math
import pathlib
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import batch_ui  # noqa: E402
import in_plane_engine as engine  # noqa: E402
import load_combinations as lc  # noqa: E402
import test_streamlit_app as ui  # noqa: E402  (module object: its test class is not collected twice)

AppTest = ui.AppTest
SKIP_UI = AppTest is None or ui.installed_streamlit() < ui.STREAMLIT_FLOOR
SKIP_REASON = "Install requirements.txt (Streamlit 1.61.1) to run UI checks"

DEAD = 150.0 + 102.980475       # D_cnt with the self-weight, kN
PD0 = 0.9 * DEAD                # 227.6824275 kN

FULL, PARTIAL, URM = ("Fully grouted reinforced masonry", "Partially grouted reinforced masonry",
                      "Unreinforced masonry")
SB, NI, CB = "selectbox", "number_input", "checkbox"
TIED = [(CB, "Credit tied compression reinforcement", True)]
BOND_BEAMS = [(SB, "Horizontal reinforcement type", "Bond beam bars")]
JOINT_WIRE = [(SB, "Horizontal reinforcement type", "Joint reinforcement")]
SPLICE = [(CB, "Vertical tension lap splice present", True)]
CUT_OFF = [(CB, "Vertical bars continuous over wall height", False)]
HOOKED_20M = BOND_BEAMS + [(SB, "Bond-beam bar size", "20M"),
                           (SB, "Bond-beam bar end anchorage",
                            "Standard hook (90 degrees or more) around the end vertical bar")]

# The sidebar defaults as streamlit_app writes them into WallInput (fresh app, no input touched).
DEFAULTS = dict(
    wall_type=FULL, length=5000.0, height=5000.0, unsupported_height=None, thickness=190.0,
    nominal_unit_strength=15.0, mortar_type="Type S", bond_pattern="Running bond", free_standing=False,
    unreinforced_condition=engine.URM_HOLLOW, unreinforced_precracked=False, partial_grout_method="Discrete",
    urm_tension_zone_confirmed=False,
    unit_geometry_confirmed=False, face_shell_thickness=None, minimum_face_shell_thickness=None,
    grouted_cell_width=200.0, bar_size="15M", bar_count=5, end_bar_distance=100.0, fy=400.0,
    flexural_reinforcement_distributed=None, compression_reinforcement_tied=False, tie_arrangement_confirmed=False,
    ties_in_mortar_joints=False, tie_diameter=3.65, tie_spacing=200.0, tie_legs_perpendicular_to_t=None,
    horizontal_reinforcement_type="None", horizontal_bar_size="10M", horizontal_reinforcement_area=0.0,
    horizontal_reinforcement_spacing=200.0, horizontal_fy=400.0, horizontal_continuity_confirmed=False,
    horizontal_top_bar=False, bond_beam_anchorage=None, hook_cover_factor_declared=False,
    hook_ties_factor_declared=False, bars_per_bond_beam=None, bond_beam_bar_clear_spacing=None,
    bond_beam_levels_above_section=None, bond_beam_course_height=None, joint_reinforcement_fgr=None,
    shear_method="Use lower of simplified and general", grout_type=None, squat_shear_distribution_confirmed=False,
    stack_joint_area=None, stack_vertical_shear=None, factored_axial=0.0, factored_moment=0.0, factored_shear=0.0,
    dead_load_compression=None, unfactored_dead_load_above=None, include_wall_self_weight_in_pd=True,
    height_above_section=5000.0, masonry_density=2100.0, grout_density=2350.0, unit_solid_fraction=0.56,
    sliding_friction=1.0, sliding_plane="Base/support joint", uncracked_area_fraction=None,
    flashing_at_section=False, flashing_friction=None, urm_dowel_count=0, vertical_bars_developed_at_base=True,
    developed_vertical_bar_count=None, in_situ_grout_strength=20.0, least_clear_cell_dimension=100.0,
    epoxy_coated_vertical_bars=False, epoxy_coated_horizontal_bars=False, available_vertical_development=1200.0,
    available_horizontal_development=600.0, splice_present=False, splice_class="B", class_a_splice_confirmed=False,
    provided_lap_length=None, lap_bars_same_cell_confirmed=False, vertical_bars_continuous=True,
    available_termination_extension=None, minimum_vertical_continuous_confirmed=False,
    seismic_vertical_continuous_confirmed=False, continuing_bar_embedment=None, cutoff_area_ratio=1.0,
    joint_wire_diameter=3.65, joint_wire_deformed=True, provided_wire_lap=None, mortar_joint_thickness=10.0,
    no_toothed_joints_confirmed=False, a371_confirmed=False, base_connection_confirmed=False,
    top_connection_confirmed=False, oop_check_provided=False, oop_stability_passed=False,
)

# (prerequisite inputs, widget kind, label, entered value, {WallInput field: expected value}).
SIDEBAR_CASES = [
    ([], SB, "Wall type", PARTIAL, {"wall_type": PARTIAL}),
    ([], SB, "Wall type", URM, {"wall_type": URM, "bar_count": 0}),
    ([], NI, "Length lw (mm)", 6000.0, {"length": 6000.0}),
    # an untouched base section follows hw (7.4, F-029)
    ([], NI, "Height hw (mm)", 4000.0, {"height": 4000.0, "height_above_section": 4000.0}),
    ([], NI, "Unsupported height between lateral supports (mm)", 3000.0, {"unsupported_height": 3000.0}),
    ([], SB, "Actual thickness t (mm)", 240.0, {"thickness": 240.0}),
    ([], SB, "Bond pattern", "Stack pattern", {"bond_pattern": "Stack pattern"}),
    ([], CB, "Free-standing cantilever (no top or side supports)", True, {"free_standing": True}),
    ([], SB, "Specified unit strength (MPa)", 20.0, {"nominal_unit_strength": 20.0}),
    ([], SB, "Mortar", "Type N", {"mortar_type": "Type N"}),
    ([(SB, "Wall type", URM)], SB, "Unreinforced section condition", engine.URM_GROUTED,
     {"unreinforced_condition": engine.URM_GROUTED}),
    ([(SB, "Wall type", URM), (SB, "Unreinforced section condition", engine.URM_SEMI_SOLID)], NI,
     "Semi-solid unit net-area fraction", 0.8, {"unit_solid_fraction": 0.8}),
    ([(SB, "Wall type", URM)], CB, "Treat unreinforced wall as cracked under all combinations", True,
     {"unreinforced_precracked": True}),
    # G12 review: the S304-14 7.8.2 / S304:24 8.8.2 tension-zone confirmation (unreinforced walls only).
    ([(SB, "Wall type", URM)], CB,
     "Unreinforced tension zone: in-plane + out-of-plane tensile stresses below phi_m ft confirmed", True,
     {"urm_tension_zone_confirmed": True}),
    ([], CB, "Flashing goes through the wall at the checked section", True, {"flashing_at_section": True}),
    ([(SB, "Wall type", PARTIAL)], SB, "Partial-grout flexural method", "Smeared",
     {"partial_grout_method": "Smeared"}),
    ([(SB, "Wall type", PARTIAL)], SB, "Partial-grout flexural method", "Use lower of discrete and smeared",
     {"partial_grout_method": "Use lower of discrete and smeared"}),
    ([(SB, "Wall type", PARTIAL)], NI, "Mortar-bedded face-shell thickness tf (mm) - reference value, confirm",
     40.0, {"face_shell_thickness": 40.0}),
    ([(SB, "Wall type", PARTIAL)], NI, "S304:24 minimum face-shell thickness (mm), Clause 3.1", 30.0,
     {"minimum_face_shell_thickness": 30.0}),
    ([(SB, "Wall type", PARTIAL)], NI, "Grouted-cell width along wall (mm)", 250.0, {"grouted_cell_width": 250.0}),
    # confirming the unit declares the prefilled 190 mm face shell, 36.2 mm (G10, UI M-5)
    ([(SB, "Wall type", PARTIAL)], CB, "Selected unit geometry is confirmed", True,
     {"unit_geometry_confirmed": True, "face_shell_thickness": 36.2}),
    ([(SB, "Wall type", URM)], NI, "Unreinforced wall: base dowels crossing the support joint", 3,
     {"urm_dowel_count": 3}),
    ([], SB, "Vertical bar", "20M", {"bar_size": "20M"}),
    ([], NI, "Number of bars", 7, {"bar_count": 7}),
    ([], NI, "End bar to wall end (mm)", 150.0, {"end_bar_distance": 150.0}),
    ([], NI, "Steel yield strength fy (MPa)", 300.0, {"fy": 300.0}),
    ([], SB, "Flexural reinforcement distributed along the length (S304-14 dv)", "Yes: distributed along the length",
     {"flexural_reinforcement_distributed": True}),
    ([], SB, "Flexural reinforcement distributed along the length (S304-14 dv)",
     "No: not distributed along the length", {"flexural_reinforcement_distributed": False}),
    ([], CB, "Credit tied compression reinforcement", True, {"compression_reinforcement_tied": True}),
    (TIED, NI, "Tie diameter (mm)", 4.0, {"tie_diameter": 4.0}),
    (TIED, NI, "Tie spacing (mm)", 150.0, {"tie_spacing": 150.0}),
    (TIED, NI, "Tie legs perpendicular to t through a compression lap", 2, {"tie_legs_perpendicular_to_t": 2}),
    (TIED, CB, "Compression-steel tie arrangement confirmed: every bar laterally supported, hooks and placement",
     True, {"tie_arrangement_confirmed": True}),
    (TIED, CB, "Ties placed in mortar joints (not in grout)", True, {"ties_in_mortar_joints": True}),
    ([], CB, "Vertical bars develop yield on both sides of sliding plane", False,
     {"vertical_bars_developed_at_base": False, "developed_vertical_bar_count": 0}),
    ([], NI, "Developed vertical bars at sliding plane", 3, {"developed_vertical_bar_count": 3}),
    ([], SB, "Horizontal reinforcement type", "Bond beam bars",
     {"horizontal_reinforcement_type": "Bond beam bars", "horizontal_top_bar": None}),
    ([], SB, "Horizontal reinforcement type", "Joint reinforcement",
     {"horizontal_reinforcement_type": "Joint reinforcement"}),
    (BOND_BEAMS, NI, "Area Av at each level (mm2)", 200.0, {"horizontal_reinforcement_area": 200.0}),
    (BOND_BEAMS, NI, "Vertical spacing s (mm)", 400.0, {"horizontal_reinforcement_spacing": 400.0}),
    (BOND_BEAMS, NI, "Horizontal steel fy (MPa)", 300.0, {"horizontal_fy": 300.0}),
    (BOND_BEAMS, SB, "Bond-beam bar size", "15M", {"horizontal_bar_size": "15M"}),
    (BOND_BEAMS, SB, "Bond-beam bar end anchorage", "Mechanical anchorage developing fy",
     {"bond_beam_anchorage": "mechanical"}),
    (BOND_BEAMS, SB, "Bond-beam bar end anchorage", "Standard hook (90 degrees or more) around the end vertical bar",
     {"bond_beam_anchorage": "standard_hook"}),
    (HOOKED_20M, CB, "20M/25M hook: side cover >= 60 mm, extension cover >= 50 mm (ldh x 0.7)", True,
     {"hook_cover_factor_declared": True}),
    (HOOKED_20M, CB, "20M/25M hook: enclosed by 3 ties at <= 3 db (ldh x 0.8)", True,
     {"hook_ties_factor_declared": True}),
    (BOND_BEAMS, NI, "Bars per bond beam", 2, {"bars_per_bond_beam": 2}),
    (BOND_BEAMS, NI, "Clear spacing of the bars inside a bond beam (mm)", 50.0,
     {"bond_beam_bar_clear_spacing": 50.0}),
    ([(SB, "Wall type", PARTIAL)] + BOND_BEAMS, NI, "Bond-beam courses above the checked section", 2,
     {"bond_beam_levels_above_section": 2}),
    ([(SB, "Wall type", PARTIAL)] + BOND_BEAMS, NI, "Bond-beam course height (mm)", 200.0,
     {"bond_beam_course_height": 200.0}),
    (JOINT_WIRE, NI, "Joint-wire diameter (mm)", 4.0, {"joint_wire_diameter": 4.0}),
    (JOINT_WIRE, CB, "Joint wire is deformed (knurled)", False, {"joint_wire_deformed": False}),
    (JOINT_WIRE, NI, "Joint-wire splice lap (mm)", 400.0, {"provided_wire_lap": 400.0}),
    (JOINT_WIRE + [(SB, "Mortar", "Type N")], NI, "Joint-reinforcement f'gr in Type N mortar (MPa)", 12.0,
     {"joint_reinforcement_fgr": 12.0}),
    (BOND_BEAMS, CB, "Horizontal reinforcement continuous along wall and at top", True,
     {"horizontal_continuity_confirmed": True}),
    (BOND_BEAMS, SB, "Fresh grout below the bond-beam bars (bar-location factor k1)", "300 mm or less: k1 = 1.0",
     {"horizontal_top_bar": False}),
    (BOND_BEAMS, SB, "Fresh grout below the bond-beam bars (bar-location factor k1)", "More than 300 mm: k1 = 1.3",
     {"horizontal_top_bar": True}),
    (BOND_BEAMS, CB, "Bond-beam bars are epoxy coated", True, {"epoxy_coated_horizontal_bars": True}),
    ([], SB, "S304:24 shear method", "General", {"shear_method": "General"}),
    ([], SB, "S304:24 shear method", "Simplified", {"shear_method": "Simplified"}),
    ([], SB, "Grout type for general shear", "Fine", {"grout_type": "Fine"}),
    ([], SB, "Grout type for general shear", "Coarse", {"grout_type": "Coarse"}),
    ([(NI, "Height hw (mm)", 4000.0)], CB, "Squat-wall shear is distributed along the full length", True,
     {"squat_shear_distribution_confirmed": True}),
    ([(SB, "Bond pattern", "Stack pattern")], CB, "Head-joint crossing reinforcement is supplied", True,
     {"stack_joint_area": 0.0}),
    ([(SB, "Bond pattern", "Stack pattern"), (CB, "Head-joint crossing reinforcement is supplied", True)], NI,
     "Total developed area crossing assessed head joint (mm2)", 500.0, {"stack_joint_area": 500.0}),
    ([], NI, ui.DCNT_SIDEBAR, 150.0, {"unfactored_dead_load_above": 150.0}),
    ([], CB, "Add the calculated wall self-weight to D_cnt", False, {"include_wall_self_weight_in_pd": False}),
    ([], SB, "Sliding surface roughness", "Smooth concrete / bare steel (mu = 0.7)", {"sliding_friction": 0.7}),
    ([(CB, "Flashing goes through the wall at the checked section", True)], NI,
     "Friction coefficient mu of the flashing material", 0.5, {"flashing_friction": 0.5}),
    ([], SB, "Sliding plane", "Between masonry courses", {"sliding_plane": "Between masonry courses"}),
    ([], NI, "In-situ grout strength f'gr (MPa)", 25.0, {"in_situ_grout_strength": 25.0}),
    ([], NI, "Least clear reinforced-cell dimension (mm) - reference value, confirm", 80.0,
     {"least_clear_cell_dimension": 80.0}),
    ([], CB, "Vertical bars and base dowels are epoxy coated (not bond-beam bars)", True,
     {"epoxy_coated_vertical_bars": True}),
    ([], NI, "Available vertical development (mm)", 900.0, {"available_vertical_development": 900.0}),
    ([], NI, "Available horizontal development (mm): straight, or to the outside of a hook", 800.0,
     {"available_horizontal_development": 800.0}),
    ([], CB, "Vertical tension lap splice present", True, {"splice_present": True}),
    (SPLICE, SB, "Splice class", "A", {"splice_class": "A"}),
    (SPLICE + [(SB, "Splice class", "A")], CB, "Class A: As provided/required >= 2 and at most 50% spliced", True,
     {"class_a_splice_confirmed": True}),
    (SPLICE, NI, "Provided lap length (mm)", 700.0, {"provided_lap_length": 700.0}),
    (SPLICE, CB, "Lapped bars in the same cell, within min(lap / 5, 150 mm)", True,
     {"lap_bars_same_cell_confirmed": True}),
    ([], CB, "Vertical bars continuous over wall height", False, {"vertical_bars_continuous": False}),
    (CUT_OFF, NI, "Available extension past flexural cutoff (mm)", 500.0, {"available_termination_extension": 500.0}),
    (CUT_OFF, CB, "Minimum vertical reinforcement continues over the wall height (loadbearing) or between lateral "
     "supports (non-loadbearing)", True, {"minimum_vertical_continuous_confirmed": True}),
    (CUT_OFF, CB, "Bars that continue over the full height meet the seismic minimum ratios and spacing", True,
     {"seismic_vertical_continuous_confirmed": True}),
    (CUT_OFF, NI, "Embedment of continuing bars past the point where the cut-off bars are no longer needed (mm)",
     1500.0, {"continuing_bar_embedment": 1500.0}),
    (CUT_OFF, NI, "Cut-off area ratio beta_b", 0.5, {"cutoff_area_ratio": 0.5}),
    ([], NI, "Mortar-joint thickness (mm)", 8.0, {"mortar_joint_thickness": 8.0}),
    ([], CB, "No toothed joints in this shear wall", True, {"no_toothed_joints_confirmed": True}),
    ([], CB, "CSA A371 reinforcement clearance and placement confirmed", True, {"a371_confirmed": True}),
    ([], CB, "Wall-to-foundation force transfer confirmed", True, {"base_connection_confirmed": True}),
    ([], CB, "Wall-to-floor/roof force transfer confirmed", True, {"top_connection_confirmed": True}),
    ([], NI, "Masonry material density (kg/m3)", 2000.0, {"masonry_density": 2000.0}),
    ([], NI, "Grout density (kg/m3)", 2300.0, {"grout_density": 2300.0}),
    ([], NI, "Unit solid fraction", 0.6, {"unit_solid_fraction": 0.6}),
    ([], NI, "Wall height above checked section (mm)", 2500.0, {"height_above_section": 2500.0}),
]


@unittest.skipIf(SKIP_UI, SKIP_REASON)
class SidebarWiringTests(unittest.TestCase):
    """T-5: each sidebar input reaches its WallInput field (the wall streamlit_app passes to render_batch)."""

    def setUp(self):
        self.walls = []
        # The app reloads its modules on every run; keep the test's modules so the patch below is the one called.
        patches = (mock.patch.object(importlib, "reload", side_effect=lambda module: module),
                   mock.patch.object(batch_ui, "render_batch", side_effect=self.walls.append))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def run_app(self, app):
        app.run(timeout=40)
        self.assertFalse(app.exception)
        return self.walls[-1]

    def fresh(self):
        app = AppTest.from_file(ui.APP)
        return app, self.run_app(app)

    def test_default_sidebar_wall(self):
        _, wall = self.fresh()
        for field, value in DEFAULTS.items():
            with self.subTest(field=field):
                self.assertEqual(getattr(wall, field), value)

    def test_each_sidebar_input_reaches_its_field(self):
        for prerequisites, kind, label, value, expected in SIDEBAR_CASES:
            with self.subTest(label=label, value=value):
                app, _ = self.fresh()
                for p_kind, p_label, p_value in prerequisites:
                    ui.control(app, p_kind, p_label).set_value(p_value)
                    self.run_app(app)
                before = self.walls[-1]
                widget = ui.control(app, kind, label)
                self.assertFalse(widget.disabled, f"{label} is disabled after its prerequisites")
                widget.set_value(value)
                after = self.run_app(app)
                for field, want in expected.items():
                    self.assertEqual(getattr(after, field), want, field)
                    self.assertNotEqual(getattr(before, field), want, f"{field} already had the test value")


# F28: the modules in memory are the old ones when the server's files are replaced while it runs. Removing one name
# from each stands for an old module: load_combinations needs the engine name when it is imported.
UPDATE_CHILD = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import in_plane_engine, nbc_load_sets
del in_plane_engine.PD_DEAD_LOAD_FACTOR, nbc_load_sets.legacy_set
from streamlit.testing.v1 import AppTest
app = AppTest.from_file(sys.argv[2]).run(timeout=60)
print(json.dumps({"errors": [item.message for item in app.exception], "downloads": len(app.get("download_button")),
                  "load_sets": hasattr(nbc_load_sets, "legacy_set")}))
"""


@unittest.skipIf(SKIP_UI, SKIP_REASON)
class RunningServerUpdateTests(unittest.TestCase):
    def test_page_works_when_the_old_modules_are_in_memory(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        child = subprocess.run([sys.executable, "-B", "-c", UPDATE_CHILD, str(root), str(ui.APP)],
                               capture_output=True, text=True, timeout=180)
        self.assertEqual(child.returncode, 0, child.stderr[-2000:])
        self.assertEqual(json.loads(child.stdout.splitlines()[-1]), {"errors": [], "downloads": 5, "load_sets": True})


class PmChartStatusTests(unittest.TestCase):
    """T-6 (BU-05) and the verifier's order note: a P-M point takes the worst status of its two editions,
    in the order FAIL, INVALID, UNSUPPORTED, INCOMPLETE, PASS."""

    def test_point_colour_is_the_worst_status(self):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        batch = lc.check_load_cases(wall, [lc.LoadCase("C", "C", lc.Action(300.0, 500.0, 50.0), lateral_axial=0.0)])
        for statuses, worst in ((("PASS", "PASS"), "PASS"), (("PASS", "INCOMPLETE"), "INCOMPLETE"),
                                (("INCOMPLETE", "PASS"), "INCOMPLETE"), (("INCOMPLETE", "UNSUPPORTED"), "UNSUPPORTED"),
                                (("UNSUPPORTED", "INVALID"), "INVALID"), (("INVALID", "FAIL"), "FAIL"),
                                (("PASS", "FAIL"), "FAIL")):
            with self.subTest(statuses=statuses):
                members = tuple(replace(m, resistance_status=s) for m, s in zip(batch.results, statuses))
                chart = batch_ui.pm_chart(lc.BatchResult(batch.cases, members, batch.governing), "C")
                points = chart.layer[1].data
                self.assertEqual(points["Result"].tolist(), [worst])
                self.assertEqual((points["S304-14"].tolist(), points["S304:24"].tolist()),
                                 ([statuses[0]], [statuses[1]]))
                self.assertEqual(points["Selection"].tolist(), ["Selected"])


@unittest.skipIf(SKIP_UI, SKIP_REASON)
class DirectRowHelpTests(unittest.TestCase):
    """Final review F3: the N_lat column help gives the engine's Pd rule, N_up included (register I-1)."""

    def test_n_lat_help_states_the_whole_pd_rule(self):
        text = batch_ui._action_columns()[lc.NLAT_COLUMN]["help"]
        rule = "Pd = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb + N_up"
        self.assertIn(rule + ";", text)
        self.assertIn(rule, batch_ui._PD_RULE)
        # Row D_cnt 200, N_lat -50, N_up -40 kN: 0.9 x 200 + (-50) + 0 + (-40) = 90 kN (130 kN without N_up).
        self.assertAlmostEqual(lc.case_pd(200.0, -50.0, 0.0, other_uplift=-40.0).value, 90.0, places=9)


@unittest.skipIf(SKIP_UI, SKIP_REASON)
class BatchWorkflowTests(unittest.TestCase):
    """T-6 / M-6 through the running app (sidebar D_cnt 150 kN, as in test_streamlit_app)."""

    setUp = ui.StreamlitRegressionTests.setUp
    run_app = ui.StreamlitRegressionTests.run_app
    set_cases = ui.StreamlitRegressionTests.set_cases
    results = ui.StreamlitRegressionTests.results
    result = ui.StreamlitRegressionTests.result
    generated_mode = ui.StreamlitRegressionTests.generated_mode
    set_input = ui.StreamlitRegressionTests.set_input
    declare_seismic = ui.StreamlitRegressionTests.declare_seismic
    clear_wall_items = ui.StreamlitRegressionTests.clear_wall_items
    save_oop_results = ui.StreamlitRegressionTests.save_oop_results

    def conditions(self, **chosen):
        values = dict(ui.ORDINARY_CONDITIONS)
        values.update(chosen)
        for label, value in values.items():
            ui.control(self.app, "selectbox", label).select(value)

    def apply_conditions(self, coupling=False):
        ui.control(self.app, "checkbox", "E axial load is coupling-beam axial load").set_value(coupling)
        ui.control(self.app, "button", "Apply NBC 2025 load conditions").click()
        self.run_app()

    def contributions(self, values):
        # rows of the contribution table in LOAD_TYPES order: D 0, L 1, S 2, W 3, E 4, ..., L_deck 10, S_deck 11
        version = self.app.session_state["generated_version"]
        self.app.session_state[f"contribution_editor_{version}"] = {
            "edited_rows": {lc.LOAD_TYPES.index(key): {"P (kN)": p} for key, p in values.items()},
            "added_rows": [], "deleted_rows": []}
        ui.control(self.app, "button", "Apply unfactored actions and combinations").click()
        self.run_app()

    def p(self, case_id):
        return self.result(case_id, "S304-14")["P (kN)"]

    def provenance(self, case_id, edition):
        frame = ui.table(self.app, "N_lat (kN)", "Coupling axial (kN)", "Input fingerprint")
        return frame.set_index(["Case ID", "Edition"]).loc[(case_id, edition)]

    def test_storage_occupancy_adds_half_to_the_companion_live_load(self):
        """BU-08. NBC 2025 4.1.3.2.(7): storage, equipment and service rooms add 0.5 to the companion L factor.
        D 150, L 80, S 40 kN. N3aL = 1.25D + 1.0S + 1.0L (+ 1.5H, H = 0):
        ordinary 1.25 x 252.980475 + 40 + 80 = 316.22559 + 120 = 436.22559 kN;
        storage  316.22559 + 40 + 1.5 x 80 = 476.22559 kN."""
        self.generated_mode()
        self.conditions()
        self.apply_conditions()
        self.contributions({"L": 80.0, "S": 40.0})
        self.assertAlmostEqual(self.p("N3aL"), 1.25 * DEAD + 40.0 + 80.0, places=6)
        self.assertAlmostEqual(self.p("N3aL"), 436.22559, places=5)
        self.conditions(**{"Occupancy of the area carrying L":
                           "Storage, equipment or service room (companion L + 0.5, 4.1.3.2.(7))"})
        self.apply_conditions()
        self.assertAlmostEqual(self.p("N3aL"), 476.22559, places=5)

    def test_long_term_storage_deck_rows(self):
        """BU-12. NBC 2025 4.1.5.5: D 150, L 80, S 40, L_deck 60, S_deck 30 kN.
        Vehicle-accessible deck: N3aL = 1.25D + 1.0S + 1.0 S_deck + 1.0L (no deck L with principal snow,
        4.1.5.5.(4)(b)) = 316.22559 + 40 + 30 + 80 = 466.22559 kN; N2aS = 1.25D + 1.5L + 1.5 L_deck + 0.7S
        + 0.2 S_deck = 316.22559 + 120 + 90 + 28 + 6 = 560.22559 kN.
        Long-term storage deck (4.1.5.5.(5)): N3aL adds 1.0 L_deck = 526.22559 kN; N2aS takes 0.7 S_deck =
        316.22559 + 120 + 90 + 28 + 21 = 575.22559 kN."""
        self.generated_mode()
        self.conditions(**{"Parking deck": "Vehicle-accessible parking deck (L_deck and S_deck)"})
        self.apply_conditions()
        self.contributions({"L": 80.0, "S": 40.0, "L_deck": 60.0, "S_deck": 30.0})
        self.assertAlmostEqual(self.p("N3aL"), 466.22559, places=5)
        self.assertAlmostEqual(self.p("N2aS"), 560.22559, places=5)
        self.conditions(**{"Parking deck": "Long-term vehicle storage deck (L_deck and S_deck)"})
        self.apply_conditions()
        self.assertAlmostEqual(self.p("N3aL"), 526.22559, places=5)
        self.assertAlmostEqual(self.p("N2aS"), 575.22559, places=5)

    def test_coupling_beam_box_controls_the_e_axial_credit(self):
        """BU-07. E axial 100 kN (compression in E+). Pd = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb (register I-1):
        box unticked (N_cb = 0): N50[E+] 227.68243 + min(0, 100) = 227.68243 kN, N50[E-] 227.68243 - 100 =
        127.68243 kN; ticked (N_cb = N_lat): N50[E+] 227.68243 + 0 + 100 = 327.68243 kN, N50[E-] 227.68243 +
        min(0, 0) - 100 = 127.68243 kN. Pf of N50[E+] = 252.98 + 100 = 352.98 kN >= Pd."""
        self.generated_mode()
        self.conditions()
        self.apply_conditions(coupling=False)
        self.contributions({"E": 100.0})
        plus, minus = self.result("N50[E+]", "S304-14"), self.result("N50[E-]", "S304-14")
        self.assertAlmostEqual(plus["Pd (kN)"], PD0, places=6)
        self.assertAlmostEqual(minus["Pd (kN)"], PD0 - 100.0, places=6)
        self.assertEqual(tuple(self.provenance("N50[E+]", "S304-14")[["N_lat (kN)", "Coupling axial (kN)"]]),
                         (100.0, 0.0))
        self.apply_conditions(coupling=True)
        plus, minus = self.result("N50[E+]", "S304:24"), self.result("N50[E-]", "S304:24")
        self.assertAlmostEqual(plus["Pd (kN)"], PD0 + 100.0, places=6)
        self.assertAlmostEqual(plus["Pd used (kN)"], PD0 + 100.0, places=6)
        self.assertAlmostEqual(minus["Pd (kN)"], PD0 - 100.0, places=6)
        self.assertEqual(tuple(self.provenance("N50[E+]", "S304:24")[["N_lat (kN)", "Coupling axial (kN)"]]),
                         (100.0, 100.0))

    def test_apply_keeps_the_earthquake_tick_and_the_coupling_beam_pd(self):
        """T-6 verifier and M-6: pressing "Apply factored cases" keeps a ticked earthquake row ticked, a direct
        row's coupling-beam axial load reaches Pd, and an INVALID row is listed as unranked in the governing
        table. EQ: N_lat 40, N_cb 25 kN: Pd = 227.68243 + min(0, 40 - 25) + 25 = 252.68243 kN (P 300 >= Pd)."""
        self.set_cases([{**ui.case_row("EQ", p=300.0, lateral=40.0), lc.NCB_COLUMN: 25.0, lc.EQ_COLUMN: True},
                        ui.case_row("PLAIN", p=300.0), {**ui.case_row("BAD"), "P (kN)": None}])
        version = self.app.session_state["direct_version"]
        self.app.session_state[f"direct_editor_{version}"] = {
            "edited_rows": {1: {"M (kN-m)": 60.0}}, "added_rows": [], "deleted_rows": []}
        ui.control(self.app, "button", "Apply factored cases").click()
        self.run_app()
        self.assertEqual(self.app.session_state["direct_version"], version + 1)
        flags = {row["Case ID"]: bool(row[lc.EQ_COLUMN]) for row in self.app.session_state["direct_rows"]}
        self.assertEqual(flags, {"EQ": True, "PLAIN": False, "BAD": False})
        self.assertEqual(self.result("PLAIN", "S304-14")["Signed M (kN-m)"], 60.0)
        eq = self.result("EQ", "S304-14")
        self.assertAlmostEqual(eq["Pd (kN)"], PD0 + 25.0, places=6)
        self.assertEqual(tuple(self.provenance("EQ", "S304-14")[["N_lat (kN)", "Coupling axial (kN)"]]), (40.0, 25.0))
        self.assertEqual(self.result("BAD", "S304:24")["IP resistance"], "INVALID")
        governing = ui.table(self.app, "Governing case IDs", "Unranked / incomplete case IDs")
        self.assertTrue((governing["Unranked / incomplete case IDs"] == "BAD").all())

    def test_failed_minimum_vertical_steel_holds_back_the_success_message(self):
        """T-2 verifier / M-6: from the all-clear state of test_sfrs_wall_never_reads_checks_clear, 3-10M bars
        fail the minimum vertical steel: s = (5000 - 200) / 2 = 2400 mm > 4t = 760 mm, each bar needs
        0.00125 x 760 x 190 = 180.5 mm2 > 100 mm2 (S304-14 10.15.1.1, PDF p84; S304:24 11.15.1.1, PDF p101),
        a blocked code limit; every IP resistance still passes (P 300, M 50, V 20 kN)."""
        self.set_cases([ui.case_row("SAFE", p=300.0)])
        self.clear_wall_items()
        self.declare_seismic("Not part of the SFRS", hazard=0.20, category="SC2")
        self.save_oop_results()
        self.assertEqual([s.value for s in self.app.success], ["All entered IP resistance cases pass."])
        ui.control(self.app, "selectbox", "Vertical bar").select("10M")
        ui.control(self.app, "number_input", "Number of bars").set_value(3)
        self.run_app()
        self.save_oop_results()  # the wall changed: review the OOP link again
        self.assertTrue((self.results()["IP resistance"] == "PASS").all())
        self.assertFalse(self.app.success)
        warning = next(w.value for w in self.app.warning if "Blocked code limits" in w.value)
        self.assertIn("All entered IP resistance cases pass, but", warning)
        self.assertIn("Minimum vertical reinforcement (S304-14 10.15.1.1: BLOCKED, 1 case(s))", warning)
        self.assertIn("Minimum vertical reinforcement (S304:24 11.15.1.1: BLOCKED, 1 case(s))", warning)


if __name__ == "__main__":
    unittest.main()
