#!/usr/bin/env python3
"""Archive de soluções POR TAREFA (memória 1-para-1, sem classificação).

Desenho:
  - lookup por `task_id` (não por classe; o esquema de classes está de lado por ora).
  - CACHE HIT: se já existe uma tentativa CORRETA (success) p/ ESTA tarefa, o orquestrador
    REPLICA a solução salva (executa os comandos / submete a resposta) e vai direto ao
    checker — o modelo NÃO é chamado (zero inferência).
  - CACHE MISS (depende de --archive-mode):
      task  (default): injeta as N tentativas ERRADAS mais recentes da PRÓPRIA tarefa ("o que não fazer");
      category       : injeta soluções CORRETAS de OUTRAS tarefas da MESMA categoria (classify_tasks);
      tfidf          : injeta as soluções CORRETAS das 3 tarefas MAIS SIMILARES (vizinhos por TF-IDF
                       sobre o enunciado). A moldura de cada caso é reforçada no system prompt.

O archive é CONGELADO durante a avaliação de uma geração. Há dois regimes:
  - externo/clássico (`build`): construído offline dos runs em `results/` — todas as tentativas
    distintas de cada tarefa (com filtro de duplicatas);
  - geracional (`fold_generation`, ver orchestrator.py): archive PERSISTENTE de CAMPEÕES — uma
    entrada por tarefa (a melhor tentativa conhecida, certa ou errada), que só é trocada por
    outra de nota ESTRITAMENTE maior. Atualizado ao fim de cada geração com as tentativas dela,
    nunca reconstruído do zero. O histórico completo fica em `results/`, não aqui.

Entrada (uma por tentativa DISTINTA, em `archive/entries.jsonl`):
  {"task_id","source","category","answer_required","score","success",
   "action":[cmd,...], "answer":<str|None>, "note", "cmds_from","lossy","run","rep","model",
   "trace":[{"cmd","exit","output","thought"},...],  # passo a passo: saída do comando + raciocínio
   "final_thought":<str|None>,   # raciocínio do turno que emitiu answer/finish
   "steps":<int>,                # nº de comandos executados (o mesmo usado na nota)
   "nudges":<int>,               # nº de cutucadas (formato inválido / estagnação / finish em QA)
   "status":"completed|limit|stalled|error",
   "partial_detail":{...}|None,  # só no erro: quais comandos do gold surtiram efeito
   "n_seen":<int>}               # quantas tentativas idênticas esta entrada representa

Filtro de duplicatas (build): tentativas IGUAIS da mesma tarefa — mesmo veredito, mesma sequência
de comandos e mesma resposta — viram UMA entrada (a não-lossy, de maior nota, mais recente), com
`n_seen` = quantas vezes apareceu. `build --keep-duplicates` desliga.

`trace[i].output/thought`, `final_thought` e `nudges` só existem p/ runs gravados a partir desta
versão do orquestrador (o traj antigo não tem `thought`; runs reconstruídos do log não têm saída).

Uso:
  python harness/archive.py build                 # (re)constrói de results/ -> archive/entries.jsonl
  python harness/archive.py build --results results --out archive --tasks tasks/tasks.jsonl
  python harness/archive.py stats --out archive   # quantas tarefas já têm solução / só falhas
"""
import os
import re
import sys
import json
import glob
import math
import argparse
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DEFAULT_ARCHIVE = os.path.join(ROOT, "archive")
DEFAULT_RESULTS = os.path.join(ROOT, "results")
DEFAULT_TASKS = os.path.join(ROOT, "tasks", "tasks.jsonl")
ENTRIES_FILE = "entries.jsonl"
RESULTS_FILE = "results.json"            # summary/: tentativas de cada geração


def rep_dirname(rep):
    """Diretório de uma tentativa: rep<G>."""
    return f"rep{rep}"

# --- bloco de FALHAS da própria tarefa (modo 'task'): dica curta, cortada ---
_MAX_CMDS = 6       # nº de comandos mostrados por entrada de tentativa errada
_MAX_CMD_CHARS = 120  # corte por comando
_MAX_LINE_CHARS = 240  # corte da linha renderizada inteira
# --- bloco de SOLUÇÕES CORRETAS de outras tarefas (modos 'category'/'tfidf') ---
# A cadeia de comandos vai COMPLETA (sem teto de nº de comandos nem corte por comando).
_MAX_INSTR_CHARS = 1200       # enunciado da tarefa-fonte (o maior do corpus tem ~1000: vai inteiro)
_MAX_THOUGHT_PROMPT_CHARS = 2000  # raciocínio por passo nos exemplos (= o que é gravado: inteiro)
_MAX_OUT_CHARS = 2000     # corte da saída de cada comando guardada no archive (= corte do traj)
_MAX_THOUGHT_CHARS = 2000  # corte do raciocínio guardado por passo

# classificador de tarefas (analysis/classify_tasks.py) — chave do archive "por categoria".
# Import preguiçoso e tolerante: se faltar, o modo por categoria degrada p/ sem exemplos.
sys.path.insert(0, os.path.join(ROOT, "analysis"))
try:
    from classify_tasks import classify as _classify_task
except Exception:  # pragma: no cover
    _classify_task = None

_CAT_CACHE = {}    # task_id -> categoria (classificação memoizada nesta sessão)
_TASK_INFO = None  # task_id -> {"category","instruction"} (índice preguiçoso de tasks.jsonl)


def category_of(task):
    """Categoria temática da tarefa via classify_tasks (a chave do archive 'por categoria')."""
    tid = task.get("id")
    if tid in _CAT_CACHE:
        return _CAT_CACHE[tid]
    cat = "Outros"
    if _classify_task is not None:
        try:
            cat = _classify_task(task)
        except Exception:
            cat = "Outros"
    _CAT_CACHE[tid] = cat
    return cat


def _task_info(tasks_path=DEFAULT_TASKS):
    """Índice preguiçoso task_id -> {categoria, instrução} lido de tasks.jsonl. Fallback de
    categoria p/ archives antigos (sem o campo `category` nas entradas) e fonte do enunciado
    da tarefa-exemplo mostrado no bloco de exemplos."""
    global _TASK_INFO
    if _TASK_INFO is None:
        _TASK_INFO = {}
        try:
            for line in open(tasks_path, encoding="utf-8"):
                t = json.loads(line)
                _TASK_INFO[t["id"]] = {"category": category_of(t),
                                       "instruction": t.get("instruction", "")}
        except Exception:
            _TASK_INFO = {}
    return _TASK_INFO


