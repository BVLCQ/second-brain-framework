"""Utilidades sem dependência: tempo, texto, arquivos."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import sys
import unicodedata
import urllib.parse
import webbrowser
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    import fcntl
except ImportError:  # pragma: no cover — Windows não é alvo (cron/launchd)
    fcntl = None

_TZ_NAME = "America/Sao_Paulo"

WEEKDAYS_PT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MONTHS_PT = ["jan", "fev", "mar", "abr", "mai", "jun",
             "jul", "ago", "set", "out", "nov", "dez"]


class BrainError(Exception):
    """Erro de uso/validação: mensagem curta, sem stack, exit code != 0."""

    def __init__(self, msg: str, code: int = 1):
        super().__init__(msg)
        self.code = code


def set_timezone(name: str) -> None:
    global _TZ_NAME
    ZoneInfo(name)  # valida cedo
    _TZ_NAME = name


def tz() -> ZoneInfo:
    return ZoneInfo(_TZ_NAME)


def now() -> datetime:
    """Agora no fuso da instância. BRAIN_NOW (ISO) congela o relógio — testes e demo."""
    fixed = os.environ.get("BRAIN_NOW")
    if fixed:
        dt = datetime.fromisoformat(fixed)
        # com fuso explícito (`…Z`, `+00:00`), converte: "hoje" é sempre no fuso da instância
        return dt.astimezone(tz()) if dt.tzinfo else dt.replace(tzinfo=tz())
    return datetime.now(tz())


def today() -> date:
    return now().date()


def iso_now() -> str:
    return now().isoformat(timespec="seconds")


def parse_date(value: str | date | None) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as e:
        raise BrainError(f"data inválida: {value!r} (use AAAA-MM-DD)") from e


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=tz())


def fold(text: str) -> str:
    """Forma canônica para comparar nomes: minúsculas, sem acento, espaços colapsados."""
    nfkd = unicodedata.normalize("NFKD", text or "")
    no_marks = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", no_marks).strip().lower()


def slugify(text: str, max_len: int = 48) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", fold(text)).strip("-")
    return s[:max_len].strip("-") or "item"


def owner_slug(name: str, max_len: int = 32) -> str:
    """Id do dono gerado a partir do nome ("Marina Demo" → "marina-demo"). Instância é de uma pessoa só:
    ninguém precisa inventar id. Nome sem nenhuma letra/dígito latino (ex.: só ideogramas) cai em "dono"."""
    if not re.search(r"[a-z0-9]", fold(name)):
        return "dono"
    return slugify(name, max_len)


def sha(text: str | bytes, n: int = 16) -> str:
    # `surrogateescape`: linha de diff lida com byte que não é UTF-8 (o nome do arquivo vira rótulo do
    # achado) chega aqui com surrogate; sem ele a impressão digital caía em vez de sair.
    data = text.encode("utf-8", "surrogateescape") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()[:n]


def atomic_write(path: Path, text: str) -> bool:
    """Escreve só se o conteúdo mudou (não perturba editores/sync abertos). Retorna True se escreveu."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())                # goals.md/brain.toml: sem fsync, queda de energia deixa o arquivo vazio
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)        # sem `.goals.md.xxxx` órfão no vault
        raise
    return True


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def write_json(path: Path, data) -> None:
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def jsonable(obj, esc):
    """Cópia de `obj` para o `--json`: toda string passa por `esc`. Nome de arquivo vem do sistema de arquivos ou
    do git e pode guardar surrogate (byte que não é UTF-8 válido); a saída vai com `ensure_ascii=False`, e stdout
    em UTF-8 não imprime surrogate — o comando caía no meio do relato em JSON. `esc` é a função que a tela já usa
    para o nome em cada módulo; na saída o byte aparece como escape, como no relato em texto."""
    if isinstance(obj, str):
        return esc(obj)
    if isinstance(obj, dict):
        return {k: jsonable(v, esc) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v, esc) for v in obj]
    return obj


