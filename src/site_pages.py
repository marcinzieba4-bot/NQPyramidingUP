"""Render the NQ Recovery Pyramid pages for the ZembiHF site from book.json (written by src/site_book.py).

Writes into --book (the directory that holds book.json):
  Strategies/NQRecoveryPyramid/index.html          full report: logic, backtest, risk, every trade
  Strategies/NQRecoveryPyramid/status/index.html   what is on now: positions, levels we wait for, YTD / QTD
  Strategies/NQRecoveryPyramid/{trades,campaigns,put_quarters}.csv   downloads
  desk.json                                         values for the main-page card and the strategies page

Usage: python3 -I src/site_pages.py --book results/site
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil

import pandas as pd

NAME = "NQ Recovery Pyramid"
BASE = "/Strategies/NQRecoveryPyramid/"
DIR = "Strategies/NQRecoveryPyramid"
SUB = "Recovery pyramid on MNQ · quarterly ATM put sleeve"
M = "−"
CHARTJS = "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"
FONTS = "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap"
CSS = """
:root{color-scheme:light;--bg:#ffffff;--panel:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--line:rgba(11,11,11,0.12);--accent:#257de0;--book:#257de0;--pyr:#f47230;--puts:#00b894;--cash:#8a94a0;--pos:#008a17;--neg:#ec4647;--warn:#d28e05;--font:'IBM Plex Sans',system-ui,sans-serif;--head:'IBM Plex Sans',system-ui,sans-serif;--mono:'IBM Plex Mono',monospace}
body{background:var(--bg);color:var(--ink);font-family:var(--font);line-height:1.5;margin:0}
.wrap{max-width:1080px;margin:0 auto;padding-block:28px 48px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
h1,h2,h3{font-family:var(--head);text-wrap:balance;line-height:1.15;margin:0}
h1{font-size:30px;font-weight:700;letter-spacing:-0.01em}h2{font-size:1.35rem;margin-top:2.4rem;margin-bottom:.8rem}h3{font-size:1.05rem;margin:1.2rem 0 .5rem}
p,li{max-width:72ch}
.eyebrow{font-size:.75rem;letter-spacing:.08em;text-transform:uppercase;color:var(--ink2);margin-bottom:.4rem}
.eyebrow a{color:var(--ink2)}
.lede{font-size:1.05rem;color:var(--ink2);max-width:76ch}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:12px 14px;min-width:0}
.tile .k{font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:var(--ink2)}.tile .v{font-family:var(--head);font-size:1.5rem;font-weight:700;font-variant-numeric:tabular-nums}.tile .s{font-size:.78rem;color:var(--ink2)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:14px 16px;margin:12px 0;min-width:0}
.panel>h3:first-child{margin-top:0}
.chart{position:relative;height:320px;max-width:100%}.chart.sm{height:220px}
table{border-collapse:collapse;width:100%;font-size:.86rem;font-variant-numeric:tabular-nums}th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}th:first-child,td:first-child{text-align:left}th{color:var(--ink2);font-weight:600;font-size:.75rem;text-transform:uppercase;letter-spacing:.04em}
td.l,th.l{text-align:left}
.tscroll{overflow-x:auto;max-width:100%}
.tmax{max-height:560px;overflow:auto}.tmax thead th{position:sticky;top:0;background:var(--panel);z-index:1}
.pos{color:var(--pos)}.neg{color:var(--neg)}
.heat td{min-width:44px}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:.75rem;font-weight:600;letter-spacing:.03em;border:1px solid var(--line)}
.on{background:color-mix(in srgb,var(--pos) 14%,transparent);color:var(--pos);border-color:var(--pos)}.off{background:color-mix(in srgb,var(--cash) 14%,transparent);color:var(--ink2)}.watch{background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--warn);border-color:var(--warn)}.alert{background:color-mix(in srgb,var(--neg) 12%,transparent);color:var(--neg);border-color:var(--neg)}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:.8rem;color:var(--ink2);margin-top:6px}.legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px;background:var(--c)}
.note{font-size:.82rem;color:var(--ink2)}
ul,ol{padding-left:1.25rem}li{margin:.2rem 0}
.sleeves{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.sleeve h3{margin-top:0}.sleeve .m{font-size:.82rem;color:var(--ink2)}
.gauge{height:10px;border-radius:5px;background:var(--line);position:relative;margin:6px 0 2px}.gauge i{position:absolute;top:0;bottom:0;left:0;border-radius:5px;background:var(--accent)}.gauge b{position:absolute;top:-4px;width:2px;height:18px;background:var(--neg)}
.gl{display:flex;justify-content:space-between;font-size:.74rem;color:var(--ink2);font-variant-numeric:tabular-nums}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0 4px}.tabs a{font-size:.8rem;padding:4px 11px;border-radius:999px;border:1px solid var(--line);color:var(--ink2);text-decoration:none}.tabs a.cur{background:var(--ink);color:#fff;border-color:var(--ink)}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:6px 0}
select{font:inherit;font-size:.85rem;padding:3px 8px;border:1px solid var(--line);border-radius:4px;background:#fff;color:var(--ink)}
a{color:var(--accent)}
.mono{font-family:var(--mono);font-size:.9em}
@media (prefers-reduced-motion: reduce){*{animation:none!important;transition:none!important}}
"""


# ----------------------------------------------------------------------------- formatting
def usd(x, sign=False):
    if x is None:
        return "–"
    s = f"${abs(x):,.0f}"
    return M + s if x < -0.5 else (("+" if sign and x > 0.5 else "") + s)


def kusd(x):
    if x is None:
        return "–"
    a = abs(x)
    s = f"${a / 1e6:.2f}M" if a >= 1e6 else f"${a / 1e3:.0f}k"
    return M + s if x < 0 else s


def pct(x, d=1, sign=True):
    if x is None:
        return "–"
    s = f"{abs(x):.{d}f}%"
    return M + s if x < 0 and round(abs(x), d) > 0 else (("+" if sign else "") + s)


def lvl(x):
    return "–" if x is None else f"{x:,.0f}"


def cls(x):
    return "" if x is None or abs(x) < 1e-9 else ("pos" if x > 0 else "neg")


def span(x, text):
    return f'<span class="{cls(x)}">{text}</span>'


def esc(s):
    return html.escape(str(s))


OUTCOME = {"cancelled (new low)": "new low", "closed at year end": "year end"}


def outcome(o):
    return esc(OUTCOME.get(o, o))


def day(s):
    return pd.Timestamp(s).strftime("%b %-d, %Y")


def head(title, desc):
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{esc(title)} — ZembiHF</title><meta name="description" content="{esc(desc)}">'
            f'<link rel="stylesheet" href="{FONTS}"><style>{CSS}</style></head><body><div class="wrap">')


def nav(cur):
    tabs = [("Full report", BASE), ("What is on now", BASE + "status/")]
    t = "".join(f'<a href="{u}"{" class=\"cur\"" if u == cur else ""}>{n}</a>' for n, u in tabs)
    return (f'<div class="eyebrow"><a href="/">ZembiHF</a> · <a href="/strategies/">Strategies</a> · TradFI · {NAME}</div>'
            f'<div class="tabs">{t}</div>')


def tile(k, v, s="", vcls=""):
    return f'<div class="tile"><div class="k">{k}</div><div class="v {vcls}">{v}</div><div class="s">{s}</div></div>'


def table(cols, rows, cls_="", left=()):
    th = "".join(f'<th class="l">{c}</th>' if i in left else f"<th>{c}</th>" for i, c in enumerate(cols))
    body = "".join("<tr>" + "".join(f'<td class="l">{v}</td>' if i in left else f"<td>{v}</td>"
                                    for i, v in enumerate(r)) + "</tr>" for r in rows)
    return f'<div class="tscroll {cls_}"><table><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>'


def gauge(lo, hi, now, mark, lo_lab, hi_lab):
    """A bar from lo to hi, filled to `now`, with a red mark at `mark`."""
    span_ = (hi - lo) or 1.0
    f = max(0.0, min(1.0, (now - lo) / span_)) * 100
    m = max(0.0, min(1.0, (mark - lo) / span_)) * 100
    return (f'<div class="gauge"><i style="width:{f:.1f}%"></i><b style="left:{m:.1f}%"></b></div>'
            f'<div class="gl"><span>{lo_lab}</span><span>{hi_lab}</span></div>')


CHART_JS = """
Chart.defaults.font.family="'IBM Plex Sans',system-ui,sans-serif";Chart.defaults.color='#52514e';Chart.defaults.font.size=11;
const MINUS='\\u2212';
function fu(v){const a=Math.abs(v);const s=a>=1e6?'$'+(a/1e6).toFixed(2)+'M':a>=1e3?'$'+Math.round(a/1e3)+'k':'$'+Math.round(a);return v<0?MINUS+s:s;}
function fu0(v){const s='$'+Math.round(Math.abs(v)).toLocaleString('en-US');return v<0?MINUS+s:s;}
function yearTick(labels){return function(v){const d=labels[v];if(!d)return '';const i=labels.indexOf(d);const prev=i>0?labels[i-1]:'';return (prev.slice(0,4)!==d.slice(0,4))?d.slice(0,4):'';};}
const GRID={color:'rgba(11,11,11,0.06)'};
function lineChart(id,labels,sets,opt){opt=opt||{};return new Chart(document.getElementById(id),{type:'line',data:{labels:labels,datasets:sets.map(s=>Object.assign({pointRadius:0,borderWidth:1.6,tension:0,fill:false},s))},
options:{animation:false,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.dataset.label+': '+(opt.fmt||fu0)(c.parsed.y)}}},
scales:{x:{grid:{display:false},ticks:{autoSkip:false,maxRotation:0,callback:yearTick(labels)}},y:Object.assign({grid:GRID,ticks:{callback:v=>(opt.tick||fu)(v)}},opt.y||{})}}});}
"""


def chart_data(obj):
    return "<script>const D=" + json.dumps(obj, separators=(",", ":")) + ";</script>"


# ----------------------------------------------------------------------------- shared text
def rules_html(B):
    c = B["config"]
    return f"""
