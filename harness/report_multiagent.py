#!/usr/bin/env python3
"""Relatório HTML dos runs *generacionais* (multiagente), no mesmo visual do report.py.

Para cada run generacional (meta.generational == true) mostra:
  * estatísticas gerais (KPIs), incluindo a taxa de replay via archive;
  * barra de taxa de acerto por categoria de tarefa, separando curtas (azul)
    de longas (laranja) onde existem os dois tamanhos;
  * evolução da taxa de sucesso (geral / curtas / longas) ao longo das gerações
    (índice de repetição 0..N, em que cada geração consulta o archive das anteriores).

  python harness/report_multiagent.py                 # todos os runs generacionais
  python harness/report_multiagent.py --run results/XXXX
  python harness/report_multiagent.py --out /tmp/multi.html
"""
import os
import sys
import json
import glob
import argparse
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import report as R  # reusa family/fine_fallback/_run_label/load_task_index  # noqa: E402

FAM_ORDER = {"intercode": 0, "agentbench": 1, "custom": 2}


# ---------------------------------------------------------------------------
# dados
# ---------------------------------------------------------------------------
def _success(r):
    """Mesma re-derivação de sucesso do report.py (limiar baixado do InterCode).
    Usa o veredito `success` gravado (não `score`), pois `score` virou NÃO-BINÁRIO
    (completion 0.6 + efficiency 0.4); runs antigos tinham score binário == success."""
    ss = r.get("subscores") or {}
    s = bool(r.get("success"))
    if r.get("source") == "intercode_bash":
        fd, fc = ss.get("file_diff"), ss.get("file_changes")
        s = s or (fd is not None and fd >= 0.33 and fc is not None and fc >= 0.33)
    return s


def generational_runs(run):
    """(run, meta) de cada rodada generacional; respeita --run se for um dir."""
    metas = sorted(glob.glob(os.path.join(ROOT, "results", "*", "summary", "meta.json")))
    out = []
    for mp in metas:
        rn = os.path.basename(os.path.dirname(os.path.dirname(mp)))
        if run not in ("", "all", "latest", None):
            want = os.path.basename(run.rstrip("/"))
            if rn != want:
                continue
        try:
            m = json.load(open(mp, encoding="utf-8"))
        except Exception:
            continue
        if m.get("generational"):
            out.append((rn, m))
    return out


def enrich_run(run, idx):
    f = os.path.join(ROOT, "results", run, "summary", "results.json")
    data = json.load(open(f, encoding="utf-8"))
    rows = []
    for r in data:
        meta = idx.get(r.get("task_id"), {})
        lat = r.get("latency") or {}
        tok = r.get("tokens") or {}
        arch = r.get("archive") or {}
        rows.append({
            "task_id": r.get("task_id"),
            "source": r.get("source", "?"),
            "group": meta.get("group", R.fine_fallback(r.get("source", "?"))),
            "family": meta.get("family", R.family(r.get("source", "?"))),
            "size": meta.get("size", "?"),
            "success": _success(r),
            "score": float(r.get("score", 0) or 0),
            "steps": int(r.get("steps", 0) or 0),
            "wall": float(r.get("wall_clock_s", 0) or 0),
            "inf": lat.get("inference_s", []) or [],
            "cmd": lat.get("command_s", []) or [],
            "tin": int(tok.get("in", 0) or 0),
            "tout": int(tok.get("out", 0) or 0),
            "gen": int(r.get("repetition", 0) or 0),
            "hit": bool(arch.get("hit")),
        })
    return rows


# ---------------------------------------------------------------------------
# estatística / formatação
# ---------------------------------------------------------------------------
def _median(a):
    if not a:
        return None
    b = sorted(a)
    m = len(b) // 2
    return b[m] if len(b) % 2 else (b[m - 1] + b[m]) / 2


def _pct(a, p):
    if not a:
        return None
    b = sorted(a)
    return b[min(len(b) - 1, int(p / 100 * len(b)))]


def _rate(rows):
    n = len(rows)
    s = sum(1 for r in rows if r["success"])
    return n, s, (s / n if n else 0)


