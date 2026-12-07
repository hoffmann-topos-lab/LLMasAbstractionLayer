#!/usr/bin/env python3
"""
build_tasks.py  —  Padroniza as tarefas das fontes (InterCode-Bash,
AgentBench-OS) + as tarefas próprias num formato único: CA_Benchmark/tasks/tasks.jsonl

Cada linha é uma tarefa com o schema descrito em SCHEMA_DOC. A chave `source`
indica a origem. Nada é executado das fontes; só leitura de dados.
"""
import os, re, json, glob, sys, collections

HERE = os.path.dirname(os.path.abspath(__file__))        # .../CA_Benchmark3/tasks
ROOT = os.path.dirname(HERE)                             # .../CA_Benchmark3
# sources/ e custom/ ficam na RAIZ do repo; a saída tasks.jsonl fica em tasks/ (= HERE).
# (fallback p/ um layout antigo onde estariam sob tasks/, mantendo retrocompat.)
SRC = os.path.join(ROOT, "sources") if os.path.isdir(os.path.join(ROOT, "sources")) else os.path.join(HERE, "sources")
CUSTOM = os.path.join(ROOT, "custom") if os.path.isdir(os.path.join(ROOT, "custom")) else os.path.join(HERE, "custom")
OUT_DIR = HERE
OUT = os.path.join(OUT_DIR, "tasks.jsonl")
# Lista de poda: ids descartados do build completo p/ reproduzir o corpus curado (544 -> 290).
# O build lê das fontes SEM mutá-las; a curadoria vive aqui, versionada e reaplicável.
# Rode com --full / --include-pruned para ignorar a poda e emitir o corpus completo.
PRUNED_FILE = os.path.join(HERE, "pruned_ids.txt")

sys.path.insert(0, os.path.join(ROOT, "harness"))
import scoring  # passos_min (passo 7) derivado do gold, consciente de shell

SCHEMA_DOC = """
Campos por tarefa:
  id              : str  único, prefixado pela fonte
  source          : "intercode_bash" | "agentbench_os" | "custom_*"
  source_ref      : dict identificadores originais
  instruction     : str  objetivo em NL mostrado ao agente
  image_hint      : str  ambiente original (default/packages/ubuntu/alpine-bash) — roda na nossa imagem única
  setup           : [ {lang, code} ]  comandos rodados ANTES do agente (estado inicial)
  start           : {lang, code} | null  processo de start (pode ser background)
  answer_required : bool  se a tarefa espera uma resposta textual (match / Q&A)
  checker         : dict  despacho por .type (ver abaixo)
  gold            : str | [str] | null  solução de referência (debug; InterCode usa no reward)
  category        : [str]  labels / skill_list
  max_steps       : int
  min_steps       : int | null  nº de comandos do gold (passo 7, consciente de shell); null = sem gold.
                    Usado na nota: efficiency = 0.4*min(1, min_steps/passos_usados).

checker.type:
  intercode_reward : {fs:int, gold:str|[str]}  graduado (diff FS + md5 + TF-IDF), 2 containers
  agentbench_match : {answer:str, strip:bool} | {regex:str}             binário
  script_check     : checker de ESTADO unificado (funde o antigo agentbench_check), binário exit0:
                     {script:str} (bash único, custom) | {scripts:[null|{lang,code}], example:{lang,code}|null} (cadeia argv/QA)
"""

NET_DL = re.compile(r"\b(curl|wget)\b[^\n]*https?://", re.I)


def load_script_obj(obj, script_root):
    """Replica intercode/agentbench load_script: str=bash inline; dict com file=lê conteúdo; dict com code=inline."""
    if obj is None:
        return None
    if isinstance(obj, str):
        return {"lang": "bash", "code": obj}
    lang = obj.get("language", "bash")
    if "file" in obj:
        p = os.path.join(script_root, obj["file"])
        with open(p, encoding="utf-8") as f:
            return {"lang": lang, "code": f.read()}
    if "code" in obj:
        return {"lang": lang, "code": obj["code"]}
    return None


