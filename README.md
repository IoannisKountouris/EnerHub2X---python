# EnerHub2X

EnerHub2X is a Python/Pyomo model of **multi-carrier energy hubs** (Power-to-X, industrial symbiosis, hydrogen and
e-fuel production). For any hub described in an Excel workbook it can

- **dispatch** an existing plant: optimal hourly operation with fixed capacities, or
- **plan capacity**: choose the capacities of selected technologies together with their hourly operation
  (generation expansion), minimising the cost of meeting a fuel delivery contract.

The formulation follows Kountouris et al., *Renewable hydrogen and ammonia production: Location-specific
considerations and competitive market dynamics in Europe*, Applied Energy 397 (2025) 126168, and the original
GAMS implementation of EnerHub2X by Ioannis Kountouris. The model is solved with **Gurobi**.

## What the model does

- Hourly operation over a full year (or a shorter test horizon) with perfect foresight
- Any set of areas, carriers and technologies, defined in Excel (no code changes for a new hub)
- Conversion technologies with fixed input/output ratios (Carriermix), storage with charge/discharge limits
- Unit commitment for flexible PtX units: minimum load, ramping, start-up costs (MILP), or a faster LP variant
- Trade with external markets (price taker), interconnector limits, hourly grid import/export limits
- Fuel delivery contracts per hour, day, week, month or year
- Optional capacity expansion with annualised CAPEX, fixed O&M, lifetime and WACC per technology
- Optional RFNBO / Delegated-Act rules: islanded operation (grid share γ) and the hydrogen GHG-intensity cap
- Shadow prices of every carrier balance and of the delivery contract
- KPIs and figures: levelised cost (LCoX) decomposition, electricity sourcing, emissions, capacities, duration curves

## Example hub: GreenLab Skive

`scenarios/Data_Baseline.xlsx` describes the GreenLab Skive Power-to-Methanol hub (Denmark, DK1) and is the worked
example for building a hub: wind, solar and a battery; two electrolysers; methanol synthesis; a biogas plant
whose upgrading unit supplies biogenic CO₂ (liquefaction, storage, compression); hydrogen storage; a natural-gas
boiler for process heat; trade with the DK1 grid; and a contract of 8,000 t methanol per year in 52 weekly
deliveries. The other workbooks in `scenarios/` are variants of the same site.

To model another hub, copy this workbook and change its sheets:

| Sheet | Content |
|---|---|
| `TechsIncluded`, `AllTechs` | Technologies in the hub |
| `Location`, `Flowset` | Areas, which technology sits where, and carrier flows between areas |
| `Carriermix` | Inputs and outputs of each technology per unit of output |
| `Techdata` | Capacity, minimum load, ramp rate, storage volume, variable O&M, start-up cost; optional `MustRun` (1 = output fixed at capacity × profile every hour) |
| `Profile` | Hourly availability (e.g. wind and solar capacity factors) |
| `Price`, `ElSpot` | Hourly buy and sell prices of external markets |
| `InterconnectorCapacity` | Hourly import/export limits |
| `DemandHourly`, `DemandTarget` | Hourly demands and the delivery contract |
| `Policy` (optional) | RFNBO rules and emission factors (template in `templates/`) |

Investment data (costs, lifetimes, capacity limits) lives in a separate workbook (see below).

### Power purchase agreements (PPAs) as technologies

A PPA is modelled as a technology that turns a free carrier into electricity, priced through `VariableOmcost`.
Example: `scenarios/Data_Baseline_PPA.xlsx` (Skive + a 5 MW baseload PPA at 81 €/MWh):

| Sheet | Entry |
|---|---|
| `TechsIncluded`, `AllTechs`, `Location` | `PPA_Baseload` at the hub area |
| `Carriermix` | Input `Import.PPA` = 1 (a new free carrier), output `Export.Electricity` = 1 |
| `Flowset` | `DK1 → Skive` for `PPA` (the free carrier enters like `Wind` and `Solar`) |
| `Techdata` | `Capacity` = contract MW, `VariableOmcost` = PPA price (€/MWh) |
| `Profile` | 1 every hour (baseload) or a wind/solar profile (pay-as-produced) |