def ptbr(x, d=2):
    if x is None:
        return "—"
    s = ("{:,.%df}" % d).format(x)
    return s


def ptint(x):
    return "{:,}".format(int(x))


# ---------------------------------------------------------------------------
# gráficos (SVG estático; tooltips nativos via <title>)
# ---------------------------------------------------------------------------
def kpi_tiles(rows, meta):
    n, s, rt = _rate(rows)
    inf = [v for r in rows for v in r["inf"]]
    cmd = [v for r in rows for v in r["cmd"]]
    im, ip, cm = _median(inf), _pct(inf, 95), _median(cmd)
    hits = sum(1 for r in rows if r["hit"])
    tiles = [
        ("v good", "%.1f%%" % (rt * 100), "Success rate"),
        ("v", ptint(n), "Executions"),
        ("v", ptint(len(set(r["task_id"] for r in rows))), "Distinct tasks"),
        ("v", str(len(set(r["gen"] for r in rows))), "Generations"),
        ("v", ptbr(sum(r["score"] for r in rows) / n if n else 0, 3), "Avg score"),
        ("v", "%.1f%%" % (hits / n * 100 if n else 0), "Replay via archive"),
        ("v", (ptbr(im) + "s") if im is not None else "—", "Inference (median/step)"),
        ("v", (ptbr(ip) + "s") if ip is not None else "—", "Inference p95/step"),
        ("v", (ptbr(cm) + "s") if cm is not None else "—", "MCP command (median)"),
        ("v", ptbr(sum(r["steps"] for r in rows) / n if n else 0, 1), "Avg steps"),
        ("v", ptint(sum(r["tin"] + r["tout"] for r in rows)), "Total tokens"),
        ("v", ptint(sum(r["wall"] for r in rows)) + "s", "Wall-clock total"),
    ]
    return '<div class="kpis">%s</div>' % "".join(
        '<div class="kpi"><div class="%s">%s</div><div class="k">%s</div></div>' % (c, v, k)
        for c, v, k in tiles)


def bar_chart(rows):
    """Taxa de acerto por categoria; barra azul p/ curtas, laranja p/ longas."""
    buckets = defaultdict(list)
    gfam = {}
    for r in rows:
        buckets[(r["group"], r["size"])].append(r)
        gfam[r["group"]] = r["family"]
    cats = sorted(set(r["group"] for r in rows),
                  key=lambda g: (FAM_ORDER.get(gfam.get(g, ""), 9), g))
    bars = []  # (label, size, rate, s, n)
    for g in cats:
        both = bool(buckets.get((g, "short"))) and bool(buckets.get((g, "long")))
        for size in ("short", "long"):
            rs = buckets.get((g, size))
            if not rs:
                continue
            n, s, rt = _rate(rs)
            if size == "long":
                lbl = g + " · long"
            elif both:
                lbl = g + " · short"
            else:
                lbl = g
            bars.append((lbl, size, rt, s, n))

    W, rowH, padL, padR = 680, 22, 212, 54
    H = len(bars) * rowH + 14
    bw = W - padL - padR
    out = ['<svg viewBox="0 0 %d %d" width="100%%" height="%d">' % (W, H, H)]
    for i, (lbl, size, rt, s, n) in enumerate(bars):
        y = i * rowH + 6
        w = max(bw * rt, 0.5)
        col = "--series" if size == "short" else "--series2"
        out.append('<text x="%d" y="%d" text-anchor="end">%s</text>'
                   % (padL - 8, y + 15, lbl))
        out.append('<rect x="%d" y="%d" width="%d" height="14" rx="4" fill="var(--grid)"/>'
                   % (padL, y + 4, bw))
        out.append('<rect x="%d" y="%d" width="%.1f" height="14" rx="4" fill="var(%s)">'
                   '<title>%s: %.1f%% (%d/%d)</title></rect>'
                   % (padL, y + 4, w, col, lbl, rt * 100, s, n))
        out.append('<text x="%.1f" y="%d">%.0f%%</text>' % (padL + w + 6, y + 15, rt * 100))
    out.append("</svg>")
    return "".join(out)


