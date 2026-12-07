#!/usr/bin/env python3
"""Dispatch de checkers (passo 6). Formato de resultado GRANULAR e uniforme:
  {score: float[0..1], success: bool, subscores: {..}, detail: str}

Tipos:
  agentbench_match : binário (answer == esperado / regex)
  script_check     : binário (script(s) de verificação de ESTADO, todos exit 0) — mecanismo
                     unificado (funde o antigo `agentbench_check`); aceita um `script` bash único
                     OU uma lista `scripts` (com `example`/oráculo e a resposta via argv)
  intercode_reward : binário. Tarefa de VALOR/saída (gold não altera o FS): success = saída do
                     agente == saída do gold (gabarito direto). Tarefa de MUTAÇÃO (gold altera o
                     FS): success = estado do FS idêntico ao do gold (diff git + md5). Componentes
                     graduados ficam nos subscores p/ diagnóstico — derivado do InterCode
"""
import re
import math
from shlex import quote as _shq
from collections import Counter

import scoring


def normalize_answer(raw):
    """Normaliza a resposta do agente ANTES da verificação (passo 6).

    - None/vazio  -> ""  (quem chama decide: numa tarefa de QA isso vira falha limpa,
      em vez de deixar o script do checker estourar em int('') e cuspir um Traceback).
    - tira espaços/novas linhas nas bordas.
    - multilinha: fica com a ÚLTIMA linha não-vazia — modelos pequenos às vezes explicam
      e só então põem o valor; o valor costuma ser a última linha.

    Conservador de propósito: NÃO tenta garimpar dígitos do meio de uma frase, pois isso
    quebraria respostas legítimas não-numéricas (ex.: '0.log', 'a3b0c7') virando '0'/'3'.
    """
    if raw is None:
        return ""
    s = str(raw).strip()
    if "\n" in s:
        lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
        if lines:
            s = lines[-1]
    return s


def score_task(task, agent_c, final_output, answer, make_eval_container=None, gold_cache=None):
    ct = task["checker"]["type"]
    if ct == "agentbench_match":
        return _match(task, answer)
    # checker de ESTADO unificado: `script_check` (o antigo `agentbench_check` é só um alias
    # retrocompatível — dados/backups antigos continuam válidos).
    if ct in ("script_check", "agentbench_check"):
        return _script_check(task, agent_c, answer)
    if ct == "intercode_reward":
        return _intercode(task, agent_c, final_output, make_eval_container, gold_cache)
    return {"score": 0.0, "success": False, "subscores": {}, "detail": f"unknown checker: {ct}"}


# ---------------------------------------------------------------- AgentBench match
def _match(task, answer):
    chk = task["checker"]
    ans = normalize_answer(answer) if chk.get("strip", True) else (answer if answer is not None else "")
    if not ans and task.get("answer_required"):
        return {"score": 0.0, "success": False, "subscores": {"match": 0},
                "detail": "no answer submitted (task required `answer`)"}
    if "answer" in chk:
        ok = (ans == chk["answer"])
    elif "regex" in chk:
        ok = re.search(chk["regex"], ans or "") is not None
    else:
        ok = False
    return {"score": 1.0 if ok else 0.0, "success": ok,
            "subscores": {"match": 1 if ok else 0},
            "detail": f"answer={ans!r} expected={chk.get('answer', chk.get('regex'))!r}"}