- **Take-or-pay / financial PPA** (always receive and pay for the contract volume): set `MustRun` = 1. Each hour the
  model decides whether to use the energy in the hub or sell it back at the day-ahead price.
- **Flexible PPA** (pay only for what is taken, as assumed in the paper): leave `MustRun` empty.
- **Optimal contract size**: make the PPA technology investable in the investment workbook.
- PPA electricity counts as on-site renewable electricity (zero emissions in the RFNBO GHG rule). Leave the PPA
  technology out of `TechsIncluded` for islanded runs (`rfnbo_gamma` = 0 only limits grid purchases).

Network tariffs can be modelled the same way: buy a separate grid-electricity carrier at the grid area and convert
it to `Electricity` at the hub with a `GridConnection` technology whose `VariableOmcost` is the tariff (€/MWh); a
capacity charge (€/MW·year) is its `CapexCapacity` with `Lifetime` = 1 and `WACC` = 0 in the investment workbook.

## Workflow

1. **Inputs**: an operation workbook per hub/scenario (`scenarios/`) and, for capacity planning, an investment workbook.
2. **Build**: sets → parameters → variables → constraints → objective (`src/model/`).
3. **Solve**: MILP (or LP) with Gurobi.
4. **Prices**: binaries (and invested capacities) are fixed and the model is re-solved as an LP for the duals.
5. **Export**: everything for the run goes to `results/<run_name>/`; figures with `--plot`.

## Model Architecture

```
main.py                      study set-up: settings + list of runs (entry point)
src/
  config.py                  every model option (ModelConfig)
  model_run.py               build → solve → dual re-solve → export; CLI: python -m src.model_run
  data/                      Excel loading and preprocessing
  model/                     sets, parameters, variables, constraints, objective, investment layer
  utils/                     exports, KPIs, plots (python -m src.utils.plot_results), diagnostics
scenarios/                   operation workbooks (Skive example + variants)
templates/                   Investment and Policy workbook templates
results/                     one folder per run
```

## Software Requirements

- Python 3.10 or newer
- Gurobi Optimiser with a valid licence
- Python dependencies listed in requirements.txt

## Installation

```
pip install -r requirements.txt
```

## Running the model from main.py (recommended)

Edit the `SETTINGS` block (shared by all runs) and the `RUNS` list (one entry per case, only the settings
that differ) in `main.py`, then:

```
python main.py
```

Each run writes to `results/<run_name>/`; with several runs a comparison set of figures is written to
`results/comparison/`. Option names are the fields of `src/config.py`.

## Running the model from the terminal

```
python -m src.model_run                          # dispatch of scenarios/Data_Baseline.xlsx
python -m src.model_run --data_file scenarios/Data_H2Sales.xlsx
python -m src.model_run --multiple_scenarios     # every workbook in scenarios/
python -m src.model_run --test --n-test 336      # first two weeks only
python -m src.model_run --help                   # all options
```

## Investment layer (optional)

With `--investment`, capacities of selected technologies become decision variables
(generation expansion), following Kountouris et al., *Applied Energy* 397 (2025) 126168, Sec. 2.
Without the flag the model is the dispatch model, unchanged.

```
python -m src.model_run --investment --invest_file templates/Investment_template.xlsx                     # MILP
python -m src.model_run --investment --invest_file templates/Investment_template.xlsx --formulation lp    # LP (faster)
```

### Objective

| `--objective` | Objective |
|---|---|
| `profit` | Maximise sales revenue − costs (dispatch default) |
| `cost` | Minimise total cost of meeting the demand targets (paper Eq. 1): annualised CAPEX + fixed O&M + fuel purchases + variable O&M + start-ups. Sales revenue is left out unless `--cost_with_revenue` |
| `auto` (default) | `cost` with `--investment`, otherwise `profit` |

The cost objective is solved as maximise(−cost), so shadow prices keep the same sign convention as the profit model.
In cost mode the `ObjDecomp` sheet adds `TotalCost` and a levelised cost per demand-target fuel
(total cost / production; only **new** capacity carries CAPEX — existing assets are treated as sunk).

