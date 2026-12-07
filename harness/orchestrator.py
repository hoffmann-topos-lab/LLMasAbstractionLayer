#!/usr/bin/env python3
"""Orquestrador do benchmark CLI (passo 4).

Por tarefa: sobe container (--network none) -> aplica setup -> abre sessão MCP
(a camada de abstração) -> roda o loop do agente medindo latência por passo ->
roda o checker (passo 6) -> grava métricas + logs ao vivo (estilo OSWorld-V2).

Uso típico:
  python orchestrator.py --smoke --agent gold          # valida o pipeline sem Ollama
  python orchestrator.py --agent gold --sources agentbench_os --sample 20
"""
import os
import re
import sys
import json
import time
import argparse
import logging
import asyncio
import fcntl
import glob
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docker_env import Container
import checkers as checker_mod
import scoring
from agent import LLMAgent, ReplayAgent, StagnationGuard, stall_nudge_message
# GoldAgent/ScriptedAgent são agentes determinísticos de validação (sem LLM), separados dos
# agentes de solução; usados por --agent gold / --agent scripted.
from validation_agents import GoldAgent, ScriptedAgent

from mcp.client.stdio import stdio_client, StdioServerParameters
from mcp.client.session import ClientSession

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_TASKS = os.path.join(ROOT, "tasks", "tasks.jsonl")

log = logging.getLogger("clibench")


# ----------------------------------------------------------- timeout por modelo
def parse_model_size_b(model):
    """Extrai a contagem de parâmetros em BILHÕES do nome do modelo Ollama.

    'llama3.1:8b' -> 8.0, 'qwen2.5:3b' -> 3.0, 'qwen2.5:0.5b' -> 0.5,
    'llama3.1:8b-instruct-q4_K_M' -> 8.0. Olha primeiro a tag (depois do ':')
    p/ não confundir o tamanho com a versão (o '3.1' de 'llama3.1'). None se não achar.
    """
    if not model:
        return None
    tag = model.rsplit(":", 1)[-1]  # a tag do Ollama (ex.: '8b'), ou o nome todo se não há ':'
    for cand in (tag, model):
        m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", cand, re.IGNORECASE)
        if m:
            try:
                return float(m.group(1))
            except ValueError:
                pass
    return None


def auto_infer_timeout(model, default=120.0):
    """Escolhe o timeout de inferência (s) conforme o TAMANHO do modelo.

    Hardware limitado (Ollama local): modelos maiores levam muito mais tempo por
    chamada. A run llama3.1:8b de 28/10 perdeu ~30% das tarefas em APITimeoutError
    porque o teto fixo de 120s era curto demais (picos de inferência batiam em 119s).
    Teste condicional por faixa de parâmetros (B = bilhões); tamanho desconhecido
    mantém o default conservador.
    """
    b = parse_model_size_b(model)
    if b is None:
        return default      # não deu p/ inferir o tamanho: não arrisca, usa o default
    if b <= 4:
        return 240.0        # ~0.5-3B: com contexto de 20k + exemplos com cadeia completa, o run
                            # 20261115-183110 (qwen2.5:3b) teve p99=105s e 172 APITimeoutError no
                            # teto antigo de 120s (81 tentativas longas perdidas por volta do passo 7)
    if b <= 9:
        return 300.0        # ~7-8B: na run de 28/10 picava em 119s contra o teto de 120
    if b <= 20:
        return 600.0        # ~13-14B
    return 1200.0           # 30B+/70B


