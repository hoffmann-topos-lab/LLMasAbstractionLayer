#!/usr/bin/env python3
"""Agentes. Interface comum:
  reset(task)                -> prepara para uma nova tarefa
  act(observation) -> dict   -> {"type": "command"|"answer"|"finish", "command"|"answer": ...}
A latência de "pensar" (inferência) é medida pelo orquestrador ao redor de act().

- ReplayAgent: replica uma solução correta já existente no archive (sem LLM).
- LLMAgent: agente LLM via API OpenAI-compatível (Ollama).

Os agentes DETERMINÍSTICOS de validação (GoldAgent, ScriptedAgent) ficam em
`harness/validation_agents.py` (separados dos agentes de solução); o orchestrator os usa
com --agent gold / --agent scripted.
"""


def _trim_messages(messages, keep_pairs):
    """Janela deslizante de contexto: mantém o preâmbulo (system + 1ª msg = a tarefa) e as
    últimas keep_pairs rodadas (2 msgs cada: ação do assistant + observação). Impede o
    contexto crescer sem limite em tarefas longas/looping (era o que estourava tokens no
    3B/CPU e derrubava a velocidade). Remove em PARES do meio e nunca deixa o tail começar
    por um `role:tool` órfão (quebraria a API no modo tools)."""
    if not keep_pairs or keep_pairs <= 0:
        return messages
    preamble = 2
    if len(messages) <= preamble + 2 * keep_pairs:
        return messages
    tail = messages[-2 * keep_pairs:]
    while tail and tail[0].get("role") == "tool":
        tail = tail[1:]
    return messages[:preamble] + tail


class StagnationGuard:
    """Detecta o agente 'patinando': repetindo comandos ou obtendo exatamente a MESMA saída
    passo após passo sem NUNCA emitir ação terminal. Era o buraco de tempo nº1 do run
    interrompido — o modelo fraco acha o resultado cedo (passo 0-1) e continua re-rodando
    variações do mesmo comando até o teto de passos (20), a ~30-85s de inferência cada.

    Observa cada comando EXECUTADO e sua saída. Conta passos estagnados consecutivos (comando
    já rodado OU saída idêntica à anterior); um passo genuinamente produtivo (comando novo E
    saída nova) zera o contador. Depois de `nudge_after` estagnados pede UMA cutucada p/ o
    agente encerrar; persistindo até `finish_after`, força `finish` (o checker ainda roda e
    pontua o estado atual — p/ as tarefas read-only já corretas isso preserva o acerto).

    Saída VAZIA não conta como "saída idêntica à anterior" (2026-11-20): nas tarefas longas de
    operação, mkdir/cp/chmod/`echo > arquivo` em sequência não imprimem nada e eram tratados como
    patinar — no run 20261115-183110, 42% das tentativas longas deram `finish` logo após essa
    cutucada (mediana ~4 de ~18 passos necessários). Comando repetido continua contando.

    Puro (sem I/O) p/ ser testável offline. nudge_after/finish_after = 0 desliga a guarda."""

    def __init__(self, nudge_after=2, finish_after=3):
        self.nudge_after = nudge_after
        self.finish_after = finish_after
        self.seen = set()        # comandos normalizados já executados nesta tarefa
        self.last_output = None   # saída do comando anterior
        self.stall = 0            # passos estagnados consecutivos
        self.nudged = False       # já cutucamos uma vez?

    @staticmethod
    def _norm(s):
        return " ".join((s or "").split())

    def record(self, command, output):
        """Registra um passo de comando e retorna 'ok' | 'nudge' | 'finish'."""
        if not self.nudge_after and not self.finish_after:
            return "ok"
        cmd = self._norm(command)
        out = output if output is not None else ""
        same_output = bool(out.strip()) and self.last_output is not None and out == self.last_output
        stalled = (cmd in self.seen) or same_output
        self.seen.add(cmd)
        self.last_output = out
        self.stall = self.stall + 1 if stalled else 0
        if self.finish_after and self.stall >= self.finish_after:
            return "finish"
        if self.nudge_after and self.stall >= self.nudge_after and not self.nudged:
            self.nudged = True
            return "nudge"
        return "ok"


def stall_nudge_message(answer_required):
    """Texto da cutucada da guarda de estagnação. Em tarefa de QA, manda encerrar com a resposta.
    Em tarefa de OPERAÇÃO não manda parar (2026-11-20): o 'STOP now: finish' fazia o modelo fraco
    abandonar tarefas longas pela metade — manda seguir para o próximo passo que falta."""
    if answer_required:
        return ("You already ran this command / got exactly this same result. If you already "
                "have the value the task asks for, STOP now: reply 'Answer: <value>'. "
                "Do NOT repeat commands you already ran.")
    return ("You already ran this command / got exactly this same result. Do NOT repeat commands "
            "you already ran. Re-read the task statement, find the next required step that is "
            "still missing, and run it. Reply 'Action: finish' only after EVERY step the task "
            "asks for has been done.")


class Agent:
    def reset(self, task):
        raise NotImplementedError

    def act(self, observation):
        raise NotImplementedError


class ReplayAgent(Agent):
    """Replica uma solução CORRETA já existente no archive (cache hit 1-para-1): emite os
    comandos salvos, um por passo, e então submete a resposta (tarefa de QA) ou `finish`
    (tarefa de operação). NÃO chama o LLM — zero inferência. Os passos vêm de
    archive.solution_steps(entry, task)."""

    def reset(self, task, solution_steps=None, archive_hint=None):
        self.task = task
        self.steps = list(solution_steps or [])
        self.i = 0
        self.last_obs = ""

    def act(self, observation):
        if observation is not None:
            self.last_obs = observation
        if self.i >= len(self.steps):
            return {"type": "finish"}
        kind, val = self.steps[self.i]
        self.i += 1
        if kind == "command":
            return {"type": "command", "command": val}
        if kind == "answer":
            return {"type": "answer", "answer": val}
        return {"type": "finish"}


