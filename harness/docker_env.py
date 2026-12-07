#!/usr/bin/env python3
"""Wrapper fino sobre o CLI do Docker para o ciclo de vida do container da tarefa.
Nada do conteúdo das fontes é executado no host; tudo roda dentro do container."""
import subprocess
import uuid
import shlex


def _run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, **kw)


class Container:
    def __init__(self, image, name=None, network="none", aliases=None, cmd=None):
        self.image = image
        self.name = name or f"clibench_{uuid.uuid4().hex[:12]}"
        self.network = network
        self.aliases = aliases or []
        self.cmd = cmd or ["sleep", "infinity"]
        self.id = None

    def start(self):
        args = ["docker", "run", "-d", "--name", self.name]
        if self.network:
            args += ["--network", self.network]
        for a in self.aliases:
            args += ["--network-alias", a]
        args += [self.image] + self.cmd
        p = _run(args)
        if p.returncode != 0:
            raise RuntimeError(f"docker run failed: {p.stderr}")
        self.id = p.stdout.strip()
        return self

    def exec(self, command, workdir=None, timeout=600):
        """Executa `command` via `bash -c` (independente; não é o shell do agente).
        Retorna (exit_code, saída combinada stdout+stderr)."""
        args = ["docker", "exec"]
        if workdir:
            args += ["-w", workdir]
        args += [self.name, "bash", "-c", command]
        try:
            p = _run(args, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"[timeout após {timeout}s]"
        return p.returncode, (p.stdout + p.stderr)

    def exec_independent(self, lang, code, args_list, timeout=600):
        """Escreve `code` num arquivo temporário no container e roda com argv=args_list.
        Replica o execute_independent do AgentBench. Retorna (exit_code, stdout, stderr)."""
        ext = "py" if lang == "python" else "sh"
        path = f"/tmp/_chk_{uuid.uuid4().hex[:10]}.{ext}"
        self.put_file(path, code)
        binp = "python3" if lang == "python" else "bash"
        cmd = ["docker", "exec", self.name, binp, path] + [str(a) for a in args_list]
        try:
            p = _run(cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, "", f"[timeout após {timeout}s]"
        return p.returncode, p.stdout, p.stderr

    def put_file(self, path, content):
        """Grava `content` em `path` dentro do container (via stdin, sem shell-escaping)."""
        p = subprocess.run(
            ["docker", "exec", "-i", self.name, "bash", "-c", f"cat > {shlex.quote(path)}"],
            input=content, text=True, capture_output=True,
        )
        if p.returncode != 0:
            raise RuntimeError(f"put_file failed: {p.stderr}")

    def stop(self):
        _run(["docker", "rm", "-f", self.name])
