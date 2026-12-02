# Brain no Windows, pelo WSL2

O Brain no Windows roda dentro do Ubuntu do WSL2. Não há instalação nativa:
se você abrir o `brain` no PowerShell ou no prompt do Windows, ele pede para
usar este guia e sai.

Exemplo: o heitor-demo, da Padaria Pão Quente, usa Windows 11. A marina-demo
usa o mesmo Brain no Mac. Os dois compartilham o jeito de trabalhar; só o
caminho da pasta muda. O contato de demonstração é `contato@example.com`.

## 1. Ubuntu no WSL2

No Windows 11, instale o Ubuntu 24.04 pela Microsoft Store (ou `wsl --install -d Ubuntu-24.04`
num terminal do Windows, uma vez). Abra o Ubuntu pelo Windows Terminal.

Confira se é WSL2:

    wsl.exe -l -v

A coluna VERSION do Ubuntu tem de ser 2.

## 2. A pasta do Brain fica no disco do Linux

O vault não pode morar em `/mnt/c` nem em `/mnt/d`. Esse disco é o do Windows,
e o Brain fica lento demais nele.

Crie a instância dentro do Linux, por exemplo:

    mkdir -p "$HOME/Apps"
    cd "$HOME/Apps"
    sh install.sh

No heitor-demo isso vira `/home/heitor-demo/Apps/second-brain-framework`.
O doctor avisa se a pasta estiver debaixo de `/mnt/`.

## 3. Rede espelhada

O LM Studio fica no Windows e o Brain, no Ubuntu. Para os dois se enxergarem
em `localhost`, ligue a rede espelhada. No Windows, o arquivo
`%UserProfile%\.wslconfig` (do heitor-demo: a pasta do usuário no Windows):

    [wsl2]
    networkingMode=mirrored

Feche o Ubuntu (`wsl.exe --shutdown` no Windows) e abra de novo.

Se a rede espelhada não estiver disponível, no LM Studio marque "serve on local
network" e grave o endereço do Windows no slot de embeddings do Brain
(Base URL). Não grave um IP fixo do modo NAT: ele muda a cada boot. O doctor
mostra o endereço que está configurado.

## 4. Pacotes do Ubuntu

O Ubuntu mínimo não traz o módulo de ambiente virtual nem o abridor de links
do Windows:

    sudo apt update
    sudo apt install -y python3-venv wslu

O `wslu` traz o `wslview`, que abre o painel no navegador do Windows.
Sem ele, o Brain tenta o abridor do Linux e o doctor avisa para instalar o `wslu`.

## 5. Rotina diária (cron e systemd)

O noturno usa o cron. No WSL o cron só dispara com o systemd ligado.
Em `/etc/wsl.conf`, dentro do Ubuntu:

    [boot]
    systemd=true

Depois, no Windows: `wsl.exe --shutdown` e abra o Ubuntu de novo.
Confira com `systemctl is-system-running` e, na pasta do Brain,
`./brain schedule install`. O doctor mostra um aviso se o systemd não estiver
ativo — a instalação e o uso do painel continuam.

## 6. Memória local e o LM Studio

Instale o LM Studio no Windows, não dentro do Ubuntu. Carregue o modelo de
embeddings e ligue o servidor. Com a rede espelhada, o padrão
`http://localhost:1234/v1` vale. O doctor usa o endereço gravado no slot de
embeddings; se estiver vazio, olha `localhost:1234`.

## 7. Abrir o painel

`./brain open` usa o `wslview` quando ele existe e o abridor do Linux quando
não existe. O ícone `.desktop` aparece no menu do Ubuntu; no Windows 11 com
WSLg ele pode surgir no Menu Iniciar. Se o navegador não abrir, instale o
`wslu` (passo 4).

## 8. Desfazer

Na pasta do Brain: `./brain app uninstall`. Para remover o Ubuntu inteiro,
no Windows: `wsl.exe --unregister Ubuntu-24.04` (o nome é o da distro).
Isso apaga o disco do Linux, inclusive o vault que estava fora de `/mnt/c`.
