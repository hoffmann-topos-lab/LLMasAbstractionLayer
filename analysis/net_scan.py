#!/usr/bin/env python3
"""Scan task CONTENT (instructions, gold, setup, checkers) of the in-scope
sources for anything that would need the network at setup/eval/solve time."""
import os, re, json, glob, sys

SRC = "/Users/hugohoffmann/Desktop/Projetos e Pesquisa/LLMsAsAbstractLayer/CA_Benchmark/sources"
NET = re.compile(r"\b(curl|wget|apt-get|apt |pip install|pip3 install|git clone|ftp|netcat|\bnc\b|ssh |scp |https?://)", re.I)
# allow-list hosts/words that are harmless (localhost loopback, example strings)
def flag(label, text):
    if not text: return
    for m in NET.finditer(text):
        ctx = text[max(0, m.start()-30):m.start()+40].replace("\n", " ")
        print(f"  [{label}] ...{ctx}...")

print("### INTERCODE-BASH (nl2bash_fs_*.json: query+gold) ###")
ic_hits = 0
for f in sorted(glob.glob(os.path.join(SRC, "intercode/data/nl2bash/nl2bash_fs_*.json"))):
    data = json.load(open(f))
    for i, t in enumerate(data):
        for k in ("query", "gold"):
            v = t.get(k)
            vs = v if isinstance(v, str) else " ".join(v) if isinstance(v, list) else ""
            if NET.search(vs or ""):
                ic_hits += 1
                flag(f"{os.path.basename(f)}#{i}:{k}", vs)
print(f"  total intercode hits: {ic_hits}")

print("\n### AGENTBENCH-OS (data/1..7: description/start/init + referenced scripts) ###")
ab_hits = 0
for f in glob.glob(os.path.join(SRC, "agentbench/data/os_interaction/data/*/*.json")):
    try: data = json.load(open(f))
    except Exception: continue
    if not isinstance(data, list): data = [data]
    for i, t in enumerate(data):
        if not isinstance(t, dict): continue
        desc = t.get("description", "")
        start = t.get("start", "")
        init = ""
        cr = t.get("create", {})
        if isinstance(cr, dict):
            ini = cr.get("init", {})
            if isinstance(ini, dict): init = ini.get("code", "")
        for k, v in (("description", desc), ("start", start), ("init", init)):
            vs = v if isinstance(v, str) else json.dumps(v)
            if NET.search(vs or ""):
                ab_hits += 1
                flag(f"{os.path.relpath(f, SRC)}#{i}:{k}", vs)
# referenced shell/python scripts in scripts/*/init and /check
for f in glob.glob(os.path.join(SRC, "agentbench/data/os_interaction/scripts/*/init/*.sh")):
    txt = open(f, errors="replace").read()
    if NET.search(txt):
        ab_hits += 1
        flag(f"{os.path.relpath(f, SRC)}", txt)
print(f"  total agentbench hits: {ab_hits}")