# ----------------------------------------------------------------- logging
def setup_logging(run_dir):
    os.makedirs(run_dir, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s", "%H:%M:%S")
    root = logging.getLogger("clibench")
    root.setLevel(logging.DEBUG)
    root.handlers.clear()
    sh = logging.StreamHandler(sys.stdout); sh.setLevel(logging.INFO); sh.setFormatter(fmt)
    fh = logging.FileHandler(os.path.join(run_dir, "run.log")); fh.setLevel(logging.INFO); fh.setFormatter(fmt)
    dh = logging.FileHandler(os.path.join(run_dir, "debug.log")); dh.setLevel(logging.DEBUG); dh.setFormatter(fmt)
    for h in (sh, fh, dh):
        root.addHandler(h)


def append_result(run_dir, entry):
    """Acrescenta a tentativa ao summary/results.json."""
    path = os.path.join(run_dir, "summary", "results.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        try:
            f.seek(0); content = f.read().strip()
            try:
                arr = json.loads(content) if content else []
                if not isinstance(arr, list):
                    arr = []
            except json.JSONDecodeError:
                # results.json truncado/corrompido (ex.: queda de energia): reconstrói
                # dos result.json por tarefa p/ não perder o histórico já gravado
                arr = _scan_task_entries(run_dir)
            arr.append(entry)
            # dedup defensivo por (task_id, repetition), mantendo a última ocorrência
            dedup = {}
            for e in arr:
                dedup[(e.get("task_id"), e.get("repetition"))] = e
            arr = list(dedup.values())
            f.seek(0); f.truncate(); json.dump(arr, f, indent=2, ensure_ascii=False); f.write("\n")
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


# ----------------------------------------------------------------- resume
def _meta_path(run_dir):
    return os.path.join(run_dir, "summary", "meta.json")


def write_meta(run_dir, cfg):
    """Guarda a seleção do run p/ um --resume futuro continuar exatamente o mesmo escopo."""
    meta = {k: getattr(cfg, k) for k in ("size", "group", "sources", "ids", "sample", "repetitions")}
    meta["model"] = cfg.model
    meta["agent"] = cfg.agent
    meta["generational"] = bool(getattr(cfg, "generational", False))
    for k in ("archive", "archive_good", "archive_bad"):
        meta[k] = getattr(cfg, k, "" if k == "archive" else None)
    meta["archive_mode"] = getattr(cfg, "archive_mode", "task")
    meta["archive_cat_k"] = getattr(cfg, "archive_cat_k", 3)
    meta["stall_nudge"] = getattr(cfg, "stall_nudge", 2)
    meta["stall_finish"] = getattr(cfg, "stall_finish", 3)
    meta["infer_timeout"] = getattr(cfg, "infer_timeout", 120)
    meta["infer_timeout_auto"] = bool(getattr(cfg, "infer_timeout_auto", False))
    meta["temperature"] = getattr(cfg, "temperature", 0.0)
    os.makedirs(os.path.dirname(_meta_path(run_dir)), exist_ok=True)
    with open(_meta_path(run_dir), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)


def read_meta(run_dir):
    p = _meta_path(run_dir)
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return None
    return None


def _scan_task_entries(run_dir):
    """Lê todos os result.json POR TAREFA (fonte da verdade; sobrevive a results.json truncado)."""
    out = []
    for p in glob.glob(os.path.join(run_dir, "**", "result.json"), recursive=True):
        try:
            with open(p, encoding="utf-8") as f:
                e = json.load(f)
        except Exception:
            continue  # arquivo pela metade (tarefa interrompida na queda) — ignora
        out.append(e)
    return out


def load_done_pairs(run_dir):
    """(task_id, rep) já concluídos. Robusto a results.json truncado por queda de energia:
    varre os result.json POR TAREFA (fonte da verdade) e complementa com o summary."""
    done = set()
    for e in _scan_task_entries(run_dir):
        try:
            done.add((e["task_id"], int(e.get("repetition", 0))))
        except Exception:
            pass
    summ = os.path.join(run_dir, "summary", "results.json")
    if os.path.exists(summ):
        try:
            for e in json.load(open(summ, encoding="utf-8")):
                done.add((e["task_id"], int(e.get("repetition", 0))))
        except Exception:
            log.warning("summary/results.json unreadable — using per-task result.json only")
    return done


# ----------------------------------------------------------------- helpers
def parse_obs(mcp_text):
    """Extrai (saída_crua, exit_code) do texto devolvido pela tool user_command."""
    raw, code = mcp_text, None
    marker = "\n\nEXIT CODE: "
    if mcp_text.startswith("STDOUT/STDERR:\n") and marker in mcp_text:
        body, _, tail = mcp_text.rpartition(marker)
        raw = body[len("STDOUT/STDERR:\n"):]
        try:
            code = int(tail.strip())
        except ValueError:
            code = None
    return raw, code


def apply_setup(ctr, task):
    for i, step in enumerate(task.get("setup", [])):
        code, out = ctr.exec(step["code"], timeout=600)
        if code != 0:
            log.debug(f"  setup[{i}] exit={code}: {out[:160]}")


def workdir_for(source):
    return "/" if source == "intercode_bash" else "/root"


# ----------------------------------------------------------------- per-task
def _make_llm(cfg):
    return LLMAgent(model=cfg.model, base_url=cfg.base_url, api_key=cfg.api_key,
                    protocol=cfg.protocol, temperature=cfg.temperature,
                    max_obs_chars=cfg.max_obs_chars,
                    infer_timeout=getattr(cfg, "infer_timeout", 120),
                    max_tokens=getattr(cfg, "max_tokens", 512),
                    max_history=getattr(cfg, "max_history", 6))


def _miss_hint(task, cfg, fails=None):
    """Bloco do archive p/ uma tarefa SEM solução replicável (CACHE MISS), conforme
    --archive-mode. Devolve (texto|None, meta)."""
    import archive as archive_mod
    mode = getattr(cfg, "archive_mode", "task")
    if mode == "category":
        # soluções CORRETAS de OUTRAS tarefas da mesma categoria (classify_tasks), a adaptar
        exs = archive_mod.category_examples(task, cfg.archive, k=getattr(cfg, "archive_cat_k", 3))
        return (archive_mod.format_solution_block(exs) or None,
                {"hit": False, "mode": "category", "n_examples": len(exs)})
    if mode == "tfidf":
        # soluções CORRETAS das tarefas MAIS SIMILARES (vizinhos TF-IDF do enunciado), a adaptar
        exs = archive_mod.tfidf_examples(task, cfg.archive, k=getattr(cfg, "archive_cat_k", 3))
        return (archive_mod.format_tfidf_block(exs) or None,
                {"hit": False, "mode": "tfidf", "n_examples": len(exs)})
    if fails is None:
        _sol, fails = archive_mod.lookup(task, cfg.archive, n_bad=getattr(cfg, "archive_bad", 3))
    return (archive_mod.format_fail_block(fails) or None,
            {"hit": False, "mode": "task", "n_fails": len(fails)})


async def run_task(task, cfg, rep):
    """Roda UMA tentativa: grava em <run>/<modelo>/<source>/<tarefa>/rep<G>/ e em
    summary/results.json."""
    tid = task["id"]
    src = task["source"]
    result_dir = os.path.join(cfg.out, cfg.model, src, tid.replace("/", "_"), f"rep{rep}")
    os.makedirs(result_dir, exist_ok=True)
    traj_path = os.path.join(result_dir, "traj.jsonl")
    traj = open(traj_path, "w", encoding="utf-8")

    log.info(f"[{src}] {tid} (rep {rep}) :: {task['instruction'][:90]}")
    t_start = time.time()

    # archive (consulta 1-para-1 por task_id; off por default -> baselines intactos).
    # Sem LLM: lookup por task_id. CACHE HIT = já existe solução correta p/ esta tarefa ->
    # ReplayAgent a reproduz (zero inferência). CACHE MISS: depende de --archive-mode:
    #   task  (default): injeta as N tentativas ERRADAS mais recentes da própria tarefa;
    #   category       : injeta soluções CORRETAS de OUTRAS tarefas da MESMA categoria
    #                    (classify_tasks), como exemplos a adaptar. Moldura no system prompt.
    #   tfidf          : injeta as soluções CORRETAS das 3 tarefas MAIS SIMILARES (vizinhos por
    #                    TF-IDF sobre o enunciado), como exemplos a adaptar.
    archive_hint, archive_meta = None, None
    agent = None
    if cfg.agent == "gold":
        agent = GoldAgent()
        agent.reset(task)
    elif cfg.agent == "scripted":
        agent = ScriptedAgent(getattr(cfg, "script_data", {}) or {})
        agent.reset(task)
    elif getattr(cfg, "archive", ""):
        import archive as archive_mod
        solution, fails = archive_mod.lookup(task, cfg.archive, n_bad=getattr(cfg, "archive_bad", 3))
        if solution is not None:
            steps = archive_mod.solution_steps(solution, task)
            agent = ReplayAgent()
            agent.reset(task, solution_steps=steps)
            archive_meta = {"hit": True, "source_run": solution.get("run"),
                            "source_rep": solution.get("rep"), "source_score": solution.get("score"),
                            "replay_steps": len(steps)}
            log.info(f"    archive HIT: replay of the correct solution "
                     f"(run {solution.get('run')} rep {solution.get('rep')}, score {solution.get('score')}, "
                     f"{len(steps)} step(s)) — no inference")
        else:
            archive_hint, archive_meta = _miss_hint(task, cfg, fails)
            log.info(f"    archive MISS ({archive_meta['mode']}): " + (
                f"{archive_meta['n_fails']} wrong attempt(s) from this same task injected"
                if archive_meta["mode"] == "task" else
                f"{archive_meta['n_examples']} correct solution(s) from other tasks injected"))

    if agent is None:  # LLM normal (miss, ou --archive desligado)
        agent = _make_llm(cfg)
        agent.reset(task, archive_hint=archive_hint)

    _net = getattr(cfg, "net_network", None)
    ctr = Container(cfg.image, network=_net, aliases=["agent"]) if _net else Container(cfg.image, network=cfg.network)
    answer = None
    answer_nudged = False  # já cutucamos uma vez por ter chamado finish numa tarefa de QA?
    # guarda de estagnação: só p/ o agente LLM (Gold/Replay seguem um plano determinístico que
    # já encerra sozinho). Pega o agente que acha a resposta cedo e fica repetindo até o teto.
    stall_guard = (StagnationGuard(cfg.stall_nudge, cfg.stall_finish)
                   if isinstance(agent, LLMAgent) else None)
    last_raw = ""
    steps = 0
    status = "completed"
    partial_info = None   # acertos parciais de passos (passo 7), preenchido só no erro
    infer_lat, cmd_lat = [], []
    tok_in = tok_out = 0

    try:
        ctr.start()
        apply_setup(ctr, task)
        wd = workdir_for(src)
        params = StdioServerParameters(
            command="docker",
            args=["exec", "-i",
                  "-e", f"MCP_WORKDIR={wd}",
                  "-e", f"MCP_COMMAND_TIMEOUT={cfg.command_timeout}",
                  ctr.name, "python3", "/opt/clibench/mcp_server.py"],
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                # comando `start` da tarefa (AgentBench): roda DENTRO do shell MCP persistente
                # p/ preservar cwd/vars/efeitos no FS que o agente deve ver; não conta como passo.
                st = task.get("start")
                st_code = st.get("code") if isinstance(st, dict) else st
                if st_code and str(st_code).strip():
                    await session.call_tool("user_command", {"command": str(st_code)})
                observation = None
                for step in range(task.get("max_steps", cfg.max_steps)):
                    t0 = time.time()
                    # backstop: uma inferência pendurada (Ollama travado) não segura o run p/ sempre.
                    # O timeout real é do cliente OpenAI (cfg.infer_timeout); isto é a rede de segurança.
                    action = await asyncio.wait_for(asyncio.to_thread(agent.act, observation),
                                                    timeout=getattr(cfg, "infer_timeout", 120) + 30)
                    infer_dt = time.time() - t0
                    infer_lat.append(round(infer_dt, 4))
                    ti, to = action.get("tokens_in") or 0, action.get("tokens_out") or 0
                    tok_in += ti; tok_out += to

                    if action["type"] == "nudge":
                        observation = action["message"]
                        traj.write(json.dumps({"step": step, "nudge": action["message"],
                                               "infer_s": round(infer_dt, 4),
                                               "thought": action.get("thought")}, ensure_ascii=False) + "\n")
                        log.info(f"    step {step}: nudge (invalid format)")
                        continue

                    # tarefa de QA + o modelo chamou finish sem responder: cutuca UMA vez para
                    # ele submeter o valor via `answer`, em vez de encerrar sem resposta (a falha
                    # #1 do qwen2.5:3b — computa o número certo e depois chama finish/null).
                    if (action["type"] == "finish" and task.get("answer_required")
                            and not answer_nudged):
                        answer_nudged = True
                        msg = ("This task is a QUESTION and requires a final answer. Do NOT call "
                               "`finish`: call the `answer` action (or reply 'Answer: <value>') with "
                               "ONLY the exact value (e.g., a single number or word).")
                        observation = msg
                        traj.write(json.dumps({"step": step, "nudge": msg,
                                               "infer_s": round(infer_dt, 4)}, ensure_ascii=False) + "\n")
                        log.info(f"    step {step}: nudge (finish on a question task)")
                        continue

                    if action["type"] in ("finish", "answer"):
                        answer = action.get("answer")
                        traj.write(json.dumps({"step": step, "action": action["type"], "answer": answer,
                                               "infer_s": round(infer_dt, 4), "tokens_in": ti, "tokens_out": to,
                                               "thought": action.get("thought")}, ensure_ascii=False) + "\n")
                        log.info(f"    step {step}: {action['type']}" + (f" -> {str(answer)[:60]!r}" if answer is not None else ""))
                        break

                    cmd = action["command"]
                    t1 = time.time()
                    res = await session.call_tool("user_command", {"command": cmd})
                    cmd_dt = time.time() - t1
                    cmd_lat.append(round(cmd_dt, 4))
                    obs_text = res.content[0].text if res.content else ""
                    last_raw, exit_code = parse_obs(obs_text)
                    observation = last_raw
                    steps += 1
                    traj.write(json.dumps({"step": step, "command": cmd, "exit_code": exit_code,
                                           "infer_s": round(infer_dt, 4), "command_s": round(cmd_dt, 4),
                                           "tokens_in": ti, "tokens_out": to, "output": last_raw[:2000],
                                           "thought": action.get("thought")},
                                          ensure_ascii=False) + "\n")
                    # comando COMPLETO no log (sem corte de 70 chars; só colapsa quebras de linha p/
                    # manter o log em uma linha por passo e o _parse_debug_log parseável).
                    cmd_1l = " ".join(cmd.splitlines()) or cmd
                    log.info(f"    step {step}: cmd (exit={exit_code}, {cmd_dt:.2f}s) :: {cmd_1l}")

                    # guarda de estagnação: o agente achou o resultado e ficou repetindo
                    # comando/saída sem encerrar. Cutuca uma vez; persistindo, força `finish`
                    # (o checker roda em seguida e pontua o estado atual).
                    sig = stall_guard.record(cmd, last_raw) if stall_guard else "ok"
                    if sig == "finish":
                        status = "stalled"
                        traj.write(json.dumps({"step": step, "action": "finish", "answer": None,
                                               "auto": "stall"}, ensure_ascii=False) + "\n")
                        log.warning(f"    {tid}: ended due to stalling (repetition) at step {step}")
                        break
                    if sig == "nudge":
                        nmsg = stall_nudge_message(bool(task.get("answer_required")))
                        observation = f"{last_raw}\n\n[system warning] {nmsg}"
                        traj.write(json.dumps({"step": step, "nudge": nmsg, "auto": "stall"},
                                              ensure_ascii=False) + "\n")
                        log.info(f"    step {step}: nudge (stalling)")
                else:
                    status = "limit"
                    log.warning(f"    {tid}: step limit reached")

        # ----- checker (passo 6) -----
        def make_eval_container():
            ec = Container(cfg.image, network=cfg.network).start()
            apply_setup(ec, task)
            return ec

        score_res = await asyncio.to_thread(
            checker_mod.score_task, task, ctr, last_raw, answer, make_eval_container,
            getattr(cfg, "gold_cache", None),
        )
        # acertos parciais (passo 7): SÓ quando ERROU e há gold decomponível. Reusa o container
        # do agente (estado intacto — o checker acima é read-only) + um container de referência.
        if not score_res["success"] and task.get("gold"):
            try:
                partial_info = await asyncio.to_thread(
                    checker_mod.step_effect_hits, task, ctr, make_eval_container)
            except Exception as e:
                log.debug(f"    {tid}: partial-step eval failed: {e}")
    except Exception as e:
        log.exception(f"error in {tid}")
        status = "error"
        score_res = {"score": 0.0, "success": False, "subscores": {}, "detail": f"exc: {e}"}
    finally:
        ctr.stop()
        traj.close()

    wall = round(time.time() - t_start, 2)
    # ----- pontuação NÃO-BINÁRIA (passo 7) -----
    # ACERTO: 0.6 conclusão + 0.4 eficiência (min_steps/passos). ERRO: 0.2 proporcional aos
    # passos (cheio se desistiu antes do teto) + 0.3 acertos parciais de passos (efeito por
    # comando do gold). min_steps vem gravado na tarefa; se faltar, recomputa do gold.
    success = bool(score_res["success"])
    min_steps = task.get("min_steps")
    if min_steps is None:
        min_steps = scoring.gold_min_steps(task.get("gold"))
    max_steps_eff = task.get("max_steps", cfg.max_steps)
    ended_voluntarily = (status == "completed")   # emitiu finish/answer antes do teto de passos
    partial_tuple = None
    if partial_info and partial_info.get("checkable"):
        partial_tuple = (partial_info["hits"], partial_info["checkable"])
    sc = scoring.final_score(success, steps, min_steps, max_steps=max_steps_eff,
                             ended_voluntarily=ended_voluntarily, partial=partial_tuple)
    sc["checker_score"] = score_res["score"]       # veredito bruto do checker (diagnóstico)
    if partial_info is not None:                   # acertos parciais detalhados (p/ results.json)
        sc["partial_detail"] = partial_info
    entry = {
        "task_id": tid, "source": src, "repetition": rep, "status": status,
        "score": sc["score"], "success": success,
        "scoring": sc, "min_steps": min_steps,
        "subscores": score_res.get("subscores", {}), "checker_detail": score_res.get("detail", ""),
        "steps": steps, "answer": answer, "wall_clock_s": wall,
        "latency": {
            "inference_s": infer_lat, "command_s": cmd_lat,
            "total_inference_s": round(sum(infer_lat), 3), "total_command_s": round(sum(cmd_lat), 3),
        },
        "tokens": {"in": tok_in, "out": tok_out},
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if archive_meta is not None:
        entry["archive"] = archive_meta
    with open(os.path.join(result_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(entry, f, indent=2, ensure_ascii=False)
    append_result(cfg.out, entry)
    _ms = min_steps if min_steps is not None else "?"
    # linha do terminal (INFO -> stdout + run.log + debug.log): nota + parcelas
    if sc["outcome"] == "success":
        parcels = f"[done {sc['completion']:.2g} + steps {sc['efficiency']:.2g}]"
    else:
        _ph = f"{sc['partial_hits']}/{sc['partial_checkable']}" if sc.get("partial_checkable") else "0"
        parcels = f"[steps {sc['step_component']:.2g} + partial {sc['partial_component']:.2g} ({_ph} passos)]"
    log.info(f"  -> score={sc['score']:.4g} {parcels} success={success} "
             f"steps={steps}/min{_ms} wall={wall}s "
             f"cmd_lat={entry['latency']['total_command_s']}s ({score_res.get('detail','')})")
    # detalhe da conta no debug.log (DEBUG)
    if sc["outcome"] == "success":
        if min_steps and steps > 0:
            _eff = f"{scoring.EFFICIENCY_WEIGHT:g}*min(1, min_steps={min_steps}/steps={steps})={sc['efficiency']:.4g}"
        else:
            _eff = f"{sc['efficiency']:.4g} (cheia: " + ("0 comandos)" if steps == 0 else "sem referência de passos)")
        log.debug(f"  {tid}: score breakdown :: completion={sc['completion']:.4g} "
                  f"+ efficiency={_eff}  => {sc['score']:.4g}  (checker_score={score_res['score']})")
    else:
        if ended_voluntarily:
            _stp = f"{sc['step_component']:.4g} (cheio: encerrou antes do teto)"
        elif min_steps and steps > 0:
            _stp = f"{scoring.STEP_FAIL_WEIGHT:g}*min(1, min_steps={min_steps}/steps={steps})={sc['step_component']:.4g}"
        else:
            _stp = f"{sc['step_component']:.4g} (sem base)"
        log.debug(f"  {tid}: score breakdown (ERRO) :: step={_stp} + "
                  f"partial={sc['partial_component']:.4g} [{sc.get('partial_hits')}/{sc.get('partial_checkable')} passos] "
                  f"=> {sc['score']:.4g}  (checker_score={score_res['score']})")
        # acertos parciais por comando do gold (registro detalhado pedido)
        if partial_info and partial_info.get("commands"):
            for cm in partial_info["commands"]:
                mark = ("—(não-checável)" if not cm["checkable"]
                        else "ACERTOU" if cm["hit"] else "errou")
                log.debug(f"      passo[{cm['i']}] {mark}: {cm['cmd']}")
    return entry


# ----------------------------------------------------------------- task selection
def load_tasks(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")]


def select_smoke(tasks):
    """1 tarefa de cada tipo de checker que o GoldAgent sabe resolver."""
    picks = []
    def first(pred):
        return next((t for t in tasks if pred(t)), None)
    picks.append(first(lambda t: t["checker"]["type"] == "intercode_reward"))
    # script_check (state-check puro, sem example) e script_check com oráculo bash (QA)
    picks.append(first(lambda t: t["checker"]["type"] in ("script_check", "agentbench_check")
                       and not t["checker"].get("example")))
    picks.append(first(lambda t: t["checker"]["type"] == "agentbench_match"))
    picks.append(first(lambda t: t["checker"]["type"] in ("script_check", "agentbench_check")
                       and (t["checker"].get("example") or {}).get("lang") == "bash"))
    return [p for p in picks if p]


# nomes amigáveis de grupo -> source(s). "custom" = todas as custom_*.
GROUP_SOURCES = {
    "users": ["custom_users"], "perms": ["custom_perms"], "files": ["custom_files"],
    "inspect": ["custom_inspect"], "hash": ["custom_hash"], "script": ["custom_script"],
    "net": ["custom_net"], "proc": ["custom_proc"],
    "intercode": ["intercode_bash"], "agentbench": ["agentbench_os"],
}


def resolve_groups(spec, all_sources):
    srcs = set()
    for g in spec.split(","):
        g = g.strip()
        if not g:
            continue
        if g == "custom":
            srcs |= {s for s in all_sources if s.startswith("custom_")}
        elif g in GROUP_SOURCES:
            srcs |= set(GROUP_SOURCES[g])
        else:
            srcs.add(g)  # aceita também o nome de source cru
    return srcs


def task_size(t):
    """'short' ou 'long': pela tag em category; sem tag, assume 'short'."""
    cat = t.get("category", []) or []
    if "short" in cat:
        return "short"
    if "long" in cat:
        return "long"
    return "short"


def select_tasks(tasks, cfg):
    """Seleção pura (testável sem Docker): smoke | group/sources + size + ids + sample."""
    if getattr(cfg, "smoke", False):
        return select_smoke(tasks)
    all_sources = {t["source"] for t in tasks}
    if getattr(cfg, "group", ""):
        srcs = resolve_groups(cfg.group, all_sources)
        tasks = [t for t in tasks if t["source"] in srcs]
    if getattr(cfg, "sources", ""):
        srcs = set(cfg.sources.split(","))
        tasks = [t for t in tasks if t["source"] in srcs]
    if getattr(cfg, "size", "all") != "all":
        tasks = [t for t in tasks if task_size(t) == cfg.size]
    if getattr(cfg, "ids", ""):
        idset = set(cfg.ids.split(","))
        tasks = [t for t in tasks if t["id"] in idset]
    if getattr(cfg, "sample", 0):
        by = {}
        for t in tasks:
            by.setdefault(t["source"], []).append(t)
        tasks = [t for lst in by.values() for t in lst[:cfg.sample]]
    return tasks


# ----------------------------------------------------------------- main
async def amain(cfg):
    tasks = load_tasks(cfg.tasks)
    cache_path = os.path.join(ROOT, "tasks", "gold_cache.json")
    cfg.gold_cache = json.load(open(cache_path, encoding="utf-8")) if os.path.exists(cache_path) else {}
    if cfg.agent == "scripted":
        if not getattr(cfg, "script", ""):
            sys.exit("--agent scripted exige --script <arquivo.json>")
        cfg.script_data = json.load(open(cfg.script, encoding="utf-8"))
    resuming = bool(getattr(cfg, "resume", ""))
    done = set()
    if resuming:
        cfg.out = cfg.resume
        if not os.path.isdir(cfg.out):
            sys.exit(f"--resume: diretório não existe: {cfg.out}")
        run_id = os.path.basename(os.path.normpath(cfg.out))
        setup_logging(cfg.out)  # FileHandler abre em modo append -> preserva os logs do run original
        meta = read_meta(cfg.out)
        if meta:
            for k in ("size", "group", "sources", "ids", "sample", "repetitions",
                      "archive", "archive_good", "archive_bad", "archive_mode", "archive_cat_k",
                      "generational", "infer_timeout"):
                if k in meta:
                    setattr(cfg, k, meta[k])
            if meta.get("model") and meta["model"] != cfg.model:
                log.warning(f"original model was {meta['model']!r}, you passed {cfg.model!r} — "
                            "new results will go to a different model subfolder")
        else:
            log.warning("meta.json missing — using the selection filters passed on the CLI")
        done = load_done_pairs(cfg.out)
    else:
        run_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        cfg.out = os.path.join(cfg.out_base, run_id)
        setup_logging(cfg.out)

    sel = select_tasks(tasks, cfg)
    # auto-netlab: se houver tarefa de rede na seleção e --netlab não foi passado, liga sozinho
    if not getattr(cfg, "netlab", False) and any(t["source"] == "custom_net" for t in sel):
        cfg.netlab = True

    # modo geracional (estilo DGM): o archive é gerido POR SESSÃO em <run>/archive — um archive
    # PERSISTENTE de campeões (1 entrada por tarefa), atualizado ao fim de cada geração com as
    # tentativas dela. Sobrescreve qualquer --archive externo (o archive da sessão começa vazio
    # -> geração 0 = baseline).
    if getattr(cfg, "generational", False):
        if not resuming and getattr(cfg, "archive", ""):
            log.warning("--repetitions enables generational mode: the archive is managed per session in "
                        "<run>/archive and the external --archive was ignored")
        cfg.archive = os.path.join(cfg.out, "archive")
        os.makedirs(cfg.archive, exist_ok=True)

    if not resuming:
        write_meta(cfg.out, cfg)

    pend = sum(1 for t in sel for rep in range(cfg.repetitions) if (t["id"], rep) not in done)
    unit = "generations (one full pass each)" if getattr(cfg, "generational", False) else "rep"
    log.info(f"run {run_id} | agent={cfg.agent} model={cfg.model} | {len(sel)} tasks x {cfg.repetitions} {unit}"
             + (f" | RESUME: {len(done)} already done, {pend} to do" if resuming else ""))
    if cfg.agent == "llm":
        _b = parse_model_size_b(cfg.model)
        _origem = (f"auto for ~{_b:g}B" if getattr(cfg, "infer_timeout_auto", False) and _b is not None
                   else "auto (unknown size, default)" if getattr(cfg, "infer_timeout_auto", False)
                   else "explicit (--infer-timeout)")
        log.info(f"infer_timeout = {cfg.infer_timeout:g}s [{_origem}] | loop backstop = {cfg.infer_timeout + 30:g}s")

    lab = None
    if getattr(cfg, "netlab", False):
        import netlab
        log.info("bringing up netlab (network + peers web/api/cache)...")
        lab = netlab.up(cfg.image)
        cfg.net_network = lab["network"]
        log.info(f"netlab ready: {cfg.net_network}")

    try:
        n = 0
        total = len(sel) * cfg.repetitions
        skipped = 0
        if getattr(cfg, "generational", False):
            # geração = passada COMPLETA sobre todas as tarefas, com o archive CONGELADO no
            # estado deixado pela geração anterior (G=0 -> vazio -> baseline). Ao FIM da geração
            # as tentativas dela entram no archive de campeões; só troca o campeão quem tem nota
            # estritamente maior. `gen_applied` marca a geração como concluída -> um --resume
            # refaz só o que faltou (a atualização é idempotente).
            import archive as archive_mod
            for gen in range(cfg.repetitions):
                st = archive_mod.read_state(cfg.archive)
                log.info(f"--- generation {gen} :: archive with {st.get('n_tasks_solved', 0)} solved / "
                         f"{st.get('n_entries', 0)} task(s) (mode={cfg.archive_mode}) ---")
                for t in sel:
                    n += 1
                    if (t["id"], gen) in done:
                        skipped += 1
                        continue
                    log.info(f"=== [{n}/{total}] gen {gen}"
                             + (f" (skipped: {skipped})" if resuming else "") + " ===")
                    await run_task(t, cfg, gen)
                if archive_mod.gen_applied(cfg.archive) >= gen:
                    continue  # fim-de-geração já aplicado (resume)
                s_main = archive_mod.fold_generation(cfg.archive, cfg.out, cfg.tasks, gen)
                log.info(f"--- end of generation {gen} :: archive update: {s_main['accepted']}/"
                         f"{s_main['candidates']} attempt(s) became champion, {s_main['solved']} newly solved ---")
                archive_mod.mark_applied(cfg.archive, gen)
        else:
            for t in sel:
                for rep in range(cfg.repetitions):
                    n += 1
                    if (t["id"], rep) in done:
                        skipped += 1
                        continue
                    log.info(f"=== [{n}/{total}]" + (f" (skipped: {skipped})" if resuming else "") + " ===")
                    await run_task(t, cfg, rep)
    finally:
        if lab:
            import netlab
            netlab.down(lab)
            log.info("netlab shut down")

    # resumo
    results = json.load(open(os.path.join(cfg.out, "summary", "results.json")))
    by_src = {}
    for r in results:
        s = by_src.setdefault(r["source"], {"n": 0, "score": 0.0, "succ": 0, "eff": 0.0})
        s["n"] += 1; s["score"] += r["score"]; s["succ"] += int(r["success"])
        s["eff"] += (r.get("scoring") or {}).get("efficiency", 0.0)
    log.info("==== SUMMARY (acerto: 0.6 conclusão + 0.4 eficiência | erro: 0.2 passos + 0.3 parcial) ====")
    for s, v in by_src.items():
        log.info(f"  {s:16s} n={v['n']}  avg_score={v['score']/v['n']:.3f}  "
                 f"avg_eff={v['eff']/v['n']:.3f}  success={v['succ']}/{v['n']}")
    if getattr(cfg, "generational", False):
        by_gen = {}
        for r in results:
            g = by_gen.setdefault(int(r.get("repetition", 0)), {"n": 0, "score": 0.0, "succ": 0})
            g["n"] += 1; g["score"] += r["score"]; g["succ"] += int(r["success"])
        log.info("==== BY GENERATION (generation 0 = baseline, empty archive) ====")
        for g in sorted(by_gen):
            v = by_gen[g]
            log.info(f"  gen {g}: n={v['n']}  avg_score={v['score']/v['n']:.3f}  success={v['succ']}/{v['n']}")
    log.info(f"results in {cfg.out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=DEFAULT_TASKS)
    ap.add_argument("--agent", default="gold", choices=["gold", "llm", "scripted"])
    ap.add_argument("--script", default="",
                    help="(agent=scripted) JSON {task_id: [{command|answer|finish}, ...]} que "
                         "simula as ações do modelo por tarefa — para validar a pontuação ponta-a-ponta")
    ap.add_argument("--model", default="gold", help="model name (to organize results)")
    ap.add_argument("--image", default="clibench-ubuntu:0.1")
    ap.add_argument("--network", default="none")
    ap.add_argument("--repetitions", type=int, default=None,
                    help="number of GENERATIONS (one full pass over all tasks each). Passing "
                         "this flag ALREADY enables generational mode (DGM-style): generation 0 = baseline "
                         "(empty archive), generations 1+ benefit from the previous ones in this session. "
                         "Omitted = a single pass, classic mode (then external --archive applies).")
    ap.add_argument("--max-steps", type=int, default=20, dest="max_steps")
    ap.add_argument("--command-timeout", type=float, default=60, dest="command_timeout",
                    help="timeout (s) per agent command in the container (was 480 — too high: "
                         "a stuck command wasted 8 min)")
    ap.add_argument("--sources", default="", help="filter by raw source (csv)")
    ap.add_argument("--group", default="",
                    help="filter by group (csv): users,perms,files,inspect,hash,script,net,proc,"
                         "custom,intercode,agentbench")
    ap.add_argument("--size", default="all", choices=["all", "short", "long"],
                    help="run only short, only long, or all (default)")
    ap.add_argument("--ids", default="")
    ap.add_argument("--sample", type=int, default=0, help="N per source")
    ap.add_argument("--smoke", action="store_true", help="1 task per checker type (validates the pipeline)")
    ap.add_argument("--out-base", default=os.path.join(ROOT, "results"), dest="out_base")
    ap.add_argument("--resume", default="",
                    help="resume an interrupted run: pass the run directory (e.g., results/20261015-193000). "
                         "Reuses the same run_id, skips already-done tasks, and restores the selection from meta.json.")
    # agente LLM (passo 5)
    ap.add_argument("--protocol", default="react", choices=["auto", "tools", "react"])
    ap.add_argument("--base-url", default="http://localhost:11434/v1", dest="base_url",
                    help="OpenAI-compatible endpoint (Ollama)")
    ap.add_argument("--api-key", default="ollama", dest="api_key")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--max-obs-chars", type=int, default=4000, dest="max_obs_chars")
    ap.add_argument("--infer-timeout", type=float, default=None, dest="infer_timeout",
                    help="timeout (s) per LLM inference call (client); loop backstop = +30s. "
                         "Omitted = chosen automatically by model SIZE "
                         "(~<=4B=240s, ~<=9B=300s, ~<=20B=600s, 30B+=1200s).")
    ap.add_argument("--max-tokens", type=int, default=512, dest="max_tokens",
                    help="cap on OUTPUT tokens per generation (prevents runaway generation)")
    ap.add_argument("--max-history", type=int, default=6, dest="max_history",
                    help="turns (action+observation) kept in the solver context (sliding window)")
    ap.add_argument("--stall-nudge", type=int, default=2, dest="stall_nudge",
                    help="stalled steps (repeated command/output) before nudging the agent to "
                         "stop (0 disables). Counters the model that finds the answer and keeps repeating.")
    ap.add_argument("--stall-finish", type=int, default=3, dest="stall_finish",
                    help="stalled steps before FORCING `finish` (0 disables); the checker still runs "
                         "and scores the current state. Status becomes 'stalled'.")
    ap.add_argument("--netlab", action="store_true", help="brings up docker network + peers (web/api/cache) for Network tasks")
    # archive (condição experimental): memória 1-para-1 por tarefa. Vazio = desligado
    # (baselines intactos). Construa o archive antes: python harness/archive.py build
    ap.add_argument("--archive", default="",
                    help="archive directory (e.g., archive): hit -> replays the correct solution without LLM; "
                         "miss -> depends on --archive-mode; empty = disabled")
    ap.add_argument("--archive-mode", default="task", choices=["task", "category", "tfidf"],
                    dest="archive_mode",
                    help="miss behaviour: 'task' injects this task's own wrong attempts (default); "
                         "'category' injects CORRECT solutions from OTHER tasks of the same category; "
                         "'tfidf' injects CORRECT solutions from the most similar tasks (TF-IDF neighbours)")
    ap.add_argument("--archive-good", type=int, default=3, dest="archive_good",
                    help="(obsolete in the 1-to-1 scheme: the 'good' is now replayed, not injected)")
    ap.add_argument("--archive-bad", type=int, default=3, dest="archive_bad",
                    help="number of the task's own WRONG attempts injected on a miss (the N most recent)")
    ap.add_argument("--archive-cat-k", type=int, default=3, dest="archive_cat_k",
                    help="(--archive-mode category|tfidf) number of correct solutions injected on a miss "
                         "(same-category examples, or TF-IDF nearest neighbours)")
    cfg = ap.parse_args()
    # timeout de inferência condicionado ao tamanho do modelo: só auto-escolhe quando o
    # usuário NÃO passou --infer-timeout (default None). Valor explícito é sempre respeitado.
    cfg.infer_timeout_auto = cfg.infer_timeout is None
    if cfg.infer_timeout_auto:
        cfg.infer_timeout = auto_infer_timeout(cfg.model)
    # --repetitions implica, obrigatoriamente, o modo geracional (estilo DGM). Não há mais
    # repetição "não-geracional": passar o flag liga as gerações; omiti-lo = 1 passada clássica.
    cfg.generational = cfg.repetitions is not None
    if cfg.repetitions is None:
        cfg.repetitions = 1
    asyncio.run(amain(cfg))


if __name__ == "__main__":
    main()
