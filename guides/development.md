# Desenvolvimento do framework

Como uma mudança no framework chega ao repositório público: branch, pull request, CI no GitHub e
portão de dados. É o mesmo fluxo dos outros projetos do mantenedor.

## O fluxo

1. **Issue.** O trabalho começa numa issue (molde por tipo em `.github/ISSUE_TEMPLATE/`). Mudança de
   tela vem com o print do estado atual, as variantes e a recomendação (`[UI]`).
2. **Branch e pull request.** Um branch por mudança, a partir da `main`; o PR referencia a issue e
   segue o molde de `.github/pull_request_template.md`. Criar o branch, commitar e abrir o PR é do
   agente — não espera aprovação.
3. **CI.** O PR roda no GitHub (abaixo), em dois workflows: o portão de dados (`data-gate.yml`, com
   o workflow da `main`, para o PR não enfraquecer o próprio portão) e a suíte em Python 3.11–3.14
   (`ci.yml`). Os dois precisam ficar verdes: a proteção da `main` exige o status `data-gate (status)`
   e os quatro `tests`. Mudança no portão só vale para os PR abertos depois do merge: o evento dele
   só lê o workflow da `main`.
4. **Merge.** O PR entra quando o CI está verde e o Bugbot aprova a ponta atual. O CI verde é
   sempre obrigatório: status `data-gate (status)` e os quatro `tests`, com o run do portão já
   terminado — status verde, não pendente. O dono não precisa dizer "ok". Ele pode pedir mudança
   ou reverter. O passo a passo para o agente está em "Quando fazer o merge", abaixo.

## Proteção da `main`

Um ruleset do repositório: a `main` só muda por PR, com o status `data-gate (status)` e os quatro
`tests` verdes; push forçado e apagar a `main` são recusados — sem exceção, nem para quem administra
o repositório. Push direto na `main` volta recusado pelo GitHub.

O ruleset da `main` não exige aprovação humana: quem mantém é um só, e o GitHub não deixa ninguém
aprovar o próprio PR. O merge segue a regra acima (CI verde e Bugbot na ponta atual, ou CI verde com
a nota de que o Bugbot não revisou). Pelo mesmo motivo não há `CODEOWNERS`: revisão obrigatória de
dono de código travaria todo PR que mexe no portão. E o portão não depende dela: roda com o workflow
e os scripts da `main` (abaixo), e um PR não consegue enfraquecê-lo para si mesmo.

## O que nunca entra no repositório

O repositório é público. Nada do dono vai para lá: nomes, e-mails, pessoas do ledger, canais do
Slack, caminhos da máquina, segredos — e nada da empresa do dono. Use os dados fictícios da padaria
(`marina-demo`, `contato@example.com`). Em mudança de tela, print e vídeo saem apenas do vault de
demonstração.

## Portão de dados

Duas varreduras, em lugares diferentes, com as regras do `brain upstream scan` (caminho de máquina,
segredo, workspace do Slack, dado pessoal da instância). A do CI soma uma **lista privada de termos**
— nome de empresa, de rede interna, o que o mantenedor nunca quiser ver lá — e o anexo fechado:

- **Na máquina, antes do push.** O hook `pre-push` varre os commits que o push leva e barra achados.
  Na máquina de quem mantém, com a cópia da lista privada (`~/.config/brain/public-denylist`, ou o
  caminho em `BRAIN_PUBLIC_DENYLIST`), ele roda o portão inteiro — a lista privada e o anexo fechado
  — antes de o branch ficar público; a saída do push diz `com a lista privada desta máquina e o anexo
  fechado`. Lista ilegível, vazia ou com termo curto barra o push; `BRAIN_PUBLIC_DENYLIST=` (vazio)
  desliga para um push. Sem a lista, o hook segue só com as regras públicas — é o caso de toda outra
  instância.
- **No CI, em todo PR e em todo push na `main`.** O job `data-gate` (`data-gate.yml`) varre o que o
  PR acrescenta à `main` (`origin/main` até a ponta do branch), commit a commit.

No CI a lista privada mora num segredo do repositório (`PUBLIC_DENYLIST_B64`: o arquivo da lista em
base64), que só o job `data-gate` recebe — nunca vai ao código, e o job da suíte, que executa o
código do PR, não a vê. O job varre com os scripts e a configuração da `main`, num worktree do PR:
o PR traz os commits, não as regras. Sem a lista (ausente, vazia, toda em comentário ou com termo
curto demais) o portão falha: ele não atesta nada.

