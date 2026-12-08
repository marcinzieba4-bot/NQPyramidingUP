"""QQQ Recovery Book: the strategy as published on the ZembiHF site, run from 2008 to the last completed
session, with its live state. (The page id stays nq-recovery-pyramid, from the first, MNQ version.)

One "set" is one $450k tastytrade account. Both sleeves trade the same underlying, QQQ, so they net into one
position:
  Pyramid  the chosen recovery version, in QQQ shares. After a >= 5% pullback from the swing high, buy 1 unit
           when the Nasdaq-100 climbs back 70% of the fall; add 1 unit at every +1% level above that starting
           point; every unit has its own stop 1% below its entry and is bought again if the price climbs back
           through its level; sell everything at +20% from the starting point; a trade below the wave low
           cancels the campaign and moves the starting point. 1 unit = $100k of QQQ at the campaign's start.
           QQQ stops and buy-stops work in regular hours only (9:30-16:00 ET), so the engine sees regular-hours
           bars only and an overnight gap fills at the open. Each calendar year runs on its own: units still
           open are sold at the last December close.
  Puts     2 units of the quarterly put sleeve (study: Nq3MPutSelling), on QQQ options. On each quarterly
           expiry (third Friday of Mar/Jun/Sep/Dec) sell a 3-month at-the-money-forward put on $100k of
           notional per unit, rounded to whole QQQ contracts. After a loss, the next sale is sized so its
           premium repays the loss; once the index closes 5% below the strike, the put is delta-hedged until
           expiry by selling QQQ shares - the pyramid's shares first, so the hedge and the pyramid are one
           net QQQ position.
  Carry    holding QQQ instead of futures: the 0.20% expense ratio on long shares, margin interest (T-bills +
           2.5%) on whatever the net position borrows beyond the account, and the T-bill rate on a net short
           (short proceeds earn nothing). Interest on the account's own cash is not counted, as for futures.

Prices: the same Nasdaq-100 series as the MNQ version (the rolled NQ contract, 1-minute bars from 2011, hourly
before), which QQQ follows to within its expense ratio and dividends (the carry term). QQQ-equivalent prices
are the series times that day's QQQ / series ratio. For comparison the script also runs the MNQ version
(23-hour futures, MNQ options) and stores its statistics under "compare".

Outputs in --out: book.json (everything the two pages show), trades.csv (every pyramid unit), campaigns.csv,
put_quarters.csv, daily.csv.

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

NAME = "QQQ Recovery Book"
SLUG = "nq-recovery-pyramid"
ACCOUNT = 450_000.0        # one set: 1 pyramid unit + 2 put units
UNIT = 100_000.0
PUT_UNITS = 2
CALL_GATE = 0.80           # sell weekly 20-delta calls only when their IV is at least this x VXN
HEDGE_TRIGGER = 0.05
# QQQ at tastytrade
QQQ_FEE_BP = 0.15          # shares: $0 commission; regulatory fees on sales, bp of notional per side (rounded up)
QQQ_SLIP = 0.5             # index points per stop fill (0.2 bp, about a cent on QQQ), as on MNQ
QQQ_EXPENSE = 0.0020       # QQQ expense ratio, a year
TT_DEBIT_RATE = 0.0675     # tastytrade margin rate (one flat rate), Dec 2026
MARGIN_SPREAD = 0.025      # margin rate over T-bills, used for the whole history (6.75% vs 4.2% T-bills, Dec 2026)
PM_MOVE = 0.15             # portfolio margin on a broad-index ETF: the loss in a 15% move
OPT_OPEN, OPT_CAP, OPT_OTHER = 1.00, 10.00, 0.25   # QQQ options: $1 a contract to open (at most $10 a leg),
                                                   # $0 to close; clearing + regulatory fees, both ways
MODEL_OPT_FEE = 2.50       # the put study already charges $2.50 per NQ-option equivalent ($20 x index), once
SHARES = 100               # shares per QQQ option
RTH = (9 * 60 + 30, 16 * 60)
PYR_CFG = RecoveryConfig(**CHOSEN, fee_bp=QQQ_FEE_BP, slippage=QQQ_SLIP, lot=None)
MNQ_CFG = RecoveryConfig(**CHOSEN, **PYR["B"])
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


def daily(series):
    """Last value of each day of a bar series (UTC days: a regular session never crosses one)."""
    d = series.resample("1D").last().dropna()
    d.index = d.index.tz_convert(None).normalize()
    return d


def on_days(s, idx):
    """A daily series carried forward onto the trading days idx (0 before it starts)."""
    return s.reindex(s.index.union(idx)).ffill().reindex(idx).fillna(0.0)


# ----------------------------------------------------------------------------- pyramid
def rth(bars):
    """Regular-hours bars only (9:30-16:00 ET, weekdays): QQQ stops and buy-stops do not work overnight."""
    loc = bars.index.tz_convert(ET)
    tod = loc.hour * 60 + loc.minute
    return bars[(tod >= RTH[0]) & (tod < RTH[1]) & (loc.weekday < 5)]


def run_pyramid(segments, metas, cfg):
    """recovery_backtest.run_segments() in independent-year mode, except that the current year is left
    open: its engine comes back with the units still held. Trades and campaigns carry their year; expo is
    the dollar value of the units held after every bar."""
    eq_parts, unit_parts, ex_parts, year_pnl, trades, camps = [], [], [], {}, [], []
    offset, eng = 0.0, None
    for i, (bars, meta) in enumerate(zip(segments, metas)):
        O, H, L, C = (bars[c].to_numpy(float) for c in ("open", "high", "low", "close"))
        ts = bars.index
        year = int(meta["year"])
        eng = RecoveryPyramid(cfg, O[0])
        eq = np.empty(len(O))
        un = np.empty(len(O), dtype=np.int32)
        ex = np.empty(len(O))
        for j in range(len(O)):
            eng.bar(ts[j], O[j], H[j], L[j], C[j])
            eq[j] = eng.equity(C[j])
            un[j] = eng.n_units
            ex[j] = eng.n_units * eng.pv * C[j]
        live = i == len(segments) - 1 and not year_done(meta["last_day"])
        if not live:
            eng.finish(ts[-1], C[-1], "closed at year end")
            eq[-1] = eng.equity(C[-1])
            un[-1], ex[-1] = 0, 0.0
        year_pnl[year] = float(eq[-1])
        eq_parts.append(pd.Series(eq + offset, index=ts))
        unit_parts.append(pd.Series(un, index=ts))
        ex_parts.append(pd.Series(ex, index=ts))
        trades += [t + (year,) for t in eng.trades]
        camps += [dict(c, year=year) for c in eng.campaigns]
        offset += eq[-1]
    tr = pd.DataFrame(trades, columns=["campaign", "level", "entry_time", "entry", "exit_time", "exit",
                                       "pnl_usd", "reason", "contracts", "year"])
    tr["reason"] = tr["reason"].replace({"cancel": "new low", "end": "year end"})
    cp = pd.DataFrame(camps)
    if len(cp):                          # the engine's label predates the +20% version
        cp["outcome"] = cp["outcome"].replace("+12% target", f"+{cfg.take_profit * 100:g}% target")
    return dict(equity=pd.concat(eq_parts), units=pd.concat(unit_parts), expo=pd.concat(ex_parts),
                year_pnl=year_pnl, trades=tr, campaigns=cp, engine=eng, live=live,
                last_close=float(segments[-1]["close"].iloc[-1]), last_ts=segments[-1].index[-1])


def open_units(eng, price, ratio):
    rows = []
    for k, u in sorted(eng.units.items()):
        rows.append(dict(level=k, entry_time=u["ets"], entry=u["entry"], stop=u["stop"],
                         shares=int(round(eng.pv / ratio)), open_pnl=(price - u["basis"]) * eng.pv + u["banked"]))
    return rows


def pyramid_state(eng, cfg, price, ratio):
    """What the pyramid holds and the price levels it waits for, in series terms and in QQQ (_q: x ratio,
    today's QQQ per series point)."""
    q = lambda x: None if x is None else float(x) * ratio  # noqa: E731
    shares = lambda p: int(round(cfg.unit_notional / (p * ratio)))  # noqa: E731  QQQ shares per unit at level p
    s = dict(code=eng.state, text=STATE_TEXT[eng.state], price=price, price_q=q(price),
             swing_high=eng.H, swing_high_q=q(eng.H))
    if eng.state == SEEK:
        arm = eng.H * (1 - cfg.pullback)
        s.update(arm_level=arm, arm_level_q=q(arm), to_arm_pct=(arm / price - 1) * 100,
                 off_high_pct=(price / eng.H - 1) * 100, shares_per_unit=shares(arm))
    elif eng.state == ARMED:
        T = eng.L + cfg.retrace * (eng.H - eng.L)
        s.update(wave_low=eng.L, wave_low_q=q(eng.L), entry_level=T, entry_level_q=q(T),
                 to_entry_pct=(T / price - 1) * 100, pullback_pct=(1 - eng.L / eng.H) * 100,
                 off_high_pct=(price / eng.H - 1) * 100, shares_per_unit=shares(T),
                 second_add_q=q(T * (1 + cfg.step)))
    else:
        c = eng.camp
        tgt = eng.target()
        free = [k for k in range(max(eng.kidx(price) + 1, 0), eng.kidx(tgt) + 1) if k not in eng.units
                and eng.lvl(k) < tgt]
        nxt = eng.lvl(free[0]) if free else None
        units = open_units(eng, price, ratio)
        s.update(start_level=eng.P0, start_level_q=q(eng.P0), target=tgt, target_q=q(tgt),
                 to_target_pct=(tgt / price - 1) * 100, wave_low=eng.L, wave_low_q=q(eng.L),
                 wave_high=c["wave_high"], pullback_pct=c["pullback_pct"],
                 campaign_start=str(c["start"].tz_convert(ET).date()), entries=c["entries"],
                 stopouts=c["stopouts"], max_units=c["max_units"], units=units, n_units=len(units),
                 shares_per_unit=int(round(eng.pv / ratio)),
                 shares_held=sum(u["shares"] for u in units),
                 open_pnl=sum(u["open_pnl"] for u in units),
                 campaign_pnl=eng.cash - c["cash0"] + sum((price - u["basis"]) * eng.pv for u in eng.units.values()),
                 next_add=nxt, next_add_q=q(nxt), to_next_add_pct=None if nxt is None else (nxt / price - 1) * 100,
                 nearest_stop=max((u["stop"] for u in eng.units.values()), default=None))
        if s["nearest_stop"] is not None:
            s["nearest_stop_q"] = q(s["nearest_stop"])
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
    """MNQ version: extra tastytrade fee on one quarter's put (open + close), over the study's $2.50 per NQ option."""
    return notional / (2.0 * P_TODAY) * (MNQ_FEE - MODEL_PUT_FEE) * 2


def put_series(P, idx):
    """MNQ version of the put sleeve, per $100k unit: cumulative P&L after fees, and the notional sold."""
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


def qqq_put_fee(n):
    """tastytrade, QQQ options, one quarter: $1 a contract to open (at most $10 a leg), $0 to close or at
    expiry, clearing and regulatory fees both ways."""
    return min(n * OPT_OPEN, OPT_CAP) + n * OPT_OTHER


def put_book(P, qqq):
    """The put sleeve (2 units) on QQQ options. Every quarter of the study is resized to whole QQQ contracts
    (its P&L scales with them), pays tastytrade's QQQ option fees instead of the study's, and carries its
    delta hedge, rebuilt day by day, as a dollar amount of QQQ shares (< 0: short)."""
    A, ctx, run = P["A"], P["ctx"], P["rec"]["run"]
    units = {u.cycle.entry: u for u in ctx.units(A.NAKED, A.H5_LATCH)}
    outcome = {str(e): o for e, o in zip(P["rec"]["ledger"].entry, P["rec"]["ledger"].outcome)}
    pnl, hedge, notional, rows = {}, {}, {}, []
    for r in run.cycles.itertuples():
        u = units[r.entry]
        c = u.cycle
        T = PUT_UNITS * float(r.notional)                     # notional the rule asks for
        q0 = float(qqq.loc[:r.entry].iloc[-1])
        n = max(1, int(round(T / (SHARES * q0))))              # whole contracts
        k = n * SHARES * q0 / T
        fee = qqq_put_fee(n) - T / (20.0 * c.F0) * MODEL_OPT_FEE
        K = float(u.info["K1"])
        _, D1, _ = P["option_path"](c, K, P["vp"])
        h = np.zeros(len(c.dates))                            # futures per put (study: itm_latch, daily)
        latched = False
        for t in range(len(c.dates) if c.open else len(c.dates) - 1):
            latched = latched or c.F[t] < K * (1 - HEDGE_TRIGGER)
            h[t] = D1[t] if latched else 0.0
        size = T * k / c.F0                                    # puts, in index units
        for i, d in enumerate(c.dates):
            pnl[d] = pnl.get(d, 0.0) + size * c.F0 * u.ret[i] - (fee if i == 0 else 0.0)
            hedge[d] = hedge.get(d, 0.0) + h[i] * c.F[i] * size
            notional[d] = max(notional.get(d, 0.0), T * k)
        ratio = q0 / float(c.S[0])                             # QQQ per index point at the sale
        hit = np.nonzero(h)[0]
        rows.append(dict(
            entry=str(r.entry.date()), expiry=str(r.expiry.date()), status="open" if r.open else "settled",
            strike=K * ratio, qqq_at_sale=q0, qqq_at_expiry=float(c.S[-1]) * ratio, size_x=float(r.mult),
            contracts=n, notional=T * k, premium=PUT_UNITS * k * float(r.premium_usd),
            hedged_from=str(c.dates[hit[0]].date()) if len(hit) else "",
            hedge_max_shares=float(np.abs(h * c.F * size / (c.S * ratio)).max()) if len(hit) else 0.0,
            hedge_pnl=size * float(u.info["hedge_pnl"]), outcome=outcome.get(str(r.entry.date()), ""),
            fees=qqq_put_fee(n), pnl=PUT_UNITS * k * float(r.pnl_usd) - fee))
    s = lambda d: pd.Series(d).sort_index()  # noqa: E731
    return dict(pnl=s(pnl).cumsum(), hedge=s(hedge), notional=s(notional), quarters=pd.DataFrame(rows))


def put_state(P, pb, asof, qqq_last, hedge_usd):
    A, ctx, rec, vp = P["A"], P["ctx"], P["rec"], P["vp"]
    run = rec["run"]
    last = run.cycles.iloc[-1]
    pq = pb["quarters"].iloc[-1]
    u = {x.cycle.entry: x for x in ctx.units(A.NAKED, A.H5_LATCH)}[last.entry]
    c = u.cycle
    K = float(u.info["K1"])
    V, D, sig = P["option_path"](c, K, vp)
    trig = K * (1 - HEDGE_TRIGGER)
    hit = np.where(c.F < trig)[0]
    now_q = qqq_last / float(c.F[-1])                         # QQQ per futures point today
    s = dict(open=bool(last.open), entry=str(last.entry.date()), expiry=str(last.expiry.date()),
             strike=float(pq.strike), contracts=int(pq.contracts), size_x=float(last.mult),
             notional=float(pq.notional), premium=float(pq.premium), qqq=qqq_last,
             futures=float(c.F[-1]), ndx=float(c.S[-1]), days_left=int((last.expiry - asof).days),
             put_value=float(V[-1]) * float(pq.strike) / K, put_delta=float(D[-1]), iv=float(sig[-1]),
             pnl_to_date=float(pq.pnl), hedge_trigger=trig * now_q, to_trigger_pct=(trig / float(c.F[-1]) - 1) * 100,
             hedged=bool(len(hit)), hedge_since=str(c.dates[hit[0]].date()) if len(hit) else None,
             hedge_usd=hedge_usd, hedge_shares=int(round(hedge_usd / qqq_last)),
             moneyness_pct=(float(c.F[-1]) / K - 1) * 100)
    # the next sale: size so its premium repays the sleeve's drawdown (if the index stays where it is)
    eq = run.daily
    settled = run.cycles[~run.cycles.open]
    hwm = max(1e12, float(settled.equity.max()) if len(settled) else 1e12)
    deficit = max(0.0, hwm - float(eq.iloc[-1]))
    snap = A.live_snapshot(ctx)
    q = next(x for x in snap["indicative_quotes"] if x["days"] == 91)
    p = max(q["atm_put_pct"] - (0.005 * q["atm_put_pts"] / max(q["atm_iv"], 1e-6) / q["futures"]) - 0.125 / q["futures"], 1e-4)
    size = 1.0 + deficit / (UNIT * p)
    nxt = next_quarterly_expiry(asof)
    notional = PUT_UNITS * size * UNIT
    n = max(1, int(round(notional / (SHARES * qqq_last))))
    s["next_roll"] = dict(date=str(nxt.date()), expiry=str(next_quarterly_expiry(nxt).date()),
                          atm_iv=q["atm_iv"], premium_pct=q["atm_put_pct"] * 100, deficit=PUT_UNITS * deficit,
                          size_x=size, notional=notional, contracts=n,
                          strike=qqq_last * q["futures"] / float(snap["ndx"]),
                          premium=n * SHARES * qqq_last * q["atm_put_pct"])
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


# ----------------------------------------------------------------------------- carry
def carry(net, rate, account=ACCOUNT):
    """Cumulative cost of holding QQQ instead of futures, for a net QQQ position `net` (USD at each close,
    held to the next close): the expense ratio on a long, margin interest over T-bills on what a long
    borrows beyond the account, and the T-bill rate on a short (no interest on short proceeds)."""
    idx = net.index
    dt = np.diff(idx.values).astype("timedelta64[D]").astype(float) / 365.0
    n0, r0 = net.to_numpy()[:-1], rate.to_numpy()[:-1]
    c = dt * (QQQ_EXPENSE * np.maximum(n0, 0.0) + MARGIN_SPREAD * np.maximum(n0 - account, 0.0)
              + r0 * np.maximum(-n0, 0.0))
    return pd.Series(np.concatenate([[0.0], c]), index=idx).cumsum()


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
        dd_recovered=dd["recovered"], calmar=avg / dd["worst"] if dd["worst"] > 0 else None,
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


def by_year(series):
    """Each calendar year's change of a cumulative daily series."""
    y = series.resample("YE").last()
    out = y.diff()
    out.iloc[0] = y.iloc[0]
    return {int(t.year): float(v) for t, v in out.items()}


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
    qqq = load_yahoo(a.yahoo, "QQQ")["close"]
    qqq = qqq[qqq.index <= asof]
    if qqq.index[-1] != asof:
        raise SystemExit(f"no QQQ close for {asof.date()} (last {qqq.index[-1].date()}): refresh the Yahoo data")
    print(f"data to {asof.date()} ({time.time() - t0:.0f}s)", flush=True)

    # --- pyramid: QQQ in regular hours; the MNQ version (23 hours) for comparison
    rth_segments = [rth(s) for s in segments]
    pyr = run_pyramid(rth_segments, metas, PYR_CFG)
    pyr_m = run_pyramid(segments, metas, MNQ_CFG)
    eng = pyr["engine"]
    close_d = daily(pd.concat([s["close"] for s in rth_segments]))      # the series at each regular close
    qr = (qqq.reindex(close_d.index).ffill() / close_d).dropna()        # QQQ per series point, each day
    ratio = float(qqq.iloc[-1]) / pyr["last_close"]
    print(f"pyramids done ({time.time() - t0:.0f}s): QQQ {len(pyr['trades'])} unit trades, {eng.n_units} open, "
          f"state {eng.state}; MNQ {len(pyr_m['trades'])} unit trades", flush=True)

    # --- puts
    P = load_puts(a.puts_repo, a.puts_data, asof)
    pb = put_book(P, qqq)
    print(f"puts done ({time.time() - t0:.0f}s): {len(pb['quarters'])} quarters", flush=True)

    # --- daily book: both sleeves on one net QQQ position
    ndx = ctx["ndx"]["close"]
    idx = pd.bdate_range(pd.Timestamp(metas[0]["first_day"]), asof)
    idx = idx[idx.isin(ndx.index)]
    pyr_d = on_days(daily(pyr["equity"]), idx)
    expo = on_days(daily(pyr["expo"]), idx)
    puts_d = on_days(pb["pnl"], idx)
    hedge = on_days(pb["hedge"], idx)
    put_notional = on_days(pb["notional"], idx)
    put_notional[idx > pb["notional"].index[-1]] = 0.0
    rate = on_days(ctx["irx"]["close"] / 100.0, idx)
    net = expo + hedge
    carry_d = -carry(net, rate)
    carry_apart = -(carry(expo, rate) + carry(hedge, rate))           # the two sleeves in separate accounts
    book = pyr_d + puts_d + carry_d
    margin = PM_MOVE * net.abs() + PUT_MARGIN * put_notional
    qqq_d = on_days(qqq, idx)
    ndx_i = on_days(ndx, idx)
    daily_df = pd.DataFrame(dict(book=book, pyramid=pyr_d, puts=puts_d, carry=carry_d, margin=margin, ndx=ndx_i,
                                 qqq=qqq_d, pyramid_usd=expo, hedge_usd=hedge, net_usd=net,
                                 net_shares=(net / qqq_d).round(), put_notional=put_notional))
    daily_df.round(2).to_csv(os.path.join(a.out, "daily.csv"), index_label="date")

    # --- the MNQ version on the same days
    pyr_md = on_days(daily(pyr_m["equity"]), idx)
    expo_m = on_days(daily(pyr_m["expo"]), idx)
    puts1, pn1 = put_series(P, idx)
    puts_md = PUT_UNITS * puts1
    book_m = pyr_md + puts_md
    margin_m = FUT_MARGIN * expo_m + PUT_MARGIN * PUT_UNITS * pn1

    stats = dict(book=full_stats(book, margin, ACCOUNT), pyramid=full_stats(pyr_d, PM_MOVE * expo, ACCOUNT),
                 puts=full_stats(puts_d, PUT_MARGIN * put_notional + PM_MOVE * hedge.abs(), ACCOUNT))
    stats_m = full_stats(book_m, margin_m, ACCOUNT)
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
    Y = {k: by_year(s) for k, s in (("book", book), ("pyramid", pyr_d), ("puts", puts_d), ("carry", carry_d),
                                    ("book_m", book_m), ("pyramid_m", pyr_md), ("puts_m", puts_md))}
    tr_all = pyr["trades"]
    for y in years:
        w = (book.index.year == y)
        if not w.any():
            continue
        b0 = book[book.index.year < y].iloc[-1] if (book.index.year < y).any() else 0.0
        seg = book[w] - b0
        ddy = float((np.maximum.accumulate(np.maximum(seg.to_numpy(), 0.0)) - seg.to_numpy()).max())
        prev = ndx_y[ndx_y.index.year == y - 1]
        nd = (float(ndx_y[ndx_y.index.year == y].iloc[-1]) / float(prev.iloc[-1]) - 1) * 100 if len(prev) else None
        cy = pyr["campaigns"][pyr["campaigns"].year == y] if len(pyr["campaigns"]) else pd.DataFrame()
        yrs.append(dict(year=y, pyramid=r0(Y["pyramid"][y]), puts=r0(Y["puts"][y]), carry=r0(Y["carry"][y]),
                        book=r0(Y["book"][y]), book_pct=round(Y["book"][y] / ACCOUNT * 100, 2),
                        max_dd_in_year=r0(ddy), ndx_pct=None if nd is None else round(nd, 2),
                        campaigns=int(len(cy)) + (1 if (y == asof.year and eng.state == ACTIVE) else 0),
                        unit_trades=int((tr_all.year == y).sum()), source=source_for(y),
                        mnq_pyramid=r0(Y["pyramid_m"][y]), mnq_puts=r0(Y["puts_m"][y]), mnq_book=r0(Y["book_m"][y]),
                        max_net_usd=r0(net[w].max()), min_net_usd=r0(net[w].min())))

    # pyramid trades and campaigns, in QQQ-equivalent prices (that day's QQQ / series ratio)
    tr = tr_all.copy()
    et_in = pd.to_datetime(tr.entry_time, utc=True).dt.tz_convert(ET)
    et_out = pd.to_datetime(tr.exit_time, utc=True).dt.tz_convert(ET)
    rq = qr.reindex(et_in.dt.tz_localize(None).dt.normalize()).ffill().bfill().to_numpy()
    tr["entry_time"], tr["exit_time"] = et_in.dt.strftime("%Y-%m-%d %H:%M"), et_out.dt.strftime("%Y-%m-%d %H:%M")
    tr["entry_q"], tr["exit_q"] = tr.entry * rq, tr.exit * rq
    tr["stop_q"] = tr.entry_q * (1 - PYR_CFG.stop)
    tr["shares"] = np.round(tr.contracts * PYR_CFG.point_value / rq).astype(int)
    tr = tr[["year", "campaign", "level", "entry_time", "entry_q", "stop_q", "exit_time", "exit_q", "reason",
             "shares", "pnl_usd"]].rename(columns=dict(entry_q="entry", stop_q="stop", exit_q="exit"))
    tr = tr.round(dict(entry=2, stop=2, exit=2, pnl_usd=0))
    tr.to_csv(os.path.join(a.out, "trades.csv"), index=False)
    cp = pyr["campaigns"].copy()
    if len(cp):
        start = pd.to_datetime(cp["start"], utc=True).dt.tz_convert(ET)
        rc = qr.reindex(start.dt.tz_localize(None).dt.normalize()).ffill().bfill().to_numpy()
        for col in ("wave_high", "wave_low", "start_price", "target"):
            cp[col] = cp[col] * rc
        cp["shares"] = np.round(UNIT / cp.start_price).astype(int)
        for col in ("start", "end"):
            cp[col] = pd.to_datetime(cp[col], utc=True).dt.tz_convert(ET).dt.strftime("%Y-%m-%d")
        cp = cp[["year", "id", "start", "end", "wave_high", "wave_low", "pullback_pct", "start_price", "target",
                 "shares", "entries", "stopouts", "max_units", "outcome", "pnl_usd"]].round(
            dict(wave_high=2, wave_low=2, pullback_pct=2, start_price=2, target=2, pnl_usd=0))
    cp.to_csv(os.path.join(a.out, "campaigns.csv"), index=False)
    pq = pb["quarters"].round(dict(strike=2, qqq_at_sale=2, qqq_at_expiry=2, size_x=2, notional=0, premium=0,
                                   hedge_max_shares=0, hedge_pnl=0, fees=2, pnl=0))
    pq.to_csv(os.path.join(a.out, "put_quarters.csv"), index=False)

    # --- live
    q_last = float(qqq.iloc[-1])
    pstate = pyramid_state(eng, PYR_CFG, pyr["last_close"], ratio)
    qstate = put_state(P, pb, asof, q_last, float(hedge.iloc[-1]))
    cf = call_filter(a.yahoo, ctx["irx"]["close"], asof)
    n_now, r_now = float(net.iloc[-1]), float(rate.iloc[-1])
    position = dict(qqq=q_last, pyramid_usd=float(expo.iloc[-1]), hedge_usd=float(hedge.iloc[-1]), net_usd=n_now,
                    pyramid_shares=int(round(float(expo.iloc[-1]) / q_last)), hedge_shares=qstate["hedge_shares"],
                    net_shares=int(round(n_now / q_last)), borrowed=max(0.0, n_now - ACCOUNT),
                    margin=float(margin.iloc[-1]), t_bill=r_now, debit_rate=TT_DEBIT_RATE,
                    carry_per_year=QQQ_EXPENSE * max(n_now, 0.0) + MARGIN_SPREAD * max(n_now - ACCOUNT, 0.0)
                    + r_now * max(-n_now, 0.0))
    perf = {k: {kk: dict(usd=r0(vv), pct=round(vv / ACCOUNT * 100, 2)) for kk, vv in period_pnl(s, asof).items()}
            for k, s in (("book", book), ("pyramid", pyr_d), ("puts", puts_d), ("carry", carry_d))}
    this_year = tr[tr.year == asof.year].to_dict("records")
    camps_now = cp[cp.year == asof.year].to_dict("records") if len(cp) else []
    weekly = daily_df[daily_df.index.weekday == 4]
    if weekly.index[-1] != daily_df.index[-1]:
        weekly = pd.concat([weekly, daily_df.iloc[[-1]]])
    hwm = book.cummax().clip(lower=0.0)
    n_hedged = int((pq.hedged_from != "").sum())
    out = dict(
        name=NAME, slug=SLUG, asof=str(asof.date()), generated_at=pd.Timestamp.now(tz="UTC").isoformat(),
        account=ACCOUNT, unit=UNIT, put_units=PUT_UNITS, call_gate=CALL_GATE,
        config=dict(pullback=PYR_CFG.pullback, retrace=PYR_CFG.retrace, take_profit=PYR_CFG.take_profit,
                    step=PYR_CFG.step, stop=PYR_CFG.stop, slippage=PYR_CFG.slippage, fee_bp=PYR_CFG.fee_bp,
                    expense=QQQ_EXPENSE, margin_spread=MARGIN_SPREAD, debit_rate=TT_DEBIT_RATE, pm_move=PM_MOVE,
                    put_margin=PUT_MARGIN, hedge_trigger=HEDGE_TRIGGER, opt_open=OPT_OPEN, opt_cap=OPT_CAP,
                    opt_other=OPT_OTHER, rth=list(RTH)),
        stats=stats, robustness=rob, monthly_corr=corr, trades_stats=trade_stats(tr_all),
        put_summary=dict(quarters=int((pq.status == "settled").sum()),
                         otm=int((pq.outcome == "expired OTM").sum()),
                         losses=int(((pq.pnl < 0) & (pq.status == "settled")).sum()), max_size_x=float(pq.size_x.max()),
                         max_notional=float(pq.notional.max()),
                         max_notional_date=str(pq.entry[pq.notional.idxmax()]),
                         max_contracts=int(pq.contracts.max()), hedged=n_hedged,
                         fees=float(pq.fees.sum())),
        pyramid_summary=dict(campaigns=int(len(cp)), max_units=int(pyr["units"].max()),
                             outcomes={k: int(v) for k, v in cp.outcome.value_counts().items()} if len(cp) else {},
                             days_in_market_pct=float((expo > 0).mean() * 100)),
        net=dict(max_long=float(net.max()), max_long_date=str(net.idxmax().date()), max_short=float(net.min()),
                 max_short_date=str(net.idxmin().date()), days_borrowing_pct=float((net > ACCOUNT).mean() * 100),
                 days_short_pct=float((net < 0).mean() * 100),
                 days_netted_pct=float(((expo > 0) & (hedge < 0)).mean() * 100),
                 carry_total=float(carry_d.iloc[-1]), carry_apart=float(carry_apart.iloc[-1]),
                 netting_saving=float(carry_d.iloc[-1] - carry_apart.iloc[-1])),
        compare=dict(mnq=stats_m, mnq_trades=int(len(pyr_m["trades"])), qqq_trades=int(len(tr_all)),
                     mnq_pyramid_total=float(pyr_md.iloc[-1]), qqq_pyramid_total=float(pyr_d.iloc[-1]),
                     mnq_puts_total=float(puts_md.iloc[-1]), qqq_puts_total=float(puts_d.iloc[-1])),
        yearly=yrs, monthly=mon,
        equity=dict(dates=[str(t.date()) for t in weekly.index], book=[r0(v) for v in weekly.book],
                    pyramid=[r0(v) for v in weekly.pyramid], puts=[r0(v) for v in weekly.puts],
                    carry=[r0(v) for v in weekly.carry], mnq=[r0(v) for v in book_m.reindex(weekly.index)],
                    dd=[r0(v) for v in (hwm - book).reindex(weekly.index)],
                    net=[r0(v) for v in weekly.net_usd], ndx=[round(float(v), 1) for v in weekly.ndx]),
        campaigns=cp.to_dict("records") if len(cp) else [], put_quarters=pq.to_dict("records"),
        live=dict(pyramid=pstate, puts=qstate, calls=cf, perf=perf, position=position, qqq=q_last,
                  qqq_ratio=ratio, trades_this_year=this_year, campaigns_this_year=camps_now,
                  year_end=str(pd.Timestamp(asof.year, 12, 31).date())),
    )
    with open(os.path.join(a.out, "book.json"), "w") as f:
        json.dump(clean(out), f, separators=(",", ":"), default=str)
    b, m = stats["book"], stats_m
    print(f"QQQ book {b['start']}..{b['end']}: {b['profit_per_year']:,.0f}/yr, max DD {b['max_dd']:,.0f}, "
          f"Calmar {b['calmar']:.2f}, Sharpe {b['sharpe']:.2f}, carry {carry_d.iloc[-1]:,.0f} "
          f"(apart {carry_apart.iloc[-1]:,.0f}); YTD {perf['book']['ytd']['pct']:+.2f}%")
    print(f"MNQ book: {m['profit_per_year']:,.0f}/yr, max DD {m['max_dd']:,.0f}, Calmar {m['calmar']:.2f}, "
          f"Sharpe {m['sharpe']:.2f} ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