# ------------------------------------------------- Script/state check (UNIFICADO)
def _script_check(task, agent_c, answer=None):
    """Checker de ESTADO unificado (funde script_check + agentbench_check). Veredito binário:
    todos os scripts EXPLÍCITOS precisam sair com exit 0. Aceita dois formatos de schema:
      - `{script: "<bash>"}`            : script bash único (tarefas próprias/custom);
      - `{scripts: [...], example?: ..}`: cadeia de scripts {lang,code}, com um item `null` =
                                          EXEMPLO/oráculo que gera o valor de referência, e a
                                          resposta do agente passada via argv (QA do AgentBench).
    Os dois casos rodam via exec_independent (arquivo + argv), uniformemente."""
    chk = task["checker"]
    scripts = chk.get("scripts")
    if scripts is None:                       # schema simples {script:"..."} -> 1 script bash
        scripts = [{"lang": "bash", "code": chk["script"]}]
    example = chk.get("example")
    ans = normalize_answer(answer)
    # resposta vazia numa tarefa de QA: falha LIMPA. Sem isso, o script do checker faz
    # int(argv[1]) == int('') e devolve um Traceback confuso que esconde a causa real
    # (o agente chamou finish/encerrou sem submeter nenhum valor).
    if not ans and task.get("answer_required"):
        return {"score": 0.0, "success": False, "subscores": {"check": 0},
                "detail": "no answer submitted (task required `answer`)"}
    params = [ans]
    for i, s in enumerate(scripts):
        is_example = s is None  # script null = EXEMPLO/oráculo que gera a saída de referência
        if is_example:
            s = example
        if s is None:
            return {"score": 0.0, "success": False, "subscores": {"check": 0},
                    "detail": f"script {i} is null and there is no example"}
        code, out, err = agent_c.exec_independent(s["lang"], s["code"], params)
        # O script `null` é um transformador (produz o valor esperado p/ a comparação seguinte);
        # o código de saída dele NÃO é o veredito — ex.: `find /` sai !=0 por ruído de /proc sob
        # --network none, mas o stdout está correto. Só scripts explícitos valem como veredito.
        if code != 0 and not is_example:
            return {"score": 0.0, "success": False, "subscores": {"check": 0},
                    "detail": f"check script {i} exit={code} err={err[:120]}"}
        params.append(out)
    return {"score": 1.0, "success": True, "subscores": {"check": 1}, "detail": "all scripts exit 0"}


# ------------------------------------------- InterCode (score binário; reward graduado vira subscore)
GIT_STATUS = "git status --short"
GIT_RESET = "git reset --hard; git clean -fd"


def _parse_status(status):
    """Porta de parse_status: pares (code, path) a cada 2 tokens -> (path, code)."""
    toks = status.split()
    changes = []
    for i in range(0, len(toks) - 1, 2):
        changes.append((toks[i + 1], toks[i]))
    return changes


def _tfidf_cosine(a, b):
    """TF-IDF cosine em Python puro sobre os 2 documentos (aprox. do TfidfVectorizer:
    tf=contagem, idf suave = ln((1+N)/(1+df))+1, normalização L2). Idênticos -> 1.0."""
    def toks(s):
        return re.findall(r"[A-Za-z0-9_]+", (s or "").lower())
    ta, tb = toks(a), toks(b)
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    ca, cb = Counter(ta), Counter(tb)
    N = 2

    def idf(t):
        df = (1 if t in ca else 0) + (1 if t in cb else 0)
        return math.log((1 + N) / (1 + df)) + 1

    va = {t: ca[t] * idf(t) for t in ca}
    vb = {t: cb[t] * idf(t) for t in cb}
    na = math.sqrt(sum(v * v for v in va.values()))
    nb = math.sqrt(sum(v * v for v in vb.values()))
    if na == 0 or nb == 0:
        return 0.0
    dot = sum(va.get(t, 0) * vb.get(t, 0) for t in set(va) & set(vb))
    return dot / (na * nb)


def compute_gold(task, container):
    """Roda o gold num container (com o setup já aplicado) e devolve o resultado
    determinístico usado pelo reward: {diff, hashes(path->hash), obs_eval}.
    Chamado pelo pré-cálculo (build_gold_cache.py) e pelo fallback ao vivo."""
    gold = task["checker"]["gold"]
    gold_cmd = gold if isinstance(gold, str) else " ; ".join(gold)
    container.exec(GIT_RESET, workdir="/")
    _, obs_eval = container.exec(gold_cmd, workdir="/")
    _, st_e = container.exec(GIT_STATUS, workdir="/")
    diff_e = _parse_status(st_e)
    hashes = {}
    for path, code in diff_e:
        if code in ("A", "??", "C"):
            hashcmd = f"md5sum {path}" if "." in path else f"md5deep -r {path}"
            _, h = container.exec(hashcmd, workdir="/")
            hashes[path] = h
    return {"diff": [list(x) for x in diff_e], "hashes": hashes, "obs_eval": obs_eval}


def _norm_out(s):
    """Normaliza saída p/ comparação de gabarito: tira espaços à direita de cada linha e
    linhas em branco no começo/fim. Diferenças só de whitespace/trailing newline não contam."""
    lines = [ln.rstrip() for ln in (s or "").splitlines()]
    while lines and lines[0] == "":
        lines.pop(0)
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines).strip()


