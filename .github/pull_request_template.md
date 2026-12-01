<!-- Repositório público: prints e vídeos só com o vault de demonstração (a padaria fictícia) —
     nunca dado real de pessoas, empresas ou da sua instância. Para o vídeo e para o antes/depois em
     imagem, use `scripts/dev/pr_evidence.sh <número do PR> <arquivos>`: ele põe os anexos num
     release rascunho que só quem mantém o repositório abre, e imprime os links para colar aqui. -->

Fecha #

## O que muda

## Evidência

- [ ] Vídeo do fluxo novo (ou a gravação do terminal, quando a mudança não é de tela)
- [ ] Antes/depois em imagem, quando muda alguma tela

## Gates

- [ ] CI verde: status `data-gate (status)` e os quatro `tests` (Python 3.11–3.14), com o run do portão já terminado
- [ ] Revisão do Bugbot na ponta atual, ou nota no corpo de que o Bugbot estava sem crédito (ou sem revisão depois de 30 minutos de CI verde). Check pulado não conta como revisão.
- [ ] O push passou pelo hook com a lista privada (a saída diz `com a lista privada desta máquina e o anexo fechado`); à mão: `python3 scripts/dev/public_gate.py gate --base origin/main --denylist <lista privada> --detalhes`

## Fora do escopo
