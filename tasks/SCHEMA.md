# Schema das tarefas (tasks.jsonl)

Campos por tarefa:
  id              : str  único, prefixado pela fonte
  source          : "intercode_bash" | "agentbench_os" | "custom_*"
  source_ref      : dict identificadores originais
  instruction     : str  objetivo em NL mostrado ao agente
  image_hint      : str  ambiente original (default/packages/ubuntu/alpine-bash) — roda na nossa imagem única
  setup           : [ {lang, code} ]  comandos rodados ANTES do agente (estado inicial)
  start           : {lang, code} | null  processo de start (pode ser background)
  answer_required : bool  se a tarefa espera uma resposta textual (match / Q&A)
  checker         : dict  despacho por .type (ver abaixo)
  gold            : str | [str] | null  solução de referência (debug; InterCode usa no reward)
  category        : [str]  labels / skill_list
  max_steps       : int
  min_steps       : int | null  nº de comandos do gold (passo 7, consciente de shell); null = sem gold.
                    Usado na nota: efficiency = 0.4*min(1, min_steps/passos_usados).

checker.type:
  intercode_reward : {fs:int, gold:str|[str]}  graduado (diff FS + md5 + TF-IDF), 2 containers
  agentbench_match : {answer:str, strip:bool} | {regex:str}             binário
  script_check     : checker de ESTADO unificado (funde o antigo agentbench_check), binário exit0:
                     {script:str} (bash único, custom) | {scripts:[null|{lang,code}], example:{lang,code}|null} (cadeia argv/QA)
