#!/usr/bin/env python3
"""Gera um dashboard HTML autocontido (offline) a partir dos results/<run>/summary/results.json.
Junta com tasks.jsonl para ter grupo/tamanho/checker e permite filtrar todas as estatísticas.

  python harness/report.py                      # usa a rodada mais recente
  python harness/report.py --run all            # junta todas as rodadas
  python harness/report.py --run results/XXXX   # uma rodada específica
  python harness/report.py --out /tmp/report.html
"""
import os
import re
import sys
import json
import glob
import argparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def family(source):
    """Agregação coarse: intercode / agentbench / custom (todas as próprias juntas)."""
    source = source or "?"
    if source == "intercode_bash":
        return "intercode"
    if source == "agentbench_os":
        return "agentbench"
    if source.startswith("custom_"):
        return "custom"
    return source


def _ic_theme(query, gold):
    """Tipo de tarefa do InterCode inferido do enunciado + comando gold.
    A fonte (nl2bash) não traz rótulos; o fs só indica o filesystem, não a
    habilidade — então classificamos pela operação bash predominante."""
    q = (query or "").lower()
    g = gold if isinstance(gold, str) else " ; ".join(gold or [])
    toks = set(re.findall(r"[a-z][a-z0-9_-]*", g.lower()))

    def u(*names):
        return any(n in toks for n in names)

    if u("md5sum", "sha1sum", "sha256sum", "sha512sum", "cksum") or any(
            k in q for k in ("md5", "checksum", "hash")):
        sfx = "hashing"
    elif u("tar", "gzip", "gunzip", "zip", "unzip", "zcat", "bzip2", "xz", "compress"):
        sfx = "compression"
    elif u("chmod", "chown", "chgrp") or "permission" in q or "owner" in q:
        sfx = "permissions"
    elif u("ln") or any(k in q for k in ("symbolic link", "symlink", "hard link")):
        sfx = "links"
    elif u("du", "df") or any(k in q for k in ("disk usage", "disk space", "total size")):
        sfx = "disk"
    elif u("diff", "comm", "cmp"):
        sfx = "comparison"
    elif u("grep", "egrep", "awk", "sed", "sort", "uniq", "cut", "tr", "wc", "head",
           "tail", "tac", "paste", "join", "nl", "rev", "column", "od", "strings") or any(
            k in q for k in ("count", "number of lines", "word")):
        sfx = "text"
    elif u("find", "locate", "tree", "ls", "stat", "file", "readlink", "basename",
           "dirname", "realpath"):
        sfx = "search"
    elif u("who", "whoami", "id", "date", "cal", "env", "printenv", "uname", "ps",
           "pstree", "uptime", "free", "hostname", "groups", "users", "bind", "seq", "yes"):
        sfx = "system"
    elif u("cat", "cp", "mv", "rm", "mkdir", "touch", "echo", "tee", "more", "less", "split"):
        sfx = "file-ops"
    else:
        sfx = "other"
    return "intercode/" + sfx


def _ab_theme(labels, instruction):
    """Tipo de tarefa do AgentBench-OS a partir do skill_list (labels) da fonte,
    com fallback por palavras-chave do enunciado (o conjunto bootstrap não tem labels)."""
    labs = set((l or "").lower() for l in (labels or []))
    txt = (instruction or "").lower()

    def lab(*ks):
        return any(k in labs for k in ks)

    def t(*ks):
        return any(k in txt for k in ks)

    if t("process", "pid "):
        sfx = "processes"
    elif t("disk space", "disk usage", "how much space", "number of cpus", "how many cpu",
            "memory", "kernel", "max number of threads", "installed", "number of groups",
            "groups are in"):
        sfx = "system"
    elif lab("permission") or t("chmod", "chown", "chgrp", "permission", "readable",
                                "writable", "executable to", "executable by", "owner", "setuid"):
        sfx = "permissions"
    elif lab("log") or t("log file", "/var/log", ".log", "stock.log"):
        sfx = "logs"
    elif lab("environment", "variables", "path") or t("environment variable", "in path",
                                                       "can be executed"):
        sfx = "environment"
    elif t("implement", "command line tool", "entering the"):
        sfx = "commands"
    elif lab("cpu", "device", "hardware", "processor", "packages", "memory"):
        sfx = "system"
    elif lab("file", "files") or t("file", "directory", "folder", "line", "size",
                                   "extension", "md5", "count"):
        sfx = "files"
    elif lab("command", "system"):
        sfx = "system"
    else:
        sfx = "other"
    return "agentbench/" + sfx