_held_locks = threading.local()          # caminhos já travados nesta thread (re-entrância do flock)


@contextlib.contextmanager
def locked_state(path: Path) -> Iterator[None]:
    """Trava cross-processo (flock em `<path>.lock`) para leitura-modificação-escrita de JSON de estado —
    dois `brain` concorrentes (TUI + noturno, snapshot + repos) não se pisam.

    Re-entrante na thread: `repos pull` segura o estado e chama `snapshot.take`, que também trava."""
    key = str(path)
    held = getattr(_held_locks, "paths", None)
    if held is None:
        held = _held_locks.paths = set()
    if key in held:
        yield
        return
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            held.add(key)
            try:
                yield
            finally:
                held.discard(key)
        finally:
            if fcntl:
                fcntl.flock(fh, fcntl.LOCK_UN)


_DUR_RE = re.compile(r"^\s*(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*(?:m|min)?)?\s*$", re.I)


def parse_duration(value: str | int | None, day_minutes: int = 480) -> int | None:
    """'90m' · '2h' · '1h30' · '1d' (= um dia de trabalho) · 45 → minutos."""
    if value in (None, ""):
        return None
    if isinstance(value, int):
        return value
    v = str(value).strip().lower().replace(" ", "")
    m = re.fullmatch(r"(\d+)h(\d+)", v)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = _DUR_RE.fullmatch(v)
    if not m or not any(m.groups()):
        raise BrainError(f"duração inválida: {value!r} (ex.: 90m, 2h, 1h30, 1d)")
    d, h, mi = (int(x) if x else 0 for x in m.groups())
    return d * day_minutes + h * 60 + mi


def fmt_duration(minutes: int | None) -> str:
    if not minutes:
        return "—"
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h}h{m:02d}"
    return f"{h}h" if h else f"{m}min"


def fmt_date(d: date | str | None, with_weekday: bool = False) -> str:
    d = parse_date(d) if not isinstance(d, date) else d
    if d is None:
        return "—"
    s = f"{d.day:02d}/{d.month:02d}"
    return f"{WEEKDAYS_PT[d.weekday()]} {s}" if with_weekday else s


def week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_label(key: str) -> str:
    y, w = key.split("-W")
    monday = date.fromisocalendar(int(y), int(w), 1)
    sunday = monday + timedelta(days=6)
    return f"semana {int(w)} · {fmt_date(monday)}–{fmt_date(sunday)}"


def days_between(a: date, b: date) -> int:
    return (b - a).days


def pid_alive(pid: int) -> bool:
    """O processo existe? Sondagem sem sinal. No Windows `os.kill(pid, 0)` TERMINA o processo (TerminateProcess),
    então ali a resposta é "não sei" (True) e quem decide é outra evidência — ex.: o ping autenticado da ponte."""
    if sys.platform.startswith("win"):
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                                   # existe, mas é de outro usuário
    return True


# Grafias que desligam de propósito. Qualquer outro valor não vazio conta como ligado:
# ``y``, ``enabled``, ``2``, ``sim`` não podem passar como "dono presente" (#232, falha fechada).
_ENV_FLAG_OFF = frozenset({"0", "false", "no", "off"})
_ENV_FLAG_ON = frozenset({"1", "true", "yes", "on"})
_ENV_FLAG_WARNED: set[tuple[str, str]] = set()


