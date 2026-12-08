# Guia do usuário — o Segundo Cérebro do zero

> Este guia assume que você **nunca viu a ferramenta**. Ele cobre o que ela é,
> como pensar sobre ela, como ligar cada fonte externa, cada comando (o que
> você digita, o que acontece, o que volta pra você) e a rotina normal de uso.
> A referência de todos os comandos é `guides/commands.md`; a lei do agente é `AGENTS.md`;
> a instalação completa está no `setup.md`. Se algo aqui contradisser o
> `AGENTS.md`, o `AGENTS.md` vence.

## Índice

1. [O que é (e o que nunca vai ser)](#1-o-que-é-e-o-que-nunca-vai-ser)
2. [As cinco ideias que sustentam tudo](#2-as-cinco-ideias-que-sustentam-tudo)
3. [Primeira vez: do clone ao cérebro vivo](#3-primeira-vez-do-clone-ao-cérebro-vivo)
4. [O que conectar e como conectar](#4-o-que-conectar-e-como-conectar)
5. [Um dia normal com a ferramenta](#5-um-dia-normal-com-a-ferramenta)
6. [A semana: foco, recap e o 1:1](#6-a-semana-foco-recap-e-o-11)
7. [Comandos de A a Z](#7-comandos-de-a-a-z)
8. [O painel — um passeio](#8-o-painel--um-passeio)
9. [Editar arquivos na mão: o que é colhido e o que é descartado](#9-editar-arquivos-na-mão-o-que-é-colhido-e-o-que-é-descartado)
10. [Limites e segurança — o que ele NUNCA faz](#10-limites-e-segurança--o-que-ele-nunca-faz)
11. [Problemas comuns e soluções](#11-problemas-comuns-e-soluções)
12. [Glossário](#12-glossário)
13. [Face Portfólio: processos e oportunidades](#13-face-portfólio-processos-e-oportunidades)

---

## 1. O que é (e o que nunca vai ser)

O Segundo Cérebro é um **arquivista pessoal com memória total** para a sua
vida profissional. Ele mora numa pasta no seu computador, é feito de
Markdown (arquivos de texto que você pode abrir em qualquer editor) e é
operado por conversa: você fala com um agente de IA (Claude Code) dentro da
pasta do projeto, e o agente organiza tudo usando um programa local
determinístico chamado `./brain`.

A divisão do trabalho é fixa e importa:

| Quem | Faz o quê |
|---|---|
| **Você** | Joga informação na entrada (arquivos, transcrições, prints), dá comandos curtos (`/todo`, `/done`, `/brief`) e aprova as poucas coisas que saem para o mundo |
| **O agente (IA)** | Lê, classifica, extrai decisões e ações, redige textos, julga |
| **O `./brain` (programa local)** | Numera IDs, valida, calcula prazos/progresso/atraso, desenha o painel, agenda foco, guarda o histórico |

O `./brain` é propositalmente burro e confiável: não usa IA para contar.
Se a contagem não fecha, o erro é do programa, não "do modelo" — e é
rastreável.

**O contrato (memorize este parágrafo):** ele **observa e organiza**. Ele
NÃO trabalha por você no mundo exterior. Não cria card no Jira, não responde
e-mail, não comenta PR, não manda mensagem, não marca reunião. As únicas
exceções são as **sete portas** da constituição (`AGENTS.md`), cada uma com
CLI próprio e escopo mínimo: foco no calendário, mensagem no Slack,
publicação no espaço do time, backup no Drive, upstream do framework (git),
pastas de oportunidade no Drive e issues de sugestão/bug no GitHub. Toda
porta exige a sua aprovação explícita — a de oportunidade, uma única vez ao
ligá-la. Nem um "responde esse aqui rapidinho" no calor
do momento autoriza pular isso; a resposta certa do agente é lembrar da
regra e usar a porta certa.

**O que você ganha de concreto:**

- "O que foi decidido sobre o forno, quem decidiu e quando?" — respondido
  com fonte em segundos, não "deixa eu procurar naquele doc".
- O que você deve, o que te devem e o que é só ruído — em três listas
  separadas que não se misturam.
- Tempo de foco protegido no calendário, planejado pelos prazos reais.
- Um painel de Monday-morning com goals, saúde, atrasos e agenda.
- Um histórico que não apodrece: cada fato tem data, autor e de onde veio.

---

## 2. As cinco ideias que sustentam tudo

### 2.1 Tudo mora em pastas Markdown — nada é escondido

O "cérebro" é uma pasta chamada `vault/` com subpastas. Não há banco de dados
invisível: qualquer arquivo abre num editor de texto. A organização:

```
vault/
├── RAW/inbox/          ← a ÚNICA porta de entrada. Jogue qualquer coisa aqui.
├── RAW/<ano>/<mês>/<tipo>/ ← arquivo morto imutável, separado por tipo (slack, meetings, documents, videos, artifacts, notes, images, connectors, github, misc)
├── PROCESSED/<ano>/<mês>/  ← o resumo extraído de cada fonte (append-only)
├── PROCESSED/_ledger/events.jsonl  ← O LIVRO-RAZÃO (explicado abaixo)
├── PLANNING/goals.md   ← sua árvore de goals → projetos → entregáveis
├── PROFILE/profile.md  ← quem você é, como opera
├── FRESH/              ← o "quadro branco": views derivadas + painel HTML
└── reports/            ← documentos datados que saem da máquina (status, recaps)
```

### 2.2 O livro-razão: cada fato é um evento com ID

`events.jsonl` é um arquivo onde **cada linha é um fato** da sua vida
profissional, numerado e validado. É a verdade do sistema; o agente jamais
edita esse arquivo na mão — toda escrita passa pelo `./brain`, que numera,
valida referências e recusa besteira (pessoa inexistente, fechar ação duas
vezes, prazo sem data…).

Os prefixos que você vai ver o dia inteiro:

| Prefixo | Entidade | Exemplo |
|---|---|---|
| `TASK-####` | ação (tarefa) | `TASK-0014` |
| `DEC-####` | decisão | `DEC-0005` |
| `WIN-####` | entrega (conquista com resultado) | `WIN-0002` |
| `PROP-####` | proposta (o agente sugere, você decide) | `PROP-0001` |
| `MSG-####` | mensagem rascunhada no outbox | `MSG-0001` |
| `PUB-####` | publicação | `PUB-0001` |
| `FOCUS-####` | plano de foco | `FOCUS-0001` |
| `PROC-####` | processo (portfólio) | `PROC-0003` |
| `OPP-####` | oportunidade / iniciativa (portfólio) | `OPP-0007` |
| `ASK-####` | pergunta do agente esperando sua resposta | `ASK-0001` |
| `FB-####` | sugestão/bug do cérebro (vira issue no repo público) | `FB-0001` |
| slug | área do portfólio | `operacoes` |
| `GOAL-#` / `PROJ-#` / `PROJ-#.#` | goal / projeto / entregável | `GOAL-1`, `PROJ-1`, `PROJ-1.2` |

O `#` é para você não precisar decorar: cite "TASK-0014" e pronto.

### 2.3 Proveniência: de onde veio cada fato

Todo fato carrega uma etiqueta de origem. Isso parece burocracia até o dia
em que salva você:

- `[declarado]` — **você** disse ("fechei o relatório"). Nível máximo.
- `[doc]` — está escrito num documento (a política, o RFC).
- `[observado]` — o agente extraiu de uma fonte (reunião, e-mail, Slack).
- `[sem-fonte]` — registrado sem origem (evite; serve para não perder fio).

Na prática: quando você perguntar algo, a resposta distingue *"a política
diz"* de *"alguém comentou numa reunião"* de *"você me disse"*. E quando o
cérebro não sabe, ele responde **"não consta"** — inventar memória é o único
erro imperdoável do sistema, e essa resposta honesta é um recurso, não uma
falha.

### 2.4 FRESH é um retrato descartável — e é por isso que nunca mente

`FRESH/` (home, todo, goals, dashboard…) é **100% derivado** do
livro-razão + PLANNING. Qualquer hora, `./brain render` apaga e redesenha
tudo do zero. Você nunca precisa "manter" nada ali — e nada que você
estragar ali tem valor perdido. As quatro exceções colhidas antes de
sobrescrever (seção 9): checkbox no `todo.md`, `status:` na ficha da ação, `status:`
na ficha da oportunidade e checkbox de entregável em `PLANNING/goals.md`.

### 2.5 Aprovação explícita: silêncio não é "sim"

Para qualquer coisa que mude estrutura ou saia para o mundo — criar/fechar
um goal, aplicar foco no calendário, enviar mensagem, publicar — o agente
**para e espera** um "ok", "aprovo", "enviar 1" literal seu. Isso vale às
três da tarde e às três da manhã (o noturno, que roda sem você, é
proibido pelo próprio ledger de aprovar ou enviar qualquer coisa).

---

## 3. Primeira vez: do clone ao cérebro vivo

Pré-requisito único: a máquina preparada (Python, LM Studio, Hindsight) —
o `setup.md` cobre tudo, e foi escrito para ser executado pelo próprio
agente: *"execute o setup.md"* resolve.

### Passo 1 — criar a instância

O caminho normal é o instalador (`sh install.sh`): ele cria o app **Brain** e abre a configuração guiada no
navegador — nome, apelido, cargo, perfil, rotina, agente, conectores e fontes, memória
e "A máquina" (noturno, comando, TUI, foco, framework), cada passo com
explicação e "fazer depois". Para reabrir: `./brain open --setup`. No terminal, as alternativas:

```bash
./brain setup                          # wizard de terminal (também o caminho das IAs)
./brain init --owner-name "Seu Nome"   # ou só a semente, sem wizard
```

Você não escolhe id: ele é gerado do nome. Isso semeia o `vault/` vazio a partir do template. Nada de conteúdo falso,
nada importado: cérebros nascem vazios de propósito. Confira com
`./brain doctor` — deve reclamar de "cérebro novo, PROFILE vazio", o que é
o esperado.

### Passo 2 — a entrevista de nascimento (`/init`)

Abra o chat do agente **na pasta do repo** e digite `/init`. Ele entrevista
você em **4 blocos curtos** (3–5 perguntas por vez, tudo numa resposta só):

1. **Quem é você** — papel, empresa, frentes, como gosta de operar.
2. **Para onde vai** — 2 a 4 goals com horizonte; projetos; entregáveis com
   prazo (se souber; sem prazo também vale).
3. **Quem te cerca** — pessoas recorrentes (nome, apelido, e-mail). Cada uma
   vira uma ficha com aliases — é o que impede o cérebro de criar "M.-demo"
   e "Marina-demo" como duas pessoas.
4. **O que observar** (opcional) — canais/caixas/boards que ele deve puxar
   sozinho (vira o `watch.toml`, seção 4).

Dica de ouro: **se você tem um documento de onboarding, um planejamento
trimestral, qualquer material** — jogue na pasta `vault/RAW/inbox/` ANTES da
entrevista e diga ao agente. Ele processa o material e ancora as perguntas
no que leu, em vez de te entrevistar às cegas. Documento vale mais que
memória.

No fim, o agente mostra a **proposta** de `PROFILE/profile.md` e
`PLANNING/goals.md` e espera seu "ok". Você pode cortar qualquer goal — ele
corta e reapresenta o resto; não reescreve tudo.

### Passo 3 — o primeiro `/dump`

Todo arquivo que estiver na inbox (o doc de onboarding, por exemplo) vira
material. Peça `/dump` — o pipeline completo, explicado de leigo:

1. O agente **move** o arquivo da inbox para o arquivo morto (`RAW/2026/10/<tipo>/`),
   pela data de captura. O original nunca mais é editado.
2. **Classifica**: reunião, documento, nota ou snapshot de conector.
3. **Extrai** para um artefato em `PROCESSED/2026/10/`: do que trata, decisões
   (com quem decidiu e a base), ações por dono, prazos, menções a pessoas.
   Cada extração leva proveniência.
4. **Registra no livro-razão** cada ação (`TASK-####`), decisão (`DEC-####`),
   pessoa nova. Pessoas já conhecidas são resolvidas por alias — nunca uma
   segunda ficha.
5. Roda `./brain render` e o **painel nasce**: `vault/FRESH/dashboard/index.html`,
   abre no navegador.

Rodar `/dump` de novo no mesmo arquivo? Nada acontece — o pipeline é
idempotente (fonte já processada é pulada). Não existe "processar duas
vezes por acidente".

### Passo 4 — o primeiro `/brief`

Digite `/brief`. Você recebe o seu dia numa tela: o que vence hoje, o que
está atrasado, os próximos 3 dias, o que te devem, o goal em risco e o que
espera você (propostas, planos). A partir daqui a rotina da seção 5 vale
para sempre. No painel, o mesmo brief aparece no cartão **Seu dia** já
renderizado: seções, e cada id citado como etiqueta com link para a ficha.

---

## 4. O que conectar e como conectar

### A filosofia antes da fiação

O cérebro **lê** o mundo externo pelas ferramentas de leitura do agente
(conectores MCP configurados no Claude Code), e **toda leitura vira um
arquivo seu antes de ser usada**: o agente grava um *snapshot* na inbox com
`./brain snapshot`. Se amanhã o Slack mudar a API, você não perde nada —
o snapshot está no seu disco, datado. Snapshots idênticos ao pull anterior
(= nada mudou) são silêncio: nada é gravado, nada é reprocessado.

Duas regras de ouro:

1. **O universo observável é fechado**: o arquivo `config/watch.toml` lista
   o que pode ser puxado no `/update` automático. Fonte fora da lista não é
   puxada, sem exceção. Isso evita o agente "curioso" bisbilhotando canais
   que você não autorizou.
2. **Ler é sempre permitido (se listado); escrever é sempre porta com gate.**
   O Slack de leitura e o Slack de envio são coisas diferentes no sistema —
   o segundo é o `/outbox`, seção 7.

### O que dá para conectar (tabela geral)

| Fonte | Comando de leitura | O que vira | Pré-requisito |
|---|---|---|---|
| Gmail | `/gmail` | digest do dia (ou filtro), ações/decisões extraídas | conector MCP Gmail no agente |
| Google Calendar | `/calendar` | snapshot da agenda (14d) — combustível do `/focus` | conector MCP Calendar |
| Slack | `/slack #canal` | change digest do canal (7d) | conector MCP Slack |
| Google Drive | `/drive <doc>` | snapshot datado do doc vivo | conector MCP Drive |
| Granola | `/update` (fonte `kind = "granola"`) | notas e transcrição de cada reunião → `/dump` como reunião | conector MCP Granola (`https://mcp.granola.ai/mcp`) |
| Jira/GitHub/qualquer coisa com MCP de leitura | `/connect <fonte>` | snapshot na inbox + `/dump` | conector MCP correspondente |
| Reuniões | (sem conector) | você solta a transcrição (.md/.vtt/.srt) na inbox | gravador/transcrição qualquer — o cérebro não grava nem transcreve |

### Como ligar cada um, na prática

**Gmail.** No Claude Code, adicione o conector MCP do Gmail (Google) e
autorize com a conta certa. Feito isso, `/gmail` funciona: o agente busca as
threads (padrão: hoje; filtro seu vira query, ex. `/gmail da Marina-demo`),
snapshota e processa. O digest destaca o que **cobra você** e o que
**parece fechar** alguma ação — e atenção: isso último vira uma *proposta*
(`PROP-####`) com a evidência, nunca um fechamento automático.

**Google Calendar.** Adicione o conector MCP do Calendar. `/calendar` grava
o snapshot `gcal-primary.json` na inbox — ele NÃO extrai ações daí; a agenda
serve para uma coisa: o planejador de foco saber onde você está ocupado.
Escrever no calendário é porta exclusiva do `/focus` (abaixo).

**Slack.** Adicione o conector MCP do Slack. `/slack #time-dados` (ou
`/slack @marina-demo`) puxa a janela (padrão 7 dias), snapshota e resume o que
mudou: menções a você, decisões, promessas. **Para enviar**, nada disso:
é `/outbox`, com allowlist e aprovação do texto exato.

**Google Drive.** Conector MCP Drive. `/drive política de dados` busca,
`/drive <id>` exporta o doc. Docs vivos ganham um snapshot datado a cada
pull — o primeiro é o "estado inicial", os seguintes mostram **só o que
mudou** desde o último. O doc vivo continua lá fora; aqui dentro, cada
estado ficou congelado e citável.

**Granola.** Adicione o conector MCP do Granola (`https://mcp.granola.ai/mcp`, OAuth) e
libere as ferramentas de leitura em `[runner].allow` (`list_meetings`, `get_meetings`,
`get_meeting_transcript`, `search_meetings`). Cada reunião vira um item com hash próprio
(id + `updated_at`): o `/update` só relê o que é novo ou foi editado, grava notas + transcrição
em `RAW/…/meetings/` e o `/dump` processa como reunião.

**O `watch.toml` — a lista do que roda sozinho.** Abra
`config/watch.toml.example` e repare na estrutura; cada bloco é uma fonte
(uma fonte desligada continua listada mas é pulada: `enabled = false`, ligada de novo
com `true` — pelo editor da aba Fontes ou `brain watch edit <key> --set enabled=true`):

```toml
[[source]]
key = "gmail-today"        # nome estável (o snapshot deduplica por ele)
kind = "gmail"
window = "auto"            # desde o último pull (ou 1d, 7d… fixo — relê e repete mensagens)
note = "digest do dia"

[[source]]
key = "slack-time-dados"
kind = "slack"
channel = "#time-dados"
window = "auto"            # lê também as threads; resposta nova em thread dos últimos 7d entra

[[source]]
key = "gcal-primary"
kind = "gcal"
window = "14d"
note = "agenda ocupada — alimenta o planejador de foco"

[[source]]
key = "github-repos"
kind = "github"
path = "~/Github/"         # pasta com os clones; cada repo é um item
```

Repositórios git são a única fonte que não passa por MCP: o próprio CLI lê
(`./brain repos pull github-repos`), só leitura. Ele faz `git fetch` em cada repo
(`fetch = "false"` desliga), lê o **repositório inteiro** na primeira vez — histórico,
árvore e documentos, por mais antigo que seja — e depois só os commits novos. Os
snapshots (`github-<repo>-<ts>.md`) ficam em `RAW/<ano>/<mês>/github/`.

Copie para `config/watch.toml` (o seu é privado, não vai pro git) e ajuste.
A partir daí, o noturno (e o `/update` manual) puxa exatamente essas fontes
— nem mais, nem menos.

**As duas portas Google que precisam de OAuth** (opcionais — sem elas tudo
funciona, só o foco sai como arquivo `.ics` e o backup como pasta local):
`python scripts/google_auth.py` autoriza **apenas** dois escopos mínimos:
`calendar.events.owned` (para criar/apagar os próprios blocos de foco) e
`drive.file` (para gravar os próprios zips de backup). O passo a passo com
telas está em `guides/google-oauth.md`. O token fica no `config/.env`, que
nunca sai da máquina e nunca aparece no chat.

### Runner que não é o claude

As regras MCP de leitura listadas em `[runner].allow` (e sincronizadas em `.claude/settings.local.json`) só são passadas como flag ao preset `claude` (`--allowedTools`). Quando o runner ativo do noturno é outro agente (`cursor`, `codex`, `agy`, `gemini`), ele só consegue puxar as fontes do `config/watch.toml` se tiver os mesmos conectores MCP configurados e autorizados na própria configuração dele:

- **Cursor no painel e no TUI.** O preset passa `--trust`: o Cursor headless pergunta se confia na pasta, e o cérebro responde que sim, porque a pasta já é a dele. Isso não libera todo comando — `--force` continua de fora. O noturno segue sem subir o Cursor.
- **`./brain doctor`** emite um aviso (`⚠ runner`) quando o runner ativo não é o `claude` e existem fontes no `watch.toml` ou regras em `[runner].allow` (e, com `--online`, roda uma sonda rápida de login no runner ativo).
- **Noturno:** quando o agente que rodou não é o `claude` e há fontes/regras MCP, o resumo do noturno registra o passo `fontes MCP` lembrando que a leitura depende dos conectores do próprio agente.
- **Conta dedicada do claude (`[runner].claude_config_dir`):** os conectores do claude.ai (Drive, Slack, Jira, Gmail, Granola) vêm da conta em que o `claude` está logado. Quem usa uma conta no dia a dia (por exemplo, a pessoal) e outra para o trabalho do cérebro (a da empresa, com os conectores) não precisa trocar de login: aponte `claude_config_dir` para uma pasta só do cérebro (ex.: `~/.claude-cerebro`) e faça o login nela uma vez, `CLAUDE_CONFIG_DIR=~/.claude-cerebro claude auth login`. Todo agente que o cérebro dispara (noturno, sonda do `doctor`, ações ⚡ do TUI, painel) usa essa pasta; o `claude` do terminal segue na conta padrão. Vazio (padrão) = a conta padrão da máquina. O `./brain doctor --online` mostra a conta dedicada quando a sonda responde, e o comando de login certo quando não.
- **Fallback automático (`[runner].fallback = true`, padrão):** se o agente escolhido falhar antes de produzir qualquer efeito no ledger ou na `RAW/inbox/` (por exemplo, sessão expirada ou sem login), o noturno tenta automaticamente o próximo agente disponível da ordem automática (`cursor → claude → codex → agy → gemini`) e o `brain doctor` avisa que houve fallback para você refazer o login ou trocar o runner. Defina `fallback = false` em `[runner]` para desativar e tentar apenas o agente escolhido.

---

## 5. Um dia normal com a ferramenta

A rotina inteira consome **poucos minutos ativos**. O resto é hábito de
jogar coisa na inbox.

**Ao acordar / abrir o mac (2 min)**

- Se o noturno não rodou às 05:00 (Mac dormindo — normal), rode
  `./brain nightly` — ou simplesmente digite `/brief`, que renderiza antes.
- `/brief` → hoje, atrasadas, próximos 3 dias, o que me devem, goal em
  risco, o que espera você. ≤15 linhas.
- Se houver proposta (`PROP-####`) esperando: decida — "aceita PROP-0001" ou
  "rejeita PROP-0001" com uma linha de por quê.

**Durante o dia (zero esforço — só captura)**

- Precisa lembrar de algo? `/todo falar com o Heitor-demo sobre o draft até sexta`.
- Terminou algo? `/done TASK-0014 enviado, ele confirmou`.
- Meeting gravada/transcrita? Arraste o arquivo para `vault/RAW/inbox/`.
- Doc importante, print, nota solta? Mesma coisa: inbox. Sem organizar,
  sem renomear bonito — organizar é trabalho do agente, não seu.
- Curiosidade pontual? `/ask o que decidimos sobre o ponto novo?`
- Vai entrar numa conversa com alguém? `/person marina-demo` — card de preparação:
  quem é, o que ela te deve, o que você deve a ela, últimas decisões dela.

**Fim do dia (nada)**

Não existe "fechar o dia". Se houver material acumulado na inbox, processe
com `/dump` (2 min) — ou deixe: o noturno faz às 05:00, ou você faz de
manhã. O sistema não pune atraso de captura; ele pune só a não-captura.

---

## 6. A semana: foco, recap e o 1:1

**Sexta (ou domingo à noite, ~15 min):**

1. `/week` → cockpit de 14 dias: lookahead, radar de goals (progresso
   calculado vs. o que você declarou, lado a lado — nunca misturados),
   ações envelhecendo, conquistas da semana.
2. `/focus` → o plano de blocos da semana (explicado na seção 7). Confira a
   tabela, diga "ok", e os blocos nascem no calendário como *Focus time*
   (ou baixam um `.ics` para importar).
3. Preparando 1:1? `/share status` (ou `/share project PROJ-1`) gera um HTML
   limpo para enviar ao gestor; `/person marina-demo` é o seu lado da mesa.
4. Fechando mês/ciclo? `/recap GOAL-1` monta o dossiê datado com histórico e
   impacto — cada afirmação com fonte.

---

## 7. Comandos de A a Z

Formato de cada verbete: **quando usar → o que digitar → o que acontece por
dentro → o que você recebe → pegadinhas**. Todos são digitados no chat do
agente, na pasta do repo. (No Claude Code eles são slash commands nativos;
em outros agentes, o texto é entendido do mesmo jeito.)

### Rotina diária

#### `/brief` — o dia
- **Quando:** toda manhã, ou "meu dia".
- **Digita:** `/brief`
- **Por dentro:** renderiza as views (colhendo antes os checkboxes que você
  marcou) e lê `FRESH/home.md` + `FRESH/todo.md` — números já calculados,
  o agente não recalcula nada.
- **Recebe:** ≤15 linhas — hoje · atrasadas (com dias de atraso e bloqueio)
  · próximos 3 dias · o que me devem · goal em foco · o que espera você
  (propostas, plano de foco, rascunhos). Aponta o painel para o resto.
- **Pegadinha:** nenhuma. É o comando mais seguro do sistema.

#### `/week` — a semana
- **Quando:** sextas (ou "minha semana").
- **Digita:** `/week`
- **Por dentro:** renderiza e lê `FRESH/home.md`, `goals.md`, `wins.md`,
  `focus.md`; escreve a narrativa em `FRESH/notes/semana.md` (narrativa é
  descartável, como tudo em FRESH).
- **Recebe:** o cockpit em ≤20 linhas — lookahead de 14 dias (minhas +
  o que me devem) · radar por goal (progresso calculado vs. declarado,
  saúde, próximo marco) · ações envelhecendo (abertas há mais de
  `aging_warn_days` sem movimento) · conquistas da semana · e a oferta de
  rodar `/focus` se não houver plano vigente.
- **Pegadinhas:** (1) propostas de mudança de plano só entram com evidência
  nova, uma de cada vez; (2) se você listar várias conclusões de uma vez,
  as ambíguas são confirmadas em lote, as claras fecham direto.

#### `/todo` — criar tarefa falando
- **Quando:** "preciso…", "tenho que…", "lembra de…".
- **Digita:** `/todo preciso ler a política de dados até quarta`
- **Por dentro:** prazo relativo ("quarta") vira data absoluta usando o dia
  de hoje; pessoas citadas são resolvidas por alias (ambíguo → ele pergunta;
  desconhecida → oferece cadastrar); projeto casado se for óbvio; esforço se
  você falou tempo ("2h"). Registrado como `[declarado]`, direto no ledger —
  não passa pela inbox.
- **Recebe:** a linha da ação: `✓ TASK-0012 · Ler a política de dados · vence
  15/10 · PROJ-1`. E a tarefa já está no painel.
- **Prazo sugerido:** se você não disse prazo, o agente **sugere** um pelo
  contexto (prazo do entregável/projeto, acordos com pessoas, agenda e carga)
  e diz o porquê. Enquanto for sugestão, a data aparece **em roxo** na TUI e no
  painel (e com "(sugerido)" nos Markdown). Você decide: digita outra data
  (`/todo prazo TASK-0012` repete a sugestão; na TUI, tecla `t`) e a cor volta ao
  normal, ou aceita como está (`brain action update TASK-0012 --confirm-due --by owner`,
  ou salve o formulário de prazo da TUI com a mesma data). Sem base nenhuma, ele
  não sugere ("não consta") e a ação fica sem prazo.
  Vale também para as ações que o `/dump` extrai: o CLI recusa ação nova do
  agente sem prazo, a menos que ele diga o motivo (`--due-none-reason`).
  `brain action list --undated` mostra o que ficou sem data.
- **Pegadinha:** tarefa sem prazo fica sem `due` — e o planejador de foco
  **ignora** o que não tem data (um prazo sugerido já conta como data).
  Ele avisa; escute.

#### `/done` — fechar tarefa
- **Quando:** "fechei/terminei X".
- **Digita:** `/done TASK-0014 enviei o draft, Heitor-demo confirmou`
- **Por dentro:** ID exato fecha direto. Se você escrever texto em vez do
  ID, ele casa: achou uma única → confirma em 1 linha; várias → lista para
  você escolher; ação de terceiro ou muito antiga → sempre confirma antes.
  Se o fechamento tem resultado observável ligado a projeto, entregável ou desbloqueio, nasce automaticamente
  uma **entrega `WIN-####`** (isso alimenta suas conquistas). Ações que
  esperavam por essa recebem nota de "destravada" — não fecham sozinhas.
- **Recebe:** id, como fechou, se virou entrega, o que desbloqueou.
- **Pegadinha:** "operacional" não é entrega. Responder um e-mail não gera
  `WIN-####`; entregar o manual de rotinas v1 gera. Não force — o sistema já julga.

### Entrada de informação

#### `/dump` — processar a inbox
- **Quando:** sempre que houver itens novos na inbox; é o coração do sistema.
- **Digita:** `/dump`
- **Por dentro:** para cada item — arquiva no mês certo (original intacto),
  classifica (reunião · documento · nota · conector), extrai o artefato
  (decisões com quem/quando/base, ações por dono, citações com minuto, no
  caso de reunião), resolve identidades, grava no ledger, renderiza.
- **Recebe:** ~5 linhas por item (tipo, extrações, menções, estranheza) e o
  contador final `inbox: 0 restantes`.
- **Pegadinha:** nada. Rodar duas vezes não duplica (idempotente).

#### `/update` — puxar todas as fontes
- **Quando:** "atualiza tudo"; é o que o noturno roda sozinho.
- **Digita:** `/update`
- **Por dentro:** lê o `watch.toml`, puxa cada fonte pelo MCP de leitura,
  grava snapshot (idêntico = silêncio), roda `/dump` no que chegou,
  renderiza e sincroniza a memória.
- **Recebe:** recibo por fonte (puxado / sem novidade / falhou) + itens
  processados + avisos do doctor. Duas falhas seguidas da mesma fonte = ele
  escala para você em vez de fingir que está tudo bem.

#### `/connect` — uma fonte, agora
- **Quando:** "puxa o #seu-canal antes da reunião".
- **Digita:** `/connect slack-#seu-canal` (a key do watch ou algo ad hoc)
- **Recebe:** o snapshot processado na hora, só dessa fonte.
- **Pegadinha:** não confundir com `/update` (todas as fontes).

#### `/gmail` · `/slack` · `/calendar` · `/drive` — atalhos por fonte
- **Quando:** quer aquela fonte específica, com filtro seu.
- **Digita:** `/gmail da Marina-demo` · `/slack #time-dados 3d` · `/calendar` ·
  `/drive política de dados v3`
- **Recebe:** digest/encaixe correspondente. `/calendar` é especial: não
  extrai ações — a agenda existe para o `/focus` saber seus buracos.
- **Pegadinha:** nenhum desses **escreve** nada em lugar nenhum. Enviar
  e-mail/mensagem é sempre `/outbox` ou você mesmo.

### Perguntas e navegação

#### `/ask` — pergunta livre
- **Quando:** "o que sabemos sobre X?".
- **Digita:** `/ask o que foi decidido sobre o congelamento do agente?`
- **Por dentro:** busca no índice determinístico (+ memória semântica se
  ligada), abre o artefato citado, desce ao original só se precisar da
  letra exata.
- **Recebe:** a resposta com fonte (`PROCESSED/2026/10/vistoria-imovel.md`) e
  proveniência ("decidido pela Marina-demo em 02/10 [observado]"). Se não sabe:
  **"não consta"** — e isso é a resposta certa, não uma falha.
- **Pegadinha:** ele não completa com "conhecimento geral". Isso é feature.

#### `/person` — dossiê de alguém
- **Digita:** `/person marina-demo`
- **Recebe:** quem é (papel, relação, aliases) · o que ela te deve (waiting)
  · o que você deve a ela · decisões dela (quem/quando/fonte) · última
  interação · threads abertas. É o card de prep de reunião.
- **Pegadinha:** nome ambíguo → ele lista candidatos e para. Cadastro novo
  é com `person add`, com aliases (evita ficha duplicada).

#### `/project` — status de um projeto
- **Digita:** `/project PROJ-1` (ou pelo título)
- **Recebe:** progresso calculado + declarado, saúde e o motivo, entregáveis,
  decisões ativas, minhas vs. waiting, próximo marco, evidência recente.
- **Pegadinha:** mudar a árvore do projeto não é aqui — é `/goal`.

#### `/map` · `/timeline` — a visão de cima
- **Digita:** `/map` (grafos: áreas→goals→projetos, pessoas×projetos,
  dependências entre ações) · `/timeline` (o que aconteceu + Gantt 30–45d)
- **Recebe:** 5–8 linhas do que o desenho revela AGORA (travas, projeto
  órfão, pessoa sobrecarregada; o que aperta nos próximos 30 dias).

### Plano

#### `/goal` — a árvore e o único gate estrutural
- **Quando:** ver a árvore; mudar estrutura (criar/fechar/renomear goal ou
  projeto); ou marcar entregável.
- **Ver:** `/goal` → árvore com progresso calculado e o declarado, lado a
  lado. Você pode declarar seu percentual de feeling (`brain progress GOAL-1 45`)
  — ele aparece AO LADO do calculado, nunca o substitui.
- **Marcar entregável feito:** é fato, não gate — com evidência: o agente
  atualiza o checkbox em `goals.md` e loga.
- **Mudar a estrutura:** o agente mostra o **diff exato** (antes/depois de
  `goals.md`), uma frase do porquê, e espera seu "ok" literal. Depois aplica
  e registra no `PLANNING/log.md` com a sua aprovação citada.
- **Pegadinha:** proposta rejeitada não volta sem evidência nova. Silêncio
  não aprova nada.

#### `/focus` — tempo protegido no calendário
- **Quando:** sexta (via `/week`) ou "agenda meu foco".
- **Digita:** `/focus`
- **Por dentro:** ele lê suas ações `mine` abertas (com prazo e esforço), a
  sua agenda (snapshot do `/calendar`) e monta blocos **EDF** — prazo mais
  próximo primeiro — respeitando horário comercial, almoço, férias, teto
  diário (padrão 180 min) e folga entre reuniões.
- **Recebe:** a tabela do lote (dia · hora · ação · prazo) + as ações **em
  risco** (não cabem na semana) + as que estão sem esforço estimado.
- **Aprovar:** responda "ok" (literal — é o que trava o hash do plano).
  Aí sim: blocos nascem no calendário como *Focus time* marcados
  (`brain_focus=1`) — eventos SEM essa marca nunca são tocados — ou baixa
  um `.ics` se você não ligou o OAuth.
- **Depois:** fechou a ação? Os blocos futuros dela somem no próximo sync
  (automático no noturno). **Pegadinha clássica:** não arraste o evento no
  calendário esperando o cérebro "entender" — mude o prazo da ação e gere
  outro plano.

### Mundo externo (as portas)

#### `/outbox` — o cérebro redige, você manda
- **Quando:** "cobra o Caio-demo", "avisa o time do atraso".
- **Digita:** `/outbox cobrar o Caio-demo sobre o orçamento da reforma`
- **Por dentro:** destinatário precisa estar na allowlist
  (`[outbound].allow` no brain.toml — se não estiver, ele te mostra a linha
  e PARA). Ele redige um texto curto e mostra **inteiro**, numerado.
- **Aprovar:** `enviar 1` (ou "ok, manda"). O texto é travado por hash: o
  que sai é byte a byte o que você aprovou. Ele envia pelo Slack **como
  você** e registra o permalink.
- **Pegadinha:** pediu edição depois de aprovar? Cancela e rascunha de
  novo — aprovação não é herdada. Teto diário (`daily_max`) e noturno
  trancado por padrão.

#### `/share` — export para um colega
- **Quando:** "me dá um status do PROJ-1 pra mandar pra Marina-demo".
- **Digita:** `/share project PROJ-1` (também: `/share goal GOAL-1`,
  `/share status`, `/share period 2026-09-01:2026-09-30`) — HTML ou MD.
- **Recebe:** um arquivo **autocontido** em `vault/reports/share/`, sem
  jargão interno, sem lista "observando", sem rascunhos. Revise e mande.
- **Pegadinha:** é um retrato datado — não atualiza sozinho. Para postar no
  canal do time (em vez de mandar para uma pessoa), existe a próxima porta.

#### `/recap` — história e impacto
- **Quando:** retrospectiva, review de trimestre, "o que fizemos de X?".
- **Digita:** `/recap GOAL-1` (ou projeto, ou período)
- **Recebe:** dossiê datado com o histórico e o impacto, cada afirmação com
  fonte; narrativa extra só com fatos do ledger. Nunca reescreve recap
  antigo — gera outro.

#### `/publish` — postar no espaço do time
- **Quando:** o report precisa ir para um canal/canvas/pasta do time.
- **Por dentro:** destino precisa estar em `[publish].destinations`; cada
  publicação tem pedido (`PUB-####`), conteúdo mostrado, "ok" seu, e o
  arquivo sai com hash travado — mudou depois de aprovado, refaz o pedido.

#### `/feedback` — o cérebro se melhora em público

- **Digita:** `/feedback` (ou no meio da conversa: "isso é um bug", "deveria ter…")
- **O que acontece:** a sugestão ou bug do próprio cérebro vira `FB-####` no ledger e uma issue no repo
  público do framework (`[Sugestão]`/`[Bug]`/`[Proposta]` no título, sem o id local), com o link de volta. Seu pedido é a aprovação;
  se a ideia partiu do agente, ele mostra o texto antes e espera o "ok".
- **Por trás:** `feedback add` → issue no GitHub (`GITHUB_TOKEN` em `config/.env`). Sem token ou
  offline fica `pendente` — `brain feedback list` mostra a fila, `push` tenta de novo.
- **Token (uma vez, no `./brain setup`, passo Portas — ou `./brain setup --only portas`):** o caminho recomendado é um
  token fine-grained em github.com/settings/personal-access-tokens/new, só no repo do framework, **Issues: Read and write**,
  com validade de **90 dias**. Quem não colabora no repo pode abrir a issue no navegador, sem guardar token. O token
  clássico com `public_repo` é um recurso extra, também com validade de 90 dias: ele pode escrever código em todos os
  repositórios públicos em que a conta pode enviar alterações. O wizard pede o valor mascarado (nunca no
  chat), valida (`GET /user`), confere que o repo está visível e com Issues ligadas, e grava em `config/.env`.
  O `brain doctor` avisa quando há sugestão na fila e falta o token.
- O issue é público: a porta recusa texto com seu nome, e-mail ou caminhos da máquina, e não publica
  nada no noturno.
- **Molde e validadores:** a issue segue um molde por tipo (sugestão, bug, proposta de código — os campos dos
  formulários de `.github/ISSUE_TEMPLATE/`) e passa por validadores que recusam pessoas, prints, links internos,
  e-mails reais, telefones e IDs do vault; exemplos usam a padaria fictícia. Guia: `guides/feedback-issues.md`.
- **Propostas de melhoria do código** (`proposal add --kind framework`): o agente escreve o texto público da
  issue na própria proposta; ao **aceitar**, o cérebro registra o `FB-####` e publica no GitHub do framework. Rejeitada, nada sobe.

#### `/backup` — o zip do vault
- **Digita:** `/backup` (Drive, se ligado) · `/backup --local ~/Backups` ·
  `/backup --status`
- **Por dentro:** zip do vault → Drive (só cria/apaga os PRÓPRIOS
  `brain-backup-*.zip`, escopo mínimo `drive.file`) ou pasta local;
  retenção de 8; semanal no domingo (noturno). Segredos ficam fora por
  construção (`config/.env` não mora no vault). Arquivos gigantes ficam de
  fora do zip e entram no manifesto.
- **Restaurar:** baixar, extrair sobre um `vault/` vazio, conferir
  manifesto, `./brain doctor`, `./brain render` — o agente guia.
- **Pegadinha:** `/backup status` vazio = avise; não finja protegido.

### Manutenção

#### `/init` — nascer (uma vez por instância)
Já coberto na seção 3. Gatilho: PROFILE e PLANNING vazios.

#### `/upgrade` — o framework anda nos dois sentidos
- **Quando:** "atualiza o brain" / "sobe isso pro framework" / depois de um `git pull` que brigou.
- **Descer (`./brain update`):** o repo (framework) anda; o seu vault/config não tocam no git.
  Faz pull em avanço rápido com autostash, semeia arquivos novos de template sem sobrescrever
  nada seu, avisa quando um template que você já tem mudou e roda o doctor no fim.
- **Subir (git puro):** melhoria de código ou estrutura nascida na sua instância volta ao repo do
  framework com `git add`/`commit`/`push` num branch, e um PR — a `main` só muda por PR —, depois do
  seu "ok". Um hook `pre-push` roda `./brain upstream scan` e barra o envio se houver dado pessoal
  (nome, e-mail, pessoas do ledger, caminho da máquina, tokens) — o repo é público. Na máquina de
  quem mantém o repositório, com a lista privada, o hook roda o portão de dados inteiro
  (`guides/development.md`).
- **Pegadinha:** nunca force-push; nunca commitar `vault/` ou `.env`.

### Direto no terminal (sem agente)

| Comando | Para quê |
|---|---|
| `./brain render --open` | regenerar tudo e abrir o painel |
| `./brain app install` | criar o app **Brain** (clique duplo faz o `brain open`: configuração guiada na primeira vez, depois o painel) |
| `./brain status` | contagens rápidas |
| `./brain search "termo"` | busca sem LLM no ledger + artefatos |
| `./brain doctor [--online]` | saúde da instância (inclui memória) |
| `./brain validate` | revalida o ledger inteiro |
| `./brain nightly` | o noturno na mão (render → /update → memória → backup-dom) |
| `./brain schedule install --time 05:00` | agendar o noturno |
| `./brain memory sync` / `recall "…"` | índice semântico (se ligado) |
| `./brain demo --dir /tmp/demo --open` | instancia fictícia para mostrar a alguém |
| `./brain area add` · `process add` · `opportunity add` · `doc link` | portfólio (seção 13) |

---

## 8. O painel — um passeio

**Abrir com dois cliques:** `./brain app install` cria o app **Brain** em `/Applications`
(macOS — a pasta Aplicativos, ou `~/Applications` se a conta não escreve lá; aparece no Launchpad e no Spotlight — o passo "A máquina" da configuração guiada também prega o ícone no Dock por você) ou uma entrada no menu de aplicativos
(Linux). `--dest ~/Desktop` coloca em outra pasta e `--name` troca o nome. Na primeira vez, o clique abre a
configuração guiada no navegador; depois, faz o mesmo que o terminal: regenera as views, sobe a ponte se preciso
e abre o painel vivo (`./brain open --setup` volta à configuração). Se algo falhar, aparece um aviso
e o detalhe fica em `vault/logs/app.log`. Mudou a pasta do Brain de lugar? Rode `app install` de novo.
`./brain app uninstall` remove — e só remove o que ele mesmo criou.

`./brain render --open` abre `vault/FRESH/dashboard/index.html` — **um
arquivo** que funciona em qualquer navegador, com dois modos:

- **Retrato (file://)** — somente leitura, sempre. Todo gesto de escrita
  (arrastar card, editar, criar, aprovar) **mostra e copia** a linha exata
  do terminal — a mesma que o TUI dispara. Nada executa, nada sai da
  máquina.
- **Ponte CLI (`./brain serve`)** — servidor local em 127.0.0.1 com token
  (impresso no terminal). O token fica apenas na sessão da aba (`sessionStorage`,
  validade de 12h), sai da URL ao ser lido e é apagado quando a ponte o recusa:
  abrir outra aba ou deixar a sessão expirar exige reautenticar com
  `./brain render --open` ou pelo **Brain.app** — que reaproveitam a aba já aberta,
  entregando um convite de uso único (`?k=`) que a página troca pelo token da sessão. O token longo não vai na linha de comando nem no log.
  O painel passa a **executar** os comandos de
  verdade, pelo mesmo caminho do TUI, com os mesmos gates (confirmar no formulário
  aprova com `--approval`/`--quote painel`, `--by owner`). A allowlist é fechada; `update`,
  `migrate`, `backup` e cia. seguem no terminal. Com a ponte no ar, **arrastar um arquivo
  ou pasta** para qualquer tela do painel entrega os itens em `vault/RAW/inbox/` — duas
  zonas sobrepostas decidem entre **Mover** e **Copiar**. No **Mover**, a ponte procura o
  original no disco (índice do sistema no macOS, varredura podada fora dele). Não apaga
  sozinha — nem quando acha uma só cópia, nem porque o navegador mandou o caminho. O
  painel lista as cópias idênticas (caminho, data, tamanho) e você marca as que devem
  sumir; a ponte reconfere os bytes na hora de apagar. O que a busca não alcança — arquivo fora da sua pasta pessoal, ou busca
  desligada (`[serve].move_search = false` no `brain.toml`) — é coberto por **pastas
  concedidas** no navegador (Chrome/Edge; o Safari não concede pastas), gerenciadas no
  diálogo que aparece quando um Mover fica como cópia. Pasta entra arquivo por arquivo,
  nome repetido ganha sufixo `-2` e o resultado aparece no console do painel.

O painel tem três **faces** (como o TUI): **Execução**, **Portfólio** e **Configurações** —
`Tab`/`Shift+Tab` troca, e cada face lembra onde você estava. A barra
lateral traz as páginas (com badges), a busca e a barra inferior mostra
as teclas do contexto — clicáveis, com os gates em destaque. A face
**Configurações** mostra a memória (modo e provedores numa tela só) e a saúde — a tela Memória
aplica pela mesma rota do passo Memória, que sobe ou recria o servidor.

**As mesmas teclas no TUI e no painel.** `n` novo · `e` editar · `d` descartar, remover, cancelar, aposentar,
desligar ou rejeitar (sempre `d`, em toda tela) · `s` status · `A` aprovar (gate) · `T` alterna só abertas ↔ todas ·
`enter` abre a ficha · `h`/`l` só navegam. Teclas antigas (`D`, `a` em Ações, `u` em Pessoas) ainda funcionam, escondidas,
por uma versão.

**Execução** — páginas:

- **Início** — o `/brief` visual: um bloco por goal (progresso, saúde,
  horizonte e a próxima entrega — ou a atrasada, uma vez só; clicar abre o
  goal nas colunas), hoje + 7 dias, "precisa de você", conquistas e
  decisões recentes. `n` escreve uma nota rápida; `u`/`d`/`b`/`c` rodam ações
  do agente ao vivo quando a ponte está no ar e o `[runner]` configurado
  (com saída no console lateral).
- **Tarefas** (antes TODO; badge: atrasadas) — kanban (a fazer · fazendo · bloqueada ·
  feita) com **arrastar-e-soltar**: soltar roda o comando (marcar fazendo,
  fechar, reabrir); bloqueadas recusam citando o `blocked_by`. Abaixo, a
  lista de aguardando-de-outros. Teclas: `n` nova, `e` editar, `c` fechar,
  `s` status, `t` prazo, `d` descartar, `z` depois (adiar), `o` reabrir,
  `m` rascunhar cobrança, `M` mescla duplicada (`action merge`), `v`/`O`/`T`
  vista · ordem · todas. Os cartões da visão geral filtram o quadro (clique
  soma o recorte; de novo tira; "limpar filtros" volta ao normal) e se
  combinam com projeto, vista e ordem. A ficha da ação tem os mesmos botões.
- **Goals e projetos** (badge: entregáveis atrasados) — colunas como as do
  Finder: Goals › Projetos › Entregáveis › detalhe. `←` `→` trocam de coluna,
  `↑` `↓` (ou `j` `k`) andam dentro dela; o detalhe mostra o item da coluna
  com foco e a barra de comandos dele. `n` cria o filho (goal → projeto, com
  gate · projeto → entregável · entregável → ação já ligada), `G` novo goal
  (gate), `e` edita (goal/projeto com gate), `space`/`s` marcam o entregável
  feito ou mudam o estado, `P` declara % de goal ou projeto, `S` exporta,
  `N` deixa uma nota ligada ao item, `d` apaga goal ou projeto **sem histórico**
  (gate; com histórico o Brain recusa e manda finalizar ou congelar). Quatro
  cartões no topo (Ativos · Congelados · Depois · Finalizados) filtram as
  colunas por estado — clique soma, de novo tira, "limpar filtros" volta; goal
  no estado abre com todos os projetos e projeto no estado aparece dentro do
  goal. Cada tecla tem botão (barra do
  detalhe, `+` no topo de cada coluna e a barra de teclas). Arquivos aparecem
  **uma vez, no nível certo**: no entregável, os que o `/dump` ligou a ele
  (`--deliverable`); no projeto, os gerais ("Do projeto"); no goal, a soma.
  Na coluna de arquivos, `enter` pré-visualiza ali mesmo (Voltar fecha) e
  `o` abre no aplicativo. Os endereços antigos (`#projects`, `#project/…`)
  caem nas colunas.
- **Arquivos** (em toda ficha) — um documento por linha: o resumo do Brain e
  o original juntos. **O nome abre a pré-visualização no Brain** (abas
  Original · Resumo); **o chip com a extensão** (`PDF`, `XLSX`, `MD`…)
  **abre no aplicativo do sistema**. Muitos arquivos: grupos por tipo, filtro
  e "mostrar mais". Como abrir (editor, leitor) é preferência da máquina e
  mora na paleta (⌘K › Como abrir arquivos), não em cada lista.
- **Decisões** — quem decidiu, quando, com base em quê, cadeia de
  supersedes. `n` nova, `S` supera a selecionada.
- **Conquistas** — wins por semana. `n` registra uma entrega.
- **Linha do tempo** — o que aconteceu e o que vem.
- **Foco** (badge: plano proposto) — o plano da semana **com o seu
  calendário real**: eventos ocupados em cinza, blocos propostos em azul,
  conflitos em vermelho. `A` aprova (gate — confirmar aprova), `a` aplica
  (gate — ics ou google), `s` sincroniza (dry-run ou aplicar), `p` planeja
  com o horizonte em dias; clicar num bloco proposto reserva o plano.
- **Mensagens** (badge: rascunhos) — o outbox: rascunhos, enviadas,
  falhas. `n` rascunha, `A` aprova o texto exato (gate — o diálogo mostra a
  mensagem e confirmar aprova), `d` cancela (rascunho ou aprovada); `T` mostra também as enviadas.
- **Perguntas** — a caixa de aprovação: ASKs, propostas (aceitar/rejeitar
  com quote) e a seção **Publicar** (porta 3). `n` pede publicação,
  `A` aprova (gate) e `d` cancela a publicação selecionada; `a` responde pergunta / aceita proposta e `d`
  descarta pergunta / rejeita proposta; `T` mostra também as respondidas.
- **Sugestões** (badge: pendentes) — a fila do que vira issue no GitHub; `p` publica, `s` sincroniza, `T` mostra também as criadas.
- **Fontes** (em Configurações › Conexões) — o `watch.toml` e o último pull de cada fonte: `n` adiciona, `e` edita, `d` remove, `w` inclui um pull
  avulso; `c`/`u` executam `/connect`/`/update` pelo `[runner]` quando a ponte está no ar (transmitindo a saída no console lateral; no retrato ou sem runner, dizem o comando do chat). `N` abre a nota rápida em qualquer página.

**Configurações** — páginas: **Memória** (modo e provedores numa tela só: cada slot com provedor,
chave, modelo, modelo por operação do LLM, base URL, dimensões, teto de candidatos e decisor no recall,
pré-preenchidos com o que está gravado; `m` leva ao modo, `s` ao provedor; Aplicar regrava só o slot que
mudou e narra) e **Saúde**
(badge: avisos) — o `doctor` visual + `f` corrige o aviso selecionado (leva à página, ou roda/diz o comando do agente) + `o` testa online de novo; desde a face
Configurações a Saúde mora só aqui, como na TUI (a paleta também leva só
aqui — o link antigo `#health` redireciona).

**Portfólio** — páginas: **Visão geral** (funil, horas/mês por área,
lacunas), **Oportunidades** (kanban por estágio — arrastar muda status;
`em-espera`/`descartada` pedem motivo digitado; `i` pontua ICE, `c`
confirma o sugerido, `p` promover = gate estrutural, `d` descarta, `L` liga documento, `v` junta evidência — na
ficha as mesmas teclas), **Matriz** impacto × facilidade (`s` status, `i` ICE no selecionado),
**Processos** (`n` novo, `e` edita, `a` abre a opp a partir daqui, `d`
aposenta, `L` liga documento, `o` abre o playbook), **Áreas** (`n` nova;
clicar numa área abre a página da área com processos, oportunidades e
pessoas dela), **Documentos** (tudo que está ligado a processos e oportunidades: `L` liga, `d` desliga, `enter` abre)
e **Pessoas** (ficha por pessoa: `n` nova pessoa, `e` edita, `a` alias, `R` "quem é…?" resolve um nome ou alias, sem gravar).

`/` filtra a lista da página — de novo, refina o que sobrou (filtros em cascata, `esc` tira um por vez, igual à TUI; uma barra no topo mostra a corrente e quantos itens restam); `g` ou `:` busca em tudo; `?` mostra o mapa de teclas; `` ` `` abre o console. O mapa de oportunidades
também sai como arquivo próprio — `vault/FRESH/dashboard/portfolio.html`,
só o recorte do portfólio, feito para circular (`brain share portfolio`).

Fora do painel ficam dois arquivos Mermaid que o render gera e você abre no
editor/preview que renderizar Mermaid: `FRESH/map.md` (os três grafos do
`/map`) e `FRESH/timeline.md` (Gantt 30–45d).

Toda view carrega `generated-at` e `fontes` no topo — você sempre sabe o
quão fresco é o que está vendo e de onde derivou.

---

Prefere o teclado ao navegador? `./brain tui` abre o mesmo retrato num cockpit de
terminal (painéis, atalhos contextuais, paleta de comandos) e executa as escritas pelo
`./brain`, mostrando a linha exata antes de confirmar. É opcional: `./brain tui --setup`
instala o Textual numa venv à parte.

**Vistas do painel Ações (`v`).** A tecla `v` gira entre quatro vistas: **Todas** → **Esta semana**
(até o domingo corrente, mais tudo que já está atrasado; sem prazo só entra se estiver em andamento) →
**Mais adiante** (semana que vem em diante e o que não tem data) → **Depois**. `z` põe a ação selecionada em
"depois" (adiada de propósito; é decisão sua, o agente não marca) e `z` de novo a traz de volta. Ação em
"depois" sai do planejador de foco, **não conta como atrasada** e ganha seção própria no `todo.md`; no painel
HTML é a coluna **Depois**, à esquerda do quadro (arrastar para lá adia, arrastar para fora traz de volta).
Nas vistas de prazo só as abertas.

**Fechadas recentes sempre à vista (`T`).** Na aba **Minhas**, as ações fechadas nos últimos 14 dias
ficam sempre no fim da lista — a mesma regra da coluna "Feita" do painel. `T` alterna entre
**só recentes** (abertas + fechadas de 14 dias; descartadas fora) e **todas** (inclusive fechadas
antigas e descartadas). Nas abas Aguardando/Observando o padrão continua só abertas; `T` lá mostra
tudo. (`a` ainda funciona, escondida, por uma versão.)

**Ordem do painel Ações (`O`).** A tecla `O` alterna entre **Prazo** (padrão: atrasadas primeiro, sem prazo por
último; empate pelo ID) e **ID** (`TASK-0001`, `TASK-0002`…). As duas são crescentes. Vale para as três listas
(mine · waiting · watching) e combina com a vista `v`; ações abertas ficam sempre antes das fechadas.

## 9. Editar arquivos na mão: o que é colhido e o que é descartado

Pode abrir o `vault/` no editor que quiser. As regras de colheita (na
próxima renderização — automática no noturno ou via `/brief`):

| Você edita… | O que acontece |
|---|---|
| Checkbox em `FRESH/todo.md` (`- [x] **TASK-0012**…`) | fecha (ou reabre) a ação — vira declaração sua `[declarado]` |
| `status:` no frontmatter de `FRESH/records/actions/TASK-0012.md` | o mesmo, pelo vocabulário: `a fazer` · `fazendo` · `aguardando` · `feita` · `descartada` |
| `status:` no frontmatter de `FRESH/records/opportunities/OPP-0003.md` | muda o status da oportunidade (`ideia` · `triagem` · `priorizada` · `piloto` · `validando` · `entregue` · `em-espera` · `descartada`); `em-andamento` só vem de `brain opportunity promote`; valor inválido vira aviso e não grava |
| Checkbox de entregável em `PLANNING/goals.md` | atualiza o estado factual (com data) |
| Qualquer outra coisa em `FRESH/` | **descartada** no próximo render — FRESH é retrato |

**Instância com os nomes antigos?** `./brain migrate ids` (dry-run: só escreve o relatório em `vault/reports/migration/`) mostra
o que mudaria — arquivos e substituições por zona, o diff do `goals.md` e as ocorrências ambíguas de `G#`/`P#` em documentos
externos. Com o seu "ok", `./brain migrate ids --apply` faz backup zip, reescreve ledger e arquivos (exceção histórica à regra
append-only) e regenera o FRESH. Nunca roda no noturno; só uma vez por instância.

**O agente precisa de você? Ele pergunta.** Dúvida que bloqueia uma rodada ⚡ (identidade ambígua, pessoa sem ficha, classificação,
permissão negada) vira uma pergunta `ASK-####` no ledger, não uma linha que rola no log. No TUI (`./brain tui`), painel 4, aba
**Perguntas** (a primeira, com o contador): `a` responde (uma das opções ou "outra resposta…" em texto livre; `enter` só abre a ficha), `d` descarta com
motivo, `R` retoma o agente na mesma sessão com as respostas (`claude -p --resume`). Ao responder a última pergunta de uma rodada, a TUI
oferece retomar na hora; se não der (sessão expirada, outro agente), as respostas ficam na fila e o **passo 0** do próximo `/dump` ou
`/update` as aplica. Quando uma rodada deixa algo para você, o log mostra "⚠ o agente deixou … · r resposta livre": `r` continua a
conversa com um texto seu (sem sessão, vira nota para o próximo `/update`). O agente headless (noturno e ações ⚡) lê (`Read`, `Grep`, `Glob`, `ls`, `cat`, `head`, `tail`, `wc`, `fold`,
`cut`), roda `./brain` e escreve arquivos em todo o `vault/` — artefato em `PROCESSED/`, lote e snapshot em
`RAW/inbox/.tmp/`, notas em `FRESH/notes/`. O livro-razão fica de fora (só `./brain` grava nele), e fora do vault nada
é escrito. Roda sem herdar o allow do projeto. Bash solto, interpretador e WebFetch ficam de fora. Permissão negada de MCP vira uma pergunta com o comando exato;
"liberar sempre" grava a regra (`brain agent allow`, em `[tui].agent_allow`, ou em `[runner].allow` para MCP de leitura). Ferramenta de
**escrita** no mundo exterior (enviar, postar, criar, mover) nunca é liberada por ali: passa pelas portas (`/outbox`, `/publish`).

**O chat do Claude Code nasce com allowlist.** O repo traz `.claude/settings.json` com Bash só nos padrões fechados
(`./brain`, `git status`/`diff`/`log`, `ls`, `rg`) e leitura (`Read`, `Glob`, `Grep`). Bash solto, Edit, Write, WebFetch,
WebSearch e Task não vêm liberados — editar pede licença. Em `deny` e no sandbox ficam os limites da Constituição:
livro-razão, `config/.env`, `~/.ssh`, `~/.aws`, `git push --force`, `--no-verify`, `less` e `python`. Ler segredo
com `cat`, `head`, `tail` e os outros leitores fica negado pelo caminho. O `head` em si fica livre, porque as rodadas ⚡ e o
noturno também leem este arquivo. O `./brain` roda fora do sandbox (`excludedCommands`), porque é ele quem grava o
livro-razão e lê o `config/.env`. Fora do sandbox, ele lê e grava o caminho que receber num argumento (`--file`,
`--out`): quem o limita é o próprio CLI. Quando a linha tem outro comando além dele (`./brain render | tail`), um
redirecionamento para arquivo ou um `$(…)`, o Claude Code roda tudo no sandbox, e o `./brain` não grava.
`./brain agent permissions` gera `.claude/settings.local.json` (não vai ao git) com os MCP de leitura de `[runner].allow`, a porta
oppdrive, os extras de `[tui].agent_allow` e as pastas da instância (`additionalDirectories`: raiz, vault, repos do `watch.toml`).
Roda sozinho no `init`, no `agent allow`, no `update` e no noturno; `./brain doctor` avisa se estiver desatualizado. Se ainda
aparecer pergunta: (1) a sessão foi aberta antes do arquivo existir — abra uma nova; (2) o seletor de modo de permissão do app
pode estar em "perguntar sempre" e sobrepõe o arquivo; (3) o Claude Code sempre pergunta ao editar os próprios arquivos de
configuração (`.claude/settings*.json`); (4) MCP de escrita (enviar, postar…) pergunta de propósito — é a porta.

Regra geral: **estrutura vive no chat** (com gate), **fato vivo no chat ou
checkbox**, e `FRESH/` é só leitura prática.

### A sintaxe do `PLANNING/goals.md`

O arquivo é Markdown **estrito**. Fora deste formato a linha é ignorada ou vira aviso no `./brain doctor` / `./brain validate`:

```markdown
## GOAL-1 — Título do goal
- status: ativo
- horizonte: AAAA-MM-DD
- por quê: o que isto destrava

### PROJ-1 — Título do projeto
- status: ativo
- dono: seu-id
- [ ] PROJ-1.1 Nome do entregável · prazo: AAAA-MM-DD · peso: 2
- [x] PROJ-1.2 Já feito · prazo: AAAA-MM-DD · feito: AAAA-MM-DD
- [ ] PROJ-1.3 Em curso · prazo: AAAA-MM-DD · estado: em-andamento
- [-] PROJ-1.4 Cancelado
```

- Caixas: `[ ]` não iniciado · `[x]` feito · `[-]` cancelado. `estado: em-andamento` marca trabalho em curso sem marcar feito.
- `?` no prazo = sem prazo. Progresso = peso dos entregáveis feitos ÷ peso dos não cancelados.
- Comentário HTML `<!-- -->` e bloco cercado por três crases não entram na árvore (por isso o template explica a sintaxe sem criar goal fantasma).
- `dono:` é o **id** da pessoa no livro-razão, não o apelido, se você quer que a ficha do projeto a reconheça.
- Os nomes antigos (`G1`, `P3`, `P3.2`) ainda são aceitos na leitura. Editar o checkbox à mão funciona: o próximo `./brain render` grava um evento seu (`[declarado]`). Mudar a **árvore** (criar, renomear, fechar) continua sendo o gate do `/goal`.

### Onde ficam as chaves de configuração

`config/brain.toml` (dono, expediente, foco, allowlist, memória, noturno, backup, runner, TUI): o modelo comentado, chave a chave, é `config/brain.toml.example`. O que você omitir fica no padrão. `config/watch.toml` lista as fontes (`./brain watch`), e `config/.env` guarda segredos — o agente nunca os imprime e eles não entram no backup.

---

## 10. Limites e segurança — o que ele NUNCA faz

- **Nunca** escreve no mundo exterior fora das 7 portas da constituição — e
  toda porta exige a sua aprovação explícita (a de pastas de oportunidade,
  uma única vez ao ligá-la).
- **Nunca** edita, renomeia ou apaga um original em `RAW/` (o arquivo morto
  é imutável).
- **Nunca** edita o livro-razão na mão (toda escrita é validada pelo CLI) —
  e revalida o histórico inteiro sob demanda (`./brain validate`).
- **Nunca** puxa fonte fora do `watch.toml`.
- **Nunca** mostra segredos no chat (`config/.env` é 600, fora do git,
  fora do backup).
- **Nunca** decide por você no noturno: sem dono presente, o ledger recusa
  aprovações, envios, publicações e foco no Google. O que o noturno achar
  dúbio vira proposta (`PROP-####`) de manhã.
- **Nunca** inventa memória: "não consta" é resposta de primeira classe.
- O **vault não sai da máquina** salvo pelas portas share/publish/backup.

---

## 11. Problemas comuns e soluções

| Sintoma | Causa provável | Saída |
|---|---|---|
| "o noturno não rodou" | Mac desligado/cron antigo (`./brain schedule status` mostra se é launchd); "Not logged in" no `nightly-agent.log` = ainda está no cron | `./brain nightly` manual de manhã — é o ritual recomendado mesmo |
| "agente: falhou: … sem registrar a leitura de nenhuma das N fontes" | o agente rodou sem os conectores MCP de leitura, ou não conseguiu gravar no livro-razão (pastas do Drive, Granola, docs vigiados e repositórios não entram na conta) | a última seção de `vault/logs/nightly-agent.log` diz o que faltou; reconecte os conectores e rode `/update` para trazer o que ficou para trás (ou `./brain nightly`, para testar a rotina) |
| Ação nunca entra no plano de foco | sem `due` ou sem esforço estimado | `./brain action update TASK-#### --due … --effort 90m` e gere outro plano |
| Pessoa "não consta" ao citar alguém | ficha nova | `/person <nome>` → ele oferece cadastrar com aliases |
| Duas fichas da mesma pessoa | criadas antes dos aliases | `./brain person alias` evita a segunda ficha; se ela já existe, `./brain person merge DUP --into ID` |
| `/ask` responde "não consta" para algo que existia | filtro muito estreito na busca | tente termo do título; se memória ligada, `./brain memory sync` |
| Recall/embeddings falham | LM Studio parado ou sem o `bge-m3` carregado | `brain setup --only memoria` sobe o servidor e configura o modelo; na mão: `lms server start` e `lms load text-embedding-bge-m3` (setup.md §3) |
| Painel "velho" | ninguém renderizou | `/brief` (renderiza antes) ou `./brain render --open` |
| Perigo/erro no doctor | ele diz exatamente o quê | siga a linha; se ledger: `./brain validate` |
| Restauro de backup | — | seção `/backup` acima; o agente guia passo a passo |

Se algo cheirar mal de verdade: `./brain doctor` e `./brain validate` são
os dois exames. Ledger corrompido (JSON inválido) é o único caso em que se
edita `events.jsonl` à mão — com backup, uma linha.

---

## 12. Glossário

- **IDs declarativos** — `TASK-0146` (ação), `DEC-` (decisão), `WIN-` (entrega), `PROP-` (proposta), `MSG-` (mensagem), `PUB-`
  (publicação), `FOCUS-` (plano de foco), `PROC-`/`OPP-` (portfólio), `GOAL-1`/`PROJ-3`/`PROJ-3.2` (plano). Os nomes antigos
  (`A-0146`, `G1`, `P3`…) ainda valem na entrada; `./brain migrate ids` converte uma instância antiga de uma vez (seção 9).
- **Vault** — a pasta onde mora a sua vida profissional no sistema.
- **Ledger (livro-razão)** — `events.jsonl`, a verdade dos fatos, um evento
  por linha, append-only.
- **Artefato** — o resumo extraído de uma fonte, em `PROCESSED/<ano>/<mês>/`.
- **RAW** — originais, imutáveis. Inbox é a porta única.
- **FRESH** — views derivadas + painel; descartáveis por design.
- **Snapshot** — cópia datada de uma leitura externa (Slack/Gmail/…),
  gravada na inbox antes de ser usada.
- **Proveniência** — de onde veio o fato: `[declarado]` `[doc]`
  `[observado]` `[sem-fonte]`.
- **Gate** — ponto onde o sistema para e espera a sua aprovação (no chat/CLI, literal; na TUI/painel, confirmar no formulário).
- **Portas** — as 7 únicas escritas no mundo: foco (Calendar), mensagem
  (Slack), publicação (canvas/Drive), backup (Drive), upstream do framework
  (git), pastas de oportunidade (Drive) e issues de sugestão/bug (GitHub).
- **mine / waiting / watching** — as três listas: eu devo, me devem, é contexto. `mine` é sempre do dono do Brain:
  escolher `mine` preenche o dono (`eu`) e as Tarefas do painel mostram essa lista.
- **Proposta (`PROP-####`)** — sugestão do agente esperando seu veredito.
- **Entrega (`WIN-####`)** — trabalho concluído com resultado observável.
- **Noturno** — rotina das 05:00: render → `/update` → memória → backup
  (domingo), com o dono ausente e as portas trancadas.
- **EDF** — Earliest Deadline First, a regra do planejador de foco: prazo
  mais próximo primeiro.
- **Idempotente** — rodar de novo não duplica nada (dump, snapshot, sync).

---

## 13. Face Portfólio: processos e oportunidades

O cérebro também mapeia **como o trabalho acontece** e **o que vale melhorar**. Duas entidades novas:
**processo** (`PROC-####`: área, responsável, quem executa, recorrência, duração, playbook, dores,
maturidade) e **oportunidade** (`OPP-####`: área, processo, tipo, problema, sugestão, ganho, ICE, status).
**Áreas** são suas — `./brain area add operacoes --name "Operações" --alias Ops` — quantas quiser.

**Fluxo.** O agente (no `/dump`) cria oportunidades em status `ideia` e processos citados nos documentos; você
triageia, pontua e move. `ICE` = impacto × confiança × facilidade (1–5 cada → 1–125); o agente só **sugere**
(aparece em rosa até você confirmar com `c` ou mudar com `i`). `/opportunity triage` percorre as ideias sem ICE.
Como pontuar cada eixo está no **rubric** — `./brain opportunity rubric` no terminal, `?` dentro do formulário
do ICE (TUI e painel), item "Metodologia ICE" na paleta e link na Visão do portfólio.
Status vai e volta livremente: `ideia → triagem → priorizada → em-andamento → piloto → validando → entregue`, mais
`em-espera` e `descartada` (pedem motivo). `em-andamento` só vem de **promover**.

<!-- ice-rubric:begin — bloco GERADO por brainlib/ice_rubric.py (`brain opportunity rubric --md`); edite lá, não aqui -->

ICE = impacto × confiança × facilidade · 1–5 por eixo · score 1–125 (o CLI calcula).

**Medidas de sucesso que o ICE reflete:** (a) horas economizadas e processos redesenhados · (b) MVPs validados e levados à produção via engenharia · (c) taxa de acerto e efeito em custo, receita ou eficiência · (d) adoção por outras pessoas, sem depender do dono.
**Princípios:** impacto antes de ferramenta · humano no loop · documentar para escalar · segurança e dados.

### Impacto — Quanto isso move o ponteiro se der certo?

| Nota | Critério | Redução de horas/mês | Vínculo com o seu sucesso |
|---|---|---|---|
| 5 | Muda um resultado de goal ativo, ou afeta várias áreas ou muita gente | mais de 40h | Redesenha processo em mais de uma área ou move custo, receita ou eficiência de forma mensurável (a, c). Outras pessoas usam sem depender do dono (d). |
| 4 | Ganho claro em um processo crítico, ou em uma área inteira | 20–40h | Horas economizadas e processo redesenhado em uma área, com ganho em tempo ou erro manual (a). |
| 3 | Melhora relevante, mas localizada (um time, um fluxo) | 10–20h | Ganho real em um fluxo, que beneficia só um time (a). |
| 2 | Conforto ou ganho pequeno, perceptível só para poucos | 5–10h | Alivia uma dor individual. Não redesenha processo. |
| 1 | Cosmético, ou sem efeito mensurável | menos de 5h | Sem ganho em horas, custo ou receita. |

Regras: sem ganho esperado em horas, custo ou receita o impacto fica no máximo em 2 · as horas são declaradas pelo dono (o cérebro não estima) · se escopo e horas divergem, vale a menor nota · se só o dono consegue operar a solução, desconte 1 (d).

### Confiança — Quão sustentado está o impacto e a viabilidade?

| Nota | Critério | Proveniência | Vínculo com o sucesso (eixo dados) |
|---|---|---|---|
| 5 | Evidência em documento ou dado, ou já validado em piloto | [doc] | O dado existe, é confiável e tem dono. Há taxa de acerto medida em piloto (c). |
| 4 | Várias fontes observadas, sem contradição | [observado] em 2 ou mais fontes | O dado existe e é acessível, com dono definido. A dor apareceu em mais de uma conversa. |
| 3 | Uma fonte boa, ou raciocínio sólido sem dado | [observado] em 1 fonte | O dado existe, mas ainda não foi validado. |
| 2 | Só relato ou intuição | [declarado] sem dado | O dado é frágil ou não tem dono. |
| 1 | Palpite. Não há base nenhuma | [sem-fonte] | O dado não existe, ou ninguém sabe onde está. |

Regras: confiança mede evidência, não entusiasmo · sem fonte citável, no máximo 2 · dado inexistente ou sem dono limita a nota a 2 · piloto que falhou baixa a confiança (parar uma iniciativa é resultado legítimo).

### Facilidade — Quão barato e rápido é fazer?

| Nota | Critério | Prazo | Vínculo com o sucesso (do MVP à produção) |
|---|---|---|---|
| 5 | Dias, sem dependência de ninguém | dias | O dono faz sozinho, em ferramenta já aprovada, com humano no loop. |
| 4 | 1–2 semanas, dependência pequena | 1–2 semanas | MVP do dono, com apoio de uma pessoa (dado ou acesso). |
| 3 | Um mês, ou precisa de 1–2 times | cerca de 1 mês | Acordo com 1–2 times. Para produção, exige PRD simples. |
| 2 | Um trimestre, ou depende de engenharia ou aprovação externa | cerca de 1 trimestre | Precisa de engenharia (PRD que atenda o DOR) ou de aprovação de segurança. |
| 1 | Projeto grande, com muitas dependências e risco alto | mais de 1 trimestre | Muitas dependências, dado sensível, ou decisão crítica que não pode ter humano no loop. |

Regras: facilidade 5 é bom (fácil). Não confunda com esforço..

<!-- ice-rubric:end -->

**Promover** (`p` no TUI · `./brain opportunity promote OPP-#### --level goal|project|deliverable`): cria o nó do
PLANNING no nível escolhido — **goal** novo (`--level goal`), **projeto** num goal existente (`--goal GOAL-#`) ou
**entregável** num projeto existente (`--project PROJ-#`; cinco oportunidades do mesmo processo viram cinco
entregáveis do mesmo projeto). Mudança estrutural, então mostra o diff do `goals.md` e só segue após a sua
aprovação (no chat/CLI, "ok" literal; na TUI/painel, confirmar no formulário). A oportunidade vira `em-andamento` e fica ligada ao nó criado (o progresso aparece na ficha).

**Playbooks** moram no Drive: `./brain doc link PROC-0001 --kind playbook --ref <url> --watch` cria uma fonte
`drive-doc` no `watch.toml`; o `/update` só relê o doc quando o `modifiedTime` muda.

**No TUI** (`./brain tui`): `Tab` / `Shift+Tab` giram entre as faces **Execução**, **Portfólio** e
**Configurações** (cada uma lembra
onde você estava; dentro de formulários o Tab continua mudando de campo). Painéis do Portfólio: **1 Visão** (funil,
top 5 por ICE, lacunas; por área; por goal) · **2 Processos** (todos, por área, lacunas) · **3 Oportunidades**
(triagem, priorizadas, em curso, arquivo) · **4 Matriz** (impacto × facilidade em 2×2, ranking) · **5 Registro**
(áreas, documentos, pessoas). Teclas: `o` na Visão e na Matriz abre o mapa de oportunidades em HTML; processos `n e L o a d`; oportunidades `n e s i c L v p d` (`O` pede o one-pager ao agente);
áreas `n e`; documentos `enter` abre e `d` desliga; pessoas `n e a R`. Em Processos e Oportunidades, `L` (maiúsculo) liga documento — `h`/`l`
continuam trocando de aba em todas as telas.

**Nos outros lugares:** `FRESH/processes.md`, `FRESH/opportunities.md` e as fichas em `FRESH/records/processes|opportunities/`
(editar `status:` na ficha da oportunidade é colhido), a aba **Portfólio** do painel HTML, o **mapa de oportunidades**
(`FRESH/dashboard/portfolio.html`, `./brain render --open portfolio`: um HTML só, offline e navegável — visão geral, funil,
matriz, cada oportunidade e processo com pessoas, arquivos do Drive, evidências e o projeto ligado), a linha "Portfólio:" no
`home.md`, `/share portfolio` (roadmap priorizado para mandar a um colega) e as ferramentas MCP somente-leitura
`portfolio_overview`, `process`, `opportunity` e `opportunities`.
