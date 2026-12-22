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
the form). The **legacy reference set** is not an NBC 2025 set. It has each load
combination of S304-14 4.2.2.2 and of NBC 2015 Table 4.1.3.2.-A (no crane loads) as
a row of its own, for specified loads of NBC 2015. It asks for the occupancy of the
area carrying L, with no default: 25 rows, 37 cases for an ordinary occupancy; 28
rows, 43 cases for a storage occupancy, whose companion L is larger (S304-14
4.2.2.2 Note (4), PDF p38; NBC 2015 4.1.3.2.(7), which also names equipment areas
and service rooms). A project on NBC 2025 uses the NBC 2025 set. H, P, T, liquids in
tanks and soil are left to custom rows (see the
[load-case guide](docs/load-combinations.md#what-the-legacy-set-covers-s304-14-and-nbc-2015),
which also names the code that asks for each row). **Custom factors** are entered by
the user (magnitudes only).
Crane loads are not generated: enter crane cases as direct factored cases. W/E
vectors are reversed in full, including axial load; fixed parts never reverse. A
non-zero contribution that no enabled row applies makes every generated case
invalid.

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
its vertical spacing limit and a confirmation of the other SFRS rules. An
unreinforced SFRS wall (Rd = 1.0) needs only 16.1.2 / 17.1.2 and 16.2 / 17.2,
which are checked (16.3-16.11 / 17.3-17.11 are for reinforced masonry). While
the declaration is missing, and for any other reinforced SFRS wall type, a
banner names S304-14 Clause 16 / S304:24 Clause 17: those provisions are not
implemented, so the cases are a coverage gap and never read "CHECKS CLEAR". The NBC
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
anchorage for Vs, bars per bond beam and their clear spacing, bond-beam courses above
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
- Compression and axial-tension demands for reinforced walls (net axial tension on an unreinforced wall fails: its axial tensile strength is zero, S304-14 5.2.3 / S304:24 6.2.3), tied compression reinforcement, and squat-wall effective-depth treatment that cannot increase resistance.
- S304:24 simplified and general in-plane shear methods, 2014 shear, separate stack-pattern vertical joint checks, and bond-beam or joint reinforcement.
- Base or between-course sliding shear, uncracked masonry bond, developed vertical steel, and required dowel area; base dowels of an unreinforced wall add their developed yield force to C at the support joint (7.10.5.1 / 8.10.5). Between courses Auc is computed from Pf and Mf (in-plane only); a reduced value, or a larger one confirmed by the designer, is entered per case.
- Horizontal steel in an unreinforced running-bond wall is reported as not relied upon (7.1.1 / 8.1.1 Note); in a stack-pattern wall it is checked against 7.10.4 / 8.10.4: continuous bars or wire with their ld on both sides of the head joint, with no end anchorage needed (the same for reinforced walls, 10.10.4 / 11.10.4).
- Calculated wall self-weight above the checked section and code-defined Pd with a direct override. Net uplift reduces sliding-plane clamping.
- Vertical/horizontal reinforcement area and spacing, development, anchorage, lap, termination, tie, wire-size, and masonry-clearance checks.
- Vertical bars terminated within the wall height: continuity of the minimum vertical steel as a designer review (S304-14 10.15.1.2 / S304:24 11.15.1.2), extension max(d, 12 db) past the flexural cut-off (12.4.8.3 / 13.4.8.3), continuing-bar embedment ld + max(d, 12 db) (12.4.8.4 / 13.4.8.4), and the tension-zone cut-off rule, Vf <= 2/3 Vr or excess horizontal steel with s <= d/(8 beta_b) (12.4.8.5 / 13.4.8.5).
- Wall-to-foundation and wall-to-floor/roof confirmation gates.
- Required wall-level interface to the existing OOP tool for concurrent minor-axis utilization and weak-axis stability, with a separate utilization for each edition. S304-14 10.8 / S304:24 11.8 are checked with the linear screen in-plane + OOP utilization <= 1.0 (these clauses give no equation for walls; the screen is the column rule of 10.9.3 / 11.9.3, which the textbook uses for walls, Eq. 7.12): a missing OOP result is INCOMPLETE, and a failed stability result or a sum above 1 (not shown by the screen; a more detailed analysis is not run) is a blocked code limit. Unreinforced walls use S304-14 7.8.1 (c) / S304:24 8.8.1 c) and the 7.9.3.2 / 8.9.3.2 form; where the in-plane resistance is uncracked, the 7.8.2 / 8.8.2 tension-zone rule is a review item.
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

