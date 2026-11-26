"""Diálogo de configurações."""
from . import ai_client, cli, config, ui


KEY_PAGES = {
    "anthropic": "https://console.anthropic.com/settings/keys",
    "openai": "https://platform.openai.com/api-keys",
}
COMPAT_PAGES = (  # (trecho da URL base, página da chave)
    ("openrouter", "https://openrouter.ai/keys"),
    ("groq", "https://console.groq.com/keys"),
    ("together", "https://api.together.ai/settings/api-keys"),
    ("deepseek", "https://platform.deepseek.com/api_keys"),
    ("mistral", "https://console.mistral.ai/api-keys"),
)


def key_link(provider, base_url=""):
    """Retorna (rótulo do botão, URL) para obter a chave do provedor."""
    if provider in KEY_PAGES:
        return "Obter chave...", KEY_PAGES[provider]
    for needle, page in COMPAT_PAGES:
        if needle in (base_url or "").lower():
            return "Obter chave...", page
    if "1234" in (base_url or ""):
        return "Baixar LM Studio", "https://lmstudio.ai/"
    return "Baixar Ollama", "https://ollama.com/download"


def open_url(ctx, url):
    shell = ui.create(ctx, "com.sun.star.system.SystemShellExecute")
    shell.execute(url, "", 1)  # 1 = URIS_ONLY