def category_for_task(t):
    """Categoria fina (tipo de tarefa) a partir da tarefa completa do tasks.jsonl."""
    src = t.get("source", "?")
    if src == "intercode_bash":
        return _ic_theme(t.get("instruction"), t.get("gold"))
    if src == "agentbench_os":
        return _ab_theme(t.get("category"), t.get("instruction"))
    if src.startswith("custom_"):
        return src[len("custom_"):]
    return src


def fine_fallback(source):
    """Categoria quando a tarefa não está no índice (sem enunciado/gold para classificar)."""
    source = source or "?"
    if source.startswith("custom_"):
        return source[len("custom_"):]
    return family(source)


def task_size(t):
    cat = t.get("category", []) or []
    if "short" in cat:
        return "short"
    if "long" in cat:
        return "long"
    return "short"


def load_task_index():
    idx = {}
    p = os.path.join(ROOT, "tasks", "tasks.jsonl")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            t = json.loads(line)
            idx[t["id"]] = {"group": category_for_task(t),
                            "family": family(t["source"]), "size": task_size(t),
                            "checker": t["checker"]["type"]}
    return idx


def load_results(run):
    runs_dir = os.path.join(ROOT, "results")
    if run in ("", "latest", None):
        dirs = sorted(glob.glob(os.path.join(runs_dir, "*/")))
        targets = [dirs[-1]] if dirs else []
    elif run == "all":
        targets = sorted(glob.glob(os.path.join(runs_dir, "*/")))
    else:
        targets = [run if os.path.isdir(run) else os.path.join(runs_dir, run)]
    rows = []
    for d in targets:
        f = os.path.join(d, "summary", "results.json")
        if os.path.exists(f):
            try:
                data = json.load(open(f, encoding="utf-8"))
            except Exception:
                continue
            runname = os.path.basename(d.rstrip("/"))
            for r in data:
                r["run"] = runname
                rows.append(r)
    return rows, [os.path.basename(d.rstrip("/")) for d in targets]


def enrich(rows, idx):
    out = []
    for r in rows:
        meta = idx.get(r.get("task_id"), {})
        lat = r.get("latency", {}) or {}
        tok = r.get("tokens", {}) or {}
        ss = r.get("subscores", {}) or {}
        score = float(r.get("score", 0) or 0)
        success = bool(r.get("success"))
        # InterCode: sucesso = estado do FS correto (diff + hashes perfeitos) OU reward quase cheio.
        # Re-derivado dos subscores gravados, para refletir o limiar baixado sem re-rodar.
        # NB: usa o veredito `success` gravado (não `score`), pois `score` virou NÃO-BINÁRIO
        # (completion 0.6 + efficiency 0.4); runs antigos tinham score binário == success.
        if r.get("source") == "intercode_bash":
            fd, fc = ss.get("file_diff"), ss.get("file_changes")
            success = success or (fd is not None and fd >= 0.33 and fc is not None and fc >= 0.33)
        out.append({
            "task_id": r.get("task_id"),
            "run": r.get("run", ""),
            "model": r.get("model", r.get("run", "")),
            "source": r.get("source", "?"),
            "group": meta.get("group", fine_fallback(r.get("source", "?"))),
            "family": meta.get("family", family(r.get("source", "?"))),
            "size": meta.get("size", "?"),
            "checker": meta.get("checker", "?"),
            "status": r.get("status", "?"),
            "success": success,
            "score": score,
            "steps": int(r.get("steps", 0) or 0),
            "wall": float(r.get("wall_clock_s", 0) or 0),
            "inf": lat.get("inference_s", []) or [],
            "cmd": lat.get("command_s", []) or [],
            "tin": int(tok.get("in", 0) or 0),
            "tout": int(tok.get("out", 0) or 0),
            "rep": r.get("repetition", 0),
        })
    return out


