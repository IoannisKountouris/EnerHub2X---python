# EnerHub2X-Pricing

EnerHub2X-Pricing is a Python/Pyomo implementation of a MILP optimisation model for system analysis of integrated energy hubs. The model **optimises hourly operation** of the hub across multiple energy carriers, including electricity, hydrogen, CO₂, and synthetic fuels.

The original formulation of this model was developed by **Ioannis Kountouris** in **GAMS** for the analysis of energy hubs and Power-to-X systems. EnerHub2X-Pricing is an implementation in Python, extended to include fair-price mechanisms for CO₂ based on shadow prices.

The model is solved using the **Gurobi** optimiser and uses Excel-based inputs to ensure transparency, traceability, and reproducibility.

This repository includes:
- A **Python/Pyomo re-implementation** of the original GAMS model
- Structural refactoring for modularity and maintainability
- Extended diagnostics and export functionality
- A dedicated emphasis on carbon pricing and marginal value analysis

The mathematical structure and modelling philosophy closely follow the original GAMS formulation, while extending it to support pricing‑oriented studies and modern Python workflows.

## What can the model do?

The model solves a profit-maximisation problem to **determine optimal production, storage, conversion, and trading decisions** for an integrated energy hub under technical, economic, and policy constraints.

Specifically, the model can:

- Maximize total system profit
- Optimize hourly dispatch across multiple energy carriers (electricity, hydrogen, CO₂, methanol, heat, etc.)
- Respect technical and operational constraints such as capacity, ramping, and storage limits
- Represent unit commitment and startup costs
- Model storage dynamics with explicit charge/discharge decisions
- Enforce demand targets and policy‑driven constraints
- Compute shadow prices for multiple energy constraints
- Diagnose infeasibilities using automatic IIS extraction

## Model Scope and Assumptions