def _env_flag(name: str) -> bool:
    """A variável está ligada? Ausente, vazia ou grafia explicitamente falsa (``0``/``false``/``no``/``off``) = não.

    O resto — inclusive valor não reconhecido — conta como sim. Lista de verdadeiros falhava aberta:
    ``BRAIN_AGENT=y`` ou ``BRAIN_NIGHTLY=2`` desarmava o gate (#134 alargou a lista; #232 fecha).
    Valor fora das duas listas avisa uma vez em stderr e ainda conta como ligado. ``0``/``false``/``no``/``off``
    continuam o caminho do dono."""
    raw = os.environ.get(name)
    if raw is None:
        return False
    s = raw.strip().lower()
    if not s or s in _ENV_FLAG_OFF:
        return False
    if s not in _ENV_FLAG_ON:
        key = (name, s)
        if key not in _ENV_FLAG_WARNED:
            _ENV_FLAG_WARNED.add(key)
            print(f"aviso: {name}={raw.strip()!r} não é 1/true/yes/on nem 0/false/no/off; tratado como ligado",
                  file=sys.stderr)
    return True


def is_nightly() -> bool:
    """`BRAIN_NIGHTLY` ligado? Única leitura do modo noturno (o agente headless roda sem dono presente).

    Falha fechada (#232): só ``0``/``false``/``no``/``off`` (e vazio/ausente) desligam. Comparar com uma
    lista de verdadeiros fazia ``BRAIN_NIGHTLY=2`` ou ``enabled`` desarmar as recusas de gate em silêncio."""
    return _env_flag("BRAIN_NIGHTLY")


def background_priority(run) -> bool:
    """Este processo está na prioridade de segundo plano do macOS (4)? `run(cmd) -> (código, saída)`.

    Todo filho herda essa prioridade e fica nela mesmo depois que o pai termina, e `taskpolicy -B` não a tira.
    Quem vai ligar algo que continua no ar (a VM do OrbStack) pergunta antes. Na dúvida, False."""
    if not on_macos():
        return False
    code, out = run(["/bin/ps", "-o", "pri=", "-p", str(os.getpid())])
    try:
        return code == 0 and int(out) <= 4
    except ValueError:
        return False


def is_agent() -> bool:
    """`BRAIN_AGENT` ligado? Subprocesso do agente não aprova, não responde pelo dono e não aplica `brain update`.

    Mesma leitura fechada de `is_nightly` (#232): valor não reconhecido conta como agente."""
    return _env_flag("BRAIN_AGENT")


def split_csv(value: str | list | None) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        out: list[str] = []
        for v in value:
            out.extend(split_csv(v))
        return out
    return [p.strip() for p in str(value).split(",") if p.strip()]


