#!/usr/bin/env python3
"""Builds index.html and og.html from the data files only.

Editor numbers: medians of the measured runs (warmup == 0) in data/editor/*.csv, copied unchanged from
https://github.com/Wiserax/agent-unity-bridge/tree/main/bench/results. Device numbers: data/device.json.
Run: python3 build.py   (standard library only)
"""
import csv
import json
import math
import statistics
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPO = "https://github.com/Wiserax/agent-unity-bridge"
METHOD = f"{REPO}/blob/main/bench/METHOD.md"
RAW = f"{REPO}/tree/main/bench/results"
MCP_URL = "https://github.com/CoplayDev/unity-mcp"
B, M = "unity-bridge", "unity-mcp"
NAME = {B: "Agent-Unity Bridge", M: "unity-mcp"}
EQUAL = 1.15  # a pair within 15% counts as about equal (same rule as bench/RESULTS.md)

TASKS = [  # id, label (order and wording as in bench/RESULTS.md)
    ("state", "Read editor state"),
    ("hierarchy", "List scene hierarchy"),
    ("read_component", "Find object, read component"),
    ("set_field", "Set a serialized field"),
    ("add_component", "Add a component"),
    ("create", "Create an object"),
    ("snippet", "Run a C# snippet"),
    ("screenshot", "Camera screenshot (file)"),
    ("play_wait_stop", "Play, wait for condition, stop"),
    ("compile_errors", "Recompile, get errors"),
    ("console", "Read console after compile error"),
    ("tests", "Run EditMode tests"),
]


# ---------------------------------------------------------------- data

def measured(name):
    with open(DATA / "editor" / name, newline="") as f:
        return [r for r in csv.DictReader(f) if r.get("warmup", "0") == "0"]


def medians(rows):
    acc = {}
    for r in rows:
        if r["ok"] != "1":
            continue
        d = acc.setdefault((r["tool"], r["task"]), {"total_tokens": [], "seconds": [], "round_trips": []})
        for k in d:
            d[k].append(float(r[k]))
    return {k: {f: statistics.median(v) for f, v in d.items()} | {"n": len(d["seconds"])} for k, d in acc.items()}


def load_editor():
    task = medians(measured("tasks_runs.csv"))
    scen = medians(measured("scenario_runs.csv"))
    cold = {}
    for r in measured("coldstart.csv"):
        if r["ok"] == "1":
            cold.setdefault((r["tool"], r["phase"]), []).append(float(r["seconds"]))
    cold = {k: statistics.median(v) for k, v in cold.items()}
    ctx = {}
    for r in json.loads((DATA / "editor" / "context_live.json").read_text())["rows"]:
        ctx[(r["tool"], r["variant"])] = ctx.get((r["tool"], r["variant"]), 0) + r["tokens"]
    env = json.loads((DATA / "editor" / "env.json").read_text())
    return task, scen, cold, ctx, env


# ---------------------------------------------------------------- formatting

def fint(x):
    return f"{round(x):,}"


def fsec(x):
    if x < 0.1:
        return f"{x:.3f}"
    if x < 10:
        return f"{x:.2f}"
    return f"{x:.1f}"


def ratio(a, b):
    """how many times bigger the bigger of a, b is"""
    return max(a, b) / min(a, b)


def fx(r):
    return f"{r:.1f}x"


# ---------------------------------------------------------------- svg

BLUE, GREY = "#3d8bf2", "#7a7a7a"
COL = {B: BLUE, M: GREY, "bridge": BLUE, "other": GREY}


class Svg:
    def __init__(self, w, h, title, desc):
        self.w, self.h, self.parts = w, h, []
        self.title, self.desc = title, desc

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, cls="t", anchor="start", size=15, weight=None):
        wt = f' font-weight="{weight}"' if weight else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}" font-size="{size}" text-anchor="{anchor}"{wt}>{escape(str(s))}</text>')

    def rect(self, x, y, w, h, fill, tip, r=4):
        w = max(w, 2)
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{min(r, w / 2):.1f}" fill="{fill}"><title>{escape(tip)}</title></rect>')

    def line(self, x1, y1, x2, y2, cls="rule"):
        self.add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" class="{cls}"/>')

    def __str__(self):
        return (f'<svg viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.title)}. {escape(self.desc)}">'
                + "".join(self.parts) + "</svg>")


