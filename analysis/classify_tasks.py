#!/usr/bin/env python3
"""Classifica as tarefas em grupos temáticos por COMANDOS reais:
 - InterCode: comandos extraídos do gold
 - AgentBench: labels curados (mapeados aos mesmos temas)
Tema primário = tema de maior prioridade entre os comandos/labels da tarefa."""
import os, re, json
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASKS = os.path.join(HERE, "tasks", "tasks.jsonl")

# comando -> tema
CMD_THEME = {}
def _add(theme, cmds):
    for c in cmds.split():
        CMD_THEME[c] = theme
_add("Usuários/Grupos", "useradd userdel usermod groupadd groupdel addgroup adduser deluser passwd chage su sudo getent id whoami chpasswd")
_add("Permissões/Dono", "chmod chown chgrp umask getfacl setfacl")
_add("Processos/Serviços", "ps kill pkill pgrep nohup jobs bg fg crontab cron systemctl service nice renice")
_add("Arquivamento/Compressão", "tar gzip gunzip bzip2 bunzip2 xz zip unzip zcat 7z")
_add("Hashing/Checksum", "md5sum sha1sum sha256sum sha512sum md5deep cksum sha256 shasum")
_add("Rede/Config", "ssh sshd scp nc netstat ss ifconfig ip ping nginx iptables host dig route ufw")
_add("Scripting/Programas", "python python3 gcc g++ make node npm perl ruby java javac go")
_add("Processamento de Texto", "grep egrep fgrep sed awk cut tr sort uniq wc head tail diff comm paste join column rev fold nl tee split expand")
_add("Gerência de Arquivos/Dirs", "cp mv rm mkdir rmdir touch ln readlink basename dirname mktemp rsync shred")
_add("Inspeção/Consulta", "df du stat uname date env printenv which whereis file lsblk free uptime hostname ls tree find locate")

# label do AgentBench -> tema
LABEL_THEME = {
    "user": "Usuários/Grupos", "group": "Usuários/Grupos", "sudo": "Usuários/Grupos",
    "permission": "Permissões/Dono", "ownership": "Permissões/Dono",
    "process": "Processos/Serviços", "background": "Processos/Serviços", "cron": "Processos/Serviços",
    "compression": "Arquivamento/Compressão", "zip": "Arquivamento/Compressão",
    "net": "Rede/Config", "network": "Rede/Config", "port": "Rede/Config",
    "code": "Scripting/Programas", "program": "Scripting/Programas", "compile": "Scripting/Programas",
    "text": "Processamento de Texto", "string": "Processamento de Texto", "grep": "Processamento de Texto",
    "file": "Gerência de Arquivos/Dirs", "directory": "Gerência de Arquivos/Dirs", "move": "Gerência de Arquivos/Dirs",
    "find": "Inspeção/Consulta", "search": "Inspeção/Consulta", "size": "Inspeção/Consulta",
    "counting": "Inspeção/Consulta", "disk": "Inspeção/Consulta", "system": "Inspeção/Consulta",
    "command": "Inspeção/Consulta", "variables": "Inspeção/Consulta", "environment": "Inspeção/Consulta",
    "path": "Inspeção/Consulta", "device": "Inspeção/Consulta", "hardware": "Inspeção/Consulta",
    "cpu": "Inspeção/Consulta", "processor": "Inspeção/Consulta", "log": "Processamento de Texto",
    "packages": "Scripting/Programas", "files": "Gerência de Arquivos/Dirs",
}

PRIORITY = ["Usuários/Grupos", "Permissões/Dono", "Rede/Config", "Processos/Serviços",
            "Arquivamento/Compressão", "Hashing/Checksum", "Scripting/Programas",
            "Processamento de Texto", "Inspeção/Consulta", "Gerência de Arquivos/Dirs"]


def cmds_from_gold(gold):
    if not gold:
        return []
    s = gold if isinstance(gold, str) else " ; ".join(gold)
    out = []
    for seg in re.split(r"[|;]|&&|\|\|", s):
        toks = seg.strip().split()
        for tk in toks[:2]:  # comando costuma ser o 1º token (2º após sudo/env)
            tk = tk.strip("`$(){}")
            if tk in CMD_THEME:
                out.append(tk)
    return out


def themes_of(t):
    src = t["source"]
    themes = []
    if src == "agentbench_os":
        for lab in t.get("category", []):
            th = LABEL_THEME.get(str(lab).lower())
            if th:
                themes.append(th)
        # reforço: comandos citados na instrução
        for w in re.findall(r"[a-z0-9_]+", t["instruction"].lower()):
            if w in CMD_THEME:
                themes.append(CMD_THEME[w])
    else:  # intercode
        themes += [CMD_THEME[c] for c in cmds_from_gold(t.get("gold"))]
    return themes


def classify(t):
    themes = set(themes_of(t))
    for p in PRIORITY:
        if p in themes:
            return p
    return "Outros"


# Lista fechada de classes (as mesmas chaves que o archive usa p/ indexar soluções).
CLASSES = PRIORITY + ["Outros"]


def _report():
    """Imprime a distribuição de tarefas por tema. Só roda quando chamado via CLI
    (`python analysis/classify_tasks.py`); fica fora do import p/ o módulo ser
    importável sem efeito colateral (o archive importa só `classify`)."""
    tasks = [json.loads(l) for l in open(TASKS, encoding="utf-8")]
    grp = defaultdict(Counter)
    ex = {}
    for t in tasks:
        g = classify(t)
        grp[g][t["source"]] += 1
        ex.setdefault(g, t["instruction"].replace("\n", " ")[:68])

    SRC = ["intercode_bash", "agentbench_os"]
    print(f"{'Grupo':28s} {'tot':>4} {'inter':>6} {'agent':>6}  exemplo")
    print("-" * 104)
    for g in PRIORITY + ["Outros"]:
        if g not in grp:
            continue
        c = grp[g]; n = sum(c.values())
        print(f"{g:28s} {n:>4} {c['intercode_bash']:>6} {c['agentbench_os']:>6}  {ex[g]}")
    print("-" * 104)
    ts = Counter()
    for g in grp:
        for s in SRC:
            ts[s] += grp[g][s]
    print(f"{'TOTAL':28s} {sum(ts.values()):>4} {ts['intercode_bash']:>6} {ts['agentbench_os']:>6}")


if __name__ == "__main__":
    _report()
