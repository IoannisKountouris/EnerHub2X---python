"""
src/utils/plot_results.py — paper-style figures from one or more run folders.

    python -m src.utils.plot_results results/Baseline                       # -> results/Baseline/plots/
    python -m src.utils.plot_results results/A results/B --out results/cmp  # comparison of runs
    python -m src.utils.plot_results --all                                  # every run folder in results/

Figures (after Kountouris et al., Applied Energy 397 (2025) 126168):
    lcox_<fuel>.png          LCoX decomposition per run           (paper Figs. 2, 4, 7)
    electricity_sourcing.png electricity by source + H2 intensity  (paper Fig. 8)
    emissions.png            emissions by purchased fuel
    capacity.png             existing vs new capacity per tech     (paper Tables 4-5)
    duration_curves_<run>.png product / H2 / wind / solar / battery (paper Fig. 3)

Each run folder needs the Results.xlsx written by src/model_run.py (Summary, LCOX,
Emissions, ElectricitySourcing sheets; Investment when --investment was used).
"""

import argparse
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

# ----------------------------------------------------------------------
# Style: validated reference palette (categorical slots in fixed order),
# recessive chrome, text in ink colours — never the series colour.
# ----------------------------------------------------------------------
PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600",
           "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
OTHER = "#9c9c9c"          # folded "Other" category (neutral, not a series hue)
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
MAX_SERIES = 7             # 7 hues + "Other" (never generate a 9th hue)

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans", "sans-serif"],
    "font.size": 10,
    "axes.edgecolor": AXIS,
    "axes.labelcolor": INK_2,
    "axes.titlecolor": INK,
    "axes.titlesize": 12,
    "axes.titleweight": "semibold",
    "xtick.color": INK_2,
    "ytick.color": INK_2,
    "legend.frameon": False,
    "legend.labelcolor": INK_2,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "savefig.facecolor": SURFACE,
    "savefig.dpi": 150,
})


