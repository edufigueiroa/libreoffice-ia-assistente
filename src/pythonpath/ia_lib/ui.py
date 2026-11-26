"""Diálogos construídos em tempo de execução via UNO AWT (sem arquivos .xdl)."""
import threading
import time
import traceback

import uno
import unohelper
from com.sun.star.awt import XActionListener, XItemListener, XKeyListener, XTopWindowListener

TITLE = "IA Assistente"
KEY_RETURN = 1280

# PushButtonType
BTN_STANDARD, BTN_OK, BTN_CANCEL = 0, 1, 2
# MessageBoxButtons / resultados
MB_OK, MB_OK_CANCEL, MB_YES_NO = 1, 2, 3
RES_OK, RES_YES = 1, 2


class Cancelled(Exception):
    pass


def create(ctx, name):
    return ctx.ServiceManager.createInstanceWithContext(name, ctx)


def parent_window(ctx):
    try:
        frame = create(ctx, "com.sun.star.frame.Desktop").getCurrentFrame()
        return frame.getContainerWindow() if frame else None
    except Exception:
        return None


def msgbox(ctx, message, title=TITLE, kind="INFOBOX", buttons=MB_OK):
    tk = create(ctx, "com.sun.star.awt.Toolkit")
    box = tk.createMessageBox(parent_window(ctx), uno.Enum("com.sun.star.awt.MessageBoxType", kind),
                              buttons, title, message)
    try:
        return box.execute()
    finally:
        box.dispose()


def error(ctx, message):
    return msgbox(ctx, str(message), TITLE + " - Erro", "ERRORBOX")


def confirm(ctx, message):
    return msgbox(ctx, message, TITLE, "QUERYBOX", MB_YES_NO) == RES_YES


# ---------------------------------------------------------------- listeners
class _Action(unohelper.Base, XActionListener):
    def __init__(self, dlg, fn):
        self.dlg, self.fn = dlg, fn

    def actionPerformed(self, ev):
        self.dlg.safe(self.fn)

    def disposing(self, ev):
        pass


class _Item(unohelper.Base, XItemListener):
    def __init__(self, dlg, fn):
        self.dlg, self.fn = dlg, fn

    def itemStateChanged(self, ev):
        self.dlg.safe(self.fn)

    def disposing(self, ev):
        pass


class _EnterKey(unohelper.Base, XKeyListener):
    def __init__(self, dlg, fn):
        self.dlg, self.fn = dlg, fn

    def keyPressed(self, ev):
        if ev.KeyCode == KEY_RETURN and not ev.Modifiers:
            self.dlg.safe(self.fn)

    def keyReleased(self, ev):
        pass

    def disposing(self, ev):
        pass


class _Closer(unohelper.Base, XTopWindowListener):
    def __init__(self, fn):
        self.fn = fn

    def windowClosing(self, ev):
        self.fn()

    def windowOpened(self, ev): pass
    def windowClosed(self, ev): pass
    def windowMinimized(self, ev): pass
    def windowNormalized(self, ev): pass
    def windowActivated(self, ev): pass
    def windowDeactivated(self, ev): pass
    def disposing(self, ev): pass


# ---------------------------------------------------------------- Dialog
class Dialog:
    def __init__(self, ctx, title, width, height):
        self.ctx = ctx
        self.model = create(ctx, "com.sun.star.awt.UnoControlDialogModel")
        self.model.Width, self.model.Height, self.model.Title = width, height, title
        self.dlg = create(ctx, "com.sun.star.awt.UnoControlDialog")
        self.dlg.setModel(self.model)
        self._peer = False
        self._refs = []

    def add(self, kind, name, x, y, w, h, **props):
        m = self.model.createInstance("com.sun.star.awt.UnoControl%sModel" % kind)
        m.PositionX, m.PositionY, m.Width, m.Height = x, y, w, h
        m.Name = name
        for k, v in props.items():
            if k == "SelectedItems":
                v = uno.Any("[]short", tuple(v))
                uno.invoke(m, "setPropertyValue", ("SelectedItems", v))
            else:
                setattr(m, k, v)
        self.model.insertByName(name, m)
        return m

    def label(self, name, x, y, w, h, text, **props):
        return self.add("FixedText", name, x, y, w, h, Label=text, **props)

    def ctl(self, name):
        return self.dlg.getControl(name)

    def get(self, name):
        return self.model.getByName(name)

    def text(self, name):
        return self.ctl(name).getText()

    def set_text(self, name, value):
        self.get(name).Text = value

    def on_click(self, name, fn):
        l = _Action(self, fn)
        self._refs.append(l)
        self.ctl(name).addActionListener(l)

    def on_change(self, name, fn):
        l = _Item(self, fn)
        self._refs.append(l)
        self.ctl(name).addItemListener(l)

    def on_enter(self, name, fn):
        l = _EnterKey(self, fn)
        self._refs.append(l)
        self.ctl(name).addKeyListener(l)

    def on_close(self, fn):
        l = _Closer(fn)
        self._refs.append(l)
        self.dlg.addTopWindowListener(l)

    def safe(self, fn):
        try:
            fn()
        except Cancelled:
            pass
        except Exception as e:
            from . import actions
            actions.log(self.ctx, traceback.format_exc())
            error(self.ctx, e)

    def _ensure_peer(self):
        if not self._peer:
            self.dlg.createPeer(create(self.ctx, "com.sun.star.awt.Toolkit"), parent_window(self.ctx))
            self._peer = True

    def execute(self):
        self._ensure_peer()
        return self.dlg.execute()

    def show(self):
        self._ensure_peer()
        self.dlg.setVisible(True)

    def end(self, result=0):
        self.dlg.endDialog(result)

    def dispose(self):
        try:
            self.dlg.dispose()
        except Exception:
            pass