def relpath(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


# ── abrir o painel: reaproveita a aba do Brain que já está aberta (macOS) ──────────────────────────────────
# bundle id (minúsculo) do navegador padrão → (nome do app, família do AppleScript).
_SCRIPTABLE = {   # navegadores que o AppleScript controla; a aba do Brain é procurada em TODOS os
    # que estiverem rodando (padrão primeiro) — o dono nem sempre guarda o painel no navegador padrão
    "com.apple.safari": ("Safari", "safari"),
    "com.google.chrome": ("Google Chrome", "chromium"),
    "com.brave.browser": ("Brave Browser", "chromium"),
    "com.microsoft.edgemac": ("Microsoft Edge", "chromium"),
    "company.thebrowser.browser": ("Arc", "chromium"),
    "org.chromium.chromium": ("Chromium", "chromium"),
    "com.vivaldi.vivaldi": ("Vivaldi", "chromium"),
    "com.operasoftware.opera": ("Opera", "chromium"),
}
# JXA (`osascript -l JavaScript`). argv: pid · modo (read|focus|set) · prefixo da aba · URL de destino.
# Fala com o PROCESSO (`SBApplication` por pid), não com o nome do app: com duas instâncias do mesmo navegador — o
# Chrome do dono e um Chrome headless de automação (agente, testes), mesmo nome e mesmo bundle —, o
# `tell application "Google Chrome"` do AppleScript ia para a instância errada, não achava a aba e o painel abria
# outra a cada clique. Por pid também não há como abrir o navegador: o processo já existe (o chamador o achou).
_JXA_FIND_TAB = r'''ObjC.import("ScriptingBridge");
function run(argv) {
  var pid = parseInt(argv[0], 10), mode = argv[1], prefix = argv[2], target = argv[3];
  try {
    var app = $.SBApplication.applicationWithProcessIdentifier(pid);
    if (!app || app.isNil()) return "";
    var wins = app.valueForKey("windows");
    for (var i = 0; i < wins.count; i++) {
      var w = wins.objectAtIndex(i), tabs = w.valueForKey("tabs");
      for (var j = 0; j < tabs.count; j++) {
        try {
          var t = tabs.objectAtIndex(j), url = ObjC.unwrap(t.valueForKey("URL"));
          if (typeof url !== "string" || url.indexOf(prefix) !== 0) continue;
          if (mode === "read") return url;
          if (mode !== "focus" && url !== target) t.setValueForKey($(target), "URL");
          __SELECT_TAB__
          try { w.setValueForKey(false, "__MINIMIZED__"); } catch (e) {}
          w.setValueForKey(1, "index");
          app.activate;
          return "ok";
        } catch (e) {}
      }
    }
  } catch (e) {}
  return "";
}'''
_FIND_TAB = {   # família → script. Só roda contra um processo que já existe: nunca abre o navegador.
    "safari": _JXA_FIND_TAB.replace("__SELECT_TAB__", 'w.setValueForKey(t, "currentTab");')
                           .replace("__MINIMIZED__", "miniaturized"),
    "chromium": _JXA_FIND_TAB.replace("__SELECT_TAB__", 'w.setValueForKey(j + 1, "activeTabIndex");')
                             .replace("__MINIMIZED__", "minimized"),
}


def _default_browser() -> tuple[str, str] | None:
    """(app, família) do navegador padrão do macOS, se for um que o AppleScript controla; senão None."""
    import plistlib
    path = Path.home() / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"
    try:
        handlers = plistlib.loads(path.read_bytes()).get("LSHandlers", [])
    except Exception:  # noqa: BLE001 — ausente/ilegível: sem padrão conhecido
        return None
    for h in handlers:
        if h.get("LSHandlerURLScheme") in ("https", "http") and h.get("LSHandlerRoleAll"):
            return _SCRIPTABLE.get(str(h["LSHandlerRoleAll"]).lower())
    return None


def require_http_url(url: str, field: str) -> str:
    """Aceita apenas URL http:// ou https:// com host não vazio e sem espaços nem caracteres de controle.
    Levanta `BrainError` (code=4) nomeando `field`. É o validador único de URL que vem de fora e vai para o ledger
    (formulário, `--link`, `--url`, resposta da API): o painel abre o que estiver gravado, então o esquema é
    conferido na porta de entrada, não só no cliente."""
    if not isinstance(url, str) or not url:
        raise BrainError(f"{field}: URL inválida — esperado http:// ou https:// com host", code=4)
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise BrainError(f"{field}: URL inválida — não pode conter espaços nem caracteres de controle", code=4)
    try:
        parts = urllib.parse.urlsplit(url)
        _ = parts.port
    except ValueError as e:
        raise BrainError(f"{field}: URL inválida — esperado http:// ou https:// com host", code=4) from e
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc or not parts.hostname:
        raise BrainError(f"{field}: URL inválida — esperado http:// ou https:// com host", code=4)
    return url


def _tab_prefix(url: str) -> str | None:
    """O que identifica uma aba do Brain já aberta: a origem da ponte local (qualquer rota/token) ou o arquivo `file://`.
    Qualquer outro endereço não é reaproveitado."""
    m = re.match(r"(https?://127\.0\.0\.1:\d+/)", url)
    if m:
        return m.group(1)
    return url.split("#", 1)[0] if url.startswith("file://") else None


def _page_hash(url: str) -> str:
    """Rota que sobra no fragmento depois de tirar o token `t=` e o ticket `k=`."""
    frag = urllib.parse.urlsplit(url).fragment
    return "&".join(p for p in frag.split("&") if p and not p.startswith("t=") and not p.startswith("k="))


def _without_session_token(url: str) -> str:
    """Tira o token longo (`t=`) da URL. O ticket `k=` fica: é de um uso e curta vida.

    O que vai para argv (`osascript`, `/usr/bin/open`) não pode carregar o token da sessão.
    """
    if not isinstance(url, str) or not url:
        return url
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "t"]
    frag_parts = [p for p in parts.fragment.split("&") if p and not p.startswith("t=")]
    frag = "&".join(frag_parts)
    return urllib.parse.urlunsplit((
        parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), frag,
    ))


