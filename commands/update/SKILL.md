---
name: update
description: "O motor completo: puxa as fontes do watch.toml via MCP, grava snapshots, processa a inbox (/dump) e regenera as views. É o que o cron noturno pede ao agente; use também quando o dono quiser atualização geral."
---

# /update — puxar, processar, mostrar

No noturno (`BRAIN_NIGHTLY=1`) isto é o único comando largo permitido. Sem aprovações, sem envio, sem publicação, sem `focus apply` no Google.

0. **Passo 0 — fila de reserva:** `./brain ask list --answered`. Aplique cada resposta do dono antes de puxar qualquer fonte
   (`person alias`, `action open`, reclassificar…) e registre `./brain ask applied ASK-#### --how "…" --prov observado --source chat`.
   Dúvida nova que precisa do dono (identidade, classificação, permissão) vira `./brain ask add "…" [--option …] --context … --run <id da
   rodada> --prov observado --source …`; o recibo só resume ("3 perguntas abertas: ASK-0004…"). No noturno você pode perguntar, não responder.
1. Leia `config/watch.toml`. Fonte não listada = não puxa. Fontes com `enabled = false` ficam listadas mas devem ser **puladas** (não puxe no `/update` nem no noturno).
2. Para cada `[[source]]`, use **só** ferramentas MCP de leitura. A janela de leitura (slack, gmail, jira) vem de
`./brain watch since <key> --json` — `since`, `epoch` e `jql` (use no lugar de `-1d`). Não calcule datas; `window = "auto"`
é "desde o último pull". Slack: siga `commands/slack/SKILL.md` (**inclui as threads**); `user` restringe a quem escreveu.
Gmail: `query` (opcional) é a busca do Gmail somada à janela. Grave o resultado:

```
./brain snapshot --key <key> --prefix <kind> --ext md
```

(escreva o conteúdo com a ferramenta Write num arquivo **dentro do vault** — `vault/RAW/inbox/.tmp/<key>.md`; fora do vault a escrita é negada — e passe `--file <caminho>`; heredoc não passa no allowlist). Janela sem nada novo (a leitura funcionou) → `./brain snapshot --key <key> --empty`.
MCP vazio por erro/negação → `--fail "MCP não devolveu nada"` (isso sim é falha).
Cada `./brain` que grava (`snapshot`, `render`, `memory sync`, `ask`…) roda sozinho, sem `|`, `;`, `&&`, `>` ou `$(…)`
(`2>&1` pode): com outro comando na linha (`./brain render | tail`), um redirecionamento para arquivo ou um `$(…)`, o
Claude Code roda tudo no sandbox, e a gravação no livro-razão falha.
Fonte com `folder = …`: siga o protocolo de pasta de `commands/drive/SKILL.md` — um `--item` por arquivo e por subpasta (hash próprio), `--rev` + `--check` antes de ler. Pasta sem item novo é silêncio, não falha.
Fonte `kind = "drive-doc"` (um Doc, Planilha ou Slides vigiado — às vezes o playbook de um processo ou o one-pager de uma oportunidade; `doc` = id do Drive, `link` = `PROC-…`/`OPP-…` opcional): **cheque todas de uma vez, em lote** (são dezenas): `./brain watch docs --json` lista as fontes com o `doc` e a última revisão lida; faça **uma** busca de metadados no Drive com esses ids (só `id` + `modifiedTime`, nunca o conteúdo), grave o resultado num JSON (`{id: modifiedTime}` ou `[{id, modifiedTime}]`) e rode `./brain watch docs --revs <arquivo.json> --json`. `read` = as fontes a exportar (mudou ou nunca lida); `unchanged` = nada a ler, sem gastar leitura; `missing` = o Drive não devolveu o id (doc removido ou sem permissão) — conta como falha da fonte, não como "inalterado". Só para cada key em `read`: exporte o doc (Markdown/texto) e grave `./brain snapshot --key <key> --item <doc> --rev <rev dessa fonte no resultado> --name "<título>" --prefix playbook --ext md` (sem `link`: `--prefix drive`). No `/dump` desse snapshot, com `link`, registre o artefato com `./brain artifact … --link <PROC-…>`; o processo passa a mostrar "playbook atualizado em …".
Fonte `kind = "granola"` (MCP do Granola, `https://mcp.granola.ai/mcp`; só leitura: `list_meetings`, `get_meetings`, `get_meeting_transcript`, `search_meetings`): a janela vem de `./brain watch since <key> --json`. Liste as reuniões da janela (`list_meetings` com o intervalo) e, para cada uma, antes de ler o conteúdo: `./brain snapshot --key <key> --item <id-da-reunião> --rev <atualizada-em> --check` — `inalterado` = pule, sem gastar leitura. Se mudou, leia as notas (`get_meetings`) e a transcrição (`get_meeting_transcript`; sem transcrição, só as notas, dito no cabeçalho) e grave em Markdown, com título, data, participantes e as duas seções (**Notas** do Granola e **Transcrição**, avisando que é automática): `./brain snapshot --key <key> --item <id-da-reunião> --rev <atualizada-em> --name "<título da reunião>" --prefix granola --ext md`. O `/dump` trata como **reunião** (cai em `RAW/…/meetings/`). Reunião do Granola que também veio do Drive/Meet: a nota do Granola não substitui a do Drive — o `/dump` junta as duas no mesmo artefato (mesmo evento, mesmos participantes). Janela sem reunião nova = silêncio, não falha.
Fonte `kind = "slack-dm"` (DMs e DMs em grupo do dono, opt-in): siga `commands/slack/SKILL.md`. Janela: `./brain watch since <key> --json` (padrão `1d`). Liste todas as DMs (`im`) e DMs em grupo (`mpim`) com atividade na janela — mensagens recebidas **e** enviadas, incluindo threads (`slack_read_thread`). Ignore qualquer pessoa/conversa listada em `exclude` (id de usuário, `@handle` ou id da conversa). Grave **um snapshot por conversa ativa** com chave estável por interlocutor/conversa: `./brain snapshot --key <key> --item <id-da-conversa> --name "<interlocutor>" --prefix slack --ext md` (hash igual = silêncio; se nenhuma DM teve atividade na janela, `./brain snapshot --key <key> --empty`). **Privacidade:** conteúdo de DM fica só no vault local (`RAW/.../slack/`) — nunca vai para `share`, `publish` ou `oppdrive` (em relatórios, cite no máximo dia + participantes). No noturno, apenas leitura; envio é sempre pelo `/outbox`.
Fonte `kind = "jira"`: o MCP do Atlassian (OAuth do conector) é a única leitura. Campo `cloud` (ex.: `<site>.atlassian.net`) vai direto
como `cloudId` — não adivinhe o site; sem `cloud`, `getAccessibleAtlassianResources` uma vez. Pagine `searchJiraIssuesUsingJql` até
acabar (`nextPageToken`). Dois modos:
- **janela** (padrão): troque `-1d` da `jql` por `"<jql de watch since>"`; leia os comentários de cada card que veio.
- **`mode = "state"`**: a `jql` é o universo inteiro (ex.: tudo aberto atribuído ao dono) — **sem janela**. Grave um snapshot
  determinístico, ordenado por key, com key, link, título, status, prioridade, prazo, reporter e o último comentário (autor + data);
  nada volátil (nada de `updated`, contagem de views, horário da leitura). Hash igual = silêncio; mudou = o `/dump` faz o change
  digest contra o anterior da mesma key (card novo, status mudou, saiu da lista = fechado ou reatribuído).
