"""Painel "IA Assistente" na barra lateral do LibreOffice (expande/recolhe pela aba lateral).

- Chat normal ou Modo Agente.
- No agente, o código proposto aparece no painel com botões Aprovar / Editar / Recusar; após aprovar,
  ele roda no documento AO VIVO (a tela é redesenhada durante a execução).
- As chamadas à IA rodam em outra thread; tudo que mexe na interface/documento volta ao thread
  principal via com.sun.star.awt.AsyncCallback, então o LibreOffice nunca congela.
"""
import hashlib
import threading
import traceback

import uno
import unohelper
from com.sun.star.awt import XActionListener, XCallback, XKeyListener, XWindowListener
from com.sun.star.ui import XSidebarPanel, XToolPanel, XUIElement, XUIElementFactory

from . import actions, agent, ai_client, config, docs, ui

DECK_ID = "IAAssistenteDeck"
PANEL_URL = "private:resource/toolpanel/IAAssistentePanelFactory/ChatPanel"
DEFAULTS = {"agent": True}
_STATES = []  # [(frame, state)] conversa por janela de documento (sobrevive à recriação do painel)
PANELS = []


def log(ctx, text):
    actions.log(ctx, text)


# ---------------------------------------------------------------- utilidades de thread
class _Async(unohelper.Base, XCallback):
    def __init__(self, ctx, fn):
        self.ctx, self.fn = ctx, fn

    def notify(self, data):
        try:
            self.fn()
        except Exception:
            log(self.ctx, traceback.format_exc())


def call_main(ctx, fn):
    cb = ctx.ServiceManager.createInstanceWithContext("com.sun.star.awt.AsyncCallback", ctx)
    cb.addCallback(_Async(ctx, fn), None)


def in_thread(ctx, work, done, fail):
    """Roda work() em outra thread; done(resultado)/fail(exc) voltam no thread principal."""
    def run():
        try:
            res = work()
        except Exception as e:
            log(ctx, traceback.format_exc())
            call_main(ctx, lambda: fail(e))
            return
        call_main(ctx, lambda: done(res))
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- listeners
class _Click(unohelper.Base, XActionListener):
    def __init__(self, panel, fn):
        self.panel, self.fn = panel, fn

    def actionPerformed(self, ev):
        self.panel.safe(self.fn)

    def disposing(self, ev):
        pass


class _Enter(unohelper.Base, XKeyListener):
    def __init__(self, panel, fn):
        self.panel, self.fn = panel, fn

    def keyPressed(self, ev):
        if ev.KeyCode == ui.KEY_RETURN and not ev.Modifiers:
            self.panel.safe(self.fn)

    def keyReleased(self, ev):
        pass

    def disposing(self, ev):
        pass


class _Resize(unohelper.Base, XWindowListener):
    def __init__(self, panel):
        self.panel = panel

    def windowResized(self, ev):
        self.panel.layout(ev.Width, ev.Height)

    def windowMoved(self, ev): pass
    def windowShown(self, ev): pass
    def windowHidden(self, ev): pass
    def disposing(self, ev): pass


# ---------------------------------------------------------------- painel
def _state_for(frame):
    for f, st in _STATES:
        try:
            if f == frame:
                return st
        except Exception:
            pass
    st = {"messages": [], "transcript": "", "ctx_hash": None, "agent": DEFAULTS["agent"]}
    _STATES.append((frame, st))
    return st