def vbars(title, better, bars, fmt, unit):
    """two-or-more vertical bars, value label on top. bars: [(label_lines, value, colour_key)]"""
    W, H, top, base = 230, 228, 34, 168
    s = Svg(W, H, title, "; ".join(f"{' '.join(l).strip()}: {fmt(v)} {unit}" for l, v, _ in bars))
    vmax = max(v for _, v, _ in bars)
    n = len(bars)
    slot = (W - 20) / n
    bw = min(76, slot * 0.66)
    for i, (lines, v, key) in enumerate(bars):
        cx = 10 + slot * (i + 0.5)
        h = (base - top) * v / vmax
        s.rect(cx - bw / 2, base - h, bw, h, COL[key], f"{' '.join(lines).strip()}: {fmt(v)} {unit}")
        s.text(cx, base - h - 8, f"{fmt(v)}", "t", "middle", 15)
        for j, ln in enumerate(lines):
            s.text(cx, base + 22 + j * 18, ln, "t", "middle", 14)
    s.line(4, base, W - 4, base, "axis")
    return (f'<figure class="panel"><figcaption><span class="ptitle">{escape(title)}</span>'
            f'<span class="better">{escape(better)}</span></figcaption>{s}</figure>')


def hbars(*a, **k):
    return (f'<div class="dsk">{_hbars(*a, W=480, **k)}</div>'
            f'<div class="mob">{_hbars(*a, W=330, **k)}</div>')


def _hbars(title, rows, fmt, unit, log=False, whisker=None, note=None, W=480):
    """horizontal bars, label line above each bar, value at the bar end.
    rows: [(label, value, colour_key, sub)]; whisker: list of second values (p95) drawn as a thin line"""
    narrow = W < 400
    fs = 13 if narrow else 15
    lh, bh, gap = 22, 16, 14
    row = lh + bh + gap
    H = 10 + row * len(rows)
    s = Svg(W, H, title, "; ".join(f"{r[0]}: {fmt(r[1])} {unit}" for r in rows))
    x0, xmax = 2, W - (105 if narrow else 120)
    vals = [r[1] for r in rows] + (whisker or [])
    vmax = max(vals)
    for i, (label, v, key, sub) in enumerate(rows):
        y = 8 + i * row
        sub_inline = None
        if sub and narrow and not whisker:
            if sub in ("PASS", "FAIL"):
                sub_inline = sub
            else:
                label, sub = f"{label} ({sub})", None
        s.text(x0, y + 15, label, "t", "start", fs)
        if sub and not sub_inline:
            s.text(W - 2, y + 15, sub, "m", "end", 14)
        w = (xmax - x0) * v / vmax if vmax else 0
        by = y + lh
        if v > 0:
            s.rect(x0, by, w, bh, COL[key], f"{label}: {fmt(v)} {unit}")
        end = x0 + w
        if whisker:
            p = whisker[i]
            wx = x0 + (xmax - x0) * p / vmax
            s.line(end, by + bh / 2, wx, by + bh / 2, "whisk")
            s.line(wx, by + 3, wx, by + bh - 3, "whisk")
            end = max(end, wx)
            s.text(end + 8, by + 13, f"{fmt(v)} ({fmt(p)})", "t", "start", 13 if narrow else 14)
        else:
            lab = f"{fmt(v)} {unit}".strip() if note is None else note[i]
            if sub_inline:
                lab += f", {sub_inline}"
            s.text(end + 8, by + 13, lab, "t", "start", 13 if narrow else 14)
    return str(s)


def ratio_chart(*a):
    return f'<div class="dsk">{_ratio(*a, W=480)}</div><div class="mob">{_ratio(*a, W=330)}</div>'


