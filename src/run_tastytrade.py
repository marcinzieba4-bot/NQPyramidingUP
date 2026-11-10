"""Is the Calmar ratio realistic at tastytrade?

The chosen pyramid (recovery: 5% pullback, 70% entry, +20% reset, 1% step and stop; $100k of NQ per
unit, never reinvested) with weekly 20-delta calls is re-run with what trading it at tastytrade
costs, then combined with the quarterly 3-month ATM put selling of the Nq3MPutSelling study
(recovery sizing, delta hedge once NQ is 5% below the strike).

Scenarios, each adding to the one before (fees are charged at today's index level, NQ 28,127.5 on
2 Nov 2026, as a share of notional, so old years at a low index are not charged more than the trade
costs today):
  A  backtest as reported: fractional NQ contracts, $2.50 per contract per side, 0.5 pt slippage;
     calls priced at 0.9 x VXN, skew 0.6, cost max(0.5 pt, 1% of premium) + $2.50
  B  whole MNQ contracts (1 unit = $100k rounded to whole MNQ at each run's start, at least 1) and
     tastytrade fees: $0.75 commission + $0.30 clearing + $0.35 CME exchange + $0.01 NFA
     = $1.41 per MNQ per side = 0.25 bp of notional
  C  MNQ option fees ($1.41 per option per side), option half-spread max(1 pt, 1.5% of premium),
     and an in-the-money expiry costs a futures re-buy ($1.41 + 0.5 pt per MNQ)
  D  weekly implied vol: ATM = 0.9 x VXN x VIX9D/VIX (9-day vs 30-day term structure; before
     VIX9D exists its 2011-2026 mean, 0.946) and a skew sqrt(30/7) steeper for 7-day options
  E  pessimistic: D with option half-spread max(1.5 pt, 3%) and 1 pt slippage on futures
Grid: weekly calls on run B with C's costs, a flat skew and the call's implied vol = r x VXN, to find
the break-even r (the 20-delta weekly call's IV, as a share of VXN, that the overlay needs).

Usage:
    python3 -I src/run_tastytrade.py --dukascopy ... --histdata ... --hf ... --yahoo ... \
        --puts-daily .../Nq3MPutSelling/results/combo_pyramid_daily.csv --out results
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from long_history import load_segments  # noqa: E402
from nq_series import load_yahoo  # noqa: E402
from options_overlay import CallConfig, VolSurface, overlay, strike_for  # noqa: E402
from recovery_backtest import RecoveryConfig, run_segments  # noqa: E402

YEARS = list(range(2008, 2027))
P_TODAY = 28_127.5                       # NQ, 2 Nov 2026: fees below are quoted at this level
MNQ_FEE = 0.75 + 0.30 + 0.35 + 0.01     # tastytrade, per MNQ future or MNQ option, per side
FEE_BP = MNQ_FEE / (P_TODAY * 2.0) * 1e4   # = 0.25 bp of notional per side
NQ_EQ_FEE = 10 * MNQ_FEE                # per NQ-equivalent (10 MNQ) at P_TODAY
MODEL_PUT_FEE = 0.25                    # put study: $2.50 per NQ option = $0.25 per MNQ-equivalent
FUT_MARGIN = 0.07
PUT_MARGIN = 0.10
TERM_FILL = 0.946
SKEW_7D = math.sqrt(30 / 7)
CHOSEN = dict(pullback=0.05, retrace=0.70, take_profit=0.20, unit_notional=100_000.0)

PYR = {"A": dict(commission=2.50, slippage=0.5),
       "B": dict(fee_bp=FEE_BP, slippage=0.5, lot=0.1),
       "E": dict(fee_bp=FEE_BP, slippage=1.0, lot=0.1)}
TT_OPT = dict(min_cost_pts=1.0, cost_frac=0.015, commission=NQ_EQ_FEE, exercise_cost=NQ_EQ_FEE + 0.5 * 20,
              scale_ref=P_TODAY)
TT_PESS = dict(min_cost_pts=1.5, cost_frac=0.03, commission=NQ_EQ_FEE, exercise_cost=NQ_EQ_FEE + 1.0 * 20,
               scale_ref=P_TODAY)
SCEN = [  # key, label, pyramid run, call config, use term structure, skew scale
    ("A", "Backtest as reported", "A", {}, False, 1.0),
    ("B", "+ whole MNQ contracts, tastytrade futures fees", "B", {}, False, 1.0),
    ("C", "+ tastytrade option fees, spreads, assignment", "B", TT_OPT, False, 1.0),
    ("D", "+ weekly implied vol (9-day term structure, steeper skew)", "B", TT_OPT, True, SKEW_7D),
    ("E", "Pessimistic: wider option spreads, 1 pt futures slippage", "E", TT_PESS, True, SKEW_7D),
]
GRID = (0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95)
G = {}                                   # shared with the worker processes (fork)


def _run_pyramid(key):
    res = run_segments(G["segments"], RecoveryConfig(**CHOSEN, **PYR[key]), None)
    return key, res


def _surface(kw, use_term, skew_scale):
    ccfg = CallConfig(strike="delta", delta=0.20, days=7, **kw)
    vs = VolSurface(G["vxn"], G["irx"], ccfg, term=G["term"] if use_term else None,
                    term_fill=TERM_FILL, skew_scale=skew_scale)
    return ccfg, vs


def _run_overlay(args):
    key, pyr, kw, use_term, skew_scale = args
    ccfg, vs = _surface(kw, use_term, skew_scale)
    return key, overlay(G["pyr"][pyr]["trades"], G["segments"], vs, ccfg)


def call_iv_ratio(kw, use_term, skew_scale):
    """Average implied vol of the 20-delta 7-day call / VXN over 2008-2026 trading days."""
    ccfg, vs = _surface(kw, use_term, skew_scale)
    v = G["vxn"].loc["2008-01-02":"2026-11-02"]
    out = []
    for d, x in zip(v.index[1:], v.values[:-1]):          # surface uses the previous close
        ts = pd.Timestamp(d).tz_localize("America/New_York") + pd.Timedelta(hours=12)
        F, T = 20_000.0, 7 / 365
        K = strike_for(F, T, vs.rate(ts), vs, ts, ccfg)
        out.append(vs.sigma(ts, F, K) * 100 / x)
    return float(np.mean(out))


def metrics(eq, year_pnl):
    peak = eq.cummax()
    dd = eq - peak
    t1 = dd.idxmin()
    t0 = eq.loc[:t1].idxmax()
    years = (eq.index[-1] - eq.index[0]).total_seconds() / (365.25 * 86400)
    yr = pd.Series(year_pnl)
    avg = yr.sum() / years
    return dict(total=yr.sum(), avg_per_year=avg, max_drawdown=dd.min(), dd_peak=t0.date(), dd_trough=t1.date(),
                calmar=avg / -dd.min(), worst_year=yr.min(), losing_years=int((yr < 0).sum()))


def with_calls(res, o):
    """Equity and yearly P&L of the pyramid plus the option P&L booked at each unit's exit."""
    tr = res["trades"]
    usd = o.option_pnl_usd * tr.contracts
    exit_t = pd.to_datetime(tr.exit_time)
    yr_opt = usd.groupby(exit_t.dt.year).sum()
    ypnl = {y: res["year_pnl"][y] + yr_opt.get(y, 0.0) for y in YEARS}
    steps = usd.groupby(exit_t).sum().sort_index()
    eq = res["equity"] + steps.reindex(res["equity"].index, fill_value=0.0).cumsum()
    return eq, ypnl, usd, o.option_cost_usd * tr.contracts