def _reused_tab_url(url: str, page: str = "") -> str:
    """Garante mudança de query (`?n=<nonce>`) ao reaproveitar aba da ponte local,
    forçando navegação completa para o boot consumir o ticket `k=` (ou um `#t=` colado) uma única vez.

    `page` entra no fragmento antes do token, para o boot deixar a rota do dono.
    """
    if not re.match(r"https?://127\.0\.0\.1:\d+/", url):
        return url
    parts = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k != "n"]
    q.append(("n", secrets.token_hex(4)))
    frag = parts.fragment
    if page:
        frag = f"{page}&{frag}" if frag else page
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(q), frag)
    )


def on_macos() -> bool:
    """True no macOS nativo. Seam de plataforma (ver in_wsl)."""
    return sys.platform == "darwin"


def on_linux() -> bool:
    """True no Linux nativo ou WSL2. Seam de plataforma (ver in_wsl)."""
    return sys.platform == "linux"


def in_wsl() -> bool:
    """True dentro do WSL2 (Linux sob Windows). Seam de plataforma: no WSL o LM Studio
    mora no host Windows (plano platform-support) — instalar um segundo dentro do WSL
    brigaria pelo :1234 da rede espelhada."""
    if sys.platform != "linux":
        return False
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False


def focus_open_tab(url: str, *, focus_only: bool = False, keep_route: bool = False) -> bool:
    """macOS: já existe uma aba do Brain em ALGUM navegador aberto? Então a traz para a frente.

    `focus_only`: a ponte já estava no ar e o token vale — só ativa a aba, sem gravar URL.
    `keep_route`: a ponte subiu de novo — entrega o token novo e conserva a rota da aba.
    Sem os dois: aponta a aba para a URL pedida (onboarding, por exemplo).
    False = não achou em nenhum / sem permissão — quem chama abre normalmente. Nunca abre navegador.
    O token de sessão (`t=`) é removido antes do argv.
    Cada instância aberta do navegador é consultada pelo pid (`_gui_pids`): o Chrome do dono e um Chrome de
    automação rodando ao mesmo tempo são dois processos com o mesmo nome.
    """
    import subprocess
    url = _without_session_token(url)
    prefix = _tab_prefix(url)
    if not prefix or sys.platform != "darwin":
        return False
    target = _reused_tab_url(url)
    mode = "focus" if focus_only else "set"
    script_mode = "focus" if focus_only else ("read" if keep_route else mode)
    default = _default_browser()
    cands = ([default] if default else []) + [v for v in _SCRIPTABLE.values() if v != default]
    for app, family in cands:
        try:
            pids = _gui_pids(app)
        except (OSError, subprocess.SubprocessError):
            continue
        for pid in pids:
            got = _run_find_tab(family, pid, script_mode, prefix, target)
            if keep_route and not focus_only:
                if not got.startswith(prefix):
                    continue
                # a mesma instância que tem a aba: a rota lida dela volta para ela
                got = _run_find_tab(family, pid, "set", prefix, _reused_tab_url(url, page=_page_hash(got)))
            if got == "ok":
                return True
    return False


