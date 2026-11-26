"""Janela de chat não-modal (fica aberta enquanto você trabalha) com Modo Agente."""
import hashlib

from . import actions, agent, ai_client, config, docs, ui

_STATE = {"dialog": None, "messages": [], "transcript": "", "ctx_hash": None, "agent": True}


def _append(d, who, text):
    sep = "\n\n" if _STATE["transcript"] else ""
    _STATE["transcript"] += "%s%s:\n%s" % (sep, who, text)
    d.set_text("history", _STATE["transcript"])
    ui.scroll_to_end(d, "history")


def open_chat(ctx, agent_mode=None):
    if agent_mode is not None:
        _STATE["agent"] = agent_mode
    if _STATE["dialog"] is not None:
        try:
            d = _STATE["dialog"]
            d.get("agent").State = 1 if _STATE["agent"] else 0
            d.dlg.setVisible(True)
            d.ctl("input").setFocus()
            return
        except Exception:
            _STATE["dialog"] = None

    cfg = config.load(ctx)
    d = ui.Dialog(ctx, "IA Assistente - Chat (%s)" % config.provider_name(cfg), 320, 300)
    d.add("Edit", "history", 6, 6, 308, 214, MultiLine=True, ReadOnly=True, VScroll=True,
          Text=_STATE["transcript"])
    d.add("CheckBox", "agent", 6, 224, 170, 10, State=1 if _STATE["agent"] else 0,
          Label="Modo agente (a IA edita o documento)",
          HelpText="A IA escreve e executa código Python-UNO no documento: editar, inserir, apagar, "
                   "formatar, criar e rodar macros. Tudo pode ser desfeito com Ctrl+Z.")
    d.add("CheckBox", "usectx", 180, 224, 134, 10, State=1, Label="Enviar seleção/documento")
    d.add("Edit", "input", 6, 238, 246, 16)
    d.add("Button", "send", 256, 238, 58, 16, Label="Enviar")
    d.add("Button", "insert", 6, 260, 82, 14, Label="Inserir no documento")
    d.add("Button", "replace", 92, 260, 82, 14, Label="Substituir seleção")
    d.add("Button", "new", 178, 260, 66, 14, Label="Nova conversa")
    d.add("Button", "close", 248, 260, 66, 14, Label="Fechar")
    d.label("status", 6, 280, 308, 12, "Enter envia. Modo agente: peça \"apague a 2ª tabela\", \"crie uma macro que...\"")

    def last_answer():
        for m in reversed(_STATE["messages"]):
            if m["role"] == "assistant":
                return agent.strip_code(m["content"]) or m["content"]
        ui.msgbox(ctx, "Ainda não há resposta da IA para inserir.")
        raise ui.Cancelled()

    def ask_ai(cfg, system, msgs):
        return ui.run_with_progress(ctx, "%s está pensando..." % config.provider_name(cfg),
                                    lambda: ai_client.chat(cfg, system, msgs))

    # ------------------------------------------------ chat normal
    def send_chat(question, cfg, doc, kind):
        content = question
        if d.get("usectx").State == 1 and kind:
            label, text = docs.document_context(doc, kind)
            if text.strip():
                h = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if h != _STATE["ctx_hash"]:
                    actions.check_size(ctx, text)
                    content = "Contexto (%s):\n<contexto>\n%s\n</contexto>\n\n%s" % (label, text, question)
                    _STATE["ctx_hash"] = h
        msgs = _STATE["messages"] + [{"role": "user", "content": content}]
        system = actions.system_prompt(cfg, kind) + (
            " Você está numa janela de chat ao lado do documento. Quando o usuário pedir conteúdo "
            "para o documento, entregue o conteúdo pronto (ele poderá inserir com um clique).")
        try:
            answer = ask_ai(cfg, system, msgs)
        except Exception:
            if content != question:
                _STATE["ctx_hash"] = None
            raise
        _STATE["messages"] = msgs + [{"role": "assistant", "content": answer}]
        _append(d, config.provider_name(cfg), answer)

    # ------------------------------------------------ modo agente
    def confirm_code(code, cfg):
        if cfg.get("agent_autorun"):
            return code
        act, edited = ui.result_dialog(
            ctx, "Agente: confirmar execução do código (você pode editar)", code,
            [("run", "Executar"), ("auto", "Executar e não perguntar mais")])
        if act is None:
            return None
        if act == "auto":
            cfg["agent_autorun"] = True
            config.save(ctx, cfg)
        return edited

    def send_agent(question, cfg, doc, kind):
        if kind is None:
            ui.msgbox(ctx, "Abra (e clique em) um documento para usar o modo agente.")
            return
        name = config.provider_name(cfg)
        system = agent.SYSTEM % {"app": docs.APP_NAMES.get(kind, ""), "kind": kind}
        system += "\nResponda em %s." % (cfg.get("language") or "português do Brasil")
        if cfg.get("custom_instructions"):
            system += "\nInstruções do usuário: " + cfg["custom_instructions"]
        snap = agent.snapshot(doc, kind)
        turn = [{"role": "user", "content": "Retrato atual do documento:\n<documento>\n%s\n</documento>\n\nPedido: %s"
                 % (snap, question)}]
        rt = agent.Runtime(ctx, doc, kind)
        summary = []
        for step in range(agent.MAX_STEPS):
            answer = ask_ai(cfg, system, _STATE["messages"] + turn)
            turn.append({"role": "assistant", "content": answer})
            summary.append(answer)
            code = agent.extract_code(answer)
            explanation = agent.strip_code(answer)
            if explanation:
                _append(d, name, explanation)
            if not code:
                break
            _append(d, "Código", code)
            code = confirm_code(code, cfg)
            if code is None:
                _append(d, "Sistema", "Execução cancelada por você.")
                turn.append({"role": "user", "content": "O usuário cancelou a execução desse código."})
                break
            ok, output = rt.execute(code)
            out = output.strip()
            if ok:
                _append(d, "Resultado", out if out else "✓ executado (Ctrl+Z desfaz)")
                if not out:
                    break
                feedback = "Saída da execução:\n%s\n\nContinue a tarefa ou, se concluiu, responda sem código." % out[-6000:]
            else:
                _append(d, "Erro", out[-1500:])
                feedback = "A execução falhou:\n%s\n\nCorrija o código e tente de novo." % out[-6000:]
            turn.append({"role": "user", "content": feedback})
        else:
            _append(d, "Sistema", "Limite de %d passos atingido; peça para continuar se necessário." % agent.MAX_STEPS)
        # histórico enxuto: pedido + o que a IA respondeu (sem o retrato do documento)
        _STATE["messages"] += [{"role": "user", "content": question},
                               {"role": "assistant", "content": "\n\n".join(summary)}]

    def send():
        question = d.text("input").strip()
        if not question:
            return
        cfg = config.load(ctx)
        doc = docs.current_doc(ctx)
        kind = docs.doc_kind(doc)
        d.set_text("input", "")
        _append(d, "Você", question)
        try:
            if d.get("agent").State == 1:
                send_agent(question, cfg, doc, kind)
            else:
                send_chat(question, cfg, doc, kind)
        except ui.Cancelled:
            _append(d, "Sistema", "Cancelado.")
        except Exception:
            _STATE["transcript"] += "\n[falhou]"
            d.set_text("history", _STATE["transcript"])
            raise
        d.ctl("input").setFocus()

    def insert():
        text = last_answer()
        doc = docs.current_doc(ctx)
        kind = docs.doc_kind(doc)
        with docs.UndoGroup(doc, "IA: inserir resposta"):
            if not docs.insert_text(doc, kind, text):
                ui.msgbox(ctx, "Este tipo de documento não aceita inserção direta. Copie o texto do histórico.")

    def replace():
        text = last_answer()
        doc = docs.current_doc(ctx)
        kind = docs.doc_kind(doc)
        targets = docs.selection_targets(doc, kind)
        if not targets:
            ui.msgbox(ctx, "Selecione o texto (ou a célula/caixa de texto) que deve ser substituído.")
            return
        with docs.UndoGroup(doc, "IA: substituir seleção"):
            targets[0].replace(text)

    def new():
        _STATE.update(messages=[], transcript="", ctx_hash=None)
        d.set_text("history", "")

    def on_agent_toggle():
        _STATE["agent"] = d.get("agent").State == 1

    def close():
        _STATE["dialog"] = None
        d.dlg.setVisible(False)
        d.dispose()

    d.on_click("send", send)
    d.on_enter("input", send)
    d.on_click("insert", insert)
    d.on_click("replace", replace)
    d.on_click("new", new)
    d.on_click("close", close)
    d.on_change("agent", on_agent_toggle)
    d.on_close(close)
    _STATE["dialog"] = d
    d.show()
    ui.scroll_to_end(d, "history")
    d.ctl("input").setFocus()