TEMPLATE = r"""<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CA_Benchmark — Results</title>
<style>
  :root {
    color-scheme: light;
    --plane:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b; --ink2:#52514e; --muted:#898781;
    --grid:#e1e0d9; --axis:#c3c2b7; --border:rgba(11,11,11,.10);
    --series:#2a78d6; --good:#0ca30c; --crit:#d03b3b; --goodtext:#006300;
    --chip:#eef1f4;
  }
  @media (prefers-color-scheme: dark){ :root:not([data-theme="light"]){
    color-scheme:dark; --plane:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --axis:#383835; --border:rgba(255,255,255,.10);
    --series:#3987e5; --good:#0ca30c; --crit:#d03b3b; --goodtext:#0ca30c; --chip:#242423; }}
  :root[data-theme="dark"]{
    color-scheme:dark; --plane:#0d0d0d; --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781;
    --grid:#2c2c2a; --axis:#383835; --border:rgba(255,255,255,.10);
    --series:#3987e5; --good:#0ca30c; --crit:#d03b3b; --goodtext:#0ca30c; --chip:#242423; }
  *{box-sizing:border-box}
  body{margin:0;background:var(--plane);color:var(--ink);
    font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.45}
  .wrap{max-width:1200px;margin:0 auto;padding:16px}
  header{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:4px}
  h1{font-size:19px;margin:0}
  .sub{color:var(--ink2);font-size:13px}
  .spacer{flex:1}
  button.theme{background:var(--surface);color:var(--ink2);border:1px solid var(--border);
    border-radius:8px;padding:6px 10px;cursor:pointer;font:inherit}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px;margin-top:14px}
  .filters{display:flex;flex-wrap:wrap;gap:14px}
  .fg{display:flex;flex-direction:column;gap:6px}
  .fg .lab{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted)}
  .chips{display:flex;flex-wrap:wrap;gap:6px}
  .chip{background:var(--chip);color:var(--ink2);border:1px solid transparent;border-radius:999px;
    padding:3px 10px;cursor:pointer;font-size:12.5px;user-select:none}
  .chip.on{background:var(--series);color:#fff}
  .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
  .kpi{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:12px 14px}
  .kpi .v{font-size:24px;font-weight:650;letter-spacing:-.01em}
  .kpi .k{font-size:12px;color:var(--muted);margin-top:2px}
  .kpi .v.good{color:var(--goodtext)}
  .charts{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  @media (max-width:820px){.charts{grid-template-columns:1fr}}
  .ctitle{font-size:13px;font-weight:600;margin:0 0 8px}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{text-align:right;padding:6px 8px;border-bottom:1px solid var(--grid);font-variant-numeric:tabular-nums;white-space:nowrap}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--muted);font-weight:600;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--surface)}
  tbody tr:hover{background:var(--chip)}
  .scroll{max-height:360px;overflow:auto}
  .pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11.5px}
  .pill.ok{background:color-mix(in srgb,var(--good) 18%,transparent);color:var(--goodtext)}
  .pill.no{background:color-mix(in srgb,var(--crit) 18%,transparent);color:var(--crit)}
  svg text{fill:var(--ink2);font-size:11px}
  .tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--plane);padding:5px 8px;
    border-radius:6px;font-size:12px;opacity:0;transition:opacity .08s;z-index:9;white-space:nowrap}
  .muted{color:var(--muted)}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>CA_Benchmark — Results</h1>
    <span class="sub" id="meta"></span>
    <span class="spacer"></span>
    <button class="theme" id="themeBtn">◐ theme</button>
  </header>

  <div class="card filters" id="filters"></div>
  <div class="kpis card" id="kpis" style="border:none;background:none;padding:0"></div>

  <div class="charts">
    <div class="card"><p class="ctitle" id="barTitle">Success rate by category</p><div id="barChart"></div></div>
    <div class="card"><p class="ctitle" id="scatterTitle">Success × median latency per step</p><div id="scatter"></div></div>
  </div>

  <div class="card">
    <p class="ctitle">Breakdown by <select id="breakBy" style="font:inherit">
      <option value="group">category</option><option value="family">family</option>
      <option value="source">source</option><option value="run">run</option>
      <option value="size">size</option><option value="checker">checker</option>
      <option value="model">model</option></select></p>
    <div class="scroll"><table id="aggT"></table></div>
  </div>

  <div class="card">
    <p class="ctitle">Tasks (<span id="rawCount"></span>)</p>
    <div class="scroll"><table id="rawT"></table></div>
  </div>
</div>
<div class="tip" id="tip"></div>

<script>
const DATA = __DATA__;
const META = __META__;
document.getElementById('meta').textContent = META.runs.length>1
  ? META.runs.length+' runs · '+DATA.length+' executions'
  : (META.runs[0]||'—')+' · '+DATA.length+' executions';

const DIMS = ['run','model','family','source','group','size','checker','status'];
const LABELS = {run:'Run',model:'Model',family:'Family',source:'Source',group:'Category',size:'Size',checker:'Checker',status:'Status'};
const sel = {}; DIMS.forEach(d=>sel[d]=new Set());

function uniq(key){ return [...new Set(DATA.map(r=>String(r[key])))].sort(); }
function median(a){ if(!a.length) return null; const b=[...a].sort((x,y)=>x-y); const m=b.length>>1;
  return b.length%2?b[m]:(b[m-1]+b[m])/2; }
function pct(a,p){ if(!a.length) return null; const b=[...a].sort((x,y)=>x-y);
  const i=Math.min(b.length-1,Math.floor(p/100*b.length)); return b[i]; }
function fmt(x,d=2){ return x==null?'—':(Math.round(x*Math.pow(10,d))/Math.pow(10,d)).toLocaleString('pt-BR'); }

function buildFilters(){
  const host=document.getElementById('filters');
  DIMS.forEach(d=>{
    const vals=uniq(d); if(vals.length<=1 && d!=='status') return;
    const fg=document.createElement('div'); fg.className='fg';
    fg.innerHTML='<span class="lab">'+LABELS[d]+'</span>';
    const chips=document.createElement('div'); chips.className='chips';
    vals.forEach(v=>{
      const c=document.createElement('span'); c.className='chip'; c.textContent=v;
      c.onclick=()=>{ sel[d].has(v)?sel[d].delete(v):sel[d].add(v); c.classList.toggle('on'); render(); };
      chips.appendChild(c);
    });
    fg.appendChild(chips); host.appendChild(fg);
  });
}
function filtered(){
  return DATA.filter(r=>DIMS.every(d=>sel[d].size===0||sel[d].has(String(r[d]))));
}

function agg(rows){
  const inf=[],cmd=[]; rows.forEach(r=>{ inf.push(...r.inf); cmd.push(...r.cmd); });
  const n=rows.length, succ=rows.filter(r=>r.success).length;
  return {n, succ, rate:n?succ/n:0,
    score:n?rows.reduce((s,r)=>s+r.score,0)/n:0,
    infMed:median(inf), infP95:pct(inf,95), cmdMed:median(cmd),
    steps:n?rows.reduce((s,r)=>s+r.steps,0)/n:0,
    wall:rows.reduce((s,r)=>s+r.wall,0),
    tok:rows.reduce((s,r)=>s+r.tin+r.tout,0),
    stepLat:median(rows.flatMap(r=>r.inf.map((v,i)=>v+(r.cmd[i]||0)))) };
}

function renderKPIs(rows){
  const a=agg(rows);
  const tiles=[
    ['v good', (a.rate*100).toFixed(1)+'%','Success rate'],
    ['v', a.n,'Executions'],
    ['v', fmt(a.score,3),'Avg score'],
    ['v', a.infMed==null?'—':fmt(a.infMed)+'s','Inference latency (median/step)'],
    ['v', a.infP95==null?'—':fmt(a.infP95)+'s','Inference p95/step'],
    ['v', a.cmdMed==null?'—':fmt(a.cmdMed)+'s','MCP command latency (median)'],
    ['v', fmt(a.steps,1),'Avg steps'],
    ['v', a.tok.toLocaleString('en-US'),'Total tokens'],
    ['v', fmt(a.wall,0)+'s','Wall-clock total'],
  ];
  document.getElementById('kpis').innerHTML=tiles.map(t=>
    '<div class="kpi"><div class="'+t[0]+'">'+t[1]+'</div><div class="k">'+t[2]+'</div></div>').join('');
}

function groupStats(rows,key){
  const m={}; rows.forEach(r=>{ (m[r[key]]=m[r[key]]||[]).push(r); });
  return Object.entries(m).map(([k,rs])=>({key:k, ...agg(rs)})).sort((a,b)=>b.n-a.n);
}

const tip=document.getElementById('tip');
function showTip(e,html){ tip.innerHTML=html; tip.style.opacity=1; tip.style.left=(e.clientX+12)+'px'; tip.style.top=(e.clientY+12)+'px'; }
function hideTip(){ tip.style.opacity=0; }

function barChart(stats){
  const W=520,rowH=26,padL=92,padR=46,H=stats.length*rowH+12;
  let s='<svg viewBox="0 0 '+W+' '+H+'" width="100%" height="'+H+'">';
  stats.forEach((d,i)=>{
    const y=i*rowH+6, w=(W-padL-padR)*d.rate;
    s+='<text x="'+(padL-8)+'" y="'+(y+15)+'" text-anchor="end">'+d.key+'</text>';
    s+='<rect x="'+padL+'" y="'+(y+4)+'" width="'+(W-padL-padR)+'" height="14" rx="4" fill="var(--grid)"/>';
    s+='<rect x="'+padL+'" y="'+(y+4)+'" width="'+Math.max(w,0.5)+'" height="14" rx="4" fill="var(--series)" '
      +'onmousemove="showTip(event,\''+d.key+': '+(d.rate*100).toFixed(1)+'% ('+d.succ+'/'+d.n+')\')" onmouseleave="hideTip()"/>';
    s+='<text x="'+(padL+w+6)+'" y="'+(y+15)+'">'+(d.rate*100).toFixed(0)+'%</text>';
  });
  s+='</svg>'; document.getElementById('barChart').innerHTML=stats.length?s:'<p class="muted">no data</p>';
}

function scatter(stats){
  const W=520,H=300,padL=48,padB=38,padT=10,padR=16;
  const xs=stats.map(d=>d.stepLat||0), maxX=Math.max(0.1,...xs);
  let s='<svg viewBox="0 0 '+W+' '+H+'" width="100%" height="'+H+'">';
  // eixos / grade
  for(let g=0;g<=4;g++){ const yy=padT+(H-padT-padB)*g/4, val=100-25*g;
    s+='<line x1="'+padL+'" y1="'+yy+'" x2="'+(W-padR)+'" y2="'+yy+'" stroke="var(--grid)"/>';
    s+='<text x="'+(padL-6)+'" y="'+(yy+3)+'" text-anchor="end">'+val+'%</text>'; }
  for(let g=0;g<=4;g++){ const xx=padL+(W-padL-padR)*g/4;
    s+='<text x="'+xx+'" y="'+(H-padB+16)+'" text-anchor="middle">'+fmt(maxX*g/4)+'s</text>'; }
  s+='<text x="'+((padL+W-padR)/2)+'" y="'+(H-4)+'" text-anchor="middle" fill="var(--muted)">median latency/step</text>';
  stats.forEach(d=>{
    const x=padL+(W-padL-padR)*((d.stepLat||0)/maxX);
    const y=padT+(H-padT-padB)*(1-d.rate);
    s+='<circle cx="'+x+'" cy="'+y+'" r="6" fill="var(--series)" stroke="var(--surface)" stroke-width="2" '
      +'onmousemove="showTip(event,\''+d.key+'<br>success '+(d.rate*100).toFixed(1)+'% · lat '+fmt(d.stepLat)+'s · n='+d.n+'\')" onmouseleave="hideTip()"/>';
    s+='<text x="'+(x+9)+'" y="'+(y+3)+'">'+d.key+'</text>';
  });
  s+='</svg>'; document.getElementById('scatter').innerHTML=stats.length?s:'<p class="muted">no data</p>';
}

let aggSort={col:'n',dir:-1};
function renderAgg(rows){
  const key=document.getElementById('breakBy').value;
  let stats=groupStats(rows,key);
  const cols=[['key',LABELS[key]||key],['n','n'],['rate','success'],['score','score'],
    ['infMed','inf med/step'],['cmdMed','cmd med'],['steps','steps'],['tok','tokens'],['wall','wall(s)']];
  stats.sort((a,b)=>{ const v=a[aggSort.col], w=b[aggSort.col];
    if(typeof v==='string') return aggSort.dir*v.localeCompare(w); return aggSort.dir*((v||0)-(w||0)); });
  let h='<thead><tr>'+cols.map(c=>'<th data-c="'+c[0]+'">'+c[1]+'</th>').join('')+'</tr></thead><tbody>';
  stats.forEach(d=>{ h+='<tr><td>'+d.key+'</td><td>'+d.n+'</td><td>'+(d.rate*100).toFixed(1)+'%</td>'
    +'<td>'+fmt(d.score,3)+'</td><td>'+fmt(d.infMed)+'</td><td>'+fmt(d.cmdMed)+'</td>'
    +'<td>'+fmt(d.steps,1)+'</td><td>'+d.tok.toLocaleString('en-US')+'</td><td>'+fmt(d.wall,0)+'</td></tr>'; });
  const t=document.getElementById('aggT'); t.innerHTML=h+'</tbody>';
  t.querySelectorAll('th').forEach(th=>th.onclick=()=>{ const c=th.dataset.c;
    aggSort.dir=(aggSort.col===c?-aggSort.dir:-1); aggSort.col=c; renderAgg(filtered()); });
}

let rawSort={col:'task_id',dir:1};
function renderRaw(rows){
  document.getElementById('rawCount').textContent=rows.length;
  const multi=META.runs.length>1;
  const cols=[['task_id','task']].concat(multi?[['run','run']]:[]).concat(
    [['family','family'],['group','category'],['size','size'],['checker','checker'],
    ['success','ok'],['score','score'],['steps','steps'],
    ['_inf','inf(s)'],['_cmd','cmd(s)'],['_tok','tokens'],['wall','wall(s)']]);
  const rr=rows.map(r=>({...r,_inf:r.inf.reduce((a,b)=>a+b,0),_cmd:r.cmd.reduce((a,b)=>a+b,0),_tok:r.tin+r.tout}));
  rr.sort((a,b)=>{ const v=a[rawSort.col],w=b[rawSort.col];
    if(typeof v==='string') return rawSort.dir*v.localeCompare(w); return rawSort.dir*((v||0)-(w||0)); });
  let h='<thead><tr>'+cols.map(c=>'<th data-c="'+c[0]+'">'+c[1]+'</th>').join('')+'</tr></thead><tbody>';
  rr.slice(0,600).forEach(r=>{ h+='<tr><td>'+r.task_id+'</td>'+(multi?'<td>'+r.run+'</td>':'')+'<td>'+r.family+'</td><td>'+r.group+'</td><td>'+r.size+'</td><td>'+r.checker+'</td>'
    +'<td><span class="pill '+(r.success?'ok':'no')+'">'+(r.success?'✓':'✗')+'</span></td>'
    +'<td>'+fmt(r.score,3)+'</td><td>'+r.steps+'</td><td>'+fmt(r._inf)+'</td><td>'+fmt(r._cmd)+'</td>'
    +'<td>'+r._tok+'</td><td>'+fmt(r.wall,0)+'</td></tr>'; });
  const t=document.getElementById('rawT'); t.innerHTML=h+'</tbody>';
  t.querySelectorAll('th').forEach(th=>th.onclick=()=>{ const c=th.dataset.c;
    rawSort.dir=(rawSort.col===c?-rawSort.dir:1); rawSort.col=c; renderRaw(filtered()); });
}

function render(){
  const rows=filtered();
  renderKPIs(rows);
  const key=document.getElementById('breakBy').value;
  const lbl=(LABELS[key]||key).toLowerCase();
  document.getElementById('barTitle').textContent='Success rate by '+lbl;
  document.getElementById('scatterTitle').textContent='Success × median latency per step (one point per '+lbl+')';
  const gs=groupStats(rows,key);
  barChart(gs.slice().sort((a,b)=>b.rate-a.rate));
  scatter(gs);
  renderAgg(rows); renderRaw(rows);
}

document.getElementById('breakBy').onchange=render;
document.getElementById('themeBtn').onclick=()=>{
  const cur=document.documentElement.getAttribute('data-theme');
  document.documentElement.setAttribute('data-theme', cur==='dark'?'light':'dark'); render();
};
buildFilters(); render();
</script>
</body>
</html>
"""