def _ratio(title, task, field, word_b, word_m, W=480):
    """per task: how many times better, log scale, bridge to the right, unity-mcp to the left"""
    lh, bh, gap = 22, 14, 12
    row = lh + bh + gap
    top = 34
    H = top + row * len(TASKS) + 34
    c, half, lmax = W / 2, W * 0.3, math.log10(8)
    fs = 14 if W < 400 else 15
    desc = []
    s = Svg(W, H, title, "")
    s.text(c - 8, 16, f"← unity-mcp {word_m}", "m", "end", 13)
    s.text(c + 8, 16, f"bridge {word_b} →", "m", "start", 13)
    for i, (tid, label) in enumerate(TASKS):
        b, m = task[(B, tid)][field], task[(M, tid)][field]
        r = ratio(b, m)
        y = top + i * row
        s.text(4, y + 15, label, "t", "start", fs)
        w = half * math.log10(r) / lmax
        by = y + lh
        eq = r < EQUAL
        if b < m:
            tip = f"{label}: bridge {fx(r)} {word_b}"
            s.rect(c, by, w, bh, BLUE if not eq else "#2d5f9e", tip, 3)
            s.text(c + w + 7, by + 12, fx(r) + (" ≈" if eq else ""), "t", "start", 14)
        else:
            tip = f"{label}: unity-mcp {fx(r)} {word_m}"
            s.rect(c - w, by, w, bh, GREY if not eq else "#5a5a5a", tip, 3)
            s.text(c - w - 7, by + 12, fx(r) + (" ≈" if eq else ""), "t", "end", 14)
        desc.append(tip)
    yb = top + row * len(TASKS)
    grid = []
    for i in range(len(TASKS)):
        by = top + i * row + lh - 3
        for k in (2, 4, 8):
            dx = half * math.log10(k) / lmax
            for x in (c - dx, c + dx):
                grid.append(f'<line x1="{x:.1f}" y1="{by:.1f}" x2="{x:.1f}" y2="{by + bh + 6:.1f}" class="grid"/>')
        grid.append(f'<line x1="{c:.1f}" y1="{by:.1f}" x2="{c:.1f}" y2="{by + bh + 6:.1f}" class="axis"/>')
    s.parts = grid + s.parts
    s.line(c - half, yb + 2, c + half, yb + 2, "grid")
    for k in (2, 4, 8):
        dx = half * math.log10(k) / lmax
        for x in (c - dx, c + dx):
            s.text(x, yb + 18, f"{k}x", "mono", "middle", 12)
    s.text(c, yb + 18, "1x", "mono", "middle", 12)
    s.desc = "; ".join(desc)
    return str(s)


# ---------------------------------------------------------------- html blocks

def cell(main, sub, win=None, key=None):
    cls = ""
    if win:
        cls = ' class="win-b"' if key == B or key == "bridge" else ' class="win-o"'
    return f"<td{cls}><span class=\"v\">{main}</span><span class=\"s\">{sub}</span></td>"


def row(label, sub, cells):
    return f'<tr><th scope="row"><span class="v">{escape(label)}</span><span class="s">{escape(sub)}</span></th>{"".join(cells)}</tr>'


def pair(bv, mv, bmain, bsub, mmain, msub, lower=True):
    """two cells, the winner of the row filled"""
    bw = (bv < mv) if lower else (bv > mv)
    mw = (mv < bv) if lower else (mv > bv)
    return [cell(bmain, bsub, bw, B), cell(mmain, msub, mw, M)]


def card(title, body, caption, cls=""):
    return (f'<section class="card {cls}"><h3>{escape(title)}</h3>{body}'
            f'<p class="caption">{caption}</p></section>')


def get(d, *path):
    for p in path:
        if not isinstance(d, dict) or d.get(p) is None:
            return None
        d = d[p]
    return d


# ---------------------------------------------------------------- page