def scroll_to_end(dialog, name):
    n = len(dialog.text(name))
    dialog.ctl(name).setSelection(uno.createUnoStruct("com.sun.star.awt.Selection", n, n))


# ---------------------------------------------------------------- diálogos prontos
def run_with_progress(ctx, message, fn):
    """Executa fn() em outra thread mostrando um diálogo modal com botão Cancelar."""
    d = Dialog(ctx, TITLE, 210, 62)
    lbl = d.label("lbl", 10, 10, 190, 24, message, MultiLine=True)
    d.add("Button", "cancel", 75, 40, 60, 14, Label="Cancelar", PushButtonType=BTN_CANCEL)
    state = {"done": False, "returned": False}
    result = {}

    def worker():
        try:
            result["value"] = fn()
        except Exception as e:  # repassado ao thread principal
            result["error"] = e
            result["tb"] = traceback.format_exc()
        state["done"] = True
        while not state["returned"]:
            try:
                d.dlg.endExecute()
            except Exception:
                pass
            time.sleep(0.15)

    def ticker():
        t0 = time.time()
        while not state["done"] and not state["returned"]:
            time.sleep(1)
            try:
                lbl.Label = "%s  (%ds)" % (message, int(time.time() - t0))
            except Exception:
                return

    threading.Thread(target=worker, daemon=True).start()
    threading.Thread(target=ticker, daemon=True).start()
    try:
        d.execute()
    finally:
        state["returned"] = True
        d.dispose()
    if not state["done"]:
        raise Cancelled()
    if "error" in result:
        from . import actions
        actions.log(ctx, result.get("tb", ""))
        raise result["error"]
    return result["value"]


def input_dialog(ctx, title, label, default="", multiline=True, ok_label="OK"):
    h = 150 if multiline else 70
    d = Dialog(ctx, title, 280, h)
    d.label("lbl", 8, 6, 264, 20, label, MultiLine=True)
    if multiline:
        d.add("Edit", "txt", 8, 28, 264, h - 54, Text=default, MultiLine=True, VScroll=True)
    else:
        d.add("Edit", "txt", 8, 28, 264, 14, Text=default)
    d.add("Button", "ok", 148, h - 20, 60, 14, Label=ok_label, PushButtonType=BTN_OK, DefaultButton=True)
    d.add("Button", "cancel", 212, h - 20, 60, 14, Label="Cancelar", PushButtonType=BTN_CANCEL)
    try:
        if d.execute() != 1:
            raise Cancelled()
        value = d.text("txt").strip()
    finally:
        d.dispose()
    if not value:
        raise Cancelled()
    return value


def result_dialog(ctx, title, text, actions=()):
    """Mostra um texto editável e botões de ação. Retorna (chave_da_ação|None, texto)."""
    d = Dialog(ctx, title, 330, 250)
    d.add("Edit", "txt", 8, 8, 314, 212, Text=text, MultiLine=True, VScroll=True)
    chosen = {"key": None, "text": text}
    x = 8
    for key, lbl in actions:
        w = max(60, 6 + 4 * len(lbl))
        d.add("Button", "b_" + key, x, 228, w, 14, Label=lbl)

        def make(k):
            def fn():
                chosen["key"] = k
                chosen["text"] = d.text("txt")
                d.end(1)
            return fn
        d.on_click("b_" + key, make(key))
        x += w + 4
    d.add("Button", "close", 262, 228, 60, 14, Label="Fechar", PushButtonType=BTN_CANCEL)
    try:
        d.execute()
    finally:
        d.dispose()
    return chosen["key"], chosen["text"]


def choose(ctx, title, label, options, default=0):
    """Lista de opções; retorna o índice escolhido."""
    d = Dialog(ctx, title, 240, 80)
    d.label("lbl", 8, 6, 224, 12, label)
    d.add("ListBox", "lst", 8, 22, 224, 14, Dropdown=True, StringItemList=tuple(options),
          SelectedItems=(default,))
    d.add("Button", "ok", 108, 58, 60, 14, Label="OK", PushButtonType=BTN_OK, DefaultButton=True)
    d.add("Button", "cancel", 172, 58, 60, 14, Label="Cancelar", PushButtonType=BTN_CANCEL)
    try:
        if d.execute() != 1:
            raise Cancelled()
        return d.ctl("lst").getSelectedItemPos()
    finally:
        d.dispose()