# ============================================================================
# Página de comparação entre rodadas (estática, sem JS): só duas coisas —
# métricas gerais por rodada e taxa de sucesso por grupo × rodada.
# ============================================================================
COMPARE_TEMPLATE = r"""<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CA_Benchmark — Run comparison</title>
<style>
  :root{ color-scheme:light; --plane:#f9f9f7; --surface:#fcfcfb; --ink:#0b0b0b;
    --ink2:#52514e; --muted:#898781; --grid:#e1e0d9; --border:rgba(11,11,11,.10);
    --good:#0ca30c; --crit:#d03b3b; --goodtext:#006300; --chip:#eef1f4; }
  @media (prefers-color-scheme:dark){ :root{ color-scheme:dark; --plane:#0d0d0d;
    --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --muted:#898781; --grid:#2c2c2a;
    --border:rgba(255,255,255,.10); --good:#0ca30c; --crit:#d03b3b; --goodtext:#0ca30c; --chip:#242423; }}
  *{box-sizing:border-box}
  body{margin:0;background:var(--plane);color:var(--ink);
    font-family:system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.45}
  .wrap{max-width:1100px;margin:0 auto;padding:16px}
  h1{font-size:19px;margin:0 0 2px}
  .sub{color:var(--ink2);font-size:13px;margin-bottom:6px}
  .card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:14px;margin-top:14px}
  h2{font-size:14px;margin:0 0 10px}
  .scroll{overflow:auto}
  table{width:100%;border-collapse:collapse;font-size:13px}
  th,td{text-align:right;padding:6px 9px;border-bottom:1px solid var(--grid);
    font-variant-numeric:tabular-nums;white-space:nowrap}
  th:first-child,td:first-child{text-align:left}
  th{color:var(--muted);font-weight:600;position:sticky;top:0;background:var(--surface)}
  tbody tr:last-child{border-top:2px solid var(--border)}
  tbody tr:last-child td{color:var(--ink);font-weight:600}
  .muted{color:var(--muted)}
  .note{color:var(--muted);font-size:12px;margin-top:8px}
</style>
</head>
<body>
<div class="wrap">
  <h1>CA_Benchmark — Run comparison</h1>
  <div class="sub">__SUB__</div>
  <div class="card"><h2>Overall metrics per run</h2><div class="scroll">__GENERAL__</div></div>
  <div class="card"><h2>Success rate by family × run</h2><div class="scroll">__FAMILY__</div>
    <p class="note">Cell = successes/executions of the family in that run; color from red (0%) to green (100%).</p></div>
  <div class="card"><h2>Success rate by category × run</h2><div class="scroll">__CATEGORY__</div></div>
</div>
</body>
</html>
"""


