# src/utils/export_kpis.py
"""
Tidy KPI tables written next to the detailed results, for plotting and
cross-run comparison (see src/utils/plot_results.py):

  Summary              key/value run metadata and totals
  LCOX                 cost components (EUR over the modelled horizon) and the
                       levelised cost per demand-target fuel
  Emissions            emissions of purchased fuels and the RFNBO-relevant
                       hydrogen GHG intensity (paper Eq. 24 basis)
  ElectricitySourcing  where the hub's electricity comes from (paper Fig. 8)
"""

import math
import pandas as pd
from pyomo.environ import value

from src.model.investment import resolve_policy, storage_cycle_cost_expr


def _v(x, default=0.0):
    try:
        out = value(x)
        return default if out is None else out
    except (ValueError, TypeError):
        return default


def lcox_components(model, cfg):
    """Cost components over the modelled horizon (EUR, positive = cost)."""
    T = list(model.T)
    rows = []

    # Annualised CAPEX + fixed O&M of new capacity (horizon-scaled)
    if hasattr(model, 'CapNew'):
        for g in model.G_inv:
            if g in model.G_s:
                per_unit = _v(model.InvCostVol[g]) + _v(model.InvCostCap[g]) / _v(model.StorageRatio[g])
            else:
                per_unit = _v(model.InvCostCap[g])
            rows.append(('Investment', g, per_unit * _v(model.CapNew[g])))

    # Purchases
    for (a, e) in model.buyE:
        cost = sum(_v(model.price_buy[a, e, t]) * _v(model.Buy[a, e, t]) for t in T)
        rows.append(('Purchase', e, cost))

    # Variable O&M per technology
    var_om = {}
    for (g, e) in model.TechToEnergy:
        var_om[g] = var_om.get(g, 0.0) + sum(_v(model.Generation[g, e, t]) for t in T) * _v(model.cvar[g])
    for g, c in var_om.items():
        rows.append(('Variable O&M', g, c))

    rows.append(('Start-up', 'Start-ups', sum(_v(model.Startcost[g, t]) for g in model.G for t in T)))
    cyc = storage_cycle_cost_expr(model, cfg)
    if cyc is not None:
        rows.append(('Start-up', 'Storage cycling', _v(cyc)))

    # Sales revenue (negative cost); flagged when it is not part of the objective
    in_obj = getattr(model, 'ObjectiveIncludesSales', True)
    for (a, e) in model.saleE:
        rev = sum(_v(model.price_sale[a, e, t]) * _v(model.Sale[a, e, t]) for t in T)
        rows.append(('Revenue' if in_obj else 'Revenue (not in objective)', e, -rev))

    return pd.DataFrame(rows, columns=['Group', 'Item', 'Cost_EUR'])


def target_production(model):
    """{'area.fuel': quantity produced over the horizon} for demand-target fuels."""
    out = {}
    for af in sorted({af for (_, af) in model.DemandFuel}):
        fuel = af.split('.', 1)[1]
        out[af] = sum(_v(model.Generation[g, fuel, t])
                      for (g, f) in model.f_out if f == fuel and g not in model.G_s
                      for t in model.T)
    return out


def emissions_table(model, cfg, pol):
    """Emissions of purchased fuels. Electricity bought at the grid area uses
    grid_emission_factor; other fuels use 'emission_factor_<Fuel>' from the
    Policy sheet (0 if not given)."""
    sheet = getattr(model, 'PolicyData', {}) or {}
    rows = []
    for (a, e) in model.buyE:
        qty = sum(_v(model.Buy[a, e, t]) for t in model.T)
        if e == 'Electricity' and a == pol['grid_area']:
            ef = pol['grid_emission_factor']
        else:
            ef = float(sheet.get(f'emission_factor_{e}', 0.0))
        rows.append({'Area': a, 'Fuel': e, 'Quantity': qty,
                     'EmissionFactor_tCO2_per_unit': ef, 'Emissions_tCO2': qty * ef})
    return pd.DataFrame(rows)


