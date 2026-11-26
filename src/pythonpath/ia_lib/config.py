"""Configuração persistente do IA Assistente (JSON no perfil do usuário)."""
import json
import os

import uno

PROVIDERS = ("claude_cli", "codex_cli", "anthropic", "openai", "compat")
CLI_PROVIDERS = ("claude_cli", "codex_cli")
PROVIDER_LABELS = (
    "Claude - minha assinatura Pro/Max (login, sem chave de API)",
    "ChatGPT - minha assinatura Plus/Pro (login via Codex, sem chave)",
    "Anthropic Claude - API (chave paga por uso)",
    "OpenAI ChatGPT - API (chave paga por uso)",
    "Compatível com OpenAI (Ollama, LM Studio, OpenRouter, Groq...)",
)
PROVIDER_SHORT = {"claude_cli": "Claude", "codex_cli": "ChatGPT", "anthropic": "Claude", "openai": "ChatGPT", "compat": "IA"}

MODEL_SUGGESTIONS = {
    "claude_cli": ("opus", "sonnet", "haiku"),
    "codex_cli": ("", "gpt-5", "gpt-5-codex", "gpt-5-mini"),
    "anthropic": ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"),
    "openai": ("gpt-5", "gpt-5-mini", "gpt-4.1", "gpt-4o-mini"),
    "compat": ("llama3.1", "qwen2.5", "mistral", "gemma2"),
}

DEFAULT_URLS = {
    "claude_cli": "",
    "codex_cli": "",
    "anthropic": "https://api.anthropic.com",
    "openai": "https://api.openai.com/v1",
    "compat": "http://localhost:11434/v1",
}

ENV_KEYS = {"claude_cli": "", "codex_cli": "", "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "compat": ""}

EFFORTS = ("low", "medium", "high")
EFFORT_LABELS = ("Baixo (mais rápido e barato)", "Médio", "Alto (mais cuidadoso)")

DEFAULTS = {
    "provider": "claude_cli",
    "claude_cli": {"key": "", "model": "opus", "url": ""},
    "codex_cli": {"key": "", "model": "", "url": ""},
    "anthropic": {"key": "", "model": "claude-opus-5-5", "url": DEFAULT_URLS["anthropic"]},
    "openai": {"key": "", "model": "gpt-5", "url": DEFAULT_URLS["openai"]},
    "compat": {"key": "", "model": "llama3.1", "url": DEFAULT_URLS["compat"]},
    "effort": "low",
    "max_tokens": 16000,
    "timeout": 300,
    "language": "português do Brasil",
    "custom_instructions": "",
    "agent_autorun": False,
}


def _config_dir(ctx):
    smgr = ctx.ServiceManager
    ps = smgr.createInstanceWithContext("com.sun.star.util.PathSettings", ctx)
    return uno.fileUrlToSystemPath(ps.UserConfig)


def config_path(ctx):
    return os.path.join(_config_dir(ctx), "ia_assistente.json")


def log_path(ctx):
    return os.path.join(_config_dir(ctx), "ia_assistente.log")


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load(ctx):
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        with open(config_path(ctx), "r", encoding="utf-8") as f:
            cfg = _merge(cfg, json.load(f))
    except (OSError, ValueError):
        pass
    if cfg.get("provider") not in PROVIDERS:
        cfg["provider"] = "claude_cli"
    return cfg


def save(ctx, cfg):
    path = config_path(ctx)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def active(cfg):
    """Retorna (provider, key, model, url) do provedor ativo, com fallback para variáveis de ambiente."""
    p = cfg["provider"]
    pc = cfg.get(p, {})
    key = (pc.get("key") or "").strip()
    if not key and ENV_KEYS.get(p):
        key = os.environ.get(ENV_KEYS[p], "").strip()
    model = (pc.get("model") if p == "codex_cli" else (pc.get("model") or DEFAULTS[p]["model"])).strip()
    url = (pc.get("url") or DEFAULT_URLS[p]).strip()
    return p, key, model, url


def provider_name(cfg):
    return PROVIDER_SHORT.get(cfg.get("provider"), "IA")