def _median(xs):
    if not xs:
        return None
    s = sorted(xs)
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def _int(x):
    return "{:,}".format(int(x)).replace(",", ".")


def _run_label(run):
    m = re.match(r"(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})", run)
    return "%s/%s %s:%s" % (m.group(3), m.group(2), m.group(4), m.group(5)) if m else run


def _heat(rate):
    return ("color-mix(in srgb, color-mix(in srgb,var(--good) %d%%,var(--crit)) 22%%, transparent)"
            % round(rate * 100))


def _rate(rows):
    n = len(rows)
    s = sum(1 for r in rows if r["success"])
    return n, s, (s / n if n else 0)


def _general_table(data, runs):
    head = ("<tr><th>Run</th><th>Exec.</th><th>Success</th><th>Avg score</th>"
            "<th>Avg steps</th><th>Inf med/step</th><th>Tokens</th><th>Wall</th></tr>")
    body = []
    for rn in runs:
        rows = [r for r in data if r["run"] == rn]
        n = len(rows)
        inf = [v for r in rows for v in r["inf"]]
        im = _median(inf)
        body.append(
            "<tr><td title='%s'>%s</td><td>%d</td><td>%.1f%%</td><td>%.3f</td>"
            "<td>%.1f</td><td>%s</td><td>%s</td><td>%.0f s</td></tr>" % (
                rn, _run_label(rn), n,
                (_rate(rows)[2]) * 100,
                (sum(r["score"] for r in rows) / n if n else 0),
                (sum(r["steps"] for r in rows) / n if n else 0),
                ("%.2f s" % im) if im is not None else "—",
                _int(sum(r["tin"] + r["tout"] for r in rows)),
                sum(r["wall"] for r in rows)))
    return "<table><thead>%s</thead><tbody>%s</tbody></table>" % (head, "".join(body))


