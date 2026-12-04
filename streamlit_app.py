from __future__ import annotations

import importlib

import altair as alt
import pandas as pd
import streamlit as st

import in_plane_engine as engine


importlib.invalidate_caches()
engine = importlib.reload(engine)
BAR_AREAS = engine.BAR_AREAS
CalculationError = engine.CalculationError
WallInput = engine.WallInput
WallResult = engine.WallResult
calculate_wall = engine.calculate_wall


BUILD_MARKER = "2026-12-03.02"
# The S304:24 side follows the current print of the standard: the April 2024 edition with the June 2025
# errata built in (8.10.2.3 vm with sqrt(f'm), new PDF p63; 11.10.2.5 a) reference, new PDF p96).
STANDARDS_CAPTION = "Standards: CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata)."
SOURCE_URL = "https://github.com/BowenZeng/in-plane-masonry-walls"

SURFACE_ROUGH = "Masonry / roughened concrete (mu = 1.0)"
SURFACE_SMOOTH = "Smooth concrete / bare steel (mu = 0.7)"
SURFACE_FLASHING = "Flashing at this joint - enter mu"
HORIZONTAL_TYPE_KEY = "horizontal_reinforcement_type"


def _fmt(value: float | None, digits: int = 2) -> str:
    return "-" if value is None else f"{value:,.{digits}f}"


def _status(result: WallResult) -> str:
    blocked = sum(check.level == "blocked" for check in result.checks)
    warnings = sum(check.level == "warning" for check in result.checks)
    if blocked:
        return f"{blocked} BLOCKED"
    if warnings:
        return "REVIEW REQUIRED"
    return "PASS"


def _simplified_route_shown(result: WallResult) -> float | None:
    # Review 2026-12-03. S304:24 11.10.2.4 (PDF p96): the simplified method "shall not be used"
    # for walls under significant axial tension, and the engine uses the general method for any
    # net tension. The simplified value is then not an available resistance, so it is not shown.
    return None if result.wall.factored_axial < 0.0 else result.shear.simplified_resistance


def _summary(results: dict[str, WallResult]) -> pd.DataFrame:
    rows = []
    for edition, result in results.items():
        rows.extend(
            [
                (edition, "Ungrouted f'm", result.section.fm_ungrouted, "MPa"),
                (edition, "Grouted f'm", result.section.fm_grouted, "MPa"),
                (edition, "Effective f'm", result.section.weighted_fm, "MPa"),
                (edition, "Effective area Ae", result.section.area, "mm2"),
                (edition, "Calculated wall self-weight", result.self_weight, "kN"),
                (edition, "Shear dead-load compression Pd", result.pd, "kN"),
                # Pd = 0 in diagonal shear under net uplift (S304-14 10.10.2.1; S304:24 3.2 Pd).
                (edition, "Pd used in diagonal shear", result.shear.diagonal_shear_pd, "kN"),
                (edition, "Maximum axial resistance Pr,max", result.axial_cap, "kN"),
                (edition, "Maximum axial-tension resistance", result.tension_cap, "kN"),
                (edition, "Moment resistance Mr(Pf)", result.moment_resistance, "kN-m"),
                (edition, "Alternate partial-grout Mr(Pf)", result.alternate_moment_resistance, "kN-m"),
                (edition, "P-M utilization", result.pm_utilization, "-"),
                (edition, "Diagonal shear resistance Vr", result.shear.resistance, "kN"),
                (
                    edition,
                    "Diagonal shear utilization",
                    engine.demand_utilization(result.wall.factored_shear, result.shear.resistance),
                    "-",
                ),
                # C3: values the engine computes that were not shown before.
                # Vr,max: S304-14 10.10.2.1 / 10.10.2.2 (7.10.2.1 / 7.10.2.2
                # unreinforced); S304:24 11.10.2.1 (8.10.2.1 / 8.10.2.2).
                (edition, "Maximum shear resistance Vr,max", result.shear.maximum_resistance, "kN"),
                # vm: 7.10.2.3 / 10.10.2.3 (S304-14); 8.10.2.3 with sqrt(f'm), June 2025 errata (S304:24 unreinforced).
                (edition, "Masonry shear strength vm", result.shear.masonry_shear_strength, "MPa"),
                # Both S304:24 routes (11.10.2.5 simplified, 11.10.2.6 general), whichever is selected;
                # the simplified one is blank under net axial tension (11.10.2.4).
                (edition, "S304:24 simplified-method Vr (11.10.2.5)", _simplified_route_shown(result), "kN"),
                (edition, "S304:24 general-method Vr (11.10.2.6)", result.shear.general_resistance, "kN"),
                # 11.10.2.7: fully grouted walls with horizontal steel entered (0.35 t s / fy at the entered s and fy).
                (edition, "S304:24 minimum shear reinforcement Av,min (11.10.2.7)", result.shear.minimum_horizontal_area_2024, "mm2"),
                # B1: Vr of the same wall with no horizontal steel (10.15.1.4 / 11.15.1.4 trigger).
                (edition, "Vr without horizontal steel", result.shear.resistance_without_horizontal, "kN"),
                (edition, "Sliding shear resistance", result.sliding_resistance, "kN"),
                (edition, "Sliding shear utilization", result.sliding_utilization, "-"),
                # C3: As such that phi_m mu (Pd + phi_s As fy) = Vf (S304-14 10.10.5.1 /
                # 7.10.5.1) or mu (Pd + phi_s As fy) = Vf (S304:24 11.10.5.1 / 8.10.5);
                # Pf replaces Pd under net uplift, as in the sliding check.
                (edition, "Required developed dowel area for sliding", result.sliding.required_dowel_area, "mm2"),
                # Developed vertical bars, or credited base dowels of an unreinforced wall (B3).
                (edition, "Developed vertical steel (or dowels) crossing sliding plane", result.sliding.developed_vertical_area, "mm2"),
                # A6: Auc from the section state (between-course plane only).
                (edition, "Computed uncracked area Auc", result.sliding.computed_uncracked_area, "mm2"),
                (edition, "Stack-pattern vertical joint resistance", result.shear.stack_vertical_resistance, "kN"),
                (edition, "Shear beta", result.shear.beta, "-"),
                (edition, "Shear theta", result.shear.theta_degrees, "deg"),
                (edition, "Required horizontal area", result.shear.required_horizontal_area, "mm2"),
                (edition, "Required vertical development", result.detailing.vertical_development_required, "mm"),
                # A10: Class B lap of joint wire (10.15.3 / 11.15.3, 12.5.4.2 / 13.5.4.2).
                (edition, "Required joint-wire lap (Class B)", result.detailing.joint_wire_lap_required, "mm"),
                # A5: ld + max(d, 12 db) for bars continuing past a cut-off (12.4.8.4 / 13.4.8.4).
                (edition, "Required continuing-bar embedment", result.detailing.continuing_embedment_required, "mm"),
                (edition, "Combined in-plane plus OOP utilization", result.stability.combined_utilization, "-"),
            ]
        )
    frame = pd.DataFrame(rows, columns=["Edition", "Quantity", "Value", "Unit"])
    return frame