# ----------------------------------------------------------------------------- daily combination
def held_contracts(trades, idx):
    end = idx[-1] + pd.Timedelta(days=1)
    held = np.zeros(len(idx))
    ent = pd.to_datetime(trades.entry_time, utc=True).dt.tz_convert(None).dt.normalize()
    ext = pd.to_datetime(trades.exit_time, utc=True, errors="coerce").dt.tz_convert(None).dt.normalize()
    for a, b, c in zip(ent, ext.fillna(end), trades.contracts):
        held[(idx >= a) & (idx < b)] += c
    return pd.Series(held, index=idx)


def to_days(eq, idx):
    d = eq.resample("1D").last().dropna()
    d.index = d.index.tz_convert(None).normalize()
    s = d.reindex(d.index.union(idx)).ffill().reindex(idx).fillna(0.0)
    return s - s.iloc[0]


def third_friday(y, m):
    d = pd.Timestamp(year=y, month=m, day=15)
    return d + pd.Timedelta(days=(4 - d.weekday()) % 7)


def put_extra_fees(P):
    """Extra tastytrade option fees on the puts: each quarter's new put, opened and closed."""
    idx = P.index
    extra = pd.Series(0.0, index=idx)
    rolls = [third_friday(y, m) for y in range(2008, 2027) for m in (3, 6, 9, 12)]
    for r in rolls:
        i = idx.searchsorted(r, side="right") - 1          # the roll day, or the trading day before
        if i < 0 or r > idx[-1]:
            continue
        j = min(i + 1, len(idx) - 1)                       # the day after: the new put only
        mnq = P.notional_rec.iloc[j] / (2.0 * P_TODAY)      # MNQ count at today's index level
        extra.iloc[i] += mnq * (MNQ_FEE - MODEL_PUT_FEE) * 2
    return extra.cumsum()


