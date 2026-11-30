# src/model/investment.py
"""
Investment (generation expansion) layer and RFNBO policy constraints.

Formulation follows Kountouris et al., Applied Energy 397 (2025) 126168, Sec. 2,
adapted to this code base:

* Capacity of g ∈ G_inv is  cap_out[g] = original_capacity[g] + CapNew[g]
  (existing + new, in the Techdata output units; storage: volume units).
  Fuel-use capacity is  sum_in[g] * cap_out[g]  — the same scaling that
  preprocess.scale_tech_parameters applies to fixed capacities.
* Unit-commitment products Online[g,t] * cap_out[g] (paper Eqs. 10, 13, 14) are
  linearised exactly with OnCap[g,t] = Online * cap_out (McCormick, M = MaxCapacity).
  This is equivalent to the paper's Eqs. 25–36 with one auxiliary variable.
* Invested storage has volume CapNew and power CapNew / K (paper Eq. 18) and no
  charge binary (paper, following Garifi et al.); a small cycling cost avoids
  simultaneous charge/discharge.
* With formulation == 'lp', unit-commitment constraints are dropped for all techs
  and storage has no charge binary (the paper's LP variant).

Outside investment mode none of these components are created and the model is
identical to the dispatch model.
"""

from pyomo.environ import Constraint, Set, Param, Var, NonNegativeReals


# ----------------------------------------------------------------------
# Helpers used by constraints.py
# ----------------------------------------------------------------------
def is_lp(m):
    return getattr(m, 'Formulation', 'milp') == 'lp'


def is_invest(m, g):
    return hasattr(m, 'G_inv') and g in m.G_inv


def has_capacity(m, g):
    """True if the tech can operate: existing capacity or allowed to invest."""
    return m.capacity[g] > 0 or is_invest(m, g)


def cap_out(m, g):
    """Total capacity in output units (volume units for storage)."""
    if is_invest(m, g):
        return m.original_capacity[g] + m.CapNew[g]
    return m.original_capacity[g]


def fueluse_cap(m, g):
    """Capacity in fuel-use (input) units, as used by the dispatch constraints.

    For storage this is the charge/discharge power limit; new storage adds
    power CapNew / K.
    """
    if not is_invest(m, g):
        return m.capacity[g]
    if g in m.G_s:
        return m.capacity[g] + m.sum_in[g] * m.CapNew[g] / m.StorageRatio[g]
    return m.sum_in[g] * cap_out(m, g)


def storage_uses_binary(m, g):
    """Existing storage keeps the charge/discharge binary in the MILP."""
    return not is_lp(m) and not is_invest(m, g)


def uc_active(m, g):
    """Unit-commitment constraints apply (MILP formulation and g in UC)."""
    return g in m.UC and not is_lp(m)


# ----------------------------------------------------------------------
# Parameters / sets (called from parameters.define_params)
# ----------------------------------------------------------------------
def capital_recovery_factor(wacc, lifetime):
    if lifetime <= 0:
        return 0.0
    if wacc <= 0:
        return 1.0 / lifetime
    return wacc / (1.0 - (1.0 + wacc) ** (-lifetime))


def define_invest_params(model, data, tech_df, cfg=None):
    """Create G_inv and investment parameters. Empty set outside investment mode."""
    hours_per_year = getattr(cfg, 'hours_per_year', 8760) if cfg is not None else 8760
    horizon = len(model.T) / hours_per_year

    invest_col = tech_df['Invest'] if 'Invest' in tech_df.columns else None
    g_inv = [g for g in model.G if invest_col is not None and invest_col.get(g, 0) > 0]
    model.G_inv = Set(initialize=g_inv, within=model.G, ordered=True)

    model.sum_in    = Param(model.G, initialize=data['sum_in'],    within=NonNegativeReals)
    model.min_frac  = Param(model.G, initialize=data['min_frac'],  within=NonNegativeReals)
    model.ramp_frac = Param(model.G, initialize=data['ramp_frac'], within=NonNegativeReals)

    if not g_inv:
        return

    errors = []
    max_cap, cost_cap, cost_vol, ratio = {}, {}, {}, {}
    for g in g_inv:
        row = tech_df.loc[g]
        crf = capital_recovery_factor(float(row['WACC']), float(row['Lifetime']))
        if (row['CapexCapacity'] > 0 or row['CapexVolume'] > 0) and row['Lifetime'] <= 0:
            errors.append(f"{g}: CAPEX given but Lifetime <= 0")
        annual = (crf + float(row['FixedOM'])) * horizon
        cost_cap[g] = annual * float(row['CapexCapacity'])
        cost_vol[g] = annual * float(row['CapexVolume'])
        max_cap[g] = float(row['MaxCapacity'])
        if max_cap[g] <= 0 and g in data['UC']:
            errors.append(f"{g}: unit-commitment tech needs MaxCapacity > 0 (used as big-M)")
        if g in data['G_s']:
            ratio[g] = float(row['StorageRatio']) if row['StorageRatio'] > 0 else 1.0
    if errors:
        raise ValueError("InvestData problems:\n  " + "\n  ".join(errors))

    model.MaxCapacity  = Param(model.G_inv, initialize=max_cap, within=NonNegativeReals)
    model.InvCostCap   = Param(model.G_inv, initialize=cost_cap, within=NonNegativeReals)
    model.InvCostVol   = Param(model.G_inv, initialize=cost_vol, within=NonNegativeReals)
    model.StorageRatio = Param(model.G_s, initialize=ratio, default=1.0, within=NonNegativeReals)
    model.InvHorizonFraction = horizon