def _style(ax, grid_axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8, linestyle="-")
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def _fmt(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    a = abs(x)
    if a >= 1e6:
        return f"{x/1e6:,.2f}M"
    if a >= 1e4:
        return f"{x/1e3:,.1f}K"
    if a >= 100:
        return f"{x:,.0f}"
    return f"{x:,.2f}"


def _colors_for(categories):
    """Fixed slot per category (in the given order); beyond MAX_SERIES → Other."""
    return {c: (OTHER if c == "Other" else PALETTE[i]) for i, c in enumerate(categories)}


def _fold(df, value_cols, keep):
    """Keep the `keep` largest categories (by total magnitude), fold the rest into 'Other'."""
    totals = df[value_cols].abs().sum(axis=1).sort_values(ascending=False)
    top = list(totals.index[:keep])
    rest = [i for i in df.index if i not in top]
    out = df.loc[top].copy()
    if rest:
        out.loc["Other"] = df.loc[rest].sum()
    return out


def _stacked_bars(ax, table, colors, total_labels=None, width=0.55):
    """table: rows = categories (stack order bottom→top), columns = runs."""
    x = range(len(table.columns))
    bottom_pos = [0.0] * len(table.columns)
    bottom_neg = [0.0] * len(table.columns)
    for cat, row in table.iterrows():
        vals = list(row.values)
        bottoms = [bp if v >= 0 else bn for v, bp, bn in zip(vals, bottom_pos, bottom_neg)]
        ax.bar(x, vals, width=width, bottom=bottoms, color=colors[cat], label=cat,
               edgecolor=SURFACE, linewidth=1.5)          # 2px surface gap between segments
        bottom_pos = [bp + v if v >= 0 else bp for v, bp in zip(vals, bottom_pos)]
        bottom_neg = [bn + v if v < 0 else bn for v, bn in zip(vals, bottom_neg)]
    top = max(bottom_pos) if bottom_pos else 0
    low = min(bottom_neg) if bottom_neg else 0
    span = (top - low) or 1
    # headroom so value labels never collide with the title
    ax.set_ylim(low - 0.05 * span if low < 0 else 0, top + 0.14 * span)
    if total_labels is not None:
        for xi, (yp, lab) in enumerate(zip(bottom_pos, total_labels)):
            if lab:
                ax.text(xi, yp + 0.02 * span, lab, ha="center", va="bottom", color=INK, fontsize=9)
    if low < 0:
        ax.axhline(0, color=AXIS, linewidth=0.8)
    ax.set_xticks(list(x))
    ax.set_xticklabels(table.columns, rotation=30 if len(table.columns) > 3 else 0,
                       ha="right" if len(table.columns) > 3 else "center")


def _legend_right(ax, reverse=True):
    h, l = ax.get_legend_handles_labels()
    if reverse:      # match stack order (top segment first)
        h, l = h[::-1], l[::-1]
    ax.legend(h, l, loc="upper left", bbox_to_anchor=(1.01, 1.0))


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------
class Run:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.name = self.folder.name
        self.file = self.folder / "Results.xlsx"
        if not self.file.is_file():
            raise FileNotFoundError(f"No Results.xlsx in {self.folder}")
        xls = pd.ExcelFile(self.file)
        missing = [s for s in ("Summary", "LCOX", "Emissions", "ElectricitySourcing") if s not in xls.sheet_names]
        if missing:
            raise ValueError(f"{self.file} has no {missing} sheet(s) — rerun the model with the current code.")
        self.summary = dict(xls.parse("Summary").values)
        self.lcox = xls.parse("LCOX")
        self.emissions = xls.parse("Emissions")
        self.sourcing = xls.parse("ElectricitySourcing")
        self.investment = xls.parse("Investment") if "Investment" in xls.sheet_names else None
        self._xls = xls

    def hourly(self, sheet):
        return self._xls.parse(sheet)

    def produced(self):
        return {k[len("produced "):]: float(v) for k, v in self.summary.items() if str(k).startswith("produced ")}


# ----------------------------------------------------------------------
# Figures
# ----------------------------------------------------------------------
def _component_label(group, item):
    if group == "Investment":
        return f"{item} (CAPEX+FOM)"
    if group == "Purchase":
        return f"{item} purchase"
    if group == "Variable O&M":
        return "Variable O&M"
    if group == "Start-up":
        return "Start-ups & cycling"
    return f"{group}: {item}"


def plot_lcox(runs, out):
    fuels = sorted({f for r in runs for f in r.produced()})
    files = []
    for fuel in fuels:
        cols = {}
        for r in runs:
            q = r.produced().get(fuel, 0.0)
            df = r.lcox[~r.lcox["Group"].astype(str).str.startswith("Revenue")].copy()
            df["Component"] = [_component_label(g, i) for g, i in zip(df["Group"], df["Item"])]
            cols[r.name] = df.groupby("Component")["Cost_EUR"].sum() / q if q > 0 else df.groupby("Component")["Cost_EUR"].sum() * math.nan
        table = pd.DataFrame(cols).fillna(0.0)
        table = table.loc[(table.abs() > 1e-9).any(axis=1)]
        if table.empty:
            continue
        table = _fold(table, list(table.columns), MAX_SERIES)
        order = [c for c in table.index if c != "Other"] + (["Other"] if "Other" in table.index else [])
        table = table.loc[order]
        colors = _colors_for(order)

        fig, ax = plt.subplots(figsize=(max(5.5, 1.4 * len(runs) + 3.5), 4.8))
        totals = table.sum()
        _stacked_bars(ax, table, colors, [_fmt(v) for v in totals.values])
        _style(ax)
        ax.set_ylabel(f"EUR per unit of {fuel.split('.', 1)[-1]}")
        ax.set_title(f"Levelised cost of {fuel.split('.', 1)[-1]} by component")
        has_rev = any((r.lcox["Group"] == "Revenue").any() and r.lcox.loc[r.lcox["Group"] == "Revenue", "Cost_EUR"].abs().sum() > 0 for r in runs)
        note = "New capacity carries CAPEX; existing assets are sunk."
        if has_rev:
            note += " Sales revenue is not deducted."
        fig.text(0.01, 0.01, note, color=INK_2, fontsize=8)
        _legend_right(ax)
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        path = out / f"lcox_{fuel.replace('.', '_')}.png"
        fig.savefig(path, bbox_inches="tight")
        plt.close(fig)
        files.append(path)
    return files


def plot_sourcing(runs, out):
    sources = []
    for r in runs:
        for s in r.sourcing["Source"]:
            if s not in sources:
                sources.append(s)
    # on-site first, grid last (stack bottom→top)
    sources = [s for s in sources if not s.startswith("Grid")] + [s for s in sources if s.startswith("Grid")]
    table = pd.DataFrame({r.name: r.sourcing.set_index("Source")["Share"].reindex(sources).fillna(0.0) * 100
                          for r in runs})
    table = table.loc[(table.abs() > 1e-9).any(axis=1)]
    if table.empty:
        return []
    if len(table) > MAX_SERIES:
        table = _fold(table, list(table.columns), MAX_SERIES)
    colors = _colors_for(list(table.index))
    labels = []
    for r in runs:
        h = r.summary.get("h2_ghg_intensity_tCO2_per_t", float("nan"))
        try:
            h = float(h)
        except (TypeError, ValueError):
            h = float("nan")
        try:
            ef = float(r.summary.get("grid_emission_factor", 0) or 0)
        except (TypeError, ValueError):
            ef = 0.0
        # only meaningful when a grid emission factor is set
        labels.append("" if math.isnan(h) or ef <= 0 else f"{h:.2f} tCO2/t H2")
    fig, ax = plt.subplots(figsize=(max(5.5, 1.4 * len(runs) + 3.5), 4.8))
    _stacked_bars(ax, table, colors, labels)
    _style(ax)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Share of electricity supply (%)")
    ax.set_title("Electricity sourcing")
    fig.text(0.01, 0.01, "Grid split by the grid's renewable share (Policy sheet). Labels: H2 GHG intensity (Eq. 24 basis), "
                         "shown when a grid emission factor is set.",
             color=INK_2, fontsize=8)
    _legend_right(ax)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    path = out / "electricity_sourcing.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return [path]


def plot_emissions(runs, out):
    fuels = []
    for r in runs:
        for f in r.emissions["Fuel"] if len(r.emissions) else []:
            if f not in fuels:
                fuels.append(f)
    table = pd.DataFrame({r.name: (r.emissions.groupby("Fuel")["Emissions_tCO2"].sum().reindex(fuels).fillna(0.0)
                                   if len(r.emissions) else pd.Series(0.0, index=fuels)) for r in runs})
    fig, ax = plt.subplots(figsize=(max(5.5, 1.4 * len(runs) + 3.5), 4.8))
    _style(ax)
    ax.set_title("Emissions from purchased fuels")
    ax.set_ylabel("tCO2 over the modelled horizon")
    if table.empty or table.abs().to_numpy().sum() == 0:
        ax.set_xticks(range(len(runs)))
        ax.set_xticklabels([r.name for r in runs])
        ax.set_xlim(-0.6, len(runs) - 0.4)
        ax.set_yticks([])
        ax.text(0.5, 0.5, "No emissions: set grid_emission_factor and\nemission_factor_<Fuel> in the Policy sheet",
                transform=ax.transAxes, ha="center", va="center", color=INK_2)
    else:
        table = table.loc[(table.abs() > 1e-12).any(axis=1)]
        if len(table) > MAX_SERIES:
            table = _fold(table, list(table.columns), MAX_SERIES)
        labels = []
        for r in runs:
            tot = float(table[r.name].sum())
            prod = r.produced()
            per = [f"{tot / q:.3f} t/unit {f.split('.', 1)[-1]}" for f, q in prod.items() if q > 0]
            labels.append(_fmt(tot) + ("\n" + per[0] if per else ""))
        _stacked_bars(ax, table, _colors_for(list(table.index)), labels)
        _legend_right(ax)
    fig.tight_layout()
    path = out / "emissions.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return [path]


def plot_capacity(runs, out):
    inv_runs = [r for r in runs if r.investment is not None and len(r.investment)]
    if not inv_runs:
        return []
    techs = []
    for r in inv_runs:
        for t in r.investment["tech"]:
            if t not in techs:
                techs.append(t)
    ncol = min(3, len(techs))
    nrow = math.ceil(len(techs) / ncol)
    fig, axes = plt.subplots(nrow, ncol, figsize=(4.2 * ncol, 0.55 * len(inv_runs) * nrow + 1.4 * nrow), squeeze=False)
    colors = {"Existing": PALETTE[0], "New": PALETTE[1]}
    for k, tech in enumerate(techs):
        ax = axes[k // ncol][k % ncol]
        names, ex, new = [], [], []
        for r in inv_runs:
            row = r.investment.set_index("tech").reindex([tech]).iloc[0]
            names.append(r.name)
            ex.append(0.0 if pd.isna(row.get("Existing")) else float(row["Existing"]))
            new.append(0.0 if pd.isna(row.get("New")) else float(row["New"]))
        y = range(len(names))
        ax.barh(y, ex, height=0.5, color=colors["Existing"], edgecolor=SURFACE, linewidth=1.5, label="Existing")
        ax.barh(y, new, height=0.5, left=ex, color=colors["New"], edgecolor=SURFACE, linewidth=1.5, label="New")
        for yi, (e, n) in enumerate(zip(ex, new)):
            ax.text(e + n, yi, f"  {_fmt(e + n)}" + (f" (+{_fmt(n)})" if n > 1e-9 else ""),
                    va="center", color=INK, fontsize=8)
        ax.set_yticks(list(y))
        ax.set_yticklabels(names if k % ncol == 0 else [""] * len(names))
        ax.set_title(tech, fontsize=10)
        _style(ax, grid_axis="x")
        ax.margins(x=0.35)
    for k in range(len(techs), nrow * ncol):
        axes[k // ncol][k % ncol].axis("off")
    h, l = axes[0][0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper right", ncol=2)
    fig.suptitle("Installed capacity (Techdata output units; storage: volume)", color=INK, x=0.01, ha="left",
                 fontsize=12, fontweight="semibold")
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    path = out / "capacity.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return [path]


def plot_duration_curves(run, out, h2_fuel="H2"):
    """Paper Fig. 3: hours ordered by hydrogen production (descending); every
    series is normalised by its own maximum and follows the same hour order."""
    rt = run.hourly("ResultT")
    op = rt[rt["Result"] == "Operation"]
    time_cols = [c for c in rt.columns if c not in ("Result", "tech", "energy")]

    def series(mask, positive_only=True):
        df = op[mask][time_cols].apply(pd.to_numeric, errors="coerce").fillna(0.0)
        if positive_only:
            df = df.clip(lower=0)
        return df.sum()

    lines = {}
    for fuel in run.produced():
        f = fuel.split(".", 1)[-1]
        s = series(op["energy"] == f)
        if s.max() > 0:
            lines[f"{f} production"] = s
    h2 = series(op["energy"] == h2_fuel)
    if h2.max() > 0:
        lines["Hydrogen production"] = h2
    for tech, label in (("WindTurbine", "Wind output"), ("SolarPV", "Solar output")):
        s = series((op["tech"] == tech) & (op["energy"] == "Electricity"))
        if s.max() > 0:
            lines[label] = s
    batt = series((op["tech"].astype(str).str.contains("Storage")) & (op["energy"] == "Electricity"))
    if batt.max() > 0:
        lines["Battery discharge"] = batt
    if not lines:
        return []

    order_by = lines.get("Hydrogen production", next(iter(lines.values())))
    order = order_by.sort_values(ascending=False, kind="stable").index
    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    for i, (label, s) in enumerate(lines.items()):
        if i >= MAX_SERIES:
            break
        ax.plot(range(1, len(order) + 1), (s / s.max()).reindex(order).values, color=PALETTE[i],
                linewidth=2 if label == "Hydrogen production" else 1.2, label=label, solid_joinstyle="round")
    _style(ax)
    ax.set_xlim(1, len(order))
    ax.set_ylim(0, 1.05)
    ax.set_xlabel("Hours, ordered by hydrogen production")
    ax.set_ylabel("Normalised value (series max = 1)")
    ax.set_title(f"Duration curves — {run.name}")
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0))
    fig.tight_layout()
    path = out / f"duration_curves_{run.name}.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return [path]


def _revenue_by_source(run):
    """Sales revenue per sold carrier, allocated each hour to the technologies that
    produced that carrier in proportion to their output (storage excluded)."""
    ra = run.hourly("ResultA")
    rt = run.hourly("ResultT")
    tcols = [c for c in ra.columns if c not in ("Result", "area", "energy")]
    storage = set(rt.loc[rt["Result"] == "Volume", "tech"])
    op = rt[(rt["Result"] == "Operation") & (~rt["tech"].isin(storage))]
    totals = {}
    for _, row in ra[ra["Result"] == "Sale_EUR"].iterrows():
        rev = pd.to_numeric(row[tcols], errors="coerce").fillna(0.0)
        if rev.abs().sum() == 0:
            continue
        prod = op[op["energy"] == row["energy"]].set_index("tech")[tcols].apply(pd.to_numeric, errors="coerce").fillna(0.0).clip(lower=0)
        total = prod.sum()
        share = prod.div(total.where(total > 0))
        alloc = share.mul(rev, axis=1).sum(axis=1)
        for tech, v in alloc.items():
            if abs(v) > 1e-6:
                totals[f"{row['energy']} sales: {tech}"] = totals.get(f"{row['energy']} sales: {tech}", 0.0) + v
        rest = rev[total <= 0].sum()
        if abs(rest) > 1e-6:
            totals[f"{row['energy']} sales: other"] = totals.get(f"{row['energy']} sales: other", 0.0) + rest
    return pd.Series(totals, dtype=float)


def _costs_by_item(run):
    df = run.lcox[~run.lcox["Group"].astype(str).str.startswith("Revenue")]
    labels = []
    for g, i in zip(df["Group"], df["Item"]):
        if g == "Investment":
            labels.append(f"{i} (CAPEX+FOM)")
        elif g == "Purchase":
            labels.append(f"{i} purchase")
        elif g == "Variable O&M":
            labels.append(f"{i} (variable cost)")
        else:
            labels.append("Start-ups & cycling")
    return df.assign(Label=labels).groupby("Label")["Cost_EUR"].sum()


def _segmented_bar(ax, series, title):
    """One tall segmented bar (part-to-whole): largest parts first, the rest folded into Other."""
    s = series[series.abs() > 1e-6].sort_values(ascending=False)
    if len(s) > 6:
        s = pd.concat([s.iloc[:5], pd.Series({"Other": s.iloc[5:].sum()})])
    total = s.sum()
    colors = _colors_for(list(s.index))
    left = 0.0
    for name, v in s.items():
        ax.barh(0, v, left=left, height=0.6, color=colors[name], edgecolor=SURFACE, linewidth=2, label=name)
        share = v / total if total else 0
        if share >= 0.08:     # label only where it fits
            ink = "#0b0b0b" if colors[name] == "#f2a600" else "#ffffff"
            ax.text(left + v / 2, 0, f"{share:.0%}", ha="center", va="center", color=ink, fontsize=9)
        left += v
    ax.set_xlim(0, max(total, 1) * 1.001)
    ax.set_yticks([])
    ax.set_title(f"{title}: {_fmt(total)} EUR", loc="left", fontsize=11)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.tick_params(length=0)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda x, _: _fmt(x)))
    h, l = ax.get_legend_handles_labels()
    labels = [f"{n}  {_fmt(v)}" for n, v in zip(l, s.values)]
    ax.legend(h, labels, loc="upper left", bbox_to_anchor=(0, -0.28), ncol=2, fontsize=9)
    return total