<div class="sleeves">
<div class="panel sleeve"><h3>1. The pyramid (MNQ futures)</h3>
<ol>
<li><b>Swing high.</b> Track the highest price since January, or since the last campaign ended.</li>
<li><b>Arm.</b> A fall of at least {c['pullback']*100:.0f}% from that high arms a wave; track the wave low.</li>
<li><b>Enter.</b> When NQ climbs back {c['retrace']*100:.0f}% of the fall (low + {c['retrace']*100:.0f}% × (high − low)), buy 1 unit on a buy-stop. That price is the campaign's starting level.</li>
<li><b>Add.</b> A buy-stop at every +{c['step']*100:.0f}% above the starting level (start × 1.01<sup>k</sup>), one unit per level.</li>
<li><b>Stop.</b> Every unit has its own stop {c['stop']*100:.0f}% below its entry. A stopped level is bought again if NQ climbs back through it.</li>
<li><b>Take profit.</b> Sell everything at +{c['take_profit']*100:.0f}% above the starting level, then wait for a new {c['pullback']*100:.0f}% pullback.</li>
<li><b>Cancel.</b> If NQ trades below the wave low, the campaign ends (its units are stopped by then), the low moves down and the {c['retrace']*100:.0f}% level is recomputed.</li>
<li><b>Year end.</b> Anything open is sold at the last December close; January starts from scratch.</li>
</ol>
<p class="m">Size: 1 unit = $100k of NQ at the campaign's starting level, rounded to whole MNQ (2 MNQ at today's prices). Profits are not reinvested.</p>
</div>
<div class="panel sleeve"><h3>2. The put sleeve (MNQ options), 2 units</h3>
<ol>
<li><b>Sell.</b> On every quarterly expiry (third Friday of March, June, September, December), sell a 3-month at-the-money put on the next quarterly contract, $100k of notional per unit.</li>
<li><b>Recover.</b> After a losing quarter, size the next sale so that its premium, if the put expires worthless, repays the whole loss on top of the normal premium. No cap; profits are not reinvested.</li>
<li><b>Hedge.</b> Once NQ closes {c['hedge_trigger']*100:.0f}% or more below the strike, hedge the put's delta with short futures every day until expiry.</li>
</ol>
<p class="m">From the companion study <a href="https://github.com/marcinzieba4-bot/Nq3MPutSelling">Nq3MPutSelling</a>. Puts are priced with Black-76 from a volatility model fitted to VXN, VIX3M and VOLQ (no free history of NQ option prices exists).</p>
<h3>Weekly calls: off</h3>
<p class="m">The original pyramid also sold a 20-delta weekly call against every unit. At realistic weekly implied vols (about 0.74 × VXN) the calls add nothing, so they are off. They switch on only if the 20-delta weekly MNQ call trades at {B['call_gate']:.2f} × VXN or more (shown on the status page).</p>
</div>
</div>"""


def put_line(q):
    hedge = (f"hedged since {day(q['hedge_since'])}: short about {q['hedge_mnq_short']:.1f} MNQ" if q["hedged"]
             else f"not hedged; the hedge starts at a close below {lvl(q['hedge_trigger'])}")
    return hedge


# ----------------------------------------------------------------------------- full report
def build_report(B, trades):
    s, p, q = B["stats"]["book"], B["stats"]["pyramid"], B["stats"]["puts"]
    acc = B["account"]
    L = B["live"]
    perf = L["perf"]["book"]
    asof = B["asof"]
    yr = pd.Timestamp(asof).year
    rob = B["robustness"]
    ps, ts_ = B["put_summary"], B["trades_stats"]
    out = [head(NAME, f"{NAME}: backtest, rules, risk and every trade, 2008 to {asof}."), nav(BASE)]
    out.append(f"<h1>{NAME}</h1>")
    out.append(
        f'<p class="lede">A two-engine Nasdaq-100 futures book for one tastytrade account. The <b>pyramid</b> buys MNQ '
        f'only when NQ climbs back out of a pullback of 5% or more, adds a unit at every further +1%, gives every unit '
        f'its own 1% stop and sells everything at +20%. The <b>put sleeve</b> sells a 3-month at-the-money put every '
        f'quarter and hedges it once NQ is 5% under the strike. Backtest {day(s["start"])} to {day(s["end"])} at '
        f'tastytrade costs, one set on a {kusd(acc)} account: <b>{usd(s["profit_per_year"])} a year</b> '
        f'({pct(s["return_pct"])} of the account, not compounded), worst drawdown {usd(-s["max_dd"])} '
        f'({pct(-s["max_dd_pct"], 0)}), Calmar {s["calmar"]:.2f}, Sharpe {s["sharpe"]:.2f}.</p>')
    out.append('<div class="grid">' + "".join([
        tile("Profit per year", usd(s["profit_per_year"]), f"{pct(s['return_pct'])} of {kusd(acc)}, not compounded"),
        tile("Calmar ratio", f"{s['calmar']:.2f}", "profit per year ÷ worst drawdown"),
        tile("Worst drawdown", usd(-s["max_dd"]), f"{pct(-s['max_dd_pct'], 0)} of the account · {day(s['dd_peak'])} → {day(s['dd_trough'])}", "neg"),
        tile("Sharpe", f"{s['sharpe']:.2f}", f"daily, on {kusd(acc)} · Sortino {s['sortino']:.2f}"),
        tile("Worst year", usd(s["worst_year"]), f"{s['worst_year_date']} · {s['losing_years']} losing years of {s['n_years']}", cls(s["worst_year"])),
        tile("Positive months", f"{s['pos_months_pct']:.0f}%", f"worst month {usd(s['worst_month'])} ({s['worst_month_date']})"),
        tile(f"{yr} to date", span(perf["ytd"]["pct"], pct(perf["ytd"]["pct"])), f"{usd(perf['ytd']['usd'], True)} · QTD {pct(perf['qtd']['pct'])} · marked {asof}"),
        tile("Peak capital in use", usd(s["peak_capital"]), f"margin + drawdown, {day(s['peak_capital_date'])}"),
    ]) + "</div>")
    out.append(f'<p class="note">One set = 1 pyramid unit + 2 put units, sized for a {kusd(acc)} account. All figures are '
               f'US dollars per set, profits never reinvested. <a href="{BASE}status/">What is on now →</a></p>')

    # ---- logic
    out.append("<h2>How it works</h2>")
    out.append(rules_html(B))
    days_in = B["pyramid_summary"]["days_in_market_pct"]
    done = [y for y in B["yearly"] if y["year"] != yr]
    best = sorted(done, key=lambda y: -y["pyramid"])[:3]
    worst = sorted(done, key=lambda y: y["pyramid"])[:3]
    out.append(f"""<div class="panel"><h3>Why the two engines share one account</h3><ul>