def _gui_pids(app: str) -> list[str]:
    """PIDs das instâncias abertas de `app` (`pgrep -x`), sem as headless.

    Um Chrome de automação (o navegador de um agente, uma suíte de testes) tem o mesmo nome e o mesmo bundle do
    Chrome do dono, mas nenhuma janela na tela: focar uma aba ali não mostraria nada. Lista vazia = não está aberto.
    """
    import subprocess
    r = subprocess.run(["/usr/bin/pgrep", "-x", app], capture_output=True, text=True, timeout=3)
    if r.returncode != 0:
        return []
    pids = [p for p in (r.stdout or "").split() if p.isdigit()]
    if not pids:
        return []
    headless: set[str] = set()
    try:
        ps = subprocess.run(["/bin/ps", "-ww", "-o", "pid=,args=", "-p", ",".join(pids)],
                            capture_output=True, text=True, timeout=3)
        for line in (ps.stdout or "").splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2 and "--headless" in parts[1]:
                headless.add(parts[0])
    except (OSError, subprocess.SubprocessError):
        pass                                        # sem `ps`: consulta todas; a aba que importa está na do dono
    return [p for p in pids if p not in headless]


def _run_find_tab(family: str, pid: str, mode: str, prefix: str, target: str) -> str:
    """Roda `_FIND_TAB[family]` contra o processo `pid`. "" = não achou, sem permissão, erro ou tempo esgotado."""
    import subprocess
    try:
        r = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", _FIND_TAB[family], pid, mode, prefix, target],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


class _MacOpen(webbrowser.BackgroundBrowser):
    """`/usr/bin/open` (traz o navegador para a frente), depois de tentar reaproveitar a aba do Brain que já está aberta."""

    def open(self, url, new=0, autoraise=True):  # noqa: A002
        url = _without_session_token(url)
        return focus_open_tab(url) or super().open(url, new, autoraise)


_MAC_REGISTERED = False



def wsl_open_hint() -> str:
    """Dica quando nem o wslview nem o xdg-open existem dentro do WSL."""
    return "Para abrir no navegador do Windows, instale o pacote wslu (ele traz o comando wslview)."


def _open_via_wsl(target: str) -> bool:
    """Abre uma URL ou um arquivo no Windows a partir do WSL2.

    Prefere `wslview` (pacote wslu). Sem ele, tenta `xdg-open`. Devolve False
    se nenhum dos dois existir ou se o processo não puder ser criado — quem chama
    mostra `wsl_open_hint`.
    """
    import shutil
    import subprocess
    tool = shutil.which("wslview") or shutil.which("xdg-open")
    if not tool:
        return False
    try:
        proc = subprocess.Popen(
            [tool, target],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return False
    # o visualizador pode durar o que o painel durar: recolhe o filho em segundo plano (sem zumbi, como opener._spawn)
    import threading
    threading.Thread(target=proc.wait, daemon=True).start()
    return True


def open_url(url: str) -> bool:
    """Abre `url` no navegador padrão. No macOS usa `/usr/bin/open`, que traz o navegador para a frente
    (o caminho padrão do `webbrowser`, via osascript, abre a aba mas não ativa o app — vindo do ícone
    do painel, parecia que nada acontecia) e, se o Brain já estiver aberto lá, reaproveita a aba em vez de abrir outra
    (`focus_open_tab`). Segue sendo `webbrowser.open`: um só ponto de abertura, que os testes conseguem interceptar
    — e, interceptado, nunca mexe nas abas do dono."""
    global _MAC_REGISTERED
    url = _without_session_token(url)
    if in_wsl():
        if _open_via_wsl(url):
            return True
        sys.stderr.write(wsl_open_hint() + "\n")
        return False
    if sys.platform == "darwin" and os.access("/usr/bin/open", os.X_OK) and not _MAC_REGISTERED:
        webbrowser.register("macos-open", None, _MacOpen("/usr/bin/open"), preferred=True)
        _MAC_REGISTERED = True
    return webbrowser.open(url)