class ChatPanel(unohelper.Base, XToolPanel, XSidebarPanel):
    def __init__(self, ctx, frame, parent):
        self.ctx, self.frame = ctx, frame
        self.st = _state_for(frame)
        self.busy = False
        self.pending = None
        self.token = 0
        self.refs = []
        smgr = ctx.ServiceManager
        tk = smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", ctx)
        self.cont = smgr.createInstanceWithContext("com.sun.star.awt.UnoControlContainer", ctx)
        self.cont.setModel(smgr.createInstanceWithContext("com.sun.star.awt.UnoControlContainerModel", ctx))
        self.cont.createPeer(tk, parent)
        self.Window = self.cont  # atributo XToolPanel.Window (é atributo na IDL, não método)
        self.c = {}

        add = self._add
        add("CheckBox", "agent", Label="Modo agente (a IA edita o documento)", State=1 if self.st["agent"] else 0,
            HelpText="A IA escreve código que altera o documento. Você aprova antes e vê as mudanças ao vivo.")
        add("CheckBox", "usectx", Label="Enviar seleção/documento junto", State=1)
        add("Edit", "history", MultiLine=True, ReadOnly=True, VScroll=True, Text=self.st["transcript"])
        add("Button", "approve", Label="✔ Aprovar e executar", Enabled=False)
        add("Button", "edit", Label="Editar código", Enabled=False)
        add("Button", "reject", Label="✖ Recusar", Enabled=False)
        add("Edit", "input", HelpText="Escreva o pedido e tecle Enter")
        add("Button", "send", Label="Enviar")
        add("Button", "insert", Label="Inserir resposta")
        add("Button", "new", Label="Nova conversa")
        add("Button", "stop", Label="Parar", Enabled=False)
        add("FixedText", "status", Label="Pronto. Enter envia.")

        self._on("send", self.send)
        self._on("approve", self.approve)
        self._on("edit", self.edit_code)
        self._on("reject", self.reject)
        self._on("insert", self.insert)
        self._on("new", self.new)
        self._on("stop", self.stop)
        l = _Enter(self, self.send)
        self.refs.append(l)
        self.c["input"].addKeyListener(l)
        r = _Resize(self)
        self.refs.append(r)
        self.cont.addWindowListener(r)
        ps = parent.getPosSize()
        self.layout(ps.Width, ps.Height)
        self.cont.setVisible(True)
        self._scroll_end()
        PANELS.append(self)
        self._check_updates()

    def _check_updates(self):
        from . import updater
        cfg = config.load(self.ctx)

        def notify(msg):
            call_main(self.ctx, lambda: (not self.busy) and self.status(msg))
        threading.Thread(target=lambda: updater.background_check(self.ctx, cfg, notify), daemon=True).start()

    # ------------------------------------------------ construção
    def _add(self, kind, name, **props):
        smgr = self.ctx.ServiceManager
        model = smgr.createInstanceWithContext("com.sun.star.awt.UnoControl%sModel" % kind, self.ctx)
        for k, v in props.items():
            setattr(model, k, v)
        ctrl = smgr.createInstanceWithContext("com.sun.star.awt.UnoControl%s" % kind, self.ctx)
        ctrl.setModel(model)
        self.cont.addControl(name, ctrl)
        self.c[name] = ctrl
        return ctrl

    def _on(self, name, fn):
        l = _Click(self, fn)
        self.refs.append(l)
        self.c[name].addActionListener(l)

    def m(self, name):
        return self.c[name].getModel()

    def layout(self, w, h):
        if w <= 0 or h <= 0:
            return
        M, G, B = 6, 4, 26
        iw = w - 2 * M
        pos = lambda n, x, y, ww, hh: self.c[n].setPosSize(int(x), int(y), int(max(ww, 10)), int(max(hh, 10)), 15)
        y = M
        pos("agent", M, y, iw, 20); y += 22
        pos("usectx", M, y, iw, 20); y += 24
        yb = h - M - 18
        pos("status", M, yb, iw, 18)
        yb -= B + G
        bw = (iw - 2 * G) / 3
        pos("insert", M, yb, bw, B); pos("new", M + bw + G, yb, bw, B); pos("stop", M + 2 * (bw + G), yb, bw, B)
        yb -= B + G
        pos("input", M, yb, iw - 72 - G, B); pos("send", M + iw - 72, yb, 72, B)
        yb -= B + G
        pos("approve", M, yb, bw * 1.3, B); pos("edit", M + bw * 1.3 + G, yb, bw * 0.85, B)
        pos("reject", M + bw * 2.15 + 2 * G, yb, iw - (bw * 2.15 + 2 * G), B)
        pos("history", M, y, iw, max(60, yb - G - y))

    # ------------------------------------------------ XToolPanel / XSidebarPanel
    def getWindow(self):
        return self.cont

    def createAccessible(self, parent):
        try:
            return self.cont.getPeer()
        except Exception:
            return None

    def getHeightForWidth(self, width):
        return uno.createUnoStruct("com.sun.star.ui.LayoutSize", 320, -1, 600)

    def getMinimalWidth(self):
        return 200

    # ------------------------------------------------ helpers
    def safe(self, fn):
        try:
            fn()
        except ui.Cancelled:
            pass
        except Exception as e:
            log(self.ctx, traceback.format_exc())
            self.append("Erro", str(e))
            self.set_busy(False)

    def doc(self):
        try:
            return self.frame.getController().getModel()
        except Exception:
            return docs.current_doc(self.ctx)

    def append(self, who, text):
        sep = "\n\n" if self.st["transcript"] else ""
        self.st["transcript"] += "%s%s:\n%s" % (sep, who, text)
        self.m("history").Text = self.st["transcript"]
        self._scroll_end()

    def _scroll_end(self):
        n = len(self.st["transcript"])
        try:
            self.c["history"].setSelection(uno.createUnoStruct("com.sun.star.awt.Selection", n, n))
        except Exception:
            pass

    def status(self, text):
        self.m("status").Label = text

    def set_busy(self, busy, msg=None):
        self.busy = busy
        self.m("send").Enabled = not busy
        self.m("input").Enabled = not busy
        self.m("stop").Enabled = busy
        if msg is not None:
            self.status(msg)
        elif not busy:
            self.status("Pronto. Ctrl+Z desfaz alterações do agente.")

    def set_pending(self, code):
        self.pending = code
        for n in ("approve", "edit", "reject"):
            self.m(n).Enabled = code is not None

    def set_agent(self, on):
        self.st["agent"] = on
        self.m("agent").State = 1 if on else 0

    # ------------------------------------------------ envio
    def send(self):
        if self.busy:
            return
        question = self.c["input"].getText().strip()
        if not question:
            return
        self.m("input").Text = ""
        self.st["agent"] = self.m("agent").State == 1
        doc = self.doc()
        kind = docs.doc_kind(doc)
        cfg = config.load(self.ctx)
        self.append("Você", question)
        self.token += 1
        if self.st["agent"]:
            self.start_agent(question, cfg, doc, kind)
        else:
            self.start_chat(question, cfg, doc, kind)

    def start_chat(self, question, cfg, doc, kind):
        content = question
        if self.m("usectx").State == 1 and kind:
            label, text = docs.document_context(doc, kind)
            if text.strip():
                h = hashlib.sha1(text.encode("utf-8")).hexdigest()
                if h != self.st["ctx_hash"]:
                    content = "Contexto (%s):\n<contexto>\n%s\n</contexto>\n\n%s" % (label, text, question)
                    self.st["ctx_hash"] = h
        msgs = self.st["messages"] + [{"role": "user", "content": content}]
        system = actions.system_prompt(cfg, kind) + (
            " Você está no painel lateral ao lado do documento. Quando o usuário pedir conteúdo para o "
            "documento, entregue o conteúdo pronto (ele pode inserir com um clique).")
        name = config.provider_name(cfg)
        tok = self.token
        self.set_busy(True, "%s está pensando..." % name)

        def done(answer):
            if tok != self.token:
                return
            self.st["messages"] = msgs + [{"role": "assistant", "content": answer}]
            self.append(name, answer)
            self.set_busy(False)

        def fail(e):
            if tok != self.token:
                return
            self.st["ctx_hash"] = None
            self.append("Erro", str(e))
            self.set_busy(False)
        in_thread(self.ctx, lambda: ai_client.chat(cfg, system, msgs), done, fail)

    # ------------------------------------------------ agente
    def start_agent(self, question, cfg, doc, kind):
        if kind is None:
            self.append("Sistema", "Clique num documento para usar o modo agente.")
            return
        self.cfg = cfg
        self.question = question
        self.name = config.provider_name(cfg)
        self.system = agent.SYSTEM % {"app": docs.APP_NAMES.get(kind, ""), "kind": kind}
        self.system += "\nResponda em %s." % (cfg.get("language") or "português do Brasil")
        if cfg.get("custom_instructions"):
            self.system += "\nInstruções do usuário: " + cfg["custom_instructions"]
        self.turn = [{"role": "user", "content": "Retrato atual do documento:\n<documento>\n%s\n</documento>\n\nPedido: %s"
                      % (agent.snapshot(doc, kind), question)}]
        self.summary = []
        self.step = 0
        self.rt = agent.Runtime(self.ctx, doc, kind)
        self.ask_agent()

    def ask_agent(self):
        tok = self.token
        msgs = self.st["messages"] + self.turn
        self.set_busy(True, "%s está planejando (passo %d)..." % (self.name, self.step + 1))
        in_thread(self.ctx, lambda: ai_client.chat(self.cfg, self.system, msgs),
                  lambda a: tok == self.token and self.on_agent_answer(a),
                  lambda e: tok == self.token and self.finish("Erro: %s" % e))

    def on_agent_answer(self, answer):
        self.turn.append({"role": "assistant", "content": answer})
        self.summary.append(answer)
        code = agent.extract_code(answer)
        expl = agent.strip_code(answer)
        if expl:
            self.append(self.name, expl)
        if not code:
            self.finish()
            return
        self.append("Código proposto", code)
        self.set_pending(code)
        if self.cfg.get("agent_autorun"):
            self.approve()
        else:
            self.status("Aguardando sua aprovação: Aprovar, Editar ou Recusar.")

    def approve(self):
        code = self.pending
        if code is None:
            return
        self.set_pending(None)
        self.status("Executando ao vivo no documento...")
        ok, output = self.rt.execute(code, live=True)
        out = output.strip()
        self.step += 1
        if ok:
            self.append("Resultado", out if out else "✓ aplicado (Ctrl+Z desfaz)")
            if not out:
                self.finish()
                return
            fb = "Saída da execução:\n%s\n\nContinue a tarefa ou, se concluiu, responda sem código." % out[-6000:]
        else:
            self.append("Erro na execução", out[-1500:])
            fb = "A execução falhou:\n%s\n\nCorrija o código e tente de novo." % out[-6000:]
        if self.step >= agent.MAX_STEPS:
            self.finish("Limite de %d passos atingido; peça para continuar se necessário." % agent.MAX_STEPS)
            return
        self.turn.append({"role": "user", "content": fb})
        self.ask_agent()

    def edit_code(self):
        if self.pending is None:
            return
        act, edited = ui.result_dialog(self.ctx, "Editar código antes de executar", self.pending,
                                       [("ok", "Usar este código")])
        if act == "ok" and edited.strip() != self.pending.strip():
            self.pending = edited
            self.append("Código editado por você", edited)

    def reject(self):
        if self.pending is None:
            return
        self.set_pending(None)
        self.turn.append({"role": "user", "content": "O usuário recusou esse código."})
        self.finish("Recusado. Nada foi alterado.")

    def finish(self, note=None):
        if note:
            self.append("Sistema", note)
        if getattr(self, "summary", None) is not None and getattr(self, "question", None):
            self.st["messages"] += [{"role": "user", "content": self.question},
                                    {"role": "assistant", "content": "\n\n".join(self.summary) or (note or "")}]
            self.summary = None
        self.set_pending(None)
        self.set_busy(False)

    # ------------------------------------------------ demais botões
    def stop(self):
        self.token += 1
        self.set_pending(None)
        self.append("Sistema", "Interrompido.")
        self.set_busy(False)

    def insert(self):
        for msg in reversed(self.st["messages"]):
            if msg["role"] == "assistant":
                text = agent.strip_code(msg["content"]) or msg["content"]
                doc = self.doc()
                with docs.UndoGroup(doc, "IA: inserir resposta"):
                    docs.insert_text(doc, docs.doc_kind(doc), text)
                return
        self.status("Ainda não há resposta para inserir.")

    def new(self):
        if self.busy:
            return
        self.st.update(messages=[], transcript="", ctx_hash=None)
        self.m("history").Text = ""
        self.status("Nova conversa.")