<li>The pyramid holds futures on {days_in:.0f}% of days. It earns in recoveries and trends (best years {", ".join(f"{y['year']} {usd(y['pyramid'], True)}" for y in sorted(best, key=lambda y: y['year']))}) and pays a string of 1% stops in choppy years (worst {", ".join(f"{y['year']} {usd(y['pyramid'])}" for y in sorted(worst, key=lambda y: y['year']))}).</li>
<li>The puts collect premium in calm and rising markets and lose in sharp sell-offs, when the pyramid is usually flat or cancelled. Monthly P&amp;L correlation between the two: {B['monthly_corr']:.2f}.</li>
<li>Margin: futures about {B['config']['fut_margin']*100:.0f}% of the notional held, short puts about {B['config']['put_margin']*100:.0f}% of the put notional. Peak capital in use (margin + drawdown) was {usd(s['peak_capital'])}; the {kusd(acc)} account adds a buffer for a deeper drawdown than history (see robustness).</li>
</ul></div>""")

    # ---- performance charts
    out.append("<h2>Performance</h2>")
    out.append(f'<div class="panel"><h3>Cumulative P&amp;L per set</h3><div class="chart"><canvas id="cEq"></canvas></div>'
               f'<div class="legend"><span style="--c:var(--book)">Book</span><span style="--c:var(--pyr)">Pyramid</span>'
               f'<span style="--c:var(--puts)">Puts (2 units)</span></div>'
               f'<p class="note">Weekly closes, in dollars, not compounded. The pyramid\'s yearly results grow with the index level until each run is sized at $100k; from then on every campaign risks the same dollars.</p></div>')
    out.append(f'<div class="panel"><h3>Drawdown from the P&amp;L high</h3><div class="chart sm"><canvas id="cDd"></canvas></div>'
               f'<p class="note">Worst: {usd(-s["max_dd"])} from {day(s["dd_peak"])} to {day(s["dd_trough"])}'
               f'{", recovered " + day(s["dd_recovered"]) if s["dd_recovered"] else ", not yet recovered"}. '
               f'Longest time under water: {s["longest_underwater_days"]} days ({s["longest_underwater_from"]} to {s["longest_underwater_to"]}).</p></div>')
    out.append('<div class="panel"><h3>P&amp;L by year</h3><div class="chart sm"><canvas id="cYr"></canvas></div>'
               '<div class="legend"><span style="--c:var(--pyr)">Pyramid</span><span style="--c:var(--puts)">Puts (2 units)</span></div></div>')

    # ---- year table
    rows = []
    for y in B["yearly"]:
        rows.append([str(y["year"]) + ("*" if y["year"] == yr else ""), span(y["pyramid"], usd(y["pyramid"])),
                     span(y["puts"], usd(y["puts"])), f'<b>{span(y["book"], usd(y["book"]))}</b>',
                     span(y["book_pct"], pct(y["book_pct"])), usd(-y["max_dd_in_year"]) if y["max_dd_in_year"] else "$0",
                     span(y["ndx_pct"], pct(y["ndx_pct"])), y["campaigns"], y["unit_trades"]])
    out.append("<h2>Year by year</h2>")
    out.append(table(["Year", "Pyramid", "Puts", "Book", "% of account", "Worst drawdown in year", "Nasdaq-100", "Campaigns", "Unit trades"], rows))
    out.append(f'<p class="note">* {yr} to {day(asof)}. Price data: hourly NQ futures 2008–2010, HistData 1-minute Nasdaq-100 CFD 2011–2021, '
               f'Dukascopy 1-minute Nasdaq-100 CFD from 2022, each year scaled and carry-adjusted to the real rolled NQ contract.</p>')

    # ---- monthly heatmap
    mrows = []
    for y, vals in sorted(B["monthly"].items()):
        cells = []
        for v in vals:
            if v is None:
                cells.append("")
                continue
            a = min(abs(v) / 8.0, 1.0) * 0.55
            bg = f"rgba(0,138,23,{a:.2f})" if v > 0 else f"rgba(236,70,71,{a:.2f})"
            cells.append(f'<span style="display:block;background:{bg};border-radius:3px;padding:1px 3px">{pct(v)}</span>')
        tot = sum(v for v in vals if v is not None)
        mrows.append([y] + cells + [f"<b>{span(tot, pct(tot))}</b>"])
    out.append(f"<h2>Monthly P&amp;L, % of the {kusd(acc)} account</h2>")
    out.append(table(["Year", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Year"], mrows, "heat"))

    # ---- risk
    def rrow(label, f):
        return [label] + [f(x) for x in (s, p, q)]
    risk = [
        rrow("Profit per year", lambda x: usd(x["profit_per_year"])),
        rrow(f"Return per year, % of {kusd(acc)}", lambda x: pct(x["return_pct"])),
        rrow("Worst drawdown", lambda x: usd(-x["max_dd"])),
        rrow(f"Worst drawdown, % of {kusd(acc)}", lambda x: pct(-x["max_dd_pct"])),
        rrow("Drawdown peak → trough", lambda x: f'{x["dd_peak"]} → {x["dd_trough"]}'),
        rrow("Recovered", lambda x: x["dd_recovered"] or "not yet"),
        rrow("Calmar ratio", lambda x: f'{x["calmar"]:.2f}'),
        rrow("Sharpe (daily)", lambda x: f'{x["sharpe"]:.2f}'),
        rrow("Sortino (daily)", lambda x: f'{x["sortino"]:.2f}'),
        rrow(f"Volatility, % of {kusd(acc)} a year", lambda x: pct(x["vol_pct"], 1, False)),
        rrow("Worst day", lambda x: f'{usd(x["worst_day"])} ({x["worst_day_date"]})'),
        rrow("Worst week", lambda x: usd(x["worst_week"])),
        rrow("Worst month", lambda x: f'{usd(x["worst_month"])} ({x["worst_month_date"]})'),
        rrow("Best month", lambda x: f'{usd(x["best_month"])} ({x["best_month_date"]})'),
        rrow("Worst year", lambda x: f'{usd(x["worst_year"])} ({x["worst_year_date"]})'),
        rrow("Best year", lambda x: f'{usd(x["best_year"])} ({x["best_year_date"]})'),
        rrow("Positive months", lambda x: f'{x["pos_months_pct"]:.0f}%'),
        rrow("Losing years", lambda x: f'{x["losing_years"]} of {x["n_years"]}'),
        rrow("Longest time under water", lambda x: f'{x["longest_underwater_days"]} days'),
        rrow("Peak capital in use (margin + drawdown)", lambda x: usd(x["peak_capital"])),
        rrow("Average margin", lambda x: usd(x["avg_margin"])),
    ]
    out.append("<h2>Risk</h2>")
    out.append(table(["", "Book", "Pyramid", "Puts (2 units)"], risk))
    out.append(f'<p class="note">Daily marks from {day(s["start"])}. Sharpe, Sortino and volatility use daily P&amp;L as a share of the '
               f'{kusd(acc)} account; margin earns T-bill interest on top in practice, which is not counted.</p>')

    # ---- robustness
    h1, h2 = rob["halves"]
    bs, rl = rob["bootstrap"], rob["rolling5y"]
    out.append("<h2>How much to trust the Calmar</h2>")
    out.append('<div class="grid">' + "".join([
        tile("Calmar, first half", f"{h1['calmar']:.2f}", f"{h1['start'][:4]}–{h1['end'][:4]}"),
        tile("Calmar, second half", f"{h2['calmar']:.2f}", f"{h2['start'][:4]}–{h2['end'][:4]}"),
        tile("Rolling 5-year Calmar", f"{rl['median']:.2f}", f"median; worst {rl['min']:.2f}, best {rl['max']:.2f}; {rl['below_0_2']:.0f}% of windows below 0.2"),
        tile("Bootstrap Calmar", f"{bs['calmar_p50']:.2f}", f"5th–95th percentile {bs['calmar_p05']:.2f} to {bs['calmar_p95']:.2f}"),
        tile("Bootstrap worst drawdown", usd(-bs["dd_p50"]), f"median; 1 in 20 paths beyond {usd(-bs['dd_p95'])}"),
        tile("Deeper than history", f"{bs['dd_worse_than_hist_pct']:.0f}%", f"of paths had a worse drawdown than {usd(-s['max_dd'])}"),
    ]) + "</div>")
    out.append('<div class="panel"><h3>Rolling 5-year Calmar ratio</h3><div class="chart sm"><canvas id="cRoll"></canvas></div>'
               '<p class="note">Each point is the 5 years starting that month. Bootstrap: 10,000 paths of the same length, built from '
               '12-month blocks (on average) of the monthly P&amp;L.</p></div>')
    out.append(f'<p class="note"><b>What to plan on:</b> a Calmar between {bs["calmar_p05"]:.2f} and {bs["calmar_p50"]:.2f} rather than the '
               f'backtest\'s {s["calmar"]:.2f}, and a drawdown of up to {kusd(bs["dd_p95"])} per set. Parameters were picked on this same '
               f'history (70% entry, +20% reset), so the backtest flatters them somewhat.</p>')

    # ---- trades
    out.append("<h2>Every trade</h2>")
    cps = B["campaigns"]
    crow = [[c["start"], c["end"], lvl(c["wave_high"]), lvl(c["wave_low"]), pct(-c["pullback_pct"]),
             lvl(c["start_price"]), lvl(c["target"]), c["entries"], c["stopouts"], c["max_units"], outcome(c["outcome"]),
             span(c["pnl_usd"], usd(c["pnl_usd"]))] for c in reversed(cps)]
    oc = B["pyramid_summary"]["outcomes"]
    out.append(f'<div class="panel"><h3>Pyramid campaigns ({len(cps)})</h3>'
               f'<p class="note">Outcomes: {", ".join(f"{v} {outcome(k)}" for k, v in oc.items())} (new low = cancelled when NQ broke the wave low; '
               f'year end = sold at the December close). Units = units bought, stops = stop-outs, max held = most units held at once. Prices are NQ-equivalent levels of the backtest series (the rolled contract, within a '
               f'few percent of the front month at the time). Newest first. <a href="{BASE}campaigns.csv">campaigns.csv</a></p>'
               + table(["Start", "End", "Swing high", "Wave low", "Pullback", "Entry", "Target", "Units",
                        "Stops", "Max held", "Outcome", "P&amp;L"], crow, "tmax", left=(10,)) + "</div>")
    years = sorted({t[0] for t in trades}, reverse=True)
    opts = "".join(f'<option value="{y}">{y}</option>' for y in years)
    out.append(f'<div class="panel"><h3>Pyramid unit trades ({ts_["n"]:,}, about {ts_["per_year"]:.0f} a year)</h3>'
               f'<div class="row"><label for="ySel" class="note">Year</label><select id="ySel">{opts}</select>'
               f'<span class="note" id="ySum"></span><a class="note" href="{BASE}trades.csv">trades.csv (all)</a></div>'
               f'<div class="tscroll tmax"><table><thead><tr><th>Bought (ET)</th><th>Level</th><th>Entry</th><th>Stop</th><th>Sold (ET)</th>'
               f'<th>Exit</th><th class="l">Reason</th><th>MNQ</th><th>P&amp;L</th></tr></thead><tbody id="tBody"></tbody></table></div>'
               f'<p class="note">Win rate {ts_["win_rate"]:.0f}%; average win {usd(ts_["avg_win"])}, average loss {usd(ts_["avg_loss"])}, '
               f'profit factor {ts_["profit_factor"]:.2f}. Exits: ' +
               ", ".join(f'{v["n"]} {esc(k)} ({usd(v["pnl"])})' for k, v in ts_["by_reason"].items()) + ".</p></div>")
    pq = B["put_quarters"]
    prow = [[r["entry"], r["expiry"], lvl(r["strike"]), lvl(r["nq_at_expiry"]) + (" now" if r["status"] == "open" else ""),
             f'×{r["size_x"]:.2f}', usd(r["notional"]),
             f'{r["mnq_puts"]:.1f}', usd(r["premium"]), span(r["hedge_pnl"], usd(r["hedge_pnl"])), esc(r["outcome"]),
             span(r["pnl"], usd(r["pnl"]))] for r in reversed(pq)]
    out.append(f'<div class="panel"><h3>Put quarters ({len(pq)}, 2 units)</h3>'
               f'<p class="note">{ps["otm"]} of {ps["quarters"]} settled quarters expired out of the money; {ps["losses"]} lost money. '
               f'Largest size ×{ps["max_size_x"]:.2f} ({usd(ps["max_notional"])} of notional, sold {ps["max_notional_date"]}). '
               f'Strike and "NQ at expiry" are Nasdaq-100 futures and index levels. <a href="{BASE}put_quarters.csv">put_quarters.csv</a></p>'
               + table(["Sold", "Expiry", "Strike", "NQ at expiry", "Size", "Notional", "MNQ puts", "Premium", "Hedge P&amp;L", "Outcome", "P&amp;L"],
                       prow, "tmax", left=(9,)) + "</div>")

    # ---- costs and caveats
    c = B["config"]
    out.append(f"""<h2>Costs, data and caveats</h2><div class="panel"><ul>
