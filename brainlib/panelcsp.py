"""CSP do painel: hash sha256 de cada script inline. script-src nao usa unsafe-inline.

O bloco executavel e cada <script> sem atributos. O script application/json dos dados
nao entra no hash: o render troca __DATA__ e a copia file:// continua valida.
style-src segue unsafe-inline porque o CSS do painel e inline.
"""
from __future__ import annotations

import base64
import hashlib
import re

_EXEC_SCRIPT = re.compile(r"<script>(.*?)</script>", re.DOTALL)
_META = re.compile(
    r'(<meta http-equiv="Content-Security-Policy" content=")([^"]*)(")'
)

_HEADER = (
    "default-src 'none'; script-src {src}; style-src 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self' data:; font-src 'self' data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def executable_scripts(html: str) -> list[str]:
    return _EXEC_SCRIPT.findall(html)


def executable_script(html: str) -> str:
    found = executable_scripts(html)
    if not found:
        raise ValueError("painel sem script executavel")
    return found[0]


def script_hash(script: str) -> str:
    digest = hashlib.sha256(script.encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def script_src_of(policy: str) -> str:
    found = re.search(r"script-src ([^;]*)", policy)
    return found.group(1) if found else ""


def _replace_script_src(policy: str, src: str) -> str:
    if "script-src " not in policy:
        return policy
    return re.sub(r"script-src [^;]*", "script-src " + src, policy, count=1)


def _script_src_tokens(html: str) -> str:
    bodies = executable_scripts(html)
    if not bodies:
        raise ValueError("painel sem script executavel")
    return " ".join("'" + script_hash(body) + "'" for body in bodies)


def stamp(html: str) -> str:
    token = _script_src_tokens(html)

    def repl(match: re.Match[str]) -> str:
        return match.group(1) + _replace_script_src(match.group(2), token) + match.group(3)

    stamped, n = _META.subn(repl, html, count=1)
    if n != 1:
        raise ValueError("meta CSP ausente")
    return stamped


def header_for(htmls: list[str]) -> str:
    hashes: list[str] = []
    seen: set[str] = set()
    for html in htmls:
        if "<script>" not in html:
            continue
        try:
            tokens = _script_src_tokens(html)
        except ValueError:
            continue
        for token in tokens.split():
            if token not in seen:
                seen.add(token)
                hashes.append(token)
    src = " ".join(hashes) if hashes else "'none'"
    return _HEADER.format(src=src)


def meta_policy(html: str) -> str:
    found = _META.search(html)
    if found is None:
        raise ValueError("meta CSP ausente")
    return found.group(2)
