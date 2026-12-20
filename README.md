# In-plane masonry wall design

Independent Streamlit design aid comparing CSA S304-14 and CSA S304:24 for rectangular concrete-masonry walls under in-plane axial load, strong-axis moment, diagonal shear, and sliding shear.

## Multiple load combinations

Choose **Enter factored cases** for externally calculated concurrent P/M/V, or
**Generate from unfactored actions** for signed D/L/S/W/E/H/Other contributions
and the declared parts (D_partition, D_soil, L_roof, L_deck, S_deck, W_fixed,
E_fixed). Apply the input table to evaluate every enabled case for both editions.
Selecting a case only changes the detailed checks and highlighted chart point.

Generated mode offers three ULS sets. **NBC 2025 Table 4.1.3.2.-A** is the
default and has no default conditions: declare the importance category,
occupancy, roof live load, parking deck, dead-load parts and fixed parts of W
and E in its conditions form before any row is generated. The set includes the
companion-zero row of every principal load (4.1.3.2.(3)), 1.25D and 0.9D in
cases 2 to 4, 1.5H in cases 2 to 4 only, and 1.0D + 1.0E in case 5 (no
0.9D + E row); the ordinary conditions (one L, one S, no parts) give 21 formulas
and 33 directional cases; it needs NBC 2025 ULS-specified S and W (declared in
the form). The **legacy reference set** (the 14 earlier rows with their
principal-only rows R15-R21, 33 cases; S304-14 4.2.2.2 factors) is
labelled by its content and is not an NBC 2025 set; **custom factors** are
entered by the user (magnitudes only). Crane loads are not generated: enter
crane cases as direct factored cases. W/E vectors are reversed in full,
including axial load; fixed parts never reverse. A non-zero contribution that
no enabled row applies makes every generated case invalid.

Case 5 also evaluates every applicable omission of the separately declared
partition allowance and non-resisting soil. These appended siblings use
`_DP0`, `_DS0` and `_DP0_DS0` IDs; permanent D stays at 1.0 and existing IDs
keep their order. If D_soil is entered, declare whether it is saturated before
NBC ULS generation: case 1 uses 1.5 for saturated soil and 1.4 for explicitly
nonsaturated soil. The declaration starts unresolved; custom/legacy and SLS
factors do not acquire this prerequisite.

Generated self-weight is either added once to D or declared already included.
Direct Pf is never increased automatically. Each case's Pd = 0.9 D_cnt +
min(0, N_lat - N_cb) + N_cb + N_up, where D_cnt is the permanent dead load plus the
self-weight above the section (no partition allowance, soil only where it
resists), N_lat the case's signed W/E axial load, N_cb its declared
coupling-beam part, including fixed E axial force, and N_up the factored uplift of
its other loads; live and snow compression never enters Pd. The checks use
min(Pd, Pf). Direct rows without N_lat, or without a D_cnt in the row or the
sidebar (no default), leave sliding and the Pd-dependent shear routes INCOMPLETE. Case-specific
overrides and linked OOP results must be reviewed again when their wall or
source actions change.

The **seismic declaration** (site hazard, SFRS or not, SFRS wall type,
shear-wall role, earthquake analysis basis) has no default. The hazard
(S304-14 IEFaSa(0.2), S304:24 Seismic Category) is asked for every wall and
drives the unreinforced-masonry limit and, for reinforced shear walls, the
minimum seismic reinforcement, its spacing and continuity; the earthquake
factor of a case is a label only. Conventional construction (Rd = 1.5) gets
its vertical spacing limit and a confirmation of the other SFRS rules. While
the declaration is missing, and for any other SFRS wall type, a banner names
S304-14 Clause 16 / S304:24 Clause 17: those provisions are not implemented,
so the cases are a coverage gap and never read "CHECKS CLEAR". The NBC
4.1.8.1 simplified-procedure exemption is not offered in the UI.

The results identify separate governors for axial compression/tension, P–M,
diagonal shear, sliding, and applicable stack-joint shear. Invalid/incomplete
cases remain visible. The success message appears only when every case passes,
no numeric code limit outside the resistance checks is blocked and no review or
diagnostic item is outstanding; otherwise a warning lists them. An IP resistance pass is separate from
outstanding detailing, connections and OOP checks, and is not a complete CSA
compliance verdict.

