"""Publish the QQQ Recovery Book (page id nq-recovery-pyramid, first published as "NQ Recovery Pyramid" on MNQ)
on the ZembiHF site (S3 s3bucketmz/veerock-site/static behind CloudFront), in the TradFI slot that held the
"Tactical Plays" placeholder.

  python3 -I src/site_book.py ... && python3 -I src/site_pages.py --book results/site    # rebuild
  python3 -I src/deploy_site.py --book results/site --dry-run   # patched files to --dry-dir, nothing uploaded
  python3 -I src/deploy_site.py --book results/site             # back up, upload, invalidate, verify

Idempotent (a second run updates the numbers, nothing is duplicated):
  1. Strategies/NQRecoveryPyramid/index.html (full report), .../status/index.html (what is on now) and the
     trades / campaigns / put_quarters CSV files
  2. strategies/index.html: the "Tactical Plays" placeholder tab button and its "Coming Soon" card become
     ours, and _CONTENT["nq-recovery-pyramid"] (an iframe of the full report) goes in before the deep-link
     handler
  3. index.html (Strategy Desk): our card after Long/Short IV Skew, in the server HTML and in the React
     payload; index.txt (the React payload used for client-side navigation) gets the card too. The
     "N systematic strategies" line follows the number of cards. The card's title and its
     "full report" link go to the status page.
  4. data/strategy_desk.json: the "nq-recovery-pyramid" entry
Every overwritten object is first copied to veerock-site/backups/<UTC>-veerock-site-static-<path>.
Credentials: AWS_Key / AWS_Pass.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import boto3

BUCKET, ROOT, DIST, HOST = "s3bucketmz", "veerock-site/static/", "E15IJW4438D21G", "https://zembihf.xyz"
ID, NAME, BASE, DIR = "nq-recovery-pyramid", "QQQ Recovery Book", "/Strategies/NQRecoveryPyramid/", "Strategies/NQRecoveryPyramid"
AFTER_HOME, AFTER_TXT = "longshort-ivskew", "defensivebook"     # our card goes after this one
CARD_CLASS = "rounded-2xl border border-vr-border bg-vr-card p-7 flex flex-col"
BTN_CLASS = ("px-3.5 py-1.5 rounded-full text-[13px] font-medium border transition-colors strat-btn whitespace-nowrap "
             "border-transparent text-vr-muted hover:border-vr-border hover:text-vr-text")
DEEP_LINK = "\n(function(){var p=new URLSearchParams(window.location.search);"
WORDS = {2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}
M = "−"


def session():
    return boto3.session.Session(aws_access_key_id=os.environ["AWS_Key"], aws_secret_access_key=os.environ["AWS_Pass"],
                                 region_name="eu-north-1")


def pct(x, d=1):
    return ("+" if x >= 0 else M) + f"{abs(x):.{d}f}%"


# ----------------------------------------------------------------------------- markup helpers
def match_div(html, start):
    depth = 0
    for m in re.finditer(r"<div\b|</div>", html[start:]):
        depth += 1 if m.group(0) == "<div" else -1
        if depth == 0:
            return start + m.end()
    raise ValueError("unbalanced div")


def json_end(s, start, escaped):
    """End (exclusive) of the JSON array opening at s[start]. `escaped`: s is the JSON inside a JS string."""
    depth, in_str, esc_next, i, n = 0, False, False, start, len(s)
    while i < n:
        if escaped and s[i] == "\\":
            nxt = s[i + 1]
            if nxt == "u":
                ch, i = chr(int(s[i + 2:i + 6], 16)), i + 6
            else:
                ch, i = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f"}.get(nxt, nxt), i + 2
        else:
            ch, i = s[i], i + 1
        if in_str:
            if esc_next:
                esc_next = False
            elif ch == "\\":
                esc_next = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
    raise ValueError("unbalanced bracket")


def el(tag, props=None, children=None):
    return (tag, props or {}, children)


def to_html(n):
    if isinstance(n, str):
        return n.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    tag, props, ch = n
    attrs = ""
    for k, v in props.items():
        a = "class" if k == "className" else k
        attrs += f' {a}="{str(v).replace("&", "&amp;").replace(chr(34), "&quot;")}"'
    inner = "" if ch is None else (to_html(ch) if isinstance(ch, str) else "".join(to_html(c) for c in ch))
    return f"<{tag}{attrs}>{inner}</{tag}>"


def to_rsc(n):
    if isinstance(n, str):
        return n
    tag, props, ch = n
    p = dict(props)
    if ch is not None:
        p["children"] = to_rsc(ch) if isinstance(ch, str) else [to_rsc(c) for c in ch]
    return ["$", tag, None, p]


def card_tree(c):
    asof = datetime.strptime(c["asof"], "%Y-%m-%d").strftime("%b %-d, %Y")
    col = "text-vr-green" if c["ytd"] >= 0 else "text-vr-red"
    note = f"MTD {pct(c['mtd'])} · QTD {pct(c['qtd'])} · marked {c['asof']} · next roll {c['next']} · "
    return el("div", {"className": CARD_CLASS}, [
        el("div", {"className": "flex items-start justify-between gap-3 mb-1"}, [
            el("a", {"href": BASE + "status/", "className": "font-serif text-2xl font-bold text-vr-text hover:text-vr-gold transition-colors min-w-0"}, NAME),
            el("span", {"className": "text-vr-faint text-[10px] font-semibold tracking-widest uppercase shrink-0 mt-1"}, "TradFI")]),
        el("div", {"className": "text-vr-faint text-xs uppercase tracking-wide mb-6"}, c["sub"]),
        el("div", {"className": "mb-6"}, [
            el("div", {"className": "text-vr-muted text-[10px] font-semibold tracking-widest uppercase mb-2.5"}, "Current signals"),
            el("div", {"className": "flex items-center gap-2.5"}, [
                el("span", {"className": "w-1.5 h-1.5 rounded-full bg-vr-gold shrink-0", "id": f"sd-sigdot-{ID}"}),
                el("span", {"className": "text-vr-muted text-sm", "id": f"sd-sigtext-{ID}"}, f"{c['signal']} · as of {asof}")])]),
        el("div", {"className": "border-t border-vr-border pt-3 mt-auto"}, [
            el("div", {"className": "text-vr-muted text-[10px] font-semibold tracking-widest uppercase mb-2.5"}, "Model book · year to date"),
            el("div", {"className": "flex items-center justify-between mb-1"}, [
                el("span", {"className": f"font-serif text-2xl font-bold {col}", "id": f"sd-pfval-{ID}", "data-sd": "1"}, pct(c["ytd"])),
                el("span", {"className": "text-sm font-semibold text-vr-faint", "id": f"sd-pfdelta-{ID}"}, c["year"])]),
            el("div", {"className": "text-vr-faint text-xs", "id": f"sd-pfnote-{ID}"},
               [note, el("a", {"href": BASE + "status/", "className": "hover:text-vr-gold"}, "full report →")])])])


# ----------------------------------------------------------------------------- index.html / index.txt
def html_card_bounds(doc, sid):
    k = doc.find(f'id="sd-sigdot-{sid}"')
    if k < 0:
        return None
    a = doc.rfind(f'<div class="{CARD_CLASS}"', 0, k)
    return a, match_div(doc, a)


def rsc_card_bounds(text, sid, escaped):
    q = '\\"' if escaped else '"'
    k = text.find(f"sd-sigdot-{sid}{q}")
    if k < 0:
        return None
    head = f"[{q}${q},{q}div{q},null,{{{q}className{q}:{q}{CARD_CLASS}{q}"
    a = text.rfind(head, 0, k)
    assert a > 0, "RSC card start not found"
    return a, json_end(text, a, escaped)


def rsc_patch(text, card, after, escaped):
    """Drop our card from an RSC text (escaped: inside a JS string) and insert it after card `after`."""
    b = rsc_card_bounds(text, ID, escaped)
    if b:
        a, e = b
        assert text[a - 1] == ",", "our RSC card is not preceded by a comma"
        text = text[:a - 1] + text[e:]
    b = rsc_card_bounds(text, after, escaped)
    assert b, f"RSC card {after} not found"
    new = json.dumps(to_rsc(card), ensure_ascii=False, separators=(",", ":"))
    if escaped:
        new = json.dumps(new, ensure_ascii=False)[1:-1]
    return text[:b[1]] + "," + new + text[b[1]:]


def set_count(text, n):
    return re.sub(r"\b(Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten) systematic strategies", WORDS[n] + " systematic strategies", text)


def patch_home(doc, card):
    b = html_card_bounds(doc, ID)
    if b:
        doc = doc[:b[0]] + doc[b[1]:]
    b = html_card_bounds(doc, AFTER_HOME)
    assert b, f"{AFTER_HOME} card not found on the front page"
    doc = doc[:b[1]] + to_html(card) + doc[b[1]:]
    done = False
    for m in list(re.finditer(r'self\.__next_f\.push\(\[1,"', doc)):
        a = m.end()
        e = doc.find('"])</script>', a)
        if f'sd-sigdot-{AFTER_HOME}\\"' in doc[a:e]:
            doc = doc[:a] + rsc_patch(doc[a:e], card, AFTER_HOME, True) + doc[e:]
            done = True
            break
    assert done, "React payload with the desk cards not found in index.html"
    n = doc.count('id="sd-pfval-')
    assert doc.count(f'sd-pfval-{ID}') == 2 and doc.count('sd-pfval-') == 2 * n, "card count mismatch in index.html"
    return set_count(doc, n)


def patch_txt(txt, card):
    lines = txt.split("\n")
    for i, line in enumerate(lines):
        if f'sd-sigdot-{AFTER_TXT}"' in line or f'sd-sigdot-{ID}"' in line:
            head, sep, body = line.partition(":")
            body = rsc_patch(body, card, AFTER_TXT, False)
            json.loads(body)                                   # still valid JSON
            lines[i] = head + sep + body
            break
    else:
        raise AssertionError("desk cards not found in index.txt")
    out = "\n".join(lines)
    return set_count(out, out.count("sd-pfval-"))


# ----------------------------------------------------------------------------- strategies/index.html
def patch_strategies(html, c):
    btn = (f'<button class="{BTN_CLASS}" data-strategy="{ID}" onclick="loadStrategy(\'{ID}\',this)">{NAME}</button>')
    html, n = re.subn(r'<button class="[^"]*" data-strategy="%s"[^>]*>[^<]*</button>' % ID, btn, html)
    if not n:
        html, n = re.subn(r'<button class="[^"]*">Tactical Plays</button>', btn, html)
    assert n == 1, "tab slot not found (neither ours nor the Tactical Plays placeholder)"
    cell = lambda v, k, cls="gold": f'<div><div class="font-serif text-xl font-bold text-vr-{cls}">{v}</div><div class="text-vr-faint text-xs">{k}</div></div>'  # noqa: E731
    card = (f'<div class="card-hover cursor-pointer rounded-2xl border border-vr-gold bg-gradient-to-b from-vr-gold/8 to-vr-card p-7 flex flex-col" '
            f'onclick="loadStrategy(\'{ID}\',document.querySelector(\'[data-strategy={ID}]\'))"> '
            f'<div class="font-serif text-2xl font-bold text-vr-text mb-1">{NAME}</div> '
            f'<div class="text-vr-faint text-xs uppercase tracking-wide mb-4">{c["sub"]}</div> '
            f'<div class="grid grid-cols-2 gap-3 mb-5 flex-1"> '
            + cell(pct(c["return_pct"]), "Return a year (backtest, not compounded)") + " "
            + cell(f'{c["calmar"]:.2f}', "Calmar") + " "
            + cell(f'&#8722;{c["max_dd_pct"]:.0f}%', "Max Drawdown (of account)", "text") + " "
            + cell(f'{c["sharpe"]:.2f}', "Sharpe", "text")
            + ' </div> <span class="text-vr-gold text-xs font-semibold">View Strategy &#8594;</span> </div>')
    k = html.find(f"loadStrategy('{ID}',document.querySelector")
    if k > 0:
        a = html.rfind('<div class="card-hover', 0, k)
    else:
        k = html.find(">Tactical Plays</div>")
        assert k > 0, "Tactical Plays card not found"
        a = html.rfind('<div class="rounded-2xl border border-vr-border bg-vr-card p-7 flex flex-col opacity-50">', 0, k)
        assert a > 0, "Tactical Plays card start not found"
    html = html[:a] + card + html[match_div(html, a):]
    html = re.sub(r"\n// NQRecoveryPyramid-begin.*?// NQRecoveryPyramid-end", "", html, flags=re.S)
    desc = (f"Buys QQQ shares only after the Nasdaq-100 has fallen at least 5% and won back 70% of the fall, adds a unit at every "
            f"further +1% with a 1% stop on each, and sells everything at +20%; next to it, quarterly 3-month at-the-money QQQ puts, "
            f"delta-hedged with QQQ shares once QQQ is 5% under the strike. Both sleeves are one net QQQ position in one tastytrade "
            f"account. Backtest {c['start'][:4]}&ndash;{c['end'][:4]} at tastytrade costs and QQQ carry, per ${c['account'] / 1e3:.0f}k account: "
            f"${c['profit_per_year']:,.0f} a year ({c['return_pct']:.1f}%), Calmar {c['calmar']:.2f}, max drawdown &#8722;{c['max_dd_pct']:.0f}%. "
            f'<a href="{BASE}status/" class="text-vr-gold">What is on now &#8594;</a>')
    block = (f'\n// NQRecoveryPyramid-begin: {NAME} (TradFI, in the former placeholder slot). Pages: {BASE} (+status/). '
             f'Rendered by NQPyramidingUP src/site_pages.py + src/deploy_site.py.\n'
             f'_CONTENT["{ID}"] = \'<div class="mb-10"><div class="flex items-center gap-2 mb-4"><span class="w-6 h-px bg-vr-gold"></span>'
             '<span class="text-vr-gold text-xs font-semibold tracking-widest uppercase">TradFI Strategy</span></div>'
             f'<h1 class="font-serif text-4xl md:text-5xl font-bold text-vr-text mb-4">{NAME}</h1>'
             f'<p class="text-vr-muted text-lg max-w-2xl leading-relaxed">{desc}</p></div>'
             f'<iframe src="{BASE}index.html" title="{NAME} strategy page" style="width:100%;height:1400px;border:1px solid #e5e5ee;border-radius:12px;background:#ffffff" '
             'onload="try{var d=this.contentWindow.document;this.style.height=(d.documentElement.scrollHeight+32)+&#39;px&#39;}catch(e){}"></iframe>\';\n'
             '// NQRecoveryPyramid-end')
    assert "'" not in block.split("= '", 1)[1].rsplit("';", 1)[0], "single quote inside the JS string"
    i = html.find(DEEP_LINK)
    assert i > 0, "deep-link handler not found"
    html = html[:i] + block + html[i:]
    assert html.count(f'data-strategy="{ID}"') == 1 and html.count(f'_CONTENT["{ID}"]') == 1
    assert "Tactical Plays" not in html
    return html


# ----------------------------------------------------------------------------- verify
def fetch(path):
    try:
        r = urllib.request.urlopen(urllib.request.Request(HOST + path, headers={"Cache-Control": "no-cache", "User-Agent": "deploy-check"}), timeout=30)
        return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:  # noqa: BLE001
        return str(e)[:60], ""


def verify(c):
    checks = {"/": [f"sd-pfval-{ID}", NAME], "/index.txt": [f"sd-pfval-{ID}"],
              "/strategies/": [f'data-strategy="{ID}"', f'_CONTENT["{ID}"]', "!Tactical Plays"],
              BASE: ["Every trade", "How it works"],
              BASE + "status/": ["Indicators we are waiting on", datetime.strptime(c["asof"], "%Y-%m-%d").strftime("%b %-d, %Y")],
              BASE + "trades.csv": ["entry_time"], "/data/strategy_desk.json": [ID]}
    ok = True
    for path, marks in checks.items():
        code, body = fetch(path)
        bad = [m for m in marks if (m.startswith("!") and m[1:] in body) or (not m.startswith("!") and m not in body)]
        print(f"  {code} {path}" + (f"  FAILED: {bad}" if bad or code != 200 else "  ok"))
        ok &= code == 200 and not bad
    notfound = fetch("/404.html")[1]
    links = set()
    for path in (BASE, BASE + "status/"):
        for m in re.finditer(r'(?:href|src)="(/[^"#?]*)"', fetch(path)[1]):
            links.add(m.group(1))
    for u in sorted(links):
        code, body = fetch(u)
        if code != 200 or (notfound and body == notfound):
            print("  BROKEN LINK", code, u)
            ok = False
    print("links checked:", len(links), "| VERIFY", "OK" if ok else "FAILED")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="results/site")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dry-dir", default=None)
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--verify-only", action="store_true", help="only check the live site")
    a = ap.parse_args()
    c = json.load(open(os.path.join(a.book, "desk.json")))
    if a.verify_only:
        sys.exit(0 if verify(c) else 1)
    s3 = session().client("s3")
    get = lambda k: s3.get_object(Bucket=BUCKET, Key=ROOT + k)["Body"].read().decode("utf-8")  # noqa: E731
    card = card_tree(c)
    changes = {}
    for k in ("index.html", "status/index.html", "trades.csv", "campaigns.csv", "put_quarters.csv"):
        ctype = "text/html" if k.endswith(".html") else "text/csv"
        changes[f"{DIR}/{k}"] = (open(os.path.join(a.book, DIR, k)).read(), ctype)
    changes["strategies/index.html"] = (patch_strategies(get("strategies/index.html"), c), "text/html")
    changes["index.html"] = (patch_home(get("index.html"), card), "text/html")
    changes["index.txt"] = (patch_txt(get("index.txt"), card), "text/x-component")
    feed = json.loads(get("data/strategy_desk.json"))
    feed.setdefault("strategies", {})[ID] = {"status": "awaiting", "signal": {"text": c["signal"], "as_of": c["asof"] + "T21:00:00+00:00"}}
    feed["generated_at"] = datetime.now(timezone.utc).isoformat()
    changes["data/strategy_desk.json"] = (json.dumps(feed, indent=1, ensure_ascii=False), "application/json")
    if a.dry_run:
        out = a.dry_dir or os.path.join(a.book, "deploy_dry")
        for k, (body, _) in changes.items():
            p = os.path.join(out, k)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w").write(body)
        print("dry run: wrote", len(changes), "files to", out)
        return
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for k, (body, ctype) in changes.items():
        try:
            s3.copy_object(Bucket=BUCKET, CopySource={"Bucket": BUCKET, "Key": ROOT + k},
                           Key=f"veerock-site/backups/{ts}-veerock-site-static-{k.replace('/', '-')}")
            print("backed up", k)
        except s3.exceptions.ClientError:
            print("new file", k)
        full = ctype + ("; charset=utf-8" if ctype in ("text/html", "text/csv") else "")   # index.txt stays text/x-component
        s3.put_object(Bucket=BUCKET, Key=ROOT + k, Body=body.encode("utf-8"), ContentType=full,
                      CacheControl="public, max-age=60, must-revalidate")
        print("uploaded", k)
    cf = session().client("cloudfront")
    paths = ["/", "/index.html", "/index.txt", "/strategies/*", f"{BASE}*", "/data/strategy_desk.json"]
    inv = cf.create_invalidation(DistributionId=DIST, InvalidationBatch={
        "Paths": {"Quantity": len(paths), "Items": paths}, "CallerReference": f"nqrp-{ts}-{time.time()}"})
    iid = inv["Invalidation"]["Id"]
    print("invalidation", iid, "| backups prefix", f"veerock-site/backups/{ts}-")
    if a.no_verify:
        return
    for _ in range(60):
        time.sleep(10)
        if cf.get_invalidation(DistributionId=DIST, Id=iid)["Invalidation"]["Status"] == "Completed":
            break
    sys.exit(0 if verify(c) else 1)


if __name__ == "__main__":
    main()
