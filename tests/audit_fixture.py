"""Shared fixture for the test files ported from the 2026-12-03 audit branch.

The audit tests were written for an engine with input defaults that PR #1 removed
(least clear cell 100 mm, face shells 36.2 mm, coarse grout, a 1200 mm lap, a Pd
fallback). PR #1 asks for those as declarations. This
fixture declares them the way the audit's hand values assume, so the expected
numbers in the ported tests stay as worked from the clauses:

- least clear cell: min(100, t - 2 tf), the unit's cell (WP4);
- face shells: the mortar-bedded reference value for the thickness
  (UNIT_FACE_SHELL_REFERENCE, 36.2 mm for 190 mm units), declared for both the
  S304-14 Ae (mortar-bedded face shell) and the S304:24 Ae (Clause 3.1 minimum
  face shell): a unit with uniform face shells. The audit hand values (for
  example Ae = 479 600 mm2 for the partially grouted anchor) use 36.2 mm in
  both editions;
- grout type 'Coarse' (ga = 1.4) and a provided lap of 1200 mm;
- Pd: when a test gives none, the case Pd 0.9 (D + self-weight) with its basis,
  the audit engine's dead-load rule (D = unfactored_dead_load_above, 150 kN,
  declared here since G11 removed the engine default, loads M-2). The engine
  checks use min(Pd, Pf) since G11 (L-2, ND-2), so with the default Pf 200 kN
  and Pd 227.68 kN the checks see Pd = 200 kN;
- not part of the SFRS (sfrs_wall False) as a loadbearing shear wall, so the
  Clause 16 / 17 gate does not mask the checks the tests read;
- G9: a stated low hazard, IEFaSa(0.2) = 0.20 (S304-14) and Seismic Category
  SC2 (S304:24), below the 0.35 / SC3 thresholds of 4.5.1, 16.4.5.1 / 5.5.1,
  17.4.5.1: the audit engine had no hazard input, so its tests assume no
  hazard-driven seismic item. tests/test_scope_gates.py states its own hazard.

Bond-beam end anchorage is not added here: a test that needs it declares
bond_beam_anchorage (and bars_per_bond_beam / their clear spacing) itself. The
audit's single anchorage tick, which this fixture used to turn into
'mechanical', is gone (WallInput.horizontal_anchorage_confirmed removed in the
G5 review).

Any of these can be overridden by passing the field explicitly.
"""

from dataclasses import replace
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import batch_reporting  # noqa: E402
from in_plane_engine import BAR_AREAS, UNIT_FACE_SHELL_REFERENCE, calculate_wall, wall_self_weight  # noqa: E402,F401
from in_plane_engine import WallInput as _EngineWallInput  # noqa: E402

AUDIT_PD_BASIS = "audit fixture: case Pd = 0.9 (D + self-weight), no lateral axial load"


def WallInput(**values):  # noqa: N802 - fixture with the engine's signature
    t = float(values.get("thickness", 190.0))
    reference = UNIT_FACE_SHELL_REFERENCE["mortar_bedded"].get(t)
    if "face_shell_thickness" not in values and reference is not None:
        values["face_shell_thickness"] = reference
    tf = values.get("face_shell_thickness") or reference
    if "minimum_face_shell_thickness" not in values and tf is not None:
        values["minimum_face_shell_thickness"] = tf
    if "least_clear_cell_dimension" not in values and tf is not None:
        values["least_clear_cell_dimension"] = min(100.0, t - 2.0 * tf)
    values.setdefault("grout_type", "Coarse")
    values.setdefault("provided_lap_length", 1200.0)
    values.setdefault("sfrs_wall", False)
    values.setdefault("wall_role", "loadbearing_shear_wall")
    values.setdefault("ie_fa_sa02", 0.20)
    values.setdefault("seismic_category", "SC2")
    values.setdefault("unfactored_dead_load_above", 150.0)
    wall = _EngineWallInput(**values)
    if "dead_load_compression" not in values:
        dead = wall.unfactored_dead_load_above + (wall_self_weight(wall) if wall.include_wall_self_weight_in_pd else 0.0)
        wall = replace(wall, dead_load_compression=0.9 * dead, pd_basis=values.get("pd_basis") or AUDIT_PD_BASIS)
    elif wall.dead_load_compression is not None and not wall.pd_basis:
        wall = replace(wall, pd_basis="audit test: case Pd given by the test")
    return wall


def check(result, title):
    return next(c for c in result.checks if c.title == title)


def check_by_id(result, check_id):
    return next(c for c in result.checks if c.check_id == check_id)


def level(result, title):
    return check(result, title).level


def status(result, check_id):
    """Batch/UI status (PASS, BLOCKED, INCOMPLETE, UNSUPPORTED, INFO) of one check."""
    return batch_reporting.check_status(check_by_id(result, check_id))


def detail(result, title):
    return check(result, title).detail


def trace(result, variable):
    return next(t for t in result.trace if t.variable == variable)