Sidebar inputs keep entered values when other inputs change: the developed
bar count (blank = all bars) is never raised and is reduced to the bar count
with a notice; the height above the checked section is kept when hw changes,
follows hw only while it equals hw (base section), and is reduced to hw with a
notice; the face-shell and clear-cell reference values follow the unit
thickness only until edited. A prefilled face-shell value is used but reported
as not declared (INCOMPLETE) until it is edited or the unit geometry is confirmed. Declarations the engine needs (bond-beam end
anchorage, bars per bond beam and their clear spacing, bond-beam courses above
the section, joint-reinforcement f'gr in Type N mortar, joint-wire splice lap,
tie legs perpendicular to t through a compression lap, distributed flexural
reinforcement, grout type, lap length, S304:24 minimum face shell, friction
coefficient of a flashing at the checked section, and for vertical bars
terminated within the height the extension past the flexural cut-off and the
embedment of the continuing bars) start blank: blank means not declared and
gives no credit (an unentered tie-leg count only withholds the 0.83
compression-lap factor; a blank flashing coefficient, cut-off extension or
continuing-bar embedment leaves its check INCOMPLETE).

Bond-beam course elevations are bottoms of courses measured above the checked
IP section. Duplicate or overlapping courses are rejected; touching courses
are allowed and valid courses are clipped at the section and wall top.
`wall_self_weight` retains the above-section total, including course-count
inputs. `wall_weight_between` integrates uniform weight and exact course
intersections at absolute wall elevations for station adjustments. A count
cannot locate grout at an interior station, and the above-section inventory
cannot establish courses below that section; these cases require additional
declarations or an explicitly calculated station force at the calling interface.

See the [load-case guide](docs/load-combinations.md) for worked examples, input
conventions, second-order analysis, exports, and the Python batch API.

## Validated-draft scope

- Unreinforced hollow, fully grouted hollow, full solid (100 % net) or semi-solid (75 % to under 100 % net, full mortar bedding) concrete block masonry; a flashing through the wall at the checked section sets ft = 0, removes the shear-bond credit across it and takes the entered friction coefficient of the flashing material.
- Fully grouted reinforced masonry.
- Partially grouted reinforced masonry using discrete and smeared methods with a lower-result option.
- Strain-compatible P-M interaction diagrams with multiple vertical bars, with direct force-equilibrium solutions at the entered axial load.
- Compression and axial-tension demands for reinforced walls, tied compression reinforcement, and squat-wall effective-depth treatment that cannot increase resistance.
- S304:24 simplified and general in-plane shear methods, 2014 shear, separate stack-pattern vertical joint checks, and bond-beam or joint reinforcement.
- Base or between-course sliding shear, uncracked masonry bond, developed vertical steel, and required dowel area; base dowels of an unreinforced wall add their developed yield force to C at the support joint (7.10.5.1 / 8.10.5). Between courses Auc is computed from Pf and Mf (in-plane only); a reduced value, or a larger one confirmed by the designer, is entered per case.
- Horizontal steel in an unreinforced running-bond wall is reported as not relied upon (7.1.1 / 8.1.1 Note); in a stack-pattern wall it is checked against 7.10.4 / 8.10.4.
- Calculated wall self-weight above the checked section and code-defined Pd with a direct override. Net uplift reduces sliding-plane clamping.
- Vertical/horizontal reinforcement area and spacing, development, anchorage, lap, termination, tie, wire-size, and masonry-clearance checks.
- Vertical bars terminated within the wall height: continuity of the minimum vertical steel as a designer review (S304-14 10.15.1.2 / S304:24 11.15.1.2), extension max(d, 12 db) past the flexural cut-off (12.4.8.3 / 13.4.8.3), continuing-bar embedment ld + max(d, 12 db) (12.4.8.4 / 13.4.8.4), and the tension-zone cut-off rule, Vf <= 2/3 Vr or excess horizontal steel with s <= d/(8 beta_b) (12.4.8.5 / 13.4.8.5).
- Wall-to-foundation and wall-to-floor/roof confirmation gates.
- Required wall-level interface to the existing OOP tool for concurrent minor-axis utilization and weak-axis stability, with a separate utilization for each edition. S304-14 10.8 / S304:24 11.8 are checked with the linear screen in-plane + OOP utilization <= 1.0 (the 10.9.3 / 11.9.3 form, textbook Eq. 7.12): a missing OOP result is INCOMPLETE, and a failed stability result or a sum above 1 (not shown by the screen; a more detailed analysis is not run) is a blocked code limit.
- `biaxial_section.py` is a strain-compatible (P, M_ip, M_oop) section solver kept as a library function; the app does not call it. It refuses unreinforced walls, squat walls with a bar in tension, walls whose 10.6.1 / 11.6.1 width acting with each bar does not cover the wall length, and (status INCOMPLETE) demands without the minimum moment Pf x 0.1t or declared secondary effects.
- Free-standing-wall tensile limits, prior cracking of unreinforced walls, and explicit tie and Class A splice eligibility.

