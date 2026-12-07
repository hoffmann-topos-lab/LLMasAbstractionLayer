#!/usr/bin/env python3
"""
MCP server do benchmark CLI — roda DENTRO do container da tarefa.
Expõe a tool `user_command`, que executa comandos num **shell bash persistente**
(preserva cwd, variáveis de ambiente e estado entre turnos do agente).

É a "camada de abstração" sob medição: o round-trip da tool entra na conta da
latência. O orquestrador (no host) fala MCP via `docker exec -i ... mcp_server.py`.

Env vars:
  MCP_WORKDIR          cwd inicial do shell            (default /root)
  MCP_COMMAND_TIMEOUT  timeout por comando, segundos   (default 480)
  MCP_ACTIONS_LOG      caminho do log de ações (jsonl) (opcional)
"""
import os
import sys
import json
import time
import uuid
import queue
import signal
import threading
import subprocess
import asyncio
from datetime import datetime, timezone

from mcp.server import Server, NotificationOptions
from mcp.server.stdio import stdio_server
from mcp.server.models import InitializationOptions
from mcp.types import Tool, TextContent

WORKDIR = os.environ.get("MCP_WORKDIR", "/root")
COMMAND_TIMEOUT = float(os.environ.get("MCP_COMMAND_TIMEOUT", "480"))
ACTIONS_LOG = os.environ.get("MCP_ACTIONS_LOG", "")
CONTAINER = os.environ.get("HOSTNAME", "")
OUTPUT_LIMIT = int(os.environ.get("MCP_OUTPUT_LIMIT", "100000"))  # bytes de saída devolvidos


def log_action(entry):
    if not ACTIONS_LOG:
        return
    try:
        os.makedirs(os.path.dirname(ACTIONS_LOG), exist_ok=True)
        entry["container"] = CONTAINER
        entry["timestamp"] = datetime.now(timezone.utc).isoformat()
        with open(ACTIONS_LOG, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass


class PersistentShell:
    """bash de vida longa; stderr é mesclado ao stdout. Cada comando é delimitado
    por um sentinel que também carrega o exit code."""

    def __init__(self, cwd):
        self.cwd = cwd
        self._lock = threading.Lock()
        self._start()

    def _start(self):
        os.makedirs(self.cwd, exist_ok=True)
        self.proc = subprocess.Popen(
            ["bash", "--noprofile", "--norc"],
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            text=True,
        )
        self._q = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _read_loop(self):
        try:
            for line in iter(self.proc.stdout.readline, ""):
                self._q.put(line)
        except Exception:
            pass
        finally:
            self._q.put(None)  # EOF

    def run(self, command, timeout):
        """Executa um comando; devolve (output, exit_code, timed_out)."""
        with self._lock:
            marker = f"__CMD_DONE_{uuid.uuid4().hex}__"
            # roda o comando e imprime 'MARKER <exit_code>' ao final
            payload = f"{command}\nprintf '\\n{marker} %d\\n' $?\n"
            try:
                self.proc.stdin.write(payload)
                self.proc.stdin.flush()
            except BrokenPipeError:
                self._restart()
                return ("[shell reiniciado: pipe quebrado]", 1, False)

            out = []
            exit_code = None
            timed_out = False
            deadline = time.time() + timeout
            total = 0
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    timed_out = True
                    break
                try:
                    line = self._q.get(timeout=min(remaining, 1.0))
                except queue.Empty:
                    continue
                if line is None:  # EOF (shell morreu)
                    break
                if marker in line:
                    try:
                        exit_code = int(line.strip().split()[-1])
                    except Exception:
                        exit_code = None
                    break
                total += len(line)
                if total <= OUTPUT_LIMIT:
                    out.append(line)
                elif total - len(line) <= OUTPUT_LIMIT:
                    out.append("\n[output truncado]\n")

            if timed_out:
                self._restart()  # não dá p/ cancelar só o comando num shell persistente
                return ("".join(out) + f"\n[command exceeded {timeout:.0f}s and was interrupted]", 124, True)

            return ("".join(out), exit_code if exit_code is not None else -1, False)

    def _restart(self):
        try:
            self.proc.kill()
        except Exception:
            pass
        self._start()


server = Server("clibench-mcp")
shell = PersistentShell(WORKDIR)


@server.list_tools()
async def list_tools():
    return [
        Tool(
            name="user_command",
            description="Run a command in the Linux terminal (persistent bash shell; cwd and variables are kept across calls). Returns the combined output (stdout+stderr) and the exit code.",
            inputSchema={
                "type": "object",
                "properties": {"command": {"type": "string", "description": "The bash command to run."}},
                "required": ["command"],
            },
        )
    ]


@server.call_tool()
async def call_tool(name, arguments):
    if name != "user_command":
        return [TextContent(type="text", text=f"Error: unknown tool {name}")]
    cmd = arguments["command"]
    t0 = time.time()
    output, exit_code, timed_out = await asyncio.to_thread(shell.run, cmd, COMMAND_TIMEOUT)
    dt = time.time() - t0
    log_action({"tool": "user_command", "command": cmd, "exit_code": exit_code,
                "command_latency_s": round(dt, 3), "timed_out": timed_out})
    text = f"STDOUT/STDERR:\n{output}\n\nEXIT CODE: {exit_code}"
    return [TextContent(type="text", text=text)]


async def main():
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda: os._exit(0))
        except NotImplementedError:
            pass
    async with stdio_server() as (read, write):
        await server.run(
            read, write,
            InitializationOptions(
                server_name="clibench-mcp",
                server_version="0.1.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )


if __name__ == "__main__":
    asyncio.run(main())