def _comparison_table(results: dict[str, WallResult]) -> pd.DataFrame:
    indexed = _summary(results).pivot(index=["Quantity", "Unit"], columns="Edition", values="Value")
    for edition in ("S304-14", "S304:24"):
        if edition not in indexed:
            indexed[edition] = None
    indexed = indexed[["S304-14", "S304:24"]]
    indexed["Change"] = indexed["S304:24"] - indexed["S304-14"]
    return indexed.reset_index()


def _curve_frame(results: dict[str, WallResult]) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for edition, result in results.items():
        for curve_label, curve in (
            ("Selected at entered Pf", result.curve),
            ("Alternate", result.alternate_curve),
        ):
            if curve is None:
                continue
            for order, point in enumerate(curve):
                rows.append(
                    {
                        "Edition": edition,
                        "Curve": curve_label,
                        "Order": order,
                        "Branch": point.branch,
                        "Moment resistance (kN-m)": point.m,
                        "Axial resistance (kN)": point.p,
                    }
                )
    return pd.DataFrame(rows)


def _pm_chart(results: dict[str, WallResult]) -> alt.Chart:
    curves = _curve_frame(results)
    x_max = max(curves["Moment resistance (kN-m)"].max(), next(iter(results.values())).wall.factored_moment) * 1.05
    y_max = max(curves["Axial resistance (kN)"].max(), next(iter(results.values())).wall.factored_axial) * 1.05
    y_min = min(0.0, curves["Axial resistance (kN)"].min(), next(iter(results.values())).wall.factored_axial) * 1.05
    demand = pd.DataFrame(
        [
            {
                "Moment resistance (kN-m)": next(iter(results.values())).wall.factored_moment,
                "Axial resistance (kN)": next(iter(results.values())).wall.factored_axial,
                "Label": "Factored demand",
            }
        ]
    )
    lines = (
        alt.Chart(curves)
        .mark_line(strokeWidth=2.5)
        .encode(
            x=alt.X(
                "Moment resistance (kN-m):Q",
                title="Factored moment resistance (kN-m)",
                scale=alt.Scale(domain=[0.0, max(x_max, 1.0)]),
            ),
            y=alt.Y(
                "Axial resistance (kN):Q",
                title="Factored axial resistance (kN)",
                scale=alt.Scale(domain=[y_min, max(y_max, 1.0)]),
            ),
            color=alt.Color(
                "Edition:N",
                scale=alt.Scale(
                    domain=["S304-14", "S304:24"],
                    range=["#0b5cab", "#d97706"],
                ),
            ),
            strokeDash=alt.StrokeDash(
                "Curve:N",
                scale=alt.Scale(domain=["Selected at entered Pf", "Alternate"], range=[[1, 0], [6, 4]]),
            ),
            order="Order:Q",
            tooltip=[
                "Edition:N",
                "Branch:N",
                alt.Tooltip("Moment resistance (kN-m):Q", format=",.1f"),
                alt.Tooltip("Axial resistance (kN):Q", format=",.1f"),
            ],
        )
    )
    marker = (
        alt.Chart(demand)
        .mark_point(size=130, filled=True, color="#e11d48", shape="cross")
        .encode(
            x="Moment resistance (kN-m):Q",
            y="Axial resistance (kN):Q",
            tooltip=[
                "Label:N",
                alt.Tooltip("Moment resistance (kN-m):Q", format=",.1f"),
                alt.Tooltip("Axial resistance (kN):Q", format=",.1f"),
            ],
        )
    )
    return (lines + marker).properties(height=500).interactive()


def _check_frame(result: WallResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Status": check.level.upper(),
                "Check": check.title,
                "Result": check.detail,
                "Clause": check.clause,
            }
            for check in result.checks
        ]
    )


def _trace_frame(result: WallResult) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Variable": item.variable,
                "Value": item.value,
                "Unit": item.unit,
                "Basis": item.equation,
                "Clause": item.clause,
            }
            for item in result.trace
        ]
    )


def _downloads(results: dict[str, WallResult]) -> tuple[bytes, bytes, bytes]:
    summary = _summary(results).to_csv(index=False).encode("utf-8")
    curves = _curve_frame(results).to_csv(index=False).encode("utf-8")
    checks = pd.concat(
        [frame.assign(Edition=edition) for edition, frame in ((e, _check_frame(r)) for e, r in results.items())],
        ignore_index=True,
    ).to_csv(index=False).encode("utf-8")
    return summary, curves, checks