The current release intentionally excludes flanged walls, openings, coupled walls, infill-frame action, building-level load distribution and torsion, and seismic system classification/capacity design.

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

The app needs Streamlit 1.61.1 or later (pinned with pandas 2.3.3 and altair
6.2.2 in `requirements.txt`); below that it stops with a message. The UI tests
are skipped below 1.61.1.

## Verify

```powershell
python -m unittest discover -s tests -v
python verify_in_plane.py
python verify_independent.py
python verify_biaxial_independent.py
python verification/compare_cleanroom.py
python verification/mutation_test.py
python -m py_compile in_plane_engine.py load_combinations.py batch_reporting.py batch_ui.py streamlit_app.py
```

The 42-case verification matrix covers prescribed cantilever and fixed-fixed section actions, squat and tall walls, compression and uplift, supported grouting conditions, both sliding planes, stack pattern, bond-beam and joint reinforcement, and deliberate detailing/connection failures. A separate solver checks 1,152 material, geometry, loading, flexural, and shear combinations independently of the production helpers. The regression suite includes real Streamlit input transitions and chart checks. `verify_biaxial_independent.py` checks the biaxial library solver against an independent fiber-grid reference, closed-form uniaxial blocks, clause anchors and the refusal rules (about 3 minutes); a fast subset runs in the unit tests.

`verification/compare_cleanroom.py` compares the engine with a clean-room calculator written from the two standards without the engine (`verification/cleanroom.py`), on about 3,100 walls in both editions; where the engine follows a different reading, the exception (X1-X8) names the clause and page. `tests/test_cleanroom_crosscheck.py` runs it with the unit tests (set `IPW_SKIP_CROSSCHECK=1` to skip it). `verification/mutation_test.py` applies 411 deliberate errors one at a time (misread clause values, dropped rules, mis-wired inputs in the engine, the load, report and biaxial modules and the two UI files) to a copy of the folder and reports any that the tests and verify scripts do not catch (about 1.5 hours on 16 cores; `--only` runs a subset, `--check` only checks the patterns).

The folder is also a Python package (`__init__.py` exports `WallInput`, `WallResult` and `calculate_wall`). Inside a package the calculation modules (`in_plane_engine`, `nbc_load_sets`, `load_combinations`, `batch_reporting`, `biaxial_section`, `acceptance_records`) import their siblings relatively (`tests/test_package_import.py`); `batch_ui.py` and `streamlit_app.py` use absolute imports and run only as scripts.

The app checks the entered wall-section actions; it does not solve a building or derive member actions from support conditions. Enter concurrent factored actions, including applicable second-order effects. Generated actions assume linear superposition; copy them to direct mode when final combination-specific analysis is needed. OOP stability, connection force transfer, and detailed reinforcement layout remain explicit designer inputs. Sampled P-M CSV points describe plotted curves; the design check uses direct equilibrium. For the partial-grout lower option, the governing method is evaluated at each case's Pf; both discrete and smeared curves are identified on the chart.

The engine uses `0.33` for the unreinforced cracked-section eccentricity limit; reference examples that substitute `1/3` differ slightly. The September 2026 audit used the supplied 2014 and April 2024 standards. S304:24 Clause 8.10.2.3 now follows the current print (April 2024, incl. June 2025 errata; PDF p63, printed p57): vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), the same expression as S304-14 7.10.2.3, where the first April 2024 print omitted sqrt(f'm). The former `WallInput.apply_proposed_8_10_2_3_correction` option is removed; the shear method, the diagonal-shear detail and the `vm` trace row name the clause (register I-5). The errata's corrected reference in 11.10.2.5 a) (to 11.10.2.6.1, PDF p96) matches the beta the engine already used. See [the technical audit](docs/validation-2026-09-11.md) for the basis, corrections, checks, and remaining model limits.

## Deployment

Live app: https://in-plane-wall-bowen.streamlit.app/

Streamlit Community Cloud deploys `main` with `streamlit_app.py` as the entry point.
