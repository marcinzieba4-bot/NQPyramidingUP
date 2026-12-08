"""NQ Recovery Pyramid: the strategy as published on the ZembiHF site, run from 2008 to the last
completed session, with its live state.

One "set" is one $450k account at tastytrade:
  Pyramid  the chosen recovery version. After a >= 5% pullback from the swing high, buy 1 unit when NQ
           climbs back 70% of the fall; add 1 unit at every +1% level above that starting point; every
           unit has its own stop 1% below its entry and is bought again if NQ climbs back through its
           level; sell everything at +20% from the starting point; a close below the wave low cancels
           the campaign and moves the starting point. 1 unit = $100k of NQ at the campaign's start, in
           whole MNQ (2 MNQ at today's prices), tastytrade fees, 0.5 pt slippage, no weekly calls.
           Each calendar year runs on its own: units still open are sold at the last December close.
  Puts     2 units of the quarterly put sleeve (study: Nq3MPutSelling). On each quarterly expiry (third
           Friday of Mar/Jun/Sep/Dec) sell a 3-month at-the-money NQ put on $100k of notional per unit.
           After a loss, the next sale is sized so its premium repays the loss; once NQ closes 5% below
           the strike, the put is delta-hedged with futures until expiry. MNQ options at tastytrade fees.

Outputs in --out: book.json (everything the two pages show), trades.csv (every pyramid unit),
campaigns.csv, put_quarters.csv, daily.csv.

Usage:
    python3 -I src/site_book.py --dukascopy D/dukascopy/USATECHIDXUSD_1min_mid.csv.gz \
        --histdata D/histdata/NSXUSD_1min.csv.gz --hf D/hf_nasdaq60 --yahoo D/yahoo \
        --puts-repo ../Nq3MPutSelling --puts-data D/putstudy_raw --out results/site
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import replace

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from long_history import load_segments, source_for  # noqa: E402
from nq_series import ET, load_yahoo  # noqa: E402
from options_overlay import CallConfig, VolSurface, strike_for  # noqa: E402
from recovery_backtest import ACTIVE, ARMED, SEEK, RecoveryConfig, RecoveryPyramid  # noqa: E402
from run_tastytrade import (CHOSEN, FUT_MARGIN, MNQ_FEE, MODEL_PUT_FEE, P_TODAY, PUT_MARGIN, PYR,  # noqa: E402
                            SKEW_7D, TERM_FILL, TT_OPT, bootstrap, rolling_calmar)

NAME = "NQ Recovery Pyramid"
SLUG = "nq-recovery-pyramid"
ACCOUNT = 450_000.0        # one set: 1 pyramid unit + 2 put units
UNIT = 100_000.0
PUT_UNITS = 2
CALL_GATE = 0.80           # sell weekly 20-delta calls only when their IV is at least this x VXN
HEDGE_TRIGGER = 0.05
PYR_CFG = RecoveryConfig(**CHOSEN, **PYR["B"])
STATE_TEXT = {SEEK: "Waiting for a 5% pullback", ARMED: "Pullback armed: waiting for the 70% recovery",
              ACTIVE: "Campaign running"}


# ----------------------------------------------------------------------------- dates
def last_session(now=None):
    """Last completed US session: today once it is past 16:30 ET, else the previous weekday."""
    et = (pd.Timestamp.now(tz="UTC") if now is None else now).tz_convert(ET)
    d = et.normalize().tz_localize(None)
    if et.hour * 60 + et.minute < 16 * 60 + 30:
        d -= pd.Timedelta(days=1)
    while d.weekday() >= 5:
        d -= pd.Timedelta(days=1)
    return d


def third_friday(y, m):
    d = pd.Timestamp(year=y, month=m, day=15)
    return d + pd.Timedelta(days=(4 - d.weekday()) % 7)


def next_quarterly_expiry(d):
    for y in (d.year, d.year + 1):
        for m in (3, 6, 9, 12):
            e = third_friday(y, m)
            if e > d:
                return e


def year_done(last_day):
    end = pd.Timestamp(last_day.year, 12, 31)
    while end.weekday() >= 5:
        end -= pd.Timedelta(days=1)
    return pd.Timestamp(last_day) >= end


# ----------------------------------------------------------------------------- pyramid
def run_pyramid(segments, metas, cfg):
    """recovery_backtest.run_segments() in independent-year mode, except that the current year is left
    open: its engine comes back with the units still held. Trades and campaigns carry their year."""
    eq_parts, unit_parts, year_pnl, trades, camps = [], [], {}, [], []
    offset, eng = 0.0, None
    for i, (bars, meta) in enumerate(zip(segments, metas)):
        O, H, L, C = (bars[c].to_numpy(float) for c in ("open", "high", "low", "close"))
        ts = bars.index
        year = int(meta["year"])
        eng = RecoveryPyramid(cfg, O[0])
        eq = np.empty(len(O))
        un = np.empty(len(O), dtype=np.int32)
        for j in range(len(O)):
            eng.bar(ts[j], O[j], H[j], L[j], C[j])
            eq[j] = eng.equity(C[j])
            un[j] = eng.n_units
        live = i == len(segments) - 1 and not year_done(meta["last_day"])
        if not live:
            eng.finish(ts[-1], C[-1], "closed at year end")
            eq[-1] = eng.equity(C[-1])
        year_pnl[year] = float(eq[-1])
        eq_parts.append(pd.Series(eq + offset, index=ts))
        unit_parts.append(pd.Series(un, index=ts))
        trades += [t + (year,) for t in eng.trades]
        camps += [dict(c, year=year) for c in eng.campaigns]
        offset += eq[-1]
    tr = pd.DataFrame(trades, columns=["campaign", "level", "entry_time", "entry", "exit_time", "exit",
                                       "pnl_usd", "reason", "contracts", "year"])
    return dict(equity=pd.concat(eq_parts), units=pd.concat(unit_parts), year_pnl=year_pnl,
                trades=tr, campaigns=pd.DataFrame(camps), engine=eng, live=live,
                last_close=float(segments[-1]["close"].iloc[-1]), last_ts=segments[-1].index[-1])


def open_units(eng, price):
    rows = []
    for k, u in sorted(eng.units.items()):
        rows.append(dict(level=k, entry_time=u["ets"], entry=u["entry"], stop=u["stop"],
                         mnq=round(eng.pv / 2.0), open_pnl=(price - u["basis"]) * eng.pv + u["banked"]))
    return rows


def pyramid_state(eng, cfg, price, ratio):
    """What the pyramid holds and the price levels it is waiting for (model and front-month NQ terms)."""
    fm = lambda x: None if x is None else float(x) * ratio  # noqa: E731
    mnq = lambda p: max(1, round(cfg.unit_notional / (p * cfg.point_value) / cfg.lot))  # noqa: E731  MNQ per unit
    s = dict(code=eng.state, text=STATE_TEXT[eng.state], price=price, price_fm=fm(price),
             swing_high=eng.H, swing_high_fm=fm(eng.H))
    if eng.state == SEEK:
        arm = eng.H * (1 - cfg.pullback)
        s.update(arm_level=arm, arm_level_fm=fm(arm), to_arm_pct=(arm / price - 1) * 100,
                 off_high_pct=(price / eng.H - 1) * 100, mnq_per_unit=mnq(arm))
    elif eng.state == ARMED:
        T = eng.L + cfg.retrace * (eng.H - eng.L)
        s.update(wave_low=eng.L, wave_low_fm=fm(eng.L), entry_level=T, entry_level_fm=fm(T),
                 to_entry_pct=(T / price - 1) * 100, pullback_pct=(1 - eng.L / eng.H) * 100,
                 off_high_pct=(price / eng.H - 1) * 100, mnq_per_unit=mnq(T))
    else:
        c = eng.camp
        tgt = eng.target()
        free = [k for k in range(max(eng.kidx(price) + 1, 0), eng.kidx(tgt) + 1) if k not in eng.units
                and eng.lvl(k) < tgt]
        nxt = eng.lvl(free[0]) if free else None
        units = open_units(eng, price)
        s.update(start_level=eng.P0, start_level_fm=fm(eng.P0), target=tgt, target_fm=fm(tgt),
                 to_target_pct=(tgt / price - 1) * 100, wave_low=eng.L, wave_low_fm=fm(eng.L),
                 wave_high=c["wave_high"], pullback_pct=c["pullback_pct"],
                 campaign_start=str(c["start"].tz_convert(ET).date()), entries=c["entries"],
                 stopouts=c["stopouts"], max_units=c["max_units"], units=units, n_units=len(units),
                 mnq_per_unit=round(eng.pv / 2.0),
                 mnq_held=sum(u["mnq"] for u in units),
                 open_pnl=sum(u["open_pnl"] for u in units),
                 campaign_pnl=eng.cash - c["cash0"] + sum((price - u["basis"]) * eng.pv for u in eng.units.values()),
                 next_add=nxt, next_add_fm=fm(nxt), to_next_add_pct=None if nxt is None else (nxt / price - 1) * 100,
                 nearest_stop=max((u["stop"] for u in eng.units.values()), default=None))
        if s["nearest_stop"] is not None:
            s["nearest_stop_fm"] = fm(s["nearest_stop"])
            s["to_nearest_stop_pct"] = (s["nearest_stop"] / price - 1) * 100
    return s


# ----------------------------------------------------------------------------- puts
def load_puts(repo, raw, asof):
    sys.path.insert(0, os.path.abspath(repo))
    from nqput import analysis as A  # noqa: E402
    from nqput.backtest import MarketParams, _option_path  # noqa: E402
    from nqput.data import load_market_data  # noqa: E402
    from nqput.volmodel import VolParams  # noqa: E402
    from pathlib import Path
    df = load_market_data(Path(raw))
    df = df[df.index <= asof]
    vp, mp = VolParams(), MarketParams()
    big = replace(mp, capital=1e12, base_notional=UNIT)
    ctx = A.Context(df, vp, big)
    rec = A.recovery_campaigns(df, vp, mp, "2008-01-01", UNIT, sizing=A.RECOVER, structure=A.NAKED,
                               hedge=A.H5_LATCH, ctx=ctx)
    return dict(A=A, ctx=ctx, rec=rec, df=df, vp=vp, mp=big, option_path=_option_path)


def put_fee(notional):
    """Extra tastytrade fee on one quarter's put (open + close), over the study's $2.50 per NQ option."""
    return notional / (2.0 * P_TODAY) * (MNQ_FEE - MODEL_PUT_FEE) * 2


def put_series(P, idx):
    run = P["rec"]["run"]
    pnl = run.daily - P["mp"].capital                   # cumulative P&L per $100k put unit
    pnl = pnl.reindex(pnl.index.union(idx)).ffill().reindex(idx).fillna(0.0)
    notional = np.zeros(len(idx))
    fees = pd.Series(0.0, index=idx)
    for r in run.cycles.itertuples():
        m = (idx >= r.entry) & (idx <= r.expiry)
        notional[m] = np.maximum(notional[m], r.notional)
        i = idx.searchsorted(r.entry)
        if i < len(idx):
            fees.iloc[i] += put_fee(r.notional)
    return pnl - fees.cumsum(), pd.Series(notional, index=idx)


def put_quarters(P):
    led = P["rec"]["ledger"].copy()
    cyc = P["rec"]["run"].cycles.set_index(pd.to_datetime(P["rec"]["run"].cycles.entry).dt.date)
    led["strike"] = [float(cyc.loc[e, "K1"]) for e in led.entry]
    led["nq_at_expiry"] = [float(cyc.loc[e, "S_T"]) for e in led.entry]
    led["fees_tt"] = [put_fee(n) for n in led.notional_usd]
    k = PUT_UNITS
    out = pd.DataFrame(dict(entry=led.entry.astype(str), expiry=led.expiry.astype(str), status=led.status,
                            strike=led.strike.round(0), nq_at_expiry=led.nq_at_expiry.round(0),
                            size_x=led.size_x, notional=(k * led.notional_usd).round(0),
                            mnq_puts=(k * led.notional_usd / (2.0 * led.strike)).round(1),
                            premium=(k * led.premium_usd).round(0), outcome=led.outcome,
                            hedge_pnl=(k * led.hedge_pnl_usd).round(0),
                            pnl=(k * (led.pnl_usd - led.fees_tt)).round(0)))
    return out


def put_state(P, asof):
    A, ctx, rec, vp = P["A"], P["ctx"], P["rec"], P["vp"]
    run = rec["run"]
    last = run.cycles.iloc[-1]
    u = {x.cycle.entry: x for x in ctx.units(A.NAKED, A.H5_LATCH)}[last.entry]
    c = u.cycle
    K = float(u.info["K1"])
    V, D, sig = P["option_path"](c, K, vp)
    trig = K * (1 - HEDGE_TRIGGER)
    hit = np.where(c.F < trig)[0]
    per_unit_nq = last.notional / (c.F0 * 20.0)
    s = dict(open=bool(last.open), entry=str(last.entry.date()), expiry=str(last.expiry.date()), strike=K,
             size_x=float(last.mult), notional=PUT_UNITS * float(last.notional),
             mnq_puts=PUT_UNITS * per_unit_nq * 10, premium=PUT_UNITS * float(last.premium_usd),
             futures=float(c.F[-1]), ndx=float(c.S[-1]), days_left=int((last.expiry - asof).days),
             put_value_pts=float(V[-1]), put_delta=float(D[-1]), iv=float(sig[-1]),
             pnl_to_date=PUT_UNITS * (float(last.pnl_usd) - put_fee(float(last.notional))),
             hedge_trigger=trig, to_trigger_pct=(trig / float(c.F[-1]) - 1) * 100,
             hedged=bool(len(hit)), hedge_since=str(c.dates[hit[0]].date()) if len(hit) else None,
             hedge_mnq_short=PUT_UNITS * per_unit_nq * 10 * abs(float(D[-1])) if len(hit) else 0.0,
             moneyness_pct=(float(c.F[-1]) / K - 1) * 100)
    # the next sale: size so its premium repays the sleeve's drawdown (if NQ stays where it is)
    eq = run.daily
    settled = run.cycles[~run.cycles.open]
    hwm = max(1e12, float(settled.equity.max()) if len(settled) else 1e12)
    deficit = max(0.0, hwm - float(eq.iloc[-1]))
    snap = A.live_snapshot(ctx)
    q = next(x for x in snap["indicative_quotes"] if x["days"] == 91)
    p = max(q["atm_put_pct"] - (0.005 * q["atm_put_pts"] / max(q["atm_iv"], 1e-6) / q["futures"]) - 0.125 / q["futures"], 1e-4)
    size = 1.0 + deficit / (UNIT * p)
    nxt = next_quarterly_expiry(asof)
    s["next_roll"] = dict(date=str(nxt.date()), expiry=str(next_quarterly_expiry(nxt).date()),
                          atm_iv=q["atm_iv"], premium_pct=q["atm_put_pct"] * 100, deficit=PUT_UNITS * deficit,
                          size_x=size, notional=PUT_UNITS * size * UNIT,
                          mnq_puts=PUT_UNITS * size * UNIT / (2.0 * q["futures"]),
                          premium=PUT_UNITS * size * UNIT * q["atm_put_pct"])
    return s


# ----------------------------------------------------------------------------- weekly-call filter
def call_filter(yahoo, irx, asof):
    vxn = load_yahoo(yahoo, "VXN")["close"]
    term = (load_yahoo(yahoo, "VIX9D")["close"] / load_yahoo(yahoo, "VIX")["close"]).dropna()
    vxn, term = vxn[vxn.index <= asof], term[term.index <= asof]
    ccfg = CallConfig(strike="delta", delta=0.20, days=7, **TT_OPT)
    vs = VolSurface(vxn, irx, ccfg, term=term, term_fill=TERM_FILL, skew_scale=SKEW_7D)
    ts = (asof + pd.Timedelta(days=1)).tz_localize(ET) + pd.Timedelta(hours=12)
    F, T = 20_000.0, 7 / 365
    K = strike_for(F, T, vs.rate(ts), vs, ts, ccfg)
    ratio = vs.sigma(ts, F, K) * 100 / float(vxn.iloc[-1])
    return dict(vxn=float(vxn.iloc[-1]), vix9d_vix=float(term.iloc[-1]), model_ratio=float(ratio),
                gate=CALL_GATE, sell=bool(ratio >= CALL_GATE))


# ----------------------------------------------------------------------------- statistics
def drawdown_info(pnl):
    hwm = pnl.cummax().clip(lower=0.0)
    dd = hwm - pnl
    t1 = dd.idxmax()
    peak_val = hwm.loc[t1]
    before = pnl.loc[:t1]
    t0 = before[before >= peak_val - 1e-6].index[-1] if (before >= peak_val - 1e-6).any() else pnl.index[0]
    after = pnl.loc[t1:]
    rec = after[after >= peak_val].index
    under = dd > 1e-6
    runs, start, longest = [], None, (0, None, None)
    for d, u in under.items():
        if u and start is None:
            start = d
        elif not u and start is not None:
            runs.append((start, d))
            start = None
    if start is not None:
        runs.append((start, None))
    for a, b in runs:
        days = ((b if b is not None else pnl.index[-1]) - a).days
        if days > longest[0]:
            longest = (days, a, b)
    return dict(worst=float(dd.max()), peak=str(t0.date()), trough=str(t1.date()),
                recovered=str(rec[0].date()) if len(rec) else None,
                longest_underwater_days=int(longest[0]),
                longest_underwater_from=str(longest[1].date()) if longest[1] is not None else None,
                longest_underwater_to=str(longest[2].date()) if longest[2] is not None else "still under",
                current=float(dd.iloc[-1]))


def full_stats(pnl, margin, account):
    yrs = (pnl.index[-1] - pnl.index[0]).days / 365.25
    avg = float(pnl.iloc[-1]) / yrs
    dd = drawdown_info(pnl)
    cap = margin + (pnl.cummax().clip(lower=0.0) - pnl)
    d = pnl.diff().dropna() / account
    m = pnl.resample("ME").last().diff()
    m.iloc[0] = pnl.resample("ME").last().iloc[0]
    y = pnl.resample("YE").last().diff()
    y.iloc[0] = pnl.resample("YE").last().iloc[0]
    w = pnl.resample("W-FRI").last().diff().dropna()
    down = np.sqrt(np.mean(np.minimum(d.to_numpy(), 0.0) ** 2))
    return dict(
        start=str(pnl.index[0].date()), end=str(pnl.index[-1].date()), years=yrs,
        total=float(pnl.iloc[-1]), profit_per_year=avg, return_pct=avg / account * 100,
        max_dd=dd["worst"], max_dd_pct=dd["worst"] / account * 100, dd_peak=dd["peak"], dd_trough=dd["trough"],
        dd_recovered=dd["recovered"], calmar=avg / dd["worst"],
        longest_underwater_days=dd["longest_underwater_days"], longest_underwater_from=dd["longest_underwater_from"],
        longest_underwater_to=dd["longest_underwater_to"], current_dd=dd["current"],
        sharpe=float(d.mean() / d.std() * math.sqrt(252)), sortino=float(d.mean() / down * math.sqrt(252)),
        vol_pct=float(d.std() * math.sqrt(252) * 100),
        worst_day=float(d.min() * account), worst_day_date=str(d.idxmin().date()),
        best_day=float(d.max() * account),
        worst_week=float(w.min()), worst_month=float(m.min()), worst_month_date=m.idxmin().strftime("%Y-%m"),
        best_month=float(m.max()), best_month_date=m.idxmax().strftime("%Y-%m"),
        worst_year=float(y.min()), worst_year_date=int(y.idxmin().year),
        best_year=float(y.max()), best_year_date=int(y.idxmax().year),
        pos_months_pct=float((m > 0).mean() * 100), pos_years_pct=float((y > 0).mean() * 100),
        losing_years=int((y < 0).sum()), n_years=int(len(y)),
        peak_capital=float(cap.max()), peak_capital_date=str(cap.idxmax().date()),
        avg_margin=float(margin.mean()), max_margin=float(margin.max()))


def robustness(pnl):
    rc = rolling_calmar(pnl)
    cal, mdd = bootstrap(pnl)
    halves = []
    mid = pnl.index[0] + (pnl.index[-1] - pnl.index[0]) / 2
    for lo, hi in ((pnl.index[0], mid), (mid, pnl.index[-1])):
        w = pnl.loc[lo:hi]
        w = w - w.iloc[0]
        dd = (w.cummax().clip(lower=0.0) - w).max()
        halves.append(dict(start=str(w.index[0].date()), end=str(w.index[-1].date()),
                           calmar=float(w.iloc[-1] / ((w.index[-1] - w.index[0]).days / 365.25) / dd)))
    full_dd = float((pnl.cummax().clip(lower=0.0) - pnl).max())
    return dict(halves=halves,
                rolling5y=dict(min=float(rc.calmar.min()), median=float(rc.calmar.median()),
                               max=float(rc.calmar.max()), below_0_2=float((rc.calmar < 0.2).mean() * 100),
                               series=[[str(a), round(float(b), 3)] for a, b in zip(rc.start, rc.calmar)]),
                bootstrap=dict(calmar_p05=float(np.nanpercentile(cal, 5)), calmar_p50=float(np.nanpercentile(cal, 50)),
                               calmar_p95=float(np.nanpercentile(cal, 95)), dd_p50=float(np.percentile(mdd, 50)),
                               dd_p95=float(np.percentile(mdd, 95)),
                               dd_worse_than_hist_pct=float((mdd > full_dd).mean() * 100)))


def trade_stats(tr):
    pnl = tr.pnl_usd
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    return dict(n=int(len(tr)), per_year=float(len(tr) / max(1, tr.year.nunique())),
                win_rate=float((pnl > 0).mean() * 100), avg_win=float(wins.mean()) if len(wins) else 0.0,
                avg_loss=float(losses.mean()) if len(losses) else 0.0,
                profit_factor=float(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
                best=float(pnl.max()), worst=float(pnl.min()),
                by_reason={k: dict(n=int((tr.reason == k).sum()), pnl=float(pnl[tr.reason == k].sum()))
                           for k in tr.reason.unique()})


def period_pnl(series, asof):
    def since(t):
        s = series[series.index <= t]
        return float(series.iloc[-1] - (s.iloc[-1] if len(s) else 0.0))
    q0 = pd.Timestamp(asof.year, 3 * ((asof.month - 1) // 3) + 1, 1) - pd.Timedelta(days=1)
    return dict(ytd=since(pd.Timestamp(asof.year - 1, 12, 31)), qtd=since(q0),
                mtd=since(pd.Timestamp(asof.year, asof.month, 1) - pd.Timedelta(days=1)),
                d1=float(series.iloc[-1] - series.iloc[-2]), y1=since(asof - pd.DateOffset(years=1)),
                y3=since(asof - pd.DateOffset(years=3)), inception=float(series.iloc[-1]))


# ----------------------------------------------------------------------------- main
def r0(x):
    return None if x is None or (isinstance(x, float) and not math.isfinite(x)) else round(float(x))


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if not math.isfinite(float(o)) else round(float(o), 4)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return str(o)
    return o


def main():
    ap = argparse.ArgumentParser()
    for k in ("dukascopy", "histdata", "hf", "yahoo", "puts_repo", "puts_data"):
        ap.add_argument(f"--{k.replace('_', '-')}", required=True)
    ap.add_argument("--out", default="results/site")
    ap.add_argument("--asof", default=None, help="last session to use (default: last completed session)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    asof = pd.Timestamp(a.asof) if a.asof else last_session()
    years = list(range(2008, asof.year + 1))
    segments, metas, ctx = load_segments(years, a.dukascopy, a.histdata, a.hf, a.yahoo, last_date=asof)
    asof = pd.Timestamp(ctx["last_date"])
    print(f"data to {asof.date()} ({time.time() - t0:.0f}s)", flush=True)

    # --- pyramid
    pyr = run_pyramid(segments, metas, PYR_CFG)
    eng = pyr["engine"]
    if len(pyr["campaigns"]):           # the engine's label predates the +20% version
        pyr["campaigns"]["outcome"] = pyr["campaigns"]["outcome"].replace(
            "+12% target", f"+{PYR_CFG.take_profit * 100:g}% target")
    pyr["trades"]["reason"] = pyr["trades"]["reason"].replace({"cancel": "new low", "end": "year end"})
    nqf = ctx["nqf"]["close"]
    ratio = float(nqf.loc[:asof].iloc[-1]) / pyr["last_close"]
    print(f"pyramid done ({time.time() - t0:.0f}s): {len(pyr['trades'])} closed unit trades, "
          f"{eng.n_units} open, state {eng.state}", flush=True)

    # --- puts
    P = load_puts(a.puts_repo, a.puts_data, asof)
    print(f"puts done ({time.time() - t0:.0f}s): {len(P['rec']['ledger'])} quarters", flush=True)

    # --- daily book
    ndx = ctx["ndx"]["close"]
    idx = pd.bdate_range(pd.Timestamp(metas[0]["first_day"]), asof)
    idx = idx[idx.isin(ndx.index)]
    d = pyr["equity"].resample("1D").last().dropna()
    d.index = d.index.tz_convert(None).normalize()
    pyr_d = d.reindex(d.index.union(idx)).ffill().reindex(idx).fillna(0.0)
    puts1, put_notional1 = put_series(P, idx)
    puts_d, put_notional = PUT_UNITS * puts1, PUT_UNITS * put_notional1
    book = pyr_d + puts_d
    tr_all = pyr["trades"].copy()
    held = np.zeros(len(idx))
    ent = pd.to_datetime(tr_all.entry_time, utc=True).dt.tz_convert(None).dt.normalize()
    ext = pd.to_datetime(tr_all.exit_time, utc=True).dt.tz_convert(None).dt.normalize()
    for x, y, c in zip(ent, ext, tr_all.contracts):
        held[(idx >= x) & (idx < y)] += c
    for u in eng.units.values():
        held[idx >= u["ets"].tz_convert(None).normalize()] += eng.pv / 20.0
    ndx_i = ndx.reindex(ndx.index.union(idx)).ffill().reindex(idx)
    fut_margin = pd.Series(held, index=idx) * ndx_i * 20.0 * FUT_MARGIN
    margin = fut_margin + put_notional * PUT_MARGIN
    daily = pd.DataFrame(dict(book=book, pyramid=pyr_d, puts=puts_d, margin=margin, ndx=ndx_i,
                              nq_contracts=held, put_notional=put_notional))
    daily.round(2).to_csv(os.path.join(a.out, "daily.csv"), index_label="date")

    stats = dict(book=full_stats(book, margin, ACCOUNT), pyramid=full_stats(pyr_d, fut_margin, ACCOUNT),
                 puts=full_stats(puts_d, put_notional * PUT_MARGIN, ACCOUNT))
    rob = robustness(book)
    mm = book.resample("ME").last()
    monthly = mm.diff()
    monthly.iloc[0] = mm.iloc[0]
    mon = {}
    for t, v in monthly.items():
        mon.setdefault(str(t.year), [None] * 12)[t.month - 1] = round(float(v) / ACCOUNT * 100, 2)
    corr = float(pyr_d.resample("ME").last().diff().corr(puts_d.resample("ME").last().diff()))

    # yearly table
    yrs = []
    ndx_y = ndx.resample("YE").last()
    for y in years:
        w = (book.index.year == y)
        if not w.any():
            continue
        b0 = book[book.index.year < y].iloc[-1] if (book.index.year < y).any() else 0.0
        p0 = pyr_d[pyr_d.index.year < y].iloc[-1] if (pyr_d.index.year < y).any() else 0.0
        q0 = puts_d[puts_d.index.year < y].iloc[-1] if (puts_d.index.year < y).any() else 0.0
        seg = book[w] - b0
        ddy = float((np.maximum.accumulate(np.maximum(seg.to_numpy(), 0.0)) - seg.to_numpy()).max())
        prev = ndx_y[ndx_y.index.year == y - 1]
        nd = (float(ndx_y[ndx_y.index.year == y].iloc[-1]) / float(prev.iloc[-1]) - 1) * 100 if len(prev) else None
        cy = pyr["campaigns"][pyr["campaigns"].year == y] if len(pyr["campaigns"]) else pd.DataFrame()
        ty = tr_all[tr_all.year == y]
        yrs.append(dict(year=y, pyramid=r0(pyr_d[w].iloc[-1] - p0), puts=r0(puts_d[w].iloc[-1] - q0),
                        book=r0(book[w].iloc[-1] - b0), book_pct=round(float(book[w].iloc[-1] - b0) / ACCOUNT * 100, 2),
                        max_dd_in_year=r0(ddy), ndx_pct=None if nd is None else round(nd, 2),
                        campaigns=int(len(cy)) + (1 if (y == asof.year and eng.state == ACTIVE) else 0),
                        unit_trades=int(len(ty)), source=source_for(y)))

    # trades, campaigns, put quarters
    tr = tr_all.copy()
    tr["entry_time"] = pd.to_datetime(tr.entry_time, utc=True).dt.tz_convert(ET).dt.strftime("%Y-%m-%d %H:%M")
    tr["exit_time"] = pd.to_datetime(tr.exit_time, utc=True).dt.tz_convert(ET).dt.strftime("%Y-%m-%d %H:%M")
    tr["mnq"] = (tr.contracts * 10).round().astype(int)
    tr["stop"] = tr.entry * (1 - PYR_CFG.stop)
    tr = tr[["year", "campaign", "level", "entry_time", "entry", "stop", "exit_time", "exit", "reason", "mnq",
             "pnl_usd"]].round(dict(entry=2, stop=2, exit=2, pnl_usd=0))
    tr.to_csv(os.path.join(a.out, "trades.csv"), index=False)
    cp = pyr["campaigns"].copy()
    if len(cp):
        for col in ("start", "end"):
            cp[col] = pd.to_datetime(cp[col], utc=True).dt.tz_convert(ET).dt.strftime("%Y-%m-%d")
        cp = cp[["year", "id", "start", "end", "wave_high", "wave_low", "pullback_pct", "start_price", "target",
                 "entries", "stopouts", "max_units", "outcome", "pnl_usd"]].round(
            dict(wave_high=2, wave_low=2, pullback_pct=2, start_price=2, target=2, pnl_usd=0))
    cp.to_csv(os.path.join(a.out, "campaigns.csv"), index=False)
    pq = put_quarters(P)
    pq.to_csv(os.path.join(a.out, "put_quarters.csv"), index=False)

    # --- live
    pstate = pyramid_state(eng, PYR_CFG, pyr["last_close"], ratio)
    qstate = put_state(P, asof)
    cf = call_filter(a.yahoo, ctx["irx"]["close"], asof)
    perf = {k: {kk: dict(usd=r0(vv), pct=round(vv / ACCOUNT * 100, 2)) for kk, vv in period_pnl(s, asof).items()}
            for k, s in (("book", book), ("pyramid", pyr_d), ("puts", puts_d))}
    this_year = tr[tr.year == asof.year].to_dict("records")
    camps_now = cp[cp.year == asof.year].to_dict("records") if len(cp) else []
    weekly = daily[daily.index.weekday == 4]
    if weekly.index[-1] != daily.index[-1]:
        weekly = pd.concat([weekly, daily.iloc[[-1]]])
    hwm = book.cummax().clip(lower=0.0)
    out = dict(
        name=NAME, slug=SLUG, asof=str(asof.date()), generated_at=pd.Timestamp.now(tz="UTC").isoformat(),
        account=ACCOUNT, unit=UNIT, put_units=PUT_UNITS, call_gate=CALL_GATE,
        config=dict(pullback=PYR_CFG.pullback, retrace=PYR_CFG.retrace, take_profit=PYR_CFG.take_profit,
                    step=PYR_CFG.step, stop=PYR_CFG.stop, slippage=PYR_CFG.slippage, fee_bp=PYR_CFG.fee_bp,
                    mnq_fee=MNQ_FEE, fut_margin=FUT_MARGIN, put_margin=PUT_MARGIN, hedge_trigger=HEDGE_TRIGGER),
        stats=stats, robustness=rob, monthly_corr=corr, trades_stats=trade_stats(tr_all.assign(year=tr_all.year)),
        put_summary=dict(quarters=int((pq.status == "settled").sum()),
                         otm=int((pq.outcome == "expired OTM").sum()),
                         losses=int((pq.pnl < 0).sum()), max_size_x=float(pq.size_x.max()),
                         max_notional=float(pq.notional.max()),
                         max_notional_date=str(pq.entry[pq.notional.idxmax()])),
        pyramid_summary=dict(campaigns=int(len(cp)), max_units=int(pyr["units"].max()),
                             outcomes={k: int(v) for k, v in cp.outcome.value_counts().items()} if len(cp) else {},
                             days_in_market_pct=float((daily.nq_contracts > 0).mean() * 100)),
        yearly=yrs, monthly=mon,
        equity=dict(dates=[str(t.date()) for t in weekly.index], book=[r0(v) for v in weekly.book],
                    pyramid=[r0(v) for v in weekly.pyramid], puts=[r0(v) for v in weekly.puts],
                    dd=[r0(v) for v in (hwm - book).reindex(weekly.index)],
                    ndx=[round(float(v), 1) for v in weekly.ndx]),
        campaigns=cp.to_dict("records") if len(cp) else [], put_quarters=pq.to_dict("records"),
        live=dict(pyramid=pstate, puts=qstate, calls=cf, perf=perf, front_month_ratio=ratio,
                  front_month=float(nqf.loc[:asof].iloc[-1]), trades_this_year=this_year,
                  campaigns_this_year=camps_now, year_end=str(pd.Timestamp(asof.year, 12, 31).date())),
    )
    with open(os.path.join(a.out, "book.json"), "w") as f:
        json.dump(clean(out), f, separators=(",", ":"), default=str)
    b = stats["book"]
    print(f"book {b['start']}..{b['end']}: {b['profit_per_year']:,.0f}/yr, max DD {b['max_dd']:,.0f}, "
          f"Calmar {b['calmar']:.2f}, Sharpe {b['sharpe']:.2f}; YTD {perf['book']['ytd']['pct']:+.2f}% "
          f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
