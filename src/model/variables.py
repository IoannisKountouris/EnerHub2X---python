# src/model/variables.py

from pyomo.environ import Var, NonNegativeReals, Binary, Reals, UnitInterval
from src.model.investment import define_invest_variables, is_lp

def define_variables(model):
    """
    Declare all Pyomo Variables for the model:
      - Fueluse, Fuelusetotal, Generation, Volume, Flow
      - Buy, Sale, SlackDemandImport, SlackDemandExport
      - Startcost, Online, Charge
      - Profit
    """
    model.Fueluse           = Var(model.f_in,       model.T, domain=NonNegativeReals)
    model.Fuelusetotal      = Var(model.G,          model.T, domain=NonNegativeReals)
    model.Generation        = Var(model.f_out,      model.T, domain=NonNegativeReals)
    model.Volume            = Var(model.G_s,        model.T, domain=NonNegativeReals)
    model.Flow              = Var(model.flowset,    model.T, domain=NonNegativeReals)
    model.Buy               = Var(model.buyE,       model.T, domain=NonNegativeReals)
    model.Sale              = Var(model.saleE,      model.T, domain=NonNegativeReals)
    model.SlackDemandImport = Var(model.DemandSet,           domain=NonNegativeReals)
    model.SlackDemandExport = Var(model.DemandSet,           domain=NonNegativeReals)
    model.Startcost         = Var(model.G,          model.T, domain=NonNegativeReals)
    # In the LP formulation the on/off and charge variables are not used by any
    # constraint; make them continuous so the solver sees a pure LP.
    binary = UnitInterval if is_lp(model) else Binary
    model.Online            = Var(model.G,          model.T, domain=binary)
    model.Charge            = Var(model.G_s,        model.T, domain=binary)
    model.SlackTarget       = Var(model.DemandFuel,          domain=NonNegativeReals)

    # Investment layer: CapNew, OnCap (only created in investment mode)
    define_invest_variables(model)