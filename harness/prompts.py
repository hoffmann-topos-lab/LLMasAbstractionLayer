#!/usr/bin/env python3
import re

SYSTEM_TOOLS = """You are an expert operating an Ubuntu Linux command line to accomplish a task.
You act ONLY by calling the provided tools. Each turn: think briefly, then call exactly one tool.
- `user_command`: run a bash command; you get back its combined stdout/stderr and exit code.
  Work step by step: inspect each result and adapt. Commands must be non-interactive.
  If you do not know how a program works or which options it accepts, do NOT guess: run \
`<program> --help` first and read it.
- `answer`: submit the final result of a QUESTION. Pass ONLY the exact value — a single number \
or word — with no sentence, label, units, quotes, or explanation.
- `finish`: end the task once the requested work is already done.

The task header says whether it is "a question to answer" or "operations to perform" — follow it:
- QUESTION ("how many", "tell me", "what is", "return 'yes'/'no'"): run the command(s) to compute \
the value, then on the NEXT turn call `answer` with exactly that value. NEVER call `finish` for a \
question — `finish` submits no value and the task is scored as FAILED.
  Example: "how many times did Alice sell a stock?" -> run `grep -c "Alice | Sell" /usr/stock.log`, \
see `137`, then call `answer` with "137" (not "finish", not "Alice sold 137 times").
- OPERATIONS — this covers BOTH changing the system (create/move/edit/delete files) AND producing \
a computed result (count, convert, hash, list, sort, filter, find, ...): run the command that \
yields the result or makes the change, and as soon as its output shows the correct result, call \
`finish`. The last command's output and the resulting filesystem are what get scored — you do NOT \
submit a value for these.

STOP AS SOON AS YOU ARE DONE. Once a command has produced the result the task asks for, end \
immediately (`answer` or `finish`). Do NOT re-run a command you already ran, and do NOT \
"double-check" a result you already have — repeating yourself wastes the attempt and the task is \
cut off for stalling.

If the task message ends with a block titled "Your PREVIOUS attempts on THIS EXACT task FAILED", \
those are YOUR OWN earlier attempts on this very task that scored low/zero. Do NOT repeat those \
commands or answers — diagnose why they failed and take a genuinely different approach.

If the task message ends with a block titled "Here are CORRECT solutions to OTHER tasks", those \
are known-good solutions to DIFFERENT but related tasks (same category as yours, or the ones most \
similar to yours). Use them as guidance for which tools and patterns tend to work — do NOT copy \
them verbatim; adapt the approach to THIS task's own paths, names and values."""

SYSTEM_REACT = """You are an expert operating an Ubuntu Linux command line to accomplish a task.
Each turn, reply in EXACTLY this format and nothing else:

Thought: <brief reasoning>
Action: user_command
Action Input: <one bash command; use a ```bash ... ``` block if multi-line>

Then you will see the command's combined stdout/stderr and exit code as an "Observation:".
Work step by step, inspect each result, and adapt. Commands must be non-interactive.
If you do not know how a program works or which options it accepts, do NOT guess: run
`<program> --help` first and read it.

The task header says whether it is "a question to answer" or "operations to perform". When you are
done, END the task instead of running another command:
- QUESTION ("how many", "tell me", "what is", "return 'yes'/'no'"): once you have computed the
  value, reply instead with JUST:
Answer: <the exact value — a single number or word, no sentence, label, units or quotes>
  NEVER reply `Action: finish` for a question — it submits nothing and is scored as FAILED.
- OPERATIONS (both changing the system — create/move/edit/delete — AND producing a computed result:
  count, convert, hash, list, sort, filter, find, ...): run the command that yields the result or
  makes the change; as soon as its output is correct, reply with JUST:
Action: finish
  The last command's output and the resulting filesystem are what get scored — you do NOT submit a
  value for these.

STOP AS SOON AS YOU ARE DONE. Once a command has produced the result the task asks for, end on the
NEXT turn (`Answer:` or `Action: finish`). Do NOT re-run a command you already ran, and do NOT
"double-check" a result you already have — repeating yourself wastes the attempt and the run is cut
off for stalling.
Output only that format — no extra prose, no markdown headers.

If the task message ends with a block titled "Your PREVIOUS attempts on THIS EXACT task FAILED",
those are YOUR OWN earlier attempts on this very task that scored low/zero. Do NOT repeat those
commands or answers — diagnose why they failed and take a genuinely different approach.

If the task message ends with a block titled "Here are CORRECT solutions to OTHER tasks", those
are known-good solutions to DIFFERENT but related tasks (same category as yours, or the ones most
similar to yours). Use them as guidance for which tools and patterns tend to work — do NOT copy
them verbatim; adapt the approach to THIS task's own paths, names and values."""