def open_settings(ctx):
    cfg = config.load(ctx)
    work = {p: dict(cfg[p]) for p in config.PROVIDERS}
    state = {"provider": cfg["provider"]}

    d = ui.Dialog(ctx, "IA Assistente - Configurações", 300, 262)
    y = 8
    d.label("l_prov", 8, y + 2, 80, 10, "Provedor de IA:")
    d.add("ListBox", "prov", 90, y, 202, 14, Dropdown=True, StringItemList=config.PROVIDER_LABELS,
          SelectedItems=(config.PROVIDERS.index(cfg["provider"]),))
    y += 20
    d.label("l_key", 8, y + 2, 80, 10, "Chave de API:")
    d.add("Edit", "key", 90, y, 130, 14, EchoChar=ord("*"))
    d.add("Button", "getkey", 224, y, 68, 14, Label="Obter chave...",
          HelpText="Abre no navegador a página para criar/vincular a chave de API")
    y += 18
    d.label("l_model", 8, y + 2, 80, 10, "Modelo:")
    d.add("ComboBox", "model", 90, y, 130, 14, Dropdown=True)
    d.add("Button", "list", 224, y, 68, 14, Label="Listar modelos")
    y += 18
    d.label("l_url", 8, y + 2, 80, 10, "URL base da API:")
    d.add("Edit", "url", 90, y, 202, 14)
    y += 18
    d.label("l_hint", 90, y, 202, 20, "", MultiLine=True)
    y += 24
    d.label("l_eff", 8, y + 2, 80, 10, "Raciocínio (Claude):")
    d.add("ListBox", "effort", 90, y, 202, 14, Dropdown=True, StringItemList=config.EFFORT_LABELS,
          SelectedItems=(config.EFFORTS.index(cfg.get("effort", "low")) if cfg.get("effort") in config.EFFORTS else 0,))
    y += 18
    d.label("l_lang", 8, y + 2, 80, 10, "Idioma das respostas:")
    d.add("Edit", "lang", 90, y, 202, 14, Text=cfg.get("language", ""))
    y += 18
    d.label("l_tok", 8, y + 2, 80, 10, "Máx. tokens resposta:")
    d.add("NumericField", "tokens", 90, y, 60, 14, Value=float(cfg.get("max_tokens", 16000)),
          DecimalAccuracy=0, ValueMin=256.0, ValueMax=128000.0, Spin=True, StrictFormat=True)
    d.add("CheckBox", "autorun", 158, y + 2, 134, 10, State=1 if cfg.get("agent_autorun") else 0,
          Label="Agente: executar sem confirmar",
          HelpText="Se marcado, o modo agente executa o código gerado pela IA sem mostrar antes. "
                   "Recomendado deixar desmarcado.")
    y += 18
    d.label("l_ins", 8, y, 280, 10, "Instruções personalizadas (enviadas em todas as solicitações):")
    y += 11
    d.add("Edit", "instr", 8, y, 284, 34, Text=cfg.get("custom_instructions", ""), MultiLine=True, VScroll=True)
    y += 40
    d.add("Button", "test", 8, y, 80, 14, Label="Testar conexão")
    d.add("Button", "ok", 168, y, 60, 14, Label="Salvar", PushButtonType=ui.BTN_OK, DefaultButton=True)
    d.add("Button", "cancel", 232, y, 60, 14, Label="Cancelar", PushButtonType=ui.BTN_CANCEL)

    hints = {
        "claude_cli": "Usa o login da sua assinatura Claude (Pro/Max) via Claude Code: sem chave e sem "
                      "créditos de API; consome o limite de uso do plano. Modelos: opus, sonnet, haiku.",
        "codex_cli": "Usa o login da sua conta ChatGPT (Plus/Pro) via Codex CLI: sem chave e sem créditos "
                     "de API. Deixe o modelo vazio para usar o padrão da sua conta.",
        "anthropic": "Crie sua chave em console.anthropic.com. Também lê ANTHROPIC_API_KEY.",
        "openai": "Crie sua chave em platform.openai.com. Também lê OPENAI_API_KEY.",
        "compat": "Ollama: http://localhost:11434/v1 · LM Studio: http://localhost:1234/v1 · "
                  "OpenRouter: https://openrouter.ai/api/v1 (chave opcional p/ local)",
    }

    def store_fields():
        p = state["provider"]
        if p not in config.CLI_PROVIDERS:
            work[p]["key"] = d.text("key").strip()
        work[p]["model"] = d.text("model").strip()
        work[p]["url"] = d.text("url").strip()

    def load_fields():
        p = state["provider"]
        is_cli = p in config.CLI_PROVIDERS
        d.set_text("key", "" if is_cli else work[p].get("key", ""))
        d.get("key").Enabled = not is_cli
        d.get("l_key").Label = "Login:" if is_cli else "Chave de API:"
        d.get("l_url").Label = "Programa (caminho):" if is_cli else "URL base da API:"
        m = d.get("model")
        m.StringItemList = config.MODEL_SUGGESTIONS[p]
        m.Text = work[p].get("model", "")
        if is_cli:
            exe = cli.find_exe(p, work[p].get("url", ""))
            d.set_text("url", exe)
            d.get("getkey").Label = "Fazer login..." if exe else "Como instalar..."
            d.set_text("key", "(clique em Testar conexão)" if exe else "programa não instalado")
        else:
            d.set_text("url", work[p].get("url", "") or config.DEFAULT_URLS[p])
        d.get("l_hint").Label = hints[p]
        d.get("effort").Enabled = p in ("anthropic", "claude_cli")
        if not is_cli:
            d.get("getkey").Label = key_link(p, work[p].get("url", ""))[0]

    def on_provider():
        store_fields()
        state["provider"] = config.PROVIDERS[d.ctl("prov").getSelectedItemPos()]
        load_fields()

    def collect():
        store_fields()
        new = dict(cfg)
        for p in config.PROVIDERS:
            new[p] = dict(work[p])
        new["provider"] = state["provider"]
        new["effort"] = config.EFFORTS[max(0, d.ctl("effort").getSelectedItemPos())]
        new["language"] = d.text("lang").strip() or config.DEFAULTS["language"]
        new["max_tokens"] = int(d.get("tokens").Value or 16000)
        new["custom_instructions"] = d.text("instr").strip()
        new["agent_autorun"] = d.get("autorun").State == 1
        return new

    def on_list():
        tmp = collect()
        ids = ui.run_with_progress(ctx, "Consultando modelos disponíveis...", lambda: ai_client.list_models(tmp))
        if not ids:
            ui.msgbox(ctx, "Nenhum modelo retornado pela API.")
            return
        m = d.get("model")
        current = m.Text
        m.StringItemList = tuple(ids)
        m.Text = current or ids[0]
        ui.msgbox(ctx, "%d modelos carregados na lista." % len(ids))

    def on_test():
        tmp = collect()
        ans = ui.run_with_progress(
            ctx, "Testando conexão com %s..." % config.provider_name(tmp),
            lambda: ai_client.ask(tmp, "Você é um teste de conexão.", "Responda apenas com: Conexão OK", 1024))
        ui.msgbox(ctx, "Resposta do modelo %s:\n\n%s" % (config.active(tmp)[2], ans))

    def on_getkey():
        store_fields()
        p = state["provider"]
        if p in config.CLI_PROVIDERS:
            exe = cli.find_exe(p, work[p].get("url", ""))
            if not exe:
                open_url(ctx, cli.INSTALL_URL[p])
                ui.msgbox(ctx, "O programa ainda não está instalado. Abra um terminal e rode:\n\n%s\n\n"
                               "Depois feche e abra esta janela e clique em \"Fazer login...\"." % cli.INSTALL_CMD[p])
                return
            shown = cli.open_login_terminal(p, exe)
            ui.msgbox(ctx, "Abri um terminal com:\n%s\n\nSiga as instruções (o navegador abrirá para você entrar "
                           "com sua conta). Ao terminar, clique em \"Testar conexão\"." % shown)
            return
        label, url = key_link(p, work[p].get("url", ""))
        open_url(ctx, url)
        ui.msgbox(ctx, "Abrimos no navegador:\n%s\n\nCrie (ou copie) a chave, cole no campo "
                       "\"Chave de API\" e clique em \"Testar conexão\"." % url)
        d.ctl("key").setFocus()

    load_fields()
    d.on_change("prov", on_provider)
    d.on_click("getkey", on_getkey)
    d.on_click("list", on_list)
    d.on_click("test", on_test)
    try:
        if d.execute() == 1:
            config.save(ctx, collect())
    finally:
        d.dispose()