def _entry_category(e):
    """Categoria de uma entrada: a pré-computada no build, ou (fallback) via tasks.jsonl."""
    c = e.get("category")
    if c:
        return c
    info = _task_info().get(e.get("task_id"))
    return info["category"] if info else None


# ----------------------------------------------------------------- utils (traj/log)
_SCAFFOLD = re.compile(r"^\s*(thought|action input|action|observation|answer)\s*:", re.I)


def _clean_cmds(cmds):
    """Descarta 'comandos' que na verdade são scaffolding ReAct mal-parseado por modelos
    fracos (ex.: 'Thought: ...') — ruído inútil como dica. Cobre traj e log."""
    return [c for c in cmds if c and c.strip() and not _SCAFFOLD.match(c)]


def _traj_path(run_dir, model, source, task_id, rep):
    """Onde o orquestrador grava o traj.jsonl (ver run_task em orchestrator.py)."""
    return os.path.join(run_dir, model, source, task_id.replace("/", "_"),
                        rep_dirname(rep), "traj.jsonl")


def _find_traj(run_dir, model, source, task_id, rep):
    """Acha o traj.jsonl ao vivo. Tenta o caminho exato; se não existir, localiza por glob —
    o dir do modelo é o único componente desconhecido e pode vir MUTILADO (ex.: ':'/'.' trocados
    quando os results são copiados entre SOs, Linux -> macOS). Sem isso o build não enxerga os
    trajs ao vivo (completos) e cai no debug.log (lossy), inviabilizando o replay das soluções."""
    exact = _traj_path(run_dir, model, source, task_id, rep)
    if os.path.exists(exact):
        return exact
    hits = glob.glob(os.path.join(run_dir, "*", source, task_id.replace("/", "_"),
                                  rep_dirname(rep), "traj.jsonl"))
    return hits[0] if hits else exact


def _cut(s, n):
    return s if s is None else str(s)[:n]


def _parse_traj_full(path):
    """Tudo o que o archive aproveita de um traj.jsonl:
      trace         -> [{"cmd","exit","output","thought"}] (um por comando executado);
      answer        -> resposta final (ou None);
      final_thought -> raciocínio do turno que emitiu answer/finish;
      nudges        -> nº de cutucadas;
      from_log      -> True se o traj foi RECONSTRUÍDO do debug.log (lossy) e não gravado ao vivo.
    Tolera arquivo pela metade (tarefa interrompida numa queda)."""
    out = {"trace": [], "answer": None, "final_thought": None, "nudges": 0, "from_log": False}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    break  # última linha truncada
                if rec.get("from_log"):
                    out["from_log"] = True
                if "command" in rec:
                    out["trace"].append({"cmd": rec["command"], "exit": rec.get("exit_code"),
                                         "output": _cut(rec.get("output"), _MAX_OUT_CHARS),
                                         "thought": _cut(rec.get("thought"), _MAX_THOUGHT_CHARS)})
                elif "nudge" in rec:
                    out["nudges"] += 1
                if rec.get("action") in ("answer", "finish"):
                    out["answer"] = rec.get("answer")
                    out["final_thought"] = _cut(rec.get("thought"), _MAX_THOUGHT_CHARS)
    except FileNotFoundError:
        pass
    return out


def _parse_traj(path):
    """(lista_de_comandos, answer_final, from_log) a partir de um traj.jsonl. Tolera
    arquivo pela metade (tarefa interrompida numa queda). `from_log` é True se o traj foi
    RECONSTRUÍDO do debug.log (comandos truncados em ~70 chars) em vez de gravado ao vivo."""
    cmds, answer, from_log = [], None, False
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    break  # última linha truncada
                if rec.get("from_log"):
                    from_log = True
                if "command" in rec:
                    cmds.append(rec["command"])
                if rec.get("action") in ("answer", "finish"):
                    answer = rec.get("answer")
    except FileNotFoundError:
        pass
    return cmds, answer, from_log


_LOG_HEADER = re.compile(r"\]\s+(\S+)\s+\(rep\s+(\d+)\)\s+::")
_LOG_HEADER_EVO = re.compile(r"\]\s+\S+\s+\(rep\s+\d+\s+evo:")   # tentativa do passo evolutivo
_LOG_CMD = re.compile(r"step\s+\d+:\s+cmd\s+\(exit=(-?\d+),[^)]*\)\s+::\s+(.*)$")
_LOG_ACT = re.compile(r"step\s+\d+:\s+(answer|finish)\b(?:\s+->\s+(.*))?$")


def _unquote(s):
    s = s.strip()
    if s[:1] in "'\"":
        s = s[1:]
    if s[-1:] in "'\"":
        s = s[:-1]
    return s


def _parse_debug_log(path):
    """Reconstrói, por (task_id, rep), os passos (comando + exit), a resposta e a ação
    final a partir do debug.log/run.log de um run.
    ATENÇÃO: o log grava cada comando cortado em ~70 chars (cmd[:70] no orquestrador),
    então o que sai daqui é LOSSY — serve de 'o que evitar', não p/ copiar/replicar."""
    actions = {}
    cur = None
    try:
        f = open(path, encoding="utf-8")
    except FileNotFoundError:
        return actions
    with f:
        for line in f:
            mh = _LOG_HEADER.search(line)
            if mh:
                cur = (mh.group(1), int(mh.group(2)))
                actions.setdefault(cur, {"steps": [], "answer": None, "final": None})
                continue
            if _LOG_HEADER_EVO.search(line):
                cur = None   # passos da tentativa evolutiva não contam p/ a tentativa normal
                continue
            if cur is None:
                continue
            mc = _LOG_CMD.search(line)
            if mc:
                actions[cur]["steps"].append({"cmd": mc.group(2).rstrip(), "exit": int(mc.group(1))})
                continue
            ma = _LOG_ACT.search(line)
            if ma:
                actions[cur]["final"] = ma.group(1)  # "answer" | "finish"
                if ma.group(1) == "answer" and ma.group(2):
                    actions[cur]["answer"] = _unquote(ma.group(2))
    return actions


