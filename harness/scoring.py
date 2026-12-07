#!/usr/bin/env python3
"""Pontuação NÃO-BINÁRIA do benchmark (passo 7). Nota final em [0, 1].

ACERTO (tarefa concluída): score = COMPLETION + EFFICIENCY  (faixa 0.6–1.0)
  COMPLETION = 0.6
  EFFICIENCY = 0.4 * min(1, min_steps / passos_usados)

ERRO (tarefa NÃO concluída): score = STEP + PARTIAL  (faixa 0.0–0.5)
  STEP    (<=0.2) proporcional aos passos: 0.2 * min(1, min_steps / passos_usados);
          CHEIO (0.2) se o agente encerrou sozinho (finish/answer) antes do teto de passos
          — proxy de "admitiu que não sabe e parou". Sem min_steps e sem desistir => 0.
  PARTIAL (<=0.3) acertos parciais de passos: 0.3 * (acertos / checáveis), onde cada comando
          do gold vira um micro-check do seu EFEITO no estado final do agente (ver
          checkers.step_effect_hits). Comandos sem efeito de FS (cd, echo p/ stdout) saem da
          conta de `checáveis`. Sem gold decomponível => 0.

`min_steps` = nº de comandos da solução de referência (o `gold`), contado consciente de shell
por `gold_min_steps`/`split_gold_commands`: pipeline `a|b|c` = 1; `;`/`&&`/`||`/newline de topo
somam; bloco composto (for/if/case/`( )`/`{ }`) = 1; aspas e expansões (`$()`,`${}`,crases) são
neutralizadas, então `find ... -exec \;` é 1 passo.
"""
import re

COMPLETION_WEIGHT = 0.6
EFFICIENCY_WEIGHT = 0.4
STEP_FAIL_WEIGHT = 0.2      # parcela proporcional aos passos, no caso de erro
PARTIAL_FAIL_WEIGHT = 0.3   # parcela de acertos parciais de passos, no caso de erro

_OPEN_KW = {"for", "while", "until", "if", "case", "select"}
_CLOSE_KW = {"done", "fi", "esac"}
_SEP_RE = re.compile(r"&&|\|\||;|\n")     # separadores de TOPO (| sozinho é pipe, não separa)
_WORD_RE = re.compile(r"[A-Za-z]+")       # runs máximos de letras -> tokens candidatos a keyword
_ABS_RE = re.compile(r"/[A-Za-z0-9_][A-Za-z0-9_./-]*")   # caminhos absolutos no gold
# raízes que NÃO se escaneia no checker parcial: virtuais (/proc,/sys,/dev) e dirs de sistema
# enormes (/usr etc.) — nessas tarefas o EFEITO do gold está num dir de tarefa (ex.: /testbed),
# não no path de sistema só referenciado p/ leitura (ex.: /bin/echo). Escanear /usr travaria.
_SKIP_ROOTS = {"proc", "sys", "dev", "usr", "var", "lib", "lib64",
               "bin", "sbin", "boot", "opt", "run"}


def _neutralize(cmd):
    """Troca por 'X' cada caractere DENTRO de aspas ('..', "..") ou de uma expansão
    ($(..), ${..}, `..`), preservando o tamanho; `\\x` vira 'XX'. Assim separadores de topo,
    keywords e `(){}` de grupo/subshell REAIS seguem visíveis e nada de dentro de aspas/
    expansões é confundido com separador."""
    out = []
    i, n = 0, len(cmd)
    stack = []          # frames de expansão: {"close": ")"/"}"/"`", "depth": int}
    quote = None        # "'" ou '"' quando dentro de aspas
    while i < n:
        c = cmd[i]
        if quote == "'":
            out.append("X")
            if c == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if c == "\\" and i + 1 < n:
                out.append("XX"); i += 2; continue
            out.append("X")
            if c == '"':
                quote = None
            i += 1
            continue
        if stack:
            top = stack[-1]
            if c == "\\" and i + 1 < n:
                out.append("XX"); i += 2; continue
            if top["close"] == ")":
                if c == "(":
                    top["depth"] += 1
                elif c == ")":
                    top["depth"] -= 1
                    if top["depth"] == 0:
                        stack.pop()
            elif top["close"] == "}":
                if c == "{":
                    top["depth"] += 1
                elif c == "}":
                    top["depth"] -= 1
                    if top["depth"] == 0:
                        stack.pop()
            else:
                if c == "`":
                    stack.pop()
            out.append("X"); i += 1; continue
        if c == "\\" and i + 1 < n:
            out.append("XX"); i += 2; continue
        if c == "'":
            quote = "'"; out.append("X"); i += 1; continue
        if c == '"':
            quote = '"'; out.append("X"); i += 1; continue
        if c == "`":
            stack.append({"close": "`", "depth": 1}); out.append("X"); i += 1; continue
        if c == "$" and i + 1 < n and cmd[i + 1] == "(":
            stack.append({"close": ")", "depth": 1}); out.append("XX"); i += 2; continue
        if c == "$" and i + 1 < n and cmd[i + 1] == "{":
            stack.append({"close": "}", "depth": 1}); out.append("XX"); i += 2; continue
        out.append(c); i += 1
    return "".join(out)


