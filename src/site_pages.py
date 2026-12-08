"""Render the QQQ Recovery Book pages for the ZembiHF site from book.json (written by src/site_book.py).

Writes into --book (the directory that holds book.json):
  Strategies/NQRecoveryPyramid/index.html          full report: logic, backtest, risk, every trade
  Strategies/NQRecoveryPyramid/status/index.html   what is on now: positions, levels we wait for, YTD / QTD
  Strategies/NQRecoveryPyramid/{trades,campaigns,put_quarters}.csv   downloads
  desk.json                                         values for the main-page card and the strategies page
(The URL keeps the name of the first, MNQ version of the page.)

Usage: python3 -I src/site_pages.py --book results/site
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil

import pandas as pd

NAME = "QQQ Recovery Book"
BASE = "/Strategies/NQRecoveryPyramid/"
DIR = "Strategies/NQRecoveryPyramid"
SUB = "Recovery pyramid in QQQ shares + quarterly QQQ puts · one tastytrade account"
M = "−"
CHARTJS = "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"
FONTS = "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap"
CSS = """
:root{color-scheme:light;--bg:#ffffff;--panel:#fcfcfb;--ink:#0b0b0b;--ink2:#52514e;--line:rgba(11,11,11,0.12);--accent:#257de0;--book:#257de0;--pyr:#f47230;--puts:#00b894;--cash:#8a94a0;--mnq:#9b8bd4;--pos:#008a17;--neg:#ec4647;--warn:#d28e05;--font:'IBM Plex Sans',system-ui,sans-serif;--head:'IBM Plex Sans',system-ui,sans-serif;--mono:'IBM Plex Mono',monospace}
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
.tag{display:inline-block;padding:0 6px;border-radius:4px;font-size:.72rem;font-weight:600;letter-spacing:.02em}
.tag.p{background:color-mix(in srgb,var(--pyr) 16%,transparent);color:#b4501a}.tag.u{background:color-mix(in srgb,var(--puts) 16%,transparent);color:#00795f}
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


def qp(x):
    """A QQQ price."""
    return "–" if x is None else f"${x:,.2f}"


def fx(x, d=2):
    """A signed number with a real minus sign."""
    return "–" if x is None else (M if x < 0 and round(abs(x), d) > 0 else "") + f"{abs(x):.{d}f}"


def num(x, d=2):
    return "–" if x is None else f"{x:,.{d}f}"


def shares(n):
    if n is None:
        return "–"
    return f"{M}{abs(n):,}" if n < 0 else f"{n:,}"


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
function money(v){const c=v>0?'pos':(v<0?'neg':'');return '<span class="'+c+'">'+fu0(v)+'</span>';}
function px(v){return v===null||v===''?'–':Number(v).toFixed(2);}
function tag(s){return '<span class="tag '+(s==='Pyramid'?'p':'u')+'">'+s+'</span>';}
function sd(s,y){return s.slice(0,5)===String(y)+'-'?s.slice(5):s;}
function ledgerRow(t){return '<tr><td>'+sd(t[2],t[0])+'</td><td class="l">'+tag(t[1])+' '+t[3]+'</td><td>'+px(t[4])+'</td><td>'+px(t[5])+'</td><td>'+sd(t[6],t[0])+'</td><td>'+px(t[7])+'</td><td class="l">'+t[8]+'</td><td>'+t[9]+'</td><td>'+money(t[10])+'</td></tr>';}
"""

LEDGER_COLS = ["Opened (ET)", "Trade", "QQQ in", "Stop", "Closed (ET)", "QQQ out", "Outcome", "Size", "P&amp;L"]
LEDGER_LEFT = (1, 6)
PUT_OUTCOME = {"expired OTM": "expired OTM", "ITM, loss": "ITM, loss", "ITM, still a profit": "ITM, profit",
               "open (marked to market)": "open"}


def chart_data(obj):
    return "<script>const D=" + json.dumps(obj, separators=(",", ":")) + ";</script>"


# ----------------------------------------------------------------------------- the combined ledger
def put_reason(r):
    o = PUT_OUTCOME.get(r["outcome"], r["outcome"]) or ("open" if r["status"] == "open" else "")
    return o + (f" · hedged {r['hedged_from'][5:]}" if r.get("hedged_from") else "")


def short_day(s, year):
    """Drop the year from a date in the row's year (the tables are per year)."""
    return s[5:] if s[:5] == f"{year}-" else s


def ledger(trades, quarters):
    """Pyramid units and put quarters as one list: [year, sleeve, opened, trade, in, stop, closed, out,
    reason, size, pnl], oldest first."""
    rows = [[int(t["year"]), "Pyramid", t["entry_time"], f"unit {int(t['level'])}", t["entry"], t["stop"],
             t["exit_time"], t["exit"], t["reason"], f"{int(t['shares'])} sh", round(t["pnl_usd"])] for t in trades]
    for r in quarters:
        rows.append([int(r["entry"][:4]), "Puts", r["entry"], f"sold {r['contracts']} × {r['strike']:.0f}",
                     r["qqq_at_sale"], "", r["expiry"],
                     r["qqq_at_expiry"], put_reason(r), f"{r['contracts']} ct", round(r["pnl"])])
    return sorted(rows, key=lambda x: (x[2], x[1]))


def ledger_html(rows, year):
    out = []
    for t in rows:
        tg = "p" if t[1] == "Pyramid" else "u"
        out.append([short_day(t[2], year), f'<span class="tag {tg}">{t[1]}</span> {esc(t[3])}', num(t[4]),
                    num(t[5]) if t[5] != "" else "–", short_day(t[6], year), num(t[7]), esc(t[8]), t[9],
                    span(t[10], usd(t[10]))])
    return out


# ----------------------------------------------------------------------------- shared text
def rules_html(B):
    c = B["config"]
    L = B["live"]
    spu = L["pyramid"].get("shares_per_unit")
    nr = L["puts"]["next_roll"]
    net = B["net"]
    return f"""
<div class="sleeves">
<div class="panel sleeve"><h3>1. The pyramid (QQQ shares)</h3>
<ol>
<li><b>Swing high.</b> Track the highest price since January, or since the last campaign ended.</li>
<li><b>Arm.</b> A fall of at least {c['pullback']*100:.0f}% from that high arms a wave; track the wave low.</li>
<li><b>Enter.</b> When QQQ climbs back {c['retrace']*100:.0f}% of the fall (low + {c['retrace']*100:.0f}% × (high − low)), buy 1 unit on a buy-stop. That price is the campaign's starting level.</li>
<li><b>Add.</b> A buy-stop at every +{c['step']*100:.0f}% above the starting level (start × 1.01<sup>k</sup>), one unit per level.</li>
<li><b>Stop.</b> Every unit has its own stop {c['stop']*100:.0f}% below its entry. A stopped level is bought again if QQQ climbs back through it.</li>
<li><b>Take profit.</b> Sell everything at +{c['take_profit']*100:.0f}% above the starting level, then wait for a new {c['pullback']*100:.0f}% pullback.</li>
<li><b>Cancel.</b> If QQQ trades below the wave low, the campaign ends (its units are stopped by then), the low moves down and the {c['retrace']*100:.0f}% level is recomputed.</li>
<li><b>Year end.</b> Anything open is sold at the last December close; January starts from scratch.</li>
</ol>
<p class="m">Size: 1 unit = $100k of QQQ at the campaign's starting level ({spu} shares at today's price). Stops and buy-stops work in regular hours only (9:30–16:00 ET), as stop orders on QQQ do; a gap through a level fills at the open. Profits are not reinvested.</p>
</div>
<div class="panel sleeve"><h3>2. The put sleeve (QQQ options), 2 units</h3>
<ol>
<li><b>Sell.</b> On every quarterly expiry (third Friday of March, June, September, December), sell 3-month QQQ puts struck at the 3-month forward price (about 1% above QQQ), $100k of notional per unit, in whole contracts of 100 shares ({nr['contracts']} contracts for the next sale).</li>
<li><b>Recover.</b> After a losing quarter, size the next sale so that its premium, if the puts expire worthless, repays the whole loss on top of the normal premium. No cap; profits are not reinvested.</li>
<li><b>Hedge.</b> Once QQQ closes {c['hedge_trigger']*100:.0f}% or more below the strike, hedge the puts' delta with QQQ shares at every close until expiry. Puts that finish in the money are assigned, and the shares they deliver close the hedge.</li>
</ol>
<p class="m">From the companion study <a href="https://github.com/marcinzieba4-bot/Nq3MPutSelling">Nq3MPutSelling</a>. Put prices come from Black-76 and a volatility model fitted to VXN, VIX3M and VOLQ (no free history of option prices exists); QQQ options trade at the implied volatility of Nasdaq-100 options.</p>
</div>
<div class="panel sleeve"><h3>3. One account, one QQQ position</h3>
<ul>
<li>Both sleeves trade QQQ in one tastytrade account, so the account holds a single net position: <b>the pyramid's shares minus the put hedge</b>. The pyramid's orders still trade whole units and the hedge is adjusted at the close; a hedge sale first takes the pyramid's shares and only the rest is a short.</li>
<li>Only the net position pays carry: QQQ's {c['expense']*100:.2f}% expense ratio on a long, margin interest on what a long borrows beyond the account (tastytrade charges {c['debit_rate']*100:.2f}% now; modelled as T-bills + {c['margin_spread']*100:.1f}% for the whole history), and the T-bill rate on a net short (short proceeds earn nothing, dividends are owed). Netting saved {usd(net['netting_saving'])} of carry over the backtest.</li>
<li>Margin: portfolio margin, about {c['pm_move']*100:.0f}% of the net QQQ position plus {c['put_margin']*100:.0f}% of the put notional. The pyramid can hold up to {B['pyramid_summary']['max_units']} units; Reg T (50%) would cap it at about 8.</li>
</ul>
<h3>Weekly calls: off</h3>
<p class="m">The original pyramid also sold a 20-delta weekly call against every unit. At realistic weekly implied vols (about 0.74 × VXN) the calls add nothing, so they are off. They switch on only if the 20-delta weekly QQQ call trades at {B['call_gate']:.2f} × VXN or more (shown on the status page).</p>
</div>
</div>"""


def put_line(q):
    if q["hedged"]:
        return (f"hedged since {day(q['hedge_since'])}: the hedge is short {shares(-q['hedge_shares'])} QQQ shares "
                f"(delta {fx(q['put_delta'])} per put)")
    return f"not hedged; the hedge starts at a close below {qp(q['hedge_trigger'])}"


def position_line(N):
    p, h, n = N["pyramid_shares"], N["hedge_shares"], N["net_shares"]
    side = "long" if n > 0 else ("short" if n < 0 else "flat")
    txt = (f"net <b>{side} {abs(n):,} QQQ</b> ({usd(abs(N['net_usd']))}) = pyramid {shares(p)} + put hedge {shares(h)} shares")
    if n > 0 and N["borrowed"] > 0:
        txt += f"; {usd(N['borrowed'])} on margin"
    return txt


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
    cmp_, mq = B["compare"], B["compare"]["mnq"]
    net = B["net"]
    out = [head(NAME, f"{NAME}: backtest, rules, risk and every trade, 2008 to {asof}."), nav(BASE)]
    out.append(f"<h1>{NAME}</h1>")
    out.append(
        f'<p class="lede">A two-sleeve Nasdaq-100 book on <b>QQQ</b>, for one tastytrade account. The <b>pyramid</b> buys QQQ '
        f'shares only when QQQ climbs back out of a pullback of 5% or more, adds a unit at every further +1%, gives every unit '
        f'its own 1% stop and sells everything at +20%. The <b>put sleeve</b> sells 3-month at-the-money QQQ puts every '
        f'quarter and hedges them with QQQ shares once QQQ is 5% under the strike. Both sleeves sit in one account, so the '
        f'pyramid\'s shares and the put hedge are <b>one net QQQ position</b>. Backtest {day(s["start"])} to {day(s["end"])} at '
        f'tastytrade costs and QQQ carry, one set on a {kusd(acc)} account: <b>{usd(s["profit_per_year"])} a year</b> '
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
        tile("Same rules on MNQ", f"{mq['calmar']:.2f}", f"Calmar of the futures version · {usd(mq['profit_per_year'])} a year, worst drawdown {usd(-mq['max_dd'])}"),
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
    out.append(f"""<div class="panel"><h3>Why the two sleeves share one account</h3><ul>
<li>The pyramid holds QQQ on {days_in:.0f}% of days. It earns in recoveries and trends (best years {", ".join(f"{y['year']} {usd(y['pyramid'], True)}" for y in sorted(best, key=lambda y: y['year']))}) and pays a string of 1% stops in choppy years (worst {", ".join(f"{y['year']} {usd(y['pyramid'])}" for y in sorted(worst, key=lambda y: y['year']))}).</li>
<li>The puts collect premium in calm and rising markets and lose in sharp sell-offs, when the pyramid is usually flat or cancelled. Monthly P&amp;L correlation between the two: {B['monthly_corr']:.2f}.</li>
<li>The put hedge was needed in {ps['hedged']} of {len(B['put_quarters'])} quarters. On {net['days_netted_pct']:.0f}% of days the pyramid held shares while the hedge was short, and the two simply offset; the account was net short on {net['days_short_pct']:.0f}% of days and borrowed beyond the {kusd(acc)} on {net['days_borrowing_pct']:.0f}%. Largest net long {usd(net['max_long'])} ({day(net['max_long_date'])}), largest net short {usd(-net['max_short'])} ({day(net['max_short_date'])}).</li>
<li>Carry over the whole backtest: {usd(net['carry_total'])} ({usd(net['carry_total'] / s['years'])} a year); with the sleeves in separate accounts it would have been {usd(net['carry_apart'])}. Peak capital in use (margin + drawdown) was {usd(s['peak_capital'])}; the {kusd(acc)} account adds a buffer for a deeper drawdown than history (see robustness).</li>
</ul></div>""")

    # ---- performance charts
    out.append("<h2>Performance</h2>")
    out.append(f'<div class="panel"><h3>Cumulative P&amp;L per set</h3><div class="chart"><canvas id="cEq"></canvas></div>'
               f'<div class="legend"><span style="--c:var(--book)">Book</span><span style="--c:var(--pyr)">Pyramid</span>'
               f'<span style="--c:var(--puts)">Puts (2 units)</span><span style="--c:var(--cash)">Carry</span>'
               f'<span style="--c:var(--mnq)">Same rules on MNQ (dashed)</span></div>'
               f'<p class="note">Weekly closes, in dollars, not compounded. Carry = QQQ expense ratio and margin interest on the net '
               f'position (futures carry theirs in the price). The pyramid\'s yearly results grow with the index level until each run '
               f'is sized at $100k; from then on every campaign risks the same dollars.</p></div>')
    out.append(f'<div class="panel"><h3>Drawdown from the P&amp;L high</h3><div class="chart sm"><canvas id="cDd"></canvas></div>'
               f'<p class="note">Worst: {usd(-s["max_dd"])} from {day(s["dd_peak"])} to {day(s["dd_trough"])}'
               f'{", recovered " + day(s["dd_recovered"]) if s["dd_recovered"] else ", not yet recovered"}. '
               f'Longest time under water: {s["longest_underwater_days"]} days ({s["longest_underwater_from"]} to {s["longest_underwater_to"]}).</p></div>')
    out.append('<div class="panel"><h3>Net QQQ position</h3><div class="chart sm"><canvas id="cNet"></canvas></div>'
               '<p class="note">Dollar value of the account\'s QQQ shares at each Friday close: the pyramid\'s units (up) minus the '
               'put hedge (down). Above the dashed line the position borrows on margin.</p></div>')
    out.append('<div class="panel"><h3>P&amp;L by year</h3><div class="chart sm"><canvas id="cYr"></canvas></div>'
               '<div class="legend"><span style="--c:var(--pyr)">Pyramid</span><span style="--c:var(--puts)">Puts (2 units)</span>'
               '<span style="--c:var(--cash)">Carry</span></div></div>')

    # ---- year table
    rows = []
    for y in B["yearly"]:
        rows.append([str(y["year"]) + ("*" if y["year"] == yr else ""), span(y["pyramid"], usd(y["pyramid"])),
                     span(y["puts"], usd(y["puts"])), span(y["carry"], usd(y["carry"])), f'<b>{span(y["book"], usd(y["book"]))}</b>',
                     span(y["book_pct"], pct(y["book_pct"])), usd(-y["max_dd_in_year"]) if y["max_dd_in_year"] else "$0",
                     span(y["ndx_pct"], pct(y["ndx_pct"])), y["unit_trades"], span(y["mnq_book"], usd(y["mnq_book"]))])
    out.append("<h2>Year by year</h2>")
    out.append(table(["Year", "Pyramid", "Puts", "Carry", "Book", "% of account", "Worst drawdown in year", "Nasdaq-100",
                      "Unit trades", "MNQ version"], rows))
    out.append(f'<p class="note">* {yr} to {day(asof)}. MNQ version = the same rules on MNQ futures (23-hour stops) and MNQ options, '
               f'no carry. Price data: hourly NQ futures 2008–2010, HistData 1-minute Nasdaq-100 CFD 2011–2021, Dukascopy 1-minute '
               f'Nasdaq-100 CFD from 2022, each year scaled and carry-adjusted to the real rolled NQ contract; the QQQ pyramid uses '
               f'its regular-hours bars only.</p>')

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
        return [label] + [f(x) for x in (s, p, q, mq)]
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
    out.append(table(["", "Book", "Pyramid", "Puts (2 units)", "MNQ version (book)"], risk))
    out.append(f'<p class="note">Daily marks from {day(s["start"])}. Sharpe, Sortino and volatility use daily P&amp;L as a share of the '
               f'{kusd(acc)} account. The book includes the carry of the net QQQ position; the Pyramid and Puts columns are before it. '
               f'Interest on the account\'s own cash is not counted (for futures it would be).</p>')

    # ---- QQQ vs MNQ
    yd = sorted((y for y in B["yearly"]), key=lambda y: -abs(y["pyramid"] - y["mnq_pyramid"]))[:4]
    out.append("<h2>QQQ or MNQ</h2>")
    crow = [["Profit per year", usd(s["profit_per_year"]), usd(mq["profit_per_year"])],
            ["Worst drawdown", usd(-s["max_dd"]), usd(-mq["max_dd"])],
            ["Calmar ratio", f'{s["calmar"]:.2f}', f'{mq["calmar"]:.2f}'],
            ["Sharpe (daily)", f'{s["sharpe"]:.2f}', f'{mq["sharpe"]:.2f}'],
            ["Worst year", f'{usd(s["worst_year"])} ({s["worst_year_date"]})', f'{usd(mq["worst_year"])} ({mq["worst_year_date"]})'],
            ["Peak capital in use", usd(s["peak_capital"]), usd(mq["peak_capital"])],
            ["Pyramid P&amp;L, all years", usd(cmp_["qqq_pyramid_total"]), usd(cmp_["mnq_pyramid_total"])],
            ["Puts P&amp;L, all years", usd(cmp_["qqq_puts_total"]), usd(cmp_["mnq_puts_total"])],
            ["Carry, all years", usd(net["carry_total"]), "in the futures price"],
            ["Pyramid unit trades", f'{cmp_["qqq_trades"]:,}', f'{cmp_["mnq_trades"]:,}']]
    out.append(table(["", "QQQ book (this page)", "MNQ version"], crow))
    out.append(f'<p class="note">Same rules, same data. The pyramids differ because QQQ stops and buy-stops only work from 9:30 to '
               f'16:00 ET: a level crossed and crossed back overnight does not trade, and a gap through a level fills at the open. '
               f'That gives {cmp_["qqq_trades"]:,} unit trades instead of {cmp_["mnq_trades"]:,}; it helped in some years and hurt in '
               f'others (largest differences: ' + ", ".join(f'{y["year"]} {usd(y["pyramid"] - y["mnq_pyramid"], True)}' for y in sorted(yd, key=lambda y: y["year"]))
               + '). QQQ also needs portfolio margin, where MNQ needs only the CME margin (about 7% of notional).</p>')

    # ---- robustness
    h1, h2 = rob["halves"]
    bs, rl = rob["bootstrap"], rob["rolling5y"]
    out.append("<h2>How much to trust the Calmar</h2>")
    out.append('<div class="grid">' + "".join([
        tile("Calmar, first half", f"{h1['calmar']:.2f}", f"{h1['start'][:4]}–{h1['end'][:4]}"),
        tile("Calmar, second half", f"{h2['calmar']:.2f}", f"{h2['start'][:4]}–{h2['end'][:4]}"),
        tile("Rolling 5-year Calmar", f"{rl['median']:.2f}", f"median; worst {fx(rl['min'])}, best {fx(rl['max'])}; {rl['below_0_2']:.0f}% of windows below 0.2"),
        tile("Bootstrap Calmar", f"{bs['calmar_p50']:.2f}", f"5th–95th percentile {bs['calmar_p05']:.2f} to {bs['calmar_p95']:.2f}"),
        tile("Bootstrap worst drawdown", usd(-bs["dd_p50"]), f"median; 1 in 20 paths beyond {usd(-bs['dd_p95'])}"),
        tile("Deeper than history", f"{bs['dd_worse_than_hist_pct']:.0f}%", f"of paths had a worse drawdown than {usd(-s['max_dd'])}"),
    ]) + "</div>")
    out.append('<div class="panel"><h3>Rolling 5-year Calmar ratio</h3><div class="chart sm"><canvas id="cRoll"></canvas></div>'
               '<p class="note">Each point is the 5 years starting that month. Bootstrap: 10,000 paths of the same length, built from '
               '12-month blocks (on average) of the monthly P&amp;L.</p></div>')
    out.append(f'<p class="note"><b>What to plan on:</b> the bootstrap spreads the Calmar from {bs["calmar_p05"]:.2f} to '
               f'{bs["calmar_p95"]:.2f} (median {bs["calmar_p50"]:.2f}, backtest {s["calmar"]:.2f}); plan on the lower half of that range '
               f'and a drawdown of up to {kusd(bs["dd_p95"])} per set. Parameters were picked on this same history (70% entry, '
               f'+20% reset), so the backtest flatters them somewhat.</p>')

    # ---- trades
    out.append("<h2>Every trade</h2>")
    cps = B["campaigns"]
    crow = [[c["start"], c["end"], num(c["wave_high"]), num(c["wave_low"]), pct(-c["pullback_pct"]),
             num(c["start_price"]), num(c["target"]), c["entries"], c["stopouts"], c["max_units"], outcome(c["outcome"]),
             span(c["pnl_usd"], usd(c["pnl_usd"]))] for c in reversed(cps)]
    oc = B["pyramid_summary"]["outcomes"]
    out.append(f'<div class="panel"><h3>Pyramid campaigns ({len(cps)})</h3>'
               f'<p class="note">Outcomes: {", ".join(f"{v} {outcome(k)}" for k, v in oc.items())} (new low = cancelled when QQQ broke the wave low; '
               f'year end = sold at the December close). Units = units bought, stops = stop-outs, max held = most units held at once. '
               f'Prices are QQQ-equivalent: the backtest series times that day\'s QQQ ratio. Newest first. <a href="{BASE}campaigns.csv">campaigns.csv</a></p>'
               + table(["Start", "End", "Swing high", "Wave low", "Pullback", "Entry", "Target", "Units",
                        "Stops", "Max held", "Outcome", "P&amp;L"], crow, "tmax", left=(10,)) + "</div>")
    rows = ledger(trades, B["put_quarters"])
    years = sorted({t[0] for t in rows}, reverse=True)
    opts = "".join(f'<option value="{y}">{y}</option>' for y in years)
    th = "".join(f'<th class="l">{c}</th>' if i in LEDGER_LEFT else f"<th>{c}</th>" for i, c in enumerate(LEDGER_COLS))
    out.append(f'<div class="panel"><h3>All trades, both sleeves</h3>'
               f'<div class="row"><label for="ySel" class="note">Year</label><select id="ySel">{opts}</select>'
               f'<span class="note" id="ySum"></span><a class="note" href="{BASE}trades.csv">trades.csv</a>'
               f'<a class="note" href="{BASE}put_quarters.csv">put_quarters.csv</a></div>'
               f'<div class="tscroll tmax"><table><thead><tr>{th}</tr></thead><tbody id="tBody"></tbody></table></div>'
               f'<p class="note">Pyramid: {ts_["n"]:,} unit trades (about {ts_["per_year"]:.0f} a year), win rate {ts_["win_rate"]:.0f}%; '
               f'average win {usd(ts_["avg_win"])}, average loss {usd(ts_["avg_loss"])}, profit factor {ts_["profit_factor"]:.2f}. Exits: ' +
               ", ".join(f'{v["n"]} {esc(k)} ({usd(v["pnl"])})' for k, v in ts_["by_reason"].items()) +
               '. A put row is one quarter: QQQ in = QQQ at the sale, QQQ out = QQQ at expiry; its P&amp;L includes the hedge. '
               'QQQ prices of the pyramid are QQQ-equivalent (the backtest series times that day\'s QQQ ratio).</p></div>')
    pq = B["put_quarters"]
    prow = [[r["entry"], r["expiry"], num(r["strike"], 0), num(r["qqq_at_expiry"]) + (" now" if r["status"] == "open" else ""),
             f'×{r["size_x"]:.2f}', r["contracts"], usd(r["premium"]), r["hedged_from"] or "–",
             span(r["hedge_pnl"], usd(r["hedge_pnl"])), esc(r["outcome"]), span(r["pnl"], usd(r["pnl"]))] for r in reversed(pq)]
    out.append(f'<div class="panel"><h3>Put quarters ({len(pq)}, 2 units)</h3>'
               f'<p class="note">{ps["otm"]} of {ps["quarters"]} settled quarters expired out of the money; {ps["losses"]} lost money; '
               f'the hedge was on in {ps["hedged"]}. Largest size ×{ps["max_size_x"]:.2f} ({usd(ps["max_notional"])} of notional, sold '
               f'{ps["max_notional_date"]}); at most {ps["max_contracts"]} contracts. Strikes and prices are QQQ-equivalent (index levels '
               f'times QQQ / index at the sale). <a href="{BASE}put_quarters.csv">put_quarters.csv</a></p>'
               + table(["Sold", "Expiry", "Strike", "QQQ at expiry", "Size", "Contracts", "Premium", "Hedged from", "Hedge P&amp;L",
                        "Outcome", "P&amp;L"], prow, "tmax", left=(9,)) + "</div>")

    # ---- costs and caveats
    c = B["config"]
    out.append(f"""<h2>Costs, data and caveats</h2><div class="panel"><ul>
<li><b>Shares:</b> $0 commission at tastytrade; regulatory fees on sales, charged as {c['fee_bp']:.2f} bp of notional per side. Fills on 1-minute bars of the regular session: stops and buy-stops fill at their price plus 0.5 index point of slippage (about 0.2 bp, a cent on QQQ), gaps fill at the gap price.</li>
<li><b>Options:</b> QQQ puts at tastytrade: ${c['opt_open']:.0f} a contract to open (at most ${c['opt_cap']:.0f} a leg), $0 to close, plus about ${c['opt_other']:.2f} of clearing and regulatory fees per contract; half a volatility point of spread on every sale; the hedge pays 1 bp per side. All {ps['quarters'] + 1} quarters cost {usd(ps['fees'])} in fees together.</li>
<li><b>Carry:</b> QQQ's {c['expense']*100:.2f}% expense ratio on long shares; margin interest at T-bills + {c['margin_spread']*100:.1f}% on what a long borrows beyond {kusd(acc)} (tastytrade's rate is {c['debit_rate']*100:.2f}% today); T-bills on a net short. The book does not count interest on the account's own cash.</li>
<li><b>Margin:</b> portfolio margin (tastytrade asks for about $125k of equity to open it), modelled as {c['pm_move']*100:.0f}% of the net QQQ position plus {c['put_margin']*100:.0f}% of the put notional. In a Reg T account the pyramid would be capped at about 8 units.</li>
<li><b>QQQ vs the index:</b> the backtest series is the Nasdaq-100 (rolled NQ contract); QQQ follows it to within its expense ratio and dividends, which the carry covers. QQQ options are American: a deep in-the-money put can be assigned early, which closes it at its intrinsic value a little sooner than the model.</li>
<li><b>Model, not tape:</b> no free option history exists, so put prices come from a volatility model. The price path is a Nasdaq-100 CFD scaled to the real rolled NQ contract each year; validation against NQ futures is in the repository. In 2008–2010 the data is hourly, so the regular session starts at the 10:00 bar.</li>
<li><b>Access:</b> EU retail accounts may be blocked from buying US-listed ETFs such as QQQ (PRIIPs: no key information document); check this before trading. QQQ options are not affected.</li>
<li><b>Year-end rule:</b> each calendar year starts fresh. A pullback armed in December but not entered by the last session is dropped.</li>
<li><b>Hindsight:</b> the 70% entry and +20% reset were chosen on this history among several variants; expect less out of sample.</li>
</ul><p class="note">Code and every CSV: <a href="https://github.com/marcinzieba4-bot/NQPyramidingUP">NQPyramidingUP</a> (src/site_book.py, src/run_tastytrade.py) and
<a href="https://github.com/marcinzieba4-bot/Nq3MPutSelling">Nq3MPutSelling</a>. Generated {B['generated_at'][:16].replace('T', ' ')} UTC from data to {day(asof)}.</p></div>""")

    # ---- data + charts
    eq = B["equity"]
    data = dict(eq=eq, yr=[[y["year"], y["pyramid"], y["puts"], y["carry"], y["book"]] for y in B["yearly"]],
                roll=rob["rolling5y"]["series"], led=rows, acc=acc)
    out.append(chart_data(data))
    out.append(f'<script src="{CHARTJS}"></script><script>{CHART_JS}')
    out.append("""
lineChart('cEq',D.eq.dates,[{label:'Book',data:D.eq.book,borderColor:'#257de0',borderWidth:2.2},{label:'Pyramid',data:D.eq.pyramid,borderColor:'#f47230'},{label:'Puts (2 units)',data:D.eq.puts,borderColor:'#00b894'},{label:'Carry',data:D.eq.carry,borderColor:'#8a94a0'},{label:'Same rules on MNQ',data:D.eq.mnq,borderColor:'#9b8bd4',borderDash:[5,4],borderWidth:1.4}]);
lineChart('cDd',D.eq.dates,[{label:'Drawdown',data:D.eq.dd.map(v=>-v),borderColor:'#ec4647',backgroundColor:'rgba(236,70,71,0.15)',fill:true}]);
lineChart('cNet',D.eq.dates,[{label:'Net QQQ position',data:D.eq.net,borderColor:'#52514e',borderWidth:1.2,fill:{target:'origin',above:'rgba(37,125,224,0.30)',below:'rgba(236,70,71,0.30)'}},{label:'Account',data:D.eq.dates.map(()=>D.acc),borderColor:'#8a94a0',borderDash:[4,4],borderWidth:1}]);
new Chart(document.getElementById('cYr'),{type:'bar',data:{labels:D.yr.map(r=>String(r[0])),datasets:[{label:'Pyramid',data:D.yr.map(r=>r[1]),backgroundColor:'#f47230'},{label:'Puts (2 units)',data:D.yr.map(r=>r[2]),backgroundColor:'#00b894'},{label:'Carry',data:D.yr.map(r=>r[3]),backgroundColor:'#8a94a0'}]},
options:{animation:false,maintainAspectRatio:false,interaction:{mode:'index',intersect:false},plugins:{legend:{display:false},tooltip:{callbacks:{label:c=>c.dataset.label+': '+fu0(c.parsed.y),footer:it=>'Book: '+fu0(D.yr[it[0].dataIndex][4])}}},scales:{x:{stacked:true,grid:{display:false},ticks:{maxRotation:0,autoSkip:true}},y:{stacked:true,grid:GRID,ticks:{callback:v=>fu(v)}}}}});
lineChart('cRoll',D.roll.map(r=>r[0]),[{label:'5-year Calmar',data:D.roll.map(r=>r[1]),borderColor:'#257de0'}],{fmt:v=>v.toFixed(2),tick:v=>v.toFixed(1)});
const sel=document.getElementById('ySel'),tb=document.getElementById('tBody'),ys=document.getElementById('ySum');
function show(y){const rows=D.led.filter(t=>String(t[0])===String(y));let a=0,b=0,na=0,nb=0;rows.forEach(t=>{if(t[1]==='Pyramid'){a+=t[10];na++;}else{b+=t[10];nb++;}});
tb.innerHTML=rows.map(ledgerRow).join('');ys.innerHTML=na+' pyramid trades '+money(a)+' · '+nb+' put quarters '+money(b);}
sel.addEventListener('change',()=>show(sel.value));show(sel.value);
</script>""")
    out.append('<script src="/strategy-desk.js" defer></script></div></body></html>')
    return "".join(out)


# ----------------------------------------------------------------------------- status
def pyramid_text(P, cfg):
    st = P["code"]
    if st == "seek":
        return (f"No units. QQQ is {pct(P['off_high_pct'])} from its swing high of {qp(P['swing_high_q'])}. "
                f"A trade at or below {qp(P['arm_level_q'])} ({pct(P['to_arm_pct'])}, 5% under the high) arms the next wave.")
    if st == "armed":
        return (f"No units. QQQ fell {P['pullback_pct']:.1f}% from {qp(P['swing_high_q'])} to {qp(P['wave_low_q'])}. "
                f"Entry: buy {P['shares_per_unit']} shares on a buy-stop at <b>{qp(P['entry_level_q'])}</b> ({pct(P['to_entry_pct'])} from the last close), "
                f"then {P['shares_per_unit']} more at every +1% ({qp(P['second_add_q'])} next). If QQQ breaks {qp(P['wave_low_q'])} first, the low moves "
                f"down and the entry level drops with it ({cfg['retrace']*100:.0f}% of the new range).")
    return (f"Campaign since {P['campaign_start']}: {P['n_units']} units ({P['shares_held']:,} shares) from a starting level of "
            f"{qp(P['start_level_q'])}. Next add at {qp(P['next_add_q'])} ({pct(P['to_next_add_pct'])}); nearest stop "
            f"{qp(P.get('nearest_stop_q'))} ({pct(P.get('to_nearest_stop_pct'))}); take profit at {qp(P['target_q'])} "
            f"({pct(P['to_target_pct'])}); the campaign is cancelled below {qp(P['wave_low_q'])}.")


def calls_state(P, C):
    """'on': gate open and units held; 'gate': gate open but nothing to write against; 'off'."""
    if not C["sell"]:
        return "off"
    return "on" if P["code"] == "active" else "gate"


def signal_text(B):
    P, Q, C, N = B["live"]["pyramid"], B["live"]["puts"], B["live"]["calls"], B["live"]["position"]
    if P["code"] == "seek":
        a = f"Pyramid flat · arms at {qp(P['arm_level_q'])} ({pct(P['to_arm_pct'])})"
    elif P["code"] == "armed":
        a = f"Pyramid armed · buy {P['shares_per_unit']} QQQ at {qp(P['entry_level_q'])} ({pct(P['to_entry_pct'])})"
    else:
        a = f"Pyramid long {P['shares_held']:,} QQQ · next add {qp(P['next_add_q'])} · stop {qp(P.get('nearest_stop_q'))}"
    if Q["open"]:
        b = f"{pd.Timestamp(Q['expiry']).strftime('%b')} {Q['strike']:.0f} puts " + (
            "ITM, hedged" if Q["hedged"] else ("ITM" if Q["moneyness_pct"] < 0 else "OTM"))
    else:
        b = "no put open"
    n = N["net_shares"]
    c = "net flat" if n == 0 else f"net {'long' if n > 0 else 'short'} {abs(n):,} QQQ"
    nr = Q["next_roll"]
    d = f"roll {pd.Timestamp(nr['date']).strftime('%b %-d')} at ×{nr['size_x']:.1f}"
    e = {"on": "weekly calls ON", "gate": "call gate open, no units", "off": "weekly calls off"}[calls_state(P, C)]
    return " · ".join([a, b, c, d, e])


def build_status(B):
    L = B["live"]
    P, Q, C, perf, N = L["pyramid"], L["puts"], L["calls"], L["perf"], L["position"]
    asof = B["asof"]
    cfg = B["config"]
    yr = pd.Timestamp(asof).year
    nr = Q["next_roll"]
    out = [head(f"{NAME} status", f"{NAME}: positions, the levels it is waiting for, YTD and QTD."), nav(BASE + "status/")]
    out.append(f"<h1>{NAME} — what is on now</h1>")
    out.append(f'<p class="lede">Marked at the {day(asof)} close. Prices are QQQ ({qp(L["qqq"])} at that close); orders are for '
               f'the regular session. Next: put expiry and roll {day(nr["date"])}; year-end close {day(L["year_end"])}.</p>')
    pill = {"seek": '<span class="pill off">FLAT</span>', "armed": '<span class="pill watch">ARMED</span>',
            "active": '<span class="pill on">LONG</span>'}[P["code"]]
    put_pill = ('<span class="pill alert">ITM · HEDGED</span>' if Q["hedged"] else
                '<span class="pill watch">ITM</span>' if Q["moneyness_pct"] < 0 else '<span class="pill on">OTM</span>')
    n = N["net_shares"]
    net_pill = (f'<span class="pill alert">SHORT {abs(n):,}</span>' if n < 0 else
                f'<span class="pill on">LONG {n:,}</span>' if n > 0 else '<span class="pill off">FLAT</span>')
    cs = calls_state(P, C)
    calls_pill = {"on": '<span class="pill on">ON</span>', "gate": '<span class="pill watch">GATE OPEN</span>',
                  "off": '<span class="pill off">OFF</span>'}[cs]
    pv = perf["book"]
    out.append('<div class="grid">' + "".join([
        tile("Pyramid", pill, esc(P["text"])),
        tile("Put sleeve", put_pill, f"{Q['contracts']} × {pd.Timestamp(Q['expiry']).strftime('%b %-d')} {Q['strike']:.0f} puts, ×{Q['size_x']:.2f}"),
        tile("Net QQQ position", net_pill, f"shares: pyramid {shares(N['pyramid_shares'])}, put hedge {shares(N['hedge_shares'])}"),
        tile("Weekly calls", calls_pill, f"model IV {C['model_ratio']:.2f} × VXN vs {C['gate']:.2f} gate"
             + ("; no units to write against" if cs == "gate" else "")),
        tile(f"{yr} to date", span(pv["ytd"]["pct"], pct(pv["ytd"]["pct"], 2)), f"{usd(pv['ytd']['usd'], True)} on {kusd(B['account'])}"),
        tile("Quarter to date", span(pv["qtd"]["pct"], pct(pv["qtd"]["pct"], 2)),
             f'{usd(pv["qtd"]["usd"], True)} · month to date {pct(pv["mtd"]["pct"], 2)}'),
    ]) + "</div>")

    # ---- holdings
    out.append("<h2>What the book holds</h2>")
    out.append(f'<div class="panel"><p><b>Pyramid:</b> {pyramid_text(P, cfg)}</p>')
    if P["code"] == "active" and P.get("units"):
        rows = [[u["level"], str(pd.Timestamp(u["entry_time"]).tz_convert("America/New_York").strftime("%Y-%m-%d %H:%M")),
                 qp(u["entry"] * L["qqq_ratio"]), qp(u["entry"] * L["qqq_ratio"] * (1 - cfg["stop"])), u["shares"],
                 span(u["open_pnl"], usd(u["open_pnl"]))] for u in P["units"]]
        out.append(table(["Level", "Bought (ET)", "Entry", "Stop", "Shares", "Open P&amp;L"], rows))
    out.append(f'<p><b>Puts:</b> short {Q["contracts"]} QQQ puts, strike {qp(Q["strike"])}, expiring {day(Q["expiry"])} '
               f'({Q["days_left"]} days; {usd(Q["notional"])} of notional, ×{Q["size_x"]:.2f} of the base size), sold {day(Q["entry"])} '
               f'for {usd(Q["premium"])}. '
               f'QQQ is {pct(Q["moneyness_pct"])} from the strike; {put_line(Q)}. Quarter P&amp;L so far '
               f'{span(Q["pnl_to_date"], usd(Q["pnl_to_date"]))}.</p>')
    carry_txt = (f"carry now about {usd(N['carry_per_year'])} a year "
                 + ("(T-bill rate on the short: short proceeds earn nothing)" if n < 0 else
                    "(QQQ expense ratio" + (" and margin interest" if N["borrowed"] > 0 else "") + ")" if n > 0 else "(none)"))
    out.append(f'<p><b>Net position:</b> {position_line(N)}; {carry_txt}. Margin about {usd(N["margin"])} '
               f'(portfolio margin, {cfg["pm_move"]*100:.0f}% of the net shares + {cfg["put_margin"]*100:.0f}% of the put notional).</p>')
    ctxt = {"on": f'on: sell one 20-delta weekly QQQ call per 100 shares the pyramid holds, while the call trades at '
                  f'{C["gate"]:.2f} × VXN or more.',
            "gate": 'the gate is open, but the pyramid holds no units, so there is nothing to sell against. If a campaign starts while '
                    'it is open, sell one 20-delta weekly QQQ call per 100 shares held.',
            "off": f'off: they are sold only while the 20-delta weekly QQQ call trades at {C["gate"]:.2f} × VXN or more.'}[cs]
    out.append(f'<p><b>Weekly calls:</b> {ctxt} VXN {C["vxn"]:.1f}, VIX9D/VIX {C["vix9d_vix"]:.2f}; the model puts the 20-delta weekly '
               f'call at about {C["model_ratio"]:.2f} × VXN (gate {C["gate"]:.2f}). Check the real chain before selling.</p></div>')

    # ---- indicators
    out.append("<h2>Indicators we are waiting on</h2><div class=\"panel\">")
    px = P["price_q"]
    if P["code"] == "armed":
        out.append(f'<p><b>Pyramid entry</b> — QQQ {qp(px)}; the buy-stop is at {qp(P["entry_level_q"])}, '
                   f'{pct(P["to_entry_pct"])} away. Range of the wave: low {qp(P["wave_low_q"])} to high {qp(P["swing_high_q"])}.</p>')
        out.append(gauge(P["wave_low_q"], P["swing_high_q"], px, P["entry_level_q"],
                         f"low {qp(P['wave_low_q'])}", f"high {qp(P['swing_high_q'])}"))
    elif P["code"] == "seek":
        out.append(f'<p><b>Pullback to arm a wave</b> — QQQ {qp(px)}, {pct(P["off_high_pct"])} from the swing high {qp(P["swing_high_q"])}; '
                   f'a wave arms at {qp(P["arm_level_q"])}.</p>')
        out.append(gauge(P["arm_level_q"] * 0.98, P["swing_high_q"], px, P["arm_level_q"],
                         f"arm {qp(P['arm_level_q'])}", f"high {qp(P['swing_high_q'])}"))
    else:
        out.append(f'<p><b>Next add</b> at {qp(P["next_add_q"])} ({pct(P["to_next_add_pct"])}); <b>nearest stop</b> '
                   f'{qp(P.get("nearest_stop_q"))} ({pct(P.get("to_nearest_stop_pct"))}); <b>take profit</b> {qp(P["target_q"])} '
                   f'({pct(P["to_target_pct"])}).</p>')
        out.append(gauge(P["start_level_q"], P["target_q"], px, P["next_add_q"] or px,
                         f"start {qp(P['start_level_q'])}", f"target {qp(P['target_q'])}"))
    out.append(f'<p><b>Put hedge</b> — strike {qp(Q["strike"])}, hedge trigger 5% under it (in futures terms; about {qp(Q["hedge_trigger"])} '
               f'in QQQ today). QQQ {qp(Q["qqq"])}: ' + ("below the trigger, so the puts are delta-hedged until expiry." if Q["hedged"] else
                                                       f'{pct(Q["to_trigger_pct"])} above the trigger.') + "</p>")
    lo = min(Q["qqq"], Q["hedge_trigger"]) * 0.97
    out.append(gauge(lo, Q["strike"] * 1.03, Q["qqq"], Q["hedge_trigger"], f"{qp(lo)}", f"strike {qp(Q['strike'])} +3%"))
    out.append(f'<p><b>Next put sale</b> — {day(nr["date"])}: 3-month QQQ puts to {day(nr["expiry"])}, struck near the forward '
               f'(about {qp(nr["strike"])}). The sleeve is {usd(nr["deficit"])} below its high, so the recovery rule sizes it at about '
               f'×{nr["size_x"]:.2f}: {usd(nr["notional"])} of notional, <b>{nr["contracts"]} contracts</b>, about {usd(nr["premium"])} of '
               f'premium at today\'s {nr["atm_iv"]*100:.1f}% implied vol ({nr["premium_pct"]:.1f}% of the strike). The size is set at the '
               f'roll from the {pd.Timestamp(Q["expiry"]).strftime("%B")} puts\' final result.</p>')
    out.append(f'<p><b>Weekly-call gate</b> — sell 20-delta weekly calls against pyramid units only at {C["gate"]:.2f} × VXN or more; '
               f'model estimate now {C["model_ratio"]:.2f}' + (" (open, but no units held)" if cs == "gate" else "") + '.</p>')
    out.append(gauge(0.6, 1.0, C["model_ratio"], C["gate"], "0.60 × VXN", "1.00 × VXN"))
    out.append("</div>")

    # ---- performance table
    labels = [("d1", "Last session"), ("mtd", "Month to date"), ("qtd", "Quarter to date"), ("ytd", f"{yr} to date"),
              ("y1", "12 months"), ("y3", "3 years"), ("inception", "Since Jan 2008")]
    rows = []
    for k, lab in labels:
        b, py, pu, ca = perf["book"][k], perf["pyramid"][k], perf["puts"][k], perf["carry"][k]
        rows.append([lab, f'<b>{span(b["pct"], pct(b["pct"], 2))}</b>', span(b["usd"], usd(b["usd"])),
                     span(py["usd"], usd(py["usd"])), span(pu["usd"], usd(pu["usd"])), span(ca["usd"], usd(ca["usd"]))])
    out.append("<h2>Performance</h2>")
    out.append(table(["Period", f"Book, % of {kusd(B['account'])}", "Book", "Pyramid", "Puts (2 units)", "Carry"], rows))
    out.append('<p class="note">Model book: the backtest rules run on market data to the last close, tastytrade costs and QQQ carry '
               'included, positions marked at the close. Not an account statement.</p>')

    # ---- this year's trades
    out.append(f"<h2>Trades in {yr}</h2>")
    camps = B["live"]["campaigns_this_year"]
    crow = [[c["start"], c["end"], num(c["start_price"]), c["entries"], c["stopouts"], c["max_units"],
             outcome(c["outcome"]), span(c["pnl_usd"], usd(c["pnl_usd"]))] for c in camps]
    if P["code"] == "active":
        crow.append([P["campaign_start"], "open", num(P["start_level_q"]), P["entries"], P["stopouts"], P["max_units"],
                     "running", span(P["campaign_pnl"], usd(P["campaign_pnl"]))])
    out.append('<div class="panel"><h3>Pyramid campaigns</h3>' + (table(
        ["Started", "Ended", "Entry level", "Units bought", "Stop-outs", "Max units", "Outcome", "P&amp;L"], crow, left=(6,))
        if crow else '<p class="note">None yet this year.</p>'))
    tr = B["live"]["trades_this_year"]
    pq = [r for r in B["put_quarters"] if r["entry"][:4] == str(yr) or r["expiry"][:4] == str(yr)]
    rows = ledger(tr, pq)[::-1]
    npy, nput = sum(1 for r in rows if r[1] == "Pyramid"), sum(1 for r in rows if r[1] == "Puts")
    out.append(f'<h3>All trades, both sleeves ({npy} pyramid, {nput} put quarters)</h3>' + table(
        LEDGER_COLS, ledger_html(rows, yr), "tmax", left=LEDGER_LEFT) +
        '<p class="note">Newest first. Pyramid prices are QQQ-equivalent (the backtest series times that day\'s QQQ ratio); a put row '
        'is one quarter, with its hedge in the P&amp;L.</p></div>')

    # ---- what's next
    nxt = []
    if P["code"] == "armed":
        hedge_note = ""
        if n < 0:
            left = n + P["shares_per_unit"]
            hedge_note = (f" With the hedge short {abs(n):,} shares, that buy first covers part of the short: the account goes to "
                          f"{'short ' + format(abs(left), ',') if left < 0 else 'long ' + format(left, ',')} shares.")
        nxt.append(f"Keep a buy-stop (regular hours) for {P['shares_per_unit']} QQQ at {qp(P['entry_level_q'])}; when it fills, place its "
                   f"1% stop and the next buy-stop at {qp(P['second_add_q'])}.{hedge_note}")
    elif P["code"] == "seek":
        nxt.append(f"Nothing to place until QQQ falls to {qp(P['arm_level_q'])}; then the entry level is the low + 70% of the fall.")
    else:
        nxt.append(f"Keep the stops on every unit and a buy-stop at {qp(P['next_add_q'])}; sell everything at {qp(P['target_q'])}.")
    if Q["hedged"]:
        nxt.append(f"Every close until {day(Q['expiry'])}: adjust the hedge to the puts' delta (now short {shares(-Q['hedge_shares'])} "
                   f"shares for {Q['contracts']} puts at delta {fx(Q['put_delta'])}).")
    nxt.append(f"{day(nr['date'])}: the {pd.Timestamp(Q['expiry']).strftime('%B')} puts expire" +
               (f"; in the money they are assigned ({Q['contracts'] * 100:,} shares bought at {qp(Q['strike'])}), which closes the hedge's "
                f"short" if Q["moneyness_pct"] < 0 else "") +
               f". Then sell {nr['contracts']} {pd.Timestamp(nr['expiry']).strftime('%B %Y')} puts near {qp(nr['strike'])} "
               f"(×{nr['size_x']:.1f}).")
    nxt.append(f"{day(L['year_end'])}: any open pyramid units are sold at the close. The year starts fresh: the swing high resets to the first "
               f"price of {yr + 1}, and an armed wave that was not entered is dropped. The puts and their hedge carry on.")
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
    trades = pd.read_csv(os.path.join(a.book, "trades.csv")).to_dict("records")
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