class LLMAgent(Agent):
    """Agente LLM via API OpenAI-compatível (Ollama). Sem memória entre tarefas.
    protocolo: 'tools' (function calling), 'react' (texto parseado) ou 'auto'
    (tenta tools; se o modelo não emitir tool_calls no 1º turno, cai p/ ReAct)."""

    def __init__(self, model, base_url="http://localhost:11434/v1", api_key="ollama",
                 protocol="react", temperature=0.0, max_obs_chars=4000,
                 infer_timeout=120.0, max_tokens=512, max_history=6):
        import prompts  # noqa
        from openai import OpenAI
        self.prompts = prompts
        self.model = model
        self.protocol = protocol
        self.temperature = temperature
        self.max_obs_chars = max_obs_chars
        self.max_tokens = max_tokens      # teto de tokens de SAÍDA por geração
        self.max_history = max_history    # rodadas (ação+obs) mantidas no contexto
        # timeout explícito + SEM retries: uma chamada pendurada ao Ollama não trava o run
        # (era o buraco de 3h). O orquestrador ainda põe um backstop com asyncio.wait_for.
        self.client = OpenAI(base_url=base_url, api_key=api_key or "ollama",
                             timeout=infer_timeout, max_retries=0)

    def reset(self, task, archive_hint=None):
        self.task = task
        self.archive_hint = archive_hint
        self.turn = 0
        self.auto = (self.protocol == "auto")
        self.mode = "tools" if self.protocol in ("tools", "auto") else "react"
        self.pending_tool_id = None
        self.last_usage = None
        self.last_content = ""    # texto bruto do último turno do modelo (-> raciocínio no traj)
        sysmsg = self.prompts.SYSTEM_TOOLS if self.mode == "tools" else self.prompts.SYSTEM_REACT
        self.messages = [
            {"role": "system", "content": sysmsg},
            {"role": "user", "content": self.prompts.task_user_message(task, archive_hint)},
        ]

    # ---- API helpers ----
    def _chat(self, tools=None):
        kwargs = {"model": self.model, "messages": self.messages, "temperature": self.temperature}
        if self.max_tokens:
            kwargs["max_tokens"] = self.max_tokens
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        resp = self.client.chat.completions.create(**kwargs)
        self.last_usage = getattr(resp, "usage", None)
        return resp.choices[0].message

    def _usage(self):
        """Metadados do turno anexados a toda ação: tokens + raciocínio do modelo (`thought`)."""
        out = {"thought": self.prompts.extract_thought(getattr(self, "last_content", ""))}
        u = self.last_usage
        if u:
            out["tokens_in"] = getattr(u, "prompt_tokens", None)
            out["tokens_out"] = getattr(u, "completion_tokens", None)
        return out

    def _append_observation(self, obs):
        obs = obs if obs is not None else ""
        if len(obs) > self.max_obs_chars:
            obs = obs[:self.max_obs_chars] + "\n[output truncado]"
        if not obs:
            obs = "(sem saída)"
        if self.mode == "tools" and self.pending_tool_id:
            self.messages.append({"role": "tool", "tool_call_id": self.pending_tool_id, "content": obs})
            self.pending_tool_id = None
        else:
            self.messages.append({"role": "user", "content": f"Observation:\n{obs}"})

    def _switch_to_react(self):
        self.mode = "react"
        self.pending_tool_id = None
        self.messages = [
            {"role": "system", "content": self.prompts.SYSTEM_REACT},
            {"role": "user", "content": self.prompts.task_user_message(
                self.task, getattr(self, "archive_hint", None))},
        ]

    def _act_tools(self):
        import json
        msg = self._chat(tools=self.prompts.OPENAI_TOOLS)
        tcs = list(getattr(msg, "tool_calls", None) or [])
        self.last_content = msg.content or ""
        asst = {"role": "assistant", "content": msg.content or ""}
        if tcs:
            tc = tcs[0]
            asst["tool_calls"] = [{"id": tc.id, "type": "function",
                                   "function": {"name": tc.function.name, "arguments": tc.function.arguments}}]
        self.messages.append(asst)
        if not tcs:
            return None
        tc = tcs[0]
        self.pending_tool_id = tc.id
        try:
            args = json.loads(tc.function.arguments or "{}")
        except Exception:
            args = {}
        name = tc.function.name
        if name == "user_command":
            return {"type": "command", "command": args.get("command", "")}
        if name == "answer":
            return {"type": "answer", "answer": args.get("answer", "")}
        if name == "finish":
            return {"type": "finish"}
        return None  # tool desconhecida -> nudge (o observation resolve o tool_call pendente)

    def _act_react(self):
        msg = self._chat(tools=None)
        content = msg.content or ""
        self.last_content = content
        self.messages.append({"role": "assistant", "content": content})
        return self.prompts.parse_react(content)

    def act(self, observation):
        if observation is not None:
            self._append_observation(observation)
        self.messages = _trim_messages(self.messages, self.max_history)
        self.turn += 1
        if self.mode == "tools":
            action = self._act_tools()
            if action is None and self.auto and self.turn == 1:
                self._switch_to_react()
                action = self._act_react()
            if action is None:
                return {"type": "nudge", "message": "Please call exactly one of the provided tools.", **self._usage()}
            return {**action, **self._usage()}
        else:
            action = self._act_react()
            if action is None:
                return {"type": "nudge",
                        "message": "Invalid format. Use 'Action: user_command' + 'Action Input: <cmd>', or 'Answer: <x>', or 'Action: finish'.",
                        **self._usage()}
            return {**action, **self._usage()}
