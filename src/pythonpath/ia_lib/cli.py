"""Usa as CLIs oficiais logadas com a SUA assinatura (Claude Pro/Max e ChatGPT Plus/Pro).

Sem chave de API e sem créditos: cada pedido roda localmente `claude -p` (Claude Code) ou
`codex exec` (OpenAI Codex), que usam o login feito uma vez no terminal. O consumo entra
no limite de uso do seu plano.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

IS_WIN = sys.platform.startswith("win")
EXE = {"claude_cli": "claude", "codex_cli": "codex"}
LOGIN_CMD = {"claude_cli": ["auth", "login"], "codex_cli": ["login"]}
INSTALL_URL = {
    "claude_cli": "https://docs.claude.com/en/docs/claude-code/setup",
    "codex_cli": "https://github.com/openai/codex#installing-and-running-codex-cli",
}
INSTALL_CMD = {
    "claude_cli": "curl -fsSL https://claude.ai/install.sh | bash",
    "codex_cli": "npm install -g @openai/codex",
}


class CLIError(Exception):
    pass


def _extra_dirs():
    h = os.path.expanduser("~")
    dirs = [os.path.join(h, ".local", "bin"), os.path.join(h, ".claude", "local"),
            os.path.join(h, ".npm-global", "bin"), os.path.join(h, ".bun", "bin"),
            os.path.join(h, "bin"), "/usr/local/bin", "/opt/homebrew/bin", "/usr/bin"]
    dirs += sorted(glob.glob(os.path.join(h, ".nvm", "versions", "node", "*", "bin")), reverse=True)
    if IS_WIN:
        appdata = os.environ.get("APPDATA", "")
        dirs += [os.path.join(appdata, "npm"), os.path.join(h, ".local", "bin")]
    return [d for d in dirs if os.path.isdir(d)]


def child_env():
    """Ambiente do processo filho: PATH completo (o LibreOffice aberto pelo menu costuma ter PATH curto)
    e SEM chaves de API, para garantir que o login da assinatura seja usado."""
    env = dict(os.environ)
    parts = env.get("PATH", "").split(os.pathsep)
    env["PATH"] = os.pathsep.join(_extra_dirs() + [p for p in parts if p])
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CLAUDECODE"):
        env.pop(k, None)
    return env


def find_exe(provider, configured=""):
    if configured and os.path.isfile(configured):
        return configured
    name = EXE[provider]
    return shutil.which(name, path=child_env()["PATH"]) or ""


def _run(cmd, stdin_text, timeout):
    kw = {}
    if IS_WIN:
        kw["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    with tempfile.TemporaryDirectory(prefix="ia_assistente_") as cwd:
        try:
            p = subprocess.run(cmd, input=stdin_text.encode("utf-8"), capture_output=True, cwd=cwd,
                               env=child_env(), timeout=timeout, **kw)
        except FileNotFoundError:
            raise CLIError("Programa não encontrado: %s" % cmd[0])
        except subprocess.TimeoutExpired:
            raise CLIError("Tempo esgotado (%ds) aguardando a resposta." % timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace"), cwd


def flatten(messages):
    """As CLIs recebem um único texto: converte o histórico do chat num prompt."""
    if len(messages) == 1:
        return messages[0]["content"]
    hist = []
    for m in messages[:-1]:
        who = "Usuário" if m["role"] == "user" else "Assistente"
        hist.append("[%s]\n%s" % (who, m["content"]))
    return ("Histórico da conversa até agora:\n\n%s\n\n[Nova mensagem do usuário]\n%s"
            % ("\n\n".join(hist), messages[-1]["content"]))


def _login_hint(provider):
    cmd = "%s %s" % (EXE[provider], " ".join(LOGIN_CMD[provider]))
    return ("Você não está logado. Em IA > Configurações clique em \"Fazer login...\" "
            "ou rode no terminal:  %s" % cmd)


def run_claude(exe, system, messages, model, effort, timeout):
    if not exe:
        raise CLIError("Claude Code não encontrado. Instale com:\n%s\n\ne depois faça login (IA > Configurações)."
                       % INSTALL_CMD["claude_cli"])
    cmd = [exe, "-p", "--output-format", "json", "--system-prompt", system,
           "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    rc, out, err, _ = _run(cmd, flatten(messages), timeout)
    data = None
    for line in reversed(out.strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    text = (data or {}).get("result") if isinstance(data, dict) else None
    if rc != 0 or data is None or data.get("is_error"):
        detail = (text or err or out).strip()[:800]
        low = detail.lower()
        if "login" in low or "auth" in low or "credential" in low or "401" in low:
            raise CLIError(_login_hint("claude_cli") + "\n\n" + detail)
        if "unrecognized_model" in low or ("model" in low and "not" in low):
            raise CLIError("Modelo não reconhecido pelo Claude Code: %s\nUse opus, sonnet ou haiku.\n\n%s" % (model, detail))
        if "limit" in low:
            raise CLIError("Limite de uso da sua assinatura atingido. Aguarde a renovação do limite.\n\n" + detail)
        raise CLIError("Claude Code retornou erro:\n" + (detail or "código %s" % rc))
    return (text or "").strip()


def run_codex(exe, system, messages, model, timeout):
    if not exe:
        raise CLIError("Codex CLI não encontrado. Instale com:\n%s\n\ne depois faça login com sua conta do ChatGPT "
                       "(IA > Configurações > Fazer login...)." % INSTALL_CMD["codex_cli"])
    prompt = ("<instrucoes_do_sistema>\n%s\nVocê está sendo usado como gerador de texto para o LibreOffice: NÃO execute "
              "comandos, NÃO leia nem altere arquivos; responda apenas com o texto pedido.\n</instrucoes_do_sistema>\n\n%s"
              % (system, flatten(messages)))
    fd, outfile = tempfile.mkstemp(prefix="ia_codex_", suffix=".txt")
    os.close(fd)
    try:
        cmd = [exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "--color", "never",
               "--output-last-message", outfile]
        if model:
            cmd += ["--model", model]
        cmd.append("-")
        rc, out, err, _ = _run(cmd, prompt, timeout)
        try:
            with open(outfile, "r", encoding="utf-8") as f:
                text = f.read().strip()
        except OSError:
            text = ""
    finally:
        try:
            os.remove(outfile)
        except OSError:
            pass
    if rc != 0 or not text:
        detail = (err or out).strip()[-800:]
        low = detail.lower()
        if "login" in low or "auth" in low or "401" in low or "unauthorized" in low:
            raise CLIError(_login_hint("codex_cli") + "\n\n" + detail)
        if "limit" in low:
            raise CLIError("Limite de uso da sua assinatura do ChatGPT atingido.\n\n" + detail)
        raise CLIError("Codex retornou erro (código %s):\n%s" % (rc, detail or "sem resposta"))
    return text


def status(provider, exe):
    """Texto curto de status do login."""
    if not exe:
        return "não instalado"
    try:
        if provider == "claude_cli":
            p = subprocess.run([exe, "auth", "status"], capture_output=True, env=child_env(), timeout=20)
            d = json.loads(p.stdout.decode("utf-8", "replace") or "{}")
            if d.get("loggedIn"):
                return "logado (%s)" % d.get("authMethod", "")
            return "NÃO logado"
        p = subprocess.run([exe, "login", "status"], capture_output=True, env=child_env(), timeout=20)
        msg = (p.stdout + p.stderr).decode("utf-8", "replace").strip()
        return (msg.splitlines() or ["?"])[0][:60] if p.returncode == 0 else "NÃO logado"
    except Exception as e:
        return "status indisponível (%s)" % e.__class__.__name__


TERMINALS = (
    ("ptyxis", ["--"]), ("kgx", ["--"]), ("gnome-terminal", ["--"]), ("konsole", ["-e"]),
    ("xfce4-terminal", ["-x"]), ("tilix", ["-e"]), ("alacritty", ["-e"]), ("kitty", []),
    ("wezterm", ["start", "--"]), ("foot", []), ("x-terminal-emulator", ["-e"]), ("xterm", ["-e"]),
)


def open_login_terminal(provider, exe):
    """Abre um terminal executando o login da CLI. Retorna o comando mostrado ao usuário."""
    args = [exe or EXE[provider]] + LOGIN_CMD[provider]
    shown = " ".join(args)
    env = child_env()
    if IS_WIN:
        subprocess.Popen(["cmd", "/c", "start", "cmd", "/k"] + args, env=env)
        return shown
    if sys.platform == "darwin":
        script = 'tell application "Terminal" to do script "%s"' % shown.replace('"', '\\"')
        subprocess.Popen(["osascript", "-e", script], env=env)
        return shown
    shell = ["bash", "-lc", "%s; echo; read -p 'Pressione Enter para fechar...'" % shown]
    for term, pre in TERMINALS:
        t = shutil.which(term, path=env["PATH"])
        if t:
            subprocess.Popen([t] + pre + shell, env=env, start_new_session=True)
            return shown
    raise CLIError("Não encontrei um terminal. Abra um terminal e rode:\n\n%s" % shown)