def stats(pnl, margin):
    hwm = pnl.cummax().clip(lower=0.0)
    dd = hwm - pnl
    cap = margin + dd
    yrs = (pnl.index[-1] - pnl.index[0]).days / 365.25
    avg = pnl.iloc[-1] / yrs
    return dict(profit_per_year=avg, worst_drawdown=dd.max(), drawdown_trough=dd.idxmax().date(),
                calmar=avg / dd.max(), peak_capital=cap.max(), peak_capital_date=cap.idxmax().date(),
                return_on_peak_capital=avg / cap.max())


def rolling_calmar(pnl, years=5):
    rows = []
    starts = pd.date_range(pnl.index[0], pnl.index[-1] - pd.DateOffset(years=years), freq="MS")
    for s in starts:
        w = pnl.loc[s:s + pd.DateOffset(years=years)]
        w = w - w.iloc[0]
        dd = (w.cummax().clip(lower=0.0) - w).max()
        avg = w.iloc[-1] / years
        rows.append(dict(start=s.date(), profit_per_year=avg, worst_drawdown=dd,
                         calmar=avg / dd if dd > 0 else np.nan))
    return pd.DataFrame(rows)


def bootstrap(pnl, n=10_000, block=12, seed=7):
    """Stationary block bootstrap of monthly P&L: Calmar and worst drawdown over the same length."""
    m = pnl.resample("ME").last().diff().dropna().to_numpy()
    T, rng = len(m), np.random.default_rng(seed)
    cal, mdd = np.empty(n), np.empty(n)
    for k in range(n):
        idx = np.empty(T, dtype=int)
        i = rng.integers(T)
        for t in range(T):
            if t and rng.random() < 1.0 / block:
                i = rng.integers(T)
            idx[t] = i
            i = (i + 1) % T
        path = np.concatenate([[0.0], np.cumsum(m[idx])])
        dd = (np.maximum.accumulate(np.maximum(path, 0.0)) - path).max()
        mdd[k] = dd
        cal[k] = path[-1] / (T / 12.0) / dd if dd > 0 else np.nan
    return cal, mdd


