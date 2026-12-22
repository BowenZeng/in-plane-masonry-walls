"""Concurrent section actions and batch checks, independent of Streamlit.

Load sets come from nbc_load_sets: the NBC 2025 Table 4.1.3.2.-A set for the
declared conditions (NBC2025_COMBINATIONS) and the legacy reference set for the
declared occupancy (LEGACY_COMBINATIONS: each combination of S304-14 4.2.2.2 and
of NBC 2015 Table 4.1.3.2.-A without crane loads is a row; not an NBC 2025 set).
REFERENCE_COMBINATIONS is the ordinary-occupancy set only. Each scalar factor
applies to the whole action vector.
Resistance equations remain in in_plane_engine.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field, replace
from hashlib import sha256
import json
import math
import numbers
from typing import Mapping, Sequence

if __package__:
    from . import in_plane_engine as engine
    from . import nbc_load_sets as nbc
else:
    import in_plane_engine as engine
    import nbc_load_sets as nbc

LOAD_TYPES = nbc.LOAD_TYPES
BASE_TYPES = nbc.BASE_TYPES
EDITIONS = ("S304-14", "S304:24")
DCNT_COLUMN = "Counteracting dead load D_cnt (kN)"
NLAT_COLUMN = "Signed lateral axial in this case (kN)"
NCB_COLUMN = "Coupling-beam axial in this case (kN)"
# G11 (ND-M1, L-2): factored axial tension of this case from loads other than
# D, W and E (L, S, H, Other and the parts); it lowers Pd (zero or negative).
NUP_COLUMN = "Uplift from other loads in this case (kN)"
EQ_COLUMN = "Earthquake case"
ADD_SELF_WEIGHT = "Add calculated self-weight"
SELF_WEIGHT_INCLUDED = "Already included in D"
DIRECT_SELF_WEIGHT = "Entered Pf includes all factored actions; self-weight is not added"
# Bumped whenever a calculation rule changes, so reviewed case supplements go
# stale. 2026-12 G1: S304:24 8.10.2.3 June 2025 errata (vm with sqrt(f'm)) and
# WallInput.apply_proposed_8_10_2_3_correction removed (register I-5). G2:
# squat walls, S304:24 11.2.8 dew at the area centroid of the bars in tension
# (ND-1) and no a >= d cut-off (ND-4) (register I-10). G3: full solid and
# semi-solid units (A3, ND-M3) and a flashing at the checked section (A4,
# ERV-3: ft = 0, no Auc across it, entered flashing friction). G4: base dowels
# of unreinforced walls in C at the support joint (B3, ER-6); unreinforced
# horizontal steel no longer checked against reinforced-wall limits (B2, ER-7).
# G5: S304-14 dv = max(0.9 d, 0.72 lw) without distributed flexural steel
# (ER-5, ND-5); end anchorage of horizontal shear steel (ERV-1: hooks of any
# size, no straight ld with end anchorage, no joint-wire anchorage tick); no
# end-bar tributary minimum (ND-6). G6: bond-beam epoxy k2 (A7, ER-3);
# compression ld and lap with the 0.83 tie factor (A8, ER-10); joint-wire
# fy <= 485 MPa, Class B lap and smooth wire (A9, A10, ER-2); bond-beam bar
# groups (ERV-2); k1 not declared (UI-6).
# G7: terminated vertical bars checked (minimum-steel continuity review item,
# continuing-bar embedment, tension-zone cut-off) instead of UNSUPPORTED (A5).
# G5 review: bond-beam hooks anchor 10M / 15M bars in both editions (12.4.11.2 /
# 13.4.11.2); a 20M / 25M hook needs ldh in S304-14 (register I-17) and does
# not anchor in S304:24 (11.10.2.1).
# G7 review: the 12.4.8.5 / 13.4.8.5 spacing limit uses the tension-centroid d;
# the 12.4.8.3 / 13.4.8.3 extension has no default (INCOMPLETE when blank).
# G8: Auc between courses computed from the in-plane section state at Pf and
# Mf unless entered (A6, reverses F-045); an entry above it is used only when
# confirmed (ER-11, ND-M4); the computed Auc is in-plane only (R3, OP3).
# G9: seismic minimum steel, spacing and URM limit from the entered hazard
# (IEFaSa(0.2) / Seismic Category) for every wall, not from the earthquake
# factor (A1, R1, R2, ER-1, ER-8, L-3, M-1); ties in mortar joints (12.2.5 /
# 13.2.5 with 12.1.4 / 13.1.4) and construction confirmations (A11).
# G11: Pd in the checks is min(Pd_case, Pf) (L-2, ND-2; register I-3); the
# case Pd subtracts the factored uplift of the other loads N_up (ND-M1); the
# direct-row D_cnt has no default (loads M-2); the legacy set gains its
# principal-only rows (L-1); NBC 2025 rows need ULS-specified S and W (L-4).
# G10, G12, G13 and G14 changed no calculation rule (reporting, status words,
# verification, texts and docs). G8 review: the computed Auc of a reinforced
# wall is Ae while the effective section has no net tension under Pf and Mf
# (bars ignored, 10.10.5 Note 1 / 11.10.5 Note 1; masonry tension neglected,
# 10.2.4 / 11.2.4); before, it was always c at Mr(Pf). Final review: net
# axial tension on an unreinforced wall is evaluated and fails against Tr,max =
# 0 (S304-14 5.2.3 / S304:24 6.2.3); before, the engine refused it (INVALID).
# Final review: the head-joint force Ch of a stack-pattern wall needs continuous
# steel developed on both sides of the joint, not the end anchorage that Vs
# needs (7.10.4, 10.10.4 / 8.10.4, 11.10.4; F2, F4); the S304:24 seismic minimum
# counts a hooked 20M / 25M bond-beam bar with ldh (13.4.5; F5), as S304-14 did.
# Final review: d of the S304:24 13.4.8.5 b) spacing limit is the depth of the
# extreme tension bar (3.2, "extreme layer"; F6, F10); S304-14 keeps the
# tension centroid of the G7 review (2.3).
# Final review: the legacy set needs a declared occupancy, and a storage
# occupancy adds R22-R24, the companion 1.0L of S304-14 4.2.2.2 Note (4) with
# 1.4W and with 0.25S + 1.0E (F15). It also has the printed companions that lay
# between two rows: R25/R26 = 1.5L + 0.5S and, for an ordinary occupancy,
# R27/R28 = 1.5S + 0.5L (F16). A storage occupancy also has R29/R30 = 1.5L + 1.5S,
# case 3 of NBC 2015 Table 4.1.3.2.-A with the companion L raised by 0.5
# (4.1.3.2.(7); F19).
# tests/test_release_repairs.py CalculationSemanticsTests pins this string: a
# group that changes a calculation rule appends its entry here and updates the
# tag list and the pinned hash there on purpose.
CALCULATION_SEMANTICS = ("IP release repairs 2026-11 (R02,R04,R06,R09,R13,R14); audit port 2026-12 G1 (S304:24 8.10.2.3 errata); "
                         "G2 (squat dew at the tension-steel centroid; no a >= d cut-off); "
                         "G3 (full solid / semi-solid units; flashing at the checked section); "
                         "G4 (unreinforced base dowels in C; unreinforced horizontal steel per Cl. 7 / 8); "
                         "G5 (S304-14 dv max(0.9d, 0.72lw) without distributed steel; no end-bar minimum; "
                         "hooks of any size, no ld with end anchorage, no joint-wire anchorage tick); "
                         "G6 (bond-beam epoxy k2; compression ld and lap with 0.83 tie factor; wire fy <= 485, "
                         "wire Class B lap and smooth wire; bond-beam bar groups; k1 not declared); "
                         "G7 (terminated vertical bars: 10.15.1.2 review, 12.4.8.4 embedment, 12.4.8.5 cut-off); "
                         "G5 review (bond-beam hooks: 10M / 15M both editions, S304-14 20M / 25M with ldh, "
                         "S304:24 none); "
                         "G7 review (12.4.8.5 s <= d/(8 beta_b) with the tension-centroid d, no default "
                         "termination extension); "
                         "G8 (computed Auc from the in-plane state at Pf and Mf; an entry above it only when "
                         "confirmed; out-of-plane Auc item); "
                         "G9 (seismic minimum steel and URM limit from IEFaSa(0.2) / Seismic Category, not the E "
                         "factor; ties in mortar joints 12.2.5 / 13.2.5; construction confirmations); "
                         "G11 (Pd used = min(Pd_case, Pf); Pd_case less the uplift of other loads N_up; no default "
                         "direct-row D_cnt; legacy principal-only rows; NBC 2025 rows need ULS-specified S and W); "
                         "G8 review (reinforced computed Auc = Ae while the effective section has no net tension); "
                         "Final review URM uplift (unreinforced net axial tension evaluated, Tr,max = 0, "
                         "5.2.3 / 6.2.3); "
                         "Final review horizontal steel (stack-pattern Ch without the Vs end anchorage, 10.10.4 / "
                         "11.10.4; S304:24 seismic minimum with ldh of a hooked 20M / 25M bar, 13.4.5); "
                         "Final review cut-off depth (S304:24 13.4.8.5 b) with d to the extreme tension bar, 3.2); "
                         "Final review legacy storage rows (S304-14 4.2.2.2 Note (4) companion 1.0L with 1.4W and "
                         "1.0E, R22-R24; the legacy set needs a declared occupancy); "
                         "Final review legacy tabulated companions (S304-14 4.2.2.2 case 2 with 0.5S, R25/R26; "
                         "case 3 with 0.5L for an ordinary occupancy, R27/R28); "
                         "Final review NBC 2015 storage rows (Table 4.1.3.2.-A case 3 with the 4.1.3.2.(7) companion "
                         "1.5L, R29/R30)")


@dataclass(frozen=True)
class Action:
    p: float = 0.0
    m: float = 0.0
    v: float = 0.0
    stack_v: float | None = None


NBC2025_LOAD_SET = "NBC 2025 Table 4.1.3.2.-A"


@dataclass(frozen=True)
class Combination:
    combination_id: str
    name: str
    factors: Mapping[str, float]
    enabled: bool = True
    error: str = ""
    tags: tuple[str, ...] = ()


def _combination(row: nbc.FactorRow) -> Combination:
    return Combination(row.row_id, row.name, {key: row.factors.get(key, 0.0) for key in LOAD_TYPES},
                       tags=row.tags)


def load_set_text(tags: Sequence[str]) -> str:
    """The "Load set" text of a generated row by its tags, for valid rows and rows in input error (F18)."""
    return (NBC2025_LOAD_SET if "nbc2025" in tags
            else nbc.legacy_label(tags) if "legacy reference" in tags
            else "custom factors")


def LEGACY_COMBINATIONS(occupancy: str) -> tuple[Combination, ...]:  # noqa: N802
    """Legacy reference rows for the declared occupancy of the area carrying L: "ordinary" (25) or "storage" (28).

    The companion L is larger for storage: S304-14 4.2.2.2 Note (4) (PDF p38) raises 0.5L to 1.0L, NBC 2015
    4.1.3.2.(7) adds 0.5. Any other value, None included, is refused (nbc.legacy_set); there is no default.
    """
    return tuple(_combination(row) for row in nbc.legacy_set(occupancy))


# The legacy set of an ORDINARY occupancy (nbc.legacy_label): the 14 earlier
# rows, since G11 (L-1) their 7 principal-only rows R15-R21, and R25-R28 (F16).
# It does not cover a storage occupancy, whose companion L is larger (S304-14
# 4.2.2.2 Note (4); NBC 2015 4.1.3.2.(7); F15, F19), nor an equipment area or
# service room on NBC 2015 loads (4.1.3.2.(7); F24): use
# LEGACY_COMBINATIONS("storage") there.
REFERENCE_COMBINATIONS = LEGACY_COMBINATIONS("ordinary")

# G11 (L-4): Table 4.1.3.2.-A applies 1.0S and 1.0W (0.7S / 0.35S / 0.15S and
# 0.3W as companions) to the NBC 2025 ULS-specified snow and wind loads, whose
# importance factors are those of Table 4.1.6.2. and Table 4.1.7.3. (PDF p452,
# p463, p479); the rows are not generated for loads on another basis.
ULS_SPECIFIED_REQUIRED = ("NBC 2025 Table 4.1.3.2.-A rows apply 1.0S and 1.0W to NBC 2025 ULS-specified snow and "
                          "wind loads (importance factors of Table 4.1.6.2. and Table 4.1.7.3.); declare the entered "
                          "S and W as ULS-specified, or convert them, or use the legacy or custom set.")


def NBC2025_COMBINATIONS(conditions: nbc.LoadConditions) -> tuple[Combination, ...]:  # noqa: N802
    """NBC 2025 Table 4.1.3.2.-A rows for the declared conditions (21 for one L and one S)."""
    if conditions.uls_specified is not True:
        raise ValueError(ULS_SPECIFIED_REQUIRED)
    return tuple(_combination(row) for row in nbc.uls_set(conditions))


def unused_contributions(contributions: Mapping[str, "Action"], combinations: Sequence[Combination],
                         set_name: str) -> list[str]:
    """Non-zero contributions that no enabled combination applies (F-006)."""
    nonzero = [key for key, action in contributions.items()
               if any(getattr(action, c) for c in ("p", "m", "v")) or action.stack_v]
    rows = [nbc.FactorRow(c.combination_id, c.name, c.factors, enabled=c.enabled) for c in combinations]
    return nbc.unused_contribution_findings(nonzero, rows, set_name)


def _set_label(combinations: Sequence[Combination]) -> str:
    """Name of the combination set in the unused-contribution message.

    The strings are those the native UI passes (batch_ui._chosen_set), so the
    message is the same from either entry point.
    """
    tags = [set(c.tags) for c in combinations]
    if tags and all("nbc2025" in t for t in tags):
        return "NBC 2025"
    if tags and all("legacy reference" in t for t in tags):
        return "legacy reference"
    return "custom"


@dataclass(frozen=True)
class LoadCase:
    case_id: str
    name: str
    actions: Action
    enabled: bool = True
    source: str = "Direct factored case"
    section: str = "Base"
    load_basis: str = "Project-supplied factored actions"
    factors: Mapping[str, float] = field(default_factory=dict)
    direction: str = "As entered"
    self_weight_treatment: str = DIRECT_SELF_WEIGHT
    # Counteracting dead load D_cnt (kN, unfactored, including the self-weight
    # above the section); blank in a direct row uses the wall's dead-load basis.
    dead_load_for_pd: float | None = None
    provenance: Mapping[str, object] = field(default_factory=dict)
    error: str = ""
    # Signed factored W/E axial load of this case (kN, compression positive)
    # and its declared coupling-beam part. None = not declared: the
    # Pd-dependent checks are then INCOMPLETE (register I-2).
    lateral_axial: float | None = None
    coupling_axial: float = 0.0
    pd_case: float | None = None
    pd_parts: Mapping[str, float] = field(default_factory=dict)
    pd_basis: str = ""
    earthquake_case: bool = False
    warnings: tuple[str, ...] = ()
    # G11 (ND-M1): factored axial tension of the case from loads other than D,
    # W and E (kN, zero or negative); it lowers Pd as N_lat does (case_pd).
    other_uplift: float = 0.0


@dataclass(frozen=True)
class LinkedOOP:
    utilization: float
    stability_passed: bool
    reference: str = ""


@dataclass(frozen=True)
class CasePd:
    value: float
    parts: Mapping[str, float]
    basis: str


@dataclass(frozen=True)
class CaseSupplement:
    # Signed case Pd from an external source; the source text is required.
    pd_override: float | None = None
    pd_override_source: str = ""
    # Auc/Ae of this case between courses; None = computed by the engine from
    # the case Pf and Mf (G8, A6; reverses F-045). A value above the computed
    # one is used only with uncracked_area_confirmed (ER-11, ND-M4).
    uncracked_area_fraction: float | None = None
    stack_v: float | None = None
    oop: Mapping[str, LinkedOOP] = field(default_factory=dict)
    reviewed_for: str = ""
    uncracked_area_confirmed: bool = False


@dataclass(frozen=True)
class ResistanceCheck:
    check: str
    demand: float | None
    resistance: float | None
    utilization: float | None
    status: str


@dataclass(frozen=True)
class CaseResult:
    case: LoadCase
    edition: str
    result: engine.WallResult | None
    resistance_checks: tuple[ResistanceCheck, ...]
    resistance_status: str
    additional_status: str
    issues: tuple[str, ...] = ()
    fingerprint: str = ""
    supplement_status: str = "Not supplied"
    supplied_inputs: CaseSupplement = field(default_factory=CaseSupplement)


@dataclass(frozen=True)
class GoverningResult:
    edition: str
    check: str
    case_ids: tuple[str, ...]
    utilization: float | None
    unranked_case_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class BatchResult:
    cases: tuple[LoadCase, ...]
    results: tuple[CaseResult, ...]
    governing: tuple[GoverningResult, ...]

    @property
    def all_ip_pass(self) -> bool:
        return bool(self.results) and all(r.resistance_status == "PASS" for r in self.results)


def _finite(value: float, label: str, *, nonnegative: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number.")
    if nonnegative and value < 0.0:
        raise ValueError(f"{label} must be nonnegative.")


def _validate_action(action: Action, label: str) -> None:
    for component in ("p", "m", "v"):
        _finite(getattr(action, component), f"{label} {component.upper()}")
    if action.stack_v is not None:
        _finite(action.stack_v, f"{label} vertical head-joint shear")


def case_pd(dead_counteracting: float, lateral_axial: float, coupling_axial: float = 0.0, *,
            other_uplift: float = 0.0, factor: float = engine.PD_DEAD_LOAD_FACTOR,
            source: str = "case composition") -> CasePd:
    """Pd_case = factor D_cnt + min(0, N_lat - N_cb) + N_cb + N_up, in kN (registers I-1, I-3).

    D_cnt is the counteracting dead load on the section: permanent dead load
    plus the self-weight above it, without a partition allowance or
    counteractive soil. N_lat is the case's signed factored W/E axial load;
    a tensile value always reduces Pd. N_cb is the part of N_lat declared
    coupling-beam axial load, the only part that may add compression. N_up
    (G11, ND-M1) is the factored tension of the case from the other loads (L,
    S, H, Other and the parts), zero or negative: uplift from any load lowers
    the compression on the section (Pd, S304-14 2.3 / 10.10.2.1, S304:24
    Clause 3), while live and snow compression never enters Pd. The factor is
    0.9 in every combination. The checks use min(Pd_case, Pf) (engine, G11).
    """
    _finite(dead_counteracting, "Counteracting dead load D_cnt", nonnegative=True)
    _finite(lateral_axial, "Signed lateral axial load")
    _finite(coupling_axial, "Coupling-beam axial load")
    _finite(other_uplift, "Uplift from other loads")
    if other_uplift > 0.0:
        raise ValueError("Uplift from other loads must be zero or negative (tension negative); compression from "
                         "live, snow and other loads never enters Pd.")
    value = factor * dead_counteracting + min(0.0, lateral_axial - coupling_axial) + coupling_axial + other_uplift
    parts = {"dead_counteracting_kN": dead_counteracting, "lateral_axial_kN": lateral_axial,
             "coupling_beam_axial_kN": coupling_axial, "other_uplift_kN": other_uplift, "pd_factor": factor}
    basis = (f"{source}: {factor:g} x D_cnt {dead_counteracting:.2f} + min(0, N_lat {lateral_axial:.2f} "
             f"- N_cb {coupling_axial:.2f}) + N_cb + N_up {other_uplift:.2f} = {value:.2f} kN")
    return CasePd(value, parts, basis)


def generate_load_cases(
    contributions: Mapping[str, Action],
    combinations: Sequence[Combination],
    *,
    self_weight: float = 0.0,
    self_weight_treatment: str = ADD_SELF_WEIGHT,
    section: str = "Base",
    load_basis: str = "Project load basis to be confirmed",
    coupling_beam_axial: bool = False,
    conditions: nbc.LoadConditions | None = None,
    set_name: str | None = None,
) -> tuple[LoadCase, ...]:
    """Combine signed linear actions; retain invalid formulas as visible cases.

    A non-zero contribution (a NaN counts as non-zero) that no enabled row
    applies is refused (F-006, C02): every row is then returned as an invalid
    case naming the omitted contribution, so no batch built from it passes.
    ``set_name`` names the set in that message (default: inferred from the
    row tags, "NBC 2025", "legacy reference" or "custom"). There is no default
    set (G11, L-1): pass NBC2025_COMBINATIONS(conditions),
    LEGACY_COMBINATIONS(occupancy) or your own rows (REFERENCE_COMBINATIONS is the
    legacy set of an ordinary occupancy only).

    Omitted load types mean zero. A missing stack_v for any contributing load
    leaves the joint demand unknown (explicit zero is distinct from missing).
    Each case carries its Pd_case (case_pd): D_cnt is D plus the added
    self-weight (plus D_soil only where the soil resists, never the partition
    allowance), N_lat the signed factored W and E axial loads of the case
    including their fixed parts; the E axial load counts as coupling-beam
    axial only when declared so (conditions.coupling_beam_axial or the flag).
    N_up is the factored tension of every other load type of the case
    (other_uplift_component). The NBC 2025 rows need their conditions, with
    ULS-specified S and W (an error otherwise).
    """
    if conditions is not None:
        coupling_beam_axial = coupling_beam_axial or conditions.coupling_beam_axial
    cases = []
    duplicate_ids = {key for key, count in Counter(c.combination_id for c in combinations if c.enabled).items() if count > 1}
    unused = unused_contributions(contributions, combinations,
                                  set_name if set_name is not None else _set_label(combinations))
    for definition in combinations:
        context = dict(
            case_id=definition.combination_id, name=definition.name,
            enabled=definition.enabled, source="Generated linear combination",
            section=section, load_basis=load_basis, factors=dict(definition.factors),
            self_weight_treatment=self_weight_treatment,
            provenance={"contributions": {k: asdict(v) for k, v in contributions.items()},
                        "calculated_self_weight_kN": self_weight, "row_tags": list(definition.tags),
                        "load_set": load_set_text(definition.tags),
                        "conditions": asdict(conditions) if conditions is not None else None},
        )
        try:
            if definition.error:
                raise ValueError(definition.error)
            if unused:
                raise ValueError(" ".join(unused))
            if not definition.combination_id.strip():
                raise ValueError("Combination ID is required.")
            if definition.combination_id in duplicate_ids:
                raise ValueError("Enabled combination IDs must be unique.")
            if "nbc2025" in definition.tags and conditions is None:
                raise ValueError("NBC 2025 rows need the declared load conditions.")
            if "nbc2025" in definition.tags and conditions.uls_specified is not True:
                raise ValueError(ULS_SPECIFIED_REQUIRED)
            unknown = (set(contributions) | set(definition.factors)) - set(LOAD_TYPES)
            if unknown:
                raise ValueError(f"Unknown load types: {', '.join(sorted(unknown))}.")
            findings = nbc.factor_findings(definition.factors)
            errors = [message for level, message in findings if level == "error"]
            if errors:
                raise ValueError(" ".join(errors))
            warnings = tuple(message for level, message in findings if level == "warning")
            if "D_soil" in contributions and contributions["D_soil"].p and conditions is None:
                raise ValueError("A soil contribution needs the declared load conditions (soil_resisting).")
            _finite(self_weight, "Calculated self-weight", nonnegative=True)
            if self_weight_treatment not in (ADD_SELF_WEIGHT, SELF_WEIGHT_INCLUDED):
                raise ValueError("Select an explicit self-weight treatment.")
            actions = {key: contributions.get(key, Action(stack_v=0.0)) for key in LOAD_TYPES}
            # D is required for Pd even if a custom formula has a zero D factor.
            _validate_action(actions["D"], "D")
            for key in LOAD_TYPES:
                if definition.factors.get(key, 0.0):
                    _validate_action(actions[key], key)
            dead = actions["D"].p + (self_weight if self_weight_treatment == ADD_SELF_WEIGHT else 0.0)
            actions["D"] = replace(actions["D"], p=dead)
            # Counteracting dead load: no partition allowance; soil only where it resists (4.1.4.1.(5)-(6)).
            dead_counteracting = dead + (actions["D_soil"].p if conditions is not None and conditions.soil_resisting else 0.0)
            for suffix, signed in nbc.expand_directions(definition.factors):
                factors = {key: signed.get(key, 0.0) for key in LOAD_TYPES}
                directions = {key: (1 if factors[key] > 0 else -1) for key in nbc.REVERSIBLE if factors[key]}
                reversible = list(directions)
                active = [key for key in LOAD_TYPES if factors[key] != 0.0]
                summed = {component: sum(factors[key] * getattr(actions[key], component)
                                         for key in active) for component in ("p", "m", "v")}
                stack = (sum(factors[key] * actions[key].stack_v for key in active)
                         if all(actions[key].stack_v is not None for key in active) else None)
                action = Action(**summed, stack_v=stack)
                _validate_action(action, "Combined action")
                direction = ", ".join(f"{key}{'+' if directions[key] > 0 else '-'}" for key in reversible)
                case_id = definition.combination_id + suffix
                axial_by_type = {key: action.p for key, action in actions.items()}
                lateral, coupling = lateral_axial_components(axial_by_type, factors, coupling_beam_axial)
                uplift = other_uplift_component(axial_by_type, factors,
                                                soil_resisting=conditions is not None and conditions.soil_resisting)
                pd = case_pd(dead_counteracting, lateral, coupling, other_uplift=uplift)
                cases.append(LoadCase(**{**context, "case_id": case_id, "factors": factors},
                                      actions=action,
                                      direction=direction or "No reversible term",
                                      dead_load_for_pd=dead_counteracting, lateral_axial=lateral,
                                      coupling_axial=coupling, pd_case=pd.value,
                                      pd_parts=pd.parts, pd_basis=pd.basis,
                                      earthquake_case=bool(definition.factors.get("E", 0.0)
                                                           or definition.factors.get("E_fixed", 0.0)),
                                      warnings=warnings, other_uplift=uplift))
        except (ValueError, TypeError, OverflowError) as error:
            cases.append(LoadCase(**context, actions=Action(math.nan, math.nan, math.nan), error=str(error)))
    return tuple(cases)


LATERAL_TYPES = ("W", "E", "W_fixed", "E_fixed")


def lateral_axial_components(axial_by_type: Mapping[str, float], factors: Mapping[str, float],
                             coupling_beam_axial: bool) -> tuple[float, float]:
    """Signed (Nlat, Ncb), including fixed W/E parts without reversing them."""
    terms = {key: (factors[key] * axial_by_type.get(key, 0.0) if factors.get(key, 0.0) else 0.0)
             for key in LATERAL_TYPES}
    return sum(terms.values()), (terms["E"] + terms["E_fixed"] if coupling_beam_axial else 0.0)


def other_uplift_component(axial_by_type: Mapping[str, float], factors: Mapping[str, float], *,
                           soil_resisting: bool = False) -> float:
    """N_up (G11, ND-M1): the factored tension of the case from every load type
    other than D, the W/E family (N_lat) and soil that resists (in D_cnt), each
    load type taken on its own, so a live or snow compression never offsets an
    uplift: sum of min(0, factor x P) over L, S, H, Other, L_roof, L_deck,
    S_deck, D_partition and non-resisting D_soil. Zero or negative, in kN."""
    excluded = {"D", *LATERAL_TYPES} | ({"D_soil"} if soil_resisting else set())
    return sum(min(0.0, factors[key] * axial_by_type.get(key, 0.0))
               for key in LOAD_TYPES if key not in excluded and factors.get(key, 0.0))


def case_fingerprint(wall: engine.WallInput, case: LoadCase) -> str:
    """Reordering/selection is immaterial; changed wall or source actions is not."""
    geometry = asdict(wall)
    for key in ("edition", "factored_axial", "factored_moment", "factored_shear",
                "dead_load_compression", "pd_basis", "uncracked_area_fraction", "uncracked_area_confirmed",
                "stack_vertical_shear",
                "oop_check_provided", "oop_utilization", "oop_stability_passed"):
        geometry.pop(key)
    if case.dead_load_for_pd is not None:
        geometry.pop("unfactored_dead_load_above")
        geometry.pop("include_wall_self_weight_in_pd")
    # The case part keeps LoadCase.earthquake_case (G9 review): the flag changes no check (the seismic
    # items follow the hazard), but it records whether the case actions include E, so re-labelling a
    # case asks for its reviewed inputs (linked OOP result, Auc/Ae, joint V) to be reviewed again.
    inputs = asdict(case)
    for key in ("enabled", "name"):
        inputs.pop(key)
    encoded = json.dumps({"semantics": CALCULATION_SEMANTICS, "wall": geometry, "case": inputs},
                         sort_keys=True, default=str)
    return sha256(encoded.encode("utf-8")).hexdigest()


def review_supplement(wall: engine.WallInput, case: LoadCase,
                      supplement: CaseSupplement) -> CaseSupplement:
    return replace(supplement, reviewed_for=case_fingerprint(wall, case))


def _resistance(check: str, demand: float | None, resistance: float | None,
                *, outside_axial_domain: bool = False, unsupported: bool = False) -> ResistanceCheck:
    if demand is None or resistance is None:
        # G10 (UI M-7): a resistance the engine cannot model (the deep-section
        # Mr of 10.2.8 / 11.2.8, register I-10) is UNSUPPORTED, as in the checks table.
        return ResistanceCheck(check, demand, resistance, None,
                               "FAIL" if outside_axial_domain else "UNSUPPORTED" if unsupported else "INCOMPLETE")
    # Zero resistance with positive demand is a failure, never a zero ratio.
    utilization = demand / resistance if resistance > 0.0 else (0.0 if demand == 0.0 else math.inf)
    return ResistanceCheck(check, demand, resistance, utilization,
                           "PASS" if demand <= resistance + 1.0e-8 else "FAIL")


def _resistance_checks(result: engine.WallResult) -> tuple[ResistanceCheck, ...]:
    wall = result.wall
    axial = _resistance("Axial compression" if wall.factored_axial >= 0.0 else "Axial tension",
                        abs(wall.factored_axial),
                        result.axial_cap if wall.factored_axial >= 0.0 else result.tension_cap)
    checks = [axial,
              _resistance("P-M", wall.factored_moment, result.moment_resistance,
                          outside_axial_domain=axial.status == "FAIL",
                          unsupported=result.moment_resistance_reason == "deep_section_model_outside_range"),
              _resistance("Diagonal shear", wall.factored_shear, result.shear.resistance),
              _resistance("Sliding", wall.factored_shear, result.sliding.resistance)]
    if wall.bond_pattern == "Stack pattern":
        checks.append(_resistance("Stack-joint shear", wall.stack_vertical_shear,
                                  result.shear.stack_vertical_resistance if wall.stack_joint_area is not None else None))
    return tuple(checks)


def _governing(results: Sequence[CaseResult], editions: Sequence[str]) -> tuple[GoverningResult, ...]:
    governing = []
    for edition in editions:
        members = [result for result in results if result.edition == edition]
        names = {check.check for member in members for check in member.resistance_checks}
        names.update(("Axial compression", "Axial tension", "P-M", "Diagonal shear", "Sliding"))
        for name in ("Axial compression", "Axial tension", "P-M", "Diagonal shear", "Sliding", "Stack-joint shear"):
            if name not in names:
                continue
            ranked, unranked = [], []
            for member in members:
                check = next((c for c in member.resistance_checks if c.check == name), None)
                if member.result is None or (check is not None and check.utilization is None):
                    unranked.append(member.case.case_id)
                elif check is not None:
                    ranked.append((member.case.case_id, check.utilization))
            maximum = max((value for _, value in ranked), default=None)
            ids = tuple(sorted(case_id for case_id, value in ranked
                               if maximum is not None and math.isclose(value, maximum, rel_tol=1.0e-9)))
            governing.append(GoverningResult(edition, name, ids, maximum, tuple(sorted(unranked))))
    return tuple(governing)


def _resolve_pd(wall: engine.WallInput, case: LoadCase,
                supplement: CaseSupplement | None) -> tuple[float | None, str]:
    """The case Pd passed to the engine: a sourced override, the generated
    composition, or the declared direct-row components; otherwise None."""
    if supplement is not None and supplement.pd_override is not None:
        return supplement.pd_override, f"sourced override: {supplement.pd_override_source.strip()}"
    if case.dead_load_for_pd is not None:
        _finite(case.dead_load_for_pd, "Counteracting dead load D_cnt")
        if case.dead_load_for_pd < 0.0:
            raise ValueError("Counteracting dead load D_cnt cannot be negative; enter tensile actions as the "
                             "signed lateral axial load or supply a sourced case Pd.")
    if case.pd_case is not None:
        return case.pd_case, case.pd_basis
    if case.lateral_axial is None:
        return None, "not supplied: the case's signed lateral axial load N_lat is blank"
    if case.dead_load_for_pd is not None:
        dead, source = case.dead_load_for_pd, "case composition"
    elif wall.unfactored_dead_load_above is None:
        # G11 (loads M-2): no default dead load; the sidebar D_cnt starts blank.
        return None, "not supplied: D_cnt is blank in the row and in the sidebar"
    else:
        dead = wall.unfactored_dead_load_above + (
            engine.wall_self_weight(wall) if wall.include_wall_self_weight_in_pd else 0.0)
        source = "case composition with the sidebar D_cnt"
    pd = case_pd(dead, case.lateral_axial, case.coupling_axial, other_uplift=case.other_uplift, source=source)
    return pd.value, pd.basis


def pd_source(wall: engine.WallInput, case: LoadCase, supplement: CaseSupplement | None) -> str:
    """Where the case Pd came from (G11, loads M-2), in the order of _resolve_pd:
    a sourced override, the generated composition, the row's D_cnt, the sidebar
    D_cnt, or not supplied."""
    if supplement is not None and supplement.pd_override is not None:
        return "Sourced override"
    if case.pd_case is not None:
        return "Generated case"
    if case.lateral_axial is None:
        return "Not supplied (N_lat blank)"
    if case.dead_load_for_pd is not None:
        return "Row D_cnt"
    if wall.unfactored_dead_load_above is None:
        return "Not supplied (D_cnt blank)"
    return "Sidebar D_cnt"


def check_load_cases(
    wall: engine.WallInput,
    cases: Sequence[LoadCase],
    supplements: Mapping[str, CaseSupplement] | None = None,
    *, editions: Sequence[str] = EDITIONS,
) -> BatchResult:
    """Evaluate every enabled case; input errors never discard other cases.

    The wall supplies shared geometry/detailing and the direct-mode dead-load
    basis. Case-dependent values on WallInput are deliberately replaced.
    """
    supplements = supplements or {}
    duplicate_ids = {key for key, count in Counter(c.case_id for c in cases if c.enabled).items() if count > 1}
    results = []
    for case in cases:
        if not case.enabled:
            continue
        fingerprint = case_fingerprint(wall, case)
        supplement = supplements.get(case.case_id, CaseSupplement())
        supplied = (supplement.pd_override is not None or supplement.uncracked_area_fraction is not None
                    or supplement.stack_v is not None or bool(supplement.oop))
        stale = supplied and supplement.reviewed_for != fingerprint
        supplement_status = "STALE" if stale else ("Reviewed" if supplied else "Not supplied")
        for edition in editions:
            try:
                if edition not in EDITIONS:
                    raise ValueError(f"Unsupported edition: {edition}.")
                if case.error:
                    raise ValueError(case.error)
                if not case.case_id.strip() or case.case_id in duplicate_ids:
                    raise ValueError("Enabled case IDs must be nonempty and unique.")
                if not case.section.strip():
                    raise ValueError("Identify the checked section.")
                _validate_action(case.actions, "Case")
                if supplement.pd_override is not None:
                    _finite(supplement.pd_override, "Pd override")
                    if not supplement.pd_override_source.strip():
                        raise ValueError("A Pd override is a signed case Pd from an external source; enter its source.")
                if supplement.uncracked_area_fraction is not None:
                    _finite(supplement.uncracked_area_fraction, "Uncracked area fraction", nonnegative=True)
                    if supplement.uncracked_area_fraction > 1.0:
                        raise ValueError("Uncracked area fraction cannot exceed 1.0.")
                if supplement.stack_v is not None:
                    _finite(supplement.stack_v, "Vertical head-joint shear override")
                if stale and (supplement.pd_override is not None
                              or (wall.sliding_plane == "Between masonry courses"
                                  and supplement.uncracked_area_fraction is not None)
                              or (wall.bond_pattern == "Stack pattern" and supplement.stack_v is not None)):
                    results.append(CaseResult(case, edition, None, (), "INCOMPLETE", "OUTSTANDING",
                                              ("Case-specific resistance inputs are stale; review them for the changed wall/actions.",),
                                              fingerprint, supplement_status, supplement))
                    continue
                pd, pd_basis = _resolve_pd(wall, case, None if stale else supplement)
                linked = None if stale else supplement.oop.get(edition)
                if linked is not None:
                    _finite(linked.utilization, f"{edition} OOP utilization", nonnegative=True)
                stack = supplement.stack_v if not stale and supplement.stack_v is not None else case.actions.stack_v
                adjusted = replace(
                    wall, edition=edition, factored_axial=case.actions.p,
                    factored_moment=abs(case.actions.m), factored_shear=abs(case.actions.v),
                    dead_load_compression=pd, pd_basis=pd_basis,
                    uncracked_area_fraction=None if stale else supplement.uncracked_area_fraction,
                    uncracked_area_confirmed=False if stale else supplement.uncracked_area_confirmed,
                    stack_vertical_shear=None if stack is None else abs(stack),
                    oop_check_provided=linked is not None,
                    oop_utilization=linked.utilization if linked else 0.0,
                    oop_stability_passed=linked.stability_passed if linked else False,
                )
                result = engine.calculate_wall(adjusted)
                checks = _resistance_checks(result)
                status = ("FAIL" if any(c.status == "FAIL" for c in checks) else
                          "UNSUPPORTED" if any(c.status == "UNSUPPORTED" for c in checks) else
                          "INCOMPLETE" if any(c.status == "INCOMPLETE" for c in checks) else "PASS")
                issues = ("Supplemental inputs are stale; linked OOP results were not used.",) if stale else ()
                # Info items are ignored when they pass; every other unpassed
                # item (failed, review, incomplete or unsupported) is outstanding.
                additional = "OUTSTANDING" if issues or any(
                    c.level != "pass" and c.category != "resistance" for c in result.checks
                ) else "CHECKS CLEAR (limited scope)"
                results.append(CaseResult(case, edition, result, checks, status, additional,
                                          issues, fingerprint, supplement_status, supplement))
            except (engine.CalculationError, ValueError, TypeError, OverflowError) as error:
                results.append(CaseResult(case, edition, None, (), "INVALID", "OUTSTANDING",
                                          (str(error),), fingerprint, supplement_status, supplement))
    return BatchResult(tuple(cases), tuple(results), _governing(results, editions))


def _number(value: object, label: str, *, optional: bool = False) -> float | None:
    if value is None or value == "" or (isinstance(value, float) and math.isnan(value)):
        if optional:
            return None
        raise ValueError(f"{label} is required (enter 0 for zero).")
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a number.")
    result = float(value)
    _finite(result, label)
    return result


_FLAG_TEXT = {"true": True, "false": False}


def _flag(value: object, label: str, default: bool) -> bool:
    """Strict boolean of an editor column (G9, L-5): bool or numpy.bool_, the
    numbers 0 / 1, or the text 'true' / 'false' (any case); blank uses the
    default. Blank is None, NaN, pandas.NA (a nullable-boolean column) or empty /
    whitespace text (G9 review). Anything else raises ValueError instead of
    falling back silently."""
    if (value is None or type(value).__name__ == "NAType"
            or (isinstance(value, numbers.Real) and not isinstance(value, bool) and math.isnan(value))
            or (isinstance(value, str) and not value.strip())):
        return default
    if isinstance(value, bool) or type(value).__name__ in ("bool_", "bool"):
        return bool(value)
    if isinstance(value, numbers.Real) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in _FLAG_TEXT:
        return _FLAG_TEXT[value.strip().lower()]
    raise ValueError(f"{label} must be true or false (got {value!r}).")


def _text(value: object) -> str:
    return "" if value is None or (isinstance(value, float) and math.isnan(value)) else str(value).strip()


def factored_cases_from_rows(rows: Sequence[Mapping[str, object]], *, section: str,
                             load_basis: str) -> tuple[LoadCase, ...]:
    """Strict editor adapter: a malformed row remains in the evaluated batch."""
    cases = []
    for row in rows:
        error = ""
        enabled, earthquake = True, False
        try:
            # L-5: a malformed flag makes the row INVALID (enabled, so it is shown).
            enabled = _flag(row.get("Enabled"), "Enabled", True)
            earthquake = _flag(row.get(EQ_COLUMN), EQ_COLUMN, False)
            action = Action(*(_number(row.get(key), key) for key in ("P (kN)", "M (kN-m)", "V (kN)")),
                            stack_v=_number(row.get("Joint V (kN)"), "Joint V", optional=True))
            dead = _number(row.get(DCNT_COLUMN), "D_cnt", optional=True)
            lateral = _number(row.get(NLAT_COLUMN), "Signed lateral axial", optional=True)
            # Only a declared coupling-beam part may add compression to Pd;
            # blank is the conservative zero.
            coupling = _number(row.get(NCB_COLUMN), "Coupling-beam axial", optional=True) or 0.0
            # G11 (ND-M1): uplift of the other loads lowers Pd; blank = none.
            uplift = _number(row.get(NUP_COLUMN), "Uplift from other loads", optional=True) or 0.0
            if uplift > 0.0:
                raise ValueError("Uplift from other loads must be zero or negative (tension negative); compression "
                                 "from live, snow and other loads never enters Pd.")
        except (ValueError, TypeError, OverflowError) as exc:
            action, dead, lateral, coupling, uplift, error = (Action(math.nan, math.nan, math.nan), None, None, 0.0,
                                                              0.0, str(exc))
        cases.append(LoadCase(_text(row.get("Case ID")), _text(row.get("Name")), action,
                              enabled=enabled,
                              section=section, load_basis=load_basis, dead_load_for_pd=dead,
                              provenance={"entered_row": dict(row)}, error=error,
                              lateral_axial=lateral, coupling_axial=coupling,
                              # The row's actions include earthquake load; a case label
                              # since G9 (the seismic items follow the hazard).
                              earthquake_case=earthquake, other_uplift=uplift))
    return tuple(cases)


def combinations_from_rows(rows: Sequence[Mapping[str, object]]) -> tuple[Combination, ...]:
    combinations = []
    for row in rows:
        error = ""
        enabled = True
        try:
            enabled = _flag(row.get("Enabled"), "Enabled", True)  # L-5
            # Base types are required columns; parts are optional (blank = not used).
            factors = {key: _number(row.get(key), f"{key} factor") for key in BASE_TYPES}
            factors.update({key: _number(row.get(key), f"{key} factor", optional=True) or 0.0
                            for key in nbc.PART_TYPES})
        except (ValueError, TypeError, OverflowError) as exc:
            factors, error = {}, str(exc)
        combinations.append(Combination(_text(row.get("Combination ID")), _text(row.get("Name")),
                                        factors, enabled, error))
    return tuple(combinations)


def contributions_from_rows(rows: Sequence[Mapping[str, object]]) -> dict[str, Action]:
    contributions = {}
    for row in rows:
        key = _text(row.get("Load"))
        if key not in LOAD_TYPES or key in contributions:
            raise ValueError(f"Each load type ({', '.join(LOAD_TYPES)}) may appear once.")
        try:
            contributions[key] = Action(*(_number(row.get(column), f"{key} {column}")
                                          for column in ("P (kN)", "M (kN-m)", "V (kN)")),
                                        stack_v=_number(row.get("Joint V (kN)"), f"{key} Joint V", optional=True))
        except (ValueError, TypeError, OverflowError):
            # Only formulas that use this contribution are invalid. A malformed
            # wind row must not suppress a valid dead-only calculation.
            contributions[key] = Action(math.nan, math.nan, math.nan)
    if not set(BASE_TYPES) <= set(contributions):
        raise ValueError(f"Supply the base load types {', '.join(BASE_TYPES)}; enter 0 for absent loads.")
    return contributions


DIRECT_COLUMNS = ("Case ID", "Name", "Enabled", "P (kN)", "M (kN-m)", "V (kN)", "Joint V (kN)",
                  DCNT_COLUMN, NLAT_COLUMN, NCB_COLUMN, NUP_COLUMN, EQ_COLUMN)


def direct_rows_from_cases(cases: Sequence[LoadCase]) -> list[dict[str, object]]:
    """Copy totals, including D provenance, without applying factors twice.
    N_up is copied with the lateral axial loads, so each copied case keeps its Pd."""
    return [{"Case ID": c.case_id, "Name": c.name, "Enabled": c.enabled,
             "P (kN)": c.actions.p, "M (kN-m)": c.actions.m, "V (kN)": c.actions.v,
             "Joint V (kN)": c.actions.stack_v, DCNT_COLUMN: c.dead_load_for_pd,
             NLAT_COLUMN: c.lateral_axial, NCB_COLUMN: c.coupling_axial, NUP_COLUMN: c.other_uplift,
             EQ_COLUMN: c.earthquake_case}
            for c in cases]


def _cell(value: object) -> object:
    """One editor cell in a comparable form: blank (None or NaN) is None, numbers
    are floats rounded to 1e-9, flags are bools, other values stripped text."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, bool) or type(value).__name__ in ("bool_", "bool"):
        return bool(value)
    if isinstance(value, numbers.Real):
        number = float(value)
        return None if math.isnan(number) else round(number, 9)
    return str(value).strip()


def direct_row_signature(row: Mapping[str, object]) -> tuple:
    """The values of a direct row that define its case (G11, loads M-3): a case
    copied from generated mode keeps its generated provenance only while its row
    still has these values (every column but the name and the Enabled tick)."""
    return tuple(_cell(row.get(column)) for column in DIRECT_COLUMNS if column not in ("Name", "Enabled"))