# ----------------------------------------------------------------------------
def build_intercode(emit):
    n, dropped = 0, []
    for f in sorted(glob.glob(os.path.join(SRC, "intercode/data/nl2bash/nl2bash_fs_*.json"))):
        fs = int(re.search(r"fs_(\d)", f).group(1))
        setup_script_path = os.path.join(SRC, f"intercode/docker/bash_scripts/setup_nl2b_fs_{fs}.sh")
        setup_code = ""
        if os.path.exists(setup_script_path):
            with open(setup_script_path, encoding="utf-8") as sf:
                setup_code = sf.read()
        data = json.load(open(f, encoding="utf-8"))
        for i, t in enumerate(data):
            query, gold = t.get("query"), t.get("gold")
            if not query or gold is None:
                continue
            gold_str = gold if isinstance(gold, str) else " ; ".join(gold)
            if NET_DL.search(gold_str) or NET_DL.search(query):
                dropped.append(f"fs{fs}#{i}: {gold_str[:60]}")
                continue
            emit({
                "id": f"intercode_bash/fs{fs}/{i:03d}",
                "source": "intercode_bash",
                "source_ref": {"file": os.path.relpath(f, SRC), "index": i, "fs": fs},
                "instruction": query,
                "image_hint": "alpine-bash",
                # setup: materializa o FS da fs e inicia o git (reward usa diff git)
                "setup": [
                    {"lang": "bash", "code": setup_code},
                    {"lang": "bash", "code": "cd / && git init -q && git add -A && git commit -q -m init || true"},
                ] if setup_code else [],
                "start": None,
                "answer_required": False,
                "checker": {"type": "intercode_reward", "fs": fs, "gold": gold},
                "gold": gold,
                "category": [],
                "max_steps": 20,
            })
            n += 1
    return n, dropped


# ----------------------------------------------------------------------------
def build_agentbench(emit):
    """Carrega o set os-std (data/1..7) como o configs/tasks/os.yaml define."""
    n = 0
    for grp in range(1, 8):
        script_root = os.path.join(SRC, f"agentbench/data/os_interaction/scripts/{grp}")
        for f in sorted(glob.glob(os.path.join(SRC, f"agentbench/data/os_interaction/data/{grp}/*.json"))):
            if "backup" in os.path.basename(f):
                continue
            data = json.load(open(f, encoding="utf-8"))
            if not isinstance(data, list):
                data = [data]
            for i, t in enumerate(data):
                if not isinstance(t, dict) or "description" not in t or "evaluation" not in t:
                    continue
                create = t.get("create", {}) or {}
                if not isinstance(create, dict):  # alguns tasks têm create malformado (lista) — artefato; ignora
                    create = {}
                image_hint = create.get("local", "default")
                # setup (init pode ser code inline, file, ou lista)
                setup = []
                init = create.get("init")
                if init is not None:
                    inits = init if isinstance(init, list) else [init]
                    for obj in inits:
                        s = load_script_obj(obj, script_root)
                        if s:
                            setup.append(s)
                start = load_script_obj(t.get("start"), script_root) if "start" in t else None
                ev = t["evaluation"]
                answer_required = False
                if "match" in ev:
                    m = ev["match"]
                    checker = ({"type": "agentbench_match", "answer": m, "strip": True}
                               if isinstance(m, str) else {"type": "agentbench_match", **m})
                    answer_required = True
                elif "check" in ev:
                    chk = ev["check"]
                    chk = chk if isinstance(chk, list) else [chk]
                    scripts = [load_script_obj(o, script_root) for o in chk]
                    example = load_script_obj(ev.get("example"), script_root) if "example" in ev else None
                    checker = {"type": "script_check", "scripts": scripts, "example": example}
                    answer_required = any(s is None for s in scripts)  # null usa example => Q&A
                else:
                    continue
                emit({
                    "id": f"agentbench_os/std-{grp:03d}/{os.path.splitext(os.path.basename(f))[0]}-{i:02d}",
                    "source": "agentbench_os",
                    "source_ref": {"file": os.path.relpath(f, SRC), "index": i, "group": grp},
                    "instruction": t["description"],
                    "image_hint": image_hint,
                    "setup": setup,
                    "start": start,
                    "answer_required": answer_required,
                    "checker": checker,
                    "gold": None,
                    "category": t.get("labels", []),
                    "max_steps": 20,
                })
                n += 1
    return n, []