def main():
    ap = argparse.ArgumentParser()
    for k in ("dukascopy", "histdata", "hf", "yahoo", "puts_daily"):
        ap.add_argument(f"--{k.replace('_', '-')}", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--name", default="tastytrade")
    a = ap.parse_args()
    out = os.path.join(a.out, a.name)
    os.makedirs(out, exist_ok=True)
    t0 = time.time()

    G["segments"], _, ctx = load_segments(YEARS, a.dukascopy, a.histdata, a.hf, a.yahoo)
    G["vxn"] = load_yahoo(a.yahoo, "VXN")["close"]
    G["irx"] = ctx["irx"]["close"]
    G["term"] = (load_yahoo(a.yahoo, "VIX9D")["close"] / load_yahoo(a.yahoo, "VIX")["close"]).dropna()
    print(f"data loaded ({time.time()-t0:.0f}s)", flush=True)
    with Pool(len(PYR)) as pool:
        G["pyr"] = dict(pool.map(_run_pyramid, list(PYR)))
    print(f"pyramid runs done ({time.time()-t0:.0f}s)", flush=True)
    jobs = [(k, p, kw, t, sk) for k, _, p, kw, t, sk in SCEN]
    jobs += [(f"r{r:.2f}", "B", dict(TT_OPT, vxn_to_atm=r, skew=0.0), False, 1.0) for r in GRID]
    with Pool(8) as pool:
        ov = dict(pool.map(_run_overlay, jobs))
    print(f"call overlays done ({time.time()-t0:.0f}s)", flush=True)

    P = pd.read_csv(a.puts_daily, index_col=0, parse_dates=True)
    idx = P.index
    puts = P.puts_rec - put_extra_fees(P)
    rows, daily, yearly, combos, grid = [], {}, {}, [], []

    def add(name, label, res, pk, o, put_ks=(0, 1, 2, 3)):
        tr = res["trades"]
        c = PYR[pk]
        per_side = (c["fee_bp"] / 1e4 * tr.entry * 20.0 * tr.contracts) if "fee_bp" in c else c["commission"] * tr.contracts
        if o is not None:
            eq, ypnl, usd, cost = with_calls(res, o)
            opt_pnl, opt_cost = float(usd.sum()), float(cost.sum())
            mnq_calls = float((o.calls_sold * tr.contracts * 10).sum())
        else:
            eq, ypnl, opt_pnl, opt_cost, mnq_calls = res["equity"], dict(res["year_pnl"]), 0.0, 0.0, 0.0
        m = metrics(eq, ypnl)
        row = dict(scenario=name, label=label, calls=o is not None, futures_fees=float(2 * per_side.sum()),
                   option_pnl=opt_pnl, option_costs=opt_cost, unit_trades=len(tr),
                   mnq_contracts_traded=float(2 * (tr.contracts * 10).sum()), mnq_calls_sold=mnq_calls,
                   max_units=int(res["units"].max()), **m)
        pyr = to_days(eq, idx)
        fut_margin = held_contracts(tr, idx) * P.ndx * 20.0 * FUT_MARGIN
        cmb = []
        for k in put_ks:
            cmb.append(dict(scenario=name, put_units=k, **stats(pyr + k * puts, fut_margin + k * P.notional_rec * PUT_MARGIN)))
        print(f"  {name:6s} {label[:58]:58s} avg/yr {m['avg_per_year']:>8,.0f}  DD {m['max_drawdown']:>9,.0f}  "
              f"Calmar {m['calmar']:.2f}  (+2 puts {cmb[min(2, len(cmb)-1)]['calmar']:.2f})", flush=True)
        return row, pyr, pd.Series(ypnl), cmb

    for key, label, pk, kw, term, sk in SCEN:
        if key in PYR:                                           # the pyramid alone
            row, pyr, yp, cmb = add(f"{key}0", label + " (no calls)", G["pyr"][key], key, None)
            rows.append(row); daily[f"{key}0"] = pyr; yearly[f"{key}0"] = yp; combos += cmb
        row, pyr, yp, cmb = add(key, label, G["pyr"][pk], pk, ov[key])
        row["call_iv_over_vxn"] = call_iv_ratio(kw, term, sk)
        rows.append(row); daily[key] = pyr; yearly[key] = yp; combos += cmb
    for r in GRID:
        row, pyr, yp, cmb = add(f"r{r:.2f}", f"weekly calls at {r:.2f} x VXN (flat skew), tastytrade costs",
                                G["pyr"]["B"], "B", ov[f"r{r:.2f}"], put_ks=(0, 2))
        grid.append(dict(call_iv_over_vxn=r, option_pnl=row["option_pnl"], option_costs=row["option_costs"],
                         avg_per_year=row["avg_per_year"], max_drawdown=row["max_drawdown"], calmar=row["calmar"],
                         calmar_daily=cmb[0]["calmar"], calmar_with_2_put_units=cmb[1]["calmar"]))
    daily["puts_rec_tastytrade"] = puts
    daily["puts_rec_model"] = P.puts_rec
    daily["notional_rec"] = P.notional_rec
    daily["ndx"] = P.ndx
    pd.DataFrame(rows).round(3).to_csv(os.path.join(out, "scenarios.csv"), index=False)
    pd.DataFrame(combos).round(4).to_csv(os.path.join(out, "combos.csv"), index=False)
    pd.DataFrame(grid).round(4).to_csv(os.path.join(out, "call_iv_breakeven.csv"), index=False)
    pd.DataFrame(yearly).round(0).to_csv(os.path.join(out, "by_year.csv"), index_label="year")
    D = pd.DataFrame(daily)
    D.to_csv(os.path.join(out, "daily.csv"), float_format="%.0f", index_label="date")

    # ------------------------------------------------------------------ robustness
    rob, roll = [], {}
    p2 = 2 * D.puts_rec_tastytrade
    for name, series in [("B0 pyramid, no calls", D["B0"]), ("B0 + 2 put units", D["B0"] + p2),
                         ("C pyramid + calls", D["C"]), ("C + 2 put units", D["C"] + p2),
                         ("D pyramid + calls", D["D"]), ("D + 2 put units", D["D"] + p2),
                         ("A pyramid + calls (as reported)", D["A"]), ("A + 2 put units (as reported)", D["A"] + 2 * D.puts_rec_model)]:
        rc = rolling_calmar(series)
        roll[name] = rc.set_index("start").calmar
        cal, mdd = bootstrap(series)
        halves = {}
        for lab, lo, hi in (("2008-2016", "2008-01-01", "2016-12-31"), ("2017-2026", "2017-01-01", "2026-12-31")):
            w = series.loc[lo:hi]
            w = w - w.iloc[0]
            dd = (w.cummax().clip(lower=0.0) - w).max()
            halves[f"calmar_{lab}"] = w.iloc[-1] / ((w.index[-1] - w.index[0]).days / 365.25) / dd
        full = stats(series, pd.Series(0.0, index=series.index))
        rob.append(dict(series=name, calmar_full=full["calmar"], profit_per_year=full["profit_per_year"],
                        worst_drawdown=full["worst_drawdown"], **halves,
                        rolling5y_min=rc.calmar.min(), rolling5y_median=rc.calmar.median(),
                        rolling5y_max=rc.calmar.max(), rolling5y_share_below_0_2=(rc.calmar < 0.2).mean(),
                        boot_calmar_p05=np.nanpercentile(cal, 5), boot_calmar_p25=np.nanpercentile(cal, 25),
                        boot_calmar_p50=np.nanpercentile(cal, 50), boot_calmar_p75=np.nanpercentile(cal, 75),
                        boot_calmar_p95=np.nanpercentile(cal, 95),
                        boot_dd_p50=np.percentile(mdd, 50), boot_dd_p95=np.percentile(mdd, 95),
                        boot_share_dd_above_hist=(mdd > full["worst_drawdown"]).mean()))
    pd.DataFrame(rob).round(3).to_csv(os.path.join(out, "robustness.csv"), index=False)
    pd.DataFrame(roll).round(3).to_csv(os.path.join(out, "rolling_5y_calmar.csv"), index_label="start")
    print(f"done ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