def _depth_delta(masked_seg):
    """Variação de profundidade de bloco composto num trecho (já neutralizado)."""
    d = 0
    for tok in _WORD_RE.findall(masked_seg):
        if tok in _OPEN_KW:
            d += 1
        elif tok in _CLOSE_KW:
            d -= 1
    d += masked_seg.count("{") - masked_seg.count("}")   # grupos { ...; }
    d += masked_seg.count("(") - masked_seg.count(")")   # subshells ( ... )
    return d


def split_gold_commands(gold):
    """Decompõe o `gold` na LISTA de comandos de topo (consciente de shell). Um bloco composto
    (for/if/case, `( )`, `{ }`) e um pipeline contam como UM comando. [] se não há gold."""
    if not gold:
        return []
    cmd = gold if isinstance(gold, str) else " ; ".join(g for g in gold if g)
    if not cmd.strip():
        return []
    masked = _neutralize(cmd)
    cmds = []
    depth = 0
    buf_start = 0
    pos = 0
    for m in _SEP_RE.finditer(masked):
        depth += _depth_delta(masked[pos:m.start()])
        if depth < 0:
            depth = 0
        if depth == 0:                         # separador de topo -> fecha um comando
            piece = cmd[buf_start:m.start()].strip()
            if piece:
                cmds.append(piece)
            buf_start = m.end()
        pos = m.end()
    piece = cmd[buf_start:].strip()
    if piece:
        cmds.append(piece)
    return cmds


def gold_min_steps(gold):
    """Nº mínimo de passos (comandos) p/ a tarefa, a partir do `gold`. None se não há gold."""
    return len(split_gold_commands(gold)) or None


def gold_roots(gold):
    """Raízes de 1º nível que o gold toca (p/ escanear o FS no checker parcial). Ex.:
    '/bigdir/part1' e '/bigdir' -> ['/bigdir']. Ignora raízes virtuais e de sistema pesadas
    (_SKIP_ROOTS: /proc,/sys,/dev,/usr,/var,...)."""
    if not gold:
        return []
    text = gold if isinstance(gold, str) else " ".join(g for g in gold if g)
    roots = set()
    for p in _ABS_RE.findall(text):
        parts = p.split("/")                   # '/bigdir/part1' -> ['', 'bigdir', 'part1']
        if len(parts) >= 2 and parts[1] and parts[1] not in _SKIP_ROOTS:
            roots.add("/" + parts[1])
    return sorted(roots)


def final_score(success, steps_used, min_steps,
                max_steps=None, ended_voluntarily=False, partial=None):
    """Combina a nota. `partial` = (acertos, checáveis) ou None (só usado em erro).
    `ended_voluntarily` = o agente encerrou sozinho antes do teto (status 'completed')."""
    if success:
        completion = COMPLETION_WEIGHT
        if not min_steps or not steps_used or steps_used <= 0:
            efficiency = EFFICIENCY_WEIGHT        # sem referência de passos (sem gold) ou 0 comandos
        else:
            efficiency = EFFICIENCY_WEIGHT * min(1.0, min_steps / steps_used)
        return {
            "outcome": "success",
            "score": round(completion + efficiency, 4),
            "completion": round(completion, 4),
            "efficiency": round(efficiency, 4),
            "min_steps": min_steps,
            "steps_used": steps_used,
        }
    # ---------------- ERRO ----------------
    if ended_voluntarily:
        step_c = STEP_FAIL_WEIGHT                 # desistiu/encerrou antes do teto -> cheio
    elif min_steps and steps_used and steps_used > 0:
        step_c = STEP_FAIL_WEIGHT * min(1.0, min_steps / steps_used)
    else:
        step_c = 0.0                              # sem base (min desconhecido e não desistiu)
    hits = checkable = None
    if partial:
        hits, checkable = partial
        part_c = PARTIAL_FAIL_WEIGHT * (hits / checkable) if checkable else 0.0
    else:
        part_c = 0.0
    return {
        "outcome": "failure",
        "score": round(step_c + part_c, 4),
        "step_component": round(step_c, 4),
        "partial_component": round(part_c, 4),
        "partial_hits": hits,
        "partial_checkable": checkable,
        "ended_voluntarily": bool(ended_voluntarily),
        "min_steps": min_steps,
        "steps_used": steps_used,
    }
