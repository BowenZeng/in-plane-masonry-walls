# Multiple-case in-plane resistance checks

The batch layer evaluates the same wall section under multiple concurrent action
sets using the existing CSA S304-14 and S304:24 resistance engine. It does not
perform building analysis or calculate second-order actions. CSA S304:24 Clause
5.2.2 refers ultimate combinations to the NBC. Two load sets come from
`nbc_load_sets.py`:

- **NBC 2025 Table 4.1.3.2.-A** (`NBC2025_COMBINATIONS(conditions)`): the 21
  formulas / 33 cases of one L and one S, with the companion-zero rows of
  4.1.3.2.(3), both 1.25D and 0.9D, 1.5H in cases 2 to 4, the storage increase of
  4.1.3.2.(7), Note (6) / 4.1.5.5 for a separate roof live load (22 / 35) or a
  parking deck (deck snow 0.2 in case 2, no deck L in the S-principal rows), and
  the declared dead-load parts. The rows need the declared `LoadConditions`
  (importance category, occupancy, roof live load, deck, parts, and the basis of
  the entered S and W). Crane loads are excluded; there is no 0.9D + E row.
- **Legacy reference set** (`LEGACY_COMBINATIONS(occupancy)`), for the declared
  occupancy of the area carrying L. Each load combination of S304-14 4.2.2.2 and of
  NBC 2015 Table 4.1.3.2.-A (no crane loads) is a row of its own; the
  [table below](#what-the-legacy-set-covers-s304-14-and-nbc-2015) names the code of
  each row.
  - `"ordinary"`, 25 rows / 37 cases: R01-R14, the rows of the earlier tool; R15-R21,
    the principal loads alone (since G11: without R20 = 0.9D + 1.4W the least axial load
    never met the full wind load, finding L-1); R25-R28, the S304-14 companions 0.5S and
    0.5L where NBC 2015 has 1.0S and 1.0L (finding F16).
  - `"storage"`, 28 rows / 43 cases: R01-R26 and R29 / R30. The companion L is larger:
    1.0L with 1.4W and 1.0E in R22-R24 (finding F15), and 1.5L with 1.5S in R29 / R30
    (finding F19).

  The occupancy has no default: an undeclared or unknown one is refused, and the page
  generates no rows until it is declared. `REFERENCE_COMBINATIONS` is the ordinary
  set only; it does not cover a storage occupancy or, on NBC 2015 loads, an equipment
  area or service room. The legacy set is not an NBC 2025 set. `generate_load_cases`
  has no default set: pass one.

### Load basis per edition (G11, L-4)

Both editions are checked with the same cases; the set decides what the entered
loads must be.

- **NBC 2025 set**: S and W are the NBC 2025 ULS-specified loads (their ULS
  importance factors of Table 4.1.6.2. and Table 4.1.7.3. included), to which
  Table 4.1.3.2.-A applies 1.0S / 1.0W (companions 0.7S, 0.35S, 0.15S, 0.3W).
  The conditions form asks for this basis; another basis refuses the rows
  (`ULS_SPECIFIED_REQUIRED`) instead of combining loads on the wrong basis. The
  S304-14 column then uses NBC 2025 loads by project decision: S304-14 4.2.2.2
  prints 1.5S and 1.4W for the specified loads of its own NBC edition.
- **Legacy set**: the factors of S304-14 4.2.2.2 and NBC 2015 (1.5L, 1.5S, 1.4W) on
  specified loads of NBC 2015, the edition S304-14 refers to (Clause 2.1, PDF p23):
  1-in-50 S and W with their importance factors, not NBC 2025 ULS-specified loads.
  S304:24 5.2.2 (PDF p44) takes the combinations from the NBC, so a project on NBC 2025
  uses the NBC 2025 set. What the legacy set covers is in the next section.
- **Custom set**: the project's own factors; add the principal-only rows. The table
  starts with the legacy rows of an ordinary occupancy. For a storage occupancy the
  companion L is 1.0 with 1.5S, 1.4W and 1.0E (S304-14 4.2.2.2 Note (4)), or 0.5
  more than tabulated (4.1.3.2.(7) of NBC 2015 and NBC 2025, for equipment areas and
  service rooms too).
- **E** is the project's NBC earthquake action, entered at factor 1.0: the app
  applies no RdRo, accidental torsion or vertical component of its own.

The results carry the load set of each case (the "Load set" column of the
provenance table and the cases CSV); for the legacy set it names the occupancy. Rows
in input error carry it too. While a set has no rows (NBC 2025 conditions or legacy
occupancy not declared), its one INVALID case names the set and says "(rows not
generated)".

