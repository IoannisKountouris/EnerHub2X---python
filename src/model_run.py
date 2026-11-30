# src/model_run.py — build, solve, re-solve for duals, export.
# Run from the project root:  python -m src.model_run --help
import argparse
from pyomo.environ import SolverFactory, Suffix, value, Var, Binary, TransformationFactory, Constraint
from pyomo.opt import TerminationCondition
from src.config           import ModelConfig
from src.model.builder    import build_model
from src.utils.export_resultT import export_results
from src.model.objective import debug_objective
from pyomo.repn import generate_standard_repn
from pyomo.core.base.constraint import Constraint
import csv
import time
from datetime import datetime, timedelta
from src.utils.max_contraint_violation import detect_max_constraint_violation
import pandas as pd
from src.utils.export_inputs import export_inputs
from dataclasses import asdict
from pathlib import Path
from src.utils.check_co2_wedge import check_co2_wedge, CO2WedgeConfig
from src.utils.trace_co2liq_price import trace_co2liq_price
from src.utils.plot_results import make_plots

def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument('--test', action='store_true', help="short horizon test run")
    p.add_argument('--n-test', type=int, help="hours to keep when --test is on")
    p.add_argument('--penalty', type=float, help="penalty multiplier for slack in objective")
    p.add_argument('--demand_target', type=lambda x: x.lower() == 'true', help="choose whether to enforce methanol annual demand target")
    p.add_argument('--sensitivity', type=lambda x: x.lower() == 'true', help="apply sensitivity case adjustments")
    p.add_argument('--green_electricity', type=lambda x: x.lower() == 'true', help="restrict grid electricity buy to <20 €/MWh")
    p.add_argument('--electricity_mandate', type=float, help="restricts electricity imports to a percent of consumption each hour")
    p.add_argument('--el_prod_to_grid', type=float, help="restricts electricity exports to a percent of generation each hour")
    p.add_argument('--multiple_scenarios', action='store_true', help="Run all Excel scenarios in 'scenarios' folder")
    p.add_argument('--data_file', type=str, help="Path to single Excel scenario file")
    p.add_argument('--run_name', type=str, help="name of the results folder (default: scenario + mode tags)")
    p.add_argument('--plot', action='store_true', help="make the standard plots after the run (results/<run>/plots)")
    p.add_argument('--strategic', action='store_true', help="Run strategic Cournot loop for CO2")
    p.add_argument('--co2_market_price', type=float, help="CO2 market price when strategic config is on")

    # Investment layer
    p.add_argument('--investment', action='store_true', help="endogenous capacity expansion (needs InvestData, see --invest_file)")
    p.add_argument('--invest_file', type=str, help="investment workbook with an 'InvestData' sheet (technology costs)")
    p.add_argument('--objective', choices=['auto', 'profit', 'cost'], help="auto = cost with --investment, else profit")
    p.add_argument('--cost_with_revenue', action='store_true', help="cost objective: subtract sales revenue")
    p.add_argument('--target_period', choices=['hour', 'day', 'week', 'month', 'year'],
                   help="delivery period of the DemandTarget sheet (default week)")
    p.add_argument('--formulation', choices=['milp', 'lp'], help="milp = unit commitment; lp = continuous operation")
    p.add_argument('--duals_free_capacity', action='store_true', help="LP re-solve for duals with capacities free (long-run prices)")
    p.add_argument('--storage_cycle_cost', type=float, help="EUR per unit charged/discharged for storage without a charge binary")

    # RFNBO / Delegated-Act constraints
    p.add_argument('--rfnbo_gamma', type=float, help="Eq. 23: annual grid purchase <= gamma * electricity use (0 = islanded)")
    p.add_argument('--rfnbo_ghg', action='store_true', help="Eq. 24: hourly GHG intensity cap on hydrogen")
    p.add_argument('--grid_area', type=str, help="area where grid electricity is bought (default DK1)")
    p.add_argument('--grid_emission_factor', type=float, help="tCO2/MWh of grid electricity")
    p.add_argument('--grid_re_share', type=float, help="renewable share of the grid mix, 0..1")
    p.add_argument('--h2_ghg_limit', type=float, help="tCO2 per t H2 allowed (default 3.38)")

    return p.parse_args()