Fonte `kind = "github"` (campo `path` = pasta local com os clones): **não** use MCP — rode `./brain repos pull <key>` **antes do `/dump`**. O CLI faz `git fetch` em cada repositório (só baixa; `fetch = "false"` na fonte desliga), e grava um snapshot `github-<repo>-<ts>.md` por repo que mudou: na **primeira leitura, o repositório inteiro** (todo o histórico, árvore, documentos), depois só os commits que as pontas do último pull não alcançavam. Repo sem novidade é silêncio; fetch que falha é aviso (lê o local). `--full` relê um repo inteiro. Nunca rode git à mão nesses repos.
2+ falhas seguidas da mesma key → **escalar ao dono**: `./brain ask add "A fonte <key> falhou 2× seguidas: …" --kind outro --context <key> --prov observado --source <key>` (e `brain doctor`).
3. `/dump` no que chegou.
4. `./brain render`.
5. Se memória estiver ligada: `./brain memory sync` (falha isolada — não derruba o resto).
6. `./brain feedback sync` — relê o estado dos issues do GitHub (porta 7; observação, vale no noturno;
   sem `GITHUB_TOKEN` pula com aviso, falha isolada).
7. **Brief do dia (`FRESH/notes/brief.md`):** após concluir pulls, `/dump` e `./brain render`, escreva o brief no formato de `commands/brief/SKILL.md` (passo 3: Markdown mínimo, sem linha de título, sem seção de saúde, ids soltos) num arquivo temporário dentro do vault (`vault/RAW/inbox/.tmp/brief.md`) e grave com `./brain note write brief --file <arquivo>` (ou `./brain note write brief --empty --text "Sem novidades desde a última atualização."` se nada mudou). Isso grava apenas narrativa derivada em `FRESH/notes/` (não escreve no ledger) e respeita `BRAIN_NIGHTLY=1`.
8. Recibo: fontes puxadas / sem novidade / falhas · itens processados · avisos do doctor.

Proibido: ferramentas MCP de escrita, `outbox approve/sent`, `publish`, `focus approve/apply` (google), mudanças de PLANNING.
Exceção única: a porta 6 (`[oppdrive].enabled`) — no fim do `/dump`, criar pasta/one-pager dentro da raiz, manter o
**Resumo** (tabelas) em dia com o Brain (`EDIT` só nos intervalos `brain:*`, pelo plano do `oppdrive sync`) e deixar
**sugestões** no Detalhamento e copiar os **documentos**-fonte para a subpasta `Fontes` (seção **Drive** de
`commands/opportunity/SKILL.md`). Vale no noturno. Nunca `EDIT` fora do
Resumo, nunca apagar, mover, renomear: o fecho (`[Done]` e lixeira) exige o ok do dono por OPP e não roda aqui —
o recibo só diz `a fechar: N` (`./brain oppdrive close --json`). Nome que não acompanha mais o título da OPP também só
entra no recibo (`a renomear: N`, do `oppdrive status`): quem renomeia é a sessão interativa (passo 7b do `/opportunity`).