def build():
    task, scen, cold, ctx, env = load_editor()
    dev = json.loads((DATA / "device.json").read_text())

    tb = sum(task[(B, t)]["total_tokens"] for t, _ in TASKS)
    tm = sum(task[(M, t)]["total_tokens"] for t, _ in TASKS)
    sb = sum(task[(B, t)]["seconds"] for t, _ in TASKS)
    sm = sum(task[(M, t)]["seconds"] for t, _ in TASKS)
    wins_tok_b = sum(task[(B, t)]["total_tokens"] < task[(M, t)]["total_tokens"] for t, _ in TASKS)
    wins_sec_b = sum(task[(B, t)]["seconds"] < task[(M, t)]["seconds"] for t, _ in TASKS)
    n_runs = min(v["n"] for v in task.values())
    S = {k: scen[(k, "scenario")] for k in (B, M)}
    c_b = cold[(B, "process start to first answer (status)")]
    c_m_init = cold[(M, "server spawn + initialize")]
    c_m_list = cold[(M, "+ tools/list")]
    c_m = cold[(M, "process start to first answer (editor/state)")]
    ctx_b = ctx[(B, "rules + --help")]
    ctx_b_man = next(v for (t, k), v in ctx.items() if t == B and k != "rules + --help")
    ctx_m_core = ctx[(M, "core group only (29 tools)")]
    ctx_m_def = ctx[(M, "default tool groups (48 tools)")]
    N = len(TASKS)

    def better(a, b, word):
        r = ratio(a, b)
        return "about equal" if r < EQUAL else f"{fx(r)} {word}"

    # ---- headline table, editor
    ed_rows = [
        row("Fixed context", "Tokens before the first action", pair(
            ctx_b, ctx_m_def, f"{fint(ctx_b)} tokens", "rules + --help",
            f"{fint(ctx_m_def)} tokens", f"default tools ({fint(ctx_m_core)} core only)")),
        row(f"{N} editor tasks", "Tokens, sum of medians", pair(
            tb, tm, f"{fint(tb)} tokens", f"fewer in {wins_tok_b} of {N} tasks",
            f"{fint(tm)} tokens", f"fewer in {N - wins_tok_b} of {N} tasks")),
        row(f"{N} editor tasks", "Seconds, sum of medians", pair(
            sb, sm, f"{fsec(sb)} s", f"faster in {wins_sec_b} of {N} tasks",
            f"{fsec(sm)} s", f"faster in {N - wins_sec_b} of {N} tasks")),
        row("Fix, play, check scenario", "Tokens", pair(
            S[B]["total_tokens"], S[M]["total_tokens"], f"{fint(S[B]['total_tokens'])} tokens",
            f"{int(S[B]['round_trips'])} round trips", f"{fint(S[M]['total_tokens'])} tokens",
            f"{int(S[M]['round_trips'])} round trips")),
        row("Fix, play, check scenario", "Seconds", pair(
            S[B]["seconds"], S[M]["seconds"], f"{fsec(S[B]['seconds'])} s",
            better(S[B]["seconds"], S[M]["seconds"], "faster"), f"{fsec(S[M]['seconds'])} s", "median of 10")),
        row("Cold start", "Process start to first answer", pair(
            c_b, c_m, f"{fsec(c_b)} s", "new process per call", f"{fsec(c_m)} s", "spawn server, connect, ask")),
    ]
    ed_table = (f'<div class="tablewrap"><table class="results"><thead><tr><th scope="col">Unity Editor</th>'
                f'<th scope="col">{NAME[B]}</th><th scope="col">{NAME[M]}</th></tr></thead><tbody>'
                + "".join(ed_rows) + "</tbody></table></div>")

    # ---- headline table, device
    base, full = dev["baseline"], dev.get("full_pass") or {}
    pend = '<span class="pending">being measured</span>'

    def dev_row(label, sub, key, fmt_main, fmt_sub, extra=None):
        bv, fv = base.get(key), full.get(key)
        if fv is None:
            return row(label, sub, [cell(pend, "full pass", None), cell(fmt_main(bv), fmt_sub(bv), None)])
        fs, bs = fmt_sub(fv), fmt_sub(bv)
        if extra and extra[0] == "nc":
            fs += f" ({fint(full['tokens_non_cached'])} non-cached)"
            bs += f" ({fint(base['tokens_non_cached'])} non-cached)"
        fm = fmt_main(fv)
        if extra and extra[0] == "*":
            fm += "*"
        return row(label, sub, [cell(fm, fs, fv < bv, "bridge"),
                                cell(fmt_main(bv), bs, bv < fv, "other")])

    lat = dev["latency"]["commands"]
    pp = dev["partial_pass"]
    pp_pass = sum(r["result"] == "PASS" for r in pp["rows"])
    dv_rows = [
        dev_row("Full test matrix pass", "Wall clock", "wall_s", lambda v: f"{v / 60:.1f} min", lambda v: f"{fint(v)} s", ("*", 1)),
        dev_row("Full test matrix pass", "Model calls", "model_calls", fint, lambda v: "calls"),
        dev_row("Full test matrix pass", "Tokens", "tokens", lambda v: f"{v / 1e6:.1f} M", lambda v: f"{fint(v)}", ("nc", 0)),
        dev_row("Full test matrix pass", "Screenshots read", "screenshots", fint, lambda v: "images"),
        row("Partial pass", "Rows done so far", [
            cell(f"{len(pp['rows'])} rows, {pp_pass} PASS", f"in about {pp['approx_wall_min']} min"),
            cell("&mdash;", "not split by row")]),
        row("Command round trip", f"Median, {dev['latency']['calls_per_command']} calls each", [
            cell(f"{min(c['median_ms'] for c in lat):.0f} to {max(c['median_ms'] for c in lat):.0f} ms",
                 f"{len(lat)} commands at 60 fps"),
            cell("&mdash;", "not measured")]),
    ]
    dv_table = (f'<div class="tablewrap"><table class="results"><thead><tr><th scope="col">Device QA</th>'
                f'<th scope="col">Device Bridge</th><th scope="col">{base["label"]}</th></tr></thead><tbody>'
                + "".join(dv_rows) + "</tbody></table></div>")

    # ---- editor bar cards
    def two(vb, vm):
        return [(["Agent-Unity", "Bridge"], vb, B), (["unity-mcp", ""], vm, M)]

    card_tasks = card(f"{N} editor tasks, total",
        '<div class="panels">' + vbars("Tokens", "Lower is better", two(tb, tm), fint, "tokens")
        + vbars("Seconds", "Lower is better", two(sb, sm), fsec, "s") + "</div>",
        f"Sum of the per-task medians, {n_runs} measured runs per task and tool. "
        f"The bridge uses {fx(tm / tb)} fewer tokens; unity-mcp finishes the twelve tasks "
        f"{sb - sm:.1f} s sooner, mostly on object creation, recompiling and tests.")
    card_scen = card("Fix, play, check scenario",
        '<div class="panels">' + vbars("Tokens", "Lower is better", two(S[B]["total_tokens"], S[M]["total_tokens"]), fint, "tokens")
        + vbars("Seconds", "Lower is better", two(S[B]["seconds"], S[M]["seconds"]), fsec, "s") + "</div>",
        "One job from a project with a compile error: read errors, fix, recompile, play, wait until ready, "
        f"read a value, screenshot, stop. Round trips: {int(S[B]['round_trips'])} vs {int(S[M]['round_trips'])}.")
    card_ctx = card("Fixed context before the first action",
        '<p class="better">Lower is better</p>' + hbars("Fixed context", [
            ("Bridge: session rules + --help", ctx_b, B, ""),
            ("Bridge: + full command manual", ctx_b_man, B, ""),
            ("unity-mcp: core tool group only", ctx_m_core, M, "29 tools"),
            ("unity-mcp: default tool list", ctx_m_def, M, "48 tools"),
        ], fint, "tokens"),
        "Tokens an agent holds in context before it touches the editor, paid once per session and re-sent with every turn. "
        "Some MCP clients load tool definitions lazily, which lowers the unity-mcp numbers.")
    card_cold = card("Cold start",
        '<p class="better">Lower is better</p>' + hbars("Cold start", [
            ("Bridge: process start to first answer", c_b, B, ""),
            ("unity-mcp: server spawn + initialize", c_m_init, M, ""),
            ("unity-mcp: + tools/list", c_m_list, M, ""),
            ("unity-mcp: first answer (editor state)", c_m, M, ""),
        ], fsec, "s"),
        f"Median seconds over {len(measured('coldstart.csv')) // 4} cold starts, package cache warm. "
        "Every bridge call is a new process; the MCP server starts once per session.")

    ratio_tok = ratio_chart("Tokens per task", task, "total_tokens", "fewer", "fewer")
    ratio_sec = ratio_chart("Seconds per task", task, "seconds", "faster", "faster")
    card_ratio = card("Per task: which tool needs less",
        '<div class="panels wide">'
        f'<figure class="panel"><figcaption><span class="ptitle">Tokens</span><span class="better">Longer bar = bigger difference; side = winner</span></figcaption>{ratio_tok}</figure>'
        f'<figure class="panel"><figcaption><span class="ptitle">Seconds</span><span class="better">Longer bar = bigger difference; side = winner</span></figcaption>{ratio_sec}</figure>'
        '</div>'
        '<p class="legend"><span class="sw b"></span>Agent-Unity Bridge needs less <span class="sw o"></span>unity-mcp needs less <span class="eq">≈</span> within 15%, about equal</p>',
        "Ratio of the two medians per task, log scale. Exact values are in the table below.")

    # per-task table
    trs = []
    for tid, label in TASKS:
        b, m = task[(B, tid)], task[(M, tid)]
        def c2(bv, mv, f):
            return (f'<td class="num{" win-b" if bv < mv else ""}">{f(bv)}</td>'
                    f'<td class="num{" win-o" if mv < bv else ""}">{f(mv)}</td>')
        trs.append(f'<tr><th scope="row">{escape(label)}</th>{c2(b["total_tokens"], m["total_tokens"], fint)}'
                   f'{c2(b["seconds"], m["seconds"], fsec)}<td class="num">{int(b["round_trips"])} / {int(m["round_trips"])}</td></tr>')
    task_table = ('<div class="tablewrap"><table class="detail"><thead><tr><th scope="col">Task</th>'
                  '<th scope="col" class="num">Bridge tokens</th><th scope="col" class="num">unity-mcp tokens</th>'
                  '<th scope="col" class="num">Bridge s</th><th scope="col" class="num">unity-mcp s</th>'
                  '<th scope="col" class="num">Round trips</th></tr></thead><tbody>' + "".join(trs)
                  + f'<tr class="total"><th scope="row">All {N}</th><td class="num{" win-b" if tb < tm else ""}">{fint(tb)}</td>'
                  f'<td class="num{" win-o" if tm < tb else ""}">{fint(tm)}</td><td class="num{" win-b" if sb < sm else ""}">{fsec(sb)}</td>'
                  f'<td class="num{" win-o" if sm < sb else ""}">{fsec(sm)}</td><td></td></tr></tbody></table></div>'
                  f'<p class="caption">Medians of {n_runs} measured runs after 2 warm-ups. Filled cell: the lower value of the pair. '
                  'Tokens: request plus response, o200k_base.</p>')

    # ---- device
    stats = (f'<div class="stats">'
             f'<div><span class="big">{base["wall_s"] / 60:.1f}</span><span class="unit">min wall clock</span><span class="s">{fint(base["wall_s"])} s</span></div>'
             f'<div><span class="big">{fint(base["model_calls"])}</span><span class="unit">model calls</span></div>'
             f'<div><span class="big">{fint(base["screenshots"])}</span><span class="unit">screenshots read</span></div>'
             f'<div><span class="big">{base["tokens"] / 1e6:.1f} M</span><span class="unit">tokens</span><span class="s">{fint(base["tokens"])} <span style="white-space:nowrap">({fint(base["tokens_non_cached"])} non-cached)</span></span></div>'
             '</div>')
    card_base = card("Baseline: screenshots + taps, one full pass", stats,
                     f"{escape(base['description'])}. One pass, measured once.")
    card_lat = card("Device Bridge command round trip",
        '<p class="better">Lower is better</p>' + hbars("Command round trip", [
            (c["name"], c["median_ms"], "bridge", "") for c in lat], lambda v: f"{v:.2f}", "ms",
            whisker=[c["p95_ms"] for c in lat]),
        f"Milliseconds, median bar and p95 whisker (in brackets), {dev['latency']['calls_per_command']} calls per command. "
        f"{escape(dev['latency']['setting'])}.")
    pp_rows = [(f"{r['id']}  {r['label']}", r["seconds"], "bridge", r["result"]) for r in pp["rows"]]
    pp_notes = [f"{r['seconds']} s" + (f" ({r['note']})" if r.get("note") else "") for r in pp["rows"]]
    card_pp = card(pp["label"],
        hbars("Partial pass, seconds per row", pp_rows, lambda v: f"{v:g}", "s", note=pp_notes),
        f"Seconds per test row, {len(pp['rows'])} rows in about {pp['approx_wall_min']} minutes, "
        f"{pp_pass} of {len(pp['rows'])} PASS. A rows: relaunch and menu return; B rows: in-match network drops.")

    compare = ""
    if all(full.get(k) is not None for k in ("wall_s", "model_calls", "tokens")):
        def dv(lbl, key, f, unit):
            return vbars(lbl, "Lower is better", [(["Device", "Bridge"], full[key], "bridge"),
                                                  (["screenshots", "+ taps"], base[key], "other")], f, unit)
        panels = [dv("Wall clock, min *", "wall_s", lambda v: f"{v / 60:.1f}", "min"),
                  dv("Model calls", "model_calls", fint, "calls"),
                  dv("Tokens, millions", "tokens", lambda v: f"{v / 1e6:.1f}", "M tokens")]
        if full.get("screenshots") is not None:
            panels.append(dv("Screenshots read", "screenshots", fint, "images"))
        compare = card("Full pass: Device Bridge vs screenshots + taps", '<div class="panels">' + "".join(panels) + "</div>",
                       "Tokens: total; non-cached " + fint(full["tokens_non_cached"]) + " vs " + fint(base["tokens_non_cached"]) + ". "
                       "")
        compare += (f'<p class="note"><strong>* Device Bridge wall clock: {fint(full["wall_s"])} s end to end.</strong> '
                    f'Includes about {fint(full["overhead_s"])} s lost to a tooling bug in the first run (the app-resume command failed on the emulator; three rows timed out and were re-run). '
                    f'The {full["rows_run"]} executed rows sum to {fint(full["row_sum_s"])} s; that is not the pass time. '
                    f'Rows: {base["rows"]} in the baseline, {full["rows_run"]} in the bridge pass (two added later, one a sound check).</p>')
        if full.get("rows"):
            rr = "".join(
                f'<tr><th scope="row">{escape(r["id"])} {escape(r.get("label", ""))}</th>'
                f'<td class="num{" win-o" if r.get("baseline_s") is not None and r.get("bridge_s") is not None and r["baseline_s"] < r["bridge_s"] else ""}">{r.get("baseline_s", "&mdash;")}{"&nbsp;&dagger;" if r.get("baseline_estimate") else ""}</td>'
                f'<td class="num{" win-b" if r.get("baseline_s") is not None and r.get("bridge_s") is not None and r["bridge_s"] < r["baseline_s"] else ""}">{r.get("bridge_s", "&mdash;")}</td>'
                f'<td>{escape(r.get("baseline_result", ""))}</td><td>{escape(r.get("result", ""))}</td></tr>' for r in full["rows"])
            compare += ('<div class="tablewrap"><table class="detail"><thead><tr><th scope="col">Row</th>'
                        '<th scope="col" class="num">Screenshots + taps, s</th><th scope="col" class="num">Device Bridge, s</th>'
                        f'<th scope="col">Baseline result</th><th scope="col">Bridge result</th></tr></thead><tbody>{rr}</tbody></table></div>')
            compare += ('<p class="note">&dagger; Estimate. A1, A2 baseline: shared subset. B5 to B7: re-runs after the bug. Unpaired rows omitted.</p>')
    else:
        compare = ('<p class="note"><strong>Full pass: being measured.</strong> The Device Bridge pass of the whole matrix '
                   '(wall clock, model calls, tokens, per-row times) is not finished. This page shows no total for it until '
                   'it is measured; nothing here is extrapolated from the partial pass.</p>')

    # ---- where unity-mcp wins
    mcp_tok = [(l, task[(M, t)]["total_tokens"], task[(B, t)]["total_tokens"]) for t, l in TASKS
               if task[(M, t)]["total_tokens"] < task[(B, t)]["total_tokens"]]
    mcp_sec = [(l, task[(M, t)]["seconds"], task[(B, t)]["seconds"]) for t, l in TASKS
               if task[(M, t)]["seconds"] < task[(B, t)]["seconds"]]
    li = lambda xs, f, w: "".join(
        f"<li>{escape(l)}: {f(a)} vs {f(b)} ({'about equal' if ratio(a, b) < EQUAL else fx(ratio(a, b)) + ' ' + w})</li>"
        for l, a, b in sorted(xs, key=lambda x: -ratio(x[1], x[2])))
    other = f'''
<div class="cols">
<div><h3>Faster in our runs (unity-mcp vs bridge, seconds)</h3><ul>{li(mcp_sec, fsec, "faster")}</ul>
<p>Over all {N} tasks unity-mcp took {fsec(sm)} s against {fsec(sb)} s for the bridge. Object creation is the largest gap:
unity-mcp has a create tool, the bridge compiles a C# snippet for it.</p></div>
<div><h3>Shorter answers (unity-mcp vs bridge, tokens)</h3><ul>{li(mcp_tok, fint, "fewer")}</ul>
<h3>Beyond the numbers</h3><ul>
<li>Works in any MCP client, including chat apps without a shell.</li>
<li>Many specialised tools: builds, packages, profiler, animation, VFX, shaders, UI Toolkit.</li>
<li>Supports Windows and Unity 2021.3 to 6.x; the bridge targets Unity 6 on macOS and Linux.</li>
</ul></div></div>
<p class="caption">Full feature comparison: <a href="{REPO}/blob/main/docs/COMPARISON.md">COMPARISON.md</a>.</p>'''

    date = env.get("date", "")
    lede = (f"What an AI coding agent pays, in tokens and in seconds, for each action it takes in the Unity Editor "
            f"or on a running Android build, measured on the same tasks with two tools each. "
            f"Every editor action and every device check is paid for again on every turn, so these costs decide how long "
            f"an agent can work and how much it gets done.")

    desc = (f"Agent-Unity Bridge vs unity-mcp on {N} Unity Editor tasks: {fint(tb)} vs {fint(tm)} tokens, fixed context "
            f"{fint(ctx_b)} vs {fint(ctx_m_def)} tokens. Plus device QA on an Android emulator.")

    css = (ROOT / "assets" / "style.css").read_text()
    head = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gamedev Benchmark: tools for AI coding agents on real game tasks</title>