<li><b>Fees:</b> tastytrade, MNQ futures and MNQ options: $0.75 commission + $0.30 clearing + about $0.35 exchange + $0.01 NFA = ${c['mnq_fee']:.2f} per contract per side ({c['fee_bp']:.2f} bp of notional at today's index level, charged as a share of notional in every year).</li>
<li><b>Fills:</b> 1-minute bars; stops and buy-stops fill at their price plus 0.5 NQ point of slippage, gaps fill at the gap price. Option spreads: half a vol point per trade plus fees. Put hedges: 1 bp per side.</li>
<li><b>Margin:</b> CME overnight (SPAN) requirement, about {c['fut_margin']*100:.0f}% of futures notional; short puts about {c['put_margin']*100:.0f}% of put notional. Holding options on the same root removes tastytrade's intraday futures margin.</li>
<li><b>Model, not tape:</b> no free NQ option history exists, so put prices come from a volatility model. The pyramid's price path is a Nasdaq-100 CFD scaled to the real rolled NQ contract each year; validation against NQ futures is in the repository.</li>
<li><b>Year-end rule:</b> each calendar year starts fresh. A pullback armed in December but not entered by the last session is dropped.</li>
<li><b>Hindsight:</b> the 70% entry and +20% reset were chosen on this history among several variants; expect less out of sample.</li>
</ul><p class="note">Code and every CSV: <a href="https://github.com/marcinzieba4-bot/NQPyramidingUP">NQPyramidingUP</a> (src/site_book.py, src/run_tastytrade.py) and
<a href="https://github.com/marcinzieba4-bot/Nq3MPutSelling">Nq3MPutSelling</a>. Generated {B['generated_at'][:16].replace('T', ' ')} UTC from data to {day(asof)}.</p></div>""")

    # ---- data + charts
    eq = B["equity"]
    data = dict(eq=eq, yr=[[y["year"], y["pyramid"], y["puts"], y["book"]] for y in B["yearly"]],
                roll=rob["rolling5y"]["series"], trades=trades)
    out.append(chart_data(data))
    out.append(f'<script src="{CHARTJS}"></script><script>{CHART_JS}')
    out.append("""
lineChart('cEq',D.eq.dates,[{label:'Book',data:D.eq.book,borderColor:'#257de0',borderWidth:2.2},{label:'Pyramid',data:D.eq.pyramid,borderColor:'#f47230'},{label:'Puts (2 units)',data:D.eq.puts,borderColor:'#00b894'}]);
lineChart('cDd',D.eq.dates,[{label:'Drawdown',data:D.eq.dd.map(v=>-v),borderColor:'#ec4647',backgroundColor:'rgba(236,70,71,0.15)',fill:true}]);
new Chart(document.getElementById('cYr'),{type:'bar',data:{labels:D.yr.map(r=>String(r[0])),datasets:[{label:'Pyramid',data:D.yr.map(r=>r[1]),backgroundColor:'#f47230'},{label:'Puts (2 units)',data:D.yr.map(r=>r[2]),backgroundColor:'#00b894'}]},
options:{animation:false,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.dataset.label+': '+fu0(c.parsed.y),footer:it=>'Book: '+fu0(D.yr[it[0].dataIndex][3])}}},scales:{x:{stacked:true,grid:{display:false},ticks:{maxRotation:0,autoSkip:true}},y:{stacked:true,grid:GRID,ticks:{callback:v=>fu(v)}}}}});
lineChart('cRoll',D.roll.map(r=>r[0]),[{label:'5-year Calmar',data:D.roll.map(r=>r[1]),borderColor:'#257de0'}],{fmt:v=>v.toFixed(2),tick:v=>v.toFixed(1)});
const sel=document.getElementById('ySel'),tb=document.getElementById('tBody'),ys=document.getElementById('ySum');
function money(v){const c=v>0?'pos':(v<0?'neg':'');return '<span class="'+c+'">'+fu0(v)+'</span>';}
function lv(v){return Math.round(v).toLocaleString('en-US');}
function show(y){const rows=D.trades.filter(t=>String(t[0])===String(y)).sort((a,b)=>a[3]<b[3]?-1:a[3]>b[3]?1:a[2]-b[2]);let s=0;tb.innerHTML=rows.map(t=>{s+=t[10];return '<tr><td>'+t[3]+'</td><td>'+t[2]+'</td><td>'+lv(t[4])+'</td><td>'+lv(t[5])+'</td><td>'+t[6]+'</td><td>'+lv(t[7])+'</td><td class="l">'+t[8]+'</td><td>'+t[9]+'</td><td>'+money(t[10])+'</td></tr>';}).join('');
ys.innerHTML=rows.length+' trades, '+money(s);}
sel.addEventListener('change',()=>show(sel.value));show(sel.value);
</script>""")
    out.append('<script src="/strategy-desk.js" defer></script></div></body></html>')
    return "".join(out)


# ----------------------------------------------------------------------------- status
def pyramid_text(P, cfg):
    st = P["code"]
    if st == "seek":
        return (f"No units. NQ is {pct(P['off_high_pct'])} from its swing high of {lvl(P['swing_high_fm'])}. "
                f"A trade at or below {lvl(P['arm_level_fm'])} ({pct(P['to_arm_pct'])}, 5% under the high) arms the next wave.")
    if st == "armed":
        return (f"No units. NQ fell {P['pullback_pct']:.1f}% from {lvl(P['swing_high_fm'])} to {lvl(P['wave_low_fm'])}. "
                f"Entry: buy {P['mnq_per_unit']} MNQ on a buy-stop at <b>{lvl(P['entry_level_fm'])}</b> ({pct(P['to_entry_pct'])} from the last close), "
                f"then {P['mnq_per_unit']} more at every +1%. If NQ breaks {lvl(P['wave_low_fm'])} first, the low moves down and the entry level drops with it "
                f"({cfg['retrace']*100:.0f}% of the new range).")
    return (f"Campaign since {P['campaign_start']}: {P['n_units']} units ({P['mnq_held']} MNQ) from a starting level of "
            f"{lvl(P['start_level_fm'])}. Next add at {lvl(P['next_add_fm'])} ({pct(P['to_next_add_pct'])}); nearest stop "
            f"{lvl(P.get('nearest_stop_fm'))} ({pct(P.get('to_nearest_stop_pct'))}); take profit at {lvl(P['target_fm'])} "
            f"({pct(P['to_target_pct'])}); the campaign is cancelled below {lvl(P['wave_low_fm'])}.")


def calls_state(P, C):
    """'on': gate open and units held; 'gate': gate open but nothing to write against; 'off'."""
    if not C["sell"]:
        return "off"
    return "on" if P["code"] == "active" else "gate"


def signal_text(B):
    P, Q, C = B["live"]["pyramid"], B["live"]["puts"], B["live"]["calls"]
    if P["code"] == "seek":
        a = f"Pyramid flat · arms at {lvl(P['arm_level_fm'])} ({pct(P['to_arm_pct'])})"
    elif P["code"] == "armed":
        a = f"Pyramid armed · buy {P['mnq_per_unit']} MNQ at {lvl(P['entry_level_fm'])} ({pct(P['to_entry_pct'])})"
    else:
        a = f"Pyramid long {P['mnq_held']} MNQ · next add {lvl(P['next_add_fm'])} · stop {lvl(P.get('nearest_stop_fm'))}"
    if Q["open"]:
        b = f"{pd.Timestamp(Q['expiry']).strftime('%b')} put {lvl(Q['strike'])} " + (
            "ITM, hedged" if Q["hedged"] else ("ITM" if Q["moneyness_pct"] < 0 else "OTM"))
    else:
        b = "no put open"
    nr = Q["next_roll"]
    c = f"roll {pd.Timestamp(nr['date']).strftime('%b %-d')} at ×{nr['size_x']:.1f}"
    d = {"on": "weekly calls ON", "gate": "call gate open, no units", "off": "weekly calls off"}[calls_state(P, C)]
    return " · ".join([a, b, c, d])


def build_status(B):
    L = B["live"]
    P, Q, C, perf = L["pyramid"], L["puts"], L["calls"], L["perf"]
    asof = B["asof"]
    cfg = B["config"]
    yr = pd.Timestamp(asof).year
    nr = Q["next_roll"]
    out = [head(f"{NAME} status", f"{NAME}: positions, the levels it is waiting for, YTD and QTD."), nav(BASE + "status/")]
    out.append(f"<h1>{NAME} — what is on now</h1>")
    out.append(f'<p class="lede">Marked at the {day(asof)} close. Price levels are in the NQ / MNQ front-month contract '
               f'({lvl(L["front_month"])} at that close). Next: put roll {day(nr["date"])}; year-end close {day(L["year_end"])}.</p>')
    pill = {"seek": '<span class="pill off">FLAT</span>', "armed": '<span class="pill watch">ARMED</span>',
            "active": '<span class="pill on">LONG</span>'}[P["code"]]
    put_pill = ('<span class="pill alert">ITM · HEDGED</span>' if Q["hedged"] else
                '<span class="pill watch">ITM</span>' if Q["moneyness_pct"] < 0 else '<span class="pill on">OTM</span>')
    cs = calls_state(P, C)
    calls_pill = {"on": '<span class="pill on">ON</span>', "gate": '<span class="pill watch">GATE OPEN</span>',
                  "off": '<span class="pill off">OFF</span>'}[cs]
    pv = perf["book"]
    out.append('<div class="grid">' + "".join([
        tile("Pyramid", pill, esc(P["text"])),
        tile("Put sleeve", put_pill, f"{pd.Timestamp(Q['expiry']).strftime('%b %-d')} put, strike {lvl(Q['strike'])}, ×{Q['size_x']:.2f}"),
        tile("Weekly calls", calls_pill, f"model IV {C['model_ratio']:.2f} × VXN vs {C['gate']:.2f} gate"
             + ("; no units to write against" if cs == "gate" else "")),
        tile(f"{yr} to date", span(pv["ytd"]["pct"], pct(pv["ytd"]["pct"], 2)), f"{usd(pv['ytd']['usd'], True)} on {kusd(B['account'])}"),
        tile("Quarter to date", span(pv["qtd"]["pct"], pct(pv["qtd"]["pct"], 2)), usd(pv["qtd"]["usd"], True)),
        tile("Month to date", span(pv["mtd"]["pct"], pct(pv["mtd"]["pct"], 2)), usd(pv["mtd"]["usd"], True)),
    ]) + "</div>")

    # ---- holdings
    out.append("<h2>What the book holds</h2>")
    out.append(f'<div class="panel"><p><b>Pyramid:</b> {pyramid_text(P, cfg)}</p>')
    if P["code"] == "active" and P.get("units"):
        rows = [[u["level"], str(pd.Timestamp(u["entry_time"]).tz_convert("America/New_York").strftime("%Y-%m-%d %H:%M")),
                 lvl(u["entry"] * L["front_month_ratio"]), lvl(u["stop"] * L["front_month_ratio"]), u["mnq"],
                 span(u["open_pnl"], usd(u["open_pnl"]))] for u in P["units"]]
        out.append(table(["Level", "Bought (ET)", "Entry", "Stop", "MNQ", "Open P&amp;L"], rows))
    out.append(f'<p><b>Puts:</b> short {Q["mnq_puts"]:.1f} MNQ-equivalent puts, strike {lvl(Q["strike"])}, sold {day(Q["entry"])} '
               f'for {usd(Q["premium"])}, expiring {day(Q["expiry"])} ({Q["days_left"]} days). NQ is {pct(Q["moneyness_pct"])} from the strike; '
               f'{put_line(Q)}. Quarter P&amp;L so far {span(Q["pnl_to_date"], usd(Q["pnl_to_date"]))}.</p>')
    ctxt = {"on": f'on: sell one 20-delta weekly MNQ call per MNQ held ({P.get("mnq_held", 0)} calls) each week, while the call trades at '
                  f'{C["gate"]:.2f} × VXN or more.',
            "gate": f'the gate is open, but the pyramid holds no units, so there is nothing to sell against. If a campaign starts while '
                    f'it is open, sell one 20-delta weekly MNQ call per MNQ held.',
            "off": f'off: they are sold only while the 20-delta weekly MNQ call trades at {C["gate"]:.2f} × VXN or more.'}[cs]
    out.append(f'<p><b>Weekly calls:</b> {ctxt} VXN {C["vxn"]:.1f}, VIX9D/VIX {C["vix9d_vix"]:.2f}; the model puts the 20-delta weekly '
               f'call at about {C["model_ratio"]:.2f} × VXN (gate {C["gate"]:.2f}). Check the real chain before selling.</p></div>')

    # ---- indicators
    out.append("<h2>Indicators we are waiting on</h2><div class=\"panel\">")
    px = P["price_fm"]
    if P["code"] == "armed":
        out.append(f'<p><b>Pyramid entry</b> — NQ {lvl(px)}; the buy-stop is at {lvl(P["entry_level_fm"])}, '
                   f'{pct(P["to_entry_pct"])} away. Range of the wave: low {lvl(P["wave_low_fm"])} to high {lvl(P["swing_high_fm"])}.</p>')
        out.append(gauge(P["wave_low_fm"], P["swing_high_fm"], px, P["entry_level_fm"],
                         f"low {lvl(P['wave_low_fm'])}", f"high {lvl(P['swing_high_fm'])}"))
    elif P["code"] == "seek":
        out.append(f'<p><b>Pullback to arm a wave</b> — NQ {lvl(px)}, {pct(P["off_high_pct"])} from the swing high {lvl(P["swing_high_fm"])}; '
                   f'a wave arms at {lvl(P["arm_level_fm"])}.</p>')
        out.append(gauge(P["arm_level_fm"] * 0.98, P["swing_high_fm"], px, P["arm_level_fm"],
                         f"arm {lvl(P['arm_level_fm'])}", f"high {lvl(P['swing_high_fm'])}"))
    else:
        out.append(f'<p><b>Next add</b> at {lvl(P["next_add_fm"])} ({pct(P["to_next_add_pct"])}); <b>nearest stop</b> '
                   f'{lvl(P.get("nearest_stop_fm"))} ({pct(P.get("to_nearest_stop_pct"))}); <b>take profit</b> {lvl(P["target_fm"])} '
                   f'({pct(P["to_target_pct"])}).</p>')
        out.append(gauge(P["start_level_fm"], P["target_fm"], px, P["next_add_fm"] or px,
                         f"start {lvl(P['start_level_fm'])}", f"target {lvl(P['target_fm'])}"))
    out.append(f'<p><b>Put hedge</b> — strike {lvl(Q["strike"])}, hedge trigger {lvl(Q["hedge_trigger"])} (5% under). NQ futures '
               f'{lvl(Q["futures"])}: ' + ("below the trigger, so the put is delta-hedged until expiry." if Q["hedged"] else
                                            f'{pct(Q["to_trigger_pct"])} above the trigger.') + "</p>")
    lo = min(Q["futures"], Q["hedge_trigger"]) * 0.97
    out.append(gauge(lo, Q["strike"] * 1.03, Q["futures"], Q["hedge_trigger"], f"{lvl(lo)}", f"strike {lvl(Q['strike'])} +3%"))
    out.append(f'<p><b>Next put sale</b> — {day(nr["date"])}: a 3-month at-the-money put to {day(nr["expiry"])}. The sleeve is '
               f'{usd(nr["deficit"])} below its high, so the recovery rule sizes it at about ×{nr["size_x"]:.2f}: '
               f'{usd(nr["notional"])} of notional, about {nr["mnq_puts"]:.1f} MNQ puts, {usd(nr["premium"])} of premium at today\'s '
               f'{nr["atm_iv"]*100:.1f}% implied vol ({nr["premium_pct"]:.1f}% of the strike). The size is set at the roll from the '
               f'December put\'s final result.</p>')
    out.append(f'<p><b>Weekly-call gate</b> — sell 20-delta weekly calls against pyramid units only at {C["gate"]:.2f} × VXN or more; '
               f'model estimate now {C["model_ratio"]:.2f}' + (" (open, but no units held)" if cs == "gate" else "") + '.</p>')
    out.append(gauge(0.6, 1.0, C["model_ratio"], C["gate"], "0.60 × VXN", "1.00 × VXN"))
    out.append("</div>")

    # ---- performance table
    labels = [("d1", "Last session"), ("mtd", "Month to date"), ("qtd", "Quarter to date"), ("ytd", f"{yr} to date"),
              ("y1", "12 months"), ("y3", "3 years"), ("inception", "Since Jan 2008")]
    rows = []
    for k, lab in labels:
        b, py, pu = perf["book"][k], perf["pyramid"][k], perf["puts"][k]
        rows.append([lab, f'<b>{span(b["pct"], pct(b["pct"], 2))}</b>', span(b["usd"], usd(b["usd"])),
                     span(py["usd"], usd(py["usd"])), span(pu["usd"], usd(pu["usd"]))])
    out.append("<h2>Performance</h2>")
    out.append(table(["Period", f"Book, % of {kusd(B['account'])}", "Book", "Pyramid", "Puts (2 units)"], rows))
    out.append('<p class="note">Model book: the backtest rules run on market data to the last close, tastytrade costs included, '
               'positions marked at the close. Not an account statement.</p>')

    # ---- this year's trades
    out.append(f"<h2>Trades in {yr}</h2>")
    camps = B["live"]["campaigns_this_year"]
    crow = [[c["start"], c["end"], lvl(c["start_price"]), c["entries"], c["stopouts"], c["max_units"],
             outcome(c["outcome"]), span(c["pnl_usd"], usd(c["pnl_usd"]))] for c in camps]
    if P["code"] == "active":
        crow.append([P["campaign_start"], "open", lvl(P["start_level"]), P["entries"], P["stopouts"], P["max_units"],
                     "running", span(P["campaign_pnl"], usd(P["campaign_pnl"]))])
    out.append('<div class="panel"><h3>Pyramid campaigns</h3>' + (table(
        ["Started", "Ended", "Entry level", "Units bought", "Stop-outs", "Max units", "Outcome", "P&amp;L"], crow, left=(6,))
        if crow else '<p class="note">None yet this year.</p>'))
    tr = B["live"]["trades_this_year"]
    trow = [[t["entry_time"], t["level"], lvl(t["entry"]), lvl(t["stop"]), t["exit_time"], lvl(t["exit"]), esc(t["reason"]), t["mnq"],
             span(t["pnl_usd"], usd(t["pnl_usd"]))] for t in sorted(tr, key=lambda t: (t["entry_time"], t["level"]), reverse=True)]
    out.append(f'<h3>Unit trades ({len(tr)})</h3>' + table(
        ["Bought (ET)", "Level", "Entry", "Stop", "Sold (ET)", "Exit", "Reason", "MNQ", "P&amp;L"], trow, "tmax", left=(6,)) +
        '<p class="note">Unit prices are the backtest\'s NQ-equivalent series (the rolled contract), not today\'s front month.</p></div>')
    pq = [r for r in B["put_quarters"] if r["entry"][:4] == str(yr) or r["expiry"][:4] == str(yr)]
    prow = [[r["entry"], r["expiry"], lvl(r["strike"]), f'×{r["size_x"]:.2f}', f'{r["mnq_puts"]:.1f}', usd(r["premium"]),
             span(r["hedge_pnl"], usd(r["hedge_pnl"])), esc(r["outcome"]), span(r["pnl"], usd(r["pnl"]))] for r in reversed(pq)]
    out.append('<div class="panel"><h3>Put quarters</h3>' + table(
        ["Sold", "Expiry", "Strike", "Size", "MNQ puts", "Premium", "Hedge P&amp;L", "Outcome", "P&amp;L"], prow, left=(7,)) + "</div>")

    # ---- what's next
    nxt = []
    if P["code"] == "armed":
        nxt.append(f"Keep a buy-stop for {P['mnq_per_unit']} MNQ at {lvl(P['entry_level_fm'])}; when it fills, place its 1% stop and the next buy-stop 1% higher.")
    elif P["code"] == "seek":
        nxt.append(f"Nothing to place until NQ falls to {lvl(P['arm_level_fm'])}; then the entry level is the low + 70% of the fall.")
    else:
        nxt.append(f"Keep the stops on every unit and a buy-stop at {lvl(P['next_add_fm'])}; sell everything at {lvl(P['target_fm'])}.")
    nxt.append(f"{day(nr['date'])}: the {pd.Timestamp(Q['expiry']).strftime('%B')} put expires" +
               (" and its hedge futures are closed with it" if Q["hedged"] else "") +
               f"; sell the {pd.Timestamp(nr['expiry']).strftime('%B %Y')} 3-month ATM put at about ×{nr['size_x']:.1f} ({nr['mnq_puts']:.0f} MNQ puts).")
    nxt.append("Futures roll: open units move to the next quarterly contract about a week before expiry; shift each stop and buy-stop by the roll spread.")
    nxt.append(f"{day(L['year_end'])}: any open pyramid units are sold at the close. The year starts fresh: the swing high resets to the first "
               f"price of {yr + 1}, and an armed wave that was not entered is dropped.")
    out.append("<h2>What's next</h2><ul>" + "".join(f"<li>{x}</li>" for x in nxt) + "</ul>")
    out.append(f'<p class="note">Generated {B["generated_at"][:16].replace("T", " ")} UTC. <a href="{BASE}">Full report, rules and every trade →</a></p>')
    out.append('<script src="/strategy-desk.js" defer></script></div></body></html>')
    return "".join(out)


# ----------------------------------------------------------------------------- desk values
def desk(B):
    s = B["stats"]["book"]
    pv = B["live"]["perf"]["book"]
    Q = B["live"]["puts"]
    return dict(name=NAME, sub=SUB, base=BASE, asof=B["asof"], year=str(pd.Timestamp(B["asof"]).year),
                ytd=pv["ytd"]["pct"], qtd=pv["qtd"]["pct"], mtd=pv["mtd"]["pct"], next=Q["next_roll"]["date"],
                signal=signal_text(B), return_pct=s["return_pct"], sharpe=s["sharpe"], max_dd_pct=s["max_dd_pct"],
                calmar=s["calmar"], profit_per_year=s["profit_per_year"], max_dd=s["max_dd"], account=B["account"],
                start=s["start"], end=s["end"], put_units=B["put_units"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="results/site")
    a = ap.parse_args()
    B = json.load(open(os.path.join(a.book, "book.json")))
    tr = pd.read_csv(os.path.join(a.book, "trades.csv"))
    trades = [[int(r.year), int(r.campaign), int(r.level), r.entry_time, round(r.entry, 2), round(r.stop, 2), r.exit_time,
               round(r.exit, 2), r.reason, int(r.mnq), round(r.pnl_usd)] for r in tr.itertuples()]
    d = os.path.join(a.book, DIR)
    os.makedirs(os.path.join(d, "status"), exist_ok=True)
    with open(os.path.join(d, "index.html"), "w") as f:
        f.write(build_report(B, trades))
    with open(os.path.join(d, "status", "index.html"), "w") as f:
        f.write(build_status(B))
    for n in ("trades.csv", "campaigns.csv", "put_quarters.csv"):
        shutil.copy(os.path.join(a.book, n), os.path.join(d, n))
    with open(os.path.join(a.book, "desk.json"), "w") as f:
        json.dump(desk(B), f, indent=1)
    print("wrote", d, "| signal:", signal_text(B))


if __name__ == "__main__":
    main()