### What the legacy set covers (S304-14 and NBC 2015)

The set holds the combinations of two codes:

- **S304-14 4.2.2.2** (PDF p38), with Note (4) for storage occupancies.
- **NBC 2015 Table 4.1.3.2.-A**, with Sentence 4.1.3.2.(3) (each principal load with the
  companion loads taken as zero) and Sentence (7) (companion L increased by 0.5 for
  storage areas, equipment areas and service rooms). The table was read in the BC Building
  Code 2018, Division B, Section 4.1, which adopts NBC 2015
  ([official PDF](https://free.bcpublications.ca/civix/document/id/public/bcbc2018/bcbc_2018dbp4s41),
  PDF p4-5).

The table names the code that asks for each row. A row pair is the 1.25D and the 0.9D row.

| Rows | Loads with D | Ordinary occupancy | Storage occupancy |
| --- | --- | --- | --- |
| R01 | 1.4D alone | both codes, case 1 | both codes, case 1 |
| R02 / R03 | 1.5L + 1.0S | NBC 2015, case 2 | NBC 2015, case 2 |
| R04 / R05 | 1.5L + 0.4W | both codes, case 2 | both codes, case 2 |
| R06 / R07 | 1.5S + 1.0L | NBC 2015, case 3 | S304-14, case 3 with Note (4) |
| R08 / R09 | 1.5S + 0.4W | both codes, case 3 | both codes, case 3 |
| R10 / R11 | 1.4W + 0.5L | both codes, case 4 | neither code; for an equipment area or service room S304-14, case 4 |
| R12 / R13 | 1.4W + 0.5S | both codes, case 4 | both codes, case 4 |
| R14 | 1.0E + 0.5L + 0.25S (1.0D) | both codes, case 5 | neither code; for an equipment area or service room S304-14, case 5 |
| R15-R21 | 1.5L, 1.5S, 1.4W or 1.0E alone | NBC 2015, Sentence (3) | NBC 2015, Sentence (3) |
| R22 / R23 | 1.4W + 1.0L | not in the set | both codes, case 4 with Note (4) / Sentence (7) |
| R24 | 1.0E + 1.0L + 0.25S (1.0D) | not in the set | both codes, case 5 with Note (4) / Sentence (7) |
| R25 / R26 | 1.5L + 0.5S | S304-14, case 2 | S304-14, case 2 |
| R27 / R28 | 1.5S + 0.5L | S304-14, case 3 | not in the set |
| R29 / R30 | 1.5S + 1.5L | not in the set | NBC 2015, case 3 with Sentence (7) |

**Equipment areas and service rooms.** NBC 2015 Sentence (7) treats them like storage;
S304-14 Note (4) says "storage occupancies" only, so S304-14 4.2.2.2 keeps the companion
0.5L for them. Choose storage for them, which gives the NBC 2015 rows. The S304-14 rows
with 0.5L are then:

- Cases 4 and 5: R10, R11 and R14. They are in the set and are required for these areas;
  a fail there counts.
- Case 3: 1.25D / 0.9D + 0.5L + 1.5S (R27 / R28 of an ordinary occupancy). They are not in
  the storage set: add them as custom rows.

Results from earlier builds:

- An equipment area or service room on NBC 2015 loads that was run without the storage
  answer needs a new run where live load acts together with wind, earthquake or snow: that
  run had no R22-R24 (1.0L with 1.4W and 1.0E) and no R29 / R30. This holds for every run of
  build `2026-12-21.01` or earlier, which did not ask for the occupancy, and for the
  ordinary answer in any later build (finding F25).
- Before build `2026-12-22.02` a storage occupancy had no 1.5L + 1.5S (finding F19).
- Before build `2026-12-22.01`, 1.5L + 0.5S and (ordinary occupancy) 1.5S + 0.5L were not
  rows; they lay between a row without the companion and a row with 1.0S or 1.0L. That is
  not enough where the companion load carries an in-plane moment or shear; the principal
  load may be axial only. The diagonal shear resistance depends on Mf/(Vf dv), limited to
  0.25 to 1.0 (S304-14 10.10.2.3 PDF p81, S304:24 11.10.2.6.1 PDF p96). At the smaller
  companion it can be as low as in the row without the companion while Vf is higher there,
  so both rows pass and the combination between them fails (findings F16 and F21).

The set leaves these to custom rows (notes of S304-14 4.2.2.2; Sentences of NBC 2015
4.1.3.2.):

- Lateral earth pressure H at 1.5, prestress P at 1.0 and imposed deformation T at 1.25,
  where they affect the structural safety (Note (1); Sentence (4)).
- The optional 1.25L in place of 1.5L for liquids in tanks (Note (3); Sentence (6)).
- 1.5 in place of 1.25 on the dead load of soil, superimposed earth, plants and trees
  (Note (5); Sentence (8)). Do not enter that load in D with this set.
- A partition allowance: it is left out where it counteracts (NBC 2015 4.1.4.1.(5), PDF p7
  of the same BC section). In D it would also enter the 0.9D rows. Use the D_partition
  column with the factor of D, 0 in the 0.9D rows, and a copy without it of every
  1.0D + 1.0E row.

Two more things of NBC 2015 are not in the set. Crane loads (Table 4.1.3.2.-B) go in as
direct factored cases. The set has one L and one S, so it does not separate a roof live
load or the loads of a roof parking deck (Note (6) of the table, Article 4.1.5.5: a roof is
designed for its live load or for snow); a roof live load entered in L meets the snow in
every row that has both.

P and T go into custom rows as **Other**. Their factors are the same in every row, so
if both apply, enter their factored sum at factor 1.0.

Soil also goes into custom rows as **Other**, but unfactored, because its factor changes
from row to row. The contribution table holds one Other load for all rows: a soil load
already multiplied by 1.5 would enter the 0.9D rows at 1.5 and give too much axial load
(finding F17).

| Row | Factor on soil (Other) |
| --- | --- |
| 1.4D | 1.4 (Note (5) raises only the 1.25); 1.5 if the soil is saturated (4.1.3.2.(9) of NBC 2015 and NBC 2025) |
| 1.25D rows | 1.5, Note (5) and Sentence (8) |
| 0.9D rows | 0.9, Note (2) |
| 1.0D + 1.0E rows | 1.0, Note (2) |

For soil deeper than 1.2 m Sentence (8) allows 1 + 0.6/hs, not less than 1.25, in place of
the 1.5; S304-14 Note (5) has no such reduction.

Where the soil is not part of the load-resisting system, its counteracting weight is
left out (4.1.4.1.(6): NBC 2015 in the BC Building Code 2018, PDF p7; NBC 2025 PDF p456;
Note (2) follows the NBC here). Use 0 in the 0.9D rows and add a copy without soil of
**every** 1.0D + 1.0E row: R14 and R21, and for a storage occupancy R24 too. A copy of R21
alone misses the earthquake case with live load and snow (finding F20). If soil occurs
together with P or T, enter direct factored cases: one Other load cannot carry two sets of
factors. Soil compression entered as Other never raises Pd. D_soil needs the NBC 2025
conditions.

A non-zero H, Other, D_partition or D_soil contribution makes every legacy case
invalid, so none of them is dropped silently.

The page asks for the occupancy of this set apart from the NBC 2025 form, and keeps
the two answers apart: S304-14 Note (4) says "storage occupancies", 4.1.3.2.(7) of
NBC 2015 and NBC 2025 names storage areas, equipment areas and service rooms.

## Inputs and signs

One batch represents one wall definition, checked section, and sliding plane.
Geometry, reinforcement, development, connections, and the assessed stack-joint
crossing area are shared. Identify the section and analysis/load basis above the
input table. Use another batch/session for another section or wall.

P and V are whole-wall kN; M is whole-wall kNm. Compression P is positive, tension
negative. M and V are signed in a consistent analysis coordinate system. They
must be concurrent at the same section; do not combine unrelated envelope maxima.
The existing rectangular wall and reinforcement layouts are symmetric. The batch
layer takes |M| and |V| only after signed summation, while retaining signed actions
in the report. Unsupported asymmetric walls remain outside the engine scope.

Case IDs identify supplemental inputs and remain stable when rows are reordered.
Give every enabled direct case/custom formula a nonempty, unique ID. Renaming an
ID creates a different association. Name is a descriptive label; numeric factors
in the table determine the formula. Blank required cells are invalid, not zero.
Disabled rows are excluded from evaluation; they do not suppress valid rows.

Changes inside an input table take effect when its **Apply** button is pressed.
Every enabled case then runs automatically for both editions. Switching the
inspection selector does not filter the evaluated batch or its exports.

## Generated actions: worked example

Select **Generate from unfactored actions**. With the default fully grouted wall,
the calculated wall weight above the base is 102.980475 kN. Choose **Add calculated
self-weight** and enter:

| Load | P (kN) | M (kNm) | V (kN) |
| --- | ---: | ---: | ---: |
| D, excluding wall weight | 150 | 0 | 0 |
| L | 60 | 0 | 0 |
| S | 0 | 0 | 0 |
| W | -30 | 400 | 80 |
| E | 0 | 0 | 0 |
| Other | 0 | 0 | 0 |

For legacy formula R10, `1.25D + 0.5L + 1.4W`, the two cases are (Pd_case =
0.9 x 252.980475 + min(0, the case's signed factored W axial load)):

| Case | Pf (kN) | signed Mf (kNm) | signed Vf (kN) | N_lat (kN) | Pd (kN) |
| --- | ---: | ---: | ---: | ---: | ---: |
| R10[W+] | 304.225594 | 560 | 112 | -42 | 185.682428 |
| R10[W-] | 388.225594 | -560 | -112 | 42 | 227.682428 |

Each reversal applies to the entire wind vector, including P. The D and L
contributions retain their signs. The same rule applies to E, including its axial
component. A custom formula containing W and E produces all four sign pairings.
The 25 legacy formulas of an ordinary occupancy produce 37 cases (the 14 earlier rows 23)
and the 28 of a storage occupancy 43, including separate IDs when zero contributions
make some totals identical. No resistance is reused from a selected
combination: flexure, demand-dependent shear, and sliding are checked per case.

**Pd per case.** Pd_case = 0.9 D_cnt + min(0, N_lat - N_cb) + N_cb + N_up
(`case_pd`): D_cnt is the counteracting dead load (D plus the added self-weight,
plus soil only where it resists, never the partition allowance), N_lat the case's
signed factored W and E axial loads including their non-reversible parts, N_cb the
part declared coupling-beam axial load (`coupling_beam_axial`), the only part that
may add compression, and N_up (G11, finding ND-M1) the factored tension of every
other load of the case (L, S, H, Other and the parts), each load type on its own:
the sum of min(0, factor x P). The factor is 0.9 in every combination, including
NBC load case 5 (register I-1). Live and snow compression never enters Pd.

**Pd in the checks** is min(Pd_case, Pf) (G11, findings L-2 and ND-2; register
I-3): Pd is the part of the compression on the section from 0.9 x dead load
(S304-14 2.3 / 10.10.2.1, S304:24 Clause 3), so it never exceeds the case's whole
Pf and is not compressive under net tension. It enters the 0.25 Pd term of Vm,
the S304:24 partially grouted beta and the sliding force C = max(0, min(Pd_case,
Pf) + phi_s As,dev fy kdev). The results show Pd, "Pd used" and the Pd source.

If D already contains the wall weight, enter total D = 252.980475 kN and choose
**Already included in D**; this produces the same actions and Pd. Automatically
added weight is concentric, using the sidebar height above the checked section.
Enter any eccentric dead-load moment in D's M component. In generated mode, the
sidebar's direct-case D inputs do not supply a second dead-load contribution.

Only use linear superposition where it is appropriate. If final actions require
combination-specific second-order/nonlinear analysis, use **Copy generated cases
to direct mode**, then replace the concurrent P/M/V with that analysis's totals.
Copy replaces the direct table, retains D_cnt, the signed lateral axial loads and
the uplift of the other loads (so each copied case keeps its Pd), and does not
reapply factors or self-weight. A copied row keeps its generation provenance and
earthquake flag from the generated case only while its values are unchanged
(G11, loads M-3): an edited row, or a new row typed under a copied ID, is a direct
case of its own. Existing supplemental values copied with the cases require review
against the direct-case inputs.

## Direct actions: worked example

The initial direct row is P = 300 kN, M = 1000 kNm, V = 200 kN (P was 200 kN
before G10, less than the default wall's Pd = 0.9 (150 + 102.98) = 227.68 kN with
a sidebar D_cnt of 150 kN, the default before G11).
A case whose Pd exceeds its P is inconsistent (Pd is part of the compression on
the section): `ip.case_pd_above_pf` is INCOMPLETE until D_cnt, the lateral axial
load, N_up or P is corrected, and the checks meanwhile use Pd = Pf. Add rows from the factored analysis; for example, `WIND-REVERSE` with
P = -100 kN, M = -250 kNm, and V = -60 kN. These are final actions; the program
does not automatically reverse, refactor, or add weight to them. The solver uses
P = -100, |M| = 250, |V| = 60, retaining the original signs in exports.

Each direct case declares its **signed lateral axial load** (the factored W/E
axial force of that case, uplift negative). Without it the case's sliding check and
the Pd-dependent shear routes are INCOMPLETE: the engine has no Pd fallback
(register I-2). **Counteracting dead load D_cnt** may be entered per row; blank uses
the sidebar's counteracting dead load and its self-weight setting. The sidebar
D_cnt has no default since G11 (loads M-2, was 150 kN): with both blank the case's
Pd is not supplied and sliding and the Pd-dependent shear are INCOMPLETE. The
results table names each Pd source (sourced override, generated case, row D_cnt,
sidebar D_cnt, not supplied). An optional **coupling-beam axial** part may add
compression to Pd, and **uplift from other loads in this case** (N_up, zero or
negative) lowers it. A Pd from an external analysis can be entered instead in the
selected case's supplemental form as a signed value with its source. A negative
D_cnt or a positive N_up is refused.

## Case-specific inputs and OOP

Use **Case-specific inputs and linked OOP results** for the selected case. It stores
a signed, sourced Pd override, uncracked-area fraction, optional vertical joint
demand override, and separate OOP utilization/stability/reference for each edition.

Between masonry courses, a blank uncracked-area fraction means the engine computes
Auc for each case from its Pf and Mf (G8; S304-14 7.10.5.1, S304:24 8.10.5 and 3.2;
this reverses the earlier zero-credit default F-045). Unreinforced: Ae when the
section is uncracked by linear elastic analysis (tension <= phi_m ft, 7.2.4 / 8.2.4),
otherwise the compressed length 3(lw/2 - e) times the effective thickness, e = Mf/Pf.
Reinforced (bars not taken into account, 10.10.5 Note 1 / 11.10.5 Note 1): Ae while
the effective section has no net tension, Mf <= (Pf/Ae) S (masonry tension neglected,
10.2.4 / 11.2.4); otherwise Ae within the neutral-axis depth c of the
strain-compatible section at Pf.
The computed value covers the in-plane loads only. Enter a reduced fraction where
out-of-plane loads acting with them crack the wall. An entered fraction above the
computed one is used only when its confirmation box is ticked; otherwise the
computed value is used and the review item is BLOCKED. Base/support sliding does
not use Auc.

For stack-pattern walls, supply the shared assessed head-joint crossing area and
the concurrent **Joint V**. Generated mode combines signed joint contributions
with the same factors/directions as P/M/V. Enter zero explicitly where a load has
no joint contribution; blank means unknown. A case-specific override can supply
an externally calculated final joint demand. The engine checks its magnitude.

**Save and review case inputs** associates the supplemental values with a
fingerprint of the wall, section, load basis, actions, factors and source inputs.
Changes to these inputs mark existing supplemental results stale. Reordering or
changing the inspected case does not. A stale resistance override/active bond
credit makes that case incomplete until reviewed. Stale OOP values are excluded
from the combined screen while valid IP checks remain available. OOP results
must correspond to the same section and concurrent actions, including the same
axial force. Missing OOP results never receive assumed passing values.

## Results and exports

- **PASS**: the implemented IP resistance checks pass for that case and edition.
- **FAIL**: a known demand exceeds resistance, including axial overload or positive
  demand with zero resistance (for example net axial tension on an unreinforced wall,
  whose axial tensile strength is zero: S304-14 5.2.3 / S304:24 6.2.3). Undefined P–M
  utilization remains blank, not zero.
- **UNSUPPORTED**: a resistance the engine cannot model for this case (the
  deep-section Mr of 10.2.8 / 11.2.8 outside its range, register I-10).
- **INCOMPLETE**: a required demand/resistance input or declaration is missing or
  stale (for example the case's signed lateral axial load).
- **INVALID**: malformed, unsupported, nonfinite, or conflicting inputs prevented
  evaluation. Other valid cases still run.

Additional checks report outstanding detailing, connections, OOP, the seismic
items and other engine checks separately; their statuses come from
`batch_reporting.check_status` (INFO, PASS, INCOMPLETE, UNSUPPORTED, BLOCKED; a
resistance check that is not met reads FAIL, as in the case row).
Since G9 the seismic items follow the site hazard entered for every wall
(S304-14 IEFaSa(0.2), S304:24 Seismic Category; `ip.seismic_basis_declared` is
INCOMPLETE until it is entered), not the earthquake flag of a case, which is a
case label only: the URM limit (4.5.1 / 5.5.1) and, for every reinforced shear
wall at or above 0.35 / SC3, the minimum seismic reinforcement, spacing and
continuity (16.4.5 / 17.4.5) are numeric checks. Conventional construction
(Rd = 1.5) adds the 16.5.2 / 17.5.2 spacing at any hazard and a review of the
other Clause 16 / 17 SFRS rules; an unreinforced SFRS wall needs only
16.1.2 / 17.1.2 and 16.2 / 17.2, which are checked; any other reinforced SFRS
wall stays `ip.seismic_provisions_not_evaluated` UNSUPPORTED (INCOMPLETE while
the SFRS declaration is missing). Earthquake and Enabled cells accept true/false, 1/0,
or blank; other text makes the row INVALID. “All entered IP resistance cases
pass” requires every enabled case and edition to pass the implemented resistance
checks with no blocked code limit and no outstanding review or diagnostic item;
it is not a wall-level CSA compliance certificate. The additive IP/OOP utilization is the app's
S304-14 10.8 / S304:24 11.8 check. These clauses give no equation for walls; the app uses the column
rule of 10.9.3 / 11.9.3, as the textbook does for walls (Eq. 7.12; register I-38). A case
without a linked OOP result is INCOMPLETE, and a failed linked stability result or a sum above 1 (not
shown by the screen) is a blocked code limit; the column "OOP interaction (7.8 / 10.8; 8.8 / 11.8)
status" shows it per case and edition. An unreinforced wall is checked to S304-14 7.8.1 (c) / S304:24
8.8.1 c) with the 7.9.3.2 / 8.9.3.2 form; where its in-plane resistance is uncracked (linear elastic
analysis) and a linked OOP utilization is above 0, the 7.8.2 / 8.8.2 tension-zone rule (tensile
stresses of both axes below phi_m ft) is a review item until confirmed.

The governing table identifies maximum utilization and all tied case IDs for each
check and edition. Undefined or unevaluated cases appear in the unranked column
instead of disappearing. The plot includes all finite entered demand points,
including overload and uplift. For partially grouted walls, Discrete and Smeared
curves have explicit names; the lower-resistance method is evaluated individually
at each Pf. A curve selected at one Pf is not presented as a global lower envelope.

Five CSV exports cover all enabled cases: results, governors, checks, calculation
traces, and P–M points. The results table and CSV also give Vr,max and which term
governs the diagonal Vr, vm, both S304:24 routes (simplified and general), Av,min,
the horizontal Av required at the entered spacing, Vr without horizontal steel,
the dowel area required for sliding (none between courses of an unreinforced wall),
the steel developed across the sliding plane and the computed Auc. Case reports include edition, section, basis, signed
actions, factors, direction, self-weight treatment, source provenance and input
fingerprint. Traces include each exact WallInput used by the engine. P–M CSV
points describe sampled curves, while design resistance uses direct equilibrium.
Each P–M point carries the case ID, edition and input fingerprint; the other case
data are in the results CSV under the same three keys.
Data are retained within the Streamlit session, not saved as a persistent project;
download the reports before ending the session.

## Python API

```python
from in_plane_engine import WallInput, wall_self_weight
from load_combinations import Action, NBC2025_COMBINATIONS, generate_load_cases, check_load_cases
from nbc_load_sets import LoadConditions

wall = WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
conditions = LoadConditions(importance_category="Normal", uls_specified=True, occupancy="ordinary",
                            roof_live_load="included_in_L", parking_deck="none")
cases = generate_load_cases(
    {"D": Action(150, 0, 0), "L": Action(60, 0, 0), "S": Action(), "W": Action(-30, 400, 80),
     "E": Action(), "H": Action()},
    NBC2025_COMBINATIONS(conditions),
    self_weight=wall_self_weight(wall),
    conditions=conditions,
    section="Base",
    load_basis="Project analysis; NBC 2025 Table 4.1.3.2.-A",
)
batch = check_load_cases(wall, cases)
for row in batch.governing:
    print(row.edition, row.check, row.case_ids, row.utilization)
```

For the legacy set pass `LEGACY_COMBINATIONS("ordinary")` or `LEGACY_COMBINATIONS("storage")`
and no conditions; there is no default occupancy.

Direct callers construct `LoadCase` objects. Optional `CaseSupplement` values are
keyed by case ID and reviewed with `review_supplement(wall, case, supplement)`;
`LinkedOOP` values are keyed by edition. The batch API replaces case-dependent
fields on the shared WallInput: P/M/V, the case Pd and its basis, uncracked fraction
and its confirmation, joint demand, and OOP fields belong to the case/supplement. The
earthquake flag is a label of the `LoadCase` only. `calculate_wall(WallInput)`
remains available with unchanged numerical behavior. Added engine metadata
identifies check categories and selected/alternate curve methods.

`generate_load_cases` refuses a non-zero contribution (including a NaN or a
`stack_v`-only action) that no enabled row of the supplied set applies: every
row is then returned as an invalid `LoadCase` whose error names the omitted
contribution (for example "The Other contribution is non-zero but no enabled
row of the custom set applies it."), so `check_load_cases` reports INVALID and
`all_ip_pass` is False. The optional `set_name` names the set in that message;
by default it is inferred from the row tags ("NBC 2025", "legacy reference"
or "custom"), the wording of the native UI.