def _success_matrix(keyfield, label, data, runs):
    keys = sorted(set(r[keyfield] for r in data))
    head = "<tr><th>%s</th>%s<th>geral</th></tr>" % (
        label, "".join("<th title='%s'>%s</th>" % (rn, _run_label(rn)) for rn in runs))
    body = []
    for k in keys:
        krows = [r for r in data if r[keyfield] == k]
        tds = []
        for rn in runs:
            n, s, rate = _rate([r for r in krows if r["run"] == rn])
            if not n:
                tds.append("<td class='muted'>—</td>")
            else:
                tds.append("<td style='background:%s' title='%d/%d'>%.0f%%</td>"
                           % (_heat(rate), s, n, rate * 100))
        n, s, rate = _rate(krows)
        tds.append("<td title='%d/%d'>%.0f%%</td>" % (s, n, rate * 100))
        body.append("<tr><td>%s</td>%s</tr>" % (k, "".join(tds)))
    # linha geral (todas as categorias) por rodada
    grow = ["<td>Σ geral</td>"]
    for rn in runs:
        n, s, rate = _rate([r for r in data if r["run"] == rn])
        grow.append("<td title='%d/%d'>%.0f%%</td>" % (s, n, rate * 100))
    n, s, rate = _rate(data)
    grow.append("<td>%.0f%%</td>" % (rate * 100))
    body.append("<tr>%s</tr>" % "".join(grow))
    return "<table><thead>%s</thead><tbody>%s</tbody></table>" % (head, "".join(body))