def main() -> None:
    st.set_page_config(
        page_title="In-plane masonry wall design",
        page_icon="▥",
        layout="wide",
    )
    st.markdown(
        """
        <style>
        .block-container {max-width: 1320px; padding-top: 2rem;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("In-plane masonry wall design")
    st.caption(STANDARDS_CAPTION)
    st.link_button("Source code", SOURCE_URL)

    with st.sidebar:
        st.header("Wall definition")
        wall_type = st.selectbox(
            "Wall type",
            [
                "Fully grouted reinforced masonry",
                "Partially grouted reinforced masonry",
                "Unreinforced masonry",
            ],
        )
        geometry = st.columns(2)
        length = geometry[0].number_input("Length lw (mm)", min_value=400.0, value=5000.0, step=100.0, format="%.0f", help="A member with hw > 5(t + 10) and lw < 3(t + 10) meets the column definition (S304-14 2.2, S304:24 3.1): hollow unreinforced and partially grouted members of that size are blocked (7.1.2 / 8.1.2, 10.15.4.3 / 11.15.4.3).")
        height = geometry[1].number_input("Height hw (mm)", min_value=400.0, value=5000.0, step=100.0, format="%.0f")
        thickness = st.selectbox("Actual thickness t (mm)", [140.0, 190.0, 240.0, 290.0], index=1)
        bond_pattern = st.selectbox("Bond pattern", ["Running bond", "Stack pattern"])
        free_standing = st.checkbox("Free-standing cantilever (no top or side supports)", value=False)

        st.header("Seismic basis")
        seismic_inputs = st.columns(2)
        ie_fa_sa02 = seismic_inputs[0].number_input(
            "S304-14: IEFaSa(0.2)",
            min_value=0.0,
            value=None,
            step=0.05,
            format="%.3f",
            placeholder="Required",
            help="NBCC 2015 seismic hazard index. S304-14 4.5.1 / 16.2.1: no unreinforced masonry where IEFaSa(0.2) >= 0.35. 16.4.5: seismic minimum reinforcement, spacing and continuity where >= 0.35. 12.2.5: ties in grout where >= 0.75. Left blank, the S304-14 result is blocked.",
        )
        seismic_category = seismic_inputs[1].selectbox(
            "S304:24: Seismic Category",
            ["SC1", "SC2", "SC3", "SC4"],
            index=None,
            placeholder="Required",
            help="NBCC Seismic Category. S304:24 5.5.1 / 17.2.1: no unreinforced masonry in SC3 or SC4. 17.4.5: seismic minimum reinforcement, spacing and continuity in SC3 or SC4. 13.2.5: ties in grout in SC4. Left blank, the S304:24 result is blocked.",
        )
        seismic_conventional = st.checkbox(
            "Conventional construction shear wall (Rd = 1.5)",
            value=False,
            disabled=wall_type == "Unreinforced masonry",
            help="S304-14 16.5.2 / S304:24 17.5.2: vertical seismic reinforcement continuous and spaced at less than min(12(t + 10), 2400) mm, or min(6(t + 10), 1200) mm where IEFaSa(0.2) >= 0.75 / SC4. This replaces the 16.4.5.3 / 17.4.5.3 limit and, once ticked, is checked at any hazard level.",
        )
        seismic_sfrs_confirmed = st.checkbox(
            "Clause 16 / 17 SFRS requirements checked separately",
            value=False,
            disabled=wall_type == "Unreinforced masonry",
            help="Needed where the seismic rules apply: Rd, ductility and capacity design (S304-14 16.3 to 16.11; S304:24 17.3 to 17.11). S304-14 16.4.5.1 also requires a 15M-equivalent bar at the top and bottom of each masonry panel.",
        )
        urm_not_combined = st.checkbox(
            "Unreinforced wall does not share load with reinforced shear walls",
            value=False,
            disabled=wall_type != "Unreinforced masonry",
            help="S304-14 4.5.3 / 16.2.2; S304:24 5.5.3 / 17.2.2: unreinforced shear walls shall not be combined with reinforced shear walls where the walls share lateral load as a function of wall rigidity.",
        )

        st.header("Masonry")
        material = st.columns(2)
        unit_strength = material[0].selectbox(
            "Specified unit strength (MPa)",
            [10.0, 15.0, 20.0, 25.0, 30.0],
            index=1,
            help="f'm from Table 4 (S304-14 p131 / S304:24 p149); 25 MPa is interpolated linearly, and the engine uses the '30 or more' row for stronger units.",
        )
        mortar = material[1].selectbox("Mortar", ["Type S", "Type N"])
        unreinforced_condition = st.selectbox(
            "Unreinforced section condition",
            [engine.URM_HOLLOW, engine.URM_GROUTED, engine.URM_FULL_SOLID, engine.URM_SEMI_SOLID],
            disabled=wall_type != "Unreinforced masonry",
            help="S304-14 2.2 / S304:24 3.1: a solid concrete block unit is full solid (100% net area) or semi-solid (at least 75% but less than 100%). Full solid block: gamma_g = 1 (7.10.2.1 / 8.10.2.1). Semi-solid block with full mortar bedding: Ae = net fraction x lw x t with the solid-unit f'm (Table 4 dagger note), gamma_g = min(Ae/Ag, 0.5), ft from the 'Concrete brick and block' row of Table 5.",
        )
        semi_solid_fraction = st.number_input(
            "Semi-solid unit net-area fraction",
            min_value=0.75,
            max_value=0.99,
            value=0.75,
            step=0.01,
            disabled=wall_type != "Unreinforced masonry" or unreinforced_condition != engine.URM_SEMI_SOLID,
            help="Net cross-sectional area / gross area of the semi-solid unit (0.75 to below 1.0; S304-14 2.2, S304:24 3.1). Used for Ae and for the unit self-weight.",
        )
        precracked = st.checkbox("Treat unreinforced wall as cracked under all combinations", value=False, disabled=wall_type != "Unreinforced masonry")
        flashing_checked = st.checkbox(
            "Flashing goes through the wall at the checked section",
            value=False,
            help="S304-14 5.2.1(a) / S304:24 6.2.1(a): the flexural tensile strength is zero where flashings go through the wall (test values are not taken). The app also gives no uncracked shear-bond area (Auc) across the flashing between courses (engineering judgment). Choosing the flashing friction option under Sliding shear sets this too.",
        )
        partial_method = st.selectbox(
            "Partial-grout flexural method",
            ["Use lower of discrete and smeared", "Discrete", "Smeared"],
            disabled=wall_type != "Partially grouted reinforced masonry",
        )
        face_defaults = {140.0: 26.0, 190.0: 36.2, 240.0: 38.6, 290.0: 41.4}
        # Review 2026-12-03: the joint-wire Class B lap takes its cover from tf (dcs = tf/2, 12.4.2.3 /
        # 13.4.2.3), also in a fully grouted wall. The horizontal type is chosen further down, so it
        # is read from the widget state; the input stays editable whenever joint wire is selected.
        joint_wire_selected = st.session_state.get(HORIZONTAL_TYPE_KEY) == "Joint reinforcement"
        face_shell = st.number_input(
            "Effective face-shell thickness tf (mm)",
            min_value=1.0,
            max_value=float(thickness / 2.0 - 0.1),
            value=float(face_defaults[thickness]),
            step=0.1,
            disabled=wall_type == "Fully grouted reinforced masonry" and not joint_wire_selected,
            help="Physical unit geometry: used for the ungrouted effective area and, with joint reinforcement, for the cover to the wire in the Class B lap (dcs = tf/2; S304-14 12.4.2.3 / S304:24 13.4.2.3). Verify against the selected unit.",
        )
        grouted_cell_width = st.number_input(
            "Grouted-cell width along wall (mm)",
            min_value=1.0,
            value=200.0,
            step=10.0,
            disabled=wall_type != "Partially grouted reinforced masonry",
        )
        unit_geometry_confirmed = st.checkbox(
            "Selected unit geometry is confirmed",
            value=False,
        )

        st.header("Vertical reinforcement")
        reinforced = wall_type != "Unreinforced masonry"
        urm_dowels = int(
            st.number_input(
                "Unreinforced wall: base dowels crossing the support joint",
                min_value=0,
                value=0,
                step=1,
                disabled=reinforced,
                help="S304-14 7.10.5.1 / S304:24 8.10.5: at the support joint C = Pd plus the factored yield force (phi_s As fy) of vertical dowels detailed to develop yield on both sides of the sliding plane. Dowel size and fy are the vertical bar inputs; a dowel is credited only where the available vertical development (Development expander) is at least ld and the bar fits the cell (12.1.3 / 13.1.3). Dowels are not used in flexure.",
            )
        )
        dowel_inputs = not reinforced and urm_dowels > 0
        steel = st.columns(2)
        bar_size = steel[0].selectbox("Vertical bar", list(BAR_AREAS), index=1, disabled=not reinforced and not dowel_inputs, help="For an unreinforced wall with base dowels: the dowel size.")
        bar_count = int(steel[1].number_input("Number of bars", min_value=2, value=5, step=1, disabled=not reinforced))
        end_distance = st.number_input(
            "End bar to wall end (mm)", min_value=1.0, value=100.0, step=10.0, disabled=not reinforced
        )
        # Review 2026-12-03: always editable. For an unreinforced wall fy is the dowel fy and it also sets
        # the "Required developed dowel area for sliding" row, so it must not sit behind a disabled input.
        fy = st.number_input(
            "Steel yield strength fy (MPa)",
            min_value=200.0,
            max_value=400.0,
            value=400.0,
            step=10.0,
            help="For an unreinforced wall: the yield strength of the base dowels (S304-14 7.10.5.1 / S304:24 8.10.5). It is also used for the 'Required developed dowel area for sliding' row when no dowels are entered.",
        )
        compression_tied = st.checkbox(
            "Credit tied compression reinforcement",
            value=False,
            disabled=not reinforced,
            help="When the ties qualify (12.2 / 13.2), the bars are credited in compression and are then also checked for compression development (S304-14 12.4.3 / S304:24 13.4.3: max(0.24 db fy / sqrt(f'gr), 0.044 db fy, 200 mm)) and, at a lap splice, the compression lap (12.5.5.1 / 13.5.5.1: max(0.073 fy db, 300 mm), x 0.83 where two tie legs give at least 0.0015 t s, 12.5.5.4 / 13.5.5.4).",
        )
        ties = st.columns(2)
        tie_diameter = ties[0].number_input("Tie diameter (mm)", min_value=3.0, value=3.65, step=0.05, disabled=not compression_tied)
        tie_spacing = ties[1].number_input("Tie spacing (mm)", min_value=1.0, value=200.0, step=25.0, disabled=not compression_tied)
        tie_arrangement = st.checkbox("Tie hooks, placement, and lateral support of bars confirmed", value=False, disabled=not reinforced or not compression_tied)
        ties_in_joints = st.checkbox(
            "Ties placed in mortar joints (not in grout)",
            value=False,
            disabled=not reinforced or not compression_tied,
            help="S304-14 12.2.5 / S304:24 13.2.5: ties in mortar joints shall meet 12.1.4 / 13.1.4 (3.0 mm to the lesser of half the joint and 5 mm), and shall be in grout where IEFaSa(0.2) >= 0.75 (S304-14) or in Seismic Category SC4 (S304:24).",
        )
        developed = st.checkbox(
            "Vertical bars develop yield on both sides of sliding plane",
            value=True,
            disabled=not reinforced,
        )
        # B5: the default is every vertical bar (bar_count). The widget has no key,
        # so a change of bar_count (its value and max_value) gives a new widget
        # that starts again at the new bar_count.
        developed_count = int(
            st.number_input(
                "Developed vertical bars at sliding plane",
                min_value=0,
                max_value=bar_count if reinforced else 0,
                value=bar_count if reinforced else 0,
                step=1,
                disabled=not reinforced or not developed,
                help="S304-14 10.10.5.1 / S304:24 11.10.5.1: C = Pd plus the factored tensile force at yield (phi_s As fy) of the vertical reinforcement detailed to develop yield on both sides of the sliding plane. Defaults to all vertical bars and follows the number of bars; lower it if some bars are not developed across the plane.",
            )
        )

        st.header("Horizontal shear reinforcement")
        horizontal_type = st.selectbox(
            "Horizontal reinforcement type",
            ["None", "Bond beam bars", "Joint reinforcement"],
            key=HORIZONTAL_TYPE_KEY,
            help=(
                "Unreinforced walls: in running bond this steel is not relied upon and gets no limits "
                "(S304-14 7.1.1 Note / S304:24 8.1.1 Note); in stack pattern it ties the head joints and must be "
                "continuous and developed at no more than 800 mm (bond beams) or 400 mm (wire) "
                "(7.10.4 / 8.10.4). Bar fit and wire size follow 12.1.3-12.1.4 / 13.1.3-13.1.4."
            ),
        )
        horizontal = st.columns(2)
        av = horizontal[0].number_input("Area Av at each level (mm2)", min_value=0.0, value=0.0, step=1.0, disabled=horizontal_type == "None")
        shear_spacing = horizontal[1].number_input("Vertical spacing s (mm)", min_value=1.0, value=200.0, step=50.0, disabled=horizontal_type == "None")
        horizontal_fy = st.number_input(
            "Horizontal steel fy (MPa)",
            min_value=200.0,
            value=400.0,
            step=10.0,
            disabled=horizontal_type == "None",
            help="S304-14 5.5 / S304:24 6.5: bond-beam bars fy <= 400 MPa; reinforcing wire fy as specified in CSA G30.3, whose minimum yield strength is 485 MPa (Note). Joint-wire values above 485 MPa are blocked.",
        )
        horizontal_bar_size = st.selectbox("Bond-beam bar size", list(BAR_AREAS), disabled=horizontal_type != "Bond beam bars")
        joint_wire_diameter = st.number_input("Joint-wire diameter (mm)", min_value=3.0, value=3.65, step=0.05, disabled=horizontal_type != "Joint reinforcement")
        wire_inputs = st.columns(2)
        joint_wire_deformed = wire_inputs[0].checkbox(
            "Joint wire is deformed (knurled)",
            value=True,
            disabled=horizontal_type != "Joint reinforcement",
            help="S304-14 12.4.2.1 Note / S304:24 13.4.2.1 Note: deformed wire has knurled deformations; hot-dip galvanizing can remove them. Smooth wire needs 2.0 times the deformed-wire ld (12.4.2.2 / 13.4.2.2).",
        )
        wire_lap = wire_inputs[1].number_input(
            "Provided joint-wire lap (mm)",
            min_value=1.0,
            value=400.0,
            step=10.0,
            disabled=horizontal_type != "Joint reinforcement",
            help="S304-14 10.15.3 / S304:24 11.15.3: joint wire counts as horizontal reinforcement only where spliced with a Class B lap, max(300 mm, 1.3 ld) (12.5.4.2 / 13.5.4.2), with ld from 12.4.2.3 / 13.4.2.3 and f'gr = 10 MPa for Type S mortar (12.4.1.3 / 13.4.1.3): 390 mm for deformed wire and 780 mm for smooth wire where the 300 mm minimum ld governs (face shells of 25 mm or more); thinner face shells can need more (see the summary row). No f'gr is given for Type N mortar.",
        )
        horizontal_anchored = st.checkbox(
            "Horizontal reinforcement anchored at both wall ends (hook around end bar or mechanical anchorage)",
            value=False,
            disabled=horizontal_type == "None",
            help=(
                "S304-14 12.4.11.2 / S304:24 13.4.11.2: transverse reinforcement provided for shear shall be anchored by "
                "(a) for 15M and smaller bars, a standard stirrup hook (12.3 / 13.3) around longitudinal reinforcement, "
                "i.e. around the end vertical bar; or (b) a mechanical anchorage capable of developing the yield strength "
                "of the bar or wire. For 20M and 25M bond-beam bars only (b) is listed. Straight development is not a "
                "listed means. The rule applies where the steel is required for in-plane shear (10.15.1.4 / 11.15.1.4)."
            ),
        )
        horizontal_continuous = st.checkbox("Horizontal reinforcement continuous along wall and at top", value=False, disabled=horizontal_type == "None", help="For joint reinforcement, confirm continuity with prefabricated corner and intersection pieces (S304-14 10.15.3 / S304:24 11.15.3); the Class B lap is checked from the provided joint-wire lap.")
        horizontal_top_bar = st.checkbox("More than 300 mm fresh grout below horizontal bar", value=False, disabled=horizontal_type != "Bond beam bars")
        shear_method = st.selectbox("S304:24 shear method", ["Use lower of simplified and general", "Simplified", "General"])
        grout_type = st.selectbox("Grout type for general shear", ["Coarse", "Fine"])
        squat_distribution = st.checkbox("Squat-wall shear is distributed along the full length", value=False, disabled=height >= length, help="Required to use the increased 2014 shear cap, or the increased unreinforced 2024 shear cap.")
        stack_supplied = False
        stack_area = stack_shear = 0.0
        if bond_pattern == "Stack pattern":
            with st.expander("Vertical head-joint shear", expanded=True):
                stack_supplied = st.checkbox("Head-joint demand and crossing reinforcement are supplied", value=False)
                stack_area = st.number_input("Total developed area crossing assessed head joint (mm2)", min_value=0.0, value=0.0, step=100.0)
                stack_shear = st.number_input("Factored vertical shear at assessed head joint (kN)", min_value=0.0, value=0.0, step=10.0, help="From wall-level shear-flow analysis over the same joint length as the entered reinforcement area; this is distinct from horizontal Vf.")

        st.header("Factored actions at checked section")
        actions = st.columns(2)
        pf = actions[0].number_input(
            "Axial load Pf (kN; compression +)",
            value=200.0,
            step=10.0,
            help="Under net uplift (Pf < 0) diagonal shear takes Pd = 0, because Pd is the axial compressive load on the section (S304-14 10.10.2.1; S304:24 3.2), and sliding takes C = Pf + phi_s As fy.",
        )
        mf = actions[1].number_input("In-plane moment Mf (kN-m)", min_value=0.0, value=1000.0, step=50.0, help="Magnitude at the checked section, including applicable secondary effects from the wall analysis.")
        vf = actions[0].number_input("In-plane shear Vf (kN)", min_value=0.0, value=200.0, step=10.0, help="Concurrent shear magnitude at the same section and load combination as Pf and Mf.")
        dead_above = actions[1].number_input("Unfactored dead load above wall D (kN)", min_value=0.0, value=150.0, step=10.0)
        include_self_weight = st.checkbox("Include calculated wall self-weight in Pd = 0.9D", value=True)
        override_pd = st.checkbox("Use direct factored Pd override", value=False)
        pd_override = st.number_input("Direct factored Pd (kN)", min_value=0.0, value=150.0, step=10.0, disabled=not override_pd)

        st.header("Sliding shear")
        sliding_surface = st.selectbox(
            "Sliding surface roughness",
            [SURFACE_ROUGH, SURFACE_SMOOTH, SURFACE_FLASHING],
            help="mu = 1.0 or 0.7 per S304-14 7.10.5.1 / 10.10.5.1 and S304:24 8.10.5 / 11.10.5.1. Where a flashing reduces friction, the Notes to those clauses (informative) base mu on the flashing material: choose the flashing option and enter mu.",
        )
        flashing_mu = st.number_input(
            "Friction coefficient mu at the flashing",
            min_value=0.01,
            max_value=1.0,
            value=None,
            step=0.05,
            placeholder="Required",
            disabled=sliding_surface != SURFACE_FLASHING,
            help="From the flashing material (Notes to S304-14 7.10.5.1 and 10.10.5; S304:24 8.10.5 and 11.10.5). The flashing also sets ft = 0 at this section (5.2.1(a) / 6.2.1(a)).",
        )
        sliding_plane = st.selectbox("Sliding plane", ["Base/support joint", "Between masonry courses"])
        uncracked_fraction = st.number_input(
            "Uncracked effective-area fraction Auc/Ae",
            min_value=0.0,
            max_value=1.0,
            value=None,
            step=0.05,
            placeholder="Computed",
            disabled=sliding_plane != "Between masonry courses",
            help="Auc is the uncracked part of Ae that provides shear bond (S304-14 7.10.5.1; S304:24 8.10.5). Leave blank to use the computed value: unreinforced walls Ae when uncracked under Pf and Mf, otherwise 3(lw/2 - e) x effective thickness with e = Mf/Pf; reinforced walls the compression zone c at Pf. The computed value covers the in-plane Pf and Mf only: the Auc definition also names out-of-plane loads as a cause of cracking, so enter a reduced value where they crack the wall (the app flags this when an OOP utilization is entered). An entered value larger than the computed one is used but flagged for review.",
        )

        with st.expander("Development, splices, and constructability"):
            in_situ_grout = st.number_input("In-situ grout strength f'gr (MPa)", min_value=1.0, value=20.0, step=1.0)
            clear_cell = st.number_input("Least clear reinforced-cell dimension (mm)", min_value=1.0, value=100.0, step=5.0)
            epoxy = st.checkbox("Vertical bars are epoxy coated", value=False)
            epoxy_horizontal = st.checkbox(
                "Bond-beam bars are epoxy coated",
                value=False,
                disabled=horizontal_type != "Bond beam bars",
                help="S304-14 12.4.2.5(b) / S304:24 13.4.2.5 b): coating factor k2 = 1.5 for epoxy-coated bars with clear cover less than 3 db or clear spacing less than 6 db, otherwise 1.2 (uncoated 1.0); k1 k2 need not exceed 1.7. Clear cover is taken to the face of the bond-beam channel ((least clear cell dimension - db) / 2).",
            )
            vertical_development = st.number_input("Available vertical development (mm)", min_value=1.0, value=1200.0, step=50.0)
            horizontal_development = st.number_input("Available horizontal development (mm)", min_value=1.0, value=600.0, step=50.0)
            splice_present = st.checkbox("Vertical tension lap splice present", value=False)
            splice_class = st.selectbox("Splice class", ["B", "A"], disabled=not splice_present)
            class_a_confirmed = st.checkbox("Class A: As provided/required >= 2 and at most 50% spliced", value=False, disabled=not splice_present or splice_class != "A")
            lap_length = st.number_input("Provided lap length (mm)", min_value=1.0, value=1200.0, step=50.0, disabled=not splice_present)
            lap_same_cell = st.checkbox(
                "Lapped bars in the same cell, within min(lap / 5, 150 mm)",
                value=False,
                disabled=not splice_present,
                help="S304-14 12.5.2.2 / S304:24 13.5.2.2: bars spliced by non-contact lap splices shall be within the same cell and not spaced transversely further apart than 1/5 of the required lap length or 150 mm.",
            )
            bars_continuous = st.checkbox("Vertical bars continuous over wall height", value=True)
            termination_extension = st.number_input("Available extension past flexural cutoff (mm)", min_value=0.0, value=5000.0, step=100.0, disabled=bars_continuous)
            minimum_vertical_continuous = st.checkbox(
                "Minimum vertical reinforcement continues over the wall height (loadbearing) or between lateral supports (non-loadbearing)",
                value=False,
                disabled=bars_continuous,
                help="S304-14 10.15.1.2 (a)/(b) / S304:24 11.15.1.2 a)/b): where vertical reinforcement resists flexural tension, the minimum of 10.15.1.1 / 11.15.1.1 shall be continuous over the height of a loadbearing wall, or between lateral supports of a non-loadbearing wall. Only steel above that minimum may be terminated (Note to the clause). Used only when the bars are not continuous.",
            )
            seismic_vertical_continuous = st.checkbox(
                "Bars that continue over the full height meet the seismic minimum ratios and spacing",
                value=False,
                disabled=bars_continuous or not reinforced,
                help="S304-14 16.4.5.3 / S304:24 17.4.5.3 (16.5.2 / 17.5.2 for conventional construction): the vertical seismic reinforcement shall be continuous. Bars beyond it may be cut off under 12.4.8 / 13.4.8. The app cannot tell which bars continue: tick when the continuing bars alone give the 16.4.5.1 / 17.4.5.1 ratios (0.067% vertical, 0.2% vertical plus horizontal) and meet the seismic spacing limit. Used only when the bars are not continuous and a seismic spacing rule applies.",
            )
            continuing_embedment = st.number_input(
                "Embedment of continuing bars past the point where the cut-off bars are no longer needed (mm)",
                min_value=0.0,
                value=None,
                step=100.0,
                placeholder="Required",
                disabled=bars_continuous,
                help="S304-14 12.4.8.4 / S304:24 13.4.8.4: continuing bars need an embedment of ld + max(d, 12 db) beyond the point where the terminated bars are no longer required to resist flexure (d = depth to the extreme tension bar; continuing bars are taken as the vertical bar size and fy). Blank blocks the result when the bars are not continuous.",
            )
            cutoff_area_ratio = st.number_input(
                "Cut-off area ratio beta_b",
                min_value=0.01,
                max_value=1.0,
                value=1.0,
                step=0.05,
                disabled=bars_continuous,
                help="S304-14 12.4.8.5 / S304:24 13.4.8.5: bars are not cut off in a tension zone unless (a) Vf <= 2/3 Vr, or (b) horizontal steel in excess of that required for shear is at least t s/(3 fy) with s <= d/(8 beta_b). beta_b = area of cut-off reinforcement / total tension reinforcement at the section (S304-14 2.3; S304:24 3.2); 1.0 is the most restrictive value.",
            )
            mortar_joint = st.number_input("Mortar-joint thickness (mm)", min_value=1.0, value=10.0, step=1.0)
            no_toothed_joints = st.checkbox(
                "No toothed joints in this shear wall",
                value=False,
                help="S304-14 7.1.4 / 10.1.3; S304:24 8.1.4 / 11.1.3: toothed joints shall not be used in shear walls, except in single-storey buildings with the cells at the toothed joint reinforced with at least a 10M bar and grouted solid. Tick also for that permitted single-storey case.",
            )

        with st.expander("Wall connections and OOP interface"):
            base_connection = st.checkbox("Wall-to-foundation force transfer confirmed", value=False)
            top_connection = st.checkbox("Wall-to-floor/roof force transfer confirmed", value=False, disabled=free_standing)
            oop_provided = st.checkbox("Linked OOP wall result supplied", value=False)
            oop_utilizations = {
                edition: st.number_input(f"{edition} OOP utilization", min_value=0.0, value=0.0, step=0.05, disabled=not oop_provided)
                for edition in ("S304-14", "S304:24")
            }
            oop_stability = st.checkbox("OOP weak-axis stability passes for both editions", value=False, disabled=not oop_provided)

        with st.expander("Self-weight material inputs"):
            masonry_density = st.number_input("Masonry material density (kg/m3)", min_value=1.0, value=2100.0, step=50.0)
            grout_density = st.number_input("Grout density (kg/m3)", min_value=1.0, value=2350.0, step=50.0)
            semi_solid_wall = wall_type == "Unreinforced masonry" and unreinforced_condition == engine.URM_SEMI_SOLID
            solid_fraction = st.number_input(
                "Unit solid fraction",
                min_value=0.01,
                max_value=1.0,
                value=0.56,
                step=0.01,
                disabled=semi_solid_wall,
                help="Net volume fraction of hollow units for self-weight. For semi-solid units the net-area fraction entered under Masonry is used instead.",
            )
            height_above = st.number_input("Wall height above checked section (mm)", min_value=0.0, max_value=float(height), value=float(height), step=100.0, help="Use zero at the top joint; enter only the height above an intermediate joint.")

    flashing_joint = sliding_surface == SURFACE_FLASHING
    if flashing_joint:
        if flashing_mu is None:
            st.error("Enter the friction coefficient mu of the flashing material, or choose another sliding surface.")
            st.stop()
        sliding_friction = float(flashing_mu)
    else:
        sliding_friction = 1.0 if sliding_surface == SURFACE_ROUGH else 0.7
    common = dict(
        wall_type=wall_type,
        length=float(length),
        height=float(height),
        thickness=float(thickness),
        nominal_unit_strength=float(unit_strength),
        mortar_type=mortar,
        bond_pattern=bond_pattern,
        free_standing=bool(free_standing),
        unreinforced_condition=unreinforced_condition,
        unreinforced_precracked=bool(precracked and not reinforced),
        partial_grout_method=partial_method,
        unit_geometry_confirmed=bool(unit_geometry_confirmed),
        face_shell_thickness=float(face_shell),
        grouted_cell_width=float(grouted_cell_width),
        bar_size=bar_size,
        bar_count=bar_count if reinforced else 0,
        end_bar_distance=float(end_distance),
        fy=float(fy),
        compression_reinforcement_tied=bool(compression_tied and reinforced),
        tie_arrangement_confirmed=bool(tie_arrangement and compression_tied and reinforced),
        tie_diameter=float(tie_diameter),
        tie_spacing=float(tie_spacing),
        horizontal_reinforcement_type=horizontal_type,
        horizontal_bar_size=horizontal_bar_size,
        horizontal_reinforcement_area=float(av) if horizontal_type != "None" else 0.0,
        horizontal_reinforcement_spacing=float(shear_spacing),
        horizontal_fy=float(horizontal_fy),
        horizontal_anchorage_confirmed=bool(horizontal_anchored and horizontal_type != "None"),
        horizontal_continuity_confirmed=bool(horizontal_continuous and horizontal_type != "None"),
        horizontal_top_bar=bool(horizontal_top_bar and horizontal_type == "Bond beam bars"),
        shear_method=shear_method,
        grout_type=grout_type,
        squat_shear_distribution_confirmed=bool(squat_distribution),
        stack_joint_area=float(stack_area) if stack_supplied else None,
        stack_vertical_shear=float(stack_shear) if stack_supplied else None,
        factored_axial=float(pf),
        factored_moment=float(mf),
        factored_shear=float(vf),
        dead_load_compression=float(pd_override) if override_pd else None,
        unfactored_dead_load_above=float(dead_above),
        include_wall_self_weight_in_pd=bool(include_self_weight),
        height_above_section=float(height_above),
        masonry_density=float(masonry_density),
        grout_density=float(grout_density),
        unit_solid_fraction=float(semi_solid_fraction) if semi_solid_wall else float(solid_fraction),
        sliding_friction=sliding_friction,
        sliding_plane=sliding_plane,
        uncracked_area_fraction=None if uncracked_fraction is None else float(uncracked_fraction),
        vertical_bars_developed_at_base=bool(developed and reinforced),
        developed_vertical_bar_count=developed_count if reinforced and developed else 0,
        in_situ_grout_strength=float(in_situ_grout),
        least_clear_cell_dimension=float(clear_cell),
        epoxy_coated_vertical_bars=bool(epoxy),
        epoxy_coated_horizontal_bars=bool(epoxy_horizontal and horizontal_type == "Bond beam bars"),
        available_vertical_development=float(vertical_development),
        available_horizontal_development=float(horizontal_development),
        splice_present=bool(splice_present and reinforced),
        splice_class=splice_class,
        class_a_splice_confirmed=bool(class_a_confirmed),
        provided_lap_length=float(lap_length),
        vertical_bars_continuous=bool(bars_continuous),
        available_termination_extension=float(termination_extension),
        minimum_vertical_continuous_confirmed=bool(minimum_vertical_continuous),
        continuing_bar_embedment=None if continuing_embedment is None else float(continuing_embedment),
        cutoff_area_ratio=float(cutoff_area_ratio),
        joint_wire_diameter=float(joint_wire_diameter),
        joint_wire_deformed=bool(joint_wire_deformed),
        provided_wire_lap=float(wire_lap),
        mortar_joint_thickness=float(mortar_joint),
        base_connection_confirmed=bool(base_connection),
        top_connection_confirmed=bool(top_connection),
        oop_check_provided=bool(oop_provided),
        oop_stability_passed=bool(oop_stability),
        ie_fa_sa02=None if ie_fa_sa02 is None else float(ie_fa_sa02),
        seismic_category=seismic_category,
        seismic_conventional_construction=bool(seismic_conventional and reinforced),
        seismic_sfrs_confirmed=bool(seismic_sfrs_confirmed and reinforced),
        seismic_vertical_continuous_confirmed=bool(seismic_vertical_continuous and not bars_continuous and reinforced),
        urm_not_combined_confirmed=bool(urm_not_combined and not reinforced),
        no_toothed_joints_confirmed=bool(no_toothed_joints),
        lap_bars_same_cell_confirmed=bool(lap_same_cell and splice_present and reinforced),
        ties_in_mortar_joints=bool(ties_in_joints and compression_tied and reinforced),
        flashing_at_section=bool(flashing_checked or flashing_joint),
        urm_dowel_count=urm_dowels if not reinforced else 0,
    )
    results: dict[str, WallResult] = {}
    errors: list[str] = []
    for edition in ("S304-14", "S304:24"):
        try:
            results[edition] = calculate_wall(WallInput(edition=edition, oop_utilization=float(oop_utilizations[edition]), **common))
        except CalculationError as error:
            errors.append(f"{edition}: {error}")
    if errors:
        for error in errors:
            st.error(error)
        st.stop()


    st.subheader("P-M interaction")
    st.altair_chart(_pm_chart(results), width="stretch")
    st.caption(
        "The cross marks the factored demand. Tied compression steel is credited only when selected and tie checks pass. For partial grouting, the alternate curve compares the discrete and smeared routes."
    )

    st.subheader("Edition comparison")
    st.dataframe(
        _comparison_table(results),
        width="stretch",
        hide_index=True,
        column_config={
            "S304-14": st.column_config.NumberColumn(format="%.3f"),
            "S304:24": st.column_config.NumberColumn(format="%.3f"),
            "Change": st.column_config.NumberColumn(format="%+.3f"),
        },
    )

    st.subheader("Section checks")
    tabs = st.tabs(list(results))
    for tab, (edition, result) in zip(tabs, results.items()):
        with tab:
            st.caption(_status(result))
            st.dataframe(_check_frame(result), width="stretch", hide_index=True)
            if result.shear.required_horizontal_area is not None:
                st.caption(
                    f"At s = {result.wall.horizontal_reinforcement_spacing:.0f} mm, the calculated area needed for Vf is {_fmt(result.shear.required_horizontal_area, 1)} mm2 before the maximum-shear cap."
                )

    with st.expander("Section model and reinforcement layout"):
        model = results["S304-14"].section
        rows = [
            ("Effective area Ae", model.area, "mm2"),
            ("Gross area Ag", model.gross_area, "mm2"),
            ("Effective centroid", model.centroid, "mm from left end"),
            ("Effective inertia", model.inertia, "mm4"),
            ("Grouted fraction of Ae", model.grout_fraction, "-"),
            ("Vertical bar spacing", model.bar_spacing, "mm"),
        ]
        st.dataframe(pd.DataFrame(rows, columns=["Quantity", "Value", "Unit"]), hide_index=True, width="stretch")
        if model.bar_positions:
            st.write("Vertical bar positions from the left end (mm):", ", ".join(_fmt(x, 1) for x in model.bar_positions))

    with st.expander("Technical calculation trace"):
        trace_tabs = st.tabs(list(results))
        for tab, (edition, result) in zip(trace_tabs, results.items()):
            with tab:
                st.dataframe(_trace_frame(result), width="stretch", hide_index=True)

    summary_csv, curves_csv, checks_csv = _downloads(results)
    st.subheader("Export")
    download_columns = st.columns(3)
    download_columns[0].download_button("Download comparison CSV", summary_csv, "in_plane_wall_comparison.csv", "text/csv")
    download_columns[1].download_button("Download P-M points CSV", curves_csv, "in_plane_wall_pm_points.csv", "text/csv")
    download_columns[2].download_button("Download checks CSV", checks_csv, "in_plane_wall_checks.csv", "text/csv")

    st.caption(f"Build {BUILD_MARKER}")


if __name__ == "__main__":
    main()
