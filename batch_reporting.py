"""Tabular batch reports shared by the UI and CSV exports."""
from __future__ import annotations

import csv
from dataclasses import asdict
from io import StringIO
import json
import math
from typing import Mapping, Sequence

if __package__:
    from . import in_plane_engine as engine
    from .load_combinations import BatchResult, CaseResult, pd_source
else:
    import in_plane_engine as engine
    from load_combinations import BatchResult, CaseResult, pd_source


def _json(value: object) -> str:
    def clean(item):
        if isinstance(item, float) and not math.isfinite(item):
            return str(item)
        if isinstance(item, dict):
            return {key: clean(val) for key, val in item.items()}
        if isinstance(item, (list, tuple)):
            return [clean(val) for val in item]
        return item
    return json.dumps(clean(value), sort_keys=True, default=str, allow_nan=False)


def check_status(check) -> str:
    """Batch/UI status of one engine check; the single mapping for exports and the UI.

    A blocked numeric check is UNSUPPORTED (capability missing) or INCOMPLETE
    (declaration missing) when the engine says so, otherwise BLOCKED (not met);
    a resistance check that is not met is FAIL, as in the case row (G10, UI M-7).
    Review items are BLOCKED until confirmed; info items never pass or fail.
    """
    if check.kind == "info":
        return "INFO"
    if check.level == "pass":
        return "PASS"
    if check.kind != "review" and check.unresolved == "incomplete":
        return "INCOMPLETE"
    if check.kind != "review" and check.unresolved == "unsupported":
        return "UNSUPPORTED"
    if check.kind == "numeric" and check.category == "resistance":
        return "FAIL"
    return "BLOCKED"


# G12 (BXV-1; register I-38): the out-of-plane items of S304-14 7.8 / 10.8 and S304:24 8.8 / 11.8;
# G12 review: with the unreinforced tension-zone review of 7.8.2 / 8.8.2.
OOP_INTERACTION_CHECK_IDS = ("ip.concurrent_minor_axis_oop_check_supplied", "ip.weak_axis_slenderness_and_stability",
                             "ip.conservative_major_minor_interaction_screen", "ip.urm_tension_zone_stress")


def interaction_status(result) -> str:
    """One status for the 10.8 / 11.8 items of a case (G12, BXV-1; 7.8 / 8.8 for unreinforced
    walls): BLOCKED when a linked stability check fails, the linear screen does not show the
    interaction or the unreinforced tension-zone review is open, INCOMPLETE without a linked
    OOP result, PASS when every item passes."""
    statuses = [check_status(c) for c in result.checks if c.check_id in OOP_INTERACTION_CHECK_IDS]
    for word in ("BLOCKED", "INCOMPLETE"):
        if word in statuses:
            return word
    return "PASS" if statuses else "Not evaluated"


def load_set(case) -> str:
    """The load-combination set of a case (G11, L-4): the generated set, the set a
    copied row came from while it is unedited, or the project's own factored case."""
    if case.provenance.get("load_set"):
        return str(case.provenance["load_set"])
    origin = case.provenance.get("copied_from")
    if isinstance(origin, Mapping) and isinstance(origin.get("provenance"), Mapping) \
            and origin["provenance"].get("load_set"):
        return f"{origin['provenance']['load_set']} (copied to direct mode)"
    return "Direct factored case (project load basis)"


def context(member: CaseResult) -> dict[str, object]:
    case = member.case
    return {
        "Case ID": case.case_id, "Case": case.name, "Edition": member.edition,
        "Section": case.section, "Load basis": case.load_basis, "Load set": load_set(case),
        "Source": case.source,
        "Factors": _json(case.factors), "Direction": case.direction,
        "P (kN)": case.actions.p if not case.error else None,
        "Signed M (kN-m)": case.actions.m if not case.error else None,
        "Signed V (kN)": case.actions.v if not case.error else None,
        "Self-weight treatment": case.self_weight_treatment,
        "D_cnt (kN)": case.dead_load_for_pd,
        "N_lat (kN)": case.lateral_axial,
        "Coupling axial (kN)": case.coupling_axial,
        "N_up (kN)": case.other_uplift,
        "Case Pd (kN)": case.pd_case,
        "Input fingerprint": member.fingerprint, "Supplement review": member.supplement_status,
        "Supplement inputs": _json(asdict(member.supplied_inputs)),
        "Provenance": _json(case.provenance),
    }