- Hourly time resolution (typically one full year)
- Fixed or exogenously defined capacities by default; optional endogenous capacity expansion (see [Investment layer](#investment-layer-optional))
- Centralised optimisation of a single energy hub
- Perfect foresight over the modelled time horizon
- Linear and mixed‑integer linear constraints
- Internal energy and material balances fully enforced

## Energy Carriers and Technologies

### Energy and Material Carriers
- Electricity
- Hydrogen
- CO₂
- Methanol
- Heat
- Biogas
- Biomethane

### Conversion Technologies
- Electrolysis (hydrogen production)
- CO₂ hydrogenation (e‑methanol)
- Biogas
- Biogas Upgrade (CO₂ source)
- Compression and conversion units

### Storage Technologies
- Electrical storage (battery)
- Hydrogen storage
- CO₂ storage

Technologies and carrier links are defined explicitly via Excel input data (Carriermix).

## External Markets and Carbon Pricing

The hub behaves as a **price taker** with respect to external markets. Prices and availability of external resources are exogenously defined.

External market inputs include:
- Electricity import and export prices (Day-ahead market)
- Natural gas seasonal prices
- E-fuel selling prices
- Interconnector capacities
- Policy‑driven price filters (e.g. green electricity constraints)

Carbon pricing enters the optimisation directly through:
- CO₂ balance constraints
- Shadow prices on CO₂‑related constraints

## Workflow

1. **Input preparation**  
   All model inputs are provided via a single Excel file, including technologies, prices, demands, and time series.
   
   By default, the model uses the baseline scenario located in:
   
   scenarios/Data_Baseline.xlsx
   
   This default is defined in `config.py` as:
   DEFAULT_DATA_FILE = os.path.join(os.getcwd(), "scenarios", "Data_Baseline.xlsx")

3. **Model build**  
   The Pyomo model is assembled modularly: sets → parameters → variables → constraints → objective.

4. **MIP solve**  
   The mixed‑integer problem is solved using Gurobi.

5. **LP re‑solve for pricing**  
   Integer variables are fixed, and the model is re‑solved as a linear program to extract dual values.

6. **Export and diagnostics**  
   Result and input files are exported to the "results" folder in Excel format.

## Model Architecture

```
main.py                      study set-up: settings + list of runs (entry point)
src/
  config.py                  every model option (ModelConfig)
  model_run.py               build → solve → dual re-solve → export; CLI: python -m src.model_run
  data/                      Excel loading, preprocessing, sensitivity cases
  model/                     sets, parameters, variables, constraints, objective, investment layer
  strategic/                 strategic CO2 market loop
  utils/                     exports, KPIs, plots (python -m src.utils.plot_results), diagnostics
scenarios/                   operation workbooks (one per scenario)
templates/                   Investment and Policy workbook templates
results/                     one folder per run (+ Scenario_Analysis.xlsx from scripts/)
scripts/                     cross-scenario comparison scripts (run from the project root)
notebooks/                   analysis notebooks
```

## Software Requirements

- Python 3.10 or newer
- Gurobi Optimiser with a valid license (Any open-source solver can also work)
- Python dependencies listed in requirements.txt

## Installation

Install Python dependencies using:

pip install -r requirements.txt

## Running the model from main.py (recommended)

Edit the `SETTINGS` block (shared by all runs) and the `RUNS` list (one entry per case, only the settings
that differ) in `main.py`, then:

```
python main.py
```

Each run writes to `results/<run_name>/`; with several runs a comparison set of figures is written to
`results/comparison/`. Option names are the fields of `src/config.py`.

## Running the model (via terminal)

### Single-scenario run (default)

Running the model without specifying a data file executes the default baseline scenario:

python -m src.model_run

### Multiple-scenario run
The model can be run in multi-scenario mode by iterating over all Excel files found in the `scenarios/` directory.

python -m src.model_run --multiple_scenarios true

In this mode, each Excel file in `scenarios/` is treated as an independent scenario and solved sequentially.

Optional flags allow:
- Short horizon test runs
- Penalty tuning for slack variables
- Enabling or disabling demand targets
- Electricity import/export mandates
- Sensitivity case execution
- Running multiple scenarios by iterating over all Excel files in the `scenarios/` folder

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
- The strategic CO₂ loop does not support `--investment` yet.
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
| `grid_emission_factor` | tCO₂/MWh of grid electricity (0) |
| `grid_re_share` | Renewable share of the grid mix, 0..1 (0) |
| `h2_ghg_limit` | tCO₂ per t H₂ (3.38) |
| `h2_fuel` | Fuel name of electrolytic hydrogen (H2) |

Eq. 24 caps, every hour, the emissions of the non-renewable share of grid electricity at
`h2_ghg_limit` (tCO₂/t H₂) times the hydrogen produced in that hour (Eq. 24). All grid electricity is
attributed to hydrogen, as in the paper. PPAs and the exclusion of non-renewable H₂ from the target are not modelled yet.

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
- Dual values (shadow prices) for selected constraints
- A full export of the inputs considered in the run

Each run writes everything to its own folder, `results/<run_name>/`:

```
results/
  Baseline/                       # scenario name
    Results.xlsx                  # detailed results + KPI sheets (below)
    Inputs.xlsx                   # all sets and parameters used
    CO2_wedge_check.csv, trace_co2liq_price.csv
    plots/                        # with --plot, or src/utils/plot_results.py
  Baseline_inv_lp_test336/        # tags: strategic, inv, lp, cost/profit (non-default), test<N>
```

Use `--run_name` to choose the folder name. `Results.xlsx` also holds tidy KPI sheets used for plotting:

| Sheet | Content |
|---|---|
| `Summary` | Run settings and totals: total cost, revenue, production and LCOX per target fuel, emissions, H₂ GHG intensity |
| `LCOX` | Cost components (EUR over the horizon, and per unit of each target fuel): CAPEX+FOM of new capacity per tech, purchases per fuel, variable O&M per tech, start-ups/cycling, revenue |
| `Emissions` | Emissions of purchased fuels. Grid electricity uses `grid_emission_factor`; other fuels use `emission_factor_<Fuel>` rows in the `Policy` sheet (e.g. `emission_factor_NatGas`) |
| `ElectricitySourcing` | Electricity by source: on-site generators, grid renewable / non-renewable (split by `grid_re_share`) |

Total emissions use the full grid factor; the H₂ GHG intensity uses only the non-renewable share (Eq. 24 basis).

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

## Infeasibility Handling

If the model is infeasible, the framework can:
- Compute an Irreducible Infeasible Set (IIS)
- Export the IIS for inspection in Gurobi
- Report the largest constraint violations

## Applications

- Power-to-X system analysis
- Industrial energy hubs
- CO₂ capture, utilization, and storage systems
- Energy market participation studies
- Carbon pricing and policy impact assessment