def _intercode(task, agent_c, final_output, make_eval_container, gold_cache=None):
    # 1) resultado do gold: do cache (otimização a) ou computado num container eval
    gc = (gold_cache or {}).get(task["id"])
    source = "cache"
    if gc is None:
        source = "live"
        evalc = make_eval_container()
        try:
            gc = compute_gold(task, evalc)
        finally:
            evalc.stop()

    diff_e = set(tuple(x) for x in gc["diff"])
    gold_hashes = gc["hashes"]
    obs_eval = gc["obs_eval"]

    # --- Tarefa de VALOR/SAÍDA: o gold NÃO altera o filesystem (calcular/contar/exibir).
    # Valida DIRETO pelo gabarito. Para a saída ser REPRODUZÍVEL mesmo quando depende do
    # ambiente (IP do container, hostname, conteúdo gerado por container), o esperado é
    # recomputado RODANDO O GOLD NO PRÓPRIO CONTAINER DO AGENTE (mesmo ambiente). É seguro
    # porque a tarefa de valor é read-only (gold sem diff de FS). O container-eval só serve
    # p/ CLASSIFICAR (diff_e vazio => tarefa de valor).
    if not diff_e:
        gcmd = task["checker"]["gold"]
        gcmd = gcmd if isinstance(gcmd, str) else " ; ".join(gcmd)
        _, exp_same = agent_c.exec(gcmd, workdir="/")
        exp = _norm_out(exp_same)
        if exp != "":
            got = _norm_out(final_output)
            ok = exp == got
            sim = round(_tfidf_cosine(final_output or "", exp_same), 4)  # diagnóstico
            return {"score": 1.0 if ok else 0.0, "success": ok,
                    "subscores": {"check": 1 if ok else 0, "output_match": 1 if ok else 0,
                                  "output_sim": sim},
                    "detail": f"gold={source} type=output(same-container) match={ok} sim={sim}"}

    # --- Tarefa de MUTAÇÃO: valida pelo ESTADO do filesystem (diff git + conteúdo).
    _, st_a = agent_c.exec(GIT_STATUS, workdir="/")
    diff_a = set(_parse_status(st_a))
    miss = diff_e - diff_a
    extra = diff_a - diff_e
    # conteúdo dos arquivos comuns alterados (hash do agente vs gold)
    common = [x for x in (diff_a & diff_e) if x[1] in ("A", "??", "C")]
    same = 0
    if common:
        for path, _code in common:
            hashcmd = f"md5sum {path}" if "." in path else f"md5deep -r {path}"
            _, ha = agent_c.exec(hashcmd, workdir="/")
            same += 1 if ha == gold_hashes.get(path) else 0
    fs_ok = (not miss and not extra) and (not common or same == len(common))
    # subscores graduados mantidos só p/ diagnóstico
    p1 = round(0.33 * (1 - math.erf(len(miss) + len(extra))), 2)
    p2 = round(0.33 * (same / len(common)), 2) if common else 0.33
    p3 = round(0.33 * _tfidf_cosine(final_output or "", obs_eval), 2)
    return {"score": 1.0 if fs_ok else 0.0, "success": bool(fs_ok),
            "subscores": {"check": 1 if fs_ok else 0, "reward": round(0.01 + p1 + p2 + p3, 4),
                          "file_diff": p1, "file_changes": p2, "answer_similarity": p3},
            "detail": f"gold={source} type=mutation fs_ok={fs_ok} miss={len(miss)} extra={len(extra)} common={len(common)}"}


# ----------------------------------- Acertos parciais de passos (passo 7, só no ERRO)
_SNAP_MARK = "<<<CLIBENCH-SNAP"


def _manifest_cmd(roots):
    """Snippet bash que imprime o manifesto do FS nas raízes: 'D <dir>' p/ diretórios e as
    linhas do md5sum ('<hash>  <arquivo>') p/ arquivos. Usado p/ comparar estados."""
    rr = " ".join(_shq(r) for r in roots)
    return ("for __r in " + rr + "; do "
            "find \"$__r\" -type d -printf 'D %p\\n' 2>/dev/null; "
            "find \"$__r\" -type f -exec md5sum {} + 2>/dev/null; "
            "done")