def evolution_chart(rows):
    """Linhas: geral / curtas / longas × geração (índice de repetição)."""
    gens = sorted(set(r["gen"] for r in rows))
    maxg = max(gens) if gens else 0
    series = [
        ("overall", lambda r: True, "--ink2"),
        ("short", lambda r: r["size"] == "short", "--series"),
        ("long", lambda r: r["size"] == "long", "--series2"),
    ]
    W, H, padL, padR, padT, padB = 680, 320, 48, 90, 16, 46
    pw, ph = W - padL - padR, H - padT - padB

    def X(g):
        return padL + (pw * (g / maxg) if maxg else pw / 2)

    def Y(v):
        return padT + ph * (1 - v)

    out = ['<svg viewBox="0 0 %d %d" width="100%%" height="%d">' % (W, H, H)]
    # grade horizontal + rótulos Y
    for k in range(5):
        yy = padT + ph * k / 4
        val = 100 - 25 * k
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="var(--grid)"/>'
                   % (padL, yy, W - padR, yy))
        out.append('<text x="%d" y="%.1f" text-anchor="end">%d%%</text>'
                   % (padL - 6, yy + 3, val))
    # rótulos X (gerações)
    for g in gens:
        out.append('<text x="%.1f" y="%d" text-anchor="middle">%d</text>'
                   % (X(g), H - padB + 16, g))
    out.append('<text x="%.1f" y="%d" text-anchor="middle" fill="var(--muted)">generation</text>'
               % (padL + pw / 2, H - 4))
    # séries
    for name, flt, col in series:
        pts = []
        for g in gens:
            rs = [r for r in rows if r["gen"] == g and flt(r)]
            n, s, rt = _rate(rs)
            pts.append((g, rt, s, n))
        poly = " ".join("%.1f,%.1f" % (X(g), Y(rt)) for g, rt, _, _ in pts)
        out.append('<polyline points="%s" fill="none" stroke="var(%s)" stroke-width="2.5"/>'
                   % (poly, col))
        for g, rt, s, n in pts:
            out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="var(%s)" '
                       'stroke="var(--surface)" stroke-width="1.5">'
                       '<title>%s · gen %d: %.1f%% (%d/%d)</title></circle>'
                       % (X(g), Y(rt), col, name, g, rt * 100, s, n))
    # legenda
    lx, ly = W - padR + 10, padT + 6
    for name, _flt, col in series:
        out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="var(%s)" stroke-width="3"/>'
                   % (lx, ly, lx + 18, ly, col))
        out.append('<text x="%d" y="%d">%s</text>' % (lx + 24, ly + 4, name))
        ly += 20
    out.append("</svg>")
    return "".join(out)


def _gen_cells(rs):
    n, s, rt = _rate(rs)
    short = [r for r in rs if r["size"] == "short"]
    long_ = [r for r in rs if r["size"] == "long"]
    rsh = _rate(short)[2]
    rlo = _rate(long_)[2]
    hits = sum(1 for r in rs if r["hit"])
    im = _median([v for r in rs for v in r["inf"]])
    return {
        "n": n, "rt": rt, "rsh": rsh, "rlo": rlo, "nsh": len(short), "nlo": len(long_),
        "rep": (hits / n if n else 0),
        "score": (sum(r["score"] for r in rs) / n if n else 0),
        "steps": (sum(r["steps"] for r in rs) / n if n else 0),
        "im": im, "tok": sum(r["tin"] + r["tout"] for r in rs),
        "wall": sum(r["wall"] for r in rs),
    }


