"""CSA S304 in-plane masonry wall design engine.

The engine is independent of Streamlit.  It covers rectangular, solid wall
segments without openings for the three public routes in the UI:

* unreinforced concrete block masonry (hollow, fully grouted, full solid or
  semi-solid units);
* fully grouted reinforced concrete masonry; and
* partially grouted reinforced concrete masonry.

Lengths are millimetres, stresses are MPa, forces are kN, and moments are
kN-m unless a field says otherwise.  Compression is positive.  The tool is a
validated draft, not a substitute for project-specific engineering review.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal


Edition = Literal["S304-14", "S304:24"]
WallType = Literal[
    "Unreinforced masonry",
    "Fully grouted reinforced masonry",
    "Partially grouted reinforced masonry",
]
CheckLevel = Literal["pass", "warning", "blocked"]

PHI_M = 0.60
PHI_S = 0.85
E_S = 200_000.0
EPS_MU = 0.003
ECCENTRICITY_LIMIT = 0.33

BAR_PROPERTIES = {
    "10M": (100.0, 11.3),
    "15M": (200.0, 16.0),
    "20M": (300.0, 19.5),
    "25M": (500.0, 25.2),
}
BAR_AREAS = {size: values[0] for size, values in BAR_PROPERTIES.items()}

# Concrete masonry values from the edition-specific CSA S304 Table 4 routes.
# Each pair is (ungrouted, fully grouted), in MPa.
_FM_TABLE: dict[Edition, dict[str, dict[float, tuple[float, float]]]] = {
    "S304-14": {
        "Type S": {
            10.0: (6.5, 5.0),
            15.0: (10.0, 7.5),
            20.0: (13.0, 10.0),
            30.0: (17.5, 13.5),
        },
        "Type N": {
            10.0: (6.0, 4.5),
            15.0: (8.0, 6.0),
            20.0: (10.0, 7.5),
            30.0: (12.0, 9.0),
        },
    },
    "S304:24": {
        "Type S": {
            10.0: (7.5, 6.0),
            15.0: (12.0, 9.0),
            20.0: (15.5, 12.0),
            30.0: (20.5, 16.0),
        },
        "Type N": {
            10.0: (7.0, 5.5),
            15.0: (9.5, 7.0),
            20.0: (12.0, 9.0),
            30.0: (14.0, 10.5),
        },
    },
}

# Unreinforced section conditions. "Solid concrete block unit" covers both full
# solid (100 % net) and semi-solid (>= 75 % and < 100 % net) units: S304-14
# 2.2 (PDF p26-27), S304:24 3.1 (p31). The old "Solid units" label is kept as
# an alias of the full solid condition (audit 2026-12-03, A3).
URM_HOLLOW = "Hollow ungrouted"
URM_GROUTED = "Fully grouted hollow"
URM_FULL_SOLID = "Full solid units (100 % net)"
URM_SEMI_SOLID = "Semi-solid units (full mortar bedding)"
URM_CONDITION_ALIASES = {"Solid units": URM_FULL_SOLID}

# Table 5, normal to the bed joints (S304-14 PDF p132; S304:24 p150): hollow,
# full solid and semi-solid concrete block take the "Concrete brick and block"
# row; grouted hollow block takes "Grouted hollow block and brick".
_FT_TABLE = {
    URM_HOLLOW: {"Type S": 0.40, "Type N": 0.30},
    URM_GROUTED: {"Type S": 0.65, "Type N": 0.50},
    URM_FULL_SOLID: {"Type S": 0.40, "Type N": 0.30},
    URM_SEMI_SOLID: {"Type S": 0.40, "Type N": 0.30},
}


@dataclass(frozen=True)
class WallInput:
    edition: Edition = "S304-14"
    wall_type: WallType = "Fully grouted reinforced masonry"
    length: float = 5000.0
    height: float = 5000.0
    thickness: float = 190.0
    nominal_unit_strength: float = 15.0
    mortar_type: str = "Type S"
    bond_pattern: str = "Running bond"
    free_standing: bool = False
    unreinforced_condition: str = "Hollow ungrouted"
    unreinforced_precracked: bool = False
    partial_grout_method: str = "Use lower of discrete and smeared"
    unit_geometry_confirmed: bool = False
    face_shell_thickness: float = 36.2
    grouted_cell_width: float = 200.0
    bar_size: str = "15M"
    bar_count: int = 5
    end_bar_distance: float = 100.0
    fy: float = 400.0
    compression_reinforcement_tied: bool = False
    tie_arrangement_confirmed: bool = False
    tie_diameter: float = 3.65
    tie_spacing: float = 200.0
    horizontal_reinforcement_type: str = "None"
    horizontal_bar_size: str = "10M"
    horizontal_reinforcement_area: float = 0.0
    horizontal_reinforcement_spacing: float = 200.0
    horizontal_fy: float = 400.0
    horizontal_anchorage_confirmed: bool = False
    horizontal_continuity_confirmed: bool = False
    horizontal_top_bar: bool = False
    shear_method: str = "Use lower of simplified and general"
    grout_type: str = "Coarse"
    squat_shear_distribution_confirmed: bool = False
    stack_joint_area: float | None = None
    stack_vertical_shear: float | None = None
    factored_axial: float = 200.0
    factored_moment: float = 1000.0
    factored_shear: float = 200.0
    dead_load_compression: float | None = None
    unfactored_dead_load_above: float = 150.0
    include_wall_self_weight_in_pd: bool = True
    height_above_section: float | None = None
    masonry_density: float = 2100.0
    grout_density: float = 2350.0
    unit_solid_fraction: float = 0.56
    sliding_friction: float = 1.0
    sliding_plane: str = "Base/support joint"
    # A6: Auc/Ae for between-course sliding. None = computed from the section
    # state at Pf and Mf; an entered value larger than that gives a warning.
    uncracked_area_fraction: float | None = None
    vertical_bars_developed_at_base: bool = True
    developed_vertical_bar_count: int | None = None
    in_situ_grout_strength: float = 20.0
    least_clear_cell_dimension: float = 100.0
    epoxy_coated_vertical_bars: bool = False
    # A7: coating factor k2 of 12.4.2.5(b) / 13.4.2.5 b) for bond-beam bars.
    epoxy_coated_horizontal_bars: bool = False
    available_vertical_development: float = 1200.0
    available_horizontal_development: float = 600.0
    splice_present: bool = False
    splice_class: str = "B"
    class_a_splice_confirmed: bool = False
    provided_lap_length: float = 1200.0
    vertical_bars_continuous: bool = True
    available_termination_extension: float = 5000.0
    # A5: used only when vertical bars are terminated within the height.
    # 10.15.1.2 (a)/(b) / 11.15.1.2 a)/b): the minimum vertical steel continues.
    minimum_vertical_continuous_confirmed: bool = False
    # 12.4.8.4 / 13.4.8.4: embedment of the continuing bars beyond the point
    # where the terminated bars are no longer needed for flexure, mm.
    continuing_bar_embedment: float | None = None
    # 12.4.8.5 b) / 13.4.8.5 b): beta_b = area cut off / total tension area at
    # the cut-off section (1.0 is the most restrictive value).
    cutoff_area_ratio: float = 1.0
    joint_wire_diameter: float = 3.65
    # A10: joint wire spliced with a Class B lap (10.15.3 / 11.15.3).
    # Deformed (knurled) wire; smooth wire doubles ld (12.4.2.2 / 13.4.2.2).
    joint_wire_deformed: bool = True
    provided_wire_lap: float = 400.0
    mortar_joint_thickness: float = 10.0
    base_connection_confirmed: bool = False
    top_connection_confirmed: bool = False
    oop_check_provided: bool = False
    oop_utilization: float = 0.0
    oop_stability_passed: bool = False
    # Seismic scope gate (audit 2026-12-03, A1). S304-14 uses the NBCC 2015
    # seismic hazard index IEFaSa(0.2); S304:24 uses the NBCC Seismic Category.
    # None means "not stated" and blocks the result for that edition.
    ie_fa_sa02: float | None = None
    seismic_category: str | None = None
    seismic_conventional_construction: bool = False
    seismic_sfrs_confirmed: bool = False
    # Review 2026-12-03: used only when vertical bars are cut off within the
    # height and a seismic spacing rule applies. 16.4.5.3 / 17.4.5.3 (16.5.2 /
    # 17.5.2): the seismic reinforcement shall be continuous; the designer
    # confirms that the continuing bars alone meet the seismic rules.
    seismic_vertical_continuous_confirmed: bool = False
    urm_not_combined_confirmed: bool = False
    # Construction confirmations (audit 2026-12-03, A11).
    no_toothed_joints_confirmed: bool = False
    lap_bars_same_cell_confirmed: bool = False
    ties_in_mortar_joints: bool = False
    # Materials and unreinforced walls (audit 2026-12-03, group 2).
    # A4: a flashing goes through the wall at the checked section.
    flashing_at_section: bool = False
    # B3: vertical dowels (size bar_size, strength fy) crossing the support
    # joint of an unreinforced wall; used only in base sliding, never in flexure.
    urm_dowel_count: int = 0

    def __post_init__(self) -> None:
        # Accept the pre-2026-12-03 label "Solid units" as the full solid
        # condition (A3); results then carry the current label.
        if isinstance(self.unreinforced_condition, str) and self.unreinforced_condition in URM_CONDITION_ALIASES:
            object.__setattr__(self, "unreinforced_condition", URM_CONDITION_ALIASES[self.unreinforced_condition])


SEISMIC_CATEGORIES = ("SC1", "SC2", "SC3", "SC4")


@dataclass(frozen=True)
class Segment:
    x0: float
    x1: float
    effective_thickness: float
    fm: float
    grouted: bool


@dataclass(frozen=True)
class SectionProperties:
    area: float
    gross_area: float
    centroid: float
    inertia: float
    section_modulus: float
    weighted_fm: float
    grout_fraction: float
    grouted_length_fraction: float
    gamma_g: float
    bar_positions: tuple[float, ...]
    bar_spacing: float | None
    fm_ungrouted: float
    fm_grouted: float
    ft: float
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class InteractionPoint:
    p: float
    m: float
    c: float | None
    branch: str


@dataclass(frozen=True)
class ShearResult:
    effective_depth: float
    moment_shear_ratio: float
    beta: float | None
    theta_degrees: float | None
    masonry_resistance: float
    steel_resistance: float
    uncapped_resistance: float
    maximum_resistance: float
    resistance: float
    required_horizontal_area: float | None
    minimum_horizontal_area_2024: float | None
    simplified_resistance: float | None
    general_resistance: float | None
    epsilon_x: float | None
    ze: float | None
    method: str
    stack_vertical_resistance: float | None = None
    # vm of 7.10.2.3 / 10.10.2.1 (S304-14) or 8.10.2.3 (S304:24, unreinforced),
    # MPa; None for the S304:24 reinforced-wall (11.10.2) routes.
    masonry_shear_strength: float | None = None
    # B1: whether horizontal reinforcement is "required to resist in-plane
    # shear" (10.15.1.4 / 11.15.1.4), and Vr (kN) of the same wall with no
    # horizontal steel. None for unreinforced walls.
    horizontal_steel_required: bool | None = None
    resistance_without_horizontal: float | None = None
    # B4 (S304:24 fully grouted, Pf < 0): stress at the flexural compression
    # face Pf/Ae + Mf/S (MPa, compression positive) and whether eps_x was
    # doubled by 11.10.2.6.3 e). None when not evaluated.
    compression_face_stress: float | None = None
    epsilon_x_doubled: bool | None = None
    # Pd used in diagonal shear, kN: 0 under net uplift (Pf < 0).
    diagonal_shear_pd: float | None = None


@dataclass(frozen=True)
class SlidingResult:
    resistance: float
    reinforced_route: float
    bond_route: float | None
    uncracked_area: float
    required_dowel_area: float
    developed_vertical_area: float
    method: str
    uncracked_area_basis: str = ""
    computed_uncracked_area: float | None = None


@dataclass(frozen=True)
class DetailingResult:
    vertical_development_required: float
    horizontal_development_required: float | None
    lap_required: float | None
    termination_extension_required: float
    vertical_clearance_limit: float
    vertical_bar_diameter: float
    horizontal_bar_diameter: float | None
    # A8: vertical_development_required and lap_required above are the
    # governing values; the parts below show where they come from. The
    # compression values are None unless tied compression steel is credited.
    vertical_tension_development: float | None = None
    vertical_compression_development: float | None = None
    tension_lap_required: float | None = None
    compression_lap_required: float | None = None
    compression_lap_confined: bool | None = None
    # A10: joint wire ld and Class B lap; None without joint reinforcement or
    # where the standard gives no f'gr for the mortar (Type N).
    joint_wire_development: float | None = None
    joint_wire_lap_required: float | None = None
    # A5: 12.4.8.4 / 13.4.8.4 embedment ld + max(d, 12 db) of the continuing
    # bars; None when the vertical bars are continuous or the wall is
    # unreinforced.
    continuing_embedment_required: float | None = None


@dataclass(frozen=True)
class StabilityResult:
    combined_utilization: float | None
    oop_check_provided: bool
    oop_stability_passed: bool


@dataclass(frozen=True)
class Check:
    level: CheckLevel
    title: str
    detail: str
    clause: str


@dataclass(frozen=True)
class TraceEntry:
    variable: str
    value: str
    unit: str
    equation: str
    clause: str


@dataclass(frozen=True)
class WallResult:
    wall: WallInput
    section: SectionProperties
    curve: tuple[InteractionPoint, ...]
    alternate_curve: tuple[InteractionPoint, ...] | None
    axial_cap: float
    tension_cap: float
    moment_resistance: float | None
    alternate_moment_resistance: float | None
    pm_utilization: float | None
    shear: ShearResult
    sliding: SlidingResult
    detailing: DetailingResult
    stability: StabilityResult
    self_weight: float
    pd: float
    sliding_resistance: float
    sliding_utilization: float | None
    checks: tuple[Check, ...]
    trace: tuple[TraceEntry, ...]


class CalculationError(ValueError):
    pass


def beta_one(fm: float) -> float:
    return 0.8 if fm <= 20.0 else 0.8 - 0.01 * (fm - 20.0)


def _interpolate_strength(
    strength: float,
    values: dict[float, tuple[float, float]],
) -> tuple[float, float]:
    ordered = sorted(values.items())
    if strength < ordered[0][0]:
        raise CalculationError("Nominal unit strength below 10 MPa is outside Table 4.")
    if strength >= ordered[-1][0]:
        # Table 4 (S304-14 PDF p131; S304:24 p149): the top row is "30 or
        # more". Its footnote lets Clause 5.1.2 / 6.1.2 (tests) give more; the
        # app uses the table value.
        return ordered[-1][1]
    for (x0, y0), (x1, y1) in zip(ordered, ordered[1:]):
        if x0 <= strength <= x1:
            fraction = (strength - x0) / (x1 - x0)
            return tuple(a + fraction * (b - a) for a, b in zip(y0, y1))  # type: ignore[return-value]
    return ordered[-1][1]


def masonry_strengths(wall: WallInput) -> tuple[float, float]:
    return _interpolate_strength(
        wall.nominal_unit_strength,
        _FM_TABLE[wall.edition][wall.mortar_type],
    )


def _validate(wall: WallInput) -> None:
    positive = {
        "length": wall.length,
        "height": wall.height,
        "thickness": wall.thickness,
        "nominal unit strength": wall.nominal_unit_strength,
        "face-shell thickness": wall.face_shell_thickness,
        "horizontal reinforcement spacing": wall.horizontal_reinforcement_spacing,
        "steel yield strength": wall.fy,
        "horizontal steel yield strength": wall.horizontal_fy,
        "in-situ grout strength": wall.in_situ_grout_strength,
        "least clear cell dimension": wall.least_clear_cell_dimension,
        "available vertical development": wall.available_vertical_development,
        "available horizontal development": wall.available_horizontal_development,
        "provided lap length": wall.provided_lap_length,
        "provided joint-wire lap length": wall.provided_wire_lap,
        "masonry density": wall.masonry_density,
        "grout density": wall.grout_density,
    }
    for name, value in positive.items():
        if not math.isfinite(value) or value <= 0.0:
            raise CalculationError(f"{name.capitalize()} must be positive and finite.")
    for name, value in {
        "factored moment": wall.factored_moment,
        "factored shear": wall.factored_shear,
        "unfactored dead load above wall": wall.unfactored_dead_load_above,
        "horizontal reinforcement area": wall.horizontal_reinforcement_area,
        "OOP utilization": wall.oop_utilization,
        "available termination extension": wall.available_termination_extension,
    }.items():
        if not math.isfinite(value) or value < 0.0:
            raise CalculationError(f"{name.capitalize()} must be non-negative and finite.")
    if not math.isfinite(wall.factored_axial):
        raise CalculationError("Factored axial load must be finite.")
    if wall.dead_load_compression is not None and (
        not math.isfinite(wall.dead_load_compression) or wall.dead_load_compression < 0.0
    ):
        raise CalculationError("Factored dead-load compression override must be non-negative and finite.")
    if wall.continuing_bar_embedment is not None and (
        not math.isfinite(wall.continuing_bar_embedment) or wall.continuing_bar_embedment < 0.0
    ):
        raise CalculationError("Embedment of continuing bars must be non-negative and finite.")
    if not (math.isfinite(wall.cutoff_area_ratio) and 0.0 < wall.cutoff_area_ratio <= 1.0):
        raise CalculationError("The cut-off area ratio beta_b must be greater than 0 and no greater than 1.")
    if wall.edition not in _FM_TABLE:
        raise CalculationError(f"Unsupported edition: {wall.edition}.")
    if wall.mortar_type not in ("Type S", "Type N"):
        raise CalculationError("Choose Type S or Type N mortar.")
    if wall.bond_pattern not in ("Running bond", "Stack pattern"):
        raise CalculationError("Choose running bond or stack pattern.")
    if wall.unreinforced_condition not in _FT_TABLE:
        raise CalculationError("Choose a supported unreinforced masonry condition.")
    if wall.partial_grout_method not in (
        "Discrete",
        "Smeared",
        "Use lower of discrete and smeared",
    ):
        raise CalculationError("Choose a supported partial-grout method.")
    if wall.horizontal_reinforcement_type not in (
        "None",
        "Bond beam bars",
        "Joint reinforcement",
    ):
        raise CalculationError("Choose a supported horizontal reinforcement type.")
    if wall.shear_method not in (
        "Simplified",
        "General",
        "Use lower of simplified and general",
    ):
        raise CalculationError("Choose a supported S304:24 shear method.")
    if wall.grout_type not in ("Coarse", "Fine"):
        raise CalculationError("Choose coarse or fine grout.")
    if wall.sliding_plane not in ("Base/support joint", "Between masonry courses"):
        raise CalculationError("Choose a supported sliding plane.")
    if wall.wall_type not in (
        "Unreinforced masonry",
        "Fully grouted reinforced masonry",
        "Partially grouted reinforced masonry",
    ):
        raise CalculationError(f"Unsupported wall type: {wall.wall_type}.")
    if wall.face_shell_thickness * 2.0 >= wall.thickness:
        raise CalculationError("Two face shells must leave a positive hollow core width.")
    if not 0.0 < wall.sliding_friction <= 1.0:
        raise CalculationError("Sliding friction must be greater than zero and no greater than 1.0.")
    if wall.fy > 400.0:
        raise CalculationError("This release limits reinforcement to fy <= 400 MPa.")
    if wall.bar_size not in BAR_AREAS:
        raise CalculationError(f"Unsupported vertical bar size: {wall.bar_size}.")
    if wall.horizontal_bar_size not in BAR_AREAS:
        raise CalculationError(f"Unsupported horizontal bar size: {wall.horizontal_bar_size}.")
    if wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_fy > 400.0:
        raise CalculationError("Bond-beam reinforcing bars are limited to fy <= 400 MPa; wire is a separate material route.")
    if type(wall.bar_count) is not int or wall.bar_count < 0:
        raise CalculationError("Vertical-bar count must be a non-negative integer.")
    if wall.developed_vertical_bar_count is not None and type(wall.developed_vertical_bar_count) is not int:
        raise CalculationError("Developed vertical-bar count must be an integer.")
    if type(wall.urm_dowel_count) is not int or wall.urm_dowel_count < 0:
        raise CalculationError("The number of unreinforced-wall base dowels must be a non-negative integer.")
    for name, value in {
        "tie diameter": wall.tie_diameter,
        "tie spacing": wall.tie_spacing,
        "joint-wire diameter": wall.joint_wire_diameter,
        "mortar-joint thickness": wall.mortar_joint_thickness,
    }.items():
        if not math.isfinite(value) or value <= 0.0:
            raise CalculationError(f"{name.capitalize()} must be positive and finite.")
    for name, value in {
        "stack-joint reinforcement area": wall.stack_joint_area,
        "vertical shear at stack joint": wall.stack_vertical_shear,
        "wall height above checked section": wall.height_above_section,
    }.items():
        if value is not None and (not math.isfinite(value) or value < 0.0):
            raise CalculationError(f"{name.capitalize()} must be non-negative and finite.")
    if wall.height_above_section is not None and wall.height_above_section > wall.height:
        raise CalculationError("Height above the checked section cannot exceed the total wall height.")
    if wall.wall_type != "Unreinforced masonry":
        if wall.bar_count < 2:
            raise CalculationError("A reinforced wall requires at least two vertical bars.")
        if not 0.0 < wall.end_bar_distance < wall.length / 2.0:
            raise CalculationError("End-bar distance must lie inside both ends of the wall.")
        diameter = BAR_PROPERTIES[wall.bar_size][1]
        if wall.end_bar_distance < diameter / 2.0:
            raise CalculationError("Vertical bars must fit inside the wall ends.")
        if (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1) <= diameter:
            raise CalculationError("Vertical bars overlap at the entered spacing.")
    elif wall.factored_axial < 0.0:
        raise CalculationError("Unreinforced masonry is not credited with concentric axial-tension resistance.")
    if wall.wall_type == "Partially grouted reinforced masonry":
        if not math.isfinite(wall.grouted_cell_width) or wall.grouted_cell_width <= 0.0:
            raise CalculationError("Grouted-cell width must be positive and finite.")
        spacing = (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
        if wall.grouted_cell_width > spacing + 1.0e-9:
            raise CalculationError("Grouted cells overlap; reduce their width or the bar count.")
    if not 0.0 < wall.unit_solid_fraction <= 1.0:
        raise CalculationError("Unit solid fraction must be greater than zero and no greater than 1.0.")
    if (
        wall.wall_type == "Unreinforced masonry"
        and wall.unreinforced_condition == URM_SEMI_SOLID
        and not 0.75 <= wall.unit_solid_fraction < 1.0
    ):
        # Definition "Semi-solid concrete block unit": S304-14 2.2 (PDF p27),
        # S304:24 3.1 (p31): net area at least 75 %, but less than 100 %.
        raise CalculationError(
            "A semi-solid concrete block unit has a net area of at least 75% but less than 100% of the gross area "
            "(S304-14 2.2, S304:24 3.1): enter its net-area fraction from 0.75 to below 1.0."
        )
    if wall.uncracked_area_fraction is not None and (
        isinstance(wall.uncracked_area_fraction, bool)
        or not isinstance(wall.uncracked_area_fraction, (int, float))
        or not 0.0 <= wall.uncracked_area_fraction <= 1.0
    ):
        raise CalculationError("Uncracked area fraction must lie between zero and one.")
    if wall.horizontal_reinforcement_type == "None" and wall.horizontal_reinforcement_area > 0.0:
        raise CalculationError("Choose a horizontal reinforcement type when Av is non-zero.")
    if wall.developed_vertical_bar_count is not None and not 0 <= wall.developed_vertical_bar_count <= wall.bar_count:
        raise CalculationError("Developed vertical-bar count must be between zero and the total bar count.")
    if wall.splice_class not in ("A", "B"):
        raise CalculationError("Splice class must be A or B.")
    if wall.ie_fa_sa02 is not None and (
        isinstance(wall.ie_fa_sa02, bool)
        or not isinstance(wall.ie_fa_sa02, (int, float))
        or not math.isfinite(wall.ie_fa_sa02)
        or wall.ie_fa_sa02 < 0.0
    ):
        raise CalculationError("Seismic hazard index IEFaSa(0.2) must be non-negative and finite.")
    if wall.seismic_category is not None and wall.seismic_category not in SEISMIC_CATEGORIES:
        raise CalculationError("Seismic Category must be SC1, SC2, SC3 or SC4.")


def _bar_positions(wall: WallInput) -> tuple[float, ...]:
    if wall.wall_type == "Unreinforced masonry":
        return ()
    spacing = (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
    return tuple(wall.end_bar_distance + i * spacing for i in range(wall.bar_count))


def _partial_segments(
    wall: WallInput,
    fm_ungrouted: float,
    fm_grouted: float,
    positions: tuple[float, ...],
) -> tuple[Segment, ...]:
    half = wall.grouted_cell_width / 2.0
    intervals = [
        (max(0.0, x - half), min(wall.length, x + half))
        for x in positions
    ]
    boundaries = sorted({0.0, wall.length, *(v for pair in intervals for v in pair)})
    segments: list[Segment] = []
    for x0, x1 in zip(boundaries, boundaries[1:]):
        midpoint = (x0 + x1) / 2.0
        grouted = any(a <= midpoint <= b for a, b in intervals)
        segments.append(
            Segment(
                x0,
                x1,
                wall.thickness if grouted else 2.0 * wall.face_shell_thickness,
                fm_grouted if grouted else fm_ungrouted,
                grouted,
            )
        )
    return tuple(segments)


def section_properties(wall: WallInput, method: str | None = None) -> SectionProperties:
    _validate(wall)
    fm_ungrouted, fm_grouted = masonry_strengths(wall)
    positions = _bar_positions(wall)
    if wall.wall_type == "Fully grouted reinforced masonry":
        discrete_segments = (Segment(0.0, wall.length, wall.thickness, fm_grouted, True),)
    elif wall.wall_type == "Partially grouted reinforced masonry":
        discrete_segments = _partial_segments(wall, fm_ungrouted, fm_grouted, positions)
    else:
        if wall.unreinforced_condition == URM_HOLLOW:
            discrete_segments = (
                Segment(0.0, wall.length, 2.0 * wall.face_shell_thickness, fm_ungrouted, False),
            )
        elif wall.unreinforced_condition == URM_SEMI_SOLID:
            # Table 4 dagger note (S304-14 PDF p131; S304:24 p149): semi-solid
            # units use the effective cross-sectional area with the f'm of the
            # "Solid units or grouted hollow units" column. With full mortar
            # bedding the bedded area is the unit net area, Ae = fraction x lw x t
            # (7.3 p50 / 8.3 p58). Ungrouted, so gamma_g = min(Ae/Ag, 0.5) below
            # (7.10.2.1 p56 / 8.10.2.1 p63 item b).
            discrete_segments = (
                Segment(0.0, wall.length, wall.unit_solid_fraction * wall.thickness, fm_grouted, False),
            )
        else:
            # Fully grouted hollow or full solid units: whole thickness, solid/
            # grouted f'm, gamma_g = 1 (7.10.2.1 / 8.10.2.1 item a).
            discrete_segments = (
                Segment(0.0, wall.length, wall.thickness, fm_grouted, True),
            )

    discrete_area = sum(
        (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments
    )
    discrete_weighted_fm = sum(
        s.fm * (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments
    ) / discrete_area
    selected_method = method or (
        "Smeared" if wall.partial_grout_method == "Smeared" else "Discrete"
    )
    if wall.wall_type == "Partially grouted reinforced masonry" and selected_method == "Smeared":
        segments = (
            Segment(
                0.0,
                wall.length,
                discrete_area / wall.length,
                discrete_weighted_fm,
                False,
            ),
        )
    else:
        segments = discrete_segments

    area = sum((s.x1 - s.x0) * s.effective_thickness for s in segments)
    weighted_fm = sum(
        s.fm * (s.x1 - s.x0) * s.effective_thickness for s in segments
    ) / area
    centroid = sum(
        (s.x0 + s.x1) / 2.0 * (s.x1 - s.x0) * s.effective_thickness
        for s in segments
    ) / area
    inertia = sum(
        s.effective_thickness
        * (
            (s.x1 - s.x0) ** 3 / 12.0
            + (s.x1 - s.x0) * ((s.x0 + s.x1) / 2.0 - centroid) ** 2
        )
        for s in segments
    )
    section_modulus = inertia / max(centroid, wall.length - centroid)
    grouted_area = sum(
        (s.x1 - s.x0) * s.effective_thickness for s in discrete_segments if s.grouted
    )
    grouted_length = sum(
        s.x1 - s.x0 for s in discrete_segments if s.grouted
    )
    gross_area = wall.length * wall.thickness
    grout_fraction = grouted_area / area
    fully_grouted = grouted_length >= wall.length - 1.0e-8
    gamma_g = 1.0 if fully_grouted else min(area / gross_area, 0.5)
    bar_spacing = (
        (wall.length - 2.0 * wall.end_bar_distance) / (wall.bar_count - 1)
        if positions
        else None
    )
    return SectionProperties(
        area=area,
        gross_area=gross_area,
        centroid=centroid,
        inertia=inertia,
        section_modulus=section_modulus,
        weighted_fm=weighted_fm,
        grout_fraction=grout_fraction,
        grouted_length_fraction=grouted_length / wall.length,
        gamma_g=gamma_g,
        bar_positions=positions,
        bar_spacing=bar_spacing,
        fm_ungrouted=fm_ungrouted,
        fm_grouted=fm_grouted,
        ft=_flexural_tensile_strength(wall),
        segments=segments,
    )


def _flexural_tensile_strength(wall: WallInput) -> float:
    """ft normal to the bed joints for the checked section.

    5.2.1(a) (S304-14 PDF p47) / 6.2.1(a) (S304:24 p54): zero where flashings
    go through the wall (no test value is taken). Table 5 Note 1 (p132 /
    p150): 0.1 MPa for free-standing cantilever walls. Otherwise Table 5.
    """

    if wall.flashing_at_section:
        return 0.0
    if wall.free_standing:
        return 0.1
    return _FT_TABLE[wall.unreinforced_condition][wall.mortar_type]


def _ft_basis(wall: WallInput) -> str:
    if wall.flashing_at_section:
        text = "0: a flashing goes through the wall at the checked section (no test value)"
    elif wall.free_standing:
        text = "free-standing cantilever wall: limited to 0.1 MPa"
    else:
        row = "Grouted hollow block and brick" if wall.unreinforced_condition == URM_GROUTED else "Concrete brick and block"
        text = f"Table 5, normal to bed joints, {row}, {wall.mortar_type}"
    if wall.wall_type != "Unreinforced masonry":
        text += " (not used in reinforced flexure)"
    return text


def _ft_clause(wall: WallInput) -> str:
    if wall.flashing_at_section:
        return "5.2.1(a)" if wall.edition == "S304-14" else "6.2.1(a)"
    return "Table 5 Note 1" if wall.free_standing else "Table 5"


def _ties_required_in_grout(wall: WallInput) -> bool:
    """12.2.5 (S304-14 p98): ties in grout where IEFaSa(0.2) >= 0.75.
    13.2.5 (S304:24 p114): ties in grout in Seismic Category SC4."""

    if wall.edition == "S304-14":
        return wall.ie_fa_sa02 is not None and wall.ie_fa_sa02 >= 0.75
    return wall.seismic_category == "SC4"


def _tie_joint_limit(wall: WallInput) -> float:
    # 12.1.4 (S304-14 p97) / 13.1.4 (S304:24 p114), applied to ties in mortar
    # joints by 12.2.5 / 13.2.5: d <= the lesser of half the joint and 5 mm.
    return min(5.0, wall.mortar_joint_thickness / 2.0)


def _tie_location_ok(wall: WallInput) -> bool:
    if not wall.ties_in_mortar_joints:
        return True
    if _ties_required_in_grout(wall):
        return False
    return 3.0 <= wall.tie_diameter <= _tie_joint_limit(wall) + 1.0e-9


def _ties_qualify(wall: WallInput) -> bool:
    return (
        wall.compression_reinforcement_tied
        and wall.tie_arrangement_confirmed
        and wall.tie_diameter >= 3.65
        and wall.tie_spacing <= min(16.0 * BAR_PROPERTIES[wall.bar_size][1], 48.0 * wall.tie_diameter, wall.thickness)
        and _tie_location_ok(wall)
    )


def _axial_cap(wall: WallInput, section: SectionProperties) -> float:
    compression = sum(
        0.85 * PHI_M * s.fm * (s.x1 - s.x0) * s.effective_thickness
        for s in section.segments
    )
    if _ties_qualify(wall) and section.bar_positions:
        steel_area = len(section.bar_positions) * BAR_AREAS[wall.bar_size]
        compression += steel_area * (
            PHI_S * wall.fy - 0.85 * PHI_M * section.fm_grouted
        )
    return 0.80 * compression / 1000.0


def _tension_cap(wall: WallInput, section: SectionProperties) -> float:
    return (
        PHI_S
        * len(section.bar_positions)
        * BAR_AREAS[wall.bar_size]
        * wall.fy
        / 1000.0
    )


def _wall_self_weight(wall: WallInput, section: SectionProperties) -> float:
    height = wall.height if wall.height_above_section is None else wall.height_above_section
    gross_volume = wall.length * height * wall.thickness * 1.0e-9
    if wall.wall_type == "Unreinforced masonry" and wall.unreinforced_condition == URM_FULL_SOLID:
        mass = gross_volume * wall.masonry_density
    else:
        unit_mass = gross_volume * wall.unit_solid_fraction * wall.masonry_density
        grout_mass = (
            gross_volume
            * (1.0 - wall.unit_solid_fraction)
            * section.grouted_length_fraction
            * wall.grout_density
        )
        mass = unit_mass + grout_mass
    return mass * 9.81 / 1000.0


def _pd(wall: WallInput, self_weight: float) -> float:
    if wall.dead_load_compression is not None:
        return wall.dead_load_compression
    dead = wall.unfactored_dead_load_above
    if wall.include_wall_self_weight_in_pd:
        dead += self_weight
    return 0.9 * dead


def _dcs(
    wall: WallInput,
    section: SectionProperties,
    *,
    horizontal: bool,
) -> tuple[float, str]:
    """dcs of the development-length equation 12.4.2.3 / 13.4.2.3 (B6).

    S304-14 2.3 (PDF p30) and 12.4.2.3 (p99): the smaller of (a) the distance
    from the closest masonry surface to the centre of the bar being developed
    and (b) two-thirds of the centre-to-centre spacing of the bars being
    developed. For a bar centred in a grouted cell the inside face of the cell
    is the closest masonry surface, so the app keeps cell/2 (the 2014 wording
    also allows the outside face; cell/2 is the conservative reading).
    S304:24 3.2 (p35) and 13.4.2.3 (p115): (a) is measured from the OUTSIDE
    masonry surface, so the cell term is dropped: t/2 for a bar centred in the
    wall thickness, and the end distance for the end vertical bar.
    Returns (dcs in mm, basis text). Ktr = 0 throughout: Av alone does not
    establish Atr or n across a bond-splitting plane.
    """

    spacing = wall.horizontal_reinforcement_spacing if horizontal else (section.bar_spacing or wall.length)
    terms = [("t/2", wall.thickness / 2.0), ("2s/3", 2.0 * spacing / 3.0)]
    if not horizontal and section.bar_positions:
        # Unreinforced-wall dowels (B3) have no entered end distance or spacing.
        terms.append(("end distance", wall.end_bar_distance))
    if wall.edition == "S304-14":
        terms.insert(0, ("cell/2", wall.least_clear_cell_dimension / 2.0))
        surface = "closest masonry surface (cell face kept, conservative)"
    else:
        surface = "outside masonry surface (no cell term)"
    value = min(v for _, v in terms)
    basis = f"{surface}: min(" + ", ".join(f"{name} = {v:.1f}" for name, v in terms) + f") = {value:.1f} mm"
    return value, basis


def _development_factors(
    wall: WallInput,
    section: SectionProperties,
    *,
    horizontal: bool,
) -> tuple[float, float, float]:
    """k1, k2, k3 of 12.4.2.5 (S304-14 PDF p100) / 13.4.2.5 (S304:24 p116).

    k1 = 1.3 for horizontal bars with more than 300 mm of fresh grout cast
    below, else 1.0. k2 (coating) = 1.5 for epoxy-coated reinforcement with
    clear cover < 3 db or clear spacing between the bars being developed
    < 6 db, 1.2 for other epoxy-coated reinforcement, 1.0 uncoated; it applies
    to vertical bars and (A7) to bond-beam bars alike. Clear cover is taken to
    the face of the grouted cell or bond-beam channel, (least clear cell
    dimension - db)/2 (the conservative reading, as for vertical bars), and
    the clear spacing is s - db with one bar per cell or bond-beam level.
    k3 = 0.8 for 20M and smaller bars, 1.0 for 25M. The product k1 k2 need not
    exceed 1.7 (applied in _development_length).
    """

    if horizontal:
        size = wall.horizontal_bar_size
        spacing = wall.horizontal_reinforcement_spacing
        epoxy = wall.epoxy_coated_horizontal_bars
    else:
        size = wall.bar_size
        spacing = section.bar_spacing or wall.length
        epoxy = wall.epoxy_coated_vertical_bars
    diameter = BAR_PROPERTIES[size][1]
    k1 = 1.3 if horizontal and wall.horizontal_top_bar else 1.0
    if epoxy:
        clear_cover = max((wall.least_clear_cell_dimension - diameter) / 2.0, 0.0)
        k2 = 1.5 if clear_cover < 3.0 * diameter or spacing - diameter < 6.0 * diameter else 1.2
    else:
        k2 = 1.0
    k3 = 0.8 if size != "25M" else 1.0
    return k1, k2, k3


def _ld_basis(wall: WallInput, section: SectionProperties, *, horizontal: bool) -> str:
    k1, k2, k3 = _development_factors(wall, section, horizontal=horizontal)
    epoxy = wall.epoxy_coated_horizontal_bars if horizontal else wall.epoxy_coated_vertical_bars
    return (
        f"1.15 k1 k2 k3 fy Ab / ((dcs + Ktr) sqrt(f'gr)) >= 300 mm; k1 = {k1:.1f}, "
        f"k2 = {k2:.1f} ({'epoxy coated' if epoxy else 'uncoated'}), k3 = {k3:.1f}, k1 k2 = {min(k1 * k2, 1.7):.2f} (<= 1.7)"
    )


def _development_length(
    wall: WallInput,
    section: SectionProperties,
    *,
    horizontal: bool,
) -> float | None:
    if not horizontal and not section.bar_positions and not _urm_dowels_entered(wall):
        return None
    if horizontal and wall.horizontal_reinforcement_type != "Bond beam bars":
        return None
    if horizontal and wall.horizontal_reinforcement_area <= 0.0:
        return None
    area, diameter = BAR_PROPERTIES[wall.horizontal_bar_size if horizontal else wall.bar_size]
    fy = wall.horizontal_fy if horizontal else wall.fy
    if area <= 0.0 or diameter <= 0.0:
        return None
    dcs = _dcs(wall, section, horizontal=horizontal)[0]
    denominator = min(dcs, 2.5 * diameter)
    k1, k2, k3 = _development_factors(wall, section, horizontal=horizontal)
    return max(
        1.15
        * min(k1 * k2, 1.7)
        * k3
        * fy
        * area
        / (denominator * math.sqrt(wall.in_situ_grout_strength)),
        300.0,
    )


# 12.4.1.3 (S304-14 PDF p98) / 13.4.1.3 (S304:24 p115): in lieu of more
# detailed information, f'gr = 10 MPa for wire reinforcement in Type S mortar.
WIRE_MORTAR_FGR_TYPE_S = 10.0


def _joint_wire_lap(wall: WallInput) -> tuple[float | None, float | None, str]:
    """Joint-wire ld and Class B lap (A10): (ld, lap, basis).

    10.15.3 (S304-14 PDF p85) / 11.15.3 (S304:24 p102): wire in the mortar
    joints counts as horizontal reinforcement where continuous and spliced to
    Clause 12 / 13 with a Class B lap. 12.5.4.2 (p105) / 13.5.4.2 (p122): lap
    >= the greater of 300 mm and 1.3 ld. ld from 12.4.2.3 (p99) / 13.4.2.3
    (p115) with f'gr = 10 MPa for Type S mortar (12.4.1.3 / 13.4.1.3), k1 = 1.0
    (no grout cast below a wire in a mortar joint), k2 = 1.0 (uncoated),
    k3 = 0.8 (deformed wire), Ktr = 0, dcs = the smaller of tf/2 (wire centred
    on the face-shell bed) and 2/3 of the side-wire spacing t - tf, with
    (dcs + Ktr) <= 2.5 db; ld >= 300 mm (12.4.2.1 / 13.4.2.1). Smooth wire:
    2.0 x that length (12.4.2.2 / 13.4.2.2). No f'gr is given for Type N
    mortar, so the lap cannot be computed (None).
    """

    if wall.horizontal_reinforcement_type != "Joint reinforcement":
        return None, None, "no joint reinforcement"
    s14 = wall.edition == "S304-14"
    if wall.mortar_type != "Type S":
        return None, None, (
            f"{'12.4.1.3' if s14 else '13.4.1.3'} gives f'gr = 10 MPa for wire in Type S mortar only; for "
            f"{wall.mortar_type} mortar the wire development needs more detailed information (outside this app's scope)"
        )
    diameter = wall.joint_wire_diameter
    area = math.pi * diameter ** 2 / 4.0
    dcs = min(wall.face_shell_thickness / 2.0, 2.0 * (wall.thickness - wall.face_shell_thickness) / 3.0)
    term = min(dcs, 2.5 * diameter)
    deformed_ld = max(
        1.15 * 1.0 * 1.0 * 0.8 * wall.horizontal_fy * area / (term * math.sqrt(WIRE_MORTAR_FGR_TYPE_S)),
        300.0,
    )
    ld = deformed_ld if wall.joint_wire_deformed else 2.0 * deformed_ld
    lap = max(300.0, 1.3 * ld)
    basis = (
        f"{'deformed' if wall.joint_wire_deformed else 'smooth'} wire d = {diameter:.2f} mm (Ab = {area:.2f} mm2), "
        f"fy = {wall.horizontal_fy:.0f} MPa, f'gr = 10 MPa (Type S mortar), dcs + Ktr = min(tf/2, 2(t - tf)/3, 2.5 db) = {term:.2f} mm, "
        f"k1 k2 k3 = 0.8: ld = max(1.15 x 0.8 fy Ab / ((dcs + Ktr) sqrt(f'gr)), 300) = {deformed_ld:.0f} mm"
        + ("" if wall.joint_wire_deformed else f", x 2 for smooth wire = {ld:.0f} mm")
        + f"; Class B lap = max(300, 1.3 ld) = {lap:.0f} mm"
    )
    return ld, lap, basis


def _joint_wire_lap_ok(wall: WallInput) -> bool:
    lap = _joint_wire_lap(wall)[1]
    return lap is not None and wall.provided_wire_lap >= lap - 1.0e-8


def _joint_wire_lap_detail(wall: WallInput) -> str:
    ld, lap, basis = _joint_wire_lap(wall)
    if lap is None:
        return f"Provided lap = {wall.provided_wire_lap:.0f} mm; the required lap cannot be computed: {basis}."
    return f"Provided lap = {wall.provided_wire_lap:.0f} mm; required = {lap:.0f} mm ({basis})."


def _compression_steel_credited(wall: WallInput) -> bool:
    """Tied vertical bars are credited in compression (Pr,max and the P-M curve)."""

    return wall.wall_type != "Unreinforced masonry" and _ties_qualify(wall)


def _compression_development_length(wall: WallInput) -> float:
    """ld of deformed bars in compression (A8).

    12.4.3.1 / 12.4.3.2 (S304-14 PDF p100) and 13.4.3.1 / 13.4.3.2 (S304:24
    p116): ld = ldb x modification factors, not less than 200 mm, with
    ldb = 0.24 db fy / sqrt(f'gr), not less than 0.044 db fy. The optional
    12.4.3.3 / 13.4.3.3 reduction (As required / As provided, >= 0.6) is not
    taken (conservative). Required on each side of the section by 12.4.1.1 /
    13.4.1.1 (p98 / p115) where the bars are credited in compression.
    """

    diameter = BAR_PROPERTIES[wall.bar_size][1]
    basic = max(0.24 * diameter * wall.fy / math.sqrt(wall.in_situ_grout_strength), 0.044 * diameter * wall.fy)
    return max(basic, 200.0)


def _compression_tie_area(wall: WallInput) -> tuple[float, float]:
    """(effective tie area, 0.0015 t s) for 12.5.5.4 / 13.5.5.4.

    Two tie legs perpendicular to t (one closed tie around the bar) are
    counted, at the entered tie diameter and spacing.
    """

    legs = 2.0 * math.pi * wall.tie_diameter ** 2 / 4.0
    return legs, 0.0015 * wall.thickness * wall.tie_spacing


def _compression_lap_length(wall: WallInput) -> tuple[float, bool]:
    """Compression lap splice length (A8) and whether the 0.83 factor applies.

    12.5.5.1 (S304-14 PDF p105) / 13.5.5.1 (S304:24 p122): not less than
    0.073 fy db, or (0.133 fy - 24) db for fy > 400 MPa, or 300 mm.
    12.5.5.4 / 13.5.5.4 (p105 / p123): in tied compression members, where the
    ties throughout the lap have an effective area >= 0.0015 t s (tie legs
    perpendicular to t), the 12.5.5.1 length may be multiplied by 0.83. As
    printed, the 0.83 multiplies the 12.5.5.1 length including its 300 mm
    floor; the tension lap (>= 300 mm) still applies alongside it.
    """

    diameter = BAR_PROPERTIES[wall.bar_size][1]
    basic = 0.073 * wall.fy * diameter if wall.fy <= 400.0 else (0.133 * wall.fy - 24.0) * diameter
    lap = max(basic, 300.0)
    area, needed = _compression_tie_area(wall)
    confined = area >= needed - 1.0e-9
    return (0.83 * lap if confined else lap), confined


def _detailing_result(
    wall: WallInput,
    section: SectionProperties,
) -> DetailingResult:
    tension_ld = _development_length(wall, section, horizontal=False) or 0.0
    horizontal_ld = _development_length(wall, section, horizontal=True)
    # A8: where tied compression steel is credited, the bars must also be
    # developed (12.4.3 / 13.4.3) and spliced (12.5.5 / 13.5.5) in compression.
    compression = _compression_steel_credited(wall)
    compression_ld = _compression_development_length(wall) if compression else None
    vertical_ld = max(tension_ld, compression_ld or 0.0)
    # 12.5.4.2 (S304-14 p105) / 13.5.4.2 (S304:24 p122): tension lap >= 300 mm
    # and 1.0 ld (Class A) or 1.3 ld (Class B), ld the tension length.
    tension_lap = (
        max(300.0, tension_ld * (1.0 if wall.splice_class == "A" else 1.3))
        if wall.splice_present
        else None
    )
    compression_lap: float | None = None
    confined: bool | None = None
    if wall.splice_present and compression:
        compression_lap, confined = _compression_lap_length(wall)
    lap_required = None if tension_lap is None else max(tension_lap, compression_lap or 0.0)
    _, vertical_diameter = BAR_PROPERTIES[wall.bar_size]
    horizontal_diameter = None
    if wall.horizontal_reinforcement_type == "Joint reinforcement":
        horizontal_diameter = wall.joint_wire_diameter
    elif wall.horizontal_reinforcement_type == "Bond beam bars" and wall.horizontal_reinforcement_area > 0.0:
        horizontal_diameter = BAR_PROPERTIES[wall.horizontal_bar_size][1]
    extreme_depth = max(section.bar_positions) if section.bar_positions else 0.0
    # A5: 12.4.8.4 (S304-14 PDF p102) / 13.4.8.4 (S304:24 p118): continuing
    # bars embedded ld plus the greater of d and 12 db. ld is the tension ld
    # of the checked bars (continuing bars taken as the same size and fy);
    # d is the depth to the extreme tension bar, as in 12.4.8.3.
    continuing_embedment = (
        tension_ld + max(extreme_depth, 12.0 * vertical_diameter)
        if not wall.vertical_bars_continuous and wall.wall_type != "Unreinforced masonry"
        else None
    )
    return DetailingResult(
        vertical_development_required=vertical_ld,
        horizontal_development_required=horizontal_ld,
        lap_required=lap_required,
        termination_extension_required=max(extreme_depth, 12.0 * vertical_diameter),
        vertical_clearance_limit=wall.least_clear_cell_dimension / 2.0,
        vertical_bar_diameter=vertical_diameter,
        horizontal_bar_diameter=horizontal_diameter,
        vertical_tension_development=tension_ld,
        vertical_compression_development=compression_ld,
        tension_lap_required=tension_lap,
        compression_lap_required=compression_lap,
        compression_lap_confined=confined,
        joint_wire_development=_joint_wire_lap(wall)[0],
        joint_wire_lap_required=_joint_wire_lap(wall)[1],
        continuing_embedment_required=continuing_embedment,
    )


def _urm_dowels_entered(wall: WallInput) -> bool:
    return wall.wall_type == "Unreinforced masonry" and wall.urm_dowel_count > 0


def _urm_dowel_area_credited(wall: WallInput, section: SectionProperties) -> float:
    """Dowel area in C for unreinforced base sliding (B3).

    7.10.5.1 (S304-14 PDF p57) / 8.10.5 (S304:24 p64) with C in the symbols
    (p29 / p34): C = Pd plus the factored tensile force at yield of vertical
    dowels detailed to develop yield on both sides of the sliding plane. Only
    the support-joint equation (Vr = phi_m mu C / mu C) uses C. A dowel is
    credited only if the available development on each side >= ld (12.4.2.3
    p99 / 13.4.2.3 p115) and it fits the grouted cell (12.1.3 p97 / 13.1.3
    p113).
    """

    if not _urm_dowels_entered(wall) or wall.sliding_plane != "Base/support joint":
        return 0.0
    ld = _development_length(wall, section, horizontal=False)
    diameter = BAR_PROPERTIES[wall.bar_size][1]
    if (
        ld is None
        or wall.available_vertical_development < ld - 1.0e-9
        or diameter > wall.least_clear_cell_dimension / 2.0 + 1.0e-9
    ):
        return 0.0
    return wall.urm_dowel_count * BAR_AREAS[wall.bar_size]


def _horizontal_area_detailed(wall: WallInput, section: SectionProperties) -> float:
    """Horizontal steel that is confirmed continuous and passes its own Clause
    12 / 13 detailing: bond-beam bars developed (12.4.2.3 / 13.4.2.3) and
    fitting the cell (12.1.3 / 13.1.3); joint wire within the size limits
    (12.1.4 / 13.1.4) and spliced with a Class B lap (10.15.3 / 11.15.3).

    The anchorage of 12.4.11.2 (S304-14 PDF p103) / 13.4.11.2 (S304:24 p120)
    is not part of it: that clause covers "transverse reinforcement provided
    for shear" and is added in _horizontal_area_credited. The seismic minimum
    of 16.4.5 (p117) / 17.4.5 (p135-136) asks for steel continuous over the
    wall length and detailed to develop fy at corners and splices to Clause
    12 / 13, so it counts this area.
    """

    if not wall.horizontal_continuity_confirmed:
        return 0.0
    if wall.horizontal_reinforcement_type == "Bond beam bars":
        ld = _development_length(wall, section, horizontal=True)
        if (
            ld is None or wall.available_horizontal_development < ld
            or wall.horizontal_reinforcement_area < BAR_AREAS[wall.horizontal_bar_size]
            or BAR_PROPERTIES[wall.horizontal_bar_size][1] > wall.least_clear_cell_dimension / 2.0
        ):
            return 0.0
    elif wall.horizontal_reinforcement_type == "Joint reinforcement":
        if not 3.0 <= wall.joint_wire_diameter <= min(5.0, wall.mortar_joint_thickness / 2.0):
            return 0.0
        # A10: counted only where spliced with a Class B lap (10.15.3 /
        # 11.15.3, 12.5.4.2 / 13.5.4.2).
        if not _joint_wire_lap_ok(wall):
            return 0.0
    else:
        return 0.0
    return wall.horizontal_reinforcement_area


def _horizontal_area_credited(wall: WallInput, section: SectionProperties) -> float:
    """Horizontal steel credited as shear reinforcement (Vs, Ch): detailed as
    above and anchored by one of the means of 12.4.11.2 (S304-14 PDF p103) /
    13.4.11.2 (S304:24 p120)."""

    if not wall.horizontal_anchorage_confirmed:
        return 0.0
    return _horizontal_area_detailed(wall, section)


def _horizontal_spacing_limit(wall: WallInput) -> float:
    """10.15.1.4(b) (S304-14 PDF p84): bond beams <= lesser of 2400 mm and
    0.5 lw; joint reinforcement <= 600 mm. 11.15.1.4 b) (S304:24 p101) adds
    0.5 hw for bond beams."""

    if wall.horizontal_reinforcement_type == "Bond beam bars":
        limit = min(2400.0, 0.5 * wall.length)
        if wall.edition == "S304:24":
            limit = min(limit, 0.5 * wall.height)
        return limit
    if wall.horizontal_reinforcement_type == "Joint reinforcement":
        return 600.0
    return math.inf


def _horizontal_steel_required(
    wall: WallInput,
    section: SectionProperties,
    pd_kN: float,
) -> tuple[bool, float]:
    """B1: is horizontal reinforcement required to resist in-plane shear?

    10.15.1.4 (S304-14 PDF p84) / 11.15.1.4 (S304:24 p101) apply "where
    horizontal reinforcement is required to resist in-plane shear forces", and
    12.4.11.2 (p103) / 13.4.11.2 (p120) to "transverse reinforcement provided
    for shear". It is required when Vf exceeds Vr of the same wall with no
    horizontal steel (S304:24: beta and ze then follow 11.10.2.5 c) and
    11.10.2.6.2 for Av < Av,min). A stack-pattern wall always needs it: 10.10.4
    (p81) / 11.10.4 (p98) tie the head joints for in-plane shear with
    continuous horizontal steel. Returns (required, Vr without steel in kN).
    """

    without = _shear_result(wall, section, pd_kN, horizontal_area=0.0)
    required = (
        wall.bond_pattern == "Stack pattern"
        or wall.factored_shear > without.resistance + 1.0e-8
    )
    return required, without.resistance


def _seismic_provisions_apply(wall: WallInput) -> bool | None:
    """Return whether the hazard-triggered seismic rules apply; None if not stated.

    S304-14: URM ban 4.5.1 (PDF p39) and 16.2.1 (p115), seismic minimum
    reinforcement 16.4.5.1 (p117): IEFaSa(0.2) >= 0.35.
    S304:24: URM ban 5.5.1 (p45) and 17.2.1 (p132), seismic minimum
    reinforcement 17.4.5.1 (p135): Seismic Category SC3 or SC4.
    4.6 (p40) / 5.6 (p46) and 16.1 / 17.1 (p114 / p132) state no hazard
    threshold of their own; the thresholds are those of the clauses above.
    """

    if wall.edition == "S304-14":
        return None if wall.ie_fa_sa02 is None else wall.ie_fa_sa02 >= 0.35
    return None if wall.seismic_category is None else wall.seismic_category in ("SC3", "SC4")


def _seismic_basis(wall: WallInput) -> str:
    if wall.edition == "S304-14":
        return "IEFaSa(0.2) not stated" if wall.ie_fa_sa02 is None else f"IEFaSa(0.2) = {wall.ie_fa_sa02:.3f}"
    return "Seismic Category not stated" if wall.seismic_category is None else f"Seismic Category {wall.seismic_category}"


def _seismic_checks(wall: WallInput, section: SectionProperties) -> list[Check]:
    """Seismic scope gate and the Clause 16 / 17 rules the app can check."""

    checks: list[Check] = []

    def add(ok: bool, title: str, detail: str, clause: str, fail_level: CheckLevel = "blocked") -> None:
        checks.append(Check("pass" if ok else fail_level, title, detail, clause))

    s14 = wall.edition == "S304-14"
    unreinforced = wall.wall_type == "Unreinforced masonry"
    applies = _seismic_provisions_apply(wall)
    basis = _seismic_basis(wall)
    threshold = "IEFaSa(0.2) >= 0.35" if s14 else "Seismic Category SC3 or SC4"

    def vertical_spacing_checks() -> None:
        # 16.4.5.3 (p117) / 17.4.5.3 (p136): s <= min(6(t + 10), 1200) and the
        # reinforcement continuous, except as permitted by 16.5.2 (p118) /
        # 17.5.2 (p136) for conventional construction (Rd = 1.5): continuous
        # and "less than" min(12(t + 10), 2400) for IEFaSa(0.2) < 0.75 (SC1 to
        # SC3), or min(6(t + 10), 1200) for IEFaSa(0.2) >= 0.75 (SC4).
        assert section.bar_spacing is not None
        spacing = section.bar_spacing
        t_plus = wall.thickness + 10.0
        general_limit = min(6.0 * t_plus, 1200.0)
        if wall.seismic_conventional_construction:
            high = (wall.ie_fa_sa02 or 0.0) >= 0.75 if s14 else wall.seismic_category == "SC4"
            limit = general_limit if high else min(12.0 * t_plus, 2400.0)
            ok = spacing < limit - 1.0e-9
            text = (
                f"Conventional construction (Rd = 1.5), {basis}: s_v = {spacing:.1f} mm; "
                f"limit: less than min({'6' if high else '12'}(t + 10), {'1200' if high else '2400'}) = {limit:.0f} mm."
            )
            exception = "16.5.2" if s14 else "17.5.2"
            clause = f"{'16.4.5.3' if s14 else '17.4.5.3'} / {exception}" if applies else exception
        else:
            ok = spacing <= general_limit + 1.0e-8
            text = (
                f"s_v = {spacing:.1f} mm; limit = min(6(t + 10), 1200) = {general_limit:.0f} mm. "
                f"Conventional construction (Rd = 1.5) may use the larger limit of {'16.5.2' if s14 else '17.5.2'}."
            )
            clause = "16.4.5.3" if s14 else "17.4.5.3"
        add(ok, "Seismic vertical reinforcement spacing", text, clause)
        if wall.vertical_bars_continuous:
            continuity_ok = True
            continuity_detail = "Vertical bars are continuous over the wall height (laps permitted)."
        else:
            # Review 2026-12-03. 16.4.5.3 (S304-14 PDF p117) / 17.4.5.3
            # (S304:24 p136), and 16.5.2 (p118) / 17.5.2 (p136) for
            # conventional construction: "this reinforcement", the vertical
            # seismic reinforcement at the maximum spacing, shall be
            # continuous. Bars beyond it may be cut off under 12.4.8 (p102) /
            # 13.4.8 (p118). The app does not know which bars continue, so the
            # designer confirms that the continuing bars alone meet the
            # seismic rules; until then the result is blocked.
            continuity_ok = wall.seismic_vertical_continuous_confirmed
            continuing = (
                f"the bars that continue over the full height alone give the {'16.4.5.1' if s14 else '17.4.5.1'} ratios "
                "and meet the spacing limit above"
                if applies
                else "the bars that continue over the full height meet the spacing limit above"
            )
            continuity_detail = (
                "Some vertical bars are cut off within the height. The vertical seismic reinforcement shall be continuous; "
                f"bars beyond it may be cut off under {'12.4.8' if s14 else '13.4.8'}. The app cannot tell which bars continue"
                + (" (the ratios above count every bar at the checked section)" if applies else "")
                + f", so the designer confirms that {continuing}. "
                + ("Confirmed." if continuity_ok else "Not yet confirmed.")
            )
        add(continuity_ok, "Seismic vertical reinforcement continuity", continuity_detail, clause)

    if applies is None:
        add(
            False,
            "Seismic applicability not stated",
            f"{basis}. Enter {'IEFaSa(0.2) (NBCC 2015)' if s14 else 'the NBCC Seismic Category'} for the {wall.edition} result: "
            f"where {threshold}, unreinforced masonry is not permitted and the seismic minimum reinforcement applies.",
            "4.5.1 / 16.2.1 / 16.4.5.1" if s14 else "5.5.1 / 17.2.1 / 17.4.5.1",
        )
        return checks

    if unreinforced:
        # 4.5.1 (p39) and 16.2.1 (p115) / 5.5.1 (p45) and 17.2.1 (p132). The
        # exceptions 16.2.3 / 17.2.3 (partitions) and 16.2.4 / 17.2.4 (veneer)
        # do not cover shear walls.
        add(
            not applies,
            "Seismic limitation on unreinforced masonry",
            (
                f"{basis}: unreinforced masonry shall not be used for loadbearing and lateral-load-resisting masonry where {threshold}; use reinforced masonry."
                if applies
                else f"{basis}: below the limit ({threshold}), so unreinforced masonry may be used."
            ),
            "4.5.1 / 16.2.1" if s14 else "5.5.1 / 17.2.1",
        )
    elif not applies:
        checks.append(
            Check(
                "pass",
                "Seismic minimum reinforcement applicability",
                f"{basis}: below {threshold}, so the seismic minimum reinforcement does not apply.",
                "16.4.5.1" if s14 else "17.4.5.1",
            )
        )
        if wall.seismic_conventional_construction:
            # 16.5.2 / 17.5.2 apply to conventional construction shear walls
            # at any hazard level.
            vertical_spacing_checks()
    else:
        thickness = wall.thickness
        assert section.bar_spacing is not None
        # 16.4.5.1 (p117) / 17.4.5.1 (p135): ratio of the gross cross-sectional
        # area of the wall taken perpendicular to the reinforcement. Vertical:
        # all bars over t lw. Horizontal: Av per level over t s (the area per
        # unit height); it counts only if continuous over the wall length
        # (16.4.5.4 / 17.4.5.4) and detailed to develop fy at corners and
        # splices to Clause 12 / 13 (16.4.5.1 / 17.4.5.1). The shear-steel
        # anchorage of 12.4.11.2 (p103) / 13.4.11.2 (p120) is not a condition
        # here: it covers "transverse reinforcement provided for shear", and
        # 16.4.5.4 / 17.4.5.4 leave shear reinforcement to 10.15.1.4 /
        # 11.15.1.4, which the horizontal-steel checks apply where the steel
        # is required for shear (review of 2026-12-03).
        rho_v = len(section.bar_positions) * BAR_AREAS[wall.bar_size] / (thickness * wall.length)
        counted_av = _horizontal_area_detailed(wall, section)
        rho_h = (
            counted_av / (thickness * wall.horizontal_reinforcement_spacing)
            if wall.horizontal_reinforcement_type != "None"
            else 0.0
        )
        h_note = (
            ""
            if counted_av > 0.0 or wall.horizontal_reinforcement_type == "None" or wall.horizontal_reinforcement_area <= 0.0
            else (
                " The entered horizontal steel is not counted: it is not confirmed continuous over the wall length, or it fails its "
                f"Clause {'12' if s14 else '13'} detailing (bond-beam bar development or fit; joint-wire size or Class B lap)."
            )
        )
        minimum_clause = "16.4.5.1" if s14 else "17.4.5.1"
        add(
            rho_v >= 0.00067 - 1.0e-12,
            "Seismic minimum vertical reinforcement",
            f"{basis}. rho_v = n As / (t lw) = {100.0 * rho_v:.3f}%; minimum = 0.067%.",
            minimum_clause,
        )
        add(
            rho_h >= 0.00067 - 1.0e-12,
            "Seismic minimum horizontal reinforcement",
            f"rho_h = Av / (t s) = {100.0 * rho_h:.3f}%; minimum = 0.067%.{h_note}",
            minimum_clause,
        )
        add(
            rho_v + rho_h >= 0.002 - 1.0e-12,
            "Seismic minimum total reinforcement",
            f"rho_v + rho_h = {100.0 * (rho_v + rho_h):.3f}%; minimum = 0.200%.",
            minimum_clause,
        )
        if s14:
            # 16.4.5.1 (p117): at least one 15M equivalent around each masonry
            # panel. The wall ends are panel edges; each end has one bar in the
            # app's model. S304:24 17.4.5.1 (p135) keeps this only around
            # openings over 1000 mm, which are outside the app's scope.
            end_area = BAR_AREAS[wall.bar_size]
            add(
                end_area >= BAR_AREAS["15M"] - 1.0e-8,
                "Seismic reinforcement at panel edges",
                f"End vertical bar = {wall.bar_size} ({end_area:.0f} mm2); at least one 15M (200 mm2) equivalent is required around each masonry panel. The top and bottom of the panel are part of the Clause 16 confirmation.",
                "16.4.5.1",
            )
        vertical_spacing_checks()
        # 16.4.5.4 (p117) / 17.4.5.4 (p136): continuous over the wall length,
        # spacing <= 400 mm (joint reinforcement only) or 1200 mm (bond beams
        # only). The app has one horizontal type at a time, so item (c) does
        # not arise.
        horizontal_type = wall.horizontal_reinforcement_type
        if horizontal_type == "None" or wall.horizontal_reinforcement_area <= 0.0:
            horizontal_ok = False
            horizontal_detail = "Horizontal seismic reinforcement is required and none is entered."
        else:
            horizontal_limit = 400.0 if horizontal_type == "Joint reinforcement" else 1200.0
            horizontal_ok = (
                wall.horizontal_reinforcement_spacing <= horizontal_limit + 1.0e-8
                and wall.horizontal_continuity_confirmed
            )
            horizontal_detail = (
                f"Type = {horizontal_type}; s = {wall.horizontal_reinforcement_spacing:.0f} mm; limit = {horizontal_limit:.0f} mm; "
                f"continuous over the wall length confirmed = {wall.horizontal_continuity_confirmed}."
            )
        add(
            horizontal_ok,
            "Seismic horizontal reinforcement spacing and continuity",
            horizontal_detail,
            "16.4.5.4" if s14 else "17.4.5.4",
        )
        add(
            wall.seismic_sfrs_confirmed,
            "Clause 16 SFRS requirements" if s14 else "Clause 17 SFRS requirements",
            (
                "The Clause 16 requirements for the SFRS type (Rd, ductility, capacity design: 16.3 to 16.11, "
                "e.g. 16.5.3 and 16.5.4 for Rd = 1.5), and the 15M-equivalent reinforcement at the top and bottom of the panel "
                "(16.4.5.1), are checked separately."
                if s14
                else "The Clause 17 requirements for the SFRS type (Rd, ductility, capacity design: 17.3 to 17.11, "
                "e.g. 17.5.3 and 17.5.4 for Rd = 1.5) are checked separately."
            )
            + ("" if wall.seismic_sfrs_confirmed else " Not yet confirmed."),
            "16.3 to 16.11" if s14 else "17.3 to 17.11",
        )

    running_clause = "16.1.2" if s14 else "17.1.2"
    if wall.bond_pattern == "Stack pattern":
        if applies and not unreinforced:
            # 16.1.2 (p114) / 17.1.2 (p132).
            add(
                False,
                "Running bond for seismic shear wall",
                "Shear walls designed to Clause "
                + ("16" if s14 else "17")
                + " shall be built in 50% running bond unless otherwise shown by testing or analysis; stack pattern is entered.",
                running_clause,
            )
        elif not applies:
            add(
                False,
                "Running bond for seismic shear wall",
                f"{basis}. If this wall is part of the SFRS designed to Clause {'16' if s14 else '17'}, "
                "it shall be built in 50% running bond unless otherwise shown by testing or analysis.",
                running_clause,
                "warning",
            )
    elif applies and not unreinforced:
        add(True, "Running bond for seismic shear wall", "Running bond is entered; 50% running bond is required.", running_clause)

    if unreinforced:
        # 4.5.3 (p40) and 16.2.2 (p115) / 5.5.3 (p46) and 17.2.2 (p132).
        add(
            wall.urm_not_combined_confirmed,
            "Unreinforced shear wall not combined with reinforced shear walls",
            "Confirm that this unreinforced shear wall does not share lateral load with reinforced shear walls "
            "as a function of wall rigidity (stiffness)."
            + (" Confirmed." if wall.urm_not_combined_confirmed else " Not yet confirmed."),
            "4.5.3 / 16.2.2" if s14 else "5.5.3 / 17.2.2",
        )
    return checks


# Unreinforced conditions that 7.1.2 (S304-14 p49) / 8.1.2 (S304:24 p56) allow
# for a column: solid units or grout-filled units. Any new unreinforced
# condition must be added here only if it is solid or grout-filled.
URM_COLUMN_CONDITIONS = (URM_GROUTED, URM_FULL_SOLID)


def _column_sized(wall: WallInput) -> bool:
    """Definition "Column": S304-14 2.2 (PDF p24); S304:24 3.1 (p28).

    A vertical member with a height greater than 5(t + 10) and a length less
    than 3(t + 10) (both strict, as printed).
    """

    return (
        wall.height > 5.0 * (wall.thickness + 10.0)
        and wall.length < 3.0 * (wall.thickness + 10.0)
    )


def _column_checks(wall: WallInput, section: SectionProperties) -> list[Check]:
    if not _column_sized(wall):
        return []
    s14 = wall.edition == "S304-14"
    dims = (
        f"h = {wall.height:.0f} mm > 5(t + 10) = {5.0 * (wall.thickness + 10.0):.0f} mm and "
        f"l = {wall.length:.0f} mm < 3(t + 10) = {3.0 * (wall.thickness + 10.0):.0f} mm, "
        "so the member meets the column definition"
    )
    definition = "2.2" if s14 else "3.1"
    if wall.wall_type == "Unreinforced masonry":
        # 7.1.2 (p49) / 8.1.2 (p56): solid brick, fully solid block, or
        # grout-filled hollow or semi-solid units.
        ok = wall.unreinforced_condition in URM_COLUMN_CONDITIONS
        return [
            Check(
                "pass" if ok else "blocked",
                "Column-sized member",
                f"{dims}. Columns shall be built of solid units or grout-filled units; entered: {wall.unreinforced_condition}."
                + ("" if ok else " A hollow ungrouted (or ungrouted semi-solid) column is not permitted."),
                f"{definition} / {'7.1.2' if s14 else '8.1.2'}",
            )
        ]
    column_clauses = "10.1.2 / 10.15.4.3" if s14 else "11.1.2 / 11.15.4.3"
    if wall.wall_type == "Partially grouted reinforced masonry":
        # 10.1.2 (p72) / 11.1.2 (p86): columns fully grouted. 10.15.4.3 (p85) /
        # 11.15.4.3 (p102): an element of column size that does not meet the
        # column steel rules is designed as a wall element and grouted solid.
        return [
            Check(
                "blocked",
                "Column-sized member",
                f"{dims}. A reinforced column shall be fully grouted, and an element of column size designed as a wall "
                "shall be grouted solid; a partially grouted member of this size is not permitted.",
                f"{definition} / {column_clauses}",
            )
        ]
    # Fully grouted. 10.15.4.2 (p85) / 11.15.4.2 (p102) needs at least four
    # bars with one at each corner; the app models one bar per cell on the wall
    # centreline, so the entered member never meets it. By 10.15.4.3 /
    # 11.15.4.3 it is then designed as a wall element and grouted solid, which
    # is what this fully grouted wall design is.
    rho = len(section.bar_positions) * BAR_AREAS[wall.bar_size] / (wall.thickness * wall.length)
    return [
        Check(
            "pass",
            "Column-sized member",
            f"{dims}. With one bar per cell on the centreline there is no bar at each corner "
            f"({'10.15.4.2' if s14 else '11.15.4.2'}), so the member is designed as a wall element and grouted solid "
            f"({'10.15.4.3' if s14 else '11.15.4.3'}); vertical steel = {100.0 * rho:.2f}% of the gross area. "
            "Column design (four corner bars, 1.0 to 4.0% steel, ties) is outside this app's scope.",
            f"{definition} / {column_clauses}",
        )
    ]


def _construction_checks(wall: WallInput, detailing: DetailingResult) -> list[Check]:
    """Construction rules that the app cannot compute and asks the designer to confirm."""

    checks: list[Check] = []
    s14 = wall.edition == "S304-14"
    reinforced = wall.wall_type != "Unreinforced masonry"
    # 7.1.4 (S304-14 p49) / 8.1.4 (S304:24 p56) for unreinforced walls;
    # 10.1.3 (p72) / 11.1.3 (p87) for reinforced walls.
    checks.append(
        Check(
            "pass" if wall.no_toothed_joints_confirmed else "blocked",
            "Toothed joints in shear wall",
            "Toothed joints shall not be used in shear walls, except in single-storey buildings with the cells at the "
            "toothed joint reinforced with at least a 10M bar and grouted solid."
            + (" Confirmed." if wall.no_toothed_joints_confirmed else " Not yet confirmed."),
            ("10.1.3" if s14 else "11.1.3") if reinforced else ("7.1.4" if s14 else "8.1.4"),
        )
    )
    if reinforced and wall.splice_present and detailing.lap_required is not None:
        # 12.5.2.2 (S304-14 p104) / 13.5.2.2 (S304:24 p121): bars in the same
        # cell, not more than 1/5 of the required lap length or 150 mm apart.
        spacing_limit = min(detailing.lap_required / 5.0, 150.0)
        checks.append(
            Check(
                "pass" if wall.lap_bars_same_cell_confirmed else "blocked",
                "Lapped bars in the same cell",
                f"Non-contact lapped bars shall be in the same cell and not more than min(lap / 5, 150) = {spacing_limit:.0f} mm apart "
                f"(required lap = {detailing.lap_required:.0f} mm)."
                + (" Confirmed." if wall.lap_bars_same_cell_confirmed else " Not yet confirmed."),
                "12.5.2.2" if s14 else "13.5.2.2",
            )
        )
    if reinforced and wall.compression_reinforcement_tied and wall.ties_in_mortar_joints:
        limit = _tie_joint_limit(wall)
        if _ties_required_in_grout(wall):
            ok = False
            location_detail = (
                ("IEFaSa(0.2) >= 0.75" if s14 else "Seismic Category SC4")
                + ": ties shall be in the grout, not in mortar joints. Compression steel is not credited."
            )
        else:
            ok = _tie_location_ok(wall)
            location_detail = (
                f"Ties in mortar joints: diameter = {wall.tie_diameter:.2f} mm; permitted 3.0 to min(joint / 2, 5) = {limit:.2f} mm."
                + ("" if ok else " Compression steel is not credited.")
            )
        checks.append(
            Check(
                "pass" if ok else "blocked",
                "Tie location (mortar joint or grout)",
                location_detail,
                "12.2.5 / 12.1.4" if s14 else "13.2.5 / 13.1.4",
            )
        )
    return checks


def section_point_at_c(
    wall: WallInput,
    neutral_axis: float,
    section: SectionProperties | None = None,
) -> InteractionPoint:
    """Return the strain-compatible strong-axis resistance at one neutral axis."""

    section = section or section_properties(wall)
    if neutral_axis <= 0.0 or not math.isfinite(neutral_axis):
        raise CalculationError("Neutral-axis depth must be positive and finite.")

    compression_force = 0.0
    moment_nmm = 0.0
    for segment in section.segments:
        block_end = min(segment.x1, beta_one(segment.fm) * neutral_axis)
        if block_end <= segment.x0:
            continue
        width = block_end - segment.x0
        force = 0.85 * PHI_M * segment.fm * segment.effective_thickness * width
        x = (segment.x0 + block_end) / 2.0
        compression_force += force
        moment_nmm += force * (section.centroid - x)

    tension: list[tuple[float, float]] = []
    compression_steel_force = 0.0
    compression_steel_moment = 0.0
    bar_area = BAR_AREAS[wall.bar_size]
    for position in section.bar_positions:
        strain = EPS_MU * (position - neutral_axis) / neutral_axis
        if strain > 0.0:
            stress = min(wall.fy, E_S * strain)
            force = PHI_S * bar_area * stress
            tension.append((position, force))
        elif _ties_qualify(wall):
            stress = min(wall.fy, E_S * abs(strain))
            force = PHI_S * bar_area * stress
            if position <= beta_one(section.fm_grouted) * neutral_axis:
                force = max(
                    0.0,
                    force - 0.85 * PHI_M * section.fm_grouted * bar_area,
                )
            compression_steel_force += force
            compression_steel_moment += force * (section.centroid - position)

    squat = wall.height / wall.length < 1.0 and bool(tension)
    if squat:
        design_depth = min(0.67 * wall.length, 0.70 * wall.height)
        if wall.edition == "S304:24":
            tensile_centroid = sum(x for x, _ in tension) / len(tension)
            design_depth = min(design_depth, tensile_centroid)
    else:
        design_depth = None

    tension_force = 0.0
    normal_moment = moment_nmm + compression_steel_moment
    reduced_moment = moment_nmm + compression_steel_moment
    for position, force in tension:
        tension_force += force
        normal_moment += force * (position - section.centroid)
        reduced_moment += force * (
            (design_depth if design_depth is not None else position)
            - section.centroid
        )

    moment_nmm = min(normal_moment, reduced_moment) if squat else normal_moment
    axial_force = compression_force + compression_steel_force - tension_force
    branch = "reinforced" if tension else "compression-only"
    if not tension and axial_force > 0.0:
        moment_nmm = min(
            moment_nmm,
            axial_force * ECCENTRICITY_LIMIT * wall.length,
        )
    return InteractionPoint(
        p=axial_force / 1000.0,
        m=max(moment_nmm, 0.0) / 1_000_000.0,
        c=neutral_axis,
        branch=branch,
    )


def _interpolate_point(
    before: InteractionPoint,
    after: InteractionPoint,
    target_p: float,
    branch: str | None = None,
) -> InteractionPoint:
    fraction = (target_p - before.p) / (after.p - before.p)
    c = None
    if before.c is not None and after.c is not None:
        c = before.c + fraction * (after.c - before.c)
    return InteractionPoint(
        p=target_p,
        m=before.m + fraction * (after.m - before.m),
        c=c,
        branch=branch or before.branch,
    )


def _reinforced_curve(
    wall: WallInput,
    section: SectionProperties,
    samples: int,
) -> tuple[tuple[InteractionPoint, ...], float]:
    cap = _axial_cap(wall, section)
    tension_cap = _tension_cap(wall, section)
    c_max = wall.length / min(beta_one(s.fm) for s in section.segments)
    if _ties_qualify(wall):
        c_max = max(c_max, max(section.bar_positions) * EPS_MU / (EPS_MU - wall.fy / E_S))
    depths = {c_max * i / samples for i in range(1, samples + 1)}
    yield_strain = wall.fy / E_S
    for position in section.bar_positions:
        depths.update((position, position * EPS_MU / (EPS_MU + yield_strain)))
        if _ties_qualify(wall) and yield_strain < EPS_MU:
            depths.add(position * EPS_MU / (EPS_MU - yield_strain))
    for segment in section.segments:
        depths.update((segment.x0 / beta_one(segment.fm), segment.x1 / beta_one(segment.fm)))
    raw = [section_point_at_c(wall, c, section) for c in sorted(depths) if 0.0 < c <= c_max]
    curve: list[InteractionPoint] = [
        InteractionPoint(-tension_cap, 0.0, 0.0, "tension-cap")
    ]
    for point in raw:
        if point.p < -tension_cap:
            continue
        if point.p <= cap:
            curve.append(point)
            continue
        if curve and curve[-1].p < cap:
            curve.append(_interpolate_point(curve[-1], point, cap, "axial-cap"))
        break
    if not curve:
        raise CalculationError("The reinforced P-M curve could not be generated.")
    if curve[-1].p < cap:
        last = curve[-1]
        curve.append(InteractionPoint(cap, last.m, last.c, "axial-cap"))
    curve.append(InteractionPoint(cap, 0.0, None, "axial-cap"))
    return tuple(curve), cap


def _unreinforced_point(wall: WallInput, section: SectionProperties, p: float) -> InteractionPoint:
    segment = section.segments[0]
    stress = 0.85 * PHI_M * segment.fm
    p_n = p * 1000.0
    compression_limit = (
        0.60 * PHI_M * segment.fm - p_n / section.area
    ) * section.section_modulus
    tension_limit = (
        PHI_M * section.ft + p_n / section.area
    ) * section.section_modulus
    uncracked = 0.0 if wall.unreinforced_precracked else max(0.0, min(compression_limit, tension_limit))
    if p_n == 0.0:
        cracked = 0.0
        c = 0.0
    else:
        block_depth = p_n / (stress * segment.effective_thickness)
        c = block_depth / beta_one(segment.fm)
        raw = p_n * (section.centroid - block_depth / 2.0)
        cracked = min(raw, p_n * ECCENTRICITY_LIMIT * wall.length)
    if not wall.unreinforced_precracked and uncracked >= cracked:
        moment, branch = uncracked, "uncracked"
    else:
        moment, branch = cracked, "cracked"
    return InteractionPoint(p, moment / 1_000_000.0, c, branch)


def _unreinforced_curve(
    wall: WallInput,
    section: SectionProperties,
    samples: int,
) -> tuple[tuple[InteractionPoint, ...], float]:
    cap = _axial_cap(wall, section)
    curve: list[InteractionPoint] = []
    for index in range(samples + 1):
        curve.append(_unreinforced_point(wall, section, cap * index / samples))
    curve.append(InteractionPoint(cap, 0.0, None, "axial-cap"))
    return tuple(curve), cap


def interaction_curve(
    wall: WallInput,
    section: SectionProperties | None = None,
    samples: int = 1200,
) -> tuple[tuple[InteractionPoint, ...], float]:
    if type(samples) is not int or samples < 100:
        raise CalculationError("At least 100 interaction samples are required.")
    section = section or section_properties(wall)
    if wall.wall_type == "Unreinforced masonry":
        return _unreinforced_curve(wall, section, samples)
    return _reinforced_curve(wall, section, samples)


def moment_at_axial_load(
    curve: tuple[InteractionPoint, ...],
    axial_load: float,
) -> float | None:
    candidates = [p.m for p in curve if abs(p.p - axial_load) <= 1.0e-8]
    for before, after in zip(curve, curve[1:]):
        if min(before.p, after.p) <= axial_load <= max(before.p, after.p):
            if abs(after.p - before.p) <= 1.0e-12:
                candidates.extend((before.m, after.m))
            else:
                candidates.append(_interpolate_point(before, after, axial_load).m)
    return max(candidates) if candidates else None


def _effective_shear_depth(wall: WallInput) -> tuple[float, str, str]:
    """dv for in-plane shear: (value in mm, basis, clause).

    S304-14 10.10.2.1 (PDF p80): dv "need not be taken as less than 0.8 lw for
    walls with flexural reinforcement distributed along the length". A
    reinforced wall with only the two end bars does not have distributed
    flexural steel, so that floor does not apply and dv is the effective depth
    of 2.3 (p30): the greater of 0.9d and 0.72hb, with d = lw - end-bar
    distance (to the tension bar) and hb = lw. Walls with distributed bars,
    and unreinforced walls (7.10.2.1 p55-56), keep 0.8 lw.
    S304:24 3.2 (p35): dv "need not be taken as less than 0.8 lw for walls",
    with no qualifier, so 0.8 lw for every wall.
    """

    if wall.edition == "S304-14" and wall.wall_type != "Unreinforced masonry" and wall.bar_count == 2:
        d = wall.length - wall.end_bar_distance
        dv = max(0.9 * d, 0.72 * wall.length)
        basis = (
            f"two end bars only (flexural steel not distributed, so no 0.8 lw floor): greater of 0.9d = "
            f"{0.9 * d:.1f} and 0.72 lw = {0.72 * wall.length:.1f}, d = lw - end-bar distance = {d:.1f}"
        )
        return dv, basis, "2.3 dv / 10.10.2.1"
    if wall.edition == "S304-14":
        clause = "7.10.2.1" if wall.wall_type == "Unreinforced masonry" else "10.10.2.1"
        basis = "0.8 lw (" + ("unreinforced wall" if wall.wall_type == "Unreinforced masonry" else "flexural reinforcement distributed along the length") + ")"
        return 0.8 * wall.length, basis, clause
    return 0.8 * wall.length, "0.8 lw (walls)", "3.2 dv"


# S304:24 8.10.2.3 (new PDF p63, printed p57; June 2025 errata, delta mark in
# the margin): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), where Mf/(Vf dv) is not
# less than 0.25 nor more than 1. The first April 2024 print had no sqrt(f'm);
# the current print (April 2024, incl. June 2025 errata) is the standard the
# app follows. The result states the clause and the equation used.
S304_24_URM_VM_NOTE = (
    "Cl. 8.10.2.3 (June 2025 errata): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm)"
)


def _shear_result(
    wall: WallInput,
    section: SectionProperties,
    pd_kN: float,
    horizontal_area: float | None = None,
) -> ShearResult:
    """Diagonal shear. horizontal_area overrides the credited Av (B1 uses 0)."""

    dv = _effective_shear_depth(wall)[0]
    if wall.factored_shear > 0.0:
        ratio = wall.factored_moment * 1_000_000.0 / (
            wall.factored_shear * 1000.0 * dv
        )
        ratio = min(1.0, max(0.25, ratio))
    else:
        ratio = 1.0
    fm = section.weighted_fm
    gamma = section.gamma_g
    # Pd under net uplift: Pd is the "axial compressive load on the section
    # under consideration, based on 0.9 times dead load" (S304-14 10.10.2.1
    # where-list, PDF p80; S304:24 3.2 symbol Pd, p38). With a net factored
    # tension (Pf < 0) there is no compressive load on the section, so Pd = 0
    # in diagonal shear: S304-14 10.10.2.1 and the S304:24 partially grouted
    # beta of 11.10.2.6.1 (p96). Sliding keeps C = Pf + steel (_sliding_result).
    pd_used_kN = 0.0 if wall.factored_axial < 0.0 else pd_kN
    pd = pd_used_kN * 1000.0
    spacing = wall.horizontal_reinforcement_spacing
    horizontal_fy = wall.horizontal_fy
    reinforced = wall.wall_type != "Unreinforced masonry"
    steel_required: bool | None = None
    resistance_without_steel: float | None = None
    if horizontal_area is not None:
        av = horizontal_area
    else:
        av = _horizontal_area_credited(wall, section)
        if reinforced:
            # B1: steel that is not required for in-plane shear is credited
            # only if it also meets the 10.15.1.4 / 11.15.1.4 spacing; the
            # other conditions are already in _horizontal_area_credited.
            steel_required, resistance_without_steel = _horizontal_steel_required(wall, section, pd_kN)
            if (
                not steel_required
                and wall.horizontal_reinforcement_spacing > _horizontal_spacing_limit(wall) + 1.0e-8
            ):
                av = 0.0

    beta: float | None = None
    theta: float | None = None
    minimum_av_2024: float | None = None
    minimum_av_2024_reported: float | None = None
    simplified_resistance: float | None = None
    general_resistance: float | None = None
    epsilon_x: float | None = None
    ze: float | None = None
    vm: float | None = None
    face_stress: float | None = None
    epsilon_x_doubled: bool | None = None
    if wall.edition == "S304:24" and reinforced:
        minimum_av_2024 = 0.35 * wall.thickness * spacing / horizontal_fy

        def capacity(beta_value: float, theta_value: float) -> tuple[float, float, float, float, float]:
            masonry_value = (
                PHI_M
                * beta_value
                * math.sqrt(fm)
                * wall.thickness
                * dv
                * gamma
            )
            lever_value = min(
                dv / math.tan(math.radians(theta_value)),
                wall.height,
            )
            steel_value = PHI_S * av * horizontal_fy * lever_value / spacing
            uncapped_value = masonry_value + steel_value
            maximum_value = 0.25 * PHI_M * fm * wall.thickness * dv * gamma
            return (
                min(uncapped_value, maximum_value),
                masonry_value,
                steel_value,
                maximum_value,
                lever_value,
            )

        if section.grouted_length_fraction < 1.0 - 1.0e-8:
            # 11.10.2.5 a) (new PDF p96): for partially grouted regions "beta
            # shall be taken as that specified in Clause 11.10.2.6.1". The June
            # 2025 errata corrected this reference (the first April 2024 print
            # said 11.10.2.6.2, which is ze). The 11.10.2.6.1 equation was
            # already used here, so no number changes.
            beta_simplified = beta_general = 0.16 * (2.0 - ratio) + 0.25 * pd / (
                math.sqrt(fm) * wall.thickness * dv
            )
            theta_simplified = theta_general = 59.0
        else:
            # Review 2026-12-03: 11.10.2.7 (S304:24 PDF p97), "Minimum area of
            # shear reinforcement for fully-grouted walls", Av = 0.35 t s / fy,
            # is used by 11.10.2.5 b) c) and 11.10.2.6.2 for fully grouted
            # masonry only, and it needs the spacing s of entered horizontal
            # steel. It is reported for that case only; a partially grouted
            # wall, or a wall with no horizontal steel, has no Av,min to show.
            if wall.horizontal_reinforcement_type != "None":
                minimum_av_2024_reported = minimum_av_2024
            candidate_zs = min(dv, section.bar_spacing or dv)
            vertical_area = BAR_AREAS[wall.bar_size]
            vertical_ld = _development_length(wall, section, horizontal=False) or 1.0
            developed_fraction = min(1.0, wall.available_vertical_development / vertical_ld)
            if not wall.vertical_bars_continuous:
                developed_fraction = min(developed_fraction, wall.available_termination_extension / vertical_ld)
            zs = (
                candidate_zs
                if vertical_area * developed_fraction >= 0.002 * wall.thickness * candidate_zs
                else dv
            )
            beta_simplified = (
                0.18
                if av >= minimum_av_2024
                else 230.0 / (1000.0 + 1.4 * zs)
            )
            theta_simplified = 42.0
            ze = (
                300.0
                if av >= minimum_av_2024
                else (1.4 if wall.grout_type == "Coarse" else 1.7) * zs
            )
            tension_half_area = developed_fraction * BAR_AREAS[wall.bar_size] * sum(
                position >= section.centroid for position in section.bar_positions
            )
            design_moment = max(
                wall.factored_moment * 1_000_000.0,
                wall.factored_shear * 1000.0 * dv,
            )
            axial_n = -wall.factored_axial * 1000.0
            epsilon_x = (
                (design_moment / dv + wall.factored_shear * 1000.0 + 0.5 * axial_n)
                / (2.0 * E_S * tension_half_area)
                if tension_half_area > 0.0
                else 0.003
            )
            epsilon_x = min(0.003, max(0.0, epsilon_x))
            if wall.factored_axial < 0.0:
                # B4: 11.10.2.6.3 e) (S304:24 PDF p97): "If axial tension is
                # large enough to crack the flexural compression face of the
                # section", account for the increase; in lieu of more accurate
                # calculations, double eps_x. Stress at the flexural compression
                # face from the section properties, compression positive:
                # Pf/Ae + Mf/S. Cracked when it is below zero. The 0.003 cap of
                # d) is kept after doubling (as before).
                face_stress = (
                    wall.factored_axial * 1000.0 / section.area
                    + wall.factored_moment * 1_000_000.0 / section.section_modulus
                )
                epsilon_x_doubled = face_stress < 0.0
                if epsilon_x_doubled:
                    epsilon_x = min(0.003, 2.0 * epsilon_x)
            beta_general = 0.40 / (1.0 + 1500.0 * epsilon_x) * 1300.0 / (1000.0 + ze)
            theta_general = 29.0 + 7000.0 * epsilon_x

        simplified = capacity(beta_simplified, theta_simplified)
        general = capacity(beta_general, theta_general)
        simplified_resistance = simplified[0] / 1000.0
        general_resistance = general[0] / 1000.0
        if wall.factored_axial < 0.0:
            # 11.10.2.4 (p96): the simplified method "shall not be used" for
            # walls with significant axial tension. "Significant" is not
            # defined; any net tension is treated as significant
            # (conservative reading kept, audit 2026-12-03 B4).
            selected = general
            beta, theta = beta_general, theta_general
            method = (
                "S304:24 general route required by axial tension (11.10.2.4: 'significant' axial tension is not "
                "defined, so any net tension uses the general method)"
            )
        elif wall.shear_method == "Simplified":
            selected = simplified
            beta, theta = beta_simplified, theta_simplified
            method = "S304:24 simplified modified-compression-field route"
        elif wall.shear_method == "General":
            selected = general
            beta, theta = beta_general, theta_general
            method = "S304:24 general modified-compression-field route"
        elif simplified[0] <= general[0]:
            selected = simplified
            beta, theta = beta_simplified, theta_simplified
            method = "Lower S304:24 route: simplified"
        else:
            selected = general
            beta, theta = beta_general, theta_general
            method = "Lower S304:24 route: general"
        resistance, masonry, steel, maximum, lever = selected
        uncapped = masonry + steel
        required = max(
            0.0,
            (wall.factored_shear * 1000.0 - masonry)
            * spacing
            / (PHI_S * horizontal_fy * lever),
        )
    else:
        if wall.edition == "S304:24":
            # 8.10.2.3 (new PDF p63; June 2025 errata): sqrt(f'm) is part of
            # vm. f'm is the same value S304-14 7.10.2.3 takes for this wall
            # (section.weighted_fm); the ratio above keeps its 0.25 to 1 limits.
            # The 8.10.2.1 limit 0.4 phi_m sqrt(f'm) t dv gamma_g and the
            # 8.10.2.2 squat increase are applied below, as before.
            vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)
            method = "S304:24 unreinforced shear route (" + S304_24_URM_VM_NOTE + ")"
        else:
            vm = 0.16 * (2.0 - ratio) * math.sqrt(fm)
            method = "S304-14 in-plane shear route"
        masonry = PHI_M * (vm * wall.thickness * dv + 0.25 * pd) * gamma
        steel = (
            0.60 * PHI_S * av * horizontal_fy * dv / spacing if reinforced else 0.0
        )
        uncapped = masonry + steel
        aspect = min(1.0, max(0.5, wall.height / wall.length))
        squat_factor = (
            2.0 - aspect
            if wall.height / wall.length < 1.0 and wall.squat_shear_distribution_confirmed
            else 1.0
        )
        maximum = (
            0.40
            * PHI_M
            * math.sqrt(fm)
            * wall.thickness
            * dv
            * gamma
            * squat_factor
        )
        resistance = min(uncapped, maximum)
        required = (
            max(
                0.0,
                (wall.factored_shear * 1000.0 - masonry)
                * spacing
                / (0.60 * PHI_S * horizontal_fy * dv),
            )
            if reinforced
            else None
        )
    stack_resistance = None
    if wall.bond_pattern == "Stack pattern":
        # This is a vertical interface action, not the horizontal diagonal Vf.
        # Ch uses the total developed area crossing the assessed head joint.
        ch = PHI_S * (wall.stack_joint_area or 0.0) * horizontal_fy if av > 0.0 else 0.0
        stack_resistance = (PHI_M * 0.7 if wall.edition == "S304-14" else 1.0) * ch / 1000.0
    if wall.factored_shear * 1000.0 > maximum + 1.0e-8:
        required = None  # More horizontal steel cannot cure the masonry shear cap.
    return ShearResult(
        effective_depth=dv,
        moment_shear_ratio=ratio,
        beta=beta,
        theta_degrees=theta,
        masonry_resistance=masonry / 1000.0,
        steel_resistance=steel / 1000.0,
        uncapped_resistance=uncapped / 1000.0,
        maximum_resistance=maximum / 1000.0,
        resistance=resistance / 1000.0,
        required_horizontal_area=required,
        minimum_horizontal_area_2024=minimum_av_2024_reported,
        simplified_resistance=simplified_resistance,
        general_resistance=general_resistance,
        epsilon_x=epsilon_x,
        ze=ze,
        method=method,
        stack_vertical_resistance=stack_resistance,
        masonry_shear_strength=vm,
        horizontal_steel_required=steel_required,
        resistance_without_horizontal=resistance_without_steel,
        compression_face_stress=face_stress,
        epsilon_x_doubled=epsilon_x_doubled,
        diagonal_shear_pd=pd_used_kN,
    )


# Auc definition, 7.10.5.1 (S304-14 PDF p57) / 3.2 (S304:24 p34): "the
# uncracked portion of the effective cross-sectional area of the wall that
# provides shear bond capacity (applied out-of-plane loads in addition to the
# applied in-plane loads can cause cracking of the masonry wall)".
AUC_IN_PLANE_ONLY = "computed from the in-plane Pf and Mf only (out-of-plane cracking not included)"


def _sliding_result(
    wall: WallInput,
    section: SectionProperties,
    pd_kN: float,
) -> SlidingResult:
    developed_count = 0
    if wall.wall_type != "Unreinforced masonry" and wall.vertical_bars_developed_at_base:
        developed_count = (
            wall.developed_vertical_bar_count
            if wall.developed_vertical_bar_count is not None
            else len(section.bar_positions)
        )
    developed_area = developed_count * BAR_AREAS[wall.bar_size]
    ld = _development_length(wall, section, horizontal=False) or 0.0
    if wall.available_vertical_development < ld:
        developed_area = 0.0
    if wall.wall_type == "Unreinforced masonry":
        # B3: base dowels of an unreinforced wall (support joint only).
        developed_area = _urm_dowel_area_credited(wall, section)
    pd = pd_kN * 1000.0
    # Under net uplift, equilibrium leaves only steel force minus uplift to
    # clamp the joint; dead load cannot be counted a second time.
    normal_force = wall.factored_axial * 1000.0 if wall.factored_axial < 0.0 else pd
    clamping = max(0.0, normal_force + PHI_S * developed_area * wall.fy)
    edition_factor = PHI_M if wall.edition == "S304-14" else 1.0
    reinforced_route = edition_factor * wall.sliding_friction * clamping
    computed_area: float | None = None
    if wall.sliding_plane == "Between masonry courses":
        computed_area, computed_basis = _computed_uncracked_area(wall, section)
    if normal_force < 0.0:
        uncracked_area, uncracked_basis = 0.0, "0: net axial tension on the joint"
    elif wall.uncracked_area_fraction is None:
        if computed_area is None:
            uncracked_area, uncracked_basis = 0.0, "not used at the support joint"
        else:
            # Review 2026-12-03: the Auc definition (7.10.5.1, S304-14 PDF
            # p57; 3.2, S304:24 p34) names out-of-plane loads as a second
            # cause of cracking. The app has in-plane loads only, so the
            # basis says what the computed value covers.
            uncracked_area, uncracked_basis = computed_area, AUC_IN_PLANE_ONLY + ": " + computed_basis
    else:
        uncracked_area = wall.uncracked_area_fraction * section.area
        uncracked_basis = f"entered Auc/Ae = {wall.uncracked_area_fraction:.3f}" + (
            "" if computed_area is None else f" (computed {computed_area:.0f} mm2: {computed_basis})"
        )
    if wall.flashing_at_section:
        # Engineering judgment (A4): a flashing through the wall is a bond break,
        # so no uncracked shear-bond area is credited across it between courses
        # (7.10.5.1 p57 / 8.10.5 p64 leave Auc to the designer; ft = 0 there by
        # 5.2.1(a) / 6.2.1(a)). Friction from the flashing material remains.
        uncracked_area = 0.0
        uncracked_basis = (
            "0: a flashing goes through the wall at this joint; no shear-bond credit across a flashing "
            "(engineering judgment; ft = 0 there by " + ("5.2.1(a))" if wall.edition == "S304-14" else "6.2.1(a))")
        )
    bond_route: float | None = None
    if wall.sliding_plane == "Between masonry courses":
        bond_route = (
            0.16 * PHI_M * math.sqrt(section.weighted_fm) * uncracked_area
            + edition_factor * wall.sliding_friction * max(0.0, normal_force)
        )
        resistance = max(reinforced_route, bond_route)
        method = "greater of separate reinforced-friction and uncracked-bond routes"
    else:
        resistance = reinforced_route
        method = "support-joint shear friction"
    required_area = 0.0
    if bond_route is None or bond_route < wall.factored_shear * 1000.0:
        required_area = max(
            0.0,
            (
                wall.factored_shear * 1000.0
                / (edition_factor * wall.sliding_friction)
                - normal_force
            )
            / (PHI_S * wall.fy),
        )
    return SlidingResult(
        resistance=resistance / 1000.0,
        reinforced_route=reinforced_route / 1000.0,
        bond_route=None if bond_route is None else bond_route / 1000.0,
        uncracked_area=uncracked_area,
        required_dowel_area=required_area,
        developed_vertical_area=developed_area,
        method=method,
        uncracked_area_basis=uncracked_basis,
        computed_uncracked_area=computed_area,
    )


def _bond_route_clause(wall: WallInput) -> str:
    """Between-course shear-bond route: 7.10.5.1 / 8.10.5, reached from a
    reinforced wall through 10.10.5 Note 1 (p81) / 11.10.5 Note 1 (p98)."""

    if wall.wall_type == "Unreinforced masonry":
        return "7.10.5.1" if wall.edition == "S304-14" else "8.10.5"
    return "10.10.5 Note 1 / 7.10.5.1" if wall.edition == "S304-14" else "11.10.5 Note 1 / 8.10.5"


# A9: S304-14 5.5 (PDF p47) / S304:24 6.5 (p54): "The yield strength, fy, in
# reinforcing wire shall be as specified in CSA G30.3." Note: the minimum yield
# strength specified in CSA G30.3 is 485 MPa. A larger design value is blocked;
# a smaller one is conservative and accepted. (Bars: fy <= 400 MPa, _validate.)
WIRE_FY_G30_3 = 485.0


def _wire_fy_check(wall: WallInput) -> Check:
    ok = wall.horizontal_fy <= WIRE_FY_G30_3 + 1.0e-9
    return Check(
        "pass" if ok else "blocked",
        "Joint-reinforcement yield strength",
        f"Wire fy = {wall.horizontal_fy:.0f} MPa; reinforcing wire fy shall be as specified in CSA G30.3, which gives "
        f"a minimum yield strength of {WIRE_FY_G30_3:.0f} MPa (Note to {'5.5' if wall.edition == 'S304-14' else '6.5'})."
        + ("" if ok else f" A design value above {WIRE_FY_G30_3:.0f} MPa is not permitted."),
        "5.5" if wall.edition == "S304-14" else "6.5",
    )


def _urm_dowel_check(
    wall: WallInput,
    sliding: SlidingResult,
    detailing: DetailingResult,
    pd: float,
) -> Check:
    s14 = wall.edition == "S304-14"
    clause = "7.10.5.1 / 12.4.2.3" if s14 else "8.10.5 / 13.4.2.3"
    area = wall.urm_dowel_count * BAR_AREAS[wall.bar_size]
    dowels = f"{wall.urm_dowel_count} x {wall.bar_size} dowels (As = {area:.0f} mm2, fy = {wall.fy:.0f} MPa)"
    if wall.sliding_plane != "Base/support joint":
        return Check(
            "warning",
            "Unreinforced-wall base dowels",
            f"{dowels} cross the support joint only; they are not credited for sliding between courses.",
            clause,
        )
    ld = detailing.vertical_development_required
    if sliding.developed_vertical_area > 0.0:
        steel = PHI_S * area * wall.fy / 1000.0
        return Check(
            "pass",
            "Unreinforced-wall base dowels",
            f"{dowels}; ld = {ld:.0f} mm <= available {wall.available_vertical_development:.0f} mm on each side. "
            f"C = Pd + phi_s As fy = {pd:.2f} + {steel:.2f} = {pd + steel:.2f} kN. Dowels are not used in flexure.",
            clause,
        )
    diameter = BAR_PROPERTIES[wall.bar_size][1]
    if diameter > wall.least_clear_cell_dimension / 2.0 + 1.0e-9:
        reason = (
            f"bar diameter {diameter:.1f} mm exceeds half the least clear cell dimension "
            f"({wall.least_clear_cell_dimension / 2.0:.1f} mm, {'12.1.3' if s14 else '13.1.3'})"
        )
    else:
        reason = f"available development {wall.available_vertical_development:.0f} mm < ld = {ld:.0f} mm"
    return Check(
        "warning",
        "Unreinforced-wall base dowels",
        f"{dowels} are not credited: {reason}. C = Pd only.",
        clause,
    )


def _bar_cutoff_checks(
    wall: WallInput,
    section: SectionProperties,
    shear: ShearResult,
    detailing: DetailingResult,
) -> list[Check]:
    """A5: rules for vertical bars terminated within the wall height.

    Only for reinforced walls whose vertical bars are not continuous.
    - 10.15.1.2 (a)/(b) (S304-14 PDF p84) / 11.15.1.2 a)/b) (S304:24 p101):
      where vertical steel resists flexural tension, the 10.15.1.1 / 11.15.1.1
      minimum is continuous between lateral supports (non-loadbearing walls)
      or over the wall height (loadbearing walls). The app does not model the
      bars above the cut-off, so this is a confirmation.
    - 12.4.8.4 (S304-14 p102) / 13.4.8.4 (S304:24 p118): continuing bars are
      embedded ld + max(d, 12 db) beyond the point where the terminated bars
      are no longer needed for flexure (see _detailing_result).
    - 12.4.8.5 / 13.4.8.5 (same pages): flexural steel is not terminated in a
      tension zone unless a) the shear at the cut-off <= 2/3 of that
      permitted, including the shear steel provided, or b) stirrup area in
      excess of that required for shear and tension is provided over 3/4 d
      from the cut-off, at least bw s/(3 fy) (S304-14; bw = overall web width
      = t for a wall, 2.3 p30) or t s/(3 fy) (S304:24), with s <= d/(8 beta_b)
      (beta_b: S304-14 2.3 p34; S304:24 3.2 p41). Neither edition has a
      condition c). Taken: the cut-off is in a tension zone (in-plane load
      reverses); the entered Vf and this section's Vr apply at the cut-off;
      the horizontal steel is uniform over the height and acts as the
      stirrups.
    """

    if wall.wall_type == "Unreinforced masonry" or wall.vertical_bars_continuous:
        return []
    s14 = wall.edition == "S304-14"
    checks: list[Check] = []

    def add(ok: bool, title: str, detail: str, clause: str) -> None:
        checks.append(Check("pass" if ok else "blocked", title, detail, clause))

    add(
        wall.minimum_vertical_continuous_confirmed,
        "Continuity of minimum vertical reinforcement",
        "Vertical bars are terminated within the wall height. The minimum vertical reinforcement of "
        f"{'10.15.1.1' if s14 else '11.15.1.1'} must be continuous over the height of a loadbearing wall, or between "
        "lateral supports of a non-loadbearing wall; only steel above that minimum may be terminated. "
        f"Confirmed = {wall.minimum_vertical_continuous_confirmed}.",
        "10.15.1.2 (a)/(b)" if s14 else "11.15.1.2 a)/b)",
    )

    depth = max(section.bar_positions) if section.bar_positions else 0.0
    diameter = detailing.vertical_bar_diameter
    ld = detailing.vertical_tension_development or 0.0
    required = detailing.continuing_embedment_required or 0.0
    provided = wall.continuing_bar_embedment
    add(
        provided is not None and provided >= required - 1.0e-8,
        "Embedment of continuing vertical bars",
        ("Provided = not entered" if provided is None else f"Provided = {provided:.0f} mm")
        + f"; required = ld + max(d, 12 db) = {ld:.0f} + max({depth:.0f}, {12.0 * diameter:.0f}) = {required:.0f} mm "
        "beyond the point where the terminated bars are no longer needed for flexure (continuing bars taken as the "
        "checked bar size and fy).",
        "12.4.8.4" if s14 else "13.4.8.4",
    )

    vf = wall.factored_shear
    vr = shear.resistance
    condition_a = vf <= 2.0 / 3.0 * vr + 1.0e-9
    # Horizontal steel counted as stirrups: the area credited in shear (B1:
    # steel that is not required and exceeds the 10.15.1.4 / 11.15.1.4
    # spacing is not credited).
    area = _horizontal_area_credited(wall, section)
    if (
        shear.horizontal_steel_required is False
        and wall.horizontal_reinforcement_spacing > _horizontal_spacing_limit(wall) + 1.0e-8
    ):
        area = 0.0
    spacing = wall.horizontal_reinforcement_spacing
    needed = shear.required_horizontal_area
    minimum_excess = wall.thickness * spacing / (3.0 * wall.horizontal_fy)
    spacing_limit = depth / (8.0 * wall.cutoff_area_ratio)
    width = "bw" if s14 else "t"
    if needed is None:
        excess_ok = False
        b_text = "b) not met: the shear steel required cannot be computed (Vf exceeds the shear cap)"
    else:
        excess = area - needed
        excess_ok = area > 0.0 and excess >= minimum_excess - 1.0e-9
        b_text = (
            f"b) excess horizontal steel = {area:.1f} - {needed:.1f} = {excess:.1f} mm2 per s "
            f"({'>=' if excess_ok else 'not >='} {width} s/(3 fy) = {wall.thickness:.0f} x {spacing:.0f}/(3 x "
            f"{wall.horizontal_fy:.0f}) = {minimum_excess:.1f} mm2)"
        )
    spacing_ok = spacing <= spacing_limit + 1.0e-8
    condition_b = excess_ok and spacing_ok
    b_text += (
        f"; s = {spacing:.0f} mm {'<=' if spacing_ok else '>'} d/(8 beta_b) = {depth:.0f}/(8 x "
        f"{wall.cutoff_area_ratio:.2f}) = {spacing_limit:.0f} mm"
    )
    add(
        condition_a or condition_b,
        "Bar cut-off in a tension zone",
        f"a) Vf = {vf:.1f} kN {'<=' if condition_a else '>'} 2/3 Vr = {2.0 / 3.0 * vr:.1f} kN (Vr = {vr:.1f} kN, "
        f"including the shear steel credited); {b_text}. One of a) or b) is needed. Taken: the cut-off is in a "
        "tension zone (in-plane load reverses); the entered Vf and this section's Vr apply at the cut-off; the "
        f"horizontal steel is uniform over 3/4 d = {0.75 * depth:.0f} mm above the cut-off.",
        "12.4.8.5" if s14 else "13.4.8.5",
    )
    return checks


def _checks(
    wall: WallInput,
    section: SectionProperties,
    axial_cap: float,
    tension_cap: float,
    moment_resistance: float | None,
    shear: ShearResult,
    sliding: SlidingResult,
    detailing: DetailingResult,
    stability: StabilityResult,
    self_weight: float,
    pd: float,
) -> tuple[Check, ...]:
    checks: list[Check] = []

    def add(ok: bool, title: str, detail: str, clause: str) -> None:
        checks.append(Check("pass" if ok else "blocked", title, detail, clause))

    flex_prefix = ("7" if wall.edition == "S304-14" else "8") if wall.wall_type == "Unreinforced masonry" else ("10" if wall.edition == "S304-14" else "11")
    flex_clause = f"{flex_prefix}.2 / {flex_prefix}.4"
    if wall.factored_axial >= 0.0:
        add(
            wall.factored_axial <= axial_cap + 1.0e-8,
            "Maximum compression resistance",
            f"Pf = {wall.factored_axial:.2f} kN; Pr,max = {axial_cap:.2f} kN.",
            flex_clause,
        )
    else:
        add(
            -wall.factored_axial <= tension_cap + 1.0e-8,
            "Maximum axial-tension resistance",
            f"|Pf| = {-wall.factored_axial:.2f} kN; Tr,max = {tension_cap:.2f} kN.",
            flex_clause,
        )
    add(
        moment_resistance is not None
        and wall.factored_moment <= moment_resistance + 1.0e-8,
        "Axial load plus in-plane moment",
        (
            f"Mf = {wall.factored_moment:.2f} kN-m; "
            + (
                f"Mr(Pf) = {moment_resistance:.2f} kN-m."
                if moment_resistance is not None
                else "no resistance is defined at this axial load."
            )
        ),
        flex_clause,
    )
    # C1: 7.10.2 (S304-14 p55-56) / 8.10.2 (S304:24 p63) for unreinforced
    # walls; 10.10.2 (p80-81) / 11.10.2 (p95-97) for reinforced walls.
    if wall.wall_type == "Unreinforced masonry":
        diagonal_clause = "7.10.2" if wall.edition == "S304-14" else "8.10.2"
    else:
        diagonal_clause = "10.10.2" if wall.edition == "S304-14" else "11.10.2"
    add(
        wall.factored_shear <= shear.resistance + 1.0e-8,
        "Diagonal shear",
        f"Vf = {wall.factored_shear:.2f} kN; Vr = {shear.resistance:.2f} kN."
        + (
            " " + S304_24_URM_VM_NOTE + "."
            if wall.edition == "S304:24" and wall.wall_type == "Unreinforced masonry"
            else ""
        ),
        diagonal_clause,
    )
    # The computed (default) Auc is not zero and its between-course shear-bond
    # route sets the sliding resistance (it is the greater of the two routes).
    computed_auc_governs = (
        sliding.bond_route is not None
        and wall.uncracked_area_fraction is None
        and sliding.uncracked_area > 0.0
        and sliding.bond_route >= sliding.reinforced_route - 1.0e-9
    )
    add(
        wall.factored_shear <= sliding.resistance + 1.0e-8,
        "Sliding shear",
        f"Vf = {wall.factored_shear:.2f} kN; Vr,slide = {sliding.resistance:.2f} kN ({sliding.method})."
        + (
            f" Auc = {sliding.uncracked_area:.0f} mm2 is {AUC_IN_PLANE_ONLY}; where out-of-plane loads acting with them "
            "crack the wall, enter a reduced Auc/Ae."
            if computed_auc_governs
            else ""
        ),
        ("10.10.5.1" if wall.edition == "S304-14" else "11.10.5.1")
        if wall.wall_type != "Unreinforced masonry"
        else ("7.10.5.1" if wall.edition == "S304-14" else "8.10.5"),
    )
    if _urm_dowels_entered(wall):
        checks.append(_urm_dowel_check(wall, sliding, detailing, pd))
    if computed_auc_governs and wall.oop_check_provided and wall.oop_utilization > 0.0:
        # Review 2026-12-03: Auc definition, 7.10.5.1 (S304-14 PDF p57) / 3.2
        # (S304:24 p34): out-of-plane loads acting with the in-plane loads can
        # crack the wall. The computed Auc has the in-plane Pf and Mf only, so
        # a wall with an entered out-of-plane utilization whose sliding
        # resistance comes from the shear-bond route is flagged for review.
        checks.append(
            Check(
                "warning",
                "Uncracked shear-bond area Auc",
                f"Auc = {sliding.uncracked_area:.0f} mm2 is {AUC_IN_PLANE_ONLY}, and the shear-bond route sets Vr,slide. "
                f"An out-of-plane utilization of {wall.oop_utilization:.2f} is entered: out-of-plane loads acting with the "
                "in-plane loads can crack the wall and reduce Auc. Enter the Auc/Ae from your own analysis of both.",
                _bond_route_clause(wall),
            )
        )
    if (
        sliding.bond_route is not None
        and wall.uncracked_area_fraction is not None
        and sliding.computed_uncracked_area is not None
        and sliding.uncracked_area > sliding.computed_uncracked_area + 1.0e-6
    ):
        # A6: the entered Auc is larger than the app's section-state value.
        checks.append(
            Check(
                "warning",
                "Uncracked shear-bond area Auc",
                f"Entered Auc = {sliding.uncracked_area:.0f} mm2 ({wall.uncracked_area_fraction:.3f} Ae) exceeds the computed "
                f"{sliding.computed_uncracked_area:.0f} mm2. The entered value is used; confirm it by your own analysis of "
                "in-plane and out-of-plane cracking.",
                _bond_route_clause(wall),
            )
        )

    if wall.wall_type != "Unreinforced masonry":
        assert section.bar_spacing is not None
        area = BAR_AREAS[wall.bar_size]
        minimum = 0.00125 * wall.thickness * min(
            section.bar_spacing, 4.0 * wall.thickness
        )
        add(
            area >= minimum - 1.0e-8,
            "Minimum vertical reinforcement",
            f"As,bar = {area:.1f} mm2; minimum = {minimum:.1f} mm2 at s = {section.bar_spacing:.1f} mm.",
            "10.15.1.1" if wall.edition == "S304-14" else "11.15.1.1",
        )
        ratio = area / (
            wall.thickness * min(section.bar_spacing, 4.0 * wall.thickness)
        )
        add(
            ratio <= 0.02 + 1.0e-12,
            "Maximum vertical reinforcement",
            f"Vertical steel ratio = {100.0 * ratio:.3f}%; limit = 2.000%.",
            "10.15.2" if wall.edition == "S304-14" else "11.15.2",
        )
        add(
            section.bar_spacing <= 2400.0 + 1.0e-8,
            "Maximum vertical-bar spacing",
            f"s_v = {section.bar_spacing:.1f} mm; limit = 2400 mm.",
            "10.15.1.2" if wall.edition == "S304-14" else "11.15.1.2",
        )
        add(
            wall.end_bar_distance <= 200.0 + 1.0e-8,
            "Vertical reinforcement at wall ends",
            f"End-bar distance = {wall.end_bar_distance:.1f} mm; the supported end-cell limit is 200 mm.",
            "10.15.1.2" if wall.edition == "S304-14" else "11.15.1.2",
        )
        add(
            detailing.vertical_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
            "Vertical bar fit in masonry cell",
            f"Bar diameter = {detailing.vertical_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
            "12.1.3" if wall.edition == "S304-14" else "13.1.3",
        )
        add(
            wall.available_vertical_development >= (detailing.vertical_tension_development or 0.0) - 1.0e-8,
            "Vertical-bar development at critical section",
            f"Available = {wall.available_vertical_development:.0f} mm; required = {(detailing.vertical_tension_development or 0.0):.0f} mm (tension).",
            "12.4.2.3" if wall.edition == "S304-14" else "13.4.2.3",
        )
        s14 = wall.edition == "S304-14"
        if detailing.vertical_compression_development is not None:
            # A8: 12.4.1.1 (S304-14 p98) / 13.4.1.1 (S304:24 p115): the calculated
            # compression in the credited tied bars is developed on each side of
            # the section, ld per 12.4.3 (p100) / 13.4.3 (p116).
            diameter = BAR_PROPERTIES[wall.bar_size][1]
            add(
                wall.available_vertical_development >= detailing.vertical_compression_development - 1.0e-8,
                "Vertical-bar compression development",
                f"Tied compression steel is credited. Available = {wall.available_vertical_development:.0f} mm; required = "
                f"max(0.24 db fy / sqrt(f'gr) = {0.24 * diameter * wall.fy / math.sqrt(wall.in_situ_grout_strength):.0f}, "
                f"0.044 db fy = {0.044 * diameter * wall.fy:.0f}, 200) = {detailing.vertical_compression_development:.0f} mm.",
                "12.4.1.1 / 12.4.3" if s14 else "13.4.1.1 / 13.4.3",
            )
        if wall.splice_present and detailing.lap_required is not None:
            if wall.splice_class == "A":
                add(
                    wall.class_a_splice_confirmed,
                    "Class A splice eligibility",
                    "Requires at least twice the steel area required by analysis and no more than 50% spliced within the lap length.",
                    "12.5.4.1" if wall.edition == "S304-14" else "13.5.4.1 / Table 11",
                )
            add(
                wall.provided_lap_length >= (detailing.tension_lap_required or 0.0) - 1.0e-8,
                f"Class {wall.splice_class} tension lap splice",
                f"Provided = {wall.provided_lap_length:.0f} mm; required = {(detailing.tension_lap_required or 0.0):.0f} mm.",
                "12.5.4.2" if wall.edition == "S304-14" else "13.5.4.2",
            )
            if detailing.compression_lap_required is not None:
                # A8: 12.5.5.1 / 12.5.5.4 (S304-14 p105); 13.5.5.1 (p122) /
                # 13.5.5.4 (p123).
                diameter = BAR_PROPERTIES[wall.bar_size][1]
                tie_area, tie_needed = _compression_tie_area(wall)
                add(
                    wall.provided_lap_length >= detailing.compression_lap_required - 1.0e-8,
                    "Compression lap splice",
                    f"Tied compression steel is credited. Provided = {wall.provided_lap_length:.0f} mm; required = "
                    f"max(0.073 fy db = {0.073 * wall.fy * diameter:.0f}, 300)"
                    + (
                        f" x 0.83 = {detailing.compression_lap_required:.0f} mm (two tie legs = {tie_area:.1f} mm2 >= 0.0015 t s = {tie_needed:.1f} mm2)."
                        if detailing.compression_lap_confined
                        else f" = {detailing.compression_lap_required:.0f} mm (two tie legs = {tie_area:.1f} mm2 < 0.0015 t s = {tie_needed:.1f} mm2, so no 0.83 factor)."
                    ),
                    "12.5.5.1 / 12.5.5.4" if s14 else "13.5.5.1 / 13.5.5.4",
                )
        add(
            wall.vertical_bars_continuous
            or wall.available_termination_extension >= detailing.termination_extension_required - 1.0e-8,
            "Vertical-bar continuity or termination extension",
            (
                "Bars are continuous over the wall height."
                if wall.vertical_bars_continuous
                else f"Available extension = {wall.available_termination_extension:.0f} mm; required = {detailing.termination_extension_required:.0f} mm."
            ),
            "12.4.8.3" if wall.edition == "S304-14" else "13.4.8.3",
        )
        # A5: 10.15.1.2 / 11.15.1.2, 12.4.8.4 / 13.4.8.4 and 12.4.8.5 /
        # 13.4.8.5 for terminated bars.
        checks.extend(_bar_cutoff_checks(wall, section, shear, detailing))
        if wall.compression_reinforcement_tied:
            _, longitudinal_diameter = BAR_PROPERTIES[wall.bar_size]
            tie_limit = min(
                16.0 * longitudinal_diameter,
                48.0 * wall.tie_diameter,
                wall.thickness,
            )
            add(
                _ties_qualify(wall),
                "Compression-reinforcement ties",
                f"Tie diameter = {wall.tie_diameter:.2f} mm (minimum 3.65); spacing = {wall.tie_spacing:.0f} mm (limit {tie_limit:.0f}); tie arrangement confirmed = {wall.tie_arrangement_confirmed}; ties in {'mortar joints' if wall.ties_in_mortar_joints else 'grout'}. Compression steel is credited only if all conditions pass.",
                "12.2" if wall.edition == "S304-14" else "13.2",
            )

        maximum_spacing = _horizontal_spacing_limit(wall)
        if wall.horizontal_reinforcement_type != "None":
            s14 = wall.edition == "S304-14"
            # B1: 10.15.1.4 (S304-14 p84) / 11.15.1.4 (S304:24 p101) apply where
            # horizontal steel is required to resist in-plane shear; 12.4.11.2
            # (p103) / 13.4.11.2 (p120) to steel provided for shear; development
            # (12.4.2.3 / 13.4.2.3) only where the steel's yield is relied on.
            # When Vf <= Vr without horizontal steel, a failed rule is
            # information ("warning") and the steel is not credited. Bar fit
            # (12.1.3 / 13.1.3), wire size (12.1.4 / 13.1.4) and the 2 % maximum
            # (10.15.2 / 11.15.2) apply to all reinforcement in the wall
            # (12.1.6 p97 / 13.1.6 p114) and stay blocking.
            steel_required = shear.horizontal_steel_required is not False
            if wall.bond_pattern == "Stack pattern":
                required_basis = (
                    f"Required for in-plane shear: stack pattern ({'10.10.4' if s14 else '11.10.4'} ties the head joints with continuous horizontal steel)."
                )
            elif shear.resistance_without_horizontal is not None:
                relation = ">" if steel_required else "<="
                required_basis = (
                    f"{'Required' if steel_required else 'Not required'} for in-plane shear: Vf = {wall.factored_shear:.2f} kN "
                    f"{relation} Vr without horizontal steel = {shear.resistance_without_horizontal:.2f} kN."
                )
            else:
                required_basis = ""
            not_required_note = (
                f" Not required for in-plane shear (Vf = {wall.factored_shear:.2f} kN <= Vr without horizontal steel = "
                f"{(shear.resistance_without_horizontal or 0.0):.2f} kN), so {'10.15.1.4 and 12.4.11.2' if s14 else '11.15.1.4 and 13.4.11.2'} "
                "do not apply: the horizontal steel is not credited in Vr."
            )

            def add_shear_steel_rule(ok: bool, title: str, detail: str, clause: str) -> None:
                if ok:
                    checks.append(Check("pass", title, detail, clause))
                elif steel_required:
                    checks.append(Check("blocked", title, detail, clause))
                else:
                    checks.append(Check("warning", title, detail + not_required_note, clause))

            add(
                wall.horizontal_reinforcement_area > 0.0,
                "Horizontal reinforcement area supplied",
                f"Av = {wall.horizontal_reinforcement_area:.1f} mm2 at each level.",
                "Reinforcement layout",
            )
            horizontal_ratio = wall.horizontal_reinforcement_area / (
                wall.thickness * min(wall.horizontal_reinforcement_spacing, 4.0 * wall.thickness)
            )
            add(
                horizontal_ratio <= 0.02 + 1.0e-12,
                "Maximum horizontal reinforcement",
                f"Horizontal steel ratio = {100.0 * horizontal_ratio:.3f}%; limit = 2.000%.",
                "10.15.2" if s14 else "11.15.2",
            )
            add_shear_steel_rule(
                wall.horizontal_reinforcement_spacing <= maximum_spacing + 1.0e-8,
                "Horizontal shear-reinforcement spacing",
                f"Type = {wall.horizontal_reinforcement_type}; s = {wall.horizontal_reinforcement_spacing:.1f} mm; limit = {maximum_spacing:.1f} mm."
                + (" " + required_basis if required_basis else ""),
                "10.15.1.4" if s14 else "11.15.1.4",
            )
            # 12.4.11.2 (S304-14 p103) / 13.4.11.2 (S304:24 p120): transverse
            # reinforcement provided for shear shall be anchored by (a) for 15M
            # and smaller bars, a standard stirrup hook (12.3 / 13.3) around
            # longitudinal reinforcement, or (b) mechanical anchorage capable of
            # developing the yield strength of the bar or wire. Straight
            # development is not a listed means.
            anchor_clause = "12.4.11.2" if s14 else "13.4.11.2"
            hook_clause = "12.3" if s14 else "13.3"
            means = (
                f"a standard stirrup hook ({hook_clause}) around the end vertical bar (15M and smaller bars) or "
                "a mechanical anchorage that develops the yield strength of the bar or wire"
            )
            add_shear_steel_rule(
                wall.horizontal_anchorage_confirmed,
                "Horizontal shear-reinforcement anchorage",
                (
                    f"Anchorage at both wall ends is confirmed: {means}."
                    if wall.horizontal_anchorage_confirmed
                    else f"Horizontal steel is not credited until anchorage at both wall ends is confirmed: {means}."
                ),
                anchor_clause,
            )
            if (
                wall.horizontal_reinforcement_type == "Bond beam bars"
                and wall.horizontal_bar_size in ("20M", "25M")
                and wall.horizontal_reinforcement_area > 0.0
            ):
                checks.append(
                    Check(
                        "warning",
                        "Anchorage means for bond-beam bars larger than 15M",
                        f"{wall.horizontal_bar_size} bond-beam bars: the standard stirrup hook of {anchor_clause}(a) is listed only "
                        f"for 15M and smaller bars, so only a mechanical anchorage developing the yield strength ({anchor_clause}(b)) "
                        "is a listed means. Confirm the anchorage accordingly.",
                        anchor_clause,
                    )
                )
            add_shear_steel_rule(
                wall.horizontal_continuity_confirmed,
                "Horizontal reinforcement continuity",
                "Continuity along the wall and at the top connection is confirmed." if wall.horizontal_continuity_confirmed else "Continuity along the wall and at the top connection has not been confirmed.",
                "10.15.1.4" if s14 else "11.15.1.4",
            )
            if wall.horizontal_reinforcement_type == "Bond beam bars" and detailing.horizontal_development_required is not None:
                add(
                    detailing.horizontal_bar_diameter is not None
                    and detailing.horizontal_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
                    "Bond-beam bar fit in masonry space",
                    f"Bar diameter = {detailing.horizontal_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
                    "12.1.3" if s14 else "13.1.3",
                )
                add(
                    wall.horizontal_reinforcement_area >= BAR_AREAS[wall.horizontal_bar_size] - 1.0e-8,
                    "Bond-beam reinforcement area",
                    f"Provided Av = {wall.horizontal_reinforcement_area:.1f} mm2; one {wall.horizontal_bar_size} bar requires {BAR_AREAS[wall.horizontal_bar_size]:.1f} mm2.",
                    "Reinforcement layout",
                )
                add_shear_steel_rule(
                    wall.available_horizontal_development >= detailing.horizontal_development_required - 1.0e-8,
                    "Bond-beam-bar development",
                    f"Available = {wall.available_horizontal_development:.0f} mm; required = {detailing.horizontal_development_required:.0f} mm.",
                    "12.4.2.3" if s14 else "13.4.2.3",
                )
            if wall.horizontal_reinforcement_type == "Joint reinforcement":
                joint_limit = min(5.0, wall.mortar_joint_thickness / 2.0)
                add(
                    3.0 <= wall.joint_wire_diameter <= joint_limit + 1.0e-8,
                    "Joint-reinforcement wire diameter",
                    f"Diameter = {wall.joint_wire_diameter:.2f} mm; permitted range = 3.0 to {joint_limit:.2f} mm.",
                    "12.1.4" if wall.edition == "S304-14" else "13.1.4",
                )
                checks.append(_wire_fy_check(wall))
                # A10: Class B lap (10.15.3 p85 / 11.15.3 p102). Blocking where
                # the wire is required for in-plane shear (B1); otherwise the
                # wire is not counted and the result is information only.
                lap_ok = _joint_wire_lap_ok(wall)
                lap_text = _joint_wire_lap_detail(wall)
                if lap_ok:
                    lap_level: CheckLevel = "pass"
                elif steel_required:
                    lap_level = "blocked"
                else:
                    lap_level = "warning"
                    lap_text += (
                        f" Not required for in-plane shear (Vf = {wall.factored_shear:.2f} kN <= Vr without horizontal steel = "
                        f"{(shear.resistance_without_horizontal or 0.0):.2f} kN), so the wire is not counted as horizontal "
                        f"reinforcement. The Note to {'12.5.4.2' if s14 else '13.5.4.2'} suggests laps of at least 150 mm "
                        "(knurled) or 300 mm (smooth) for wire used only for crack control."
                    )
                checks.append(
                    Check(lap_level, "Joint-reinforcement Class B lap", lap_text, "10.15.3 / 12.5.4.2" if s14 else "11.15.3 / 13.5.4.2")
                )
        elif shear.required_horizontal_area is not None and shear.required_horizontal_area > 1.0e-8:
            add(
                False,
                "Required horizontal shear reinforcement",
                f"Av = {shear.required_horizontal_area:.1f} mm2 is required at s = {wall.horizontal_reinforcement_spacing:.0f} mm, but no reinforcement type is selected.",
                "10.10.2.1" if wall.edition == "S304-14" else "11.10.2.1",
            )

    if wall.wall_type == "Unreinforced masonry" and wall.horizontal_reinforcement_type != "None":
        # B2 / C2: Cl. 7 / 8 set no area, spacing or anchorage limits for
        # horizontal steel in an unreinforced wall; the 2 %, 600 mm, 0.5 lw and
        # anchorage rules are reinforced-wall rules (10.15.1.4 / 10.15.2,
        # 11.15.1.4 / 11.15.2). Running bond: the steel is not relied upon
        # (7.1.1 Note p49 / 8.1.1 Note p56). Stack pattern: only the 800 / 400 mm
        # spacing and development of 7.10.4 (p56-57) / 8.10.4 (p64), checked
        # with the stack-pattern checks below. The general size rules of
        # 12.1.3 / 12.1.4 (13.1.3 / 13.1.4) apply to any reinforcement placed in
        # masonry (12.1.6 p97 / 13.1.6).
        stack = wall.bond_pattern == "Stack pattern"
        if not stack:
            checks.append(
                Check(
                    "warning",
                    "Horizontal reinforcement in unreinforced wall",
                    f"{wall.horizontal_reinforcement_type}, Av = {wall.horizontal_reinforcement_area:.1f} mm2 at s = "
                    f"{wall.horizontal_reinforcement_spacing:.0f} mm, is not relied upon: unreinforced shear and sliding take no "
                    "horizontal steel, and Clause " + ("7" if wall.edition == "S304-14" else "8")
                    + " sets no area, spacing or anchorage limit for it in running bond.",
                    "7.1.1 Note" if wall.edition == "S304-14" else "8.1.1 Note",
                )
            )
        if wall.horizontal_reinforcement_type == "Bond beam bars" and detailing.horizontal_development_required is not None:
            add(
                detailing.horizontal_bar_diameter is not None
                and detailing.horizontal_bar_diameter <= detailing.vertical_clearance_limit + 1.0e-8,
                "Bond-beam bar fit in masonry space",
                f"Bar diameter = {detailing.horizontal_bar_diameter:.1f} mm; limit = {detailing.vertical_clearance_limit:.1f} mm.",
                "12.1.3" if wall.edition == "S304-14" else "13.1.3",
            )
            if stack:
                add(
                    wall.available_horizontal_development >= detailing.horizontal_development_required - 1.0e-8,
                    "Bond-beam-bar development",
                    f"Available = {wall.available_horizontal_development:.0f} mm; required = {detailing.horizontal_development_required:.0f} mm "
                    "(yield developed on both sides of the head joint for Ch).",
                    "12.4.2.3" if wall.edition == "S304-14" else "13.4.2.3",
                )
        if wall.horizontal_reinforcement_type == "Joint reinforcement":
            joint_limit = min(5.0, wall.mortar_joint_thickness / 2.0)
            add(
                3.0 <= wall.joint_wire_diameter <= joint_limit + 1.0e-8,
                "Joint-reinforcement wire diameter",
                f"Diameter = {wall.joint_wire_diameter:.2f} mm; permitted range = 3.0 to {joint_limit:.2f} mm.",
                "12.1.4" if wall.edition == "S304-14" else "13.1.4",
            )
            # A9: a material rule for all reinforcing wire (kept blocking for
            # unreinforced walls, like the 12.1.4 / 13.1.4 size rule above).
            checks.append(_wire_fy_check(wall))
            if stack:
                # A10: the stack-pattern wire must be continuous (7.10.4 /
                # 8.10.4), i.e. spliced to Clause 12 / 13; the Class B lap of
                # 10.15.3 / 11.15.3 is used (Class A eligibility, 12.5.4.1 /
                # 13.5.4.1, is not established for wire).
                add(
                    _joint_wire_lap_ok(wall),
                    "Joint-reinforcement Class B lap",
                    _joint_wire_lap_detail(wall),
                    "7.10.4 / 12.5.4.2" if wall.edition == "S304-14" else "8.10.4 / 13.5.4.2",
                )

    if wall.bond_pattern == "Stack pattern":
        # C1: 7.10.4 (S304-14 p56-57) / 8.10.4 (S304:24 p64) for unreinforced
        # walls; 10.10.4 (p81) / 11.10.4 (p98) for reinforced walls. Same rule:
        # continuous horizontal steel at <= 800 mm (bond beams) or 400 mm (wire).
        if wall.wall_type == "Unreinforced masonry":
            stack_clause = "7.10.4" if wall.edition == "S304-14" else "8.10.4"
        else:
            stack_clause = "10.10.4" if wall.edition == "S304-14" else "11.10.4"
        stack_spacing = 800.0 if wall.horizontal_reinforcement_type == "Bond beam bars" else 400.0
        stack_credited = _horizontal_area_credited(wall, section)
        add(
            stack_credited > 0.0
            and wall.horizontal_reinforcement_spacing <= stack_spacing,
            "Stack-pattern head-joint reinforcement",
            f"Continuous developed horizontal reinforcement is required; maximum spacing = {stack_spacing:.0f} mm. "
            f"Type = {wall.horizontal_reinforcement_type}; s = {wall.horizontal_reinforcement_spacing:.0f} mm; "
            f"continuous, anchored and developed Av = {stack_credited:.1f} mm2.",
            stack_clause,
        )
        if wall.stack_joint_area is not None:
            maximum_crossing_area = wall.horizontal_reinforcement_area * (math.floor(wall.height / wall.horizontal_reinforcement_spacing) + 1)
            add(
                wall.stack_joint_area <= maximum_crossing_area + 1.0e-8,
                "Stack-joint crossing area consistency",
                f"Entered total = {wall.stack_joint_area:.1f} mm2; upper bound from wall height, Av and spacing = {maximum_crossing_area:.1f} mm2.",
                "Reinforcement layout",
            )
        add(
            wall.stack_vertical_shear is not None and wall.stack_joint_area is not None
            and wall.stack_vertical_shear <= (shear.stack_vertical_resistance or 0.0) + 1.0e-8,
            "Stack-pattern vertical joint shear",
            f"Vertical joint demand = {wall.stack_vertical_shear} kN; resistance = {shear.stack_vertical_resistance:.2f} kN. Enter the total area and vertical shear for the same assessed head-joint length.",
            stack_clause,
        )

    if wall.wall_type == "Partially grouted reinforced masonry":
        add(
            wall.unit_geometry_confirmed,
            "Partial-grout unit geometry",
            "Face-shell thickness, cell width, mortar-bedded area, and grout layout are confirmed." if wall.unit_geometry_confirmed else "Confirm face-shell thickness, cell width, mortar-bedded area, and grout layout.",
            "Table 4 Notes 2-3" if wall.edition == "S304-14" else "Table 4 Note 3",
        )

    checks.extend(_seismic_checks(wall, section))
    checks.extend(_column_checks(wall, section))
    checks.extend(_construction_checks(wall, detailing))

    add(
        wall.base_connection_confirmed,
        "Wall-to-foundation connection",
        "Base force transfer and reinforcement continuity are confirmed." if wall.base_connection_confirmed else "Confirm base force transfer, dowels, development, and foundation interface details.",
        "Wall-level connection",
    )
    if not wall.free_standing:
        add(
            wall.top_connection_confirmed,
            "Wall-to-floor/roof connection",
            "Top lateral-load transfer and vertical continuity are confirmed." if wall.top_connection_confirmed else "Confirm top lateral-load transfer, anchorage, and vertical continuity.",
            "Wall-level connection",
        )
    add(
        stability.oop_check_provided,
        "Concurrent minor-axis/OOP check supplied",
        "OOP utilization is linked to this wall-level result." if stability.oop_check_provided else "Run the OOP wall tool for the same axial load and section, then enter its utilization.",
        "7.8 / 10.8" if wall.edition == "S304-14" else "8.8 / 11.8",
    )
    if stability.oop_check_provided:
        add(
            stability.oop_stability_passed,
            "Weak-axis slenderness and stability",
            "The linked OOP stability check passes." if stability.oop_stability_passed else "The linked OOP stability check does not pass.",
            "7.8 / 10.8" if wall.edition == "S304-14" else "8.8 / 11.8",
        )
        add(
            stability.combined_utilization is not None
            and stability.combined_utilization <= 1.0 + 1.0e-8,
            "Conservative major/minor interaction screen",
            (
                f"In-plane utilization + OOP utilization = {stability.combined_utilization:.3f}; limit = 1.000."
                if stability.combined_utilization is not None
                else "No combined resistance is available at the entered axial load and moment."
            ),
            "Rational wall-level interaction screen",
        )
    checks.append(
        Check(
            "pass",
            "Factored dead-load compression",
            f"Pd = {pd:.2f} kN; calculated wall self-weight = {self_weight:.2f} kN."
            + (" A direct Pd override is used." if wall.dead_load_compression is not None else " Pd = 0.9(D above + included wall self-weight).")
            + (
                " Net uplift (Pf < 0): there is no axial compressive load on the section, so diagonal shear uses Pd = 0 "
                "and sliding uses C = Pf + phi_s As fy."
                if wall.factored_axial < 0.0
                else ""
            ),
            "7.10 / 10.10" if wall.edition == "S304-14" else "8.10 / 11.10",
        )
    )
    checks.append(
        Check(
            "pass",
            "Solid rectangular wall scope",
            "Flanged walls, openings, building-level load distribution, and seismic system classification are excluded by scope.",
            "Declared scope",
        )
    )
    return tuple(checks)


def demand_utilization(demand: float, resistance: float | None) -> float | None:
    if resistance is None or resistance < 0.0:
        return None
    return demand / resistance if resistance > 0.0 else (0.0 if demand == 0.0 else None)


def _moment_resistance_at_demand(wall: WallInput, section: SectionProperties) -> float | None:
    axial = wall.factored_axial
    tension_cap = _tension_cap(wall, section)
    if axial < -tension_cap or axial > _axial_cap(wall, section):
        return None
    if wall.wall_type == "Unreinforced masonry":
        return _unreinforced_point(wall, section, axial).m
    if axial == -tension_cap:
        return 0.0
    return section_point_at_c(wall, _solve_neutral_axis(wall, section, axial), section).m


def _solve_neutral_axis(wall: WallInput, section: SectionProperties, axial: float) -> float:
    """Neutral-axis depth c of the strain-compatible section at axial load P."""

    lower = 1.0e-9
    upper = wall.length / min(beta_one(s.fm) for s in section.segments)
    while section_point_at_c(wall, upper, section).p < axial:
        upper *= 2.0
    for _ in range(70):
        middle = (lower + upper) / 2.0
        if section_point_at_c(wall, middle, section).p < axial:
            lower = middle
        else:
            upper = middle
    return (lower + upper) / 2.0


def _computed_uncracked_area(wall: WallInput, section: SectionProperties) -> tuple[float, str]:
    """Auc of the between-course shear-bond route (A6), from the section state.

    Auc = the uncracked portion of Ae (symbols, S304-14 PDF p29 / S304:24
    p34; 7.10.5.1 p57 / 8.10.5 p64). The standard gives no method; the app
    uses the section state at the entered Pf and Mf:
    * unreinforced, uncracked (linear elastic tension <= phi_m ft, 7.2.4 p50 /
      8.2.4 p57): Auc = Ae;
    * unreinforced, cracked (linear elastic, no tension): compressed length
      3(lw/2 - e), e = Mf/Pf, clipped to [0, lw]; Pf <= 0 gives 0. At
      e = lw/3 this is lw/2 (textbook Ex 7.11, Auc = 2 tf lw/2);
    * reinforced: Ae within the neutral-axis depth c of the strain-compatible
      section at Pf (the state at Mr(Pf)).
    """

    if wall.factored_axial < 0.0:
        return 0.0, "0: net axial tension on the joint"
    p = wall.factored_axial * 1000.0
    m = wall.factored_moment * 1_000_000.0
    if wall.wall_type == "Unreinforced masonry":
        if not wall.unreinforced_precracked and m <= (PHI_M * section.ft + p / section.area) * section.section_modulus + 1.0e-6:
            return section.area, "uncracked under Pf and Mf (linear elastic tension <= phi_m ft): Auc = Ae"
        if p <= 0.0:
            return 0.0, "0: cracked section with Pf = 0"
        e = m / p
        compressed = min(max(3.0 * (wall.length / 2.0 - e), 0.0), wall.length)
        thickness = section.segments[0].effective_thickness
        return compressed * thickness, (
            f"cracked, linear elastic with no tension: e = Mf/Pf = {e:.0f} mm, compressed length "
            f"3(lw/2 - e) = {compressed:.0f} mm (0 to lw), Auc = {compressed:.0f} x {thickness:.1f}"
        )
    if wall.factored_axial > _axial_cap(wall, section) + 1.0e-9:
        return 0.0, "0: Pf exceeds Pr,max, no section solution"
    c = _solve_neutral_axis(wall, section, wall.factored_axial)
    area = sum(
        s.effective_thickness * max(0.0, min(s.x1, c) - s.x0)
        for s in section.segments
    )
    return area, f"compression zone of the strain-compatible section at Pf: c = {c:.0f} mm, Auc = Ae within c"


def calculate_wall(wall: WallInput) -> WallResult:
    physical_section = section_properties(wall, "Discrete")
    discrete_curve, discrete_cap = interaction_curve(wall, physical_section)
    discrete_mr = _moment_resistance_at_demand(wall, physical_section)
    section = physical_section
    curve = discrete_curve
    cap = discrete_cap
    moment_resistance = discrete_mr
    alternate_curve: tuple[InteractionPoint, ...] | None = None
    alternate_mr: float | None = None
    if wall.wall_type == "Partially grouted reinforced masonry":
        smeared_section = section_properties(wall, "Smeared")
        smeared_curve, smeared_cap = interaction_curve(wall, smeared_section)
        smeared_mr = _moment_resistance_at_demand(wall, smeared_section)
        if wall.partial_grout_method == "Smeared":
            section, curve, cap, moment_resistance = (
                smeared_section,
                smeared_curve,
                smeared_cap,
                smeared_mr,
            )
            alternate_curve, alternate_mr = discrete_curve, discrete_mr
        elif wall.partial_grout_method == "Discrete":
            alternate_curve, alternate_mr = smeared_curve, smeared_mr
        else:
            alternate_curve, alternate_mr = smeared_curve, smeared_mr
            cap = min(discrete_cap, smeared_cap)
            if discrete_mr is None or smeared_mr is None:
                moment_resistance = None
            elif smeared_mr < discrete_mr:
                section, curve, moment_resistance = smeared_section, smeared_curve, smeared_mr
                alternate_curve, alternate_mr = discrete_curve, discrete_mr
            else:
                moment_resistance = discrete_mr
    tension_cap = _tension_cap(wall, section)
    pm_utilization = demand_utilization(wall.factored_moment, moment_resistance)
    self_weight = _wall_self_weight(wall, physical_section)
    pd = _pd(wall, self_weight)
    shear = _shear_result(wall, physical_section, pd)
    sliding = _sliding_result(wall, physical_section, pd)
    detailing = _detailing_result(wall, physical_section)
    sliding_utilization = demand_utilization(wall.factored_shear, sliding.resistance)
    stability = StabilityResult(
        combined_utilization=(
            pm_utilization + wall.oop_utilization
            if pm_utilization is not None and wall.oop_check_provided
            else None
        ),
        oop_check_provided=wall.oop_check_provided,
        oop_stability_passed=wall.oop_stability_passed,
    )
    checks = _checks(
        wall,
        physical_section,
        cap,
        tension_cap,
        moment_resistance,
        shear,
        sliding,
        detailing,
        stability,
        self_weight,
        pd,
    )
    flex_clause = ("7" if wall.edition == "S304-14" else "8") if wall.wall_type == "Unreinforced masonry" else ("10" if wall.edition == "S304-14" else "11")
    shear_clause = (
        "7.10" if wall.wall_type == "Unreinforced masonry" else "10.10"
    ) if wall.edition == "S304-14" else (
        "8.10" if wall.wall_type == "Unreinforced masonry" else "11.10"
    )
    # C1: diagonal-shear quantities belong to 7.10.2 / 8.10.2 (unreinforced,
    # S304-14 p55-56, S304:24 p63) or 10.10.2 / 11.10.2 (reinforced, p80 / p95).
    diagonal_clause = shear_clause + ".2"
    trace = (
        TraceEntry(
            "f'm,ug",
            f"{section.fm_ungrouted:.3f}",
            "MPa",
            "CSA Table 4 concrete-block value"
            + (
                f" (unit strength {wall.nominal_unit_strength:g} MPa: row '30 or more')"
                if wall.nominal_unit_strength > 30.0
                else ""
            ),
            "Table 4",
        ),
        TraceEntry("f'm,g", f"{section.fm_grouted:.3f}", "MPa", "CSA Table 4 grouted-block value", "Table 4"),
        TraceEntry("f'm,eff", f"{section.weighted_fm:.3f}", "MPa", "sum(f'm,i Ai) / Ae", "Table 4 partial-grout note"),
        TraceEntry("Ae", f"{section.area:.1f}", "mm2", "mortar-bedded area plus grouted void area", f"{flex_clause}.3"),
        TraceEntry("gamma_g", f"{section.gamma_g:.4f}", "-", "1.0 fully grouted or full solid block; otherwise (hollow, partially grouted, semi-solid) min(Ae/Ag, 0.5)", diagonal_clause),
        TraceEntry("Pr,max", f"{cap:.3f}", "kN", "0.80 [sum(0.85 phi_m f'm,i Ai) + eligible compression-steel net force]", f"{flex_clause}.4"),
        TraceEntry("Mr(Pf)", "-" if moment_resistance is None else f"{moment_resistance:.3f}", "kN-m", "elastic/cracked section envelope" if wall.wall_type == "Unreinforced masonry" else "strain-compatible P-M curve; reduced arm for squat walls", f"{flex_clause}.2"),
        TraceEntry("dv", f"{shear.effective_depth:.1f}", "mm", _effective_shear_depth(wall)[1], _effective_shear_depth(wall)[2]),
        TraceEntry("M/(Vdv)", f"{shear.moment_shear_ratio:.4f}", "-", "limited to 0.25 through 1.0", diagonal_clause),
        TraceEntry(
            "vm",
            "-" if shear.masonry_shear_strength is None else f"{shear.masonry_shear_strength:.4f}",
            "MPa",
            (
                S304_24_URM_VM_NOTE
                if wall.edition == "S304:24" and wall.wall_type == "Unreinforced masonry"
                else (
                    "0.16(2 - Mf/(Vf dv)) sqrt(f'm)"
                    if wall.edition == "S304-14"
                    else "not used: S304:24 11.10.2 beta route"
                )
            ),
            # vm: S304-14 7.10.2.3 (p56) / 10.10.2.3 (p81); S304:24 8.10.2.3
            # (new PDF p63, June 2025 errata).
            diagonal_clause if shear.masonry_shear_strength is None else diagonal_clause + ".3",
        ),
        TraceEntry("Vm", f"{shear.masonry_resistance:.3f}", "kN", shear.method, diagonal_clause),
        TraceEntry("Vs", f"{shear.steel_resistance:.3f}", "kN", shear.method, diagonal_clause),
        TraceEntry("Vr", f"{shear.resistance:.3f}", "kN", "min(Vm + Vs, Vr,max)", diagonal_clause),
        TraceEntry(
            "Vr without Av",
            "-" if shear.resistance_without_horizontal is None else f"{shear.resistance_without_horizontal:.3f}",
            "kN",
            (
                "not used: unreinforced wall"
                if shear.horizontal_steel_required is None
                else (
                    "same wall with no horizontal steel; horizontal steel "
                    + ("required" if shear.horizontal_steel_required else "not required")
                    + " to resist in-plane shear"
                    + (" (stack pattern)" if wall.bond_pattern == "Stack pattern" else " (Vf > Vr without Av)" if shear.horizontal_steel_required else " (Vf <= Vr without Av)")
                )
            ),
            ("10.15.1.4" if wall.edition == "S304-14" else "11.15.1.4") if shear.horizontal_steel_required is not None else diagonal_clause,
        ),
        TraceEntry("self-weight", f"{self_weight:.3f}", "kN", "unit material plus grout volume", "wall-level dead load"),
        TraceEntry("Pd", f"{pd:.3f}", "kN", "0.9(D above + included wall self-weight), unless overridden", diagonal_clause),
        TraceEntry(
            "Pd (diagonal shear)",
            "-" if shear.diagonal_shear_pd is None else f"{shear.diagonal_shear_pd:.3f}",
            "kN",
            (
                "0: net uplift (Pf < 0), no axial compressive load on the section; sliding uses C = Pf + steel"
                if wall.factored_axial < 0.0
                else "Pd above (axial compressive load on the section)"
            ),
            ("10.10.2.1" if wall.wall_type != "Unreinforced masonry" else "7.10.2.1")
            if wall.edition == "S304-14"
            else ("3.2 Pd / 11.10.2.6.1" if wall.wall_type != "Unreinforced masonry" else "3.2 Pd / 8.10.2.1"),
        ),
        TraceEntry("beta", "-" if shear.beta is None else f"{shear.beta:.6f}", "-", shear.method, diagonal_clause),
        TraceEntry("theta", "-" if shear.theta_degrees is None else f"{shear.theta_degrees:.3f}", "deg", shear.method, diagonal_clause),
        TraceEntry(
            "epsilon_x",
            "-" if shear.epsilon_x is None else f"{shear.epsilon_x:.7f}",
            "-",
            "S304:24 general shear method: (Mf/dv + Vf + 0.5 Nf) / (2 Es As), 0 to 0.003"
            + (
                ""
                if shear.epsilon_x_doubled is None
                else (
                    f"; net tension: compression-face stress Pf/Ae + Mf/S = {shear.compression_face_stress:.3f} MPa "
                    + (
                        "< 0, face cracked, so eps_x doubled (11.10.2.6.3 e)"
                        if shear.epsilon_x_doubled
                        else ">= 0, face not cracked, so eps_x not doubled (11.10.2.6.3 e)"
                    )
                    + "; general method used for any net tension (11.10.2.4, 'significant' not defined)"
                )
            ),
            diagonal_clause if shear.epsilon_x_doubled is None else "11.10.2.6.3",
        ),
        TraceEntry("ze", "-" if shear.ze is None else f"{shear.ze:.3f}", "mm", "S304:24 general shear method", diagonal_clause),
        TraceEntry("ft", f"{section.ft:.3f}", "MPa", _ft_basis(wall), _ft_clause(wall)),
        TraceEntry("Vr,slide", f"{sliding.resistance:.3f}", "kN", sliding.method, shear_clause + ".5"),
        TraceEntry(
            "Auc",
            "-" if sliding.bond_route is None else f"{sliding.uncracked_area:.1f}",
            "mm2",
            (
                "between-course shear-bond area: " + sliding.uncracked_area_basis
                if sliding.bond_route is not None
                else "not used at the support joint"
            ),
            _bond_route_clause(wall),
        ),
        TraceEntry("Vr,vertical joint", "-" if shear.stack_vertical_resistance is None else f"{shear.stack_vertical_resistance:.3f}", "kN", "stack-pattern vertical joint resistance; checked separately from horizontal Vf", shear_clause + ".4"),
        TraceEntry(
            "dcs (vertical bars)",
            "-" if not (section.bar_positions or _urm_dowels_entered(wall)) else f"{_dcs(wall, physical_section, horizontal=False)[0]:.1f}",
            "mm",
            (
                "not used: no vertical bars"
                if not (section.bar_positions or _urm_dowels_entered(wall))
                else _dcs(wall, physical_section, horizontal=False)[1] + "; (dcs + Ktr) <= 2.5 db, Ktr = 0"
            ),
            "2.3 dcs / 12.4.2.3" if wall.edition == "S304-14" else "3.2 dcs / 13.4.2.3",
        ),
        TraceEntry(
            "vertical ld",
            f"{(detailing.vertical_tension_development or 0.0):.3f}",
            "mm",
            "CSA straight deformed-bar development in tension"
            + (
                "; " + _ld_basis(wall, physical_section, horizontal=False)
                if section.bar_positions or _urm_dowels_entered(wall)
                else ""
            ),
            "12.4.2.3 / 12.4.2.5" if wall.edition == "S304-14" else "13.4.2.3 / 13.4.2.5",
        ),
        TraceEntry(
            "vertical ld (compression)",
            "-" if detailing.vertical_compression_development is None else f"{detailing.vertical_compression_development:.3f}",
            "mm",
            (
                "not used: tied compression steel not credited"
                if detailing.vertical_compression_development is None
                else "max(0.24 db fy / sqrt(f'gr), 0.044 db fy, 200 mm); required with the tension ld because tied compression steel is credited"
            ),
            "12.4.3" if wall.edition == "S304-14" else "13.4.3",
        ),
        TraceEntry(
            "lap required",
            "-" if detailing.lap_required is None else f"{detailing.lap_required:.3f}",
            "mm",
            (
                "no lap splice entered"
                if detailing.lap_required is None
                else f"Class {wall.splice_class} tension lap = {detailing.tension_lap_required:.1f}"
                + (
                    ""
                    if detailing.compression_lap_required is None
                    else f"; compression lap = {detailing.compression_lap_required:.1f}"
                    + (" (x 0.83, ties >= 0.0015 t s)" if detailing.compression_lap_confined else "")
                    + "; governing = larger"
                )
            ),
            ("12.5.4.2" if wall.edition == "S304-14" else "13.5.4.2")
            + ("" if detailing.compression_lap_required is None else (" / 12.5.5" if wall.edition == "S304-14" else " / 13.5.5")),
        ),
        TraceEntry(
            "continuing-bar embedment",
            "-" if detailing.continuing_embedment_required is None else f"{detailing.continuing_embedment_required:.3f}",
            "mm",
            (
                "not used: vertical bars continuous or wall unreinforced"
                if detailing.continuing_embedment_required is None
                else "ld + max(d, 12 db) beyond the point where the terminated bars are no longer needed for flexure"
            ),
            "12.4.8.4" if wall.edition == "S304-14" else "13.4.8.4",
        ),
        TraceEntry(
            "bond-beam ld",
            "-" if detailing.horizontal_development_required is None else f"{detailing.horizontal_development_required:.3f}",
            "mm",
            (
                "not used: no bond-beam bars"
                if detailing.horizontal_development_required is None
                else _ld_basis(wall, physical_section, horizontal=True)
                + "; dcs "
                + _dcs(wall, physical_section, horizontal=True)[1]
            ),
            "12.4.2.3 / 12.4.2.5" if wall.edition == "S304-14" else "13.4.2.3 / 13.4.2.5",
        ),
        TraceEntry(
            "joint-wire lap",
            "-" if detailing.joint_wire_lap_required is None else f"{detailing.joint_wire_lap_required:.3f}",
            "mm",
            _joint_wire_lap(wall)[2],
            "10.15.3 / 12.4.1.3 / 12.4.2 / 12.5.4.2" if wall.edition == "S304-14" else "11.15.3 / 13.4.1.3 / 13.4.2 / 13.5.4.2",
        ),
        TraceEntry(
            "seismic basis",
            _seismic_basis(wall),
            "-",
            (
                "URM ban and seismic minimum reinforcement where IEFaSa(0.2) >= 0.35"
                if wall.edition == "S304-14"
                else "URM ban and seismic minimum reinforcement in Seismic Category SC3 or SC4"
            ),
            "4.5.1 / 16.4.5.1" if wall.edition == "S304-14" else "5.5.1 / 17.4.5.1",
        ),
        TraceEntry(
            "member type",
            "column-sized" if _column_sized(wall) else "wall",
            "-",
            f"column if h > 5(t + 10) = {5.0 * (wall.thickness + 10.0):.0f} mm and l < 3(t + 10) = {3.0 * (wall.thickness + 10.0):.0f} mm",
            "2.2" if wall.edition == "S304-14" else "3.1",
        ),
    )
    return WallResult(
        wall=wall,
        section=section,
        curve=curve,
        alternate_curve=alternate_curve,
        axial_cap=cap,
        tension_cap=tension_cap,
        moment_resistance=moment_resistance,
        alternate_moment_resistance=alternate_mr,
        pm_utilization=pm_utilization,
        shear=shear,
        sliding=sliding,
        detailing=detailing,
        stability=stability,
        self_weight=self_weight,
        pd=pd,
        sliding_resistance=sliding.resistance,
        sliding_utilization=sliding_utilization,
        checks=checks,
        trace=trace,
    )


__all__ = [
    "BAR_AREAS",
    "BAR_PROPERTIES",
    "CalculationError",
    "Check",
    "DetailingResult",
    "InteractionPoint",
    "SectionProperties",
    "ShearResult",
    "SlidingResult",
    "StabilityResult",
    "TraceEntry",
    "URM_FULL_SOLID",
    "URM_GROUTED",
    "URM_HOLLOW",
    "URM_SEMI_SOLID",
    "WallInput",
    "WallResult",
    "beta_one",
    "calculate_wall",
    "demand_utilization",
    "interaction_curve",
    "masonry_strengths",
    "moment_at_axial_load",
    "section_point_at_c",
    "section_properties",
]
