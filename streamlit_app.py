from __future__ import annotations

import importlib

import streamlit as st

# F28: a server that is updated while it runs can still hold the old modules. Each module is reloaded before
# the modules that import it; otherwise they load against the old engine and the page fails until a restart.
import in_plane_engine as engine

importlib.invalidate_caches()
engine = importlib.reload(engine)
import nbc_load_sets  # noqa: E402

nbc_load_sets = importlib.reload(nbc_load_sets)
import load_combinations  # noqa: E402

load_combinations = importlib.reload(load_combinations)
import batch_reporting  # noqa: E402

batch_reporting = importlib.reload(batch_reporting)
import batch_ui  # noqa: E402

batch_ui = importlib.reload(batch_ui)
BAR_AREAS = engine.BAR_AREAS
WallInput = engine.WallInput

# G14 (E2): release build of the 2026-12 audit port on PR #1 (branch audit-on-0.4.2).
BUILD_MARKER = "2026-12-22.04"
# G10 (E2): the S304:24 side follows the current print of the standard, the April 2024 edition with the
# June 2025 errata built in (8.10.2.3 vm with sqrt(f'm), PDF p63; 11.10.2.5 a) reference, PDF p96).
STANDARDS_CAPTION = "Standards: CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata)."
SOURCE_URL = "https://github.com/BowenZeng/in-plane-masonry-walls"
# Pinned in requirements.txt (plan 7.3, F-148): width="stretch" and the AppTest
# accessors the UI tests use need this version.
STREAMLIT_FLOOR = (1, 61, 1)

URM = "Unreinforced masonry"
FULL_GROUT = "Fully grouted reinforced masonry"
PARTIAL_GROUT = "Partially grouted reinforced masonry"
BOND_BEAM_ANCHORAGE_OPTIONS = {
    "Straight bars, or not declared (no Vs credit)": None,
    "Standard hook (90 degrees or more) around the end vertical bar": "standard_hook",
    "Mechanical anchorage developing fy": "mechanical",
}
DISTRIBUTION_OPTIONS = {
    "Not declared": None,
    "Yes: distributed along the length": True,
    "No: not distributed along the length": False,
}


def streamlit_version(text: str) -> tuple[int, int, int]:
    """Leading numeric release of a version string: "1.61.1" -> (1, 61, 1)."""
    parts: list[int] = []
    for piece in text.split(".")[:3]:
        digits = ""
        for char in piece:
            if not char.isdigit():
                break
            digits += char
        if not digits:
            break
        parts.append(int(digits))
        if len(digits) < len(piece):
            break
    parts += [0] * (3 - len(parts))
    return parts[0], parts[1], parts[2]


def require_streamlit_floor() -> None:
    """Stop with a message below the pinned Streamlit version (plan 7.3, F-148)."""
    if streamlit_version(st.__version__) < STREAMLIT_FLOOR:
        floor = ".".join(str(part) for part in STREAMLIT_FLOOR)
        st.error(f"This app needs Streamlit {floor} or later; Streamlit {st.__version__} is installed. "
                 "Install the pinned versions with: python -m pip install -r requirements.txt")
        st.stop()


def keyed_seed(key: str, seed: object, *, follow: bool = True) -> None:
    """Seed a keyed input once (plan 7.4); an edited value survives later edits.

    With follow=True an input still equal to its previous seed (never edited)
    takes the new seed when the seed changes, so an untouched reference value or
    base section keeps its meaning. follow=False never changes the value.
    """
    state = st.session_state
    shadow = f"_seed_{key}"
    if key not in state:
        state[key] = seed
    elif follow and shadow in state and state[key] == state[shadow] and seed != state[shadow]:
        state[key] = seed
    state[shadow] = seed


def clamp_keyed(key: str, lower: float | None, upper: float | None, message: str) -> None:
    """Clamp a keyed input into [lower, upper] before its widget renders, with one st.info.

    The lower bound (the widget minimum) wins when the bounds cross; the engine
    then reports the inconsistent geometry as an invalid input.
    """
    value = st.session_state.get(key)
    if value is None:
        return
    bounded = value
    if upper is not None and bounded > upper:
        bounded = upper
    if lower is not None and bounded < lower:
        bounded = lower
    if bounded != value:
        st.session_state[key] = type(value)(bounded)
        st.info(message.format(old=value, new=bounded))