def result_rows(batch: BatchResult) -> list[dict[str, object]]:
    rows = []
    for member in batch.results:
        result = member.result
        row = {**context(member), "IP resistance": member.resistance_status,
               "Additional checks": member.additional_status,
               "Issues": "; ".join(member.issues),
               "Pd (kN)": result.pd if result else None,
               # G11 (L-2, ND-2): Pd in the checks = min(Pd, Pf); loads M-2: where the Pd came from.
               "Pd used (kN)": result.pd_used if result else None,
               "Pd source": (pd_source(result.wall, member.case,
                                       None if member.supplement_status == "STALE" else member.supplied_inputs)
                             if result else None),
               "Calculated self-weight (kN)": result.self_weight if result else None,
               "Pr,max (kN)": result.axial_cap if result else None,
               "Tr,max (kN)": result.tension_cap if result else None,
               "Mr(Pf) (kN-m)": result.moment_resistance if result else None,
               "Vr diagonal (kN)": result.shear.resistance if result else None,
               # G10 (C3, UI-4): computed values that no table or export showed.
               # Vr,max: S304-14 7.10.2.1 / 10.10.2.1 (with the squat increase of
               # 7.10.2.2 / 10.10.2.2); S304:24 8.10.2.1 / 8.10.2.2, 11.10.2.1.
               "Vr,max (kN)": result.shear.maximum_resistance if result else None,
               "Diagonal Vr governed by": engine.shear_governing_term(result.shear) if result else None,
               # vm: 7.10.2.3 / 10.10.2.3 / 8.10.2.3; none on the S304:24 11.10.2 routes.
               "vm (MPa)": result.shear.masonry_shear_strength if result else None,
               "S304:24 simplified Vr (kN)": result.shear.simplified_resistance if result else None,
               "S304:24 general Vr (kN)": result.shear.general_resistance if result else None,
               "Av,min (mm2)": result.shear.minimum_horizontal_area_2024 if result else None,
               # Av at each level for the entered s such that Vm + Vs = Vf.
               "Required horizontal Av (mm2)": result.shear.required_horizontal_area if result else None,
               "Vr without horizontal steel (kN)": result.shear.resistance_without_horizontal_steel if result else None,
               "Vr sliding (kN)": result.sliding.resistance if result else None,
               # G10 review: the trace rows carry the same names (unit in its own column).
               "As required across sliding plane (mm2)": result.sliding.required_dowel_area if result else None,
               "As,dev across sliding plane (mm2)": result.sliding.developed_vertical_area if result else None,
               "Computed Auc (mm2)": result.sliding.computed_uncracked_area if result else None,
               "Vr stack joint (kN)": result.shear.stack_vertical_resistance if result else None,
               "Flexural method at Pf": result.curve_method if result else None,
               "Combined IP/OOP interaction screen": result.stability.combined_utilization if result else None,
               # G12 (BXV-1): the 10.8 / 11.8 items in one column (INCOMPLETE without a linked OOP result);
               # G12 review: 7.8 / 8.8 for an unreinforced wall, so the header names both.
               "OOP interaction (7.8 / 10.8; 8.8 / 11.8) status": interaction_status(result) if result else None}
        for name in ("Axial compression", "Axial tension", "P-M", "Diagonal shear", "Sliding", "Stack-joint shear"):
            check = next((c for c in member.resistance_checks if c.check == name), None)
            row[f"{name} utilization"] = check.utilization if check else None
            row[f"{name} status"] = check.status if check else "Not evaluated"
        rows.append(row)
    return rows


def blocked_code_limits(batch: BatchResult) -> list[dict[str, object]]:
    """Numeric code limits outside the resistance checks that are not met or not evaluated (F-126).

    One row per edition, check and status, with the IDs of the cases where the
    check is blocked. Review, diagnostic and information items are excluded:
    they are listed in the checks table, not as code limits.
    """
    found: dict[tuple[str, str, str, str], list[str]] = {}
    for member in batch.results:
        if member.result is None:
            continue
        for check in member.result.checks:
            if check.kind != "numeric" or check.category == "resistance" or check.level == "pass":
                continue
            key = (member.edition, check.title, check.clause, check_status(check))
            ids = found.setdefault(key, [])
            if member.case.case_id not in ids:
                ids.append(member.case.case_id)
    return [{"Edition": edition, "Check": title, "Clause": clause, "Status": status, "Case IDs": tuple(ids)}
            for (edition, title, clause, status), ids in found.items()]