The 50-case verification matrix covers prescribed cantilever and fixed-fixed section actions, squat and tall walls, compression and uplift, supported grouting conditions, both sliding planes, stack pattern, bond-beam and joint reinforcement, and deliberate detailing/connection failures. A separate solver checks 1,152 material, geometry, loading, flexural, and shear combinations independently of the production helpers. The regression suite includes real Streamlit input transitions and chart checks. `verify_biaxial_independent.py` checks the biaxial library solver against an independent fiber-grid reference, closed-form uniaxial blocks, clause anchors and the refusal rules (about 3 minutes); a fast subset runs in the unit tests.

`verification/compare_cleanroom.py` compares the engine with a clean-room calculator written from the two standards without the engine (`verification/cleanroom.py`), on about 3,100 walls in both editions; where the engine follows a different reading, the exception (X1-X8) names the clause and page. `tests/test_cleanroom_crosscheck.py` runs it with the unit tests (set `IPW_SKIP_CROSSCHECK=1` to skip it). `verification/mutation_test.py` applies 465 deliberate errors one at a time (misread clause values, dropped rules, mis-wired inputs in the engine, the load, report and biaxial modules and the two UI files) to a copy of the folder and reports any that the tests and verify scripts do not catch (about 1.5 hours on 16 cores; `--only` runs a subset, `--check` only checks the patterns).

The folder is also a Python package (`__init__.py` exports `WallInput`, `WallResult` and `calculate_wall`). Inside a package the calculation modules (`in_plane_engine`, `nbc_load_sets`, `load_combinations`, `batch_reporting`, `biaxial_section`, `acceptance_records`) import their siblings relatively (`tests/test_package_import.py`); `batch_ui.py` and `streamlit_app.py` use absolute imports and run only as scripts.

The app checks the entered wall-section actions; it does not solve a building or derive member actions from support conditions. Enter concurrent factored actions, including applicable second-order effects. Generated actions assume linear superposition; copy them to direct mode when final combination-specific analysis is needed. OOP stability, connection force transfer, and detailed reinforcement layout remain explicit designer inputs. Sampled P-M CSV points describe plotted curves; the design check uses direct equilibrium. For the partial-grout lower option, the governing method is evaluated at each case's Pf; both discrete and smeared curves are identified on the chart.

The engine uses `0.33` for the unreinforced cracked-section eccentricity limit; reference examples that substitute `1/3` differ slightly. The page names the standards under the title, CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata), and the build at the foot (`2026-12-22.04`).

## Errata applied (S304:24, June 2025)

The S304:24 side follows the current print of the standard, which has the June 2025 errata built in. Two clauses that the app uses changed:

- **8.10.2.3, unreinforced diagonal shear** (PDF p63, printed p57). vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), with Mf/(Vf dv) not less than 0.25 nor more than 1. The first April 2024 print had no sqrt(f'm). The app uses this equation with the same f'm as S304-14 7.10.2.3. The result names the clause and "(June 2025 errata)" (register I-5). The upper limit 0.4 phi_m sqrt(f'm) t dv gamma_g (8.10.2.1, with the squat increase of 8.10.2.2) did not change; it now governs under heavy axial load. The former `WallInput.apply_proposed_8_10_2_3_correction` option is removed.
- **11.10.2.5 a), partially grouted reinforced walls** (PDF p96). beta is taken as specified in 11.10.2.6.1 (the first print said 11.10.2.6.2). The app already used 11.10.2.6.1, so no number changes.

11.10.3.2 (p98), 13.4.3.2 (p116) and 13.4.5.2 (p117) also carry a change mark. The app uses 13.4.3.2 as the current print reads it, for the compression development of tied bars, and 13.4.5.2 for the hook development length of hooked 20M / 25M bond-beam bars in the seismic minimum horizontal steel; it does not use 11.10.3.2. S304-14 results and S304:24 reinforced-wall results did not change with the errata.

S304:24 diagonal shear resistance Vr, first print and current print (190 mm walls, 15 MPa units, Type S mortar; Pf carries the case Pd). The hollow and partially grouted rows have both face shells declared as 36.2 mm, in both columns:

| Wall | First print | Current print |
| --- | ---: | ---: |
| Textbook Example 7.11 pier 2: hollow unreinforced, 3000 x 3000, Pf = Pd = 31.6 kN, Vf 19.5 kN | 18.5 kN (fails) | 59.6 kN (passes) |
| Default wall as hollow unreinforced: 5000 x 5000, Pf 200 kN, Pd 184.3 kN, Vf 200 kN | 38.3 kN (fails) | 106.8 kN (fails) |
| Default wall as fully grouted unreinforced, Pf 300 kN, Pd 227.7 kN | 107.1 kN (fails) | 253.0 kN (passes) |
| Default wall as semi-solid (80 % net) unreinforced, Pf 300 kN, Pd 205.5 kN | 51.9 kN (fails) | 124.8 kN (fails) |
| Default wall as partially grouted reinforced (11.10.2.5 a)) | 134.4 kN | 134.4 kN |

