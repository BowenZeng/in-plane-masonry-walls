"""Comprehensive wall-level verification matrix for the live app release."""

from __future__ import annotations

from dataclasses import dataclass, replace
import math

from in_plane_engine import PD_DEAD_LOAD_FACTOR, WallInput, calculate_wall, wall_self_weight


@dataclass(frozen=True)
class Case:
    name: str
    wall: WallInput
    expect_blocked: bool = False


def complete_wall(**changes: object) -> WallInput:
    base = WallInput(
        horizontal_reinforcement_type="Bond beam bars",
        horizontal_bar_size="15M",
        horizontal_reinforcement_area=200.0,
        horizontal_reinforcement_spacing=200.0,
        horizontal_continuity_confirmed=True,
        bond_beam_anchorage="standard_hook",  # F-080: declared end anchorage of the 15M bond-beam bars
        unit_geometry_confirmed=True,
        # Declared unit geometry (190 mm unit; comparison-workbook values): bedded and S304:24 minimum.
        face_shell_thickness=36.2,
        minimum_face_shell_thickness=30.0,
        least_clear_cell_dimension=100.0,  # declared clear cell of the 190 mm unit
        base_connection_confirmed=True,
        top_connection_confirmed=True,
        oop_check_provided=True,
        oop_stability_passed=True,
        oop_utilization=0.05,
        # WP3: the matrix walls are declared not part of the SFRS,
        # loadbearing, and URM permitted where URM is checked. G9: a stated
        # low hazard (IEFaSa(0.2) = 0.20, SC2: no hazard-driven seismic item),
        # URM walls not combined with reinforced shear walls, no toothed
        # joints and the A371 requirements confirmed (register I-21, I-22).
        # G12 review: the 7.8.2 / 8.8.2 tension-zone sum confirmed for the
        # uncracked URM walls that link an OOP result (register I-38).
        sfrs_wall=False,
        wall_role="loadbearing_shear_wall",
        urm_seismic_permitted=True,
        ie_fa_sa02=0.20,
        seismic_category="SC2",
        urm_not_combined_confirmed=True,
        no_toothed_joints_confirmed=True,
        a371_confirmed=True,
        urm_tension_zone_confirmed=True,
    )
    return replace(base, **changes)


def with_case_pd(wall: WallInput) -> WallInput:
    """The case Pd of the matrix: 0.9 (D 150 kN + self-weight above the section)
    with no lateral axial load, unless the case supplies its own (WP2: the
    engine has no Pd fallback).

    G10 (UI M-4): a case whose Pf is below 0.9 D is a 0.9 D + lateral case whose
    signed lateral axial load N_lat = Pf - 0.9 D brings P down to Pf, so its
    Pd = 0.9 D + N_lat = Pf. Without it Pd > Pf (for example 0.9 (150 + 102.98)
    = 227.68 kN against the default Pf = 200 kN), which is inconsistent and now
    makes ip.case_pd_above_pf INCOMPLETE."""
    if wall.dead_load_compression is not None:
        return wall
    dead = PD_DEAD_LOAD_FACTOR * (150.0 + wall_self_weight(wall))
    if wall.factored_axial >= dead:
        return replace(wall, dead_load_compression=dead,
                       pd_basis="matrix case composition: 0.9 (150 kN + self-weight); no lateral axial load")
    return replace(wall, dead_load_compression=wall.factored_axial,
                   pd_basis=f"matrix case composition: 0.9 (150 kN + self-weight) = {dead:.3f} kN with N_lat = "
                            f"{wall.factored_axial - dead:.3f} kN, so Pd = Pf")


def blocked_count(result: object) -> int:
    # G9 (ER-13, UI M-3): the A371 review is cleared by the designer's
    # confirmation (register I-21), so it is counted like any other item.
    return sum(check.level == "blocked" for check in result.checks)