# ----------------------------------------------------------------------------
def build_custom(emit):
    """Mescla as tarefas próprias (custom/*.jsonl), já no schema único."""
    n = 0
    if not os.path.isdir(CUSTOM):
        return n, []
    req = ("id", "source", "instruction", "checker")
    for f in sorted(glob.glob(os.path.join(CUSTOM, "*.jsonl"))):
        for ln, line in enumerate(open(f, encoding="utf-8"), 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            t = json.loads(line)
            missing = [k for k in req if not t.get(k)]
            if missing:
                raise ValueError(f"{os.path.basename(f)}:{ln} missing {missing}")
            t.setdefault("source_ref", {"file": os.path.basename(f), "line": ln})
            t.setdefault("image_hint", "ubuntu")
            t.setdefault("setup", [])
            t.setdefault("start", None)
            t.setdefault("answer_required", False)
            t.setdefault("gold", None)
            t.setdefault("category", [])
            t.setdefault("max_steps", 20)
            emit(t)
            n += 1
    return n, []


def load_pruned():
    """Lê pruned_ids.txt (um id por linha; '#' comenta; linhas em branco ignoradas)."""
    ids = set()
    if os.path.exists(PRUNED_FILE):
        with open(PRUNED_FILE, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    ids.add(line)
    return ids


def phase_of(source):
    """Agrupa a fonte na fase do build (custom_* -> 'custom')."""
    return "custom" if source.startswith("custom") else source


def main():
    apply_prune = not ({"--full", "--include-pruned"} & set(sys.argv[1:]))
    pruned_ids = load_pruned() if apply_prune else set()
    os.makedirs(OUT_DIR, exist_ok=True)
    counts = {}                           # candidatas por fase (antes da poda)
    written = collections.Counter()       # emitidas por fase (depois da poda)
    pruned_by_phase = collections.Counter()
    pruned_hit = set()                    # ids da lista que realmente apareceram
    all_dropped = {}
    with open(OUT, "w", encoding="utf-8") as out:
        def emit(task):
            if task["id"] in pruned_ids:  # poda: id na lista -> não entra no corpus
                pruned_hit.add(task["id"])
                pruned_by_phase[phase_of(task["source"])] += 1
                return
            # passos_min (passo 7): nº de comandos do gold; null quando não há gold
            task.setdefault("min_steps", scoring.gold_min_steps(task.get("gold")))
            out.write(json.dumps(task, ensure_ascii=False) + "\n")
            written[phase_of(task["source"])] += 1
        for name, fn in (("intercode_bash", build_intercode),
                         ("agentbench_os", build_agentbench),
                         ("custom", build_custom)):
            n, dropped = fn(emit)
            counts[name] = n
            if dropped:
                all_dropped[name] = dropped
    # README do schema
    with open(os.path.join(OUT_DIR, "SCHEMA.md"), "w", encoding="utf-8") as f:
        f.write("# Schema das tarefas (tasks.jsonl)\n" + SCHEMA_DOC)

    print("=== COUNTS ===" + ("" if apply_prune else "   (--full: SEM poda)"))
    print(f"  {'fase':16s} {'candidatas':>10s} {'podadas':>8s} {'escritas':>9s}")
    for k in counts:
        print(f"  {k:16s} {counts[k]:>10d} {pruned_by_phase[k]:>8d} {written[k]:>9d}")
    print(f"  {'TOTAL':16s} {sum(counts.values()):>10d} {sum(pruned_by_phase.values()):>8d} {sum(written.values()):>9d}")
    if apply_prune:
        stale = pruned_ids - pruned_hit
        print(f"\n[poda] {PRUNED_FILE}: {len(pruned_ids)} ids, {len(pruned_hit)} aplicados.")
        if stale:
            print(f"[poda] AVISO: {len(stale)} id(s) na lista nunca apareceram no build (desatualizados?):")
            for s in sorted(stale):
                print(f"         - {s}")
    if all_dropped:
        print("\n=== DROPPED (net-download, antes da poda) ===")
        for k, lst in all_dropped.items():
            for d in lst:
                print(f"  [{k}] {d}")
    print(f"\nWritten: {OUT}")


if __name__ == "__main__":
    main()