def plot_cashflows(run, out):
    """Where the money comes from (revenues by origin) and where it goes (costs by item)."""
    rev = _revenue_by_source(run)
    cost = _costs_by_item(run)
    if rev.empty and cost.empty:
        return []
    fig, axes = plt.subplots(2, 1, figsize=(9, 5.0))
    tr = _segmented_bar(axes[0], rev, "Revenues by origin") if not rev.empty else 0.0
    tc = _segmented_bar(axes[1], cost, "Costs by item") if not cost.empty else 0.0
    fig.suptitle(f"Cash flows — {run.name}   (profit {_fmt(tr - tc)} EUR)", x=0.01, ha="left",
                 color=INK, fontsize=12, fontweight="semibold")
    fig.text(0.01, 0.005, "Sales revenue allocated each hour to the producing technologies in proportion to their output. "
                          "Contract fuels without a market price (e.g. methanol) earn no revenue.",
             color=INK_2, fontsize=8)
    fig.tight_layout(rect=(0, 0.03, 1, 0.95), h_pad=1.5)
    path = out / f"cashflows_{run.name}.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return [path]


# ----------------------------------------------------------------------
def make_plots(folders, out=None):
    runs = [Run(f) for f in folders]
    if out is None:
        out = runs[0].folder / "plots" if len(runs) == 1 else Path("results") / "comparison"
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    files = []
    files += plot_lcox(runs, out)
    files += plot_sourcing(runs, out)
    files += plot_emissions(runs, out)
    files += plot_capacity(runs, out)
    for r in runs:
        h2 = str(r.summary.get("h2_fuel", "H2")) if "h2_fuel" in r.summary else "H2"
        files += plot_duration_curves(r, out, h2_fuel=h2)
        files += plot_cashflows(r, out)
    print(f"Plots written to {out}:")
    for f in files:
        print(f"  {f.name}")
    return files


def main():
    p = argparse.ArgumentParser(description="Paper-style figures from model run folders.")
    p.add_argument("runs", nargs="*", help="run folders (results/<run>)")
    p.add_argument("--all", action="store_true", help="use every run folder in results/")
    p.add_argument("--out", help="output folder (default: <run>/plots, or results/comparison for several runs)")
    a = p.parse_args()
    folders = list(a.runs)
    if a.all:
        folders = sorted(str(d) for d in Path("results").iterdir()
                         if d.is_dir() and (d / "Results.xlsx").is_file())
    if not folders:
        p.error("give one or more run folders, or --all")
    make_plots(folders, a.out)


if __name__ == "__main__":
    main()