On the app defaults the S304:24 minimum face shell is not entered, and the app takes the 30 mm reference value (3.1, PDF p30, uses the minimum face shell of the unit) and keeps the result INCOMPLETE until it is entered. The current-print values of the three rows are then 49.4 kN (passes), 88.5 kN (fails) and 121.0 kN; the fully grouted and semi-solid rows do not change.

The hand arithmetic and more walls are in [the audit note](docs/audit-2026-12-03.md#errata-applied-s30424-june-2025). The app has no partially grouted unreinforced wall type. A hollow unreinforced wall takes gamma_g = Ae/Ag (0.381 with 36.2 mm face shells, 0.316 with 30 mm), and a semi-solid one takes 0.5.

## Page references

Page numbers in the code, the tests and the docs are PDF pages of the supplied files, written "PDF pNN" or "pNN", S304-14 first, then S304:24:

- CSA S304-14 (175 PDF pages);
- the current CSA S304:24 print: April 2024, with the June 2025 errata built in (182 PDF pages);
- the Chapter 7 in-plane design examples (`IP design.pdf`, 102 PDF pages);
- NBC 2025 Division B, cited with its printed page and its PDF page;
- the BC Building Code 2018, Division B, Section 4.1 (it adopts NBC 2015), for the NBC 2015 load combinations: PDF pages of that section.

A printed page number is written "printed pNN". The first April 2024 print of S304:24 had 180 PDF pages. Citations taken from it were renumbered: old p1-68 plus 1, old p75 onward plus 2 (the audit note gives the rule). The September 2026 validation note keeps the pages of its date.

## Audits and reviews

This build, `2026-12-22.04`, is PR #1 (the 0.4.2 engine integration) with two sets of fixes, ported by hand in port groups G1 to G14, and the fixes of a final review of the whole branch:

- [Technical validation, 11 September 2026](docs/validation-2026-09-11.md): the September 2026 audit, build `2026-09-11.01`. It is a historical record; its errata deferral is marked superseded.
- [Audit fixes, 3 December 2026](docs/audit-2026-12-03.md): what the December audit changed, with clauses, pages and before/after numbers. Its section "Ported onto PR #1" lists where this build follows another rule than the audit build (for example B4, Pd, anchorage, the table development length, Type N wire, the S304:24 dowel rule and the status words), with the final verification runs.
- [PR #1 review, December 2026](docs/pr1-review-2026-12.md): every finding of the review of PR #1's new code (load sets, batch layer, engine rules, UI, tests and the biaxial module), its fix in this build and the open points. Its section "Final review of the whole branch (2026-12-21)" lists what the final review changed, with before and after values.

The interpretation register (`INTERPRETATIONS` in `in_plane_engine.py`) lists each reading the app takes where a clause leaves a choice, with its class, what it blocks and the findings behind it. The ids (I-1 to I-41; not every number is used) appear in the check details and the trace.

## Deployment

Live app: https://in-plane-wall-bowen.streamlit.app/

Streamlit Community Cloud deploys `main` with `streamlit_app.py` as the entry point. After an update, check the build number at the foot of the page; if the page shows an error or the old build, reboot the app from the Community Cloud menu.