# ----------------------------------------------------------------------
# Variables (called from variables.define_variables)
# ----------------------------------------------------------------------
def define_invest_variables(model):
    if not hasattr(model, 'G_inv') or len(model.G_inv) == 0:
        return

    def _bounds(m, g):
        mx = m.MaxCapacity[g]
        if mx > 0:
            return (0.0, max(mx - m.original_capacity[g], 0.0))
        return (0.0, None)

    model.CapNew = Var(model.G_inv, domain=NonNegativeReals, bounds=_bounds)

    uc_inv = [g for g in model.G_inv if g in model.UC] if not is_lp(model) else []
    model.G_inv_uc = Set(initialize=uc_inv, within=model.G_inv, ordered=True)
    model.OnCap = Var(model.G_inv_uc, model.T, domain=NonNegativeReals)


# ----------------------------------------------------------------------
# Constraints
# ----------------------------------------------------------------------
def on_cap(m, g, t):
    """Online[g,t] * cap_out[g] (output units) — linear in both modes."""
    if is_invest(m, g):
        return m.OnCap[g, t]
    return m.original_capacity[g] * m.Online[g, t]


def _oncap_ub_cap(m, g, t):
    return m.OnCap[g, t] <= cap_out(m, g)

def _oncap_ub_bin(m, g, t):
    return m.OnCap[g, t] <= m.MaxCapacity[g] * m.Online[g, t]

def _oncap_lb(m, g, t):
    return m.OnCap[g, t] >= cap_out(m, g) - m.MaxCapacity[g] * (1 - m.Online[g, t])


def add_invest_constraints(model):
    if not hasattr(model, 'G_inv_uc') or len(model.G_inv_uc) == 0:
        return
    model.OnCapUB_Cap    = Constraint(model.G_inv_uc, model.T, rule=_oncap_ub_cap)
    model.OnCapUB_Online = Constraint(model.G_inv_uc, model.T, rule=_oncap_ub_bin)
    model.OnCapLB        = Constraint(model.G_inv_uc, model.T, rule=_oncap_lb)


def resolve_policy(model, cfg):
    """Merge the 'Policy' sheet (model.PolicyData) with cfg overrides.

    cfg/CLI values win when set (not None). Setting cfg.rfnbo_gamma switches
    Eq. 23 on; cfg.rfnbo_ghg True/False switches Eq. 24 on/off.
    """
    sheet = dict(getattr(model, 'PolicyData', {}) or {})

    def pick(name, default):
        v = getattr(cfg, name, None)
        if v is not None:
            return v
        return sheet.get(name, default)

    gamma_cfg = getattr(cfg, 'rfnbo_gamma', None)
    if gamma_cfg is not None:
        gamma = float(gamma_cfg)
    elif sheet.get('rfnbo_grid_share_active', 0):
        gamma = float(sheet.get('rfnbo_gamma', 0.0))
    else:
        gamma = None

    ghg_cfg = getattr(cfg, 'rfnbo_ghg', None)
    ghg = bool(ghg_cfg) if ghg_cfg is not None else bool(sheet.get('rfnbo_ghg_active', 0))

    return {
        'gamma': gamma,
        'ghg': ghg,
        'grid_area': pick('grid_area', 'DK1'),
        'grid_emission_factor': float(pick('grid_emission_factor', 0.0)),
        'grid_re_share': float(pick('grid_re_share', 0.0)),
        'h2_ghg_limit': float(pick('h2_ghg_limit', 3.38)),
        'h2_fuel': pick('h2_fuel', 'H2'),
    }