# ---------------------------------------------------------------- UIElement + fábrica
class PanelElement(unohelper.Base, XUIElement):
    def __init__(self, ctx, frame, parent, url):
        self.Frame = frame
        self.ResourceURL = url
        self.Type = uno.getConstantByName("com.sun.star.ui.UIElementType.TOOLPANEL")
        self.panel = ChatPanel(ctx, frame, parent)

    def getRealInterface(self):
        return self.panel


class PanelFactory(unohelper.Base, XUIElementFactory):
    def __init__(self, ctx):
        self.ctx = ctx

    def createUIElement(self, url, args):
        try:
            a = {p.Name: p.Value for p in args}
            return PanelElement(self.ctx, a.get("Frame"), a.get("ParentWindow"), url)
        except Exception:
            log(self.ctx, traceback.format_exc())
            raise


# ---------------------------------------------------------------- abrir pelo menu
def open_sidebar(ctx, agent_mode):
    """Mostra o deck do IA Assistente na barra lateral. Retorna False se não houver barra lateral."""
    DEFAULTS["agent"] = agent_mode
    doc = docs.current_doc(ctx)
    kind = docs.doc_kind(doc)
    if kind not in ("writer", "calc", "impress", "draw", "math"):
        return False
    frame = doc.getCurrentController().getFrame()
    _state_for(frame)["agent"] = agent_mode
    for p in list(PANELS):
        try:
            if p.frame == frame:
                p.set_agent(agent_mode)
        except Exception:
            PANELS.remove(p)
    dh = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.DispatchHelper", ctx)
    dh.executeDispatch(frame, ".uno:SidebarDeck." + DECK_ID, "", 0, ())
    return True
