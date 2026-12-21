"""Reinforced in-plane shear: audit group 3 (B1, B4, Pd, dv) ported onto PR #1 in port group G5, plus ERV-1.

Every expected value is worked by hand from the clause text (page numbers are PDF pages of the supplied
S304-14 file and of the current CSA S304:24 print: April 2024, incl. June 2025 errata, 182 PDF pages), not
by calling engine helpers. Constants: phi_m = 0.60, phi_s = 0.85, fy = 400 MPa, Es = 200 000 MPa. Table 4,
15 MPa units, Type S, grouted: f'm = 7.5 MPa (S304-14, p131), 9.0 MPa (S304:24, p149); ungrouted 12.0 MPa
(S304:24).

Ported from audit commit 25d2474:tests/test_reinforced_shear.py. WallInput comes from tests/audit_fixture.py
(declared cell, face shells, grout, case Pd, not SFRS). The audit rules are mapped onto PR #1's check contract:
- an audit "warning" for a rule that does not apply because the steel is not needed for shear is a PR #1
  INFO item (kind 'info'); an undeclared bond-beam anchorage is INCOMPLETE, not blocked;
- B4: PR #1 keeps its own doubling rule, Mf <= |Pf| e_t with e_t = sum x (x - lw/2) / sum x (register I-7);
  the audit's gross-section face-stress test is not ported, only its reporting (ShearResult.epsilon_x_doubled
  and the "eps_x doubled" trace row);
- Pd: PR #1 forms the signed case Pd (load_combinations.case_pd) and Vm uses 0.25 max(0, Pd); the audit's
  Pf-based "Pd = 0 under net uplift" fields do not exist here;
- dv (ER-5, ND-5): the S304-14 0.8 lw floor needs flexural reinforcement distributed along the length
  (10.10.2.1, p80); otherwise dv = max(0.9 d, 0.72 lw) of 2.3 (p30). PR #1 keeps its declaration
  (flexural_reinforcement_distributed, register I-8); the trace clause stays the diagonal-shear clause;
- anchorage (ERV-1, G5 review): replaces the audit's ShearSteelAnchorageMeans; 12.4.11.2 / 13.4.11.2 anchor
  10M / 15M hooks; S304-14 accepts larger hooks with ldh (register I-17); S304:24 does not (11.10.2.1). Rules
  for Vs only: the head-joint force Ch of a stack-pattern wall needs no end anchorage (final review, F2 / F4;
  StackPatternHeadJointSteel), and the seismic minimum counts hooked 20M / 25M bars with ldh in both editions
  (F5; tests/test_scope_gates.py).
The seismic B1 test (16.4.5 minimum with steel not required for shear) was ported in group G9, which adds
the seismic minimum horizontal steel to PR #1 (HorizontalSteelRequiredForShear).
"""

from dataclasses import fields, replace
import math
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from audit_fixture import WallInput, calculate_wall, check_by_id, status, trace  # noqa: E402
from in_plane_engine import WallInput as EngineWallInput  # noqa: E402
from load_combinations import case_pd  # noqa: E402

SPACING = "ip.horizontal_shear_reinforcement_spacing"
ANCHORAGE = "ip.horizontal_shear_reinforcement_anchorage"
CONTINUITY = "ip.horizontal_reinforcement_continuity"
DEVELOPMENT = "ip.bond_beam_bar_development"
RULES = (SPACING, ANCHORAGE, CONTINUITY)


def has_check(result, check_id):
    return any(c.check_id == check_id for c in result.checks)