def run_model(cfg, max_iter=30, scenario_name=None, run_dir=None):
    # All outputs of this run go to one folder: results/<run name>/
    if run_dir is None:
        run_dir = Path('results') / run_folder_name(cfg, scenario_name or 'run')
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f'Results folder: {run_dir}')
    start_time = time.time()
    print("==========================")
    print("Model Run Started")
    print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("==========================\n")

    print("Building Pyomo model ...\n")

    print("Config values:")
    for key, option in asdict(cfg).items():
        if key == "n_test" and not cfg.test_mode:
            continue
        print(f"{key}: {option}")

    # ------------------------------
    # Strategic run
    # ------------------------------
    if cfg.strategic and cfg.investment:
        raise ValueError("The strategic CO2 loop does not support --investment yet; run them separately.")

    if cfg.strategic:
        from src.strategic.strategic_loop import run_co2_market_equilibrium
        final_strategic_model, dual_values, results_summary = run_co2_market_equilibrium(cfg, max_iter=max_iter)
        print("Final strategic model run completed...")
        
        print("Exporting final results ...")
        export_inputs(final_strategic_model, cfg, 
                      path=str(run_dir / "Inputs.xlsx"))
        export_results(final_strategic_model, cfg, 
                       path=str(run_dir / "Results.xlsx"),
                       dual_values=dual_values, 
                       additional_results=results_summary)

        elapsed = time.time() - start_time
        print(f"Total elapsed time: {elapsed:.2f} seconds")

        return final_strategic_model, dual_values, results_summary

    # ------------------------------
    # Standard run
    # ------------------------------
    model = build_model(cfg)
    model.name = 'GreenlabSkive_CK'
    print(f"Model {model.name} built successfully.\n")

    model.dual = Suffix(direction=Suffix.IMPORT)

    # 3) Solve the MIP
    solver = SolverFactory('gurobi_persistent')
    solver.set_instance(model, symbolic_solver_labels=True)
    solver.options['MIPGap'] = 0.001
    solver.options['Seed'] = 42
    solver.options['Threads'] = 1
    print("\nSolving MIP …\n")
    mip_result = solver.solve(model, tee=True)
    term = mip_result.solver.termination_condition
    print(f"\n→ Initial termination condition: {term}")
    print("\nMIP solve finished.\n")

    # Handle the ambiguous case and retry
    if term == TerminationCondition.infeasibleOrUnbounded:
        print("⚠ Ambiguous (INF_OR_UNBD). Retrying with DualReductions=0 …")
        solver.options['DualReductions'] = 0
        solver.reset()                    # clear the persistent state
        retry_result = solver.solve(model, tee=True)
        term = retry_result.solver.termination_condition
        print(f"→ New termination condition: {term}")

    # Now term is either INFEASIBLE, UNBOUNDED, or OPTIMAL/OTHER
    if term == TerminationCondition.infeasible:
        print("✘ Model is infeasible. Extracting IIS …")
        grb = solver._solver_model
        grb.computeIIS()
        grb.write("model_iis.ilp")
        print(" → IIS written to model.ilp.iis.")
    elif term == TerminationCondition.unbounded:
        print("⚠ MIP is unbounded (with integer vars).  → Relaxing integrality to extract a ray…")

        # --- 1) Rebuild the model (fresh copy) ---
        lp_model = build_model(cfg)
        lp_model.name = model.name + "_LPrelaxed"

        # --- 2) Relax all integer (incl. binary) variables to continuous ---
        TransformationFactory('core.relax_integer_vars').apply_to(lp_model)

        # --- 3) Set solver options for “true” unbounded diagnosis ---
        lp_solver = SolverFactory('gurobi_persistent')
        lp_solver.set_instance(lp_model, symbolic_solver_labels=True)
        lp_solver.options['DualReductions'] = 0   # force a clean unbounded vs infeasible test
        lp_solver.options['InfUnbdInfo']   = 1   # request the ray

        # --- 4) Solve the continuous LP ---
        lp_result = lp_solver.solve(tee=True)
        lp_term   = lp_result.solver.termination_condition
        print(f"→ LP relaxation termination: {lp_term}")

        if lp_term == TerminationCondition.unbounded:
            grb_lp   = lp_solver._solver_model
            ray_coef = grb_lp.UnbdRay
            vars_lp  = grb_lp.getVars()

            # Invert Pyomo's internal map
            inv_map = {
                solver_var: pyomo_var
                for pyomo_var, solver_var in lp_solver._pyomo_var_to_solver_var_map.items()
            }

            print("\nNon-zero components of the unbounded ray (var : direction) and their Pyomo names:")
            for solver_var, coeff in zip(vars_lp, ray_coef):
                if abs(coeff) < 1e-8:
                    continue

                pyomo_var = inv_map.get(solver_var, None)
                print(f"  {solver_var.VarName:30s} : {coeff: .6e}"
                    f"   → Pyomo: {pyomo_var.name if pyomo_var is not None else '??'}")
        return
    elif term == TerminationCondition.optimal:
        print("✔ Model solved to optimality.\n")
    else:
        return (f"‼️ Unexpected termination condition: {term}")
    
    # Now you know you have a valid solution
    mip_obj = value(model.Obj)
    print(f"✔ MIP objective (total cost) = {mip_obj:,.2f}")
    if getattr(model, 'ObjectiveMode', 'profit') == 'cost':
        print(f"  (cost objective: total cost = {-mip_obj:,.2f})")

    print("\nChecking constraint violations after MIP solve...")
    detect_max_constraint_violation(model, threshold=1e-4, top_n=10)

    if hasattr(model, 'CapNew'):
        print("\nInvested capacity (new, output units; storage: volume):")
        for g in model.G_inv:
            print(f"  {g:25s} existing {value(model.original_capacity[g]):12.4f}"
                  f"   new {value(model.CapNew[g]):12.4f}")
        if cfg.fix_capacity_for_duals:
            print("Fixing invested capacities for the dual re-solve (short-run prices).")
            for g in model.G_inv:
                model.CapNew[g].fix(value(model.CapNew[g]))

    # After solving the MIP, but before fixing binaries:
    for v in model.component_data_objects(Var, descend_into=True):
        if v.domain is Binary and v.value is not None:
            v.fix(v.value)

    print("\nRelaxing integer vars → pure LP …\n")
    TransformationFactory('core.relax_integer_vars').apply_to(model)

    # 5) Clear any old duals, then re‐solve as an LP to get duals
    print("Re‐solving as an LP to extract duals …\n")
    lp_solver = SolverFactory('gurobi')
    lp_result = lp_solver.solve(model, tee=False, suffixes=['dual'])
    lp_obj = value(model.Obj)
    print(f"→ LP objective (continuous, binaries fixed) = {lp_obj:,.2f}\n")
    print("LP solve finished.\n")

    check_co2_wedge(
        model,
        CO2WedgeConfig(
            area_co2="Skive",
            area_el="DK1",              # change to "Skive" if you truly price electricity at Skive
            tech_compressor="CO2Compressor",
            out_csv=str(run_dir / "CO2_wedge_check.csv"),
        )
    )

    trace_co2liq_price(
        model,
        area="Skive",
        area_el="DK1",
        out_csv=str(run_dir / "trace_co2liq_price.csv"),
    )

    # print("Hourly CO₂-balance breakdown for Skive and DK1:")
    # print(" Area | Time |   Buy   |  Inflow | Generation | Fueluse |  Sale  | Outflow |   LHS   |   RHS   | Imbalance | Dual ")
    # print("-----------------------------------------------------------------------------------------------------------")
    # for area in ['Skive','DK1']:
    #     for t in model.T:
    #         # 1) Buy/Sale
    #         buy_term  = value(model.Buy[area,'CO2',t])  if (area,'CO2') in model.buyE  else 0.0
    #         sale_term = value(model.Sale[area,'CO2',t]) if (area,'CO2') in model.saleE else 0.0

    #         # 2) Inflow / Outflow
    #         inflow  = sum(value(model.Flow[i, area, 'CO2', t])
    #                       for (i,j,e) in model.flowset if j==area and e=='CO2')
    #         outflow = sum(value(model.Flow[area, j, 'CO2', t])
    #                       for (i,j,e) in model.flowset if i==area and e=='CO2')

    #         # 3) Local gen / fuel use
    #         techs = [g for (a,g) in model.location if a==area]
    #         generation = sum(value(model.Generation[g,'CO2',t]) for g in techs if (g,'CO2') in model.f_out)
    #         fueluse    = sum(value(model.Fueluse[g,'CO2',t])    for g in techs if (g,'CO2') in model.f_in)

    #         # 4) Balance check
    #         lhs       = buy_term + inflow + generation
    #         rhs       = fueluse + sale_term + outflow
    #         imbalance = lhs - rhs

    #         # 5) Dual of the CO2-balance constraint
    #         con   = model.Balance[area, 'CO2', t]
    #         dualₚ = model.dual[con]

    #         # Print nicely
    #         print(f"{area:5} | {t:4} | {buy_term:7.2f} | {inflow:7.2f} | {generation:10.2f} |"
    #               f" {fueluse:7.2f} | {sale_term:6.2f} | {outflow:7.2f} |"
    #               f" {lhs:7.2f} | {rhs:7.2f} | {imbalance:9.2e} | {dualₚ:6.2f}")


    # # 5) Print duals for your CO2 balance constraint
    # #    (replace 'CO2_balance' and index set 'T' with whatever your builder uses)
    # print("CO₂‐balance duals (only for fuel = 'CO2'):")
    # for con in model.component_data_objects(Constraint, active=True):
    #     # Filter only the 'Balance' constraint family
    #     if con.parent_component().name == "Balance":
    #         a, e, t = con.index()        # unpack the (area, energy, time) tuple
    #         if e == "CO2":               # only for CO2
    #             π = model.dual[con]      # shadow price
    #             print(f"  area={a}, time={t}: dual = {π:,.4f}")

    # export_results_to_excel(model)
    results_path = str(run_dir / "Results.xlsx")
    inputs_path  = str(run_dir / "Inputs.xlsx")
    print("Exporting to Excel ... ")
    export_results(model, cfg, path=results_path)
    export_inputs(model, cfg, path=inputs_path)
    # debug_objective(model, cfg)
    
    elapsed = time.time() - start_time
    print("\n==========================")
    print("Pyomo Model Run Completed")
    print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    elapsed_td = timedelta(seconds=int(elapsed))
    print(f"Total runtime: {elapsed_td}")
    print("==========================")

    return model