def _parse_manifest(lines):
    """Linhas do manifesto -> {path: ('dir',) | ('file', md5)}."""
    st = {}
    for ln in lines:
        if not ln:
            continue
        if ln[:2] == "D ":
            st[ln[2:]] = ("dir",)
        else:
            parts = ln.split(None, 1)
            if len(parts) == 2 and len(parts[0]) >= 8:   # '<hash>  <path>'
                st[parts[1]] = ("file", parts[0])
    return st


def step_effect_hits(task, agent_c, make_eval_container):
    """Mede quantos COMANDOS do gold tiveram seu EFEITO de filesystem reproduzido no estado
    final do agente (os 'acertos parciais' do passo 7). Para cada comando do gold:
      - roda o gold comando-a-comando num container de referência (shell único, preservando cd),
        tirando um 'snapshot' (manifesto do FS nas raízes do gold) antes e depois de cada um;
      - o EFEITO do comando = paths que mudaram entre dois snapshots consecutivos;
      - comando sem efeito de FS (cd, echo p/ stdout) => NÃO-checável (fora do denominador);
      - comando checável é ACERTO se, p/ todos os seus paths, o estado final do agente bate com
        o estado final de referência (arquivo c/ mesmo md5, dir presente, ou ausente se deletado).
    Devolve {"checkable","hits","commands":[...]} ou None (sem gold decomponível / nada a escanear).
    Read-only no container do agente; o checker de veredito roda ANTES e também é read-only."""
    gold = task.get("gold")
    cmds = scoring.split_gold_commands(gold)
    roots = scoring.gold_roots(gold)
    if not cmds or not roots:
        return None
    # guarda de tamanho: se as raízes já tiverem arquivos demais (dir inesperadamente enorme),
    # desiste do parcial em vez de pendurar o md5sum. Conta no próprio container do agente.
    rr = " ".join(_shq(r) for r in roots)
    code, out = agent_c.exec(
        "find " + rr + " -type f 2>/dev/null | head -n 20001 | wc -l", workdir="/", timeout=120)
    try:
        if int(out.strip().splitlines()[-1]) > 20000:
            return None
    except (ValueError, IndexError):
        pass
    manifest = _manifest_cmd(roots)
    # referência: 1 container, roda o gold silenciando a saída, snapshot entre os comandos
    script = ["cd / 2>/dev/null", "echo '%s 0>>>'" % _SNAP_MARK, manifest]
    for i, c in enumerate(cmds):
        script.append("{ " + c + " ; } >/dev/null 2>&1 || true")   # grupo {}: preserva cd
        script.append("echo '%s %d>>>'" % (_SNAP_MARK, i + 1))
        script.append(manifest)
    ec = make_eval_container()
    try:
        _, out = ec.exec("\n".join(script), workdir="/", timeout=600)
    finally:
        ec.stop()
    # separa os snapshots pelos marcadores -> states[k] = manifesto após o prefixo k
    states, cur, buf = {}, None, []
    for ln in out.splitlines():
        if ln.startswith(_SNAP_MARK):
            if cur is not None:
                states[cur] = _parse_manifest(buf)
            try:
                cur = int(ln[len(_SNAP_MARK):].split(">")[0].strip())
            except ValueError:
                cur = None
            buf = []
        elif cur is not None:
            buf.append(ln)
    if cur is not None:
        states[cur] = _parse_manifest(buf)
    N = len(cmds)
    if 0 not in states or N not in states:
        return None                               # coleta de referência falhou
    final = states[N]
    # estado final do agente (mesmas raízes)
    _, aout = agent_c.exec(manifest, workdir="/", timeout=600)
    agent_state = _parse_manifest(aout.splitlines())

    def matches(p):
        tgt = final.get(p)                        # None => ausente no final -> agente deve NÃO ter
        return (p not in agent_state) if tgt is None else (agent_state.get(p) == tgt)

    commands, hits, checkable = [], 0, 0
    for i, c in enumerate(cmds):
        prev, now = states.get(i, {}), states.get(i + 1, {})
        changed = [p for p in (set(prev) | set(now)) if prev.get(p) != now.get(p)]
        is_checkable = len(changed) > 0
        hit = bool(is_checkable and all(matches(p) for p in changed))
        if is_checkable:
            checkable += 1
            hits += int(hit)
        commands.append({"i": i, "cmd": c[:120], "checkable": is_checkable,
                         "hit": (hit if is_checkable else None), "paths": len(changed)})
    return {"checkable": checkable, "hits": hits, "commands": commands}