### Demand delivery contract

The `DemandTarget` sheet holds the contracted volume per delivery period (`Target1`…`TargetN`, paper Eq. 22).
Choose the period with `--target_period`; the number of rows must match:

| `--target_period` | Rows |
|---|---|
| `hour` | 8760 |
| `day` | 365 |
| `week` (default) | 52 |
| `month` | 12 (calendar months) |
| `year` | 1 |

### Investment data (separate workbook)

Technology investment data lives in its own workbook (`--invest_file`), so any operation scenario can be combined
with any cost set. Template: [`templates/Investment_template.xlsx`](templates/Investment_template.xlsx).
Without `--invest_file`, an `InvestData` sheet in the scenario workbook is used instead.
The `InvestData` sheet has one row per technology:

| Column | Meaning |
|---|---|
| `tech` | Technology name (as in `TechsIncluded`) |
| `Invest` | 1 = capacity is a decision variable |
| `MaxCapacity` | Total capacity limit (existing + new), Techdata output units; storage: volume. **Required** for unit-commitment techs (it is the big-M) |
| `CapexCapacity` | € per unit of output capacity (storage: € per unit of power) |
| `CapexVolume` | € per unit of storage volume |
| `FixedOM` | Fixed O&M as a fraction of CAPEX per year (0.02 = 2 %) |
| `Lifetime` | Years |
| `WACC` | Discount rate as a fraction (0.07 = 7 %) |
| `StorageRatio` | K: storage volume = K × power (hours). Default 1, which is how existing storage is modelled |
| `IsStorage` | 1 = storage technology that has no existing volume |

Notes:
- Annualised costs are scaled by `hours modelled / 8760`, so `--test` runs invest consistently.
- `Online × capacity` is linearised exactly (McCormick, M = `MaxCapacity`). Invested storage has no charge binary;
  a small cycling cost (`--storage_cycle_cost`, default 0.01 €/unit) prevents simultaneous charge and discharge.
- `--formulation lp` drops unit commitment (minimum load, ramping, start-ups) and storage binaries for all technologies.
- Duals are computed with the invested capacities fixed (short-run prices). Use `--duals_free_capacity` for long-run prices.
- With `--objective profit` and grid sales allowed, merchant generation may expand up to `MaxCapacity`;
  the cost objective (default with `--investment`) does not have this behaviour.

## RFNBO policy constraints (optional)

Paper Eqs. 23–24. The settings belong to the operation data: a `Policy` sheet in the scenario workbook
(template: [`templates/Policy_template.xlsx`](templates/Policy_template.xlsx) — copy the sheet into the scenario file in Excel).
Both constraints are off unless switched on there (`rfnbo_grid_share_active`, `rfnbo_ghg_active` = 1) or on the
command line. Command-line values override the sheet:

```
python -m src.model_run --rfnbo_gamma 0                  # islanded: no grid electricity (Eq. 23)
python -m src.model_run --rfnbo_gamma 0.3                # grid purchases ≤ 30 % of electricity use over the year
python -m src.model_run --rfnbo_ghg --grid_emission_factor 0.15 --grid_re_share 0.77 --h2_ghg_limit 3.38
```

| `Policy` sheet parameter | Meaning (default) |
|---|---|
| `rfnbo_grid_share_active` | 1 = Eq. 23 on (0) |
| `rfnbo_gamma` | Eq. 23: annual grid purchases ≤ γ × electricity use; 0 = islanded (0) |
| `rfnbo_ghg_active` | 1 = Eq. 24 on (0) |
| `grid_area` | Area where grid electricity is bought (DK1) |
| `grid_emission_factor` | tCO₂/MWh of grid electricity, average intensity, applied to the full grid volume (0) |
| `grid_re_share` | Renewable share of the grid mix (RED Art. 27(3), year n−2), 0..1: the share of grid electricity that counts as renewable (RFNBO volume); it does **not** reduce emissions (0) |
| `h2_ghg_limit` | tCO₂ per t H₂ (3.38) |
| `h2_fuel` | Fuel name of electrolytic hydrogen (H2) |