def run_folder_name(cfg, scenario_name, run_name=None):
    """results/<name>: the scenario plus tags for the run mode, or --run_name."""
    if run_name:
        return run_name
    parts = [scenario_name]
    if cfg.strategic:
        parts.append('strategic')
    if cfg.investment:
        parts.append('inv')
    if cfg.formulation != 'milp':
        parts.append(cfg.formulation)
    default_mode = 'cost' if cfg.investment else 'profit'
    if cfg.objective_mode() != default_mode:
        parts.append(cfg.objective_mode())
    if cfg.test_mode:
        parts.append(f'test{cfg.n_test}')
    return '_'.join(parts)

def config_from_args(args, data_file=None):
    """Build a ModelConfig; CLI values override the defaults only when given."""
    overrides = {
        'test_mode':            args.test,
        'n_test':               args.n_test,
        'penalty':              args.penalty,
        'demand_target':        args.demand_target,
        'sensitivity':          args.sensitivity,
        'green_electricity':    args.green_electricity,
        'electricity_mandate':  args.electricity_mandate,
        'el_prod_to_grid':      args.el_prod_to_grid,
        'data_file':            data_file or args.data_file,
        'strategic':            args.strategic,
        'co2_market_price':     args.co2_market_price,
        'investment':           args.investment,
        'invest_file':          args.invest_file,
        'objective':            args.objective,
        'cost_with_revenue':    args.cost_with_revenue or None,
        'target_period':        args.target_period,
        'formulation':          args.formulation,
        'fix_capacity_for_duals': False if args.duals_free_capacity else None,
        'storage_cycle_cost':   args.storage_cycle_cost,
        'rfnbo_gamma':          args.rfnbo_gamma,
        'rfnbo_ghg':            args.rfnbo_ghg or None,
        'grid_area':            args.grid_area,
        'grid_emission_factor': args.grid_emission_factor,
        'grid_re_share':        args.grid_re_share,
        'h2_ghg_limit':         args.h2_ghg_limit,
    }
    return ModelConfig(**{k: v for k, v in overrides.items() if v is not None})

def main():
    args = parse_args()

    if args.multiple_scenarios:
        folder = Path("scenarios/")
        files = sorted(folder.glob("*.xlsx"))

        for file in files:
            print(f"\n=== Running scenario: {file.name} ===\n")
            cfg = config_from_args(args, data_file=str(file))
            name = file.stem.removeprefix("Data_")
            run_dir = Path('results') / run_folder_name(cfg, name, args.run_name and f"{args.run_name}_{name}")
            run_model(cfg, scenario_name=name, run_dir=run_dir)
            if args.plot:
                make_plots([run_dir])

    else:
        cfg = config_from_args(args)

        scenario_path = Path(cfg.data_file)
        scenario_name = scenario_path.stem.removeprefix("Data_")

        run_dir = Path('results') / run_folder_name(cfg, scenario_name, args.run_name)
        run_model(cfg, scenario_name=scenario_name, run_dir=run_dir)
        if args.plot:
            make_plots([run_dir])

if __name__ == '__main__':
    model = main()