def gen_table(rows):
    """Uma linha por geração + linha-resumo; heat nas colunas de sucesso."""
    gens = sorted(set(r["gen"] for r in rows))
    head = ("<tr><th>Generation</th><th>Exec.</th><th>Success</th><th>Short</th><th>Long</th>"
            "<th>Replay</th><th>Avg score</th><th>Avg steps</th><th>Inf med/step</th>"
            "<th>Tokens</th><th>Wall</th></tr>")

    def row(label, c, heat=True):
        def pc(rate, has):
            s = ("%.1f%%" % (rate * 100)) if has else "—"
            if heat and has:
                return "<td style='background:%s'>%s</td>" % (R._heat(rate), s)
            return "<td>%s</td>" % s
        im = ("%ss" % ptbr(c["im"])) if c["im"] is not None else "—"
        return ("<tr><td>%s</td><td>%d</td>%s%s%s<td>%.1f%%</td><td>%s</td><td>%s</td>"
                "<td>%s</td><td>%s</td><td>%s s</td></tr>" % (
                    label, c["n"], pc(c["rt"], c["n"]),
                    pc(c["rsh"], c["nsh"]), pc(c["rlo"], c["nlo"]),
                    c["rep"] * 100, ptbr(c["score"], 3), ptbr(c["steps"], 1),
                    im, ptint(c["tok"]), ptint(c["wall"])))

    body = [row("gen %d" % g, _gen_cells([r for r in rows if r["gen"] == g])) for g in gens]
    body.append(row("all", _gen_cells(rows), heat=False))
    return ('<div class="card"><p class="ctitle">Stats per generation</p>'
            '<div class="scroll"><table><thead>%s</thead><tbody>%s</tbody></table></div>'
            '<p class="note">Short = only <em>short</em> tasks · Long = only <em>long</em> · '
            'Replay = executions resolved by the archive in that generation · '
            'greener background = higher success.</p></div>' % (head, "".join(body)))


_ARCHIVE_METHODS = {
    "task": "Method: simple archive (own failed attempts)",
    "category": "Method: archive by category",
    "tfidf": "Method: archive by TF-IDF",
}


def archive_method(meta):
    """Rótulo do método de CACHE MISS da run (meta.archive_mode; ausente = 'task')."""
    mode = meta.get("archive_mode") or "task"
    return _ARCHIVE_METHODS.get(mode, "Method: archive (%s)" % mode)


def run_section(run, meta, rows):
    gens = len(set(r["gen"] for r in rows))
    chips = "<span class=\"method\">%s</span> %d generations · archive %d✓/%d✗ · model %s" % (
        archive_method(meta), gens, meta.get("archive_good", 0), meta.get("archive_bad", 0),
        meta.get("model", "?"))
    return """
  <section class="runsec">
    <div class="rhead"><h2>%s</h2><span class="rmeta">%s</span></div>
    %s
    <div class="charts">
      <div class="card"><p class="ctitle">Success rate by task
        <span class="leg"><i class="sw s"></i>short <i class="sw l"></i>long</span></p>%s</div>
      <div class="card"><p class="ctitle">Success evolution per generation</p>%s</div>
    </div>
    %s
  </section>""" % (R._run_label(run), chips, kpi_tiles(rows, meta),
                   bar_chart(rows), evolution_chart(rows), gen_table(rows))


