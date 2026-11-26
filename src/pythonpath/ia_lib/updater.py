"""Atualização da extensão.

Duas fontes, nesta ordem:
1. Clone git local (quando a extensão foi gerada a partir de um clone): git pull + build.py + reinstalação.
2. GitHub Releases: baixa o .oxt da versão mais recente e reinstala.

A reinstalação usa o `unopkg` do próprio LibreOffice; a nova versão vale após reiniciar.
(O Gerenciador de extensões também acha atualizações sozinho, via update.xml publicado no repositório.)
"""
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import uno

try:
    from . import build_info
except ImportError:  # executando direto do código-fonte, sem build
    build_info = None

REPO = getattr(build_info, "REPO", "edufigueiroa/libreoffice-ia-assistente")
ASSET = "IA-Assistente.oxt"


class UpdateError(Exception):
    pass


def current_version():
    return getattr(build_info, "VERSION", "0.0.0")


def vtuple(s):
    nums = [int(x) for x in re.findall(r"\d+", s or "")[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def repo_dir():
    d = getattr(build_info, "REPO_DIR", "")
    return d if d and os.path.isdir(os.path.join(d, ".git")) else ""


def _clean_env():
    from . import cli
    env = cli.child_env()
    for k in list(env):
        if k in ("PYTHONPATH", "PYTHONHOME", "URE_BOOTSTRAP", "UNO_PATH") or k.startswith("SAL_"):
            env.pop(k, None)
    return env


def _run(cmd, timeout=300, cwd=None):
    kw = {"creationflags": 0x08000000} if sys.platform.startswith("win") else {}
    p = subprocess.run(cmd, capture_output=True, timeout=timeout, cwd=cwd, env=_clean_env(), **kw)
    out = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
    if p.returncode != 0:
        raise UpdateError("Falha em: %s\n\n%s" % (" ".join(cmd), out[-1500:]))
    return out


# ---------------------------------------------------------------- GitHub Releases
def latest_release(timeout=20):
    req = urllib.request.Request("https://api.github.com/repos/%s/releases/latest" % REPO,
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "libreoffice-ia-assistente"})
    from .ai_client import _ssl_context
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
        data = json.loads(r.read().decode("utf-8"))
    asset = next((a["browser_download_url"] for a in data.get("assets", [])
                  if a.get("name", "").endswith(".oxt")), "")
    return {"version": data.get("tag_name", "").lstrip("v"), "url": asset,
            "page": data.get("html_url", ""), "notes": (data.get("body") or "").strip()}


def is_newer(info):
    return vtuple(info["version"]) > vtuple(current_version())


def _download(url):
    from .ai_client import _ssl_context
    fd, path = tempfile.mkstemp(prefix="ia_assistente_", suffix=".oxt")
    os.close(fd)
    req = urllib.request.Request(url, headers={"User-Agent": "libreoffice-ia-assistente"})
    with urllib.request.urlopen(req, timeout=120, context=_ssl_context()) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)
    return path


# ---------------------------------------------------------------- instalação
def unopkg(ctx):
    ps = ctx.ServiceManager.createInstanceWithContext("com.sun.star.util.PathSubstitution", ctx)
    prog = uno.fileUrlToSystemPath(ps.substituteVariables("$(prog)", True))
    for name in ("unopkg.com", "unopkg.exe", "unopkg"):
        p = os.path.join(prog, name)
        if os.path.isfile(p):
            return p
    found = shutil.which("unopkg")
    if not found:
        raise UpdateError("Não encontrei o programa unopkg do LibreOffice em %s" % prog)
    return found


def install(ctx, oxt_path):
    return _run([unopkg(ctx), "add", "-f", oxt_path], timeout=300)


# ---------------------------------------------------------------- fluxos
def update_from_git(ctx):
    d = repo_dir()
    git = shutil.which("git", path=_clean_env()["PATH"])
    if not git:
        raise UpdateError("git não encontrado no PATH.")
    before = _run([git, "-C", d, "rev-parse", "HEAD"])
    pull = _run([git, "-C", d, "pull", "--ff-only"])
    after = _run([git, "-C", d, "rev-parse", "HEAD"])
    if before == after and current_version() == _read_version(d):
        return False, "Já está atualizado (commit %s).\n\n%s" % (after[:8], pull)
    runpy.run_path(os.path.join(d, "build.py"), run_name="__main__")
    install(ctx, os.path.join(d, "dist", ASSET))
    log = _run([git, "-C", d, "log", "--oneline", "%s..%s" % (before, after)]) if before != after else ""
    return True, "Atualizado de %s para %s.\n\n%s" % (before[:8], after[:8], log[:1500])


def _read_version(d):
    try:
        with open(os.path.join(d, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def update_from_release(ctx, info):
    if not info.get("url"):
        raise UpdateError("A versão %s não tem o arquivo .oxt anexado." % info["version"])
    path = _download(info["url"])
    try:
        install(ctx, path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return True, "Versão %s instalada." % info["version"]


def run_update_command(ctx):
    """Comando do menu IA > Atualizar extensão."""
    from . import ui
    cur = current_version()
    d = repo_dir()
    if d:
        if not ui.confirm(ctx, "Versão instalada: %s\nClone git: %s\n\nAtualizar agora?\n"
                               "(git pull + gerar o .oxt + reinstalar)" % (cur, d)):
            return
        changed, msg = ui.run_with_progress(ctx, "Atualizando pelo git...", lambda: update_from_git(ctx))
    else:
        info = ui.run_with_progress(ctx, "Consultando a versão mais recente no GitHub...", latest_release)
        if not is_newer(info):
            ui.msgbox(ctx, "Você já tem a versão mais recente (%s)." % cur)
            return
        notes = info["notes"][:1200]
        if not ui.confirm(ctx, "Nova versão disponível: %s (instalada: %s)\n\n%s\n\nBaixar e instalar agora?"
                               % (info["version"], cur, notes)):
            return
        changed, msg = ui.run_with_progress(ctx, "Baixando e instalando %s..." % info["version"],
                                            lambda: update_from_release(ctx, info))
    if changed:
        msg += "\n\nFeche e abra o LibreOffice para usar a nova versão."
    ui.msgbox(ctx, msg)


def background_check(ctx, cfg, notify):
    """Verificação diária silenciosa. notify(texto) é chamado se houver versão nova."""
    from . import config
    now = time.time()
    if now - float(cfg.get("update_checked", 0)) < 86400:
        if cfg.get("update_available") and vtuple(cfg["update_available"]) > vtuple(current_version()):
            notify("⬆ Versão %s disponível: IA > Atualizar extensão" % cfg["update_available"])
        return
    try:
        info = latest_release(timeout=10)
    except Exception:
        return
    cfg["update_checked"] = now
    cfg["update_available"] = info["version"] if is_newer(info) else ""
    try:
        config.save(ctx, cfg)
    except Exception:
        pass
    if cfg["update_available"]:
        notify("⬆ Versão %s disponível: IA > Atualizar extensão" % info["version"])