Além dos termos, contam como dado: nome e e-mail de autor e de quem commitou em commit novo (de
e-mail novo, só o domínio; identidade que já aparece num commit público não conta), texto em UTF-16
e UTF-32 e em CP1252 (planilha em pt-BR exportada pelo Excel), e arquivo que a varredura não varre —
grande demais (mais de 50 MB) ou ilegível. Não varrido nunca é "limpo".

O termo casa nas formas do mesmo texto: nome de arquivo decomposto (NFD, como vem do macOS) e nome
com espaço a mais (dois espaços, tabulação) são o mesmo nome. A isenção é só `marina-demo` e `heitor-demo` (ou quem o ledger marca com `demo`).
Um `*-demo` qualquer não isenta: `<termo da lista privada>-demo` continua dado de empresa de verdade.

**O push da `main` é alarme, não bloqueio.** No push o portão roda depois que o conteúdo já está público, e
com o workflow do próprio push. O que bloqueia é o status no PR, exigido pela proteção da `main`.

**O portão é outro arquivo, e o que vale é um status de commit.** `ci.yml` é o workflow DO PR: quem
abre o PR pode editá-lo. Se o portão morasse nele, bastaria apagar um `if:` — no `pull_request`, job
"skipped" conta como sucesso — ou acrescentar um job de mesmo nome: o check run casa pelo texto. Por
isso o portão vive em `data-gate.yml`, no evento que usa o workflow da `main`, sem `if:` nenhum até o
portão rodar, e publica o resultado como status de commit `data-gate (status)` na ponta do PR, com o
token do job. PR de fork só tem token de leitura: não consegue emitir um igual. A proteção da `main`
exige esse status — nunca o check `data-gate`. `tests/test_ci_hardening.py` trava tudo isso.

**O status nasce antes de qualquer checkout.** O GitHub exige status e check de mesmo nome os dois
só quando os dois existem: até o último passo publicar, só existiria o check do fork — e bastaria. Por
isso o primeiro passo do job publica o status `pending` (só o curl da imagem e o token do job), e o
último o troca por `success`, `failure` ou `error` — sem o script quando o checkout da `main`
falhou. A imagem do job é fixada por digest: com tag móvel, a imagem mudaria sem passar pelo
repositório. Para atualizar, troque o digest de `python:3.12` num PR (`crane digest python:3.12`).

O portão — no CI, e no hook com a lista — barra também **anexo fechado**: arquivo compactado ou documento (zip, gzip, 7z, RAR, PDF,
Office), cópia de banco e de arquivo (`.dump`, `.backup`, `.bak`; dump do PostgreSQL também pela
assinatura), keystore (`.p12`, `.pfx`, `.kdbx`) e texto cifrado (`.gpg`, `.age`) que o PR acrescenta
é achado por si, mesmo sem termo — o portão não lê o que está comprimido dentro. Imagem e vídeo não são bloqueados: captura de tela com dado interno só é vista por quem revisa.

Para rodar à mão, da pasta do checkout, com a sua cópia da lista (o hook já roda o mesmo no push):

    python3 scripts/dev/public_gate.py gate --base origin/main --denylist ~/.config/brain/public-denylist

Códigos de saída: 0 limpo · 4 achado (só arquivo, linha e regra: o valor achado nunca é ecoado) · 1 erro.

No CI, nenhum achado sai com caminho — nem o da lista privada, nem o das regras públicas. O log é
público, e quem abre PR de fork escolhe os nomes de arquivo do alcance: caminho impresso de um
candidato a termo e omitido de outro diz qual deles está na lista. Da lista privada sai um bit por
execução ("ao menos um termo aparece no alcance"); das demais regras, só os nomes. Erro imprime só a
classe da exceção. Na máquina, acrescente `--detalhes` para ver onde bateu (e a mensagem do erro,
com termo da lista mascarado).

## Onde o CI roda

Nos runners hospedados do GitHub (`ubuntu-24.04` para a suíte em contêiner e `macos-latest` para a
mesma suíte sem contêiner), numa máquina nova para cada job. O repositório é
público, e nele os runners padrão do GitHub são gratuitos.