PAGE = r"""<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CA_Benchmark — Multi-agent (generational)</title>
<style>
  :root{ color-scheme:light; --plane:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b;
    --ink2:#52514e; --muted:#898781; --grid:#e1e0d9; --border:rgba(11,11,11,.10);
    --series:#2a78d6; --series2:#e08a1e; --good:#0ca30c; --goodtext:#006300; --chip:#eef1f4; }
  @media (prefers-color-scheme:dark){ :root:not([data-theme="light"]){
    color-scheme:dark; --plane:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7;
    --muted:#898781; --grid:#2c2c2a; --border:rgba(255,255,255,.10);
    --series:#3987e5; --series2:#e8973a; --good:#0ca30c; --goodtext:#0ca30c; --chip:#242423; }}
  :root[data-theme="dark"]{ color-scheme:dark; --plane:#0d0d0d; --surface:#1a1a19; --ink:#f0efec;
    --ink2:#c3c2b7; --muted:#898781; --grid:#2c2c2a; --border:rgba(255,255,255,.10);
    --series:#3987e5; --series2:#e8973a; --good:#0ca30c; --goodtext:#0ca30c; --chip:#242423; }
  *{box-sizing:border-box}
  body{margin:0;background:var(--plane);color:var(--ink);
    font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.45}
  .wrap{max-width:1100px;margin:0 auto;padding:16px}
  header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:2px}
  h1{font-size:19px;margin:0}
  .sub{color:var(--ink2);font-size:13px}
  .spacer{flex:1}
  button.theme{background:var(--surface);color:var(--ink2);border:1px solid var(--border);
    border-radius:8px;padding:6px 10px;cursor:pointer;font:inherit}
  .runsec{margin-top:10px;padding-top:6px;border-top:2px solid var(--border)}
  .rhead{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin:14px 0 2px}
  h2{font-size:15px;margin:0}
  .rmeta{color:var(--muted);font-size:12.5px}
  .method{display:inline-block;background:var(--chip);color:var(--ink);font-weight:600;padding:2px 8px;border-radius:999px;margin-right:6px}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px;margin-top:14px}
  .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:12px}
  .kpi{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:12px 14px}
  .kpi .v{font-size:23px;font-weight:650;letter-spacing:-.01em}
  .kpi .k{font-size:12px;color:var(--muted);margin-top:2px}
  .kpi .v.good{color:var(--goodtext)}
  .charts{display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:start}
  @media (max-width:880px){.charts{grid-template-columns:1fr}}
  .ctitle{font-size:13px;font-weight:600;margin:0 0 8px;display:flex;justify-content:space-between;gap:8px}
  .leg{font-weight:400;color:var(--muted);font-size:12px}
  .leg .sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 3px 0 8px;vertical-align:baseline}
  .leg .sw.s{background:var(--series)} .leg .sw.l{background:var(--series2)}
  svg text{fill:var(--ink2);font-size:11px}
  .note{color:var(--muted);font-size:12px;margin-top:10px}
  .scroll{overflow:auto}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{text-align:right;padding:6px 9px;border-bottom:1px solid var(--grid);
    font-variant-numeric:tabular-nums;white-space:nowrap}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--muted);font-weight:600;position:sticky;top:0;background:var(--surface)}
  tbody tr:hover{background:var(--chip)}
  tbody tr:last-child{border-top:2px solid var(--border)}
  tbody tr:last-child td{color:var(--ink);font-weight:600;background:none}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>CA_Benchmark — Multi-agent (generational)</h1>
    <span class="sub">__SUB__</span>
    <span class="spacer"></span>
    <button class="theme" id="themeBtn">◐ theme</button>
  </header>
  <p class="note">Each generation re-runs the tasks consulting the accumulated <em>archive</em>
    from previous generations (success → replay the solution; failure → inject the task's own failures).
    "Replay via archive" is the fraction of executions resolved by replay.</p>
  __SECTIONS__
</div>
<script>
  document.getElementById('themeBtn').onclick=function(){
    var r=document.documentElement, cur=r.getAttribute('data-theme');
    r.setAttribute('data-theme', cur==='dark'?'light':'dark'); };
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="all", help="all | <dir of a generational run>")
    ap.add_argument("--out", default="")
    cfg = ap.parse_args()
    runs = generational_runs(cfg.run)
    if not runs:
        print("No generational run (meta.generational=true) found.", file=sys.stderr)
        sys.exit(1)
    idx = R.load_task_index()
    sections, total_exec, total_tasks = [], 0, set()
    for run, meta in runs:
        rows = enrich_run(run, idx)
        total_exec += len(rows)
        total_tasks |= set(r["task_id"] for r in rows)
        sections.append(run_section(run, meta, rows))
    sub = "%d generational run(s) · %s executions · %d distinct tasks" % (
        len(runs), ptint(total_exec), len(total_tasks))
    html = (PAGE.replace("__SUB__", sub)
                .replace("__SECTIONS__", "".join(sections)))
    out = cfg.out or os.path.join(ROOT, "results", "report_multiagent.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("%d generational run(s), %s executions -> %s" % (len(runs), ptint(total_exec), out))


if __name__ == "__main__":
    main()
