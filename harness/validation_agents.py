#!/usr/bin/env python3
"""Agentes DETERMINÍSTICOS de validação (sem LLM).

- GoldAgent    : oráculo que resolve cada tarefa pelo gabarito (valida setup→execução→checker).
- ScriptedAgent: agente roteirizado por tarefa, p/ SIMULAR personas do modelo avaliado.

Ambos estendem `agent.py::Agent` e são carregados pelo orchestrator (`--agent gold` /
`--agent scripted`). Os agentes de solução "de verdade" (ReplayAgent, LLMAgent) ficam em
`agent.py`.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # harness/ (p/ importar Agent)
from agent import Agent  # noqa: E402


class GoldAgent(Agent):
    """Resolve cada tarefa pelo gabarito (quando existe) — valida setup→execução→checker.
    Não é um agente de verdade; serve de piso/sanidade do pipeline."""

    def reset(self, task, archive_hint=None):
        # GoldAgent é oráculo determinístico; ignora dicas do archive (não usa prompt).
        self.task = task
        self.i = 0
        self.last_obs = ""
        ct = task["checker"]["type"]
        if ct == "intercode_reward":
            gold = task["gold"]
            cmd = gold if isinstance(gold, str) else " ; ".join(gold)
            self.plan = [("command", cmd), ("finish", None)]
        elif ct == "agentbench_match":
            self.plan = [("answer", task["checker"]["answer"])]
        elif ct in ("script_check", "agentbench_check"):
            # checker de estado unificado: resolve pela estrutura da tarefa.
            gold = task.get("gold")
            ex = task["checker"].get("example")
            if gold:                                   # custom: comando de gabarito
                self.plan = [("command", gold), ("finish", None)]
            elif ex and ex.get("lang") == "bash" and task.get("answer_required"):
                # QA (ex-agentbench_check): roda o oráculo e responde com a saída dele
                self.plan = [("command", ex["code"]), ("answer_last", None)]
            else:
                self.plan = [("finish", None)]  # state-check sem gabarito: não dá p/ oráculo
        else:
            self.plan = [("finish", None)]

    def act(self, observation):
        if observation is not None:
            self.last_obs = observation
        if self.i >= len(self.plan):
            return {"type": "finish"}
        kind, val = self.plan[self.i]
        self.i += 1
        if kind == "command":
            return {"type": "command", "command": val}
        if kind == "answer":
            return {"type": "answer", "answer": val}
        if kind == "answer_last":
            return {"type": "answer", "answer": (self.last_obs or "").strip()}
        return {"type": "finish"}


class ScriptedAgent(Agent):
    """Agente ROTEIRIZADO (sem LLM): emite, por tarefa, uma sequência de ações pré-definida,
    lida de um script {task_id: [acao, ...]}. Cada ação é um dict:
        {"command": "<bash>"}  -> roda um comando
        {"answer": "<valor>"}  -> submete a resposta ('$LAST' = última saída observada)
        {"finish": true}       -> encerra (desistência / tarefa concluída)
    Serve para SIMULAR personas do modelo avaliado (acerto enxuto, acerto redundante, erro por
    desistência, acerto parcial, flailing até o teto de passos) e exercitar a pontuação
    ponta-a-ponta no harness real. Esgotado o roteiro (ou id ausente), devolve `finish`.
    Mesma família do GoldAgent/ReplayAgent: determinístico, zero inferência."""

    def __init__(self, script):
        self.script = script or {}

    def reset(self, task, archive_hint=None):
        self.plan = list(self.script.get(task["id"], []))
        self.i = 0
        self.last_obs = ""

    def act(self, observation):
        if observation is not None:
            self.last_obs = observation
        if self.i >= len(self.plan):
            return {"type": "finish"}
        a = self.plan[self.i]
        self.i += 1
        if "command" in a:
            return {"type": "command", "command": a["command"]}
        if "answer" in a:
            ans = a["answer"]
            if ans == "$LAST":
                ans = (self.last_obs or "").strip()
            return {"type": "answer", "answer": ans}
        return {"type": "finish"}