def main() -> None:
    # Direct wall actions represent the governing section from the named
    # structural idealization; building-level distribution remains upstream.
    cases = (
        Case("cantilever-top-point-load", complete_wall(factored_shear=200.0, factored_moment=1000.0)),
        Case("fixed-fixed-pier-end", complete_wall(factored_shear=200.0, factored_moment=500.0)),
        Case("squat-cantilever", complete_wall(height=3000.0, factored_shear=200.0, factored_moment=600.0)),
        Case("tall-cantilever", complete_wall(height=7500.0, factored_shear=100.0, factored_moment=750.0)),
        Case("low-compression", complete_wall(factored_axial=0.0, factored_moment=500.0)),
        Case("high-compression", complete_wall(factored_axial=1500.0, factored_moment=500.0)),
        # The uplift case's lateral axial load exceeds 0.9 D_cnt by 100 kN: Pd_case = -100 kN.
        Case("reinforced-uplift", complete_wall(factored_axial=-100.0, factored_moment=200.0, factored_shear=100.0, shear_method="General",
                                                dead_load_compression=-100.0)),
        # F-071: the default is now Discrete; this case keeps the "lower of" envelope. F-042: the
        # 15M bond beams at 200 mm are 25 declared 200 mm courses above the base section.
        Case("partial-grout-lower", complete_wall(wall_type="Partially grouted reinforced masonry",
                                                  partial_grout_method="Use lower of discrete and smeared",
                                                  bond_beam_levels_above_section=25, bond_beam_course_height=200.0)),
        Case("unreinforced-hollow", complete_wall(wall_type="Unreinforced masonry", unreinforced_condition="Hollow ungrouted", bar_count=0, factored_shear=25.0, factored_moment=100.0, horizontal_reinforcement_type="None", horizontal_reinforcement_area=0.0)),
        Case("unreinforced-fully-grouted", complete_wall(wall_type="Unreinforced masonry", unreinforced_condition="Fully grouted hollow", bar_count=0, factored_shear=25.0, factored_moment=100.0, horizontal_reinforcement_type="None", horizontal_reinforcement_area=0.0)),
        Case("unreinforced-solid", complete_wall(wall_type="Unreinforced masonry", unreinforced_condition="Full solid units (100 % net)", bar_count=0, factored_shear=25.0, factored_moment=100.0, horizontal_reinforcement_type="None", horizontal_reinforcement_area=0.0)),
        # A3: semi-solid units, 80 % net area (S304-14 2.2; S304:24 3.1), gamma_g = min(Ae/Ag, 0.5).
        Case("unreinforced-semi-solid", complete_wall(wall_type="Unreinforced masonry", unreinforced_condition="Semi-solid units (full mortar bedding)", unit_solid_fraction=0.8, bar_count=0, factored_shear=25.0, factored_moment=100.0, horizontal_reinforcement_type="None", horizontal_reinforcement_area=0.0)),
        Case("smooth-base-sliding", complete_wall(sliding_friction=0.7, factored_shear=100.0)),
        # G8 (A6, ER-11, ND-M4): 0.5 Ae is above the computed Auc at Pf 200 (0.16 Ae S304-14, 0.14 Ae S304:24), so it
        # is used only when confirmed; confirming it keeps this case and its numbers as before.
        Case("between-course-sliding", complete_wall(sliding_plane="Between masonry courses", uncracked_area_fraction=0.5, uncracked_area_confirmed=True, factored_shear=100.0)),
        Case("stack-pattern", complete_wall(bond_pattern="Stack pattern", factored_shear=20.0, stack_joint_area=1000.0, stack_vertical_shear=100.0)),
        Case("joint-reinforcement", complete_wall(horizontal_reinforcement_type="Joint reinforcement", horizontal_reinforcement_area=21.0, horizontal_reinforcement_spacing=200.0, factored_shear=150.0, provided_wire_lap=400.0)),
        Case("bad-development", complete_wall(available_vertical_development=100.0), True),
        Case("bad-vertical-spacing", complete_wall(length=10_000.0, height=10_000.0, bar_count=2), True),
        # F-080: bond-beam anchorage is the declared bond_beam_anchorage; F-066: Vf = 300 kN needs the
        # steel in both editions (S304-14 Vr without it 267.3 kN), so the missing anchorage blocks.
        Case("unanchored-horizontal-steel", complete_wall(bond_beam_anchorage=None, factored_shear=300.0), True),
        Case("missing-oop-interface", complete_wall(oop_check_provided=False), True),
        Case("missing-base-connection", complete_wall(base_connection_confirmed=False), True),
        # G9 (A1, ER-1): IEFaSa(0.2) = 0.40 / SC3 on the non-SFRS wall: rho_v = 5 x 200 / (190 x 5000)
        # = 0.105 %, rho_h = 200 / (190 x 200) = 0.526 %, s_v = 1200 <= 1200 mm, s_h = 200 <= 1200 mm
        # (16.4.5.1, 16.4.5.3-4 / 17.4.5.1, 17.4.5.3-4), panel top and bottom confirmed (S304-14).
        Case("seismic-high-hazard", complete_wall(ie_fa_sa02=0.40, seismic_category="SC3",
                                                  seismic_panel_reinforcement_confirmed=True)),
        # Without horizontal steel the 0.067 % horizontal and 0.2 % total minimums fail.
        Case("seismic-minimum-missing", complete_wall(ie_fa_sa02=0.40, seismic_category="SC3", factored_shear=50.0,
                                                      horizontal_reinforcement_type="None",
                                                      horizontal_reinforcement_area=0.0), True),
        Case("missing-seismic-hazard", complete_wall(ie_fa_sa02=None, seismic_category=None), True),
        Case("missing-a371-confirmation", complete_wall(a371_confirmed=False), True),
    )

    rows: list[tuple[str, str, float, float, float, int, int]] = []
    for case in cases:
        for edition in ("S304-14", "S304:24"):
            result = calculate_wall(with_case_pd(replace(case.wall, edition=edition)))
            blocked = blocked_count(result)
            a371 = [check for check in result.checks if check.check_id == "ip.a371_clearance_and_placement"]
            assert all(check.kind == "review" and check.level == ("pass" if case.wall.a371_confirmed else "blocked")
                       for check in a371)
            if case.expect_blocked:
                assert blocked > 0, f"{case.name} {edition} should be blocked"
            else:
                assert blocked == 0, f"{case.name} {edition} unexpectedly blocked"
            assert result.moment_resistance is not None
            assert all(
                math.isfinite(value)
                for value in (
                    result.moment_resistance,
                    result.shear.resistance,
                    result.sliding.resistance,
                )
            )
            rows.append(
                (
                    case.name,
                    edition,
                    result.moment_resistance,
                    result.shear.resistance,
                    result.sliding.resistance,
                    blocked,
                    len(a371),
                )
            )

    # Independent structural-analysis demand relationships used in the matrix.
    assert 200.0 * 5000.0 / 1000.0 == 1000.0  # cantilever top point load
    assert 200.0 * 5000.0 / 2000.0 == 500.0  # fixed-fixed pier end moment

    # Reference and cross-edition numerical anchors.
    example = WallInput(
        least_clear_cell_dimension=100.0,
        factored_axial=200.0,
        factored_moment=1000.0,
        factored_shear=200.0,
        dead_load_compression=227.7,
        horizontal_reinforcement_type="None",
        horizontal_reinforcement_area=0.0,
        shear_method="Simplified",
    )
    result14 = calculate_wall(example)
    result24 = calculate_wall(replace(example, edition="S304:24"))
    assert abs(result14.moment_resistance - 1186.6) < 1.0
    # Ex 7.4 shear: its only loads are dead load and Vf, so the case of Pd = 0.9 (150 + 103) = 227.7 kN has
    # Pf = 227.7 kN. G11 (L-2, ND-2): the checks use min(Pd, Pf); at the Ex 7.1 Pf = 200 kN the check sees
    # Pd = 200 kN: Vr = 233.964 - 0.6 x 0.25 x 27.7 = 229.809 kN.
    shear14 = calculate_wall(replace(example, factored_axial=227.7))
    assert abs(shear14.shear.resistance - 233.9641889778846) < 1.0e-6
    assert abs(result14.shear.resistance - 229.8091889778846) < 1.0e-6
    assert abs(result24.shear.simplified_resistance - 47.67272727272727) < 1.0e-6

    # Pd supplied: 0.9 (150 + 103.0) kN for the reference example (Example 7.4 basis).
    normal = calculate_wall(replace(example, factored_axial=0.0, height=5000.0))
    near_squat = calculate_wall(replace(example, factored_axial=0.0, height=4500.0))
    assert near_squat.moment_resistance <= normal.moment_resistance + 1.0e-9

    print(f"VERIFICATION_MATRIX=PASS cases={len(rows)}")
    print("A371 clearance/placement is not computed (standard not supplied); the matrix walls confirm it (G9, "
          "register I-21), and blocked counts every non-passing item.")
    print("case,edition,Mr_kNm,Vr_kN,Vslide_kN,blocked,A371_reviews")
    for row in rows:
        print(f"{row[0]},{row[1]},{row[2]:.3f},{row[3]:.3f},{row[4]:.3f},{row[5]},{row[6]}")


if __name__ == "__main__":
    main()