def main() -> None:
    st.set_page_config(
        page_title="In-plane masonry wall design",
        page_icon="▥",
        layout="wide",
    )
    require_streamlit_floor()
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
                FULL_GROUT,
                PARTIAL_GROUT,
                URM,
            ],
        )
        geometry = st.columns(2)
        length = geometry[0].number_input("Length lw (mm)", min_value=400.0, value=5000.0, step=100.0, format="%.0f")
        height = geometry[1].number_input("Height hw (mm)", min_value=400.0, value=5000.0, step=100.0, format="%.0f")
        # 7.4 (F-029): the height above the checked section survives hw edits; an
        # untouched base section follows hw; a value above hw is clamped once.
        keyed_seed("height_above_section", float(height))
        clamp_keyed("height_above_section", 0.0, float(height),
                    "Wall height above the checked section reduced from {old:.0f} mm to hw = {new:.0f} mm.")
        unsupported = st.number_input(
            "Unsupported height between lateral supports (mm)", min_value=1.0, value=None, step=100.0,
            help="Column test, S304-14 2.2 / S304:24 3.1: a column-sized element has h > 5(t + 10) and "
                 "lw < 3(t + 10). Blank = hw (single storey), the larger value.")
        thickness = st.selectbox("Actual thickness t (mm)", [140.0, 190.0, 240.0, 290.0], index=1)
        bond_pattern = st.selectbox("Bond pattern", ["Running bond", "Stack pattern"])
        free_standing = st.checkbox("Free-standing cantilever (no top or side supports)", value=False)

        st.header("Masonry")
        material = st.columns(2)
        # G10 (OP12): units above 30 MPa can be selected; Table 4 gives them the "30 or more" row (B7).
        unit_strength = material[0].selectbox(
            "Specified unit strength (MPa)",
            [10.0, 15.0, 20.0, 25.0, 30.0, 35.0, 40.0],
            index=1,
            help="f'm from Table 4 (S304-14 PDF p131 / S304:24 Table 4): 25 MPa is interpolated linearly, and "
                 "units of 30 MPa or more take the '30 or more' row, so 35 and 40 MPa give the 30 MPa f'm. A "
                 "higher f'm from prism tests (5.1.2 / 6.1.2) is not used by the app.",
        )
        mortar = material[1].selectbox("Mortar", ["Type S", "Type N"])
        unreinforced_condition = st.selectbox(
            "Unreinforced section condition",
            [engine.URM_HOLLOW, engine.URM_GROUTED, engine.URM_FULL_SOLID, engine.URM_SEMI_SOLID],
            disabled=wall_type != URM,
            help="S304-14 2.2 / S304:24 3.1: a solid concrete block unit is full solid (net area 100% of gross) or "
                 "semi-solid (at least 75% but less than 100%). Full solid block: gamma_g = 1 (7.10.2.1 a) / "
                 "8.10.2.1 a)). Semi-solid block with full mortar bedding: Ae = net-area fraction x lw x t with the "
                 "solid-unit f'm (Table 4 note dagger), gamma_g = min(Ae/Ag, 0.5) (7.10.2.1 b) / 8.10.2.1 b)), ft "
                 "from the 'Concrete brick and block' row of Table 5; not permitted as a column (7.1.2 / 8.1.2).",
        )
        semi_solid = wall_type == URM and unreinforced_condition == engine.URM_SEMI_SOLID
        semi_solid_fraction = st.number_input(
            "Semi-solid unit net-area fraction",
            min_value=0.75,
            max_value=0.99,
            value=0.75,
            step=0.01,
            disabled=not semi_solid,
            help="Net cross-sectional area / gross area of the semi-solid unit, 0.75 to below 1.0 (S304-14 2.2; "
                 "S304:24 3.1). Used for Ae and for the unit self-weight. 0.75 is the lowest value the definition "
                 "allows, which gives the smallest Ae; enter the unit's value.",
        )
        precracked = st.checkbox("Treat unreinforced wall as cracked under all combinations", value=False, disabled=wall_type != URM)
        # G12 review: S304-14 7.8.2 / S304:24 8.8.2 tension zone (review item ip.urm_tension_zone_stress).
        tension_zone = st.checkbox(
            "Unreinforced tension zone: in-plane + out-of-plane tensile stresses below phi_m ft confirmed",
            value=False, disabled=wall_type != URM,
            help="S304-14 7.8.2 / S304:24 8.8.2: where the in-plane resistance uses linear elastic analysis "
                 "(uncracked), the tensile stresses from major-axis and concurrent minor-axis bending, with "
                 "secondary effects, sum to less than phi_m ft. A linked OOP result is a utilization, not a stress, "
                 "so this is a confirmation; it is asked when a linked OOP utilization is above 0.")
        flashing = st.checkbox(
            "Flashing goes through the wall at the checked section",
            value=False,
            help="S304-14 5.2.1(a) / S304:24 6.2.1 a): ft = 0 where flashings go through the wall (no test value is "
                 "taken). No uncracked shear-bond area (Auc) is credited across the flashing between courses "
                 "(engineering judgment), and the sliding friction is the entered coefficient of the flashing material "
                 "(Notes to 7.10.5.1 / 10.10.5 and 8.10.5 / 11.10.5).",
        )
        # S304:24 unreinforced shear follows 8.10.2.3 of the current print (PDF p63, June 2025 errata):
        # vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm). There is no option for the first April 2024 print (register I-5).
        partial_method = st.selectbox(
            "Partial-grout flexural method",
            ["Discrete", "Smeared", "Use lower of discrete and smeared"],
            disabled=wall_type != PARTIAL_GROUT,
            help="Discrete = Table 4 Note 3 grouted and ungrouted parts treated separately (default, register I-9); "
                 "Smeared is a tool idealization; the lower of both is a conservative envelope.",
        )
        references = engine.UNIT_FACE_SHELL_REFERENCE
        uses_face_shell = wall_type == PARTIAL_GROUT or (
            wall_type == URM and unreinforced_condition == engine.URM_HOLLOW)
        # G6 (A10; R4 port plan): the joint-wire dcs sits on the mortar-bedded face shells in both editions,
        # so that input is editable whenever joint reinforcement is selected (keyed selectbox further down).
        wire_on_face_shells = st.session_state.get("horizontal_reinforcement_type") == "Joint reinforcement"
        face_shell_limit = float(thickness / 2.0 - 0.1)
        # 7.4 / WP-unit: keyed face-shell inputs; an untouched reference value
        # follows the unit thickness, an entered value is kept and clamped once.
        keyed_seed("face_shell_thickness", float(references["mortar_bedded"][thickness]))
        clamp_keyed("face_shell_thickness", 1.0, face_shell_limit,
                    "Mortar-bedded face-shell thickness reduced from {old:g} mm to {new:g} mm: two face shells must "
                    "leave a hollow core.")
        face_shell = st.number_input(
            "Mortar-bedded face-shell thickness tf (mm) - reference value, confirm",
            min_value=1.0,
            max_value=face_shell_limit,
            step=0.1,
            key="face_shell_thickness",
            disabled=not (uses_face_shell or wire_on_face_shells),
            help="S304-14 effective area, the clear-cell bound and the joint-wire dcs min(tf/2, 2(t - tf)/3) "
                 "(both editions). Prefilled from the comparison workbook "
                 "(CSA A165.1 not supplied; unverified): confirm against the selected unit. The prefilled value "
                 "is used but reported as not declared (INCOMPLETE, register I-14) until you edit it or tick "
                 "'Selected unit geometry is confirmed'.",
        )
        # G10 (UI M-5): an untouched prefilled value is still the shadow seed of keyed_seed.
        face_shell_edited = st.session_state.get("_seed_face_shell_thickness") != st.session_state.get(
            "face_shell_thickness")
        keyed_seed("minimum_face_shell_thickness", None, follow=False)
        clamp_keyed("minimum_face_shell_thickness", 1.0, float(face_shell),
                    "S304:24 minimum face-shell thickness reduced from {old:g} mm to the mortar-bedded {new:g} mm.")
        minimum_face_shell = st.number_input(
            "S304:24 minimum face-shell thickness (mm), Clause 3.1",
            min_value=1.0,
            max_value=face_shell_limit,
            step=0.1,
            key="minimum_face_shell_thickness",
            disabled=not uses_face_shell,
            help="S304:24 effective area. Blank = not declared: S304:24 uses the unverified reference value "
                 f"({references['minimum'][thickness]:g} mm) and its results stay INCOMPLETE.",
        )
        grouted_cell_width = st.number_input(
            "Grouted-cell width along wall (mm)",
            min_value=1.0,
            value=200.0,
            step=10.0,
            disabled=wall_type != PARTIAL_GROUT,
        )
        unit_geometry_confirmed = st.checkbox(
            "Selected unit geometry is confirmed",
            value=False,
            disabled=not uses_face_shell,
            help="Confirms the mortar-bedded face-shell thickness above (it is then declared for S304-14, "
                 "register I-14), the cell width, the mortar-bedded area and the grout layout. Partially grouted "
                 "walls: clears the Table 4 Note 3 review item. The S304:24 minimum face-shell thickness is "
                 "declared only by entering it.",
        )
        # G10 (UI M-5): the prefilled reference value is sent as not declared (None: the engine uses the same
        # reference value and reports ip.unit_face_shell_declared INCOMPLETE) until it is edited or confirmed.
        face_shell_declared = face_shell_edited or bool(unit_geometry_confirmed and uses_face_shell)

        st.header("Vertical reinforcement")
        reinforced = wall_type != URM
        # B3 / ER-6: base dowels of an unreinforced wall; their size and fy are the vertical-bar inputs.
        urm_dowels = int(st.number_input(
            "Unreinforced wall: base dowels crossing the support joint",
            min_value=0,
            value=0,
            step=1,
            disabled=reinforced,
            help="S304-14 7.10.5.1 / S304:24 8.10.5: at the wall-to-support joint C = Pd plus the factored yield force "
                 "phi_s As fy of vertical dowels developed on both sides of the joint (C in S304-14 2.3 / S304:24 3.2). "
                 "Size and fy are the vertical-bar inputs; one dowel per grouted cell is assumed. Development uses the "
                 "available vertical development (Development expander): S304-14 counts only fully developed dowels, "
                 "S304:24 the force that can be developed (register I-13); a dowel larger than half the clear cell "
                 "(12.1.3 / 13.1.3) is not counted. Never used between courses or in flexure.",
        ))
        dowel_inputs = not reinforced and urm_dowels > 0
        steel = st.columns(2)
        bar_size = steel[0].selectbox("Vertical bar", list(BAR_AREAS), index=1, disabled=not reinforced and not dowel_inputs,
                                      help="For an unreinforced wall with base dowels: the dowel size.")
        bar_count = int(steel[1].number_input("Number of bars", min_value=2, value=5, step=1, disabled=not reinforced))
        end_distance = st.number_input(
            "End bar to wall end (mm)", min_value=1.0, value=100.0, step=10.0, disabled=not reinforced
        )
        fy = st.number_input("Steel yield strength fy (MPa)", min_value=200.0, max_value=400.0, value=400.0, step=10.0,
                             disabled=not reinforced and not dowel_inputs,
                             help="For an unreinforced wall with base dowels: the dowel fy.")
        distribution_choice = st.selectbox(
            "Flexural reinforcement distributed along the length (S304-14 dv)",
            list(DISTRIBUTION_OPTIONS),
            disabled=not reinforced,
            help="S304-14 10.10.2.1: dv need not be taken less than 0.8 lw only for walls whose flexural reinforcement "
                 "is distributed along the length; otherwise dv = max(0.9 d, 0.72 lw) (2.3 dv), d to the centroid of "
                 "the bars in the tension half (the far bar of a two-bar wall). Not declared: three or more evenly "
                 "spaced bars are read as distributed (provisional, register I-8); a two-bar wall uses max(0.9 d, "
                 "0.72 lw) and the item is INCOMPLETE while that is below 0.8 lw. S304:24 uses 0.8 lw (3.2).",
        )
        compression_tied = st.checkbox("Credit tied compression reinforcement", value=False, disabled=not reinforced)
        ties = st.columns(2)
        tie_diameter = ties[0].number_input("Tie diameter (mm)", min_value=3.0, value=3.65, step=0.05, disabled=not compression_tied)
        tie_spacing = ties[1].number_input("Tie spacing (mm)", min_value=1.0, value=200.0, step=25.0, disabled=not compression_tied)
        tie_legs = st.number_input(
            "Tie legs perpendicular to t through a compression lap",
            min_value=0,
            value=None,
            step=1,
            disabled=not reinforced or not compression_tied,
            help="S304-14 12.5.5.4 / S304:24 13.5.5.4: in tied compression members the compression lap may be 0.83 x "
                 "the 12.5.5.1 / 13.5.5.1 length where the tie legs perpendicular to t throughout the lap have an "
                 "effective area of at least 0.0015 t s. Blank / not entered = the factor is not applied (ER-10).",
        )
        tie_arrangement = st.checkbox(
            "Compression-steel tie arrangement confirmed: every bar laterally supported, hooks and placement",
            value=False,
            disabled=not reinforced or not compression_tied,
            help="S304-14 12.2.6 (12.2.2, 12.2.5) / S304:24 13.2.6 (13.2.2, 13.2.5): a review item. Size and spacing "
                 "are checked separately; the compression steel is credited only when all three hold (F-070).",
        )
        # G9 (A11): ties in mortar joints (12.2.5 with 12.1.4 / 13.2.5 with 13.1.4).
        ties_in_joints = st.checkbox(
            "Ties placed in mortar joints (not in grout)",
            value=False,
            disabled=not reinforced or not compression_tied,
            help="S304-14 12.2.5 / S304:24 13.2.5: ties may be in mortar joints or grout, except that they are in grout "
                 "where IEFaSa(0.2) >= 0.75 (S304-14) / in Seismic Category SC4 (S304:24). Ties in joints need "
                 "3.0 mm <= d <= min(joint / 2, 5 mm) (12.1.4 / 13.1.4); otherwise, or with the hazard not stated, "
                 "the compression steel is not credited.",
        )
        developed = st.checkbox(
            "Vertical bars develop yield on both sides of sliding plane",
            value=True,
            disabled=not reinforced,
        )
        # 7.4 (F-028): blank = all bars (the engine default); an entered count is
        # never raised automatically and is reduced to the bar count once.
        keyed_seed("developed_bar_count", None, follow=False)
        clamp_keyed("developed_bar_count", 0, bar_count,
                    "Developed vertical bars at the sliding plane reduced from {old} to the {new} bars entered; the "
                    "count is never raised automatically.")
        developed_count = st.number_input(
            "Developed vertical bars at sliding plane",
            min_value=0,
            step=1,
            key="developed_bar_count",
            placeholder="all bars",
            disabled=not reinforced or not developed,
            help=f"S304-14 10.10.5.1 / S304:24 11.10.5.1: bars developed for fy on both sides of the sliding plane. "
                 f"Blank = all {bar_count} bars. An entered count is kept when the bar count changes and is reduced "
                 "(with a notice) only when it exceeds it.",
        )

        st.header("Horizontal shear reinforcement")
        horizontal_type = st.selectbox(
            "Horizontal reinforcement type",
            ["None", "Bond beam bars", "Joint reinforcement"],
            key="horizontal_reinforcement_type",
            help="Unreinforced walls: in running bond this steel is not relied upon and Clause 7 / 8 sets no limit for "
                 "it (S304-14 7.1.1 Note / S304:24 8.1.1 Note); in stack pattern it ties the head joints and must be "
                 "continuous and developed on both sides of each head joint, at no more than 800 mm (bond beams) or "
                 "400 mm (wire) (7.10.4 / 8.10.4). Reinforced stack-pattern walls: the same (10.10.4 / 11.10.4). "
                 "Bar fit and wire size follow 12.1.3-12.1.4 / 13.1.3-13.1.4.",
        )
        bond_beams = horizontal_type == "Bond beam bars"
        horizontal = st.columns(2)
        av = horizontal[0].number_input("Area Av at each level (mm2)", min_value=0.0, value=0.0, step=1.0, disabled=horizontal_type == "None")
        shear_spacing = horizontal[1].number_input("Vertical spacing s (mm)", min_value=1.0, value=200.0, step=50.0, disabled=horizontal_type == "None")
        horizontal_fy = st.number_input(
            "Horizontal steel fy (MPa)", min_value=200.0, value=400.0, step=10.0, disabled=horizontal_type == "None",
            help="Bond-beam bars: at most 400 MPa. Joint wire: CSA G30.3 wire, at most 485 MPa (Note to S304-14 5.5 / "
                 "S304:24 6.5); a larger value fails the wire yield-strength check.")
        horizontal_bar_size = st.selectbox("Bond-beam bar size", list(BAR_AREAS), disabled=not bond_beams)
        anchorage_choice = st.selectbox(
            "Bond-beam bar end anchorage",
            list(BOND_BEAM_ANCHORAGE_OPTIONS),
            disabled=not bond_beams,
            help="End anchorage of the bond-beam bars at both wall ends, a condition of Vs. Mechanical anchorage developing fy, or a "
                 "standard hook of 90 degrees or more around the end vertical bar on 10M and 15M bars, needs no "
                 "development length (S304-14 12.4.11.2 / S304:24 13.4.11.2). A hook on a 20M or 25M bar: S304-14 "
                 "accepts it with the hook development length ldh of 12.4.5 (register I-17; textbook 7.4.2); S304:24 "
                 "does not (11.10.2.1 names Clause 13.4, and 13.4.11.2 a) is for 15M and smaller), so those bars get "
                 "no Vs there; they still count in the seismic minimum steel with ldh (13.4.5). Straight bars, or "
                 "nothing declared: no Vs (F-080). The vertical joint resistance of a stack-pattern wall (Ch; 7.10.4 / "
                 "10.10.4, 8.10.4 / 11.10.4) does not need an end anchorage: continuous bars with their straight ld on "
                 "both sides of the head joint count, so straight bars are a valid choice there.",
        )
        # G5 review: ldh factors (12.4.5.3 (b) / (c), 13.4.5.3 b) / c)) of a 20M / 25M hooked bond-beam bar; in S304:24
        # for the seismic minimum steel only (final review, F5).
        hook_ldh = (bond_beams and BOND_BEAM_ANCHORAGE_OPTIONS[anchorage_choice] == "standard_hook"
                    and horizontal_bar_size not in engine.HOOK_ANCHORED_BAR_SIZES)
        hook_factors = st.columns(2)
        hook_cover = hook_factors[0].checkbox(
            "20M/25M hook: side cover >= 60 mm, extension cover >= 50 mm (ldh x 0.7)",
            value=False,
            disabled=not hook_ldh,
            help="S304-14 12.4.5.3(b) / S304:24 13.4.5.3 b): ldh x 0.7 where the side cover normal to the plane of the "
                 "hook is at least 60 mm and, for a 90-degree hook, the cover on the bar extension beyond the hook is at "
                 "least 50 mm. Used only for a 20M or 25M bar hooked at the wall end in running bond: in S304-14 for Vs "
                 "and the seismic minimum steel, in S304:24 for the seismic minimum steel only.",
        )
        hook_ties = hook_factors[1].checkbox(
            "20M/25M hook: enclosed by 3 ties at <= 3 db (ldh x 0.8)",
            value=False,
            disabled=not hook_ldh,
            help="S304-14 12.4.5.3(c) / S304:24 13.4.5.3 c): ldh x 0.8 where the hook is enclosed by at least three ties "
                 "spaced at no more than 3 db along a length at least equal to the inside diameter of the hook. Not "
                 "where both the side cover and the top (bottom) cover over the hook are under 60 mm: 12.4.5.4 / "
                 "13.4.5.4 then requires those ties and the 0.8 factor does not apply. The app does not check those "
                 "covers.",
        )
        beam_layout = st.columns(2)
        bars_per_beam = beam_layout[0].number_input(
            "Bars per bond beam",
            min_value=1,
            value=None,
            step=1,
            disabled=not bond_beams,
            help="S304-14 12.4.2.3 / S304:24 13.4.2.3 (dcs): one bar develops against the bond-beam level pitch, two or "
                 "more against their spacing inside the beam; Av at each level must equal bars x Ab. Blank / not "
                 "declared = no credit for Av above one bar (F-074).",
        )
        beam_clear_spacing = beam_layout[1].number_input(
            "Clear spacing of the bars inside a bond beam (mm)",
            min_value=1.0,
            value=None,
            step=5.0,
            disabled=not bond_beams,
            help="Required for two or more bars per bond beam: dcs = 2/3 of their c/c spacing (12.4.2.3 / 13.4.2.3). "
                 "Blank / not declared = no credit (the bond-beam Vs is not credited).",
        )
        grout_courses = not (wall_type == FULL_GROUT or (wall_type == URM and unreinforced_condition == engine.URM_FULL_SOLID))
        beam_courses = beam_layout[0].number_input(
            "Bond-beam courses above the checked section",
            min_value=0,
            value=None,
            step=1,
            disabled=not bond_beams or not grout_courses,
            help="S304-14 2.2 / S304:24 3.1 (bond beam = grouted course): the grout of each course above the section "
                 "is added to the self-weight of a wall with ungrouted cells, and so to D_cnt (F-042). Blank / not "
                 "declared = no grout credit and the self-weight basis is INCOMPLETE.",
        )
        beam_course_size = beam_layout[1].number_input(
            "Bond-beam course height (mm)",
            min_value=1.0,
            value=None,
            step=10.0,
            disabled=not bond_beams or not grout_courses,
            help="Height of one grouted bond-beam course; no default (F-042). Blank / not declared = no grout credit.",
        )
        joint_wire_diameter = st.number_input("Joint-wire diameter (mm)", min_value=3.0, value=3.65, step=0.05, disabled=horizontal_type != "Joint reinforcement")
        wire = st.columns(2)
        joint_wire_deformed = wire[0].checkbox(
            "Joint wire is deformed (knurled)",
            value=True,
            disabled=horizontal_type != "Joint reinforcement",
            help="S304-14 12.4.2.2 / S304:24 13.4.2.2: smooth wire needs 2.0 x the deformed-wire development length; "
                 "hot-dip galvanized wire counts as deformed only where tests show it (Note to 12.4.2.1 / 13.4.2.1).",
        )
        provided_wire_lap = wire[1].number_input(
            "Joint-wire splice lap (mm)",
            min_value=1.0,
            value=None,
            step=25.0,
            disabled=horizontal_type != "Joint reinforcement",
            help="S304-14 10.15.3 / S304:24 11.15.3: wire counts as horizontal reinforcement only where spliced with a "
                 "Class B lap, max(300 mm, 1.3 ld) (12.5.4.2 / 13.5.4.2). Blank / not entered = the lap item is "
                 "INCOMPLETE and the wire is not credited.",
        )
        joint_fgr = st.number_input(
            "Joint-reinforcement f'gr in Type N mortar (MPa)",
            min_value=0.1,
            value=None,
            step=1.0,
            disabled=horizontal_type != "Joint reinforcement" or mortar != "Type N",
            help="S304-14 12.4.1.3 / S304:24 13.4.1.3: wire in Type S mortar develops with f'gr = 10 MPa; Type N mortar "
                 "needs the declared value. Blank / not declared = no credit (the joint reinforcement is not credited).",
        )
        # ERV-1: joint reinforcement needs no end anchorage (S304-14 10.15.3 / S304:24 11.15.3), so there is no
        # anchorage tick; continuity is confirmed below and the Class B lap is entered above (G6).
        horizontal_continuous = st.checkbox(
            "Horizontal reinforcement continuous along wall and at top",
            value=False,
            disabled=horizontal_type == "None",
            help="Joint reinforcement: continuous, with prefabricated corner and intersection pieces (S304-14 10.15.3 "
                 "/ S304:24 11.15.3); no end hook or mechanical anchorage is needed; the Class B lap is checked from "
                 "the splice lap entered above. Bond-beam bars: continuous along the wall and at the top connection "
                 "(10.15.1.4 / 11.15.1.4).",
        )
        top_bar_choice = st.selectbox(
            "Fresh grout below the bond-beam bars (bar-location factor k1)",
            ["Not declared (k1 = 1.3 used)", "More than 300 mm: k1 = 1.3", "300 mm or less: k1 = 1.0"],
            disabled=not bond_beams,
            help="12.4.2.5(a) / 13.4.2.5(a). Declare the condition; until then the larger k1 = 1.3 is used.")
        # UI-6: three-way value; None = not declared (1.3 used, and the results say so).
        horizontal_top_bar = (None if top_bar_choice.startswith("Not declared")
                              else top_bar_choice.startswith("More than 300 mm"))
        epoxy_horizontal = st.checkbox(
            "Bond-beam bars are epoxy coated",
            value=False,
            disabled=not bond_beams,
            help="S304-14 12.4.2.5(b) / S304:24 13.4.2.5 b): k2 = 1.5 with clear cover < 3 db or clear spacing < 6 db, "
                 "1.2 for other epoxy-coated bars; k1 k2 need not exceed 1.7.",
        )
        shear_method = st.selectbox("S304:24 shear method", ["Use lower of simplified and general", "Simplified", "General"])
        grout_choice = st.selectbox("Grout type for general shear", ["Not declared", "Coarse", "Fine"],
                                    help="ze = ga zs with ga 1.4 (coarse) or 1.7 (fine). Not declared: the General method "
                                         "is refused, a general route forced by axial tension uses fine grout and is "
                                         "INCOMPLETE, and the 'lower of' candidate uses 1.4 bounded by the simplified route.")
        grout_type = None if grout_choice == "Not declared" else grout_choice
        squat_distribution = st.checkbox("Squat-wall shear is distributed along the full length", value=False, disabled=height >= length, help="Required to use the increased 2014 shear cap, or the increased unreinforced 2024 shear cap.")
        stack_supplied = False
        stack_area = 0.0
        if bond_pattern == "Stack pattern":
            with st.expander("Vertical head-joint reinforcement", expanded=True):
                stack_supplied = st.checkbox("Head-joint crossing reinforcement is supplied", value=False)
                stack_area = st.number_input("Total developed area crossing assessed head joint (mm2)", min_value=0.0, value=0.0, step=100.0)
                st.caption("Enter the concurrent vertical joint shear with each load case, or each unfactored contribution.")

        st.header("Direct-case counteracting dead load")
        # G11 (loads M-2): no default dead load; blank leaves the Pd of direct
        # rows without their own D_cnt not supplied (Pd source "Not supplied").
        dead_above = st.number_input("Unfactored counteracting dead load above wall D_cnt (kN)", min_value=0.0, value=None,
                                     step=10.0, placeholder="blank: enter the project's value",
                                     help="Permanent dead load only: no partition allowance, no counteractive soil, "
                                          "no live or snow load. No default: blank leaves sliding and the "
                                          "Pd-dependent shear INCOMPLETE for direct rows without their own D_cnt.")
        include_self_weight = st.checkbox("Add the calculated wall self-weight to D_cnt", value=True)
        st.caption("Used for direct cases whose row leaves D_cnt blank; generated cases form D_cnt from D and the "
                   "self-weight. Each case's Pd = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb + N_up in every combination "
                   "(register I-1): N_lat is that case's signed factored W/E axial load (entered in the case table; "
                   "blank leaves sliding and the Pd-dependent shear routes INCOMPLETE), N_cb its declared "
                   "coupling-beam part and N_up the factored uplift of its other loads. Live and snow compression "
                   "never enters Pd, the checks use min(Pd, Pf) (register I-3), and the entered Pf is never increased "
                   "automatically. The results table shows each case's Pd source.")

        st.header("Sliding shear")
        sliding_surface = st.selectbox(
            "Sliding surface roughness",
            ["Masonry / roughened concrete (mu = 1.0)", "Smooth concrete / bare steel (mu = 0.7)"],
            disabled=bool(flashing),
            help="mu = 1.0 or 0.7 (S304-14 7.10.5.1 / 10.10.5.1; S304:24 8.10.5 / 11.10.5.1). With a flashing at the "
                 "checked section the entered flashing coefficient below is used instead.",
        )
        flashing_mu = st.number_input(
            "Friction coefficient mu of the flashing material",
            min_value=0.01,
            max_value=1.0,
            value=None,
            step=0.05,
            placeholder="Required with a flashing",
            disabled=not flashing,
            help="Notes to S304-14 7.10.5.1 and 10.10.5 / S304:24 8.10.5 and 11.10.5: where flashings reduce the "
                 "friction, mu is based on the flashing material. No default: blank leaves the sliding check "
                 "INCOMPLETE.",
        )
        sliding_plane = st.selectbox("Sliding plane", ["Base/support joint", "Between masonry courses"])
        st.caption("Between courses, Auc is computed for each case from its Pf and Mf (in-plane loads only; "
                   "S304-14 7.10.5.1, S304:24 8.10.5 and 3.2). A reduced value, or a confirmed larger one, is "
                   "entered per case under \"Case-specific inputs and linked OOP results\".")

        with st.expander("Development, splices, and constructability"):
            in_situ_grout = st.number_input("In-situ grout strength f'gr (MPa)", min_value=1.0, value=20.0, step=1.0)
            hollow_core = float(thickness - 2.0 * face_shell)
            keyed_seed("least_clear_cell_dimension", float(min(100.0, hollow_core)))
            clamp_keyed("least_clear_cell_dimension", 1.0, hollow_core,
                        "Least clear cell dimension reduced from {old:g} mm to the hollow core t - 2 tf = {new:g} mm.")
            clear_cell = st.number_input("Least clear reinforced-cell dimension (mm) - reference value, confirm", min_value=1.0,
                                         step=5.0, key="least_clear_cell_dimension",
                                         help="Prefilled with min(100, t - 2 tf); declare the selected unit's clear cell. "
                                              "An entered value is kept when t or tf change.")
            epoxy = st.checkbox("Vertical bars and base dowels are epoxy coated (not bond-beam bars)", value=False,
                                help="Vertical bars and unreinforced-wall base dowels: k2 = 1.5 with clear cover < 3 db "
                                     "or clear spacing < 6 db, 1.2 otherwise (S304-14 12.4.2.5(b) / S304:24 13.4.2.5 b)). "
                                     "Bond-beam bars have their own box under Horizontal shear reinforcement (ER-3).")
            vertical_development = st.number_input("Available vertical development (mm)", min_value=1.0, value=1200.0, step=50.0,
                                                   help="Embedment available on each side of the critical section: the "
                                                        "vertical bars of a reinforced wall, or the base dowels of an "
                                                        "unreinforced wall.")
            horizontal_development = st.number_input(
                "Available horizontal development (mm): straight, or to the outside of a hook", min_value=1.0,
                value=600.0, step=50.0,
                help="What this length measures depends on the steel. Joint wire, stack-pattern head-joint steel and "
                     "bond-beam bars without a declared end anchorage: straight embedment on each side of the critical "
                     "section, or of the head joint (ld). Running-bond bond-beam bars of 20M or 25M hooked at the wall "
                     "end: length from the critical section to the outside of the hook (ldh, 12.4.5 / 13.4.5; in "
                     "S304:24 for the seismic minimum steel only). Running-bond bond-beam bars with mechanical "
                     "anchorage or a 10M / 15M hook do not need it (12.4.11.2 / 13.4.11.2); their ld is then shown for "
                     "information.")
            splice_present = st.checkbox("Vertical tension lap splice present", value=False)
            splice_class = st.selectbox("Splice class", ["B", "A"], disabled=not splice_present)
            class_a_confirmed = st.checkbox("Class A: As provided/required >= 2 and at most 50% spliced", value=False, disabled=not splice_present or splice_class != "A")
            lap_length = st.number_input("Provided lap length (mm)", min_value=1.0, value=None, step=50.0, disabled=not splice_present,
                                         help="Blank = not entered: the lap-splice check is INCOMPLETE.")
            # G9 (A11): 12.5.2.2 / 13.5.2.2.
            lap_same_cell = st.checkbox(
                "Lapped bars in the same cell, within min(lap / 5, 150 mm)", value=False,
                disabled=not splice_present or not reinforced,
                help="S304-14 12.5.2.2 / S304:24 13.5.2.2: non-contact lapped bars are placed in the same cell and not "
                     "farther apart than 1/5 of the required lap length or 150 mm. Review item, used only with a "
                     "splice; unchecked = not confirmed.")
            bars_continuous = st.checkbox("Vertical bars continuous over wall height", value=True)
            termination_extension = st.number_input(
                "Available extension past flexural cutoff (mm)", min_value=0.0, value=None, step=100.0,
                disabled=bars_continuous,
                help="S304-14 12.4.8.3 / S304:24 13.4.8.3: terminated bars extend max(d, 12 db) past the point where "
                     "they are no longer needed for flexure (d = depth of the extreme tension bar). Blank = not "
                     "entered: the item is INCOMPLETE.")
            # G7 (A5, ER-9): terminated vertical bars (register I-20).
            cut_off = not bars_continuous and reinforced
            minimum_vertical_continuous = st.checkbox(
                "Minimum vertical reinforcement continues over the wall height (loadbearing) or between lateral "
                "supports (non-loadbearing)",
                value=False, disabled=not cut_off,
                help="S304-14 10.15.1.2 (a)/(b) / S304:24 11.15.1.2 a)/b): where vertical reinforcement resists "
                     "flexural tension, the 10.15.1.1 / 11.15.1.1 minimum is continuous over the height of a "
                     "loadbearing wall, or between lateral supports of a non-loadbearing wall; only steel above that "
                     "minimum may be terminated (Note to the clause). Review item, used only when the bars are not "
                     "continuous.")
            # G9 (R2, audit 027ce19).
            seismic_vertical_continuous = st.checkbox(
                "Bars that continue over the full height meet the seismic minimum ratios and spacing",
                value=False, disabled=not cut_off,
                help="S304-14 16.4.5.3 / S304:24 17.4.5.3 (16.5.2 / 17.5.2 for conventional construction): the vertical "
                     "seismic reinforcement is continuous; bars beyond it may be cut off under 12.4.8 / 13.4.8. Which "
                     "bars continue is not modelled: tick when the continuing bars alone give the 16.4.5.1 / 17.4.5.1 "
                     "ratios (0.067 % vertical, 0.2 % vertical plus horizontal) and meet the seismic spacing limit. "
                     "Used only when the bars are not continuous and a seismic spacing rule applies.")
            continuing_embedment = st.number_input(
                "Embedment of continuing bars past the point where the cut-off bars are no longer needed (mm)",
                min_value=0.0, value=None, step=100.0, disabled=not cut_off,
                help="S304-14 12.4.8.4 / S304:24 13.4.8.4: continuing bars need ld + max(d, 12 db) beyond the point "
                     "where the terminated bars are no longer needed for flexure (d = depth of the extreme tension "
                     "bar; continuing bars taken as the vertical bar size and fy). Blank = not entered: the item is "
                     "INCOMPLETE.")
            cutoff_area_ratio = st.number_input(
                "Cut-off area ratio beta_b", min_value=0.01, max_value=1.0, value=1.0, step=0.05, disabled=not cut_off,
                help="S304-14 12.4.8.5 / S304:24 13.4.8.5: bars are not cut off in a tension zone unless a) Vf <= "
                     "2/3 Vr, or b) horizontal steel in excess of that required for shear is at least bw s/(3 fy) "
                     "(S304-14) / t s/(3 fy) (S304:24) with s <= d/(8 beta_b), d to the centroid of the "
                     "tension steel (S304-14) or to the end bar (S304:24 3.2). beta_b = cut-off area / total "
                     "tension area at the section (S304-14 2.3; S304:24 3.2); 1.0 is the most restrictive value.")
            mortar_joint = st.number_input("Mortar-joint thickness (mm)", min_value=1.0, value=10.0, step=1.0)
            # G9 (A11, ERV-4; ER-13, UI M-3): construction confirmations.
            no_toothed_joints = st.checkbox(
                "No toothed joints in this shear wall", value=False,
                help="S304-14 7.1.4 / 10.1.3; S304:24 8.1.4 / 11.1.3: toothed joints are not used in shear walls, "
                     "except in single-storey buildings with the cells at the joint reinforced with at least a 10M "
                     "bar and grouted solid. Review item; unchecked = not confirmed.")
            a371_confirmed = st.checkbox(
                "CSA A371 reinforcement clearance and placement confirmed", value=False,
                help="S304-14 12.1.6 / S304:24 13.1.6: reinforcement is detailed, fabricated and installed to CSA "
                     "A371. A371 is not supplied, so its clearance and placement limits are not computed; the S304 "
                     "bar-fit checks do not establish A371 compliance (register I-21). Review item for a wall with "
                     "vertical bars, horizontal steel or base dowels; unchecked = not confirmed.")

        with st.expander("Wall connections"):
            base_connection = st.checkbox("Wall-to-foundation force transfer confirmed", value=False)
            top_connection = st.checkbox("Wall-to-floor/roof force transfer confirmed", value=False, disabled=free_standing)

        with st.expander("Self-weight material inputs"):
            masonry_density = st.number_input("Masonry material density (kg/m3)", min_value=1.0, value=2100.0, step=50.0)
            grout_density = st.number_input("Grout density (kg/m3)", min_value=1.0, value=2350.0, step=50.0)
            solid_fraction = st.number_input(
                "Unit solid fraction", min_value=0.01, max_value=1.0, value=0.56, step=0.01, disabled=semi_solid,
                help="Net volume fraction of the hollow units, for the self-weight. For semi-solid units the net-area "
                     "fraction entered under Masonry is used instead.")
            height_above = st.number_input(
                "Wall height above checked section (mm)", min_value=0.0, max_value=float(height), step=100.0,
                key="height_above_section",
                help="Use zero at the top joint; enter only the height above an intermediate joint. Equal to hw = the "
                     "base section, which follows hw; an entered value is kept when hw changes and reduced only when "
                     "it exceeds hw.")

    common = dict(
        wall_type=wall_type,
        length=float(length),
        height=float(height),
        unsupported_height=None if unsupported is None else float(unsupported),
        thickness=float(thickness),
        nominal_unit_strength=float(unit_strength),
        mortar_type=mortar,
        bond_pattern=bond_pattern,
        free_standing=bool(free_standing),
        unreinforced_condition=unreinforced_condition,
        unreinforced_precracked=bool(precracked and not reinforced),
        urm_tension_zone_confirmed=bool(tension_zone and not reinforced),
        partial_grout_method=partial_method,
        unit_geometry_confirmed=bool(unit_geometry_confirmed),
        face_shell_thickness=float(face_shell) if face_shell_declared else None,
        minimum_face_shell_thickness=None if minimum_face_shell is None else float(minimum_face_shell),
        grouted_cell_width=float(grouted_cell_width),
        bar_size=bar_size,
        bar_count=bar_count if reinforced else 0,
        end_bar_distance=float(end_distance),
        fy=float(fy),
        flexural_reinforcement_distributed=DISTRIBUTION_OPTIONS[distribution_choice] if reinforced else None,
        compression_reinforcement_tied=bool(compression_tied and reinforced),
        tie_arrangement_confirmed=bool(tie_arrangement and compression_tied and reinforced),
        ties_in_mortar_joints=bool(ties_in_joints and compression_tied and reinforced),
        tie_diameter=float(tie_diameter),
        tie_spacing=float(tie_spacing),
        tie_legs_perpendicular_to_t=(int(tie_legs) if tie_legs is not None and compression_tied and reinforced
                                     else None),
        horizontal_reinforcement_type=horizontal_type,
        horizontal_bar_size=horizontal_bar_size,
        horizontal_reinforcement_area=float(av) if horizontal_type != "None" else 0.0,
        horizontal_reinforcement_spacing=float(shear_spacing),
        horizontal_fy=float(horizontal_fy),
        horizontal_continuity_confirmed=bool(horizontal_continuous and horizontal_type != "None"),
        horizontal_top_bar=horizontal_top_bar if bond_beams else False,
        bond_beam_anchorage=BOND_BEAM_ANCHORAGE_OPTIONS[anchorage_choice] if bond_beams else None,
        hook_cover_factor_declared=bool(hook_cover and hook_ldh),
        hook_ties_factor_declared=bool(hook_ties and hook_ldh),
        bars_per_bond_beam=int(bars_per_beam) if bond_beams and bars_per_beam is not None else None,
        bond_beam_bar_clear_spacing=(float(beam_clear_spacing)
                                     if bond_beams and beam_clear_spacing is not None else None),
        bond_beam_levels_above_section=(int(beam_courses)
                                        if bond_beams and grout_courses and beam_courses is not None else None),
        bond_beam_course_height=(float(beam_course_size)
                                 if bond_beams and grout_courses and beam_course_size is not None else None),
        joint_reinforcement_fgr=(float(joint_fgr) if horizontal_type == "Joint reinforcement" and mortar == "Type N"
                                 and joint_fgr is not None else None),
        shear_method=shear_method,
        grout_type=grout_type,
        squat_shear_distribution_confirmed=bool(squat_distribution),
        stack_joint_area=float(stack_area) if stack_supplied else None,
        stack_vertical_shear=None,
        factored_axial=0.0,
        factored_moment=0.0,
        factored_shear=0.0,
        dead_load_compression=None,
        unfactored_dead_load_above=None if dead_above is None else float(dead_above),
        include_wall_self_weight_in_pd=bool(include_self_weight),
        height_above_section=float(height_above),
        masonry_density=float(masonry_density),
        grout_density=float(grout_density),
        unit_solid_fraction=float(semi_solid_fraction) if semi_solid else float(solid_fraction),
        sliding_friction=1.0 if "1.0" in sliding_surface else 0.7,
        sliding_plane=sliding_plane,
        uncracked_area_fraction=None,  # G8 (A6): computed per case; entered per case in the batch
        flashing_at_section=bool(flashing),
        flashing_friction=float(flashing_mu) if flashing and flashing_mu is not None else None,
        urm_dowel_count=urm_dowels if not reinforced else 0,
        vertical_bars_developed_at_base=bool(developed and reinforced),
        developed_vertical_bar_count=((None if developed_count is None else int(developed_count))
                                      if reinforced and developed else 0),
        in_situ_grout_strength=float(in_situ_grout),
        least_clear_cell_dimension=float(clear_cell),
        epoxy_coated_vertical_bars=bool(epoxy),
        epoxy_coated_horizontal_bars=bool(epoxy_horizontal and bond_beams),
        available_vertical_development=float(vertical_development),
        available_horizontal_development=float(horizontal_development),
        splice_present=bool(splice_present and reinforced),
        splice_class=splice_class,
        class_a_splice_confirmed=bool(class_a_confirmed),
        provided_lap_length=None if lap_length is None else float(lap_length),
        lap_bars_same_cell_confirmed=bool(lap_same_cell and splice_present and reinforced),
        vertical_bars_continuous=bool(bars_continuous),
        available_termination_extension=None if termination_extension is None else float(termination_extension),
        minimum_vertical_continuous_confirmed=bool(minimum_vertical_continuous and cut_off),
        seismic_vertical_continuous_confirmed=bool(seismic_vertical_continuous and cut_off),
        continuing_bar_embedment=(float(continuing_embedment)
                                  if cut_off and continuing_embedment is not None else None),
        cutoff_area_ratio=float(cutoff_area_ratio),
        joint_wire_diameter=float(joint_wire_diameter),
        joint_wire_deformed=bool(joint_wire_deformed),
        provided_wire_lap=(float(provided_wire_lap) if horizontal_type == "Joint reinforcement"
                           and provided_wire_lap is not None else None),
        mortar_joint_thickness=float(mortar_joint),
        no_toothed_joints_confirmed=bool(no_toothed_joints),
        a371_confirmed=bool(a371_confirmed),
        base_connection_confirmed=bool(base_connection),
        top_connection_confirmed=bool(top_connection),
        oop_check_provided=False,
        oop_stability_passed=False,
    )
    batch_ui.render_batch(WallInput(**common))

    st.caption(f"Build {BUILD_MARKER}")


if __name__ == "__main__":
    main()