def _clean_steps(steps):
    """Remove passos de scaffolding ReAct mal-parseado (ex.: 'Thought: ...')."""
    return [s for s in steps if s.get("cmd", "").strip() and not _SCAFFOLD.match(s["cmd"])]


def _traj_records_from_log(steps, answer, final):
    """Monta os registros do traj.jsonl a partir do que foi colhido do log.
    Vários comandos -> UM registro com os comandos concatenados por ' & '. Todo registro
    leva `from_log: true` (e portanto `lossy` no build)."""
    steps = _clean_steps(steps)
    cmds = [s["cmd"] for s in steps]
    recs = []
    if len(cmds) == 1:
        recs.append({"step": 0, "command": cmds[0], "exit_code": steps[0].get("exit"),
                     "from_log": True})
    elif len(cmds) > 1:
        recs.append({"step": 0, "command": " & ".join(cmds), "exit_code": None,
                     "joined_commands": len(cmds), "from_log": True})
    recs.append({"step": len(recs), "action": final or "finish", "answer": answer,
                 "from_log": True})
    return recs


# ----------------------------------------------------------------- entrada do archive
def _entry_from_result(e, t, run_dir, run_id, model, log_cache=None):
    """Converte UMA tentativa (registro de summary/results.json) na entrada do archive, lendo o
    traj.jsonl dela. `log_cache` (dict) guarda o debug.log parseado p/ o fallback de runs antigos
    sem traj."""
    tid = t["id"]
    rep = int(e.get("repetition", 0))
    src = e.get("source", t["source"])
    traj_file = _find_traj(run_dir, model, src, tid, rep)
    tr = _parse_traj_full(traj_file)
    trace, traj_ans, lossy = tr["trace"], tr["answer"], tr["from_log"]
    cmds_from = "traj" if os.path.exists(traj_file) else "none"
    if not trace and not os.path.exists(traj_file) and log_cache is not None:
        if "v" not in log_cache:
            log_cache["v"] = _parse_debug_log(os.path.join(run_dir, "debug.log"))
        la = log_cache["v"].get((tid, rep))
        if la and la["steps"]:
            trace = [{"cmd": s["cmd"], "exit": s.get("exit"), "output": None,
                      "thought": None} for s in la["steps"]]
            cmds_from, lossy = "log", True
        if traj_ans is None and la:
            traj_ans = la.get("answer")
    trace = _clean_steps(trace)        # tira scaffolding ReAct executado como comando
    cmds = [s["cmd"] for s in trace]   # `action` e `trace` ficam sempre alinhados
    answer = e.get("answer")
    if answer is None:
        answer = traj_ans
    entry = {
        "task_id": tid,
        "source": src,
        "category": category_of(t),   # tema p/ o archive "por categoria"
        "answer_required": bool(t.get("answer_required")),
        "score": float(e.get("score", 0.0)),
        "success": bool(e.get("success", False)),
        "action": cmds,
        "answer": answer,
        "note": (e.get("checker_detail") or "")[:160],
        "cmds_from": cmds_from,
        "lossy": lossy,
        "run": run_id,
        "rep": rep,
        "model": model,
        "trace": trace,
        "final_thought": tr["final_thought"],
        "steps": int(e["steps"]) if e.get("steps") is not None else len(trace),
        "nudges": tr["nudges"],
        "status": e.get("status"),
        "partial_detail": (e.get("scoring") or {}).get("partial_detail"),
        "n_seen": 1,
    }
    return entry


# ----------------------------------------------------------------- filtro de duplicatas
def _norm_ws(s):
    return " ".join(str(s).split())


def _has_thought(e):
    """A entrada guarda algum raciocínio do modelo (por passo ou no turno final)?"""
    return bool(e.get("final_thought")) or any(s.get("thought") for s in (e.get("trace") or []))


def _dedup_key(e):
    """Duas tentativas são IGUAIS se, na mesma tarefa, deram o mesmo veredito com a mesma
    sequência de comandos e a mesma resposta (espaços em branco normalizados). O veredito entra
    na chave p/ não esconder uma tarefa não-determinística (mesma ação, resultado diferente)."""
    ans = e.get("answer")
    return (e.get("task_id"), bool(e.get("success")),
            tuple(_norm_ws(c) for c in (e.get("action") or [])),
            None if ans is None else _norm_ws(ans))


def _dedup_entries(entries):
    """Uma entrada por tentativa distinta. Representante do grupo: a não-lossy (replicável), de
    maior nota, mais recente. `n_seen` guarda o tamanho do grupo. Preserva a ordem de 1ª aparição."""
    def pref(e):
        # `_has_thought` antes da recência: o replay de um acerto (ReplayAgent, sem LLM) gera uma
        # tentativa idêntica e mais nova, porém SEM raciocínio — ela não pode apagar o original.
        return (not e.get("lossy"), float(e.get("score", 0.0)), _has_thought(e), _recency_key(e))

    best, seen, order = {}, Counter(), []
    for e in entries:
        k = _dedup_key(e)
        seen[k] += 1
        if k not in best:
            best[k] = e
            order.append(k)
        elif pref(e) > pref(best[k]):
            best[k] = e
    return [dict(best[k], n_seen=seen[k]) for k in order]