def build_compare_html(data, runs):
    runs = list(runs)
    sub = "%d runs · %d executions · %d distinct tasks" % (
        len(runs), len(data), len(set(r["task_id"] for r in data)))
    return (COMPARE_TEMPLATE
            .replace("__SUB__", sub)
            .replace("__GENERAL__", _general_table(data, runs))
            .replace("__FAMILY__", _success_matrix("family", "Family", data, runs))
            .replace("__CATEGORY__", _success_matrix("group", "Category", data, runs)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="latest", help="latest | all | <dir>")
    ap.add_argument("--out", default="")
    ap.add_argument("--compare", action="store_true",
                    help="simple page comparing the runs (uses all by default)")
    cfg = ap.parse_args()
    run = "all" if (cfg.compare and cfg.run == "latest") else cfg.run
    rows, runs = load_results(run)
    if not rows:
        print("No results.json found. Run the orchestrator first.", file=sys.stderr)
        sys.exit(1)
    data = enrich(rows, load_task_index())
    if cfg.compare:
        html = build_compare_html(data, runs)
        out = cfg.out or os.path.join(ROOT, "results", "report_comparison.html")
    else:
        html = (TEMPLATE
                .replace("__DATA__", json.dumps(data, ensure_ascii=False))
                .replace("__META__", json.dumps({"runs": runs}, ensure_ascii=False)))
        out = cfg.out or os.path.join(ROOT, "results", "report.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"{len(data)} executions from {len(runs)} run(s) -> {out}")


if __name__ == "__main__":
    main()