<meta name="description" content="{escape(desc)}">
<meta property="og:type" content="article">
<meta property="og:title" content="Gamedev Benchmark">
<meta property="og:description" content="{escape(desc)}">
<meta property="og:image" content="https://wiserax.dev/gamedev-benchmark/assets/og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta property="og:url" content="https://wiserax.dev/gamedev-benchmark/">
<meta name="twitter:card" content="summary_large_image">
<meta name="color-scheme" content="dark">
<style>{css}</style></head>'''

    page = f'''{head}
<body><main>
<header>
<p class="kicker">Gamedev Benchmark</p>
<h1>What AI coding agents pay to work on a game</h1>
<p class="lede">{lede}</p>
<p class="meta">Editor runs: {escape(date)}. Device runs: December 12 to 13, 2026. Highlighted tool: <a href="{REPO}">Agent-Unity Bridge</a> (open source).</p>
</header>

<section id="results">
<h2>Results</h2>
<p class="sub">Each row: the value, then a second line of context. The filled cell is the better value of the row, whichever tool it belongs to: <span class="key b">bridge</span> <span class="key o">other tool</span>.</p>
{ed_table}
{dv_table}
</section>

<section id="editor">
<h2>Unity Editor: Agent-Unity Bridge vs unity-mcp</h2>
<p class="sub">Twelve common editor tasks, each done the way each tool's own docs say. A script plays the agent and records what would enter the model's context; no model is in the loop.</p>
<div class="grid2">{card_tasks}{card_scen}</div>
<div class="grid2">{card_ctx}{card_cold}</div>
{card_ratio}
{task_table}
</section>

