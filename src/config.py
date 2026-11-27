# src/config.py
from dataclasses import dataclass
import os

DEFAULT_DATA_FILE = os.path.join(os.getcwd(), "scenarios", "Data_Baseline.xlsx")

@dataclass
class ModelConfig:
    test_mode:              bool    = False     # run a short “N_test” horizon?
    n_test:                 int     = 168       # number of hours in test mode
    penalty:                float   = 10**9     # slack‐penalty in objective
    demand_target:          bool    = True
    sensitivity:            bool    = False
    green_electricity:      bool    = False
    electricity_mandate:    float   = 1.0       # it's the ratio of electricity imported/electricity used in EH (limits grid imports)
    el_prod_to_grid:        float   = 1.0       # it's the ratio of electricity exported/electricity produced in EH (limits grid exports)
    data_file:              str     = DEFAULT_DATA_FILE
    strategic:              bool    = False     # run strategic operation model
    co2_label:              str     = 'CO2_Liq' # fuel name used in the strategic operation model
    co2_market_price:       float   = 150.0     # CO2 market price in strategic model

    # ------------------------------------------------------------------
    # Investment (generation expansion) layer — off by default.
    # Requires an 'InvestData' sheet in the scenario workbook.
    # ------------------------------------------------------------------
    investment:             bool    = False     # endogenous capacity expansion for techs with Invest=1
    formulation:            str     = 'milp'    # 'milp' = unit commitment (binaries); 'lp' = continuous operation (paper's LP variant)
    fix_capacity_for_duals: bool    = True      # LP re-solve for duals with capacities fixed (short-run prices)
    storage_cycle_cost:     float   = 0.01      # €/unit charged and discharged, for invested storage without a charge binary
    hours_per_year:         int     = 8760      # scales annualised investment costs to the modelled horizon

    # ------------------------------------------------------------------
    # RFNBO / Delegated-Act policy constraints — off by default.
    # ------------------------------------------------------------------
    rfnbo_gamma:            float   = None      # Eq. 23: annual grid purchases <= gamma * electricity use (0 = islanded); None = off
    rfnbo_ghg:              bool    = False     # Eq. 24: hourly GHG intensity cap on H2 from grid electricity
    grid_area:              str     = 'DK1'     # area where grid electricity is bought
    grid_emission_factor:   float   = 0.0       # tCO2 per MWh of grid electricity
    grid_re_share:          float   = 0.0       # renewable share of the grid mix (RED Art. 27(3)), 0..1
    h2_ghg_limit:           float   = 3.38      # tCO2 per t H2 allowed (Delegated Act, 70 % saving)
    h2_fuel:                str     = 'H2'      # fuel name of electrolytic hydrogen

    @property
    def data_dir(self) -> str:
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
        return os.path.join(root, self.data_file)