class HorizontalSteelRequiredForShear(unittest.TestCase):
    """B1: 10.15.1.4 (S304-14 p84) and 11.15.1.4 (S304:24 p101) apply "where horizontal reinforcement is
    required to resist in-plane shear forces". Bar fit 12.1.3 / 13.1.3, wire size 12.1.4 / 13.1.4 and the
    2 % limit 10.15.2 / 11.15.2 apply whether or not the steel is required. PR #1 already follows this
    (F-066, register I-17); G5 ports the audit tests and names the reason in the detail ("Required for
    in-plane shear: ...", or "stack pattern").

    Audit wall: lw = hw = 4000, t = 190, fully grouted, 15 MPa units, Type S, 4-15M at 100 mm from the ends,
    Pf = 250 kN, Pd = 227.7 kN, Mf = 400 kN-m, Vf = 100 kN, 15M bond beams (Av = 200 mm2) at 2400 mm.
    G11 (L-2, ND-2): the audit's Pf = 200 kN was below its own Pd = 227.7 kN, which the checks now read as
    min(Pd, Pf) = 200 kN; Pf = 250 kN >= Pd keeps the audit's Pd in Vm (S304-14 Vm has no Pf term).
    """

    def setUp(self):
        self.wall = WallInput(
            length=4000.0,
            height=4000.0,
            bar_count=4,
            factored_axial=250.0,
            factored_moment=400.0,
            factored_shear=100.0,
            dead_load_compression=227.7,
            horizontal_reinforcement_type="Bond beam bars",
            horizontal_bar_size="15M",
            horizontal_reinforcement_area=200.0,
            horizontal_reinforcement_spacing=2400.0,
            horizontal_continuity_confirmed=False,
        )
        # S304-14 10.10.2.1 (p80), 10.10.2.3 (p81): f'm = 7.5 MPa; dv = 0.8 lw = 3200 mm (4 bars read as
        # distributed, register I-8); Mf/(Vf dv) = 400e6 / (100e3 x 3200) = 1.25 -> 1.0;
        # vm = 0.16 (2 - 1) sqrt(7.5) = 0.438178 MPa;
        # Vm = 0.6 (0.438178 x 190 x 3200 + 0.25 x 227 700) = 0.6 (266 412.2 + 56 925) = 194.002 kN;
        # Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 3200 = 399.618 kN.
        vm = 0.16 * (2.0 - 1.0) * math.sqrt(7.5)
        self.vm_14 = 0.6 * (vm * 190.0 * 3200.0 + 0.25 * 227_700.0) / 1000.0
        self.vrmax_14 = 0.4 * 0.6 * math.sqrt(7.5) * 190.0 * 3200.0 / 1000.0

    def test_hand_value_of_vr_without_horizontal_steel(self):
        self.assertAlmostEqual(self.vm_14, 194.002, places=3)
        self.assertAlmostEqual(self.vrmax_14, 399.618, places=3)
        result = calculate_wall(self.wall)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertAlmostEqual(result.shear.resistance_without_horizontal_steel, self.vm_14, places=6)
        row = trace(result, "Vr (no horizontal steel)")
        self.assertEqual(row.clause, "10.15.1.4")
        self.assertIn("not required", row.equation)

    def test_rules_of_unneeded_steel_are_information_and_steel_is_not_credited(self):
        # Vf = 100 kN <= 194.0 kN: bond beams at 2400 mm (> min(2400, 0.5 x 4000) = 2000 mm), no anchorage
        # declared and not continuous. None of the three rules applies: INFO, and Vs = 0.
        result = calculate_wall(self.wall)
        for check_id in RULES:
            self.assertEqual(status(result, check_id), "INFO", check_id)
            self.assertIn("Not required for in-plane shear", check_by_id(result, check_id).detail)
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(result.shear.resistance, self.vm_14, places=6)
        self.assertEqual(status(result, "ip.diagonal_shear"), "PASS")
        # The 2 % maximum and the bar fit still apply (and pass here).
        self.assertEqual(status(result, "ip.maximum_horizontal_reinforcement"), "PASS")
        self.assertEqual(status(result, "ip.bond_beam_bar_fit_in_masonry_space"), "PASS")

    def test_same_rules_block_when_the_steel_is_required(self):
        # Vf = 200 kN, Mf = 800 kN-m: Mf/(Vf dv) = 800e6 / (200e3 x 3200) = 1.25 -> 1.0, so Vr without steel
        # is again 194.0 kN < Vf. Spacing and continuity block; the undeclared anchorage is INCOMPLETE.
        result = calculate_wall(replace(self.wall, factored_shear=200.0, factored_moment=800.0))
        self.assertTrue(result.shear.horizontal_steel_required)
        self.assertAlmostEqual(result.shear.resistance_without_horizontal_steel, self.vm_14, places=6)
        self.assertEqual(status(result, SPACING), "BLOCKED")
        self.assertEqual(status(result, ANCHORAGE), "INCOMPLETE")
        self.assertEqual(status(result, CONTINUITY), "BLOCKED")
        for check_id in RULES:
            self.assertIn("Required for in-plane shear: Vf = 200.00 kN > Vr without horizontal steel = 194.00 kN",
                          check_by_id(result, check_id).detail)

    def test_boundary_vf_equal_to_vr_without_steel_is_not_required(self):
        # Vf = 194.002 kN: Mf/(Vf dv) = 400e6 / (194 002 x 3200) = 0.644, so vm changes with Vf:
        # vm = 0.16 (2 - 0.644) sqrt(7.5) = 0.594 MPa; Vr(Av = 0) = 0.6 (0.594 x 190 x 3200 + 56 925)
        # = 250.9 kN >= Vf: not required.
        result = calculate_wall(replace(self.wall, factored_shear=self.vm_14))
        ratio = 400e6 / (self.vm_14 * 1000.0 * 3200.0)
        vm = 0.16 * (2.0 - ratio) * math.sqrt(7.5)
        vr0 = 0.6 * (vm * 190.0 * 3200.0 + 0.25 * 227_700.0) / 1000.0
        self.assertAlmostEqual(result.shear.resistance_without_horizontal_steel, vr0, places=6)
        self.assertFalse(result.shear.horizontal_steel_required)

    def test_unneeded_steel_that_meets_every_rule_is_credited(self):
        # Bond beams 15M at 1200 mm (<= 2000), mechanical anchorage declared, continuous.
        # Vs = 0.60 phi_s Av fy dv / s = 0.60 x 0.85 x 200 x 400 x 3200 / 1200 = 108 800 N = 108.8 kN
        # (10.10.2.1 p80); Vr = min(194.002 + 108.8, 399.618) = 302.802 kN. The rules are INFO (the steel
        # is not needed for shear) and the credit stands.
        result = calculate_wall(replace(self.wall, horizontal_reinforcement_spacing=1200.0,
                                        bond_beam_anchorage="mechanical", horizontal_continuity_confirmed=True))
        vs = 0.60 * 0.85 * 200.0 * 400.0 * 3200.0 / 1200.0 / 1000.0
        self.assertAlmostEqual(vs, 108.8, places=9)
        self.assertAlmostEqual(result.shear.steel_resistance, vs, places=6)
        self.assertAlmostEqual(result.shear.resistance, min(self.vm_14 + vs, self.vrmax_14), places=6)
        self.assertAlmostEqual(result.shear.resistance, 302.802, places=3)
        for check_id in RULES + (DEVELOPMENT,):
            self.assertEqual(status(result, check_id), "INFO", check_id)

    def test_unneeded_steel_at_too_wide_spacing_is_not_credited(self):
        # Anchored and continuous, but s = 2400 > 2000 mm: not qualifying shear steel (register I-17).
        result = calculate_wall(replace(self.wall, bond_beam_anchorage="mechanical",
                                        horizontal_continuity_confirmed=True))
        self.assertEqual(status(result, SPACING), "INFO")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(result.shear.resistance, self.vm_14, places=6)

    def test_unneeded_bond_beam_development_is_information(self):
        # 100 mm of straight embedment. G5 (ERV-1): with declared mechanical anchorage (12.4.11.2(b)) no
        # development length is needed in a running-bond reinforced wall, so the item is information and
        # Vs = 108.8 kN stays; without an end anchorage ld is a credit condition (411.4 mm > 100 mm): Vs = 0,
        # the item INFO (not required).
        steel = replace(self.wall, horizontal_reinforcement_spacing=1200.0, horizontal_continuity_confirmed=True,
                        available_horizontal_development=100.0)
        anchored = calculate_wall(replace(steel, bond_beam_anchorage="mechanical"))
        self.assertEqual(status(anchored, DEVELOPMENT), "INFO")
        self.assertIn("no straight or hook development length is required", check_by_id(anchored, DEVELOPMENT).detail)
        self.assertAlmostEqual(anchored.shear.steel_resistance, 108.8, places=6)
        bare = calculate_wall(steel)
        self.assertEqual(status(bare, DEVELOPMENT), "INFO")
        self.assertIn("Not required for in-plane shear", check_by_id(bare, DEVELOPMENT).detail)
        self.assertEqual(bare.shear.steel_resistance, 0.0)

    def test_wire_size_and_two_percent_still_block_when_not_required(self):
        # Joint wire 5.5 mm in a 10 mm joint: 12.1.4 limit min(10/2, 5) = 5.0 mm < 5.5 mm -> blocked.
        wire = replace(self.wall, horizontal_reinforcement_type="Joint reinforcement",
                       horizontal_reinforcement_area=21.0, horizontal_reinforcement_spacing=800.0,
                       joint_wire_diameter=5.5, mortar_joint_thickness=10.0)
        result = calculate_wall(wire)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertEqual(status(result, "ip.joint_reinforcement_wire_diameter"), "BLOCKED")
        self.assertEqual(status(result, SPACING), "INFO")
        # 2 %: Av / (t min(s, 4t)) = 1000 / (190 x 200) = 2.63 % > 2 % (10.15.2 p85).
        heavy = calculate_wall(replace(self.wall, horizontal_reinforcement_area=1000.0,
                                       horizontal_reinforcement_spacing=200.0))
        self.assertFalse(heavy.shear.horizontal_steel_required)
        self.assertEqual(status(heavy, "ip.maximum_horizontal_reinforcement"), "BLOCKED")

    def test_s304_24_needs_the_steel_on_the_same_wall(self):
        # S304:24: f'm = 9.0 MPa. Fully grouted, Av = 0 < Av,min, so 11.10.2.5 c) (p96): zs = dv = 3200 mm
        # because one 15M (200 mm2) < 0.002 x 190 x 1266.7 = 481 mm2 (11.10.2.6.2 p96-97);
        # beta = 230 / (1000 + 1.4 x 3200) = 0.041971; Vm = phi_m beta sqrt(f'm) t dv
        # = 0.6 x 0.041971 x 3 x 190 x 3200 = 45.933 kN (11.10.2.2 p95).
        # General: As = 2 bars = 400 mm2 (bars at 2633 and 3900 mm); Mf = 400 kN-m >= Vf dv = 320 kN-m;
        # eps_x = (400e6/3200 + 100e3 - 0.5 x 200e3) / (2 x 200000 x 400) = 0.00078125; ze = 1.4 x 3200
        # = 4480; beta = 0.40/(1 + 1.171875) x 1300/5480 = 0.043691; Vm = 47.815 kN. Lower: 45.933 < Vf = 100.
        beta = 230.0 / (1000.0 + 1.4 * 3200.0)
        vm_simplified = 0.6 * beta * 3.0 * 190.0 * 3200.0 / 1000.0
        eps = (400e6 / 3200.0 + 100e3 - 0.5 * 200e3) / (2.0 * 200_000.0 * 400.0)
        beta_general = 0.40 / (1.0 + 1500.0 * eps) * 1300.0 / (1000.0 + 4480.0)
        vm_general = 0.6 * beta_general * 3.0 * 190.0 * 3200.0 / 1000.0
        self.assertAlmostEqual(vm_simplified, 45.933, places=3)
        self.assertAlmostEqual(vm_general, 47.815, places=3)
        result = calculate_wall(replace(self.wall, edition="S304:24"))
        self.assertAlmostEqual(result.shear.resistance_without_horizontal_steel, min(vm_simplified, vm_general), places=6)
        self.assertTrue(result.shear.horizontal_steel_required)
        self.assertEqual(status(result, SPACING), "BLOCKED")
        self.assertEqual(status(result, ANCHORAGE), "INCOMPLETE")
        self.assertEqual(status(result, CONTINUITY), "BLOCKED")
        self.assertEqual(trace(result, "Vr (no horizontal steel)").clause, "11.15.1.4")

    def test_stack_pattern_always_needs_the_steel(self):
        # 10.10.4 (p81): continuous horizontal steel ties the head joints for in-plane shear, so 10.15.1.4
        # applies even though Vf <= Vr without it.
        result = calculate_wall(replace(self.wall, bond_pattern="Stack pattern"))
        self.assertTrue(result.shear.horizontal_steel_required)
        self.assertEqual(status(result, SPACING), "BLOCKED")
        self.assertIn("Required for in-plane shear: stack pattern", check_by_id(result, SPACING).detail)

    def test_seismic_minimum_still_counts_steel_not_required_for_shear(self):
        # G9 (audit B1 seismic test). lw = 2000: 10.15.1.4(b) bond-beam limit min(2400, 0.5 x 2000) = 1000 mm,
        # but the seismic minimum 16.4.5.4 (S304-14 p117) allows 1200 mm. 15M bond beams at 1100 mm, hooked
        # (12.4.11.2(a)) and continuous, IEFaSa(0.2) = 0.40 >= 0.35. Vf = 30 kN; S304-14 10.10.2.3: dv = 0.8 x
        # 2000 = 1600 mm (3 bars), Mf/(Vf dv) = 50e6 / (30e3 x 1600) = 1.04 -> 1.0, Vm = 0.6 (0.438178 x 190
        # x 1600 + 0.25 x 227 700) = 0.6 (133 206 + 56 925) = 114.08 kN >= 30 kN: not required for shear, so
        # the spacing rule is information and the steel beyond 1000 mm is not credited in Vs (register
        # I-17); it still counts in rho_h = 200 / (190 x 1100) = 0.0957 % >= 0.067 % (16.4.5.1).
        wall = replace(self.wall, length=2000.0, height=3000.0, bar_count=3, factored_moment=50.0,
                       factored_shear=30.0, horizontal_reinforcement_spacing=1100.0,
                       bond_beam_anchorage="standard_hook", horizontal_continuity_confirmed=True, ie_fa_sa02=0.4)
        result = calculate_wall(wall)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertEqual(status(result, SPACING), "INFO")
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertEqual(status(result, "ip.seismic_minimum_horizontal_steel"), "PASS")
        self.assertIn(f"= {100.0 * 200.0 / (190.0 * 1100.0):.3f}%",
                      check_by_id(result, "ip.seismic_minimum_horizontal_steel").detail)
        self.assertEqual(f"{100.0 * 200.0 / (190.0 * 1100.0):.3f}", "0.096")

    def test_unreinforced_walls_are_not_routed_into_the_rule(self):
        # G4 (B2): an unreinforced wall gets no 10.15 / 11.15 item; it has no Vs, so its Vr without
        # horizontal steel is its Vr.
        result = calculate_wall(WallInput(wall_type="Unreinforced masonry", bar_count=0,
                                          factored_shear=20.0, factored_moment=50.0))
        for check_id in RULES:
            self.assertFalse(has_check(result, check_id), check_id)
        self.assertFalse(result.shear.horizontal_steel_required)
        self.assertEqual(result.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(result.shear.resistance_without_horizontal_steel, result.shear.resistance, places=12)


class EpsilonXDoublingUnderTension(unittest.TestCase):
    """B4: S304:24 11.10.2.6.3 e) (p97) doubles eps_x where the axial tension is large enough to crack the
    flexural compression face. PR #1 reads that as Mf <= |Pf| e_t, e_t = sum x (x - lw/2) / sum x over the
    vertical bars (register I-7, F-065): the tension resultant then lies on the far side of the centroid of
    the bar group, so no compression zone remains. G5 keeps that rule and reports the outcome. The general
    method stays required for any net tension (11.10.2.4, p96).

    Audit wall: 3000 x 3000 x 190, fully grouted, 15 MPa units, Type S (f'm = 9.0 MPa), 8-15M at 100 mm from
    the ends (s = 400), Pf = -100 kN, Pd = 60 kN, Vf = 171 kN, no horizontal steel.
    """

    def setUp(self):
        self.wall = WallInput(
            edition="S304:24",
            length=3000.0,
            height=3000.0,
            bar_count=8,
            factored_axial=-100.0,
            factored_moment=246.2,
            factored_shear=171.0,
            dead_load_compression=60.0,
            horizontal_reinforcement_type="None",
            horizontal_reinforcement_area=0.0,
        )
        # dv = 0.8 x 3000 = 2400 (3.2 p35). zs = min(dv, 400) = 400 because 200 >= 0.002 x 190 x 400 =
        # 152 mm2; ze = 1.4 x 400 = 560 (11.10.2.6.2). As = 4 bars in the tension half (1700, 2100, 2500,
        # 2900 mm) = 800 mm2 (11.10.2.6.3 b). Mf is taken not less than Vf dv = 171e3 x 2400 = 410.4e6 N-mm
        # (a), Nf = +100e3 N (tension +):
        # eps_x = (410.4e6/2400 + 171e3 + 0.5 x 100e3) / (2 x 200000 x 800) = 392000 / 320e6 = 0.001225.
        self.eps = (410.4e6 / 2400.0 + 171e3 + 0.5 * 100e3) / (2.0 * 200_000.0 * 800.0)
        # e_t: bars x = 100, 500, ..., 2900; sum x = 12 000 mm; sum x^2 = 24 720 000 mm2;
        # sum x (x - 1500) = 24 720 000 - 1500 x 12 000 = 6 720 000; e_t = 6 720 000 / 12 000 = 560 mm;
        # |Pf| e_t = 100 kN x 0.560 m = 56.0 kN-m.
        positions = [100.0 + 400.0 * i for i in range(8)]
        self.e_t = sum(x * (x - 1500.0) for x in positions) / sum(positions)

    @staticmethod
    def vm(eps):
        # 11.10.2.6.1 (p96) and 11.10.2.2 (p95): beta = 0.40/(1 + 1500 eps) x 1300/(1000 + ze);
        # Vm = phi_m beta sqrt(f'm) t dv gamma_g.
        beta = 0.40 / (1.0 + 1500.0 * eps) * 1300.0 / (1000.0 + 560.0)
        return 0.6 * beta * math.sqrt(9.0) * 190.0 * 2400.0 / 1000.0

    def test_compression_zone_remains_so_not_doubled(self):
        # Mf = 246.2 kN-m > |Pf| e_t = 56.0 kN-m: not doubled. theta = 29 + 7000 x 0.001225 = 37.575 deg;
        # beta = 0.40 / 2.8375 x 1300 / 1560 = 0.117474; Vm = 0.6 x 0.117474 x 3 x 190 x 2400 = 96.423 kN.
        self.assertAlmostEqual(self.e_t, 560.0, places=9)
        result = calculate_wall(self.wall)
        self.assertAlmostEqual(self.eps, 0.001225, places=9)
        self.assertAlmostEqual(result.shear.epsilon_x, self.eps, places=12)
        self.assertIs(result.shear.epsilon_x_doubled, False)
        self.assertAlmostEqual(result.shear.theta_degrees, 29.0 + 7000.0 * 0.001225, places=9)
        self.assertAlmostEqual(self.vm(self.eps), 96.423, places=3)
        self.assertAlmostEqual(result.shear.resistance, self.vm(self.eps), places=6)
        self.assertIn("not doubled", trace(result, "epsilon_x").equation)
        row = trace(result, "eps_x doubled")
        self.assertEqual((row.value, row.clause), ("no", "11.10.2.6.3 e)"))
        self.assertIn("|Pf| e_t = 56.00 kN-m", row.equation)
        self.assertIn("e_t = 560.0 mm", result.shear.epsilon_x_doubling_basis)

    def test_no_compression_zone_so_doubled(self):
        # Mf = 30 kN-m <= 56.0 kN-m: doubled. eps_x before doubling is the same (Vf dv governs a), so
        # 2 x 0.001225 = 0.00245 <= 0.003; beta = 0.40 / 4.675 x 1300 / 1560 = 0.071301;
        # Vm = 0.6 x 0.071301 x 3 x 190 x 2400 = 58.524 kN.
        result = calculate_wall(replace(self.wall, factored_moment=30.0))
        self.assertIs(result.shear.epsilon_x_doubled, True)
        self.assertAlmostEqual(result.shear.epsilon_x, 2.0 * self.eps, places=12)
        self.assertAlmostEqual(self.vm(2.0 * self.eps), 58.524, places=3)
        self.assertAlmostEqual(result.shear.resistance, self.vm(2.0 * self.eps), places=6)
        self.assertEqual(trace(result, "eps_x doubled").value, "yes")

    def test_threshold_is_pf_times_e_t(self):
        # |Pf| e_t = 56.0 kN-m: 56.0 doubles (<=), 57.0 does not. Mf = 53 kN-m doubles under this rule
        # although the audit's gross-section face stress, -100e3/570e3 + 53e6/285e6 = +0.0105 MPa, would
        # not have doubled it (audit threshold 50.0 kN-m); G5 keeps the PR #1 rule (map item B4).
        for moment, doubled in ((53.0, True), (56.0, True), (57.0, False)):
            with self.subTest(moment=moment):
                self.assertIs(calculate_wall(replace(self.wall, factored_moment=moment)).shear.epsilon_x_doubled, doubled)

    def test_any_net_tension_uses_the_general_method_and_has_no_simplified_value(self):
        # 11.10.2.4 (p96): the simplified method is not used under significant axial tension; kept
        # conservative for any Pf < 0. R4: the simplified value is not reported then.
        result = calculate_wall(replace(self.wall, shear_method="Simplified"))
        self.assertAlmostEqual(result.shear.resistance, result.shear.general_resistance, places=9)
        self.assertIsNone(result.shear.simplified_resistance)
        self.assertIn("general route required by axial tension", result.shear.method)

    def test_compression_is_not_evaluated(self):
        result = calculate_wall(replace(self.wall, factored_axial=100.0))
        self.assertIsNone(result.shear.epsilon_x_doubled)
        row = trace(result, "eps_x doubled")
        self.assertEqual(row.value, "-")
        self.assertIn("no net axial tension", row.equation)
        self.assertIsNotNone(result.shear.simplified_resistance)


class PdUnderNetUplift(unittest.TestCase):
    """Pd is the "axial compressive load on the section under consideration, based on 0.9 times dead load"
    (S304-14 10.10.2.1 where-list, p80; S304:24 3.2 symbol, p38). PR #1 forms the signed case value
    Pd_case = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb (load_combinations.case_pd, register I-1); diagonal
    shear uses 0.25 max(0, Pd_case) and sliding C = max(0, Pd_case + phi_s As fy) (register I-3).

    Textbook Ex 7.4(a) wall: 5000 x 5000 x 190, 15 MPa, Type S, 5-15M, D_cnt = 253 kN (0.9 D = 227.7 kN),
    Vf = 200 kN, Mf = 600 kN-m. G11 (L-2, ND-2): the checks use min(Pd, Pf), so each case below has a Pf
    that carries its Pd (the PR #1 compression case Pf = 50 kN and partial case Pf = -20 kN were below
    their own Pd); the hand values are unchanged.
    """

    def setUp(self):
        self.wall = WallInput(factored_moment=600.0, factored_shear=200.0,
                              horizontal_reinforcement_type="None", horizontal_reinforcement_area=0.0)

    def case(self, factored_axial, lateral_axial, **changes):
        pd = case_pd(253.0, lateral_axial)
        return calculate_wall(replace(self.wall, factored_axial=factored_axial, dead_load_compression=pd.value,
                                      pd_basis=pd.basis, **changes))

    def test_s304_14_fully_grouted(self):
        # dv = 4000; Mf/(Vf dv) = 600e6 / (200e3 x 4000) = 0.75; vm = 0.16 (2 - 0.75) sqrt(7.5) = 0.547723 MPa.
        # No uplift: Pd = 0.9 x 253 = 227.7 kN; Vm = 0.6 (0.547723 x 190 x 4000 + 0.25 x 227 700) = 283.92 kN.
        # N_lat = -277.7 kN: Pd = 227.7 - 277.7 = -50 kN; Vm = 0.6 x 0.547723 x 190 x 4000 = 249.76 kN.
        vm = 0.16 * (2.0 - 0.75) * math.sqrt(7.5)
        with_pd = 0.6 * (vm * 190.0 * 4000.0 + 0.25 * 227_700.0) / 1000.0
        without_pd = 0.6 * (vm * 190.0 * 4000.0) / 1000.0
        self.assertAlmostEqual(with_pd, 283.92, places=2)
        self.assertAlmostEqual(without_pd, 249.76, places=2)
        compression = self.case(300.0, 0.0)  # Pf 300 >= Pd 227.7: min(Pd, Pf) = 227.7 kN
        uplift = self.case(-50.0, -277.7)  # 0.9D + N_lat = Pf = Pd = -50 kN
        self.assertAlmostEqual(compression.pd, 227.7, places=9)
        self.assertAlmostEqual(compression.shear.masonry_resistance, with_pd, places=6)
        self.assertAlmostEqual(uplift.pd, -50.0, places=9)
        self.assertAlmostEqual(uplift.shear.masonry_resistance, without_pd, places=6)
        # Sliding (10.10.5.1 p82): C = Pd + phi_s As fy = -50 + 0.85 x 1000 x 400 / 1000 = 290 kN;
        # Vr = phi_m mu C = 0.6 x 1.0 x 290 = 174.0 kN.
        self.assertAlmostEqual(uplift.sliding.resistance, 174.0, places=9)

    def test_partial_uplift_keeps_the_rest_of_pd(self):
        # N_lat = -227.7 kN: Pd = 0, Vm = 249.76 kN. N_lat = -177.7 kN: Pd = +50 kN with its own case
        # Pf = 0.9 x 253 - 177.7 = 50 kN (G11: PR #1 used Pf = -20 kN, below its Pd; min(50, -20) would
        # give Vm = 249.76 kN and sliding 0.6 (-20 + 340) = 192.0 kN),
        # Vm = 249.76 + 0.6 x 0.25 x 50 = 257.26 kN; sliding 0.6 (50 + 340) = 234.0 kN.
        vm = 0.16 * (2.0 - 0.75) * math.sqrt(7.5)
        base = 0.6 * (vm * 190.0 * 4000.0) / 1000.0
        zero = self.case(0.0, -227.7)
        self.assertAlmostEqual(zero.pd, 0.0, places=9)
        self.assertAlmostEqual(zero.shear.masonry_resistance, base, places=6)
        partial = self.case(50.0, -177.7)
        self.assertAlmostEqual(partial.pd, 50.0, places=9)
        self.assertAlmostEqual(partial.shear.masonry_resistance, base + 0.6 * 0.25 * 50.0, places=6)
        self.assertAlmostEqual(partial.shear.masonry_resistance, 257.26, places=2)
        self.assertAlmostEqual(partial.sliding.resistance, 234.0, places=9)

    def test_s304_24_partially_grouted_beta(self):
        # Discrete section: 5 grouted cells 200 mm wide (1000 mm x 190) at f'm 9.0 and 4000 mm of face shells
        # (2 x 36.2 = 72.4 mm) at 12.0 MPa: Ae = 190 000 + 289 600 = 479 600 mm2, f'm,eff = (190 000 x 9 +
        # 289 600 x 12) / 479 600 = 10.8115 MPa, gamma_g = min(479 600 / 950 000, 0.5) = 0.5.
        # 11.10.2.6.1 (p96): beta = 0.16 (2 - 0.75) + 0.25 max(0, Pd) / (sqrt(f'm) t dv);
        # Vm = phi_m beta sqrt(f'm) t dv gamma_g (11.10.2.2 p95). Pd = -50 kN: beta = 0.2,
        # Vm = 0.6 x 0.2 x sqrt(10.8115) x 190 x 4000 x 0.5 = 149.937 kN.
        changes = dict(edition="S304:24", wall_type="Partially grouted reinforced masonry")
        fm = (190_000.0 * 9.0 + 289_600.0 * 12.0) / 479_600.0
        base = math.sqrt(fm) * 190.0 * 4000.0
        compression = self.case(300.0, 0.0, **changes)  # Pf 300 >= Pd 227.7 (G11)
        uplift = self.case(-50.0, -277.7, **changes)
        self.assertAlmostEqual(compression.shear.beta, 0.16 * 1.25 + 0.25 * 227_700.0 / base, places=9)
        self.assertAlmostEqual(uplift.shear.beta, 0.2, places=12)
        self.assertAlmostEqual(uplift.shear.masonry_resistance, 0.6 * 0.2 * base * 0.5 / 1000.0, places=6)
        self.assertAlmostEqual(0.6 * 0.2 * base * 0.5 / 1000.0, 149.937, places=3)
        # S304:24 sliding has no phi_m (register I-4): C = -50 + 340 = 290 kN, Vr = 1.0 x 290 = 290.0 kN.
        self.assertAlmostEqual(uplift.sliding.resistance, 290.0, places=9)
        # B4 reporting: this beta route has no eps_x, so 11.10.2.6.3 e) is not evaluated.
        self.assertIsNone(uplift.shear.epsilon_x_doubled)
        self.assertIn("partially grouted beta of 11.10.2.6.1", trace(uplift, "eps_x doubled").equation)


class S304_14ShearDepthForTwoBarWalls(unittest.TestCase):
    """ER-5 / ND-5. S304-14 10.10.2.1 where-list (p80): dv "need not be taken as less than 0.8 lw for walls
    with flexural reinforcement distributed along the length". Without distributed steel that value does not
    apply, and dv is the effective depth of 2.3 (p30): the greater of 0.9 d and 0.72 hb (hb = lw), d to the
    centroid of the tension steel (the far bar of a two-bar wall). PR #1 used min(0.8 lw, d). S304:24 3.2
    (p35) has no qualifier: 0.8 lw for every wall.
    """

    def setUp(self):
        # 800 mm pier (3(t + 10) = 600, so a wall, not a column), 2-15M at 200 mm from the ends,
        # f'm = 7.5 MPa, Pd = 30 kN, Vf = 40 kN, Mf = 20 kN-m, declared not distributed.
        self.pier = WallInput(
            length=800.0,
            height=2400.0,
            bar_count=2,
            end_bar_distance=200.0,
            factored_axial=50.0,
            factored_moment=20.0,
            factored_shear=40.0,
            dead_load_compression=30.0,
            horizontal_reinforcement_type="None",
            horizontal_reinforcement_area=0.0,
            flexural_reinforcement_distributed=False,
        )

    def test_short_pier_uses_0_72_lw(self):
        # d = 600; 0.9 d = 540; 0.72 lw = 576 -> dv = 576 mm (PR #1: min(640, 600) = 600 mm).
        # Mf/(Vf dv) = 20e6 / (40e3 x 576) = 0.86806; vm = 0.16 (2 - 0.86806) sqrt(7.5) = 0.495991 MPa;
        # Vm = 0.6 (0.495991 x 190 x 576 + 0.25 x 30 000) = 37.07 kN;
        # Vr,max = 0.4 x 0.6 x sqrt(7.5) x 190 x 576 = 71.93 kN.
        dv = max(0.9 * 600.0, 0.72 * 800.0)
        ratio = 20e6 / (40e3 * dv)
        vm = 0.16 * (2.0 - ratio) * math.sqrt(7.5)
        vm_kn = 0.6 * (vm * 190.0 * dv + 0.25 * 30_000.0) / 1000.0
        cap = 0.4 * 0.6 * math.sqrt(7.5) * 190.0 * dv / 1000.0
        self.assertEqual(dv, 576.0)
        self.assertAlmostEqual(vm_kn, 37.07, places=2)
        self.assertAlmostEqual(cap, 71.93, places=2)
        result = calculate_wall(self.pier)
        self.assertEqual(result.shear.effective_depth, 576.0)
        self.assertAlmostEqual(result.shear.moment_shear_ratio, ratio, places=12)
        self.assertAlmostEqual(result.shear.masonry_resistance, vm_kn, places=6)
        self.assertAlmostEqual(result.shear.maximum_resistance, cap, places=6)
        row = trace(result, "dv")
        self.assertIn("S304-14 2.3 dv: max(0.9 d = 540.0, 0.72 lw = 576.0) = 576.0 mm", row.equation)
        self.assertIn("declared not distributed", row.equation)
        self.assertFalse(has_check(result, "ip.flexural_reinforcement_distribution_declared"))

    def test_undeclared_two_bar_wall_uses_the_same_value_and_asks(self):
        # Same dv = 576 mm when the distribution is not declared (two end bars are not distributed), and
        # the declaration item is INCOMPLETE because the 0.8 lw value (640 mm) would be higher.
        result = calculate_wall(replace(self.pier, flexural_reinforcement_distributed=None))
        self.assertEqual(result.shear.effective_depth, 576.0)
        self.assertIn("two end bars", trace(result, "dv").equation)
        self.assertEqual(status(result, "ip.flexural_reinforcement_distribution_declared"), "INCOMPLETE")
        self.assertIn("max(0.9 d, 0.72 lw) = 576.0 mm",
                      check_by_id(result, "ip.flexural_reinforcement_distribution_declared").detail)

    def test_pier_where_0_9d_governs(self):
        # End distance 100: d = 700, 0.9 d = 630 > 0.72 lw = 576 -> dv = 630 mm (PR #1: min(640, 700) = 640).
        result = calculate_wall(replace(self.pier, end_bar_distance=100.0))
        self.assertAlmostEqual(result.shear.effective_depth, 630.0, places=9)

    def test_long_two_bar_wall_takes_0_9d_as_written(self):
        # lw = 3000, end distance 100: 0.9 x 2900 = 2610 > 0.72 x 3000 = 2160 -> dv = 2610 mm (2.3 has no
        # upper limit; PR #1: min(2400, 2900) = 2400). Undeclared gives the same value and no item, since
        # 2610 >= 0.8 lw = 2400.
        for declared in (False, None):
            with self.subTest(declared=declared):
                result = calculate_wall(replace(self.pier, length=3000.0, height=3000.0, end_bar_distance=100.0,
                                                flexural_reinforcement_distributed=declared))
                self.assertAlmostEqual(result.shear.effective_depth, 2610.0, places=9)
                self.assertFalse(has_check(result, "ip.flexural_reinforcement_distribution_declared"))

    def test_er5_resistances(self):
        # ER-5 evidence: 190 fully grouted, 2-15M, hw = 2400, Pd = 90 kN, Mf = 30 kN-m, Vf = 20 kN, Av = 0;
        # Pf = 90 kN, the 0.9D case of that Pd (G11: the pier's Pf = 50 kN would cap Pd at 50 kN);
        # Vr = Vm = 0.6 (vm t dv + 0.25 Pd), vm = 0.16 (2 - min(1, Mf/(Vf dv))) sqrt(7.5):
        #   lw 3000, e 100: dv = max(2610, 2160) = 2610; Mf/(Vf dv) = 0.5747; vm = 0.624529 MPa;
        #     Vr = 0.6 (0.624529 x 190 x 2610 + 22 500) = 199.32 kN (PR #1, dv 2400: 178.34 kN);
        #   lw 5000, e 100: dv = max(4410, 3600) = 4410; ratio 0.3401; vm = 0.727315 MPa; Vr = 379.15 kN;
        #   lw 1000, e 200: dv = max(720, 720) = 720; ratio 2.08 -> 1; vm = 0.438178 MPa;
        #     Vr = 0.6 (0.438178 x 190 x 720 + 22 500) = 49.47 kN (PR #1, dv 800: 53.46 kN);
        #   lw 1200, e 200: dv = max(900, 864) = 900; ratio 1.67 -> 1; Vr = 0.6 (74 928.4 + 22 500) = 58.46 kN.
        for length, end, dv, vr in ((3000.0, 100.0, 2610.0, 199.32), (5000.0, 100.0, 4410.0, 379.15),
                                    (1000.0, 200.0, 720.0, 49.47), (1200.0, 200.0, 900.0, 58.46)):
            with self.subTest(length=length):
                ratio = min(1.0, 30e6 / (20e3 * dv))
                expected = 0.6 * (0.16 * (2.0 - ratio) * math.sqrt(7.5) * 190.0 * dv + 0.25 * 90_000.0) / 1000.0
                self.assertAlmostEqual(expected, vr, places=2)
                result = calculate_wall(replace(self.pier, length=length, end_bar_distance=end, factored_axial=90.0,
                                                factored_moment=30.0, factored_shear=20.0, dead_load_compression=90.0))
                self.assertAlmostEqual(result.shear.effective_depth, dv, places=9)
                self.assertAlmostEqual(result.shear.resistance, expected, places=6)

    def test_not_distributed_wall_with_more_bars_uses_the_tension_centroid(self):
        # 5000 mm, 5-15M at 100, 1300, 2500, 3700, 4900 mm, declared not distributed: d to the centroid of
        # the bars in the tension half (x >= 2500, register I-6) = (2500 + 3700 + 4900) / 3 = 3700 mm;
        # dv = max(0.9 x 3700 = 3330, 0.72 x 5000 = 3600) = 3600 mm.
        result = calculate_wall(replace(self.pier, length=5000.0, height=3000.0, bar_count=5, end_bar_distance=100.0))
        self.assertAlmostEqual(result.shear.effective_depth, 3600.0, places=9)
        self.assertIn("centroid of the 3 bars in the tension half", trace(result, "dv").equation)

    def test_distributed_bars_keep_0_8_lw(self):
        for changes in ({"bar_count": 3, "flexural_reinforcement_distributed": None},
                        {"flexural_reinforcement_distributed": True}):
            with self.subTest(**changes):
                result = calculate_wall(replace(self.pier, **changes))
                self.assertEqual(result.shear.effective_depth, 0.8 * 800.0)
                self.assertTrue(trace(result, "dv").equation.startswith("0.8 lw"))

    def test_s304_24_keeps_0_8_lw_for_two_bars(self):
        result = calculate_wall(replace(self.pier, edition="S304:24"))
        self.assertEqual(result.shear.effective_depth, 0.8 * 800.0)
        self.assertIn("S304:24 Clause 3", trace(result, "dv").equation)

    def test_unreinforced_wall_keeps_0_8_lw(self):
        urm = WallInput(wall_type="Unreinforced masonry", bar_count=0, length=800.0, height=2400.0,
                        factored_axial=50.0, factored_moment=5.0, factored_shear=10.0)
        result = calculate_wall(urm)
        self.assertEqual(result.shear.effective_depth, 640.0)
        self.assertEqual(trace(result, "dv").clause, "7.10.2")


class ShearSteelAnchorageMeans(unittest.TestCase):
    """End anchorage of bond-beam shear bars (F-080, ERV-1, G5 review).

    12.4.11.2 (S304-14 p103) / 13.4.11.2 (S304:24 p120): transverse reinforcement provided for shear is anchored
    by a) for 15M and smaller bars, a standard stirrup hook around longitudinal reinforcement, or b) mechanical
    anchorage developing fy. 12.4.5.1 / 13.4.5.1 (p100 / p117) give the hook development length ldh "except as
    provided in" 12.4.11 / 13.4.11, so a 10M / 15M stirrup hook and a mechanical device need no length.
    S304:24 11.10.2.1 (p95) credits Vs only for horizontal shear reinforcement "detailed for adequate anchorage in
    accordance with Clause 13.4, and Clause 17.7.5, 17.8.5.4, or 17.9.5.4, as applicable"; 17.7.5 (p138) is the
    moderately ductile squat SFRS wall clause, which this engine does not design. So in S304:24 a hook does not
    anchor a 20M / 25M bar (G5 review, reverses ERV-1 there). S304-14 10.10.2.1 (p80) does not call up 12.4.11
    and textbook 7.4.2 (printed p449) reads 12.4.11.2 as the beam rule: the S304-14 reading (register I-17,
    ERV-1) accepts the hook on any size, but outside the 12.4.11 exception the hooked bar must be developed
    (12.4.1.1, p98) by ldh = 100 db / sqrt(f'gr) x factors, not less than 8 db or 150 mm (12.4.5.1-12.4.5.3,
    p100-101), measured from the critical section to the outside of the hook. Joint reinforcement needs no
    end anchorage: 10.15.3 / 11.15.3 (continuous, Class B lap, prefabricated corners). These are rules for Vs:
    the head-joint force Ch (StackPatternHeadJointSteel) and the seismic minimum steel (test_scope_gates,
    hooked 20M / 25M bars with ldh in both editions) have their own (final review, F2, F4, F5).

    ERV-1 wall: 5000 x 3000 x 190, fully grouted, 15 MPa, Type S, 5-15M, bond beams at 1200 mm, continuous,
    2000 mm available, f'gr = 20 MPa, Pf = 200 kN, Mf = 900 kN-m, Vf = 300 kN, Pd = 180 kN.
    S304-14: dv = 4000 mm, Mf/(Vf dv) = 900e6 / (300e3 x 4000) = 0.75; vm = 0.16 x 1.25 x sqrt(7.5)
    = 0.547723 MPa; Vm = 0.6 (0.547723 x 190 x 4000 + 0.25 x 180 000) = 276.762 kN.
    """

    VM_14 = 0.6 * (0.16 * 1.25 * math.sqrt(7.5) * 190.0 * 4000.0 + 0.25 * 180_000.0) / 1000.0

    def wall(self, edition, size="20M", area=300.0, anchorage="standard_hook", **changes):
        values = dict(
            edition=edition, length=5000.0, height=3000.0, bar_count=5,
            horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size=size,
            horizontal_reinforcement_area=area, horizontal_reinforcement_spacing=1200.0,
            horizontal_continuity_confirmed=True, available_horizontal_development=2000.0,
            bond_beam_anchorage=anchorage, factored_axial=200.0, factored_moment=900.0,
            factored_shear=300.0, dead_load_compression=180.0,
        )
        values.update(changes)
        return WallInput(**values)

    def test_check_names_the_anchorage_clauses(self):
        # 15M hooks, the steel is required (Vf = 300 kN > Vr without it): PASS by 12.4.11.2(a) / 13.4.11.2 a).
        for edition, clause, exception in (("S304-14", "12.4.11.2; 12.4.5", "12.4.5.1 applies \"except as provided in 12.4.11\""),
                                           ("S304:24", "11.10.2.1; 13.4.11.2", "13.4.5.1 applies \"except as provided in 13.4.11\"")):
            with self.subTest(edition=edition):
                result = calculate_wall(self.wall(edition, size="15M", area=200.0))
                check = check_by_id(result, ANCHORAGE)
                self.assertEqual(status(result, ANCHORAGE), "PASS")
                self.assertEqual(check.clause, clause)
                self.assertIn("anchored at both wall ends by a standard stirrup hook of 90 degrees or more", check.detail)
                self.assertIn(exception, check.detail)
                self.assertIsNone(result.detailing.horizontal_hook_development)

    def test_s304_14_accepts_a_hook_on_larger_bars_with_ldh(self):
        # 20M (Av = 300 mm2) at 1200 mm: ldh = 100 x 19.5 / sqrt(20) = 436.033 mm (no factor declared, fy 400)
        # <= 2000 mm available. Vs = 0.6 x 0.85 x 300 x 400 x 4000 / 1200 = 204.0 kN; Vr,max = 0.4 x 0.6 x
        # sqrt(7.5) x 190 x 4000 = 499.523 kN; Vr = 276.762 + 204.0 = 480.762 kN.
        ldh = 100.0 * 19.5 / math.sqrt(20.0)
        vs_14 = 0.6 * 0.85 * 300.0 * 400.0 * 4000.0 / 1200.0 / 1000.0
        self.assertAlmostEqual(ldh, 436.033, places=3)
        self.assertAlmostEqual(vs_14, 204.0, places=9)
        result = calculate_wall(self.wall("S304-14"))
        self.assertAlmostEqual(result.detailing.horizontal_hook_development, ldh, places=6)
        self.assertAlmostEqual(result.shear.steel_resistance, vs_14, places=6)
        self.assertAlmostEqual(result.shear.resistance, self.VM_14 + vs_14, places=6)
        self.assertEqual(status(result, ANCHORAGE), "PASS")
        self.assertIn("register I-17", check_by_id(result, ANCHORAGE).detail)
        development = check_by_id(result, DEVELOPMENT)
        self.assertEqual((status(result, DEVELOPMENT), development.demand), ("PASS", 2000.0))
        self.assertAlmostEqual(development.limit, ldh, places=6)
        self.assertEqual(development.clause, "12.4.1.1; 12.4.5")
        self.assertAlmostEqual(float(trace(result, "hook ldh").value), ldh, places=3)
        # 25M (Av = 500 mm2): ldh = 100 x 25.2 / sqrt(20) = 563.498 mm; Vs = 0.6 x 0.85 x 500 x 400 x 4000 /
        # 1200 = 340.0 kN.
        large = calculate_wall(self.wall("S304-14", "25M", 500.0))
        self.assertAlmostEqual(large.detailing.horizontal_hook_development, 100.0 * 25.2 / math.sqrt(20.0), places=6)
        self.assertAlmostEqual(large.shear.steel_resistance, 340.0, places=6)

    def test_s304_14_hook_on_larger_bars_needs_ldh_to_the_outside_of_the_hook(self):
        # Review G5 (issue 2): 400 mm < ldh 436.033 mm -> Vs = 0, Vr = Vm = 276.762 kN, development BLOCKED.
        # 450 mm >= 436.033 mm, though less than the straight ld (dcs = min(50, 95) = 50 -> 48.75 cap:
        # 1.15 x 0.8 x 400 x 300 / (48.75 x sqrt 20) = 506.38 mm; table 627.89): credited, Vs = 204.0 kN.
        short = calculate_wall(self.wall("S304-14", available_horizontal_development=400.0))
        self.assertEqual(short.shear.steel_resistance, 0.0)
        self.assertAlmostEqual(short.shear.resistance, self.VM_14, places=6)
        self.assertEqual(status(short, DEVELOPMENT), "BLOCKED")
        self.assertIn("to the outside of the hook", check_by_id(short, DEVELOPMENT).detail)
        self.assertIn("12.4.5.4", check_by_id(short, DEVELOPMENT).detail)
        self.assertIn("< ldh 436.0 mm", short.shear.horizontal_credit_basis)
        enough = calculate_wall(self.wall("S304-14", available_horizontal_development=450.0))
        self.assertAlmostEqual(enough.detailing.horizontal_development_required,
                               1.15 * 0.8 * 400.0 * 300.0 / (48.75 * math.sqrt(20.0)), places=6)
        self.assertGreater(enough.detailing.horizontal_development_required, 450.0)
        self.assertAlmostEqual(enough.shear.steel_resistance, 204.0, places=6)
        # The review's case: 100 mm available -> no Vs.
        self.assertEqual(calculate_wall(self.wall("S304-14", available_horizontal_development=100.0))
                         .shear.steel_resistance, 0.0)
        # Stack pattern keeps the straight ld across the head joint (10.10.4): 2000 >= 506.38 mm, credited.
        stack = calculate_wall(self.wall("S304-14", bond_pattern="Stack pattern"))
        self.assertIsNone(stack.detailing.horizontal_hook_development)
        self.assertAlmostEqual(stack.shear.steel_resistance, 204.0, places=6)

    def test_hook_development_factors_and_floor(self):
        # 12.4.5.3: (b) 0.7 and (c) 0.8 only where declared, (a) fy/400, (e) 1.2 epoxy coated; (d) not taken.
        # 20M, f'gr 20: lhb = 436.033 mm. 0.7 -> 305.223; 0.8 -> 348.827; both -> 244.179; epoxy -> 523.240;
        # fy 300 -> 0.75 x 436.033 = 327.025. f'gr 60 with both: 100 x 19.5 / sqrt(60) x 0.56 = 140.977 <
        # max(8 db = 156, 150) -> 156.0 (12.4.5.1).
        lhb = 100.0 * 19.5 / math.sqrt(20.0)
        cases = (({}, lhb), ({"hook_cover_factor_declared": True}, 0.7 * lhb),
                 ({"hook_ties_factor_declared": True}, 0.8 * lhb),
                 ({"hook_cover_factor_declared": True, "hook_ties_factor_declared": True}, 0.56 * lhb),
                 ({"epoxy_coated_horizontal_bars": True}, 1.2 * lhb), ({"horizontal_fy": 300.0}, 0.75 * lhb),
                 ({"in_situ_grout_strength": 60.0, "hook_cover_factor_declared": True,
                   "hook_ties_factor_declared": True}, 156.0))
        for changes, expected in cases:
            with self.subTest(**changes):
                result = calculate_wall(self.wall("S304-14", **changes))
                self.assertAlmostEqual(result.detailing.horizontal_hook_development, expected, places=6)
        self.assertAlmostEqual(0.7 * lhb, 305.223, places=3)
        self.assertAlmostEqual(0.56 * lhb, 244.179, places=3)
        # 400 mm available: no factor 436.033 > 400 -> Vs = 0; with the 0.7 cover factor 305.223 <= 400 -> 204.0 kN.
        self.assertEqual(calculate_wall(self.wall("S304-14", available_horizontal_development=400.0))
                         .shear.steel_resistance, 0.0)
        self.assertAlmostEqual(calculate_wall(self.wall("S304-14", available_horizontal_development=400.0,
                                                        hook_cover_factor_declared=True)).shear.steel_resistance,
                               204.0, places=6)

    def test_s304_24_hook_does_not_anchor_larger_bars(self):
        # Review G5 (issue 1): 11.10.2.1 names Clause 13.4; 13.4.11.2 a) is for 15M and smaller, so hooked
        # 20M / 25M bars are not anchored: Av credited = 0 < Av,min, zs = dv = 4000 mm (verticals at 1200 mm,
        # 200 < 0.002 x 190 x 1200 = 456 mm2), ze = 1.4 zs = 5600 mm (coarse grout, register I-15).
        # General: Mf = max(900, Vf dv = 1200) = 1200 kN-m; As = 3 x 200 = 600 mm2; eps_x = (1200e6/4000 +
        # 300e3 - 0.5 x 200e3) / (2 x 200000 x 600) = 0.00208333; beta = 0.40 / (1 + 3.125) x 1300 / (1000 +
        # 5600) = 0.0191001; Vm = 0.6 x 0.0191001 x sqrt(9) x 190 x 4000 = 26.129 kN. Simplified: beta = 230 /
        # (1000 + 5600) = 0.034848, Vm = 47.673 kN; the lower governs: Vr = 26.129 kN (PR #1's value; G5 had
        # 387.65 kN for 20M and 557.65 kN for 25M).
        beta = 0.40 / (1.0 + 1500.0 * 0.00208333333) * 1300.0 / 6600.0
        vr = 0.6 * beta * 3.0 * 190.0 * 4000.0 / 1000.0
        self.assertAlmostEqual(vr, 26.129, places=3)
        for size, area in (("20M", 300.0), ("25M", 500.0)):
            with self.subTest(size=size):
                result = calculate_wall(self.wall("S304:24", size, area))
                self.assertEqual(result.shear.steel_resistance, 0.0)
                self.assertAlmostEqual(result.shear.resistance, vr, places=3)
                check = check_by_id(result, ANCHORAGE)
                self.assertEqual(status(result, ANCHORAGE), "BLOCKED")
                self.assertEqual(check.clause, "11.10.2.1; 13.4.11.2")
                self.assertIn("13.4.11.2 a) allows a standard stirrup hook only for 15M and smaller bars", check.detail)
                self.assertIn("17.7.5 / 17.8.5.4 / 17.9.5.4", check.detail)
                self.assertIn(f"a standard hook does not anchor {size} bars", result.shear.horizontal_credit_basis)
                self.assertEqual(status(result, DEVELOPMENT), "INFO")
                # Final review (F5): ldh = 100 db / sqrt(20) of 13.4.5.2 is formed for the seismic minimum only
                # (20M: 436.0 mm; 25M: 563.5 mm); it gives no Vs.
                diameter = {"20M": 19.5, "25M": 25.2}[size]
                self.assertAlmostEqual(result.detailing.horizontal_hook_development,
                                       100.0 * diameter / math.sqrt(20.0), places=6)
                self.assertEqual(trace(result, "hook ldh").clause, "13.4.5")
                self.assertIn("for the seismic minimum horizontal steel only, Vs = 0",
                              trace(result, "hook ldh").equation)
        # Mechanical anchorage (13.4.11.2 b)) credits the 20M bars: Vm = 0.6 x 0.0969697 x 3 x 190 x 4000 =
        # 132.655 kN (Av = 300 >= Av,min = 199.5 mm2, ze = 300 mm); Vs = 0.85 x 300 x 400 x 3000 / 1200 = 255.0
        # kN (dv cot theta > hw); Vr = 387.655 kN.
        mechanical = calculate_wall(self.wall("S304:24", anchorage="mechanical"))
        self.assertAlmostEqual(mechanical.shear.steel_resistance, 0.85 * 300.0 * 400.0 * 3000.0 / 1200.0 / 1000.0,
                               places=6)
        self.assertAlmostEqual(mechanical.shear.resistance, 387.65, places=2)
        # Steel not needed for shear (Vf = 20 kN <= Vr without it, 47.67 kN): the item is information only.
        light = calculate_wall(self.wall("S304:24", factored_shear=20.0))
        self.assertEqual(status(light, ANCHORAGE), "INFO")

    def test_mechanical_anchorage_credits_the_same_and_none_credits_nothing(self):
        mechanical = calculate_wall(self.wall("S304-14", anchorage="mechanical"))
        self.assertAlmostEqual(mechanical.shear.steel_resistance, 204.0, places=6)
        self.assertIn("12.4.11.2(b)", check_by_id(mechanical, ANCHORAGE).detail)
        self.assertIn("12.4.7.1", check_by_id(mechanical, ANCHORAGE).detail)
        undeclared = calculate_wall(self.wall("S304-14", anchorage=None))
        self.assertEqual(undeclared.shear.steel_resistance, 0.0)
        self.assertEqual(status(undeclared, ANCHORAGE), "INCOMPLETE")

    def test_15m_hooks_need_no_length_in_running_bond(self):
        # 15M (Av = 200 mm2) at 1200 mm with 300 mm available, less than the straight ld (S304-14 dcs 50 ->
        # 40 cap: 1.15 x 0.8 x 400 x 200 / (40 x sqrt 20) = 411.44 mm) and than ldh (100 x 16 / sqrt 20 =
        # 357.77 mm): the 12.4.11.2(a) hook anchors the bar, so Vs = 0.6 x 0.85 x 200 x 400 x 4000 / 1200 =
        # 136.0 kN stays and the ld item is information. Stack-pattern head-joint steel keeps ld (10.10.4).
        short = calculate_wall(self.wall("S304-14", "15M", 200.0, available_horizontal_development=300.0))
        self.assertAlmostEqual(short.detailing.horizontal_development_required, 411.44, places=2)
        self.assertAlmostEqual(short.shear.steel_resistance, 136.0, places=6)
        self.assertEqual(status(short, DEVELOPMENT), "INFO")
        stack = calculate_wall(self.wall("S304-14", "15M", 200.0, available_horizontal_development=300.0,
                                         bond_pattern="Stack pattern"))
        self.assertEqual(stack.shear.steel_resistance, 0.0)
        self.assertEqual(status(stack, DEVELOPMENT), "BLOCKED")

    def test_review_case_15m_hooks_with_100_mm_stay_credited(self):
        # Review G5 issue 2 asked for ldh on every hook. Not taken for 10M / 15M hooks: 12.4.11.2(a) /
        # 13.4.11.2 a) anchor them and 12.4.5.1 / 13.4.5.1 apply "except as provided in" 12.4.11 / 13.4.11.
        # 15M at 400 mm, 100 mm available, Vf = 600 kN: S304-14 Vs = 0.6 x 0.85 x 200 x 400 x 4000 / 400 =
        # 408.0 kN; S304:24 Vs = 0.85 x 200 x 400 x 3000 / 400 = 510.0 kN (dv cot theta capped at hw).
        for edition, vs in (("S304-14", 408.0), ("S304:24", 510.0)):
            with self.subTest(edition=edition):
                result = calculate_wall(self.wall(edition, "15M", 200.0, horizontal_reinforcement_spacing=400.0,
                                                  available_horizontal_development=100.0, factored_shear=600.0))
                self.assertAlmostEqual(result.shear.steel_resistance, vs, places=6)
                self.assertEqual(status(result, DEVELOPMENT), "INFO")
                self.assertEqual(status(result, ANCHORAGE), "PASS")

    def test_joint_reinforcement_needs_no_anchorage_tick(self):
        # S304:24 simplified, joint wire 2 x 3.65 mm (Av = 2 x pi/4 x 3.65^2 = 20.927 mm2) at 400 mm,
        # fy = 485 MPa, Type S mortar. Av < Av,min = 0.35 x 190 x 400 / 485 = 54.85 mm2 and the 15M
        # verticals at 1200 mm (200 < 0.002 x 190 x 1200 = 456 mm2) give zs = dv = 4000 mm:
        # beta = 230 / (1000 + 1.4 x 4000) = 0.034848; Vm = 0.6 x 0.034848 x 3 x 190 x 4000 = 47.673 kN;
        # theta = 42 deg, dv cot theta = 4442 > hw = 3000: Vs = 0.85 x 20.927 x 485 x 3000 / 400 = 64.703 kN;
        # Vr = 47.673 + 64.703 = 112.376 kN (PR #1 without its anchorage tick: Vs = 0, Vr = 47.67 kN). G5
        # review: the unread tick WallInput.horizontal_anchorage_confirmed is removed, as the 8.10.2.3 option
        # was in G1, so passing it is a TypeError.
        # G6 (A10, ER-2): the wire is credited only with its Class B lap entered (11.15.3; 13.5.4.2):
        # ld = max(1.15 x 0.8 x 485 x 10.4635 / (9.125 x sqrt 10) = 161.8, 300) = 300 mm, lap = 1.3 x 300 = 390 mm.
        area = 2.0 * math.pi / 4.0 * 3.65 ** 2
        vm = 0.6 * 230.0 / (1000.0 + 1.4 * 4000.0) * 3.0 * 190.0 * 4000.0 / 1000.0
        vs = 0.85 * area * 485.0 * 3000.0 / 400.0 / 1000.0
        self.assertAlmostEqual(vm, 47.673, places=3)
        self.assertAlmostEqual(vs, 64.703, places=3)
        self.assertAlmostEqual(vm + vs, 112.376, places=3)
        result = calculate_wall(self.wall(
            "S304:24", horizontal_reinforcement_type="Joint reinforcement", horizontal_reinforcement_area=area,
            horizontal_reinforcement_spacing=400.0, horizontal_fy=485.0, bond_beam_anchorage=None,
            available_horizontal_development=600.0, shear_method="Simplified", provided_wire_lap=390.0))
        self.assertAlmostEqual(result.shear.steel_resistance, vs, places=6)
        self.assertAlmostEqual(result.shear.resistance, vm + vs, places=6)
        self.assertEqual(status(result, ANCHORAGE), "INFO")
        self.assertIn("needs no end hook or mechanical anchorage", check_by_id(result, ANCHORAGE).detail)
        self.assertEqual(check_by_id(result, ANCHORAGE).clause, "11.15.3")
        self.assertNotIn("horizontal_anchorage_confirmed", {f.name for f in fields(EngineWallInput)})
        with self.assertRaises(TypeError):
            EngineWallInput(horizontal_anchorage_confirmed=True)
        with self.assertRaises(TypeError):
            self.wall("S304:24", horizontal_anchorage_confirmed=True)


class StackPatternHeadJointSteel(unittest.TestCase):
    """Final review, F2 / F4: the head-joint force Ch of a reinforced stack-pattern wall is not Vs.

    S304-14 10.10.4 (PDF p81): Vr = 0.7 phi_m Ch, Ch the factored yield force of the continuous horizontal steel
    crossing the joint that is detailed to develop yield on both sides of it, bond beams at <= 800 mm. S304:24
    11.10.4 (PDF p98): Vr = mu Ch, mu = 1.0, Ch in 3.2 (PDF p34). End anchorage (12.4.11.2, PDF p103 / 13.4.11.2,
    PDF p120; 11.10.2.1, PDF p95) is for transverse reinforcement provided for shear, i.e. Vs.

    Wall: 5000 x 3000 x 190, fully grouted, 15 MPa, Type S, 5-15M, stack pattern, bond beams at 800 mm, continuous,
    2000 mm available, f'gr = 20 MPa, Pf = 200 kN, Pd = 180 kN; four levels cross the head joint.
    20M: As = 4 x 300 = 1200 mm2, Ch = 0.85 x 1200 x 400 = 408.0 kN; S304-14 Vr = 0.6 x 0.7 x 408 = 171.36 kN,
    S304:24 Vr = 408.0 kN. Vr without horizontal steel, Mf/(Vf dv) = 0.75: S304-14 276.762 kN (the ERV-1 wall
    above); S304:24 simplified, Av = 0: beta = 230 / (1000 + 1.4 x 4000) = 0.0348485, Vm = 0.6 x 0.0348485 x 3 x
    190 x 4000 = 47.673 kN (general at Vf = 20 kN: eps_x = 0, beta = 0.40 x 1300 / 6600 = 0.0788, higher).
    """

    HEAD_JOINT = "ip.stack_pattern_head_joint_reinforcement"
    JOINT_SHEAR = "ip.stack_pattern_vertical_joint_shear"
    CH_20M = 0.85 * 4.0 * 300.0 * 400.0 / 1000.0

    def wall(self, edition, size="20M", area=300.0, anchorage="standard_hook", vf=20.0, **changes):
        values = dict(
            edition=edition, length=5000.0, height=3000.0, bar_count=5, bond_pattern="Stack pattern",
            horizontal_reinforcement_type="Bond beam bars", horizontal_bar_size=size,
            horizontal_reinforcement_area=area, horizontal_reinforcement_spacing=800.0,
            horizontal_continuity_confirmed=True, available_horizontal_development=2000.0,
            bond_beam_anchorage=anchorage, factored_axial=200.0, factored_moment=3.0 * vf, factored_shear=vf,
            dead_load_compression=180.0, stack_joint_area=4.0 * area, stack_vertical_shear=50.0,
        )
        values.update(changes)
        return WallInput(**values)

    def test_ch_needs_neither_a_declared_anchorage_nor_the_s304_24_hook_limit(self):
        # Before the final review: 0.0 kN and FAIL for no declared anchorage in both editions, and for the hooked
        # 20M bars in S304:24.
        self.assertAlmostEqual(self.CH_20M, 408.0, places=9)
        for edition, expected in (("S304-14", 0.6 * 0.7 * self.CH_20M), ("S304:24", self.CH_20M)):
            for anchorage in (None, "standard_hook", "mechanical"):
                with self.subTest(edition=edition, anchorage=anchorage):
                    result = calculate_wall(self.wall(edition, anchorage=anchorage))
                    self.assertAlmostEqual(result.shear.stack_vertical_resistance, expected, places=9)
                    self.assertEqual(status(result, self.HEAD_JOINT), "PASS")
                    self.assertEqual(status(result, self.JOINT_SHEAR), "PASS")

    def test_vs_keeps_the_end_anchorage_rules(self):
        # Vs = 0 without a declared anchorage (F-080) and, in S304:24, for a hooked 20M bar (13.4.11.2 a)), while
        # Ch is credited. S304-14, hooked 20M with its straight ld: Vs = 0.6 x 0.85 x 300 x 400 x 4000 / 800 =
        # 306.0 kN.
        for edition, anchorage, vs in (("S304-14", None, 0.0), ("S304:24", None, 0.0), ("S304:24", "standard_hook", 0.0),
                                       ("S304-14", "standard_hook", 306.0)):
            with self.subTest(edition=edition, anchorage=anchorage):
                result = calculate_wall(self.wall(edition, anchorage=anchorage))
                self.assertAlmostEqual(result.shear.steel_resistance, vs, places=9)
                self.assertGreater(result.shear.stack_vertical_resistance, 0.0)

    def test_the_anchorage_item_binds_only_where_vs_is_needed(self):
        # Vf = 20 kN <= 276.762 / 47.673 kN: Vs is not needed, so the item is information.
        # Vf = 300 kN > both: no anchorage declared is INCOMPLETE; a hooked 20M bar in S304:24 is BLOCKED.
        for edition, bare in (("S304-14", "276.76"), ("S304:24", "47.67")):
            with self.subTest(edition=edition):
                light = calculate_wall(self.wall(edition, "15M", 200.0, None))
                self.assertEqual(status(light, ANCHORAGE), "INFO")
                text = check_by_id(light, ANCHORAGE).detail
                self.assertIn(f"Not required for Vs: Vf = 20.00 kN <= Vr without horizontal steel = {bare} kN", text)
                self.assertIn("does not need this end anchorage", text)
                # The spacing, continuity and development of the steel still bind: it ties the head joints.
                self.assertIn("stack pattern, the horizontal steel ties the head joints",
                              check_by_id(light, SPACING).detail)
                self.assertEqual(status(light, DEVELOPMENT), "PASS")
                heavy = calculate_wall(self.wall(edition, "15M", 200.0, None, vf=300.0))
                self.assertEqual(status(heavy, ANCHORAGE), "INCOMPLETE")
                self.assertIn("Required for in-plane shear: Vf = 300.00 kN > Vr without horizontal steel",
                              check_by_id(heavy, ANCHORAGE).detail)
                self.assertEqual(status(heavy, self.HEAD_JOINT), "PASS")
        self.assertEqual(status(calculate_wall(self.wall("S304:24")), ANCHORAGE), "INFO")
        self.assertEqual(status(calculate_wall(self.wall("S304:24", vf=300.0)), ANCHORAGE), "BLOCKED")
        self.assertEqual(status(calculate_wall(self.wall("S304-14", vf=300.0)), ANCHORAGE), "PASS")
        # Partially grouted S304:24 wall with no case Pd: beta of 11.10.2.5 needs Pd, so Vr without the steel is
        # unknown and the need for Vs, with it the hooked-bar limit, is undecided.
        undecided = calculate_wall(replace(self.wall("S304:24", wall_type="Partially grouted reinforced masonry"),
                                           dead_load_compression=None))
        self.assertIsNone(undecided.shear.resistance_without_horizontal_steel)
        self.assertEqual(status(undecided, ANCHORAGE), "INCOMPLETE")
        self.assertIn("is undecided", check_by_id(undecided, ANCHORAGE).detail)

    def test_ch_still_needs_ld_and_continuity(self):
        # 20M: ld = 1.15 x 0.8 x 400 x 300 / (2.5 x 19.5 x sqrt(20)) = 506.4 mm on both sides of the joint. The
        # hook at the wall end does not shorten it.
        for edition in ("S304-14", "S304:24"):
            for changes, reason in ((dict(available_horizontal_development=500.0), "available development 500 mm < ld"),
                                    (dict(horizontal_continuity_confirmed=False), "continuity not confirmed")):
                with self.subTest(edition=edition, **changes):
                    result = calculate_wall(self.wall(edition, **changes))
                    self.assertEqual(result.shear.stack_vertical_resistance, 0.0)
                    self.assertEqual(status(result, self.HEAD_JOINT), "BLOCKED")
                    self.assertIn("not credited as head-joint steel: " + reason,
                                  check_by_id(result, self.HEAD_JOINT).detail)


if __name__ == "__main__":
    unittest.main()