<section id="device">
<h2>Device QA: Device Bridge vs screenshots + taps</h2>
<p class="sub">A reconnect test matrix for a multiplayer Unity mobile game on an Android emulator. The baseline agent taps with adb and reads screenshots; Device Bridge answers text queries from inside the running build.</p>
{card_base}
<div class="grid2">{card_lat}{card_pp}</div>
{compare}
</section>

<section id="other">
<h2>Where the other tool wins</h2>
{other}
</section>

<section id="method">
<h2>Method</h2>
<div class="cols">
<div><h3>Editor</h3><ul>
<li>Agent-Unity Bridge {escape(env["bridge"]["version"])} vs <a href="{MCP_URL}">unity-mcp</a> {escape(env["unity_mcp"]["pypi"].split("==")[-1])} (stdio, telemetry off), both installed in one Unity {escape(env["unity"][:6])} editor and one small test project.</li>
<li>{n_runs} measured runs per task and tool after {env.get("warmup", 2)} warm-ups; medians shown; the two tools alternate which goes first.</li>
<li>Tokens: request plus response, counted with the published <code>o200k_base</code> tokenizer for both tools; fixed context: tool definitions and instructions the server returns vs the bridge's rules and <code>--help</code>.</li>
<li>Seconds: wall clock as the agent sees it, agent thinking time excluded.</li>
<li>Machine: one Linux machine, {escape(env["machine"]["cpus"])} vCPUs, 24 GB RAM, no GPU (software OpenGL).</li>
<li>Full method: <a href="{METHOD}">METHOD.md</a>. Raw rows and transcripts: <a href="{RAW}">bench/results</a>. Three commands reproduce it.</li>
</ul></div>
<div><h3>Device</h3><ul>
<li>Android emulator, a multiplayer Unity mobile game, one reconnect test matrix (relaunch and menu return rows, in-match network drop rows).</li>
<li>Baseline: one full pass by an agent using adb taps and screenshots; wall clock, model calls, screenshots and tokens from that session.</li>
<li>Device Bridge latency: {dev["latency"]["calls_per_command"]} calls per command with the game at 60 fps; median and p95.</li>
<li>Partial pass: per-row seconds from the first Device Bridge session. Full pass: totals measured from the two agent transcripts (wall clock, model calls, screenshots read, input, cached and output tokens).</li>
<li>Data: <a href="data/device.json">data/device.json</a>; editor rows: <a href="https://github.com/Wiserax/gamedev-benchmark/tree/main/data/editor">data/editor</a>.</li>
</ul></div></div>
<h3>Limits</h3>
<p>One machine and one project per part; an emulator, not a phone; one tokenizer that is not the one every model uses, so absolute counts differ while ratios should roughly hold; MCP clients that load tools lazily pay less fixed context; the device comparison is a single pass of each approach on one emulator; the two passes covered different row counts ({base["rows"]} vs {full["rows_run"]}); the Device Bridge wall time includes about {fint(full["overhead_s"])} s lost to a tooling bug; per-row baseline seconds are estimates.</p>
</section>

<footer><p><a href="{REPO}">github.com/Wiserax/agent-unity-bridge</a> &middot; page source and data: <a href="https://github.com/Wiserax/gamedev-benchmark">gamedev-benchmark</a></p></footer>
</main></body></html>
'''
    (ROOT / "index.html").write_text(page)

    og = f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><style>{css}</style></head>
<body class="og"><div class="ogwrap"><p class="kicker">Gamedev Benchmark</p>
<h1>What AI coding agents pay to work on a game</h1>
<table class="results">{ed_table.split("<table class=\"results\">")[1].split("</table>")[0]}</table></div></body></html>'''
    (ROOT / "og.html").write_text(og)
    print(f"tasks tokens {tb:.0f} vs {tm:.0f}; seconds {sb:.3f} vs {sm:.3f}; scenario {S[B]} {S[M]}; "
          f"cold {c_b} {c_m}; ctx {ctx_b} {ctx_b_man} {ctx_m_core} {ctx_m_def}")


if __name__ == "__main__":
    build()