# ----------------------------------------------------------------- build
def build(tasks_path=DEFAULT_TASKS, out_dir=DEFAULT_ARCHIVE, run_dirs=None, rep_below=None,
          results_root=DEFAULT_RESULTS, dedup=True):
    """Varre os runs e escreve archive/entries.jsonl (tentativas DISTINTAS, por task_id).
    Idempotente: reconstrói o archive inteiro do zero a cada chamada.

    dedup: filtra tentativas iguais (ver _dedup_entries); False guarda todas (`n_seen`=1).

    run_dirs: se dado, varre SÓ esses diretórios de run (ignora results_root) — usado
      pelo modo geracional p/ um archive restrito à própria sessão.
    rep_below: se dado, inclui só entradas com repetition < rep_below — no modo geracional
      garante que a geração G enxergue apenas as gerações anteriores (0..G-1), nunca ela mesma."""
    tasks = {t["id"]: t for t in (json.loads(l) for l in open(tasks_path, encoding="utf-8"))}

    all_entries = []
    n_runs = 0
    if run_dirs is not None:
        summ_paths = [os.path.join(rd, "summary", "results.json") for rd in run_dirs]
    else:
        summ_paths = sorted(glob.glob(os.path.join(results_root, "*", "summary", "results.json")))
    for summ in summ_paths:
        if not os.path.exists(summ):
            continue
        run_dir = os.path.dirname(os.path.dirname(summ))
        run_id = os.path.basename(run_dir)
        meta_path = os.path.join(run_dir, "summary", "meta.json")
        model = "unknown"
        if os.path.exists(meta_path):
            try:
                model = json.load(open(meta_path, encoding="utf-8")).get("model", "unknown")
            except Exception:
                pass
        try:
            results = json.load(open(summ, encoding="utf-8"))
        except Exception:
            continue
        n_runs += 1
        log_cache = {}  # debug.log parseado só sob demanda (quando faltar traj.jsonl)
        for e in results:
            tid = e.get("task_id")
            t = tasks.get(tid)
            if not t:
                continue
            rep = int(e.get("repetition", 0))
            if rep_below is not None and rep >= rep_below:
                continue  # geração atual/futura não entra no archive da geração sendo montada
            all_entries.append(_entry_from_result(e, t, run_dir, run_id, model, log_cache))

    n_attempts = len(all_entries)
    if dedup:
        all_entries = _dedup_entries(all_entries)

    os.makedirs(out_dir, exist_ok=True)
    # limpa jsonls antigos (inclui os arquivos por-classe do formato anterior)
    for old in glob.glob(os.path.join(out_dir, "*.jsonl")):
        os.remove(old)
    with open(os.path.join(out_dir, ENTRIES_FILE), "w", encoding="utf-8") as f:
        for e in all_entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")

    by_task = defaultdict(list)
    for e in all_entries:
        by_task[e["task_id"]].append(e)
    n_solved = sum(1 for es in by_task.values() if any(x["success"] for x in es))
    index = {"n_runs": n_runs, "n_entries": len(all_entries),
             "n_attempts": n_attempts, "n_duplicates_dropped": n_attempts - len(all_entries),
             "n_tasks": len(by_task), "n_tasks_solved": n_solved}
    with open(os.path.join(out_dir, "_index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    return index


# ----------------------------------------------------------------- archive de CAMPEÕES
def read_state(archive_dir):
    """Conteúdo de <archive>/_index.json ({} se não existir)."""
    try:
        return json.load(open(os.path.join(archive_dir, "_index.json"), encoding="utf-8"))
    except Exception:
        return {}


def gen_applied(archive_dir):
    """Última geração cuja atualização de fim-de-geração foi CONCLUÍDA (-1 = nenhuma). É o que
    torna a atualização retomável: se o run cai no meio, a geração é reaplicada no --resume."""
    try:
        return int(read_state(archive_dir).get("gen_applied", -1))
    except (TypeError, ValueError):
        return -1


def _better(new, old):
    """Regra de substituição: só entra quem tem nota ESTRITAMENTE maior que o campeão atual
    (no empate fica o antigo). Acerto (>= 0.6) sempre supera falha (<= 0.5)."""
    return old is None or float(new.get("score", 0.0)) > float(old.get("score", 0.0))


def champions(archive_dir):
    """task_id -> entrada campeã. Num archive de campeões há uma por tarefa; num archive
    'cheio' (build) reduz para a de maior nota (a primeira, no empate)."""
    best = {}
    for e in _load_all(archive_dir):
        tid = e.get("task_id")
        if tid is not None and _better(e, best.get(tid)):
            best[tid] = e
    return best


def _read_results(run_dir):
    """Tentativas de um run: summary/results.json. Se o summary estiver ilegível (queda de
    energia), varre os result.json por tarefa."""
    path = os.path.join(run_dir, "summary", RESULTS_FILE)
    try:
        if os.path.exists(path):
            arr = json.load(open(path, encoding="utf-8"))
            if isinstance(arr, list):
                return arr
    except Exception:
        pass
    out = []
    for p in glob.glob(os.path.join(run_dir, "**", "result.json"), recursive=True):
        try:
            r = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        out.append(r)
    return out


def _write_champions(archive_dir, champs, state):
    """Grava o archive de uma vez (arquivo temporário + rename): uma queda no meio da escrita
    nunca deixa um archive pela metade."""
    os.makedirs(archive_dir, exist_ok=True)
    path = os.path.join(archive_dir, ENTRIES_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for tid in sorted(champs):
            f.write(json.dumps(champs[tid], ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    state = dict(state)
    state.update(mode="champions", n_entries=len(champs), n_tasks=len(champs),
                 n_tasks_solved=sum(1 for e in champs.values() if e.get("success")))
    ipath = os.path.join(archive_dir, "_index.json")
    with open(ipath + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(ipath + ".tmp", ipath)
    _CACHE.clear()
    return state


def fold_generation(archive_dir, run_dir, tasks_path, gen):
    """Incorpora ao archive de campeões as tentativas da geração `gen`. Cada tentativa disputa
    com o campeão da sua tarefa e só o substitui com nota ESTRITAMENTE maior. Idempotente
    (reaplicar não muda nada), o que permite retomar uma atualização interrompida.

    Devolve {"candidates", "accepted", "solved"}: quantas disputaram, quantas viraram campeãs e,
    dessas, quantas resolveram uma tarefa que ainda não tinha solução."""
    tasks = {t["id"]: t for t in (json.loads(l) for l in open(tasks_path, encoding="utf-8"))}
    run_id = os.path.basename(os.path.normpath(run_dir))
    model = "unknown"
    try:
        model = json.load(open(os.path.join(run_dir, "summary", "meta.json"),
                               encoding="utf-8")).get("model", "unknown")
    except Exception:
        pass
    champs = dict(champions(archive_dir))
    stats = {"candidates": 0, "accepted": 0, "solved": 0}
    log_cache = {}
    for e in _read_results(run_dir):
        t = tasks.get(e.get("task_id"))
        if not t or int(e.get("repetition", 0)) != gen:
            continue
        cand = _entry_from_result(e, t, run_dir, run_id, model, log_cache)
        old = champs.get(t["id"])
        stats["candidates"] += 1
        if _better(cand, old):
            stats["accepted"] += 1
            if cand["success"] and not (old and old.get("success")):
                stats["solved"] += 1
            champs[t["id"]] = cand
    state = read_state(archive_dir)
    _write_champions(archive_dir, champs, state)
    return stats


def mark_applied(archive_dir, gen):
    """Marca a atualização de fim-de-geração de `gen` como concluída (ver gen_applied)."""
    champs = dict(champions(archive_dir))
    state = read_state(archive_dir)
    state["gen_applied"] = int(gen)
    _write_champions(archive_dir, champs, state)


# ----------------------------------------------------------------- rebuild traj
def _first_record(path):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    return json.loads(line)
    except Exception:
        pass
    return None


def rebuild_traj(results_root=DEFAULT_RESULTS, tasks_path=DEFAULT_TASKS, overwrite_full=False):
    """Materializa traj.jsonl para runs ANTIGOS a partir do debug.log de cada um, no
    MESMO caminho que o orquestrador usa. Tarefa com >1 comando -> um comando só, unido
    por ' & '. NÃO sobrescreve um traj gravado ao vivo (sem `from_log`), a menos que
    overwrite_full=True."""
    tasks = {t["id"]: t for t in (json.loads(l) for l in open(tasks_path, encoding="utf-8"))}
    written = skipped_full = runs = 0
    for summ in sorted(glob.glob(os.path.join(results_root, "*", "summary", "results.json"))):
        run_dir = os.path.dirname(os.path.dirname(summ))
        meta_path = os.path.join(run_dir, "summary", "meta.json")
        model = "unknown"
        if os.path.exists(meta_path):
            try:
                model = json.load(open(meta_path, encoding="utf-8")).get("model", "unknown")
            except Exception:
                pass
        try:
            results = json.load(open(summ, encoding="utf-8"))
        except Exception:
            continue
        runs += 1
        log_actions = _parse_debug_log(os.path.join(run_dir, "debug.log"))
        for e in results:
            tid = e.get("task_id")
            t = tasks.get(tid)
            if not t:
                continue
            rep = int(e.get("repetition", 0))
            src = e.get("source", t["source"])
            la = log_actions.get((tid, rep), {"steps": [], "answer": None, "final": None})
            answer = e.get("answer")  # summary = resposta INTEIRA (não truncada); prefere-a
            if answer is None:
                answer = la.get("answer")
            recs = _traj_records_from_log(la["steps"], answer, la.get("final"))
            # nada aproveitável (tarefa só com header, sem passo/resposta/ação): não escreve
            if len(recs) == 1 and recs[0].get("answer") is None and (la.get("final") is None):
                continue
            path = _traj_path(run_dir, model, src, tid, rep)
            if os.path.exists(path) and not overwrite_full:
                first = _first_record(path)
                if first is not None and not first.get("from_log"):
                    skipped_full += 1
                    continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            written += 1
    return {"runs": runs, "written": written, "skipped_full": skipped_full}


# ----------------------------------------------------------------- load + lookup
_CACHE = {}


def _load_all(archive_dir):
    """Lê archive/entries.jsonl (com cache por mtime — build reescreve o arquivo a cada
    geração, o que invalida o cache naturalmente)."""
    path = os.path.join(archive_dir, ENTRIES_FILE)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return []
    key = (path, mt)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    _CACHE.clear()
    _CACHE[key] = out
    return out


def _has_content(e):
    return bool(e.get("action")) or (e.get("answer") is not None and str(e.get("answer")).strip() != "")


def _act_len(e):
    return len(e.get("action") or [])


def _recency_key(e):
    """Mais recente = maior (run, rep). run é um id tipo timestamp (ordena lexicograficamente)."""
    return (str(e.get("run", "")), int(e.get("rep", 0)))


def _replayable(e, task):
    """Uma solução correta é replicável sem LLM se dá p/ reconstruir a ação:
    - tarefa de resposta: precisa ter `answer` (é o que o checker compara);
    - tarefa de operação: precisa de comandos COMPLETOS (não-lossy; log truncado não serve)."""
    has_ans = e.get("answer") is not None and str(e.get("answer")).strip() != ""
    has_cmds = bool(e.get("action")) and not e.get("lossy")
    if task.get("answer_required"):
        return has_ans
    return has_cmds


def solution_steps(e, task):
    """Passos p/ o ReplayAgent reproduzir a solução: comandos salvos (se não-lossy) e então
    a resposta (tarefa de QA) ou `finish` (tarefa de operação)."""
    cmds = (e.get("action") or []) if not e.get("lossy") else []
    steps = [("command", c) for c in cmds]
    ans = e.get("answer")
    if task.get("answer_required") and ans is not None and str(ans).strip() != "":
        steps.append(("answer", ans))
    else:
        steps.append(("finish", None))
    return steps


def lookup(task, archive_dir, n_bad=3):
    """Consulta 1-para-1 por task_id. Devolve (solução, falhas):
    - solução: a MELHOR tentativa correta replicável p/ esta tarefa (ou None) — maior score,
      menos comandos, mais recente;
    - falhas: as n_bad tentativas ERRADAS mais recentes desta tarefa (p/ 'o que não fazer')."""
    tid = task.get("id")
    entries = [e for e in _load_all(archive_dir)
               if e.get("task_id") == tid and _has_content(e)]

    succ = [e for e in entries if e.get("success") and _replayable(e, task)]
    succ.sort(key=_recency_key, reverse=True)                       # desempate: mais recente
    succ.sort(key=lambda e: (-float(e.get("score", 0.0)), _act_len(e)))  # estável: score desc, menos cmds
    solution = succ[0] if succ else None

    fails = [e for e in entries if not e.get("success")]
    fails.sort(key=_recency_key, reverse=True)                      # as mais recentes primeiro
    fails = fails[:max(0, n_bad)]
    return solution, fails


# ----------------------------------------------------------------- render (dicas de falha)
def _dedup_consecutive(cmds):
    """Colapsa comandos idênticos consecutivos (modelo fraco em loop) p/ a dica não repetir."""
    out = []
    for c in cmds:
        if not out or out[-1] != c:
            out.append(c)
    return out


def _render(e):
    """Linha curta p/ uma tentativa errada. O sufixo '-> score ...' é SEMPRE preservado."""
    if e.get("answer_required") and e.get("answer") is not None:
        return f"answered {str(e['answer'])!r} -> score {e['score']:.2f}"[:_MAX_LINE_CHARS]
    if e.get("action"):
        cmds = _dedup_consecutive(e["action"])
        shown = [c[:_MAX_CMD_CHARS] for c in cmds[:_MAX_CMDS]]
        tail = " …" if len(cmds) > _MAX_CMDS else ""
        suffix = f"  -> score {e['score']:.2f}" + (" [cmds truncated in log]" if e.get("lossy") else "")
        body = "commands: " + "  &  ".join(shown) + tail
        return body[:max(0, _MAX_LINE_CHARS - len(suffix))] + suffix
    if e.get("answer") is not None:
        return f"answered {str(e['answer'])!r} -> score {e['score']:.2f}"[:_MAX_LINE_CHARS]
    return f"score {e['score']:.2f}"


def format_fail_block(fails):
    """Bloco curto p/ anexar ao prompt do solver no CACHE MISS. Vazio se não houver falhas.
    A moldura ('são tentativas suas que falharam nesta MESMA tarefa') é reforçada no system
    prompt (ver prompts.SYSTEM_*)."""
    if not fails:
        return ""
    lines = ["Your PREVIOUS attempts on THIS EXACT task FAILED (scored low/zero). "
             "Do NOT repeat them — take a different approach:"]
    lines += ["  - " + _render(e) for e in fails]
    return "\n".join(lines)


# --------------------------------------------- archive POR CATEGORIA (exemplos corretos)
def _example_usable(e):
    """Exemplo aproveitável: tem resposta OU comandos completos (não-lossy)."""
    has_ans = e.get("answer") is not None and str(e.get("answer")).strip() != ""
    has_cmds = bool(e.get("action")) and not e.get("lossy")
    return has_ans or has_cmds


def category_examples(task, archive_dir, k=3):
    """Modo 'por categoria' (CACHE MISS): até k soluções CORRETAS de OUTRAS tarefas da MESMA
    categoria (classify_tasks), p/ servir de exemplo a adaptar. Uma por tarefa-fonte
    (diversidade), ordenadas por score↓, menos comandos, mais recente. Exclui a própria tarefa."""
    cat = category_of(task)
    tid = task.get("id")
    ents = [e for e in _load_all(archive_dir)
            if e.get("task_id") != tid and e.get("success")
            and _has_content(e) and _example_usable(e)
            and _entry_category(e) == cat]
    by_task = defaultdict(list)
    for e in ents:
        by_task[e["task_id"]].append(e)
    best = []
    for es in by_task.values():
        es.sort(key=_recency_key, reverse=True)                        # desempate: mais recente
        es.sort(key=lambda e: (-float(e.get("score", 0.0)), _act_len(e)))  # estável: score desc, menos cmds
        best.append(es[0])
    best.sort(key=_recency_key, reverse=True)
    best.sort(key=lambda e: (-float(e.get("score", 0.0)), _act_len(e)))
    return best[:max(0, k)]


def _prompt_steps(e):
    """[(comando, raciocínio|None)] da solução, na ordem. O raciocínio vem do `trace` quando ele
    está alinhado com `action` (entradas novas). Colapsa só repetições consecutivas IDÊNTICAS do
    mesmo comando (ruído de loop); fora isso a cadeia sai completa."""
    cmds = e.get("action") or []
    trace = e.get("trace") or []
    if [s.get("cmd") for s in trace] == cmds:
        pairs = [(s["cmd"], s.get("thought")) for s in trace]
    else:
        pairs = [(c, None) for c in cmds]
    out = []
    for c, th in pairs:
        if not out or out[-1][0] != c:
            out.append((c, th))
    return out


def _fmt_thought(th):
    return _norm_ws(th)[:_MAX_THOUGHT_PROMPT_CHARS] if th and str(th).strip() else None


def _render_solution(e, instruction=None):
    """Um exemplo CORRETO, em várias linhas: enunciado da tarefa-fonte + a cadeia COMPLETA de
    comandos (numerada, sem cortes) + a resposta. Cada passo leva também o RACIOCÍNIO do modelo
    (e o raciocínio final antes da resposta), quando gravado — em tarefas de QA e de operação."""
    pad = "      "
    lines = []
    if instruction:
        lines.append("task: " + _norm_ws(instruction)[:_MAX_INSTR_CHARS])
    has_ans = e.get("answer") is not None and str(e.get("answer")).strip() != ""
    if e.get("action") and not e.get("lossy"):
        lines.append("commands:")
        for i, (cmd, th) in enumerate(_prompt_steps(e), 1):
            num = f"{i}. "
            cont = "\n" + pad + " " * len(num)          # alinha comando multi-linha / raciocínio
            th = _fmt_thought(th)
            body = cmd.strip().replace("\n", cont)
            if th:
                lines.append(f"  {num}reasoning: {th}{cont}command: {body}")
            else:
                lines.append(f"  {num}{body}")
    fth = _fmt_thought(e.get("final_thought"))
    if fth:
        lines.append("final reasoning: " + fth)
    if has_ans:
        lines.append(f"answer: {str(e['answer'])!r}")
    return ("\n" + pad[:4]).join(lines)


# Os dois cabeçalhos COMEÇAM com "Here are CORRECT solutions to OTHER tasks" — esse prefixo é o
# gatilho da moldura reforçada no system prompt (prompts.SYSTEM_*), comum a 'category' e 'tfidf'.
_SOL_HEADER_CATEGORY = (
    "Here are CORRECT solutions to OTHER tasks of the SAME category as this one. "
    "They solve DIFFERENT problems — do NOT copy them verbatim; reuse the approach "
    "(same tools and patterns) with THIS task's own paths and values:")
_SOL_HEADER_TFIDF = (
    "Here are CORRECT solutions to OTHER tasks MOST SIMILAR to this one. "
    "They solve DIFFERENT problems — do NOT copy them verbatim; reuse the approach "
    "(same tools and patterns) with THIS task's own paths and values:")


def _solution_block(examples, header):
    """Renderiza um bloco de exemplos CORRETOS (enunciado curto + solução) sob um cabeçalho.
    Compartilhado pelos modos 'category' e 'tfidf' do CACHE MISS. Vazio se não houver exemplos."""
    if not examples:
        return ""
    info = _task_info()
    lines = [header]
    for e in examples:
        instr = (info.get(e.get("task_id")) or {}).get("instruction")
        lines.append("  - " + _render_solution(e, instr))
    return "\n".join(lines)


def format_solution_block(examples):
    """Bloco p/ o CACHE MISS do modo 'category' (soluções de OUTRAS tarefas da MESMA categoria)."""
    return _solution_block(examples, _SOL_HEADER_CATEGORY)


def format_tfidf_block(examples):
    """Bloco p/ o CACHE MISS do modo 'tfidf' (soluções das tarefas MAIS SIMILARES por TF-IDF)."""
    return _solution_block(examples, _SOL_HEADER_TFIDF)


# ------------------------------------------ archive POR TF-IDF (vizinhos mais próximos)
def _tokenize(s):
    """Mesma tokenização do reward TF-IDF do InterCode (checkers._tfidf_cosine)."""
    return re.findall(r"[A-Za-z0-9_]+", (s or "").lower())


def _tfidf_rank(query, candidates):
    """Rankeia `candidates` [(key, texto)] por similaridade de cosseno TF-IDF ao `query`.
    IDF suave sobre o corpus INTEIRO (query + candidatos): df = nº de docs com o termo,
    idf = ln((1+N)/(1+df)) + 1, vetores normalizados em L2 (aprox. do TfidfVectorizer).
    Devolve [(key, sim), ...] em ordem decrescente de similaridade; descarta sim <= 0."""
    docs = [_tokenize(query)] + [_tokenize(t) for _, t in candidates]
    N = len(docs)
    df = Counter()
    for toks in docs:
        for term in set(toks):
            df[term] += 1

    def vec(toks):
        tf = Counter(toks)
        v = {t: tf[t] * (math.log((1 + N) / (1 + df[t])) + 1) for t in tf}
        nrm = math.sqrt(sum(x * x for x in v.values()))
        return v, nrm

    qv, qn = vec(docs[0])
    if qn == 0:
        return []
    out = []
    for (key, _text), toks in zip(candidates, docs[1:]):
        cv, cn = vec(toks)
        if cn == 0:
            continue
        dot = sum(qv.get(t, 0.0) * cv[t] for t in (set(qv) & set(cv)))
        sim = dot / (qn * cn)
        if sim > 0:
            out.append((key, sim))
    out.sort(key=lambda kv: kv[1], reverse=True)
    return out


def _tfidf_build_index(candidates):
    """Pré-vetoriza `candidates` [(key, texto)] p/ consultas repetidas (índice em memória).
    Guarda o que NÃO depende da consulta: tf por candidato, df do conjunto, lista invertida
    termo -> [(i, tf)] e a norma² de cada candidato. Como o IDF de _tfidf_rank conta a própria
    consulta no corpus (N = candidatos + 1; df+1 nos termos que a consulta contém), ficam
    prontos os dois IDFs por termo: idf0 (consulta NÃO tem o termo) e idf1 (consulta TEM)."""
    keys = [k for k, _ in candidates]
    tfs = [Counter(_tokenize(t)) for _, t in candidates]
    df = Counter()
    for tf in tfs:
        df.update(tf.keys())
    N = len(candidates) + 1
    idf0 = {t: math.log((1 + N) / (1 + d)) + 1 for t, d in df.items()}
    idf1 = {t: math.log((1 + N) / (2 + d)) + 1 for t, d in df.items()}
    postings = defaultdict(list)
    sq0 = []
    for i, tf in enumerate(tfs):
        for t, c in tf.items():
            postings[t].append((i, c))
        sq0.append(sum((c * idf0[t]) ** 2 for t, c in tf.items()))
    return {"keys": keys, "N": N, "idf0": idf0, "idf1": idf1,
            "postings": dict(postings), "sq0": sq0}


def _tfidf_query(index, query):
    """Mesmo ranking de _tfidf_rank(query, candidates), usando o índice pré-computado: só
    vetoriza a consulta e percorre os candidatos que compartilham algum termo com ela.
    A norma de cada candidato é a pré-computada, corrigida nos termos que a consulta contém
    (onde o IDF muda de idf0 p/ idf1). Devolve [(key, sim), ...] decrescente; sim <= 0 fora."""
    qtf = Counter(_tokenize(query))
    if not qtf:
        return []
    idf0, idf1, postings = index["idf0"], index["idf1"], index["postings"]
    unseen = math.log((1 + index["N"]) / 2) + 1          # termo só da consulta: df = 1
    qn = math.sqrt(sum((c * idf1.get(t, unseen)) ** 2 for t, c in qtf.items()))
    dot, adj = defaultdict(float), defaultdict(float)
    for t, qc in qtf.items():
        plist = postings.get(t)
        if not plist:
            continue
        w1, w0 = idf1[t], idf0[t]
        for i, c in plist:
            dot[i] += (qc * w1) * (c * w1)
            adj[i] += c * c * (w1 * w1 - w0 * w0)
    out = []
    for i in sorted(dot):                                 # ordem dos candidatos = desempate
        cn = math.sqrt(index["sq0"][i] + adj[i])
        if cn == 0:
            continue
        sim = dot[i] / (qn * cn)
        if sim > 0:
            out.append((index["keys"][i], sim))
    out.sort(key=lambda kv: kv[1], reverse=True)
    return out


def _best_solutions(ents):
    """Melhor solução CORRETA por tarefa-fonte (score↓, menos comandos, mais recente)."""
    by_task = defaultdict(list)
    for e in ents:
        if e.get("success") and _has_content(e) and _example_usable(e):
            by_task[e["task_id"]].append(e)
    best = {}
    for stid, es in by_task.items():
        es.sort(key=_recency_key, reverse=True)                        # desempate: mais recente
        es.sort(key=lambda e: (-float(e.get("score", 0.0)), _act_len(e)))  # estável: score↓, menos cmds
        best[stid] = es[0]
    return best


# Índice TF-IDF em memória do archive corrente. Vale enquanto _load_all devolver a MESMA
# lista (cache por mtime): o build reescreve entries.jsonl a cada geração -> lista nova ->
# índice refeito. Ou seja: 1 vetorização do archive por geração, não 1 por consulta.
_TFIDF_CACHE = {"ents": None, "tasks_path": None, "best": None, "index": None}


def _tfidf_state(ents, tasks_path, instructions):
    """(best, index) do archive `ents`. Com `instructions` explícito (teste offline) não usa
    nem grava o cache — monta na hora, pelo mesmo caminho indexado."""
    c = _TFIDF_CACHE
    if instructions is None and c["ents"] is ents and c["tasks_path"] == tasks_path:
        return c["best"], c["index"]
    best = _best_solutions(ents)
    instr = instructions
    if instr is None:
        instr = {t: (v.get("instruction") or "") for t, v in _task_info(tasks_path).items()}
    index = _tfidf_build_index([(stid, instr.get(stid, "")) for stid in best])
    if instructions is None:
        c.update(ents=ents, tasks_path=tasks_path, best=best, index=index)
    return best, index


def tfidf_examples(task, archive_dir, k=3, tasks_path=DEFAULT_TASKS, instructions=None):
    """Modo 'tfidf' (CACHE MISS): até k soluções CORRETAS das tarefas MAIS SIMILARES a esta
    (vizinhos por TF-IDF sobre o enunciado), p/ servir de exemplo a adaptar. Uma entrada por
    tarefa-fonte (a melhor: score↓, menos comandos, mais recente), excluindo a própria tarefa.
    Diferente do modo 'category', NÃO agrupa por categoria discreta — rankeia por similaridade
    textual contínua, então pega os k vizinhos ainda que de categorias diferentes.

    Os candidatos são vetorizados UMA vez por estado do archive (_tfidf_state) e reusados em
    todas as consultas da geração; o ranking é o mesmo de _tfidf_rank.

    instructions: mapa task_id->enunciado (default: lido de tasks.jsonl via _task_info);
    parametrizável p/ teste offline sem depender do tasks.jsonl real."""
    tid = task.get("id")
    ents = _load_all(archive_dir)
    if not ents:
        return []
    best, index = _tfidf_state(ents, tasks_path, instructions)
    if not best:
        return []
    query = task.get("instruction", "")
    if tid in best:
        # A própria tarefa já tem solução (não ocorre no CACHE MISS real): tirá-la muda o
        # corpus do IDF, então o índice não serve — rankeia direto sobre os demais.
        instr = instructions
        if instr is None:
            instr = {t: (v.get("instruction") or "") for t, v in _task_info(tasks_path).items()}
        ranked = _tfidf_rank(query, [(s, instr.get(s, "")) for s in best if s != tid])
    else:
        ranked = _tfidf_query(index, query)
    return [best[stid] for stid, _sim in ranked[:max(0, k)]]


# ----------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(description="Per-task solution archive (build/stats).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="(re)builds the archive from results/")
    b.add_argument("--results", default=DEFAULT_RESULTS)
    b.add_argument("--tasks", default=DEFAULT_TASKS)
    b.add_argument("--out", default=DEFAULT_ARCHIVE)
    b.add_argument("--keep-duplicates", action="store_true", dest="keep_duplicates",
                   help="stores every attempt (by default identical attempts of a task — same verdict, "
                        "commands and answer — are collapsed into one entry with n_seen)")

    s = sub.add_parser("stats", help="how many tasks already have a correct solution / only failures")
    s.add_argument("--out", default=DEFAULT_ARCHIVE)

    r = sub.add_parser("rebuild-traj",
                       help="materializes traj.jsonl for old runs from debug.log "
                            "(task with >1 command -> joined by ' & ')")
    r.add_argument("--results", default=DEFAULT_RESULTS)
    r.add_argument("--tasks", default=DEFAULT_TASKS)
    r.add_argument("--overwrite-full", action="store_true", dest="overwrite_full",
                   help="also overwrites live-written traj.jsonl (by default NOT)")

    args = ap.parse_args()
    if args.cmd == "rebuild-traj":
        info = rebuild_traj(args.results, args.tasks, args.overwrite_full)
        print(f"rebuild-traj: {info['written']} traj.jsonl written from {info['runs']} run(s)"
              + (f" | {info['skipped_full']} live traj preserved" if info['skipped_full'] else ""))
    elif args.cmd == "build":
        info = build(tasks_path=args.tasks, out_dir=args.out, results_root=args.results,
                     dedup=not args.keep_duplicates)
        print(f"archive: {info['n_entries']} entries from {info['n_runs']} run(s) "
              f"({info['n_attempts']} attempts, {info['n_duplicates_dropped']} duplicates dropped) | "
              f"{info['n_tasks_solved']}/{info['n_tasks']} tasks already with a correct solution "
              f"-> {os.path.join(args.out, ENTRIES_FILE)}")
    elif args.cmd == "stats":
        entries = _load_all(args.out)
        if not entries:
            print(f"(archive empty or missing in {args.out} — run 'build' first)")
            return
        by_task = defaultdict(list)
        for e in entries:
            by_task[e["task_id"]].append(e)
        solved = {t for t, es in by_task.items() if any(x["success"] for x in es)}
        only_fail = [t for t, es in by_task.items() if t not in solved]
        lossy = sum(1 for e in entries if e.get("lossy"))
        print(f"entries: {len(entries)}  (lossy/log: {lossy})  "
              f"attempts represented: {sum(int(e.get('n_seen', 1)) for e in entries)}")
        print(f"tasks seen: {len(by_task)}")
        print(f"  with a correct solution (CACHE HIT -> replay, no LLM): {len(solved)}")
        print(f"  only failures (CACHE MISS -> inject errors, run LLM): {len(only_fail)}")
        if only_fail:
            print("  only-failure examples:", ", ".join(sorted(only_fail)[:8])
                  + (" …" if len(only_fail) > 8 else ""))


if __name__ == "__main__":
    main()