def electricity_sourcing(model, pol):
    """Electricity supplied to the hub by source (paper Fig. 8): on-site
    generators and grid purchases split into renewable / non-renewable by the
    grid's renewable share. Storage discharge is a time shift, not a source."""
    rows = []
    for (g, f) in model.f_out:
        if f == 'Electricity' and g not in model.G_s:
            rows.append({'Source': g, 'Type': 'On-site',
                         'MWh': sum(_v(model.Generation[g, f, t]) for t in model.T)})
    area = pol['grid_area']
    if (area, 'Electricity') in model.buyE:
        grid = sum(_v(model.Buy[area, 'Electricity', t]) for t in model.T)
        re = pol['grid_re_share']
        rows.append({'Source': 'Grid renewable', 'Type': 'Grid', 'MWh': grid * re})
        rows.append({'Source': 'Grid non-renewable', 'Type': 'Grid', 'MWh': grid * (1 - re)})
    df = pd.DataFrame(rows)
    total = df['MWh'].sum() if len(df) else 0.0
    df['Share'] = df['MWh'] / total if total > 0 else 0.0
    return df


def build_kpi_frames(model, cfg, run_name=None):
    pol = resolve_policy(model, cfg)
    lcox = lcox_components(model, cfg)
    production = target_production(model)

    cost_rows = lcox[~lcox['Group'].str.startswith('Revenue')]
    total_cost = cost_rows['Cost_EUR'].sum()
    revenue = -lcox.loc[lcox['Group'] == 'Revenue', 'Cost_EUR'].sum()

    em = emissions_table(model, cfg, pol)
    src = electricity_sourcing(model, pol)

    # RFNBO-relevant hydrogen intensity (Eq. 24 basis): full grid volume x grid
    # emission factor per unit of hydrogen (the renewable share does not reduce emissions)
    h2 = pol['h2_fuel']
    h2_prod = sum(_v(model.Generation[g, h2, t])
                  for (g, f) in model.f_out if f == h2 and g not in model.G_s for t in model.T)
    grid_buy = 0.0
    if (pol['grid_area'], 'Electricity') in model.buyE:
        grid_buy = sum(_v(model.Buy[pol['grid_area'], 'Electricity', t]) for t in model.T)
    h2_int = (pol['grid_emission_factor'] * grid_buy / h2_prod
              if h2_prod > 0 else math.nan)

    summary = [
        ('run_name', run_name or ''),
        ('scenario', str(cfg.data_file)),
        ('objective_mode', getattr(model, 'ObjectiveMode', 'profit')),
        ('formulation', getattr(model, 'Formulation', 'milp')),
        ('investment', bool(cfg.investment)),
        ('target_period', getattr(cfg, 'target_period', 'week')),
        ('hours', len(model.T)),
        ('objective_value', _v(model.Obj)),
        ('total_cost_EUR', total_cost),
        ('revenue_EUR', revenue),
        ('total_emissions_tCO2', em['Emissions_tCO2'].sum() if len(em) else 0.0),
        ('h2_fuel', h2),
        ('h2_produced', h2_prod),
        ('h2_ghg_intensity_tCO2_per_t', h2_int),
        ('h2_ghg_limit_tCO2_per_t', pol['h2_ghg_limit']),
        ('rfnbo_gamma', pol['gamma'] if pol['gamma'] is not None else 'off'),
        ('rfnbo_ghg', pol['ghg']),
        ('grid_emission_factor', pol['grid_emission_factor']),
        ('grid_re_share', pol['grid_re_share']),
    ]
    for af, q in production.items():
        summary.append((f'produced {af}', q))
        summary.append((f'LCOX {af} (EUR per unit)', total_cost / q if q > 0 else math.nan))
    df_summary = pd.DataFrame(summary, columns=['Key', 'Value'])

    # LCOX per target fuel, per component
    for af, q in production.items():
        lcox[f'per_unit {af}'] = lcox['Cost_EUR'] / q if q > 0 else math.nan

    return {'Summary': df_summary, 'LCOX': lcox, 'Emissions': em, 'ElectricitySourcing': src}
