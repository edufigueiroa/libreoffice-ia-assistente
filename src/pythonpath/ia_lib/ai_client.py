"""Cliente HTTP mínimo (somente biblioteca padrão) para Claude e APIs compatíveis com OpenAI.

O Python embutido no LibreOffice não permite instalar pacotes de forma confiável em
todas as plataformas, por isso as chamadas são feitas com urllib.
"""
import json
import re
import ssl
import time
import urllib.error
import urllib.request

from . import config

ANTHROPIC_VERSION = "2023-06-01"

# Modelos Claude que aceitam output_config.effort
_EFFORT_PREFIXES = (
    "claude-opus-5", "claude-sonnet-5", "claude-haiku-5", "claude-fable", "claude-mythos",
    "claude-opus-4-5", "claude-opus-4-6", "claude-opus-4-7", "claude-opus-4-8", "claude-sonnet-4-6",
)
# Modelos com fallback automático no servidor quando o classificador de segurança recusa
_FALLBACK_MODELS = (
    "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5",
)


class AIError(Exception):
    pass


def _ssl_context():
    ctx = ssl.create_default_context()
    try:
        import certifi  # noqa: F401  (presente em algumas instalações Windows/macOS)
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


def _request(url, headers, body=None, timeout=300, method="POST"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    hdrs = {"content-type": "application/json", "user-agent": "libreoffice-ia-assistente/1.0"}
    hdrs.update(headers)
    last_err = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            msg = raw
            try:
                j = json.loads(raw)
                err = j.get("error", j)
                msg = err.get("message") if isinstance(err, dict) else str(err)
            except ValueError:
                pass
            if e.code in (408, 429, 500, 502, 503, 504, 529) and attempt < 2:
                wait = e.headers.get("retry-after")
                try:
                    wait = min(float(wait), 20.0)
                except (TypeError, ValueError):
                    wait = 2.0 * (attempt + 1)
                time.sleep(wait)
                last_err = AIError("Erro %s da API: %s" % (e.code, msg))
                continue
            if e.code == 401:
                raise AIError("Chave de API inválida ou ausente (401). Verifique em IA > Configurações.\n\n%s" % msg)
            raise AIError("Erro %s da API: %s" % (e.code, msg))
        except urllib.error.URLError as e:
            last_err = AIError("Falha de conexão com %s:\n%s" % (url, e.reason))
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
        except (TimeoutError, OSError) as e:
            last_err = AIError("Tempo esgotado ou erro de rede: %s" % e)
            if attempt < 2:
                continue
    raise last_err or AIError("Falha desconhecida na requisição.")


def _anthropic_headers(key):
    if not key:
        raise AIError("Configure a chave de API da Anthropic em IA > Configurações "
                      "(ou defina a variável de ambiente ANTHROPIC_API_KEY).")
    return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}


def _openai_headers(provider, key):
    if not key and provider == "openai":
        raise AIError("Configure a chave de API da OpenAI em IA > Configurações "
                      "(ou defina a variável de ambiente OPENAI_API_KEY).")
    return {"authorization": "Bearer %s" % key} if key else {}


def chat(cfg, system, messages, max_tokens=None):
    """Envia uma conversa e devolve o texto da resposta.

    messages: lista de {"role": "user"|"assistant", "content": str}
    """
    provider, key, model, url = config.active(cfg)
    max_tokens = int(max_tokens or cfg.get("max_tokens") or 16000)
    timeout = int(cfg.get("timeout") or 300)

    if provider in config.CLI_PROVIDERS:
        from . import cli
        exe = cli.find_exe(provider, url)
        try:
            if provider == "claude_cli":
                return cli.run_claude(exe, system, messages, model, cfg.get("effort") or "low", timeout)
            return cli.run_codex(exe, system, messages, model, timeout)
        except cli.CLIError as e:
            raise AIError(str(e))

    if provider == "anthropic":
        headers = _anthropic_headers(key)
        body = {"model": model, "max_tokens": max_tokens, "system": system, "messages": messages}
        if model.startswith(_EFFORT_PREFIXES):
            body["output_config"] = {"effort": cfg.get("effort") or "low"}
        if model in _FALLBACK_MODELS:
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
            body["fallbacks"] = "default"
        data = _request(url.rstrip("/") + "/v1/messages", headers, body, timeout)
        if data.get("stop_reason") == "refusal":
            raise AIError("O modelo recusou esta solicitação (filtro de segurança). Reformule o pedido.")
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        if data.get("stop_reason") == "max_tokens":
            text += "\n\n[Resposta interrompida: limite de tokens atingido]"
        return text.strip()

    # OpenAI e compatíveis
    headers = _openai_headers(provider, key)
    msgs = [{"role": "system", "content": system}] + list(messages)
    body = {"model": model, "messages": msgs}
    if provider == "openai":
        body["max_completion_tokens"] = max_tokens
    data = _request(url.rstrip("/") + "/chat/completions", headers, body, timeout)
    try:
        choice = data["choices"][0]
        text = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError):
        raise AIError("Resposta inesperada da API: %s" % json.dumps(data)[:500])
    if choice.get("finish_reason") == "length":
        text += "\n\n[Resposta interrompida: limite de tokens atingido]"
    return text.strip()


def ask(cfg, system, prompt, max_tokens=None):
    return chat(cfg, system, [{"role": "user", "content": prompt}], max_tokens)


def list_models(cfg):
    provider, key, model, url = config.active(cfg)
    if provider in config.CLI_PROVIDERS:
        return [m for m in config.MODEL_SUGGESTIONS[provider] if m]
    if provider == "anthropic":
        data = _request(url.rstrip("/") + "/v1/models?limit=100", _anthropic_headers(key),
                        None, 30, method="GET")
    else:
        data = _request(url.rstrip("/") + "/models", _openai_headers(provider, key), None, 30, method="GET")
    ids = [m.get("id") for m in data.get("data", []) if m.get("id")]
    return sorted(ids)


def extract_json(text):
    """Extrai o primeiro objeto/array JSON de uma resposta (tolerante a ```json ...```)."""
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    starts = [i for i in (t.find("{"), t.find("[")) if i >= 0]
    if not starts:
        raise AIError("A IA não devolveu JSON válido:\n\n%s" % text[:800])
    start = min(starts)
    closer = "}" if t[start] == "{" else "]"
    end = t.rfind(closer)
    try:
        return json.loads(t[start:end + 1])
    except ValueError:
        raise AIError("A IA não devolveu JSON válido:\n\n%s" % text[:800])