def add_rfnbo_constraints(model, cfg):
    """RFNBO / Delegated-Act constraints (paper Eqs. 23–24).

    Off unless switched on in the 'Policy' sheet or via cfg / command line.
    """
    pol = resolve_policy(model, cfg)
    gamma, ghg, area = pol['gamma'], pol['ghg'], pol['grid_area']
    if gamma is None and not ghg:
        return

    if (area, 'Electricity') not in model.buyE:
        print(f"⚠ RFNBO constraints skipped: no grid electricity purchase at '{area}'.")
        return

    # Eq. 23 — annual share of grid electricity (gamma = 0 → islanded hub)
    if gamma is not None:
        def rfnbo_grid_share(m):
            buy = sum(m.Buy[area, 'Electricity', t] for t in m.T)
            use = sum(m.Fueluse[g, 'Electricity', t]
                      for (g, f) in m.f_in if f == 'Electricity'
                      for t in m.T)
            return buy <= gamma * use
        model.RFNBO_GridShare = Constraint(rule=rfnbo_grid_share)
        print(f"Running with RFNBO grid-share limit gamma = {gamma} ...\n")

    # Eq. 24 — hourly GHG intensity of hydrogen from grid electricity.
    # All grid electricity carries the grid's (average) emission factor: the
    # emissions of the full grid volume must stay below h2_ghg_limit × hydrogen
    # produced in that hour by non-storage techs. The grid's renewable share
    # (RED Art. 27(3), n-2) only decides how much fuel counts as RFNBO; it does
    # not reduce emissions. (The paper's Eq. 24 multiplies by (1 - RE share);
    # with an average grid factor that counts the renewables twice.)
    if ghg:
        h2 = pol['h2_fuel']
        h2_techs = [g for (g, f) in model.f_out if f == h2 and g not in model.G_s]
        if not h2_techs:
            print(f"⚠ RFNBO GHG constraint skipped: no technology produces '{h2}'.")
            return
        coeff = pol['grid_emission_factor']
        limit = pol['h2_ghg_limit']

        def rfnbo_ghg_rule(m, t):
            prod = sum(m.Generation[g, h2, t] for g in h2_techs)
            return coeff * m.Buy[area, 'Electricity', t] <= limit * prod
        model.RFNBO_GHG = Constraint(model.T, rule=rfnbo_ghg_rule)
        print(f"Running with RFNBO GHG limit {limit} tCO2/t{h2} "
              f"(grid factor {pol['grid_emission_factor']} tCO2/MWh on the full grid volume) ...\n")


# ----------------------------------------------------------------------
# Objective terms (called from objective.define_objective)
# ----------------------------------------------------------------------
def storage_discharge(m, g, t):
    return sum(m.Generation[g, e, t] * m.out_frac[g, e] for (gg, e) in m.f_out if gg == g)


def investment_cost_expr(m):
    """Annualised CAPEX + fixed O&M of new capacity, scaled to the modelled horizon."""
    if not hasattr(m, 'CapNew'):
        return None
    terms = []
    for g in m.G_inv:
        if g in m.G_s:
            terms.append(m.InvCostVol[g] * m.CapNew[g])
            terms.append(m.InvCostCap[g] * m.CapNew[g] / m.StorageRatio[g])
        else:
            terms.append(m.InvCostCap[g] * m.CapNew[g])
    return sum(terms)


def storage_cycle_cost_expr(m, cfg):
    """Small cost on charge + discharge for storage modelled without a charge binary."""
    c = getattr(cfg, 'storage_cycle_cost', 0.0)
    techs = [g for g in m.G_s if not storage_uses_binary(m, g) and has_capacity(m, g)]
    if c <= 0 or not techs:
        return None
    return c * sum(m.Fuelusetotal[g, t] + storage_discharge(m, g, t)
                   for g in techs for t in m.T)


def investment_cost_value(m):
    """Annualised investment cost (horizon-scaled) after solve; 0 if no investment."""
    from pyomo.environ import value
    expr = investment_cost_expr(m)
    return value(expr) if expr is not None else 0.0