**Nunca em runner próprio.** O workflow do `pull_request` é o do PR: quem abre o PR escolhe onde o
job roda e o que ele executa. Num repositório público, um job desse evento em runner próprio entrega
essa máquina a qualquer fork — por isso o workflow não tem nenhum, e `tests/test_ci_hardening.py`
barra um `runs-on` que não seja `ubuntu-24.04` ou `macos-latest` — os dois hospedados pelo GitHub.
Runner próprio continua proibido.

O workflow não usa actions em JavaScript: o checkout é git puro. No job Linux o Python vem da imagem
oficial `python:` e o `node` entra por um tarball com versão e checksum fixados; no job macOS não há
contêiner, e o `node` entra por um tarball de macOS, também com checksum fixado. O `pip` só instala o
que o `requirements` trava por hash.

O repositório aceita só actions e workflows dele mesmo (`local_only`): nenhum `uses:` de fora roda,
nem num PR que tente acrescentar um. O token do job nasce só de leitura — cada job pede o que
precisa —, e workflow de PR de quem vem de fora só roda depois que quem mantém aprova.

### Trocar a lista privada

A lista nasce na máquina do mantenedor (`~/.config/brain/public-denylist`, 0600) e vai para o
segredo em base64; quem faz isso precisa ser administrador do repositório:

    base64 < ~/.config/brain/public-denylist | gh secret set PUBLIC_DENYLIST_B64 --repo BVLCQ/second-brain-framework

Um termo por linha, ou separado por vírgula. Linha que começa com `#` é comentário; comentário no
meio de um termo não existe (vira parte dele). Termo com menos de 4 caracteres é recusado: o portão
falha em vez de varrer uma lista menor do que a pedida. O valor novo vale para a próxima execução
do CI.

Acento conta: `cafe` não acha `café`, nem o contrário (a forma decomposta do macOS acha — é a mesma
grafia). Termo que aparece com e sem acento entra na lista nas duas grafias.

## Evidência no PR

O GitHub não tem API para anexar arquivo a issue ou PR. O caminho usado aqui é um release rascunho,
um por PR:

    scripts/dev/pr_evidence.sh <número do PR> antes-painel.png depois-painel.png fluxo.mp4

Os anexos ficam num release rascunho (`evidence/pr-<n>`): não aparecem na página de releases, e os
links só abrem para quem tem acesso de escrita ao repositório. O script imprime o trecho de Markdown
para o corpo do PR. Print e vídeo abrem como download, não tocam dentro da página — para isso,
anexe pelo navegador (arrastar para o campo de comentário).

## Quando fazer o merge

Espere o Bugbot na ponta atual, o SHA do PR. O CI verde continua obrigatório: status `data-gate (status)`
e os quatro `tests`.

- O Bugbot aprovou essa ponta: faça o merge.
- O check do Bugbot foi pulado por falta de crédito, ou não há revisão depois de 30 minutos com o CI
  verde: faça o merge e registre no corpo do PR que entrou sem a revisão do Bugbot. Check pulado não
  é revisão. Acompanhamento interrompido também não.
- Achado do Bugbot: corrija o que procede, responda o resto e espere de novo a ponta nova.

O dono não precisa dizer "ok". A proteção da `main` continua: só por PR, CI obrigatório, sem push
forçado. Nunca `--force`, nunca `--no-verify`. Este texto é a regra. O ruleset do GitHub já não exige
aprovação humana; esta seção não muda o ruleset, descreve quando o agente faz o merge.

## Dependências que o Brain instala

Toda dependência que o Brain instala sozinho (programa de contêineres, memória, LM Studio, decisor
local) segue cinco etapas, nesta ordem: detectar, instalar, subir, conferir, reparar. A pessoa vê o
estado de cada etapa em português simples, sem comando de terminal. Falha conhecida vira uma causa
(`port_busy`, `runtime_stopped`, `disk_full`, `download_interrupted`, `provider_key_rejected`,
`lmstudio_model_missing`) e uma ação de reparo. `brain doctor --fix --apply` refaz só a etapa que
falhou; o resultado traz o código da causa para a tela de Saúde ligar depois. A conferência grava um
documento de teste, busca e apaga; no modo full inclui a saúde do LLM. Cada causa conhecida tem teste.