def outstanding_items(batch: BatchResult) -> list[dict[str, object]]:
    """Open review items and failed diagnostics outside the resistance checks (G9, UI-7).

    Same row shape as blocked_code_limits: one row per edition, check and
    status, with the IDs of the cases where the item is open. A review item is
    open until confirmed; a diagnostic is open when it fails. Since G12 (BXV-1)
    the engine emits no diagnostic item: the out-of-plane items (OOP result
    linked, stability, linear screen) are numeric and listed by
    blocked_code_limits.
    """
    found: dict[tuple[str, str, str, str], list[str]] = {}
    for member in batch.results:
        if member.result is None:
            continue
        for check in member.result.checks:
            if check.kind not in ("review", "diagnostic") or check.category == "resistance" or check.level == "pass":
                continue
            key = (member.edition, check.title, check.clause, check_status(check))
            ids = found.setdefault(key, [])
            if member.case.case_id not in ids:
                ids.append(member.case.case_id)
    return [{"Edition": edition, "Check": title, "Clause": clause, "Status": status, "Case IDs": tuple(ids)}
            for (edition, title, clause, status), ids in found.items()]


def governing_rows(batch: BatchResult) -> list[dict[str, object]]:
    return [{"Edition": row.edition, "Check": row.check,
             "Governing case IDs": ", ".join(row.case_ids), "Utilization": row.utilization,
             "Unranked / incomplete case IDs": ", ".join(row.unranked_case_ids)}
            for row in batch.governing]


def check_rows(batch: BatchResult) -> list[dict[str, object]]:
    rows = []
    for member in batch.results:
        header = context(member)
        for check in member.resistance_checks:
            rows.append({**header, "Category": "Batch resistance", "Check": check.check,
                         "Status": check.status, "Demand": check.demand, "Resistance": check.resistance,
                         "Utilization": check.utilization})
        if member.result is not None:
            rows.extend({**header, "Category": check.category, "Check": check.title,
                         "Status": check_status(check), "Result": check.detail, "Clause": check.clause}
                        for check in member.result.checks)
        rows.extend({**header, "Category": "Input / review", "Check": "Case evaluation",
                     "Status": member.resistance_status, "Result": issue} for issue in member.issues)
    return rows


def trace_rows(batch: BatchResult) -> list[dict[str, object]]:
    rows = []
    for member in batch.results:
        header = context(member)
        if member.result is None:
            rows.append({**header, "Variable": "Evaluation", "Value": "; ".join(member.issues),
                         "Basis": member.resistance_status})
            continue
        result = member.result
        rows.append({**header, "Variable": "WallInput", "Value": _json(asdict(result.wall)),
                     "Unit": "mm, kN, kN-m, MPa; see input field names",
                     "Basis": "Exact engine input for this case and edition", "Clause": "Input"})
        rows.extend({**header, "Variable": item.variable, "Value": item.value,
                     "Unit": item.unit, "Basis": item.equation, "Clause": item.clause}
                    for item in result.trace)
    return rows


# F27: a curve has about 1,000 points. The full case context on each of them made the file 234 MB for 43 cases,
# built on every page run. These columns find the case in the all-case results.
CURVE_KEYS = ("Case ID", "Edition", "Input fingerprint")


def curve_rows(batch: BatchResult) -> list[dict[str, object]]:
    rows = []
    for member in batch.results:
        result = member.result
        if result is None:
            continue
        case = context(member)
        header = {key: case[key] for key in CURVE_KEYS}
        for label, curve in ((result.curve_method, result.curve),
                             (result.alternate_curve_method, result.alternate_curve)):
            if curve is None:
                continue
            rows.extend({**header, "Curve": label, "Order": order, "Branch": point.branch,
                         "Moment resistance (kN-m)": point.m, "Axial resistance (kN)": point.p}
                        for order, point in enumerate(curve))
    return rows


def csv_bytes(rows: Sequence[Mapping[str, object]]) -> bytes:
    if not rows:
        return b""
    columns = list(dict.fromkeys(key for row in rows for key in row))
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def exports(batch: BatchResult) -> dict[str, bytes]:
    return {"cases": csv_bytes(result_rows(batch)), "governing": csv_bytes(governing_rows(batch)),
            "checks": csv_bytes(check_rows(batch)), "trace": csv_bytes(trace_rows(batch)),
            "pm_points": csv_bytes(curve_rows(batch))}
