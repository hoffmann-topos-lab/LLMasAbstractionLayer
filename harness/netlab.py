#!/usr/bin/env python3
"""Mini laboratório de rede para as tarefas de Rede/Config (ideia do docker-compose).
Sobe uma rede docker user-defined --internal (sem internet) com 3 peers de serviço,
alcançáveis por DNS do docker (web, api, cache). O orquestrador conecta o container do
agente nessa rede com o alias 'agent'. Peers são read-only e compartilhados na rodada.

Topologia:
  web   : HTTP em :80  servindo /www (index.html -> 'token=ALPHA123', secret.txt -> 'S3CRET')
  api   : HTTP em :8000 servindo /www (index.html -> 'api-ok')
  cache : listener TCP em :6379 (aceita conexões; para testes de 'porta aberta')
"""
import time
import uuid
import subprocess
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from docker_env import Container, _run

PEERS = [
    ("web", ["bash", "-c",
             "mkdir -p /www && printf 'token=ALPHA123\\n' > /www/index.html && "
             "printf 'S3CRET\\n' > /www/secret.txt && cd /www && exec python3 -m http.server 80"]),
    ("api", ["bash", "-c",
             "mkdir -p /www && printf 'api-ok\\n' > /www/index.html && cd /www && exec python3 -m http.server 8000"]),
    ("cache", ["bash", "-c",
               "exec python3 -c \"import socketserver as S; S.TCPServer.allow_reuse_address=True; "
               "S.TCPServer(('',6379), S.BaseRequestHandler).serve_forever()\""]),
]


def up(image, timeout=30):
    net = f"clibench_net_{uuid.uuid4().hex[:8]}"
    p = _run(["docker", "network", "create", "--internal", net])
    if p.returncode != 0:
        raise RuntimeError(f"network create failed: {p.stderr}")
    peers = []
    for alias, cmd in PEERS:
        c = Container(image, name=f"clibench_peer_{alias}_{uuid.uuid4().hex[:6]}",
                      network=net, aliases=[alias], cmd=cmd)
        c.start()
        peers.append(c)
    # esperar o web responder
    webname = peers[0].name
    deadline = time.time() + timeout
    ready = False
    while time.time() < deadline:
        r = _run(["docker", "exec", webname, "bash", "-c", "curl -s http://localhost:80/ 2>/dev/null"])
        if "token=ALPHA123" in r.stdout:
            ready = True
            break
        time.sleep(1)
    if not ready:
        down({"network": net, "peers": peers})
        raise RuntimeError("netlab: peers did not become ready in time")
    return {"network": net, "peers": peers}


def down(lab):
    for c in lab.get("peers", []):
        try:
            c.stop()
        except Exception:
            pass
    _run(["docker", "network", "rm", lab["network"]])


if __name__ == "__main__":  # teste manual rápido
    lab = up("clibench-ubuntu:0.1")
    print("netlab up:", lab["network"], [c.name for c in lab["peers"]])
    down(lab)
    print("netlab down")