Eq. 24 caps, every hour, the emissions of **all** grid electricity (grid volume × `grid_emission_factor`) at
`h2_ghg_limit` (tCO₂/t H₂) times the hydrogen produced in that hour. All grid electricity is attributed to hydrogen,
as in the paper. Unlike the paper's Eq. 24, the renewable share does not reduce the emissions: with an average grid
emission factor, `(1 − RE share)` would count the renewables twice; the renewable share only determines how much of
the fuel counts as RFNBO. Excluding the non-renewable share of grid-based hydrogen from a renewable-fuel target is not
modelled yet.

## Input Data

All model inputs are provided via a single Excel workbook, including:
- Technology definitions and locations
- Carrier mixes and efficiencies
- Capacities, ramp rates, and startup costs
- Hourly demand profiles
- Import and export prices
- Interconnector capacities

## Output Data

After a successful run, the model exports:
- Hourly operational results
- Aggregated technology and area summaries
- Energy flows between areas
- Market transactions
- Shadow prices: `Prices` (hourly, every area.carrier balance) and `Duals` (delivery contract per period)
- A full export of the inputs considered in the run

Each run writes everything to its own folder, `results/<run_name>/`:

```
results/
  Baseline/                       # scenario name
    Results.xlsx                  # detailed results + KPI sheets (below)
    Inputs.xlsx                   # all sets and parameters used
    plots/                        # with --plot, or src/utils/plot_results.py
  Baseline_inv_lp_test336/        # tags: inv, lp, cost/profit (non-default), test<N>
```

Use `--run_name` to choose the folder name. `Results.xlsx` also holds tidy KPI sheets used for plotting:

| Sheet | Content |
|---|---|
| `Summary` | Run settings and totals: total cost, revenue, production and LCOX per target fuel, emissions, H₂ GHG intensity |
| `LCOX` | Cost components (EUR over the horizon, and per unit of each target fuel): CAPEX+FOM of new capacity per tech, purchases per fuel, variable O&M per tech, start-ups/cycling, revenue |
| `Emissions` | Emissions of purchased fuels. Grid electricity uses `grid_emission_factor`; other fuels use `emission_factor_<Fuel>` rows in the `Policy` sheet (e.g. `emission_factor_NatGas`) |
| `ElectricitySourcing` | Electricity by source: on-site generators, grid renewable / non-renewable (split by `grid_re_share`) |

Emissions and the H₂ GHG intensity use the full grid volume × `grid_emission_factor`; `grid_re_share` only splits
grid electricity into renewable / non-renewable volume (RFNBO accounting).

## Plotting

`src/utils/plot_results.py` makes paper-style figures from one or more run folders:

```
python -m src.model_run --plot                                        # plots for this run
python -m src.utils.plot_results results/Baseline                           # -> results/Baseline/plots/
python -m src.utils.plot_results results/A results/B --out results/compare  # side-by-side comparison
python -m src.utils.plot_results --all                                      # every run in results/
```

| Figure | Content (paper reference) |
|---|---|
| `lcox_<fuel>.png` | LCoX decomposition by component, one bar per run (Figs. 2, 4, 7) |
| `electricity_sourcing.png` | Share of electricity by source, with H₂ GHG intensity (Fig. 8) |
| `emissions.png` | Emissions by purchased fuel, total and per unit of product |
| `capacity.png` | Existing vs new capacity per technology, investment runs (Tables 4–5) |
| `duration_curves_<run>.png` | Product, H₂, wind, solar and battery output ordered by H₂ production (Fig. 3) |
| `cashflows_<run>.png` | Revenues by origin (sales allocated hourly to the producing technologies) and costs by item |

## Infeasibility Handling

If the model is infeasible, the framework can:
- Compute an Irreducible Infeasible Set (IIS)
- Export the IIS for inspection in Gurobi
- Report the largest constraint violations

## Applications

- Power-to-X system analysis
- Industrial energy hubs
- CO₂ capture, utilization, and storage systems
- Capacity planning of PtX hubs (greenfield or expansion)
- Energy market participation studies
- Location and policy comparisons (RFNBO rules, financing, prices)
