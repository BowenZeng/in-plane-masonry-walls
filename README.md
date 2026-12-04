# In-plane masonry wall design

Independent Streamlit design aid comparing CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata) for rectangular concrete-masonry walls under in-plane axial load, strong-axis moment, diagonal shear, and sliding shear.

## Validated-draft scope

- Unreinforced hollow, fully grouted hollow, full solid (100 % net) or semi-solid (at least 75 % and less than 100 % net, full mortar bedding) concrete block masonry. Semi-solid units use the effective area with the solid-unit f'm (Table 4 note) and gamma_g = Ae/Ag, not more than 0.5. The old "Solid units" choice is read as full solid.
- Fully grouted reinforced masonry.
- Partially grouted reinforced masonry using discrete and smeared methods with a lower-result option.
- Strain-compatible P-M interaction diagrams with multiple vertical bars, with direct force-equilibrium solutions at the entered axial load.
- Compression and axial-tension demands for reinforced walls, tied compression reinforcement, and squat-wall effective-depth treatment that cannot increase resistance.
- S304:24 simplified and general in-plane shear methods, 2014 shear, separate stack-pattern vertical joint checks, and bond-beam or joint reinforcement. Any net axial tension uses the S304:24 general method (11.10.2.4), and eps_x is doubled only when the tension cracks the flexural compression face (11.10.2.6.3 e)). Pd is taken as zero in diagonal shear under net uplift. S304-14 walls with only the two end bars use dv = max(0.9d, 0.72 lw) (2.3, 10.10.2.1).
- Horizontal-reinforcement spacing, continuity, anchorage and development rules apply where the steel is required for in-plane shear (Vf above Vr without it, or stack pattern; 10.15.1.4 / 11.15.1.4). Otherwise they are warnings and steel that fails them is not credited. Bar fit, wire size and the 2 % maximum always apply.
- Base or between-course sliding shear, uncracked masonry bond, developed vertical steel, and required dowel area. Auc is computed from the section state at the in-plane Pf and Mf (an entered larger value gives a warning). Out-of-plane cracking is not included: the app says so and warns when an OOP utilization is entered and the shear-bond route sets the sliding resistance. Unreinforced walls can credit developed base dowels (7.10.5.1 / 8.10.5).
- Flashing at the checked section: ft = 0 (5.2.1(a) / 6.2.1(a)), no shear-bond credit across the flashing, and a friction coefficient for the flashing material.
- Units above 30 MPa use the Table 4 "30 or more" row.
- Calculated wall self-weight above the checked section and code-defined Pd with a direct override. Net uplift reduces sliding-plane clamping.
- Vertical/horizontal reinforcement area and spacing, development, anchorage, lap, termination, tie, wire-size, and masonry-clearance checks, including: S304:24 dcs from the outside masonry surface; the epoxy factor for bond-beam bars; compression development and compression laps of credited tied steel; joint-wire fy not above 485 MPa (CSA G30.3); the joint-wire Class B lap (Type S mortar; Type N has no f'gr in 12.4.1.3 / 13.4.1.3); and, for bars cut off within the height, continuity of the minimum vertical steel, embedment of the continuing bars and the tension-zone cut-off conditions with beta_b (10.15.1.2, 12.4.8.4, 12.4.8.5 / 11.15.1.2, 13.4.8.4, 13.4.8.5).
- Scope gates that block until answered:
  - Seismic basis: IEFaSa(0.2) for S304-14 or the Seismic Category for S304:24. Where Clause 16 / 17 applies, unreinforced masonry is blocked, the seismic minimum reinforcement (16.4.5 / 17.4.5) and running bond for shear walls (16.1.2 / 17.1.2) are checked, and the designer confirms the SFRS requirements (Rd, ductility, capacity design), which the app does not calculate. Horizontal steel counts toward the seismic minimum when it is continuous and detailed to Clause 12 / 13; the shear-anchorage tick (12.4.11.2 / 13.4.11.2) is not needed for that. Where vertical bars are cut off, the designer confirms that the bars that continue meet the seismic minimum ratios and spacing (16.4.5.3 / 17.4.5.3).
  - Column-sized members (2.2 / 3.1): hollow unreinforced and partially grouted members of column size are blocked (7.1.2 / 8.1.2, 10.15.4.3 / 11.15.4.3).
  - Confirmations: no toothed joints in shear walls, lapped bars in the same cell, tie location (ties in mortar joints get the wire-size limit), and unreinforced walls not combined with other SFRS elements.
- Wall-to-foundation and wall-to-floor/roof confirmation gates.
- Required wall-level interface to the existing OOP tool for concurrent minor-axis utilization and weak-axis stability, with a separate utilization for each edition.
- Free-standing-wall tensile limits, prior cracking of unreinforced walls, and explicit tie and Class A splice eligibility.
- The comparison table and its CSV show Vr,max, vm, both S304:24 shear routes, Av,min, Vr without horizontal steel, the required dowel area, the developed steel (or dowels) crossing the sliding plane and the computed Auc. The simplified-route row is blank under net axial tension (11.10.2.4), and Av,min is shown only for fully grouted walls with horizontal steel (11.10.2.7).

The current release intentionally excludes flanged walls, openings, coupled walls, infill-frame action, building-level load distribution and torsion, seismic system classification and capacity design (a designer confirmation, not a calculation), and column design (ties, 1-4 % steel).

## Run locally

```powershell
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

## Verify

```powershell
python -m unittest discover -s tests -v
python verify_in_plane.py
python verify_independent.py
python verification/compare_cleanroom.py
python -m py_compile in_plane_engine.py streamlit_app.py
```

Run the tests with the pinned requirements installed (for example in a virtual environment: `python -m venv venv`, `venv\Scripts\python -m pip install -r requirements.txt`); without Streamlit the UI tests are skipped.

- The 42-case verification matrix covers prescribed cantilever and fixed-fixed section actions, squat and tall walls, compression and uplift, supported grouting conditions, both sliding planes, stack pattern, bond-beam and joint reinforcement, and deliberate detailing/connection failures.
- `verify_independent.py` checks 1,152 material, geometry, loading, flexural, and shear combinations independently of the production helpers.
- `verification/cleanroom.py` is a second implementation written from the two standards without seeing the engine. `verification/compare_cleanroom.py` compares the two on about 3,100 walls (both editions, all wall types); every difference above 0.5 % must be explained by one of six documented, clause-cited readings (`tests/test_cleanroom_crosscheck.py` runs it).
- `tests/test_s304_24_anchors.py` pins S304:24 values worked by hand from the clauses (fully grouted simplified and general, partially grouted, unreinforced shear with the sqrt(f'm) of 8.10.2.3 and its upper limits, sliding, squat flexure, Pr,max), because there is no S304:24 textbook.
- `verification/mutation_test.py` applies 183 deliberate misreadings of the standard (and UI wiring slips) one at a time to a copy of the repository; every one must make the suite fail. Run it with the pinned requirements installed.
- The regression suite includes real Streamlit input transitions and chart checks.

The app checks the entered wall-section actions; it does not solve a building or derive member actions from support conditions. Enter concurrent factored actions, including applicable second-order effects. OOP stability, connection force transfer, and detailed reinforcement layout remain explicit designer inputs. Sampled P-M CSV points describe plotted curves; the design check uses direct equilibrium. For the partial-grout lower option, the selected curve is the method governing at the entered Pf, with the other method shown for comparison.

The engine uses `0.33` for the unreinforced cracked-section eccentricity limit; reference examples that substitute `1/3` differ slightly. The app follows CSA S304-14 and CSA S304:24 (April 2024, incl. June 2025 errata); the page shows this under the title, and the build id at the foot (`2026-12-03.02`).

See [the 3 December 2026 audit fixes](docs/audit-2026-12-03.md) for what changed, with clauses and before/after numbers, and [the 11 September 2026 validation](docs/validation-2026-09-11.md) for the earlier basis.

## Errata applied (S304:24, June 2025)

The S304:24 side follows the current print of the standard, which has the June 2025 errata built in. Two clauses that the app uses changed:

- **8.10.2.3, unreinforced diagonal shear.** vm = 0.16(2 - Mf/(Vf dv)) sqrt(f'm), with Mf/(Vf dv) not less than 0.25 nor more than 1. The first April 2024 print had no sqrt(f'm). The app uses this equation with the same f'm as S304-14 7.10.2.3, and the result names the clause and "(June 2025 errata)". The upper limit 0.4 phi_m sqrt(f'm) t dv gamma_g (8.10.2.1, with the squat increase of 8.10.2.2) did not change; it now governs under heavy axial load.
- **11.10.2.5 a), partially grouted reinforced walls.** beta is taken as specified in 11.10.2.6.1 (the first print said 11.10.2.6.2). The app already used 11.10.2.6.1, so no number changes.

11.10.3.2, 13.4.3.2 and 13.4.5.2 carry a change mark but read the same as before. S304-14 results and S304:24 reinforced-wall results are unchanged.

S304:24 diagonal shear resistance Vr before and after (190 mm walls, 15 MPa units, Type S mortar):

| Wall | Before | After |
| --- | ---: | ---: |
| Textbook Example 7.11 pier 2: hollow unreinforced, 3000 x 3000, Pd 31.6 kN, Vf 19.5 kN | 18.5 kN (blocked) | 59.6 kN (passes) |
| Default wall as hollow unreinforced: 5000 x 5000, Pd 184.3 kN, Vf 200 kN | 38.3 kN (blocked) | 106.8 kN (blocked) |
| Default wall as fully grouted unreinforced | 107.1 kN (blocked) | 253.0 kN (passes) |
| Default wall as semi-solid (80 % net) unreinforced | 51.9 kN (blocked) | 124.8 kN (blocked) |
| Default wall as partially grouted reinforced (11.10.2.5 a)) | 134.4 kN | 134.4 kN |

The hand arithmetic and more walls are in [the audit note](docs/audit-2026-12-03.md#errata-applied-s30424-june-2025). The app has no partially grouted unreinforced wall type; a hollow unreinforced wall takes gamma_g = Ae/Ag (0.381 above) and a semi-solid one 0.5.

## Deployment

Live app: https://in-plane-wall-bowen.streamlit.app/

Streamlit Community Cloud deploys `main` with `streamlit_app.py` as the entry point.
