# src/model/builder.py

from pyomo.environ import ConcreteModel
from src.config import ModelConfig
from src.data.loader import load_data
from src.data.preprocess import scale_tech_parameters, slice_time_series
from src.model.sets import define_sets
from src.model.parameters import define_params
from src.model.variables import define_variables
from src.model.constraints import add_constraints
from src.model.objective import define_objective


def build_model(cfg: ModelConfig) -> ConcreteModel:
    """
    Build the Pyomo model of the energy hub described by cfg.data_file.

    Dispatch (fixed capacities) by default; capacity expansion with
    cfg.investment. See src/config.py for every option.
    """
    # 1) Load raw data
    data, tech_df = load_data(cfg)

    # 2) Preprocess technology parameters (scaling capacity, minima, ramp rates)
    data, tech_df = scale_tech_parameters(data, tech_df)

    # 3) Optionally slice time-series for test-mode runs
    if cfg.test_mode:
        data = slice_time_series(data, cfg.n_test)

    print("\nAll data loaded.\n")

    # 4) Assemble the model
    model = ConcreteModel()

    if cfg.demand_target:
        print("Running with demand targets (DemandTarget sheet) ...\n")
    else:
        print("Demand targets switched off (demand_target=False) ...\n")

    # Hourly grid limits (0 = off)
    model.ElectricityMandate = cfg.electricity_mandate
    if model.ElectricityMandate:
        print(f"Running with an electricity mandate of {model.ElectricityMandate*100}% ...\n")
    model.ElProdToGrid = cfg.el_prod_to_grid
    if model.ElProdToGrid:
        print(f"Running with grid export to production ratio of {model.ElProdToGrid*100}% ...\n")

    # Formulation / investment layer
    model.Formulation = cfg.formulation
    if cfg.formulation not in ('milp', 'lp'):
        raise ValueError(f"formulation must be 'milp' or 'lp', got {cfg.formulation!r}")
    if cfg.formulation == 'lp':
        print("Running the LP formulation (no unit commitment, no storage binaries) ...\n")
    if cfg.investment:
        print("Running with endogenous investment (generation expansion) ...\n")

    define_sets(model, data)
    define_params(model, data, tech_df, cfg)
    define_variables(model)
    add_constraints(model, cfg=cfg)
    define_objective(model, cfg=cfg)

    return model