def task_user_message(task, archive_hint=None):
    """Mensagem da tarefa; o bloco do archive (se houver) ENCERRA a mensagem."""
    kind = "a question to answer" if task.get("answer_required") else "operations to perform"
    msg = f"New task ({kind}) on a fresh Ubuntu system:\n\n{task['instruction']}"
    if archive_hint:
        msg += "\n\n---\n" + archive_hint
    return msg


# "comando" que na verdade é scaffolding ReAct mal-posto pelo modelo fraco (ex.: 'Action
# Input:' vazio seguido de 'Thought: ...' capturado como comando). NUNCA executar como shell.
_SCAFFOLD_CMD = re.compile(r"^\s*(thought|observation|action\s*input|action|answer)\s*:", re.I)


def extract_thought(text, limit=2000):
    """Raciocínio do modelo num turno, p/ gravar no traj/archive (não afeta a ação).
    ReAct: o trecho após 'Thought:' (até a ação); sem esse rótulo, o texto livre que vem
    antes da ação. Modo tools: o `content` que acompanha a tool_call. None se não houver."""
    if not text:
        return None
    m = re.search(r"(?is)Thought\s*:\s*(.+?)(?=\n\s*(?:Action(?:\s*Input)?|Answer|Observation)\s*:|```|$)", text)
    t = m.group(1) if m else re.split(r"(?im)^\s*(?:Action(?:\s*Input)?|Answer|Observation)\s*:|```", text, maxsplit=1)[0]
    t = t.strip()
    return t[:limit] or None


def parse_react(text):
    """Extrai a ação do texto do modelo. Retorna dict de ação ou None (não parseável)."""
    if not text:
        return None
    # intenção de comando: bloco ```bash``` tem prioridade, senão a linha 'Action Input:'
    cmd = None
    mb = re.search(r"```(?:bash|sh)?\s*\n(.*?)```", text, re.S)
    if mb:
        cmd = mb.group(1).strip()
    else:
        mi = re.search(r"(?is)Action\s*Input\s*:\s*(.+?)(?:\n\s*(?:Thought|Observation|Action)\s*:|$)", text)
        if mi:
            cmd = mi.group(1).strip().strip("`")
    # descarta um "comando" que é só scaffolding (o modelo pôs raciocínio onde ia o comando):
    # vira não-parseável -> o orquestrador cutuca o formato em vez de rodar lixo como shell.
    if cmd and _SCAFFOLD_CMD.match(cmd):
        cmd = None
    if cmd:
        if cmd.lower().strip() in ("finish", "done"):
            return {"type": "finish"}
        return {"type": "command", "command": cmd}
    # resposta
    ma = re.search(r"(?is)\bAnswer\s*:\s*(.+?)(?:\n\s*(?:Thought|Action|Observation)\s*:|$)", text)
    if ma:
        return {"type": "answer", "answer": ma.group(1).strip()}
    # finish
    if re.search(r"(?im)^\s*Action\s*:\s*finish\b", text):
        return {"type": "finish"}
    return None


OPENAI_TOOLS = [
    {"type": "function", "function": {
        "name": "user_command",
        "description": "Run a bash command in the Ubuntu shell and get its combined stdout/stderr and exit code.",
        "parameters": {"type": "object",
                       "properties": {"command": {"type": "string", "description": "The bash command to run."}},
                       "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "finish",
        "description": "Signal that the requested operations are complete.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "answer",
        "description": "Provide the exact answer to the question.",
        "parameters": {"type": "object",
                       "properties": {"answer": {"type": "string", "description": "The exact answer value."}},
                       "required": ["answer"]}}},
]
