# Imagem Ubuntu CLI única do benchmark.
# Embarca o superconjunto de ferramentas que as 3 fontes usam em setup/tarefa,
# para que tudo rode com `docker run --network none` (zero rede em runtime).
FROM ubuntu:22.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      # núcleo de shell / texto
      coreutils findutils gawk grep sed diffutils tar gzip bzip2 xz-utils zip unzip \
      procps psmisc file less bc rsync hostname ncurses-bin \
      # usuários / permissões / serviços citados por tarefas
      passwd sudo cron \
      # rede (net-tools/iproute2/lsof pedidos pelo install_nettools do AgentBench)
      net-tools iproute2 lsof iputils-ping netbase tcpdump \
      # linguagens / ferramentas pedidas pelas imagens do AgentBench e tarefas
      git vim tree jq curl wget ca-certificates \
      python3 python3-pip \
      nodejs npm \
      build-essential gdb \
      zsh \
      # md5deep/hashdeep: usados pelo reward graduado do InterCode (hash de pastas)
      md5deep \
    && rm -rf /var/lib/apt/lists/*

# Cliente MCP/servidor (a "camada de abstração"). Fixar versão p/ reprodutibilidade.
RUN pip3 install --no-cache-dir "mcp[cli]==1.29.1"

# Harness: só o servidor de tool roda dentro do container.
RUN mkdir -p /opt/clibench
COPY harness/mcp_server.py /opt/clibench/mcp_server.py

# Diretórios de trabalho comuns usados pelas tarefas.
RUN mkdir -p /root /testbed /working

# .gitignore em / para o reward do InterCode (git init em / rastreia só /testbed etc.,
# ignorando os dirs de sistema e /tmp volátil). Inerte quando não há repo git (demais fontes).
RUN printf 'bin\nboot\ndev\netc\nhome\nlib\nmedia\nopt\nproc\nroot\nrun\nsbin\nsrv\nsys\ntmp\nusr\nvar\n.dockerenv\n' > /.gitignore

# Identidade git exigida pelo commit inicial do setup do InterCode (reward via diff).
RUN git config --global user.email "clibench@local" && git config --global user.name "clibench"

WORKDIR /root
# Container fica vivo; o orquestrador injeta setup e sobe o MCP via `docker exec`.
CMD ["sleep", "infinity"]
