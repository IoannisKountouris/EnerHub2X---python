"""
main.py — set up and run EnerHub2X studies from one place.

Edit SETTINGS (shared by all runs) and RUNS (one entry per case; each entry
only lists what differs from SETTINGS), then run:

    python main.py

Every run writes to results/<run_name>/ (Results.xlsx, Inputs.xlsx, plots/).
With several runs and COMPARE = True, comparison figures go to
results/<COMPARISON_NAME>/.

All option names are the fields of src/config.py (ModelConfig); a misspelt
name stops the script with an error. The command-line interface
(python -m src.model_run --help) still works as before.
"""

from pathlib import Path

from src.config import ModelConfig
from src.model_run import run_model, run_folder_name
from src.utils.plot_results import make_plots


# ======================================================================
# Shared settings (apply to every run unless a run overrides them)
# ======================================================================
SETTINGS = dict(
    # --- Input data ---------------------------------------------------
    data_file="scenarios/Data_Baseline.xlsx",   # operation workbook (incl. optional 'Policy' sheet)
    invest_file=None,                           # investment workbook ('InvestData' sheet), used with investment=True

    # --- Model mode ---------------------------------------------------
    investment=False,           # False = dispatch (fixed capacities); True = capacity expansion for techs with Invest=1
    objective="auto",           # 'auto' (cost with investment, profit without) | 'profit' | 'cost'
    cost_with_revenue=False,    # cost objective: subtract sales revenue
    formulation="milp",         # 'milp' = unit commitment | 'lp' = continuous operation (faster)

    # --- Demand contract ----------------------------------------------
    demand_target=True,         # enforce the DemandTarget sheet
    target_period="week",       # 'hour' | 'day' | 'week' | 'month' | 'year' (rows in DemandTarget must match)

    # --- RFNBO policy (None = take the value from the 'Policy' sheet) ---
    rfnbo_gamma=None,           # Eq. 23: grid purchases <= gamma * electricity use (0 = islanded); a number switches it on
    rfnbo_ghg=None,             # Eq. 24: True/False switches the hourly GHG cap on/off
    grid_emission_factor=None,  # tCO2/MWh
    grid_re_share=None,         # 0..1
    h2_ghg_limit=None,          # tCO2/t H2

    # --- Other operation settings -------------------------------------
    green_electricity=False,    # only buy grid electricity below 20 EUR/MWh
    electricity_mandate=1.0,    # grid import <= ratio * electricity use, each hour
    el_prod_to_grid=1.0,        # grid export <= ratio * electricity production, each hour
    penalty=1e9,                # penalty on slack variables
    sensitivity=False,          # apply sensitivity overrides (src/model/sensitivities.py)

    # --- Strategic CO2 market (not combinable with investment) ---------
    strategic=False,
    co2_market_price=150.0,

    # --- Horizon --------------------------------------------------------
    test_mode=False,            # True = only the first n_test hours (quick tests)
    n_test=168,
)

# ======================================================================
# Runs: one dict per case, only the settings that differ from SETTINGS.
# 'run_name' (optional) names the results folder.
# ======================================================================
RUNS = [
    dict(run_name="Baseline"),

    # Examples — uncomment / adapt:
    # dict(run_name="Baseline_islanded", rfnbo_gamma=0.0),
    # dict(run_name="Skive_investment_LP", investment=True, formulation="lp",
    #      invest_file="inputs/Investment_Skive.xlsx"),
    # dict(run_name="Skive_investment_yearly", investment=True, formulation="lp",
    #      invest_file="inputs/Investment_Skive.xlsx",
    #      data_file="scenarios/Data_YearlyTarget.xlsx", target_period="year"),
]

PLOT = True                     # figures for each run (results/<run>/plots)
COMPARE = True                  # comparison figures when there is more than one run
COMPARISON_NAME = "comparison"  # results/<COMPARISON_NAME>/


# ======================================================================
def run_all(settings=SETTINGS, runs=RUNS, plot=PLOT, compare=COMPARE, comparison_name=COMPARISON_NAME):
    folders = []
    for i, overrides in enumerate(runs, 1):
        opts = {**settings, **overrides}
        run_name = opts.pop("run_name", None)
        cfg = ModelConfig(**opts)

        scenario = Path(cfg.data_file).stem.removeprefix("Data_")
        run_dir = Path("results") / run_folder_name(cfg, scenario, run_name)
        print(f"\n######## Run {i}/{len(runs)}: {run_dir.name} ########\n")

        run_model(cfg, scenario_name=scenario, run_dir=run_dir)
        folders.append(run_dir)
        if plot and (run_dir / "Results.xlsx").is_file():
            make_plots([run_dir])

    done = [f for f in folders if (f / "Results.xlsx").is_file()]
    if compare and len(done) > 1:
        make_plots(done, out=Path("results") / comparison_name)
    return folders


if __name__ == "__main__":
    run_all()
