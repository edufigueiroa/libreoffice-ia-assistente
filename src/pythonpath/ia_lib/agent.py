"""Modo Agente: a IA manipula o documento escrevendo código Python-UNO que roda dentro do LibreOffice.

Ciclo: pedido + retrato do documento -> IA responde com um bloco ```python``` -> (confirmação) ->
execução com captura de print()/erros -> o resultado volta para a IA, que corrige ou continua.
Cada execução fica num único passo de Desfazer.
"""
import contextlib
import io
import os
import re
import sys
import time
import traceback

import uno
from com.sun.star.beans import PropertyValue

from . import docs

MAX_STEPS = 6
SNAPSHOT_LIMIT = 24_000

SYSTEM = """Você é um AGENTE que controla o LibreOffice %(app)s executando código Python-UNO dentro do próprio LibreOffice, no documento aberto pelo usuário.

COMO AGIR
- Para alterar/inspecionar o documento, responda com uma frase curta explicando o que fará e UM bloco ```python ... ```.
- O código roda no processo do LibreOffice. A saída de print() e qualquer erro (traceback) voltam para você na próxima mensagem; então corrija ou continue.
- Para inspecionar antes de agir, imprima o que precisa saber (ex.: textos, endereços, nomes de estilos).
- Quando a tarefa estiver concluída, responda SEM bloco de código, resumindo o que foi feito.
- Se o pedido for apenas uma pergunta que não exige mexer no documento, responda normalmente, sem código.

VARIÁVEIS JÁ DISPONÍVEIS (não importe nem recrie):
doc (documento atual), kind ('%(kind)s'), controller, frame, sel (seleção atual), ctx, smgr, desktop, uno,
pv(nome, valor) -> PropertyValue, struct('com.sun.star.awt.Point', x, y) -> uno.createUnoStruct,
dispatch('.uno:Comando', {'Prop': valor}) -> executa um comando de menu (ex.: '.uno:Bold', '.uno:InsertPagebreak', '.uno:SortAscending'),
salvar_macro_basic(modulo, codigo, biblioteca='Standard', no_documento=True),
rodar_macro_basic(biblioteca, modulo, sub, args=(), no_documento=True) -> retorno,
salvar_macro_python(nome_arquivo, codigo) (vai para Minhas macros > python),
rodar_macro_python(nome_arquivo, funcao, args=()),
msgbox(texto),
mostrar(objeto=None, pausa=0.4) -> rola a tela até o objeto (trecho, célula/intervalo, forma, slide), seleciona-o e redesenha.

AO VIVO: o usuário assiste às mudanças acontecendo. Depois de cada alteração importante chame mostrar(objeto_alterado)
para a tela acompanhar (ex.: mostrar(paragrafo), mostrar(sheet.getCellRangeByName('A1:C1')), mostrar(forma), mostrar(pagina)).

REGRAS
- Mexa somente no documento, a menos que o usuário peça explicitamente outra coisa (arquivos, sistema).
- Nunca feche, salve por cima ou descarte o documento sem pedido explícito. Não use input().
- Prefira a API UNO direta; use dispatch() para formatações que são mais fáceis por comando.
- Unidades de posição/tamanho de formas: 1/100 mm. Cores: inteiro 0xRRGGBB.
- Macros Basic salvas no documento só persistem em formatos ODF (.odt/.ods/.odp); avise se o formato for outro.

DICAS DA API
Writer: text = doc.Text; cur = text.createTextCursor(); cur.gotoEnd(False); text.insertString(cur, 'x', False);
  text.insertControlCharacter(cur, 0, False)  # 0 = quebra de parágrafo
  parágrafos: e = text.createEnumeration(); p = e.nextElement(); p.getString(); p.ParaStyleName = 'Heading 1'
  formatação: cur.CharWeight = 150 (negrito), cur.CharPosture = uno.Enum('com.sun.star.awt.FontSlant','ITALIC'), cur.CharHeight = 12, cur.CharColor = 0xFF0000, cur.ParaAdjust = 3 (centro); cur.CharFontName='Liberation Serif'
  buscar/substituir: rd = doc.createReplaceDescriptor(); rd.SearchString='a'; rd.ReplaceString='b'; rd.SearchRegularExpression=True; doc.replaceAll(rd)
  tabela: t = doc.createInstance('com.sun.star.text.TextTable'); t.initialize(linhas, colunas); text.insertTextContent(cur, t, False); t.getCellByName('A1').setString('x')
  seleção: controller.getSelection().getByIndex(0) (XTextRange); cursor visível: controller.getViewCursor()
  apagar parágrafo: cur = text.createTextCursorByRange(p); cur.gotoEndOfParagraph(True); cur.setString('') (ou p.dispose() em parágrafos inteiros)
Calc: sheet = controller.ActiveSheet ou doc.Sheets.getByName('Planilha1'); c = sheet.getCellRangeByName('A1')
  c.setFormula('=SUM(A1:A3)')  # nomes de funções em INGLÊS e separador ;  |  c.Value / c.String; rg.setDataArray(((1,2),(3,4)))
  rg.CellBackColor = 0xFFFF00; rg.CharWeight = 150; rg.NumberFormat; sheet.Columns.getByIndex(0).OptimalWidth = True
  doc.Sheets.insertNewByName('Nova', doc.Sheets.Count); sheet.Rows.removeByIndex(i, n); sheet.Columns.insertByIndex(i, n)
  área usada: cur = sheet.createCursor(); cur.gotoEndOfUsedArea(False); cur.RangeAddress.EndRow
  gráfico: sheet.Charts.addNewByName('G1', struct('com.sun.star.awt.Rectangle', x, y, w, h), (rg.RangeAddress,), True, True)
Impress/Draw: pages = doc.DrawPages; page = controller.CurrentPage; nova = pages.insertNewByIndex(pages.Count-1)
  nova.Layout = 1 (título+conteúdo) / 0 (capa); formas: s = doc.createInstance('com.sun.star.drawing.RectangleShape'); page.add(s)
  s.Position = struct('com.sun.star.awt.Point', 2000, 2000); s.Size = struct('com.sun.star.awt.Size', 8000, 3000); s.setString('texto'); s.FillColor = 0x3366FF
  placeholders: s.ShapeType == 'com.sun.star.presentation.TitleTextShape' / 'OutlinerShape'; notas: page.NotesPage
Math: doc.Formula = 'a^2 + b^2 = c^2' (StarMath)
"""


def pv(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def extract_code(answer):
    m = re.search(r"```(?:python|py)\s*\n(.*?)```", answer, re.S | re.I)
    if not m:
        m = re.search(r"```\s*\n(.*?)```", answer, re.S)
    return m.group(1).strip() if m else ""


def strip_code(answer):
    return re.sub(r"```.*?```", "", answer, flags=re.S).strip()


# ---------------------------------------------------------------- retrato do documento
def _cut(s, n):
    s = s.replace("\n", " ⏎ ")
    return s if len(s) <= n else s[:n] + "…"


def snapshot(doc, kind):
    out = []
    try:
        out.append("Arquivo: %s" % (doc.getURL() or "(não salvo)"))
        fmt = next((a.Value for a in doc.getArgs() if a.Name == "FilterName"), "")
        if fmt:
            out.append("Formato: %s" % fmt)
    except Exception:
        pass
    try:
        if kind == "writer":
            items, n = [], 0
            e = doc.Text.createEnumeration()
            while e.hasMoreElements():
                el = e.nextElement()
                if el.supportsService("com.sun.star.text.TextTable"):
                    items.append("[%d] TABELA %s (%d linhas x %d colunas)" % (
                        n, el.Name, el.Rows.Count, el.Columns.Count))
                else:
                    items.append("[%d] (%s) %s" % (n, el.ParaStyleName, _cut(el.getString(), 160)))
                n += 1
            shown = items[:120]
            out.append("Elementos do corpo do texto (%d no total; índice, estilo, texto):" % n)
            out += shown
            if n > len(shown):
                out.append("... (%d elementos omitidos)" % (n - len(shown)))
            t = docs.writer_targets(doc)
            out.append("Seleção atual: %s" % (_cut(" | ".join(x.text for x in t), 1500) if t else "(nenhuma; cursor no texto)"))
        elif kind == "calc":
            sheets = doc.Sheets
            for i in range(sheets.Count):
                sh = sheets.getByIndex(i)
                out.append("Planilha '%s': área usada %s" % (sh.Name, docs.used_range(sh).AbsoluteName.split(".")[-1]))
            active = doc.getCurrentController().ActiveSheet
            out.append("Planilha ativa: %s" % active.Name)
            rg = docs.calc_ranges(doc)
            if rg:
                out.append("Seleção: %s" % ", ".join(r.AbsoluteName for r in rg))
            used = docs.used_range(active)
            a = used.RangeAddress
            sub = active.getCellRangeByPosition(a.StartColumn, a.StartRow, min(a.EndColumn, a.StartColumn + 19),
                                                min(a.EndRow, a.StartRow + 39))
            out.append("Conteúdo da planilha ativa a partir de %s (fórmulas visíveis; TAB entre colunas):"
                       % sub.AbsoluteName.split(".")[-1].split(":")[0])
            out.append(docs.range_tsv(sub))
        elif kind in ("impress", "draw"):
            pages = doc.DrawPages
            cur = doc.getCurrentController().CurrentPage
            for i in range(min(pages.Count, 40)):
                pg = pages.getByIndex(i)
                mark = " (ATUAL)" if pg == cur else ""
                lay = getattr(pg, "Layout", "")
                out.append("Página %d%s layout=%s:" % (i, mark, lay))
                for j in range(pg.Count):
                    sh = pg.getByIndex(j)
                    txt = sh.getString() if hasattr(sh, "getString") else ""
                    out.append("   [%d] %s %s" % (j, sh.ShapeType.split(".")[-1], _cut(txt, 120)))
            t = docs.shape_targets(doc)
            if t:
                out.append("Formas selecionadas: %s" % _cut(" | ".join(x.text for x in t), 800))
        elif kind == "math":
            out.append("Fórmula atual: %s" % doc.Formula)
        elif kind == "base":
            out.append("Esquema:\n%s" % docs.base_schema(doc))
    except Exception as e:
        out.append("(falha ao ler parte do documento: %s)" % e)
    s = "\n".join(out)
    return s if len(s) <= SNAPSHOT_LIMIT else s[:SNAPSHOT_LIMIT] + "\n... (retrato truncado)"


# ---------------------------------------------------------------- execução
class Runtime:
    def __init__(self, ctx, doc, kind):
        self.ctx, self.doc, self.kind = ctx, doc, kind
        self.smgr = ctx.ServiceManager

    def namespace(self):
        ctrl = self.doc.getCurrentController() if hasattr(self.doc, "getCurrentController") else None
        from . import ui
        return {
            "__name__": "ia_agente", "uno": uno, "ctx": self.ctx, "smgr": self.smgr,
            "desktop": self.smgr.createInstanceWithContext("com.sun.star.frame.Desktop", self.ctx),
            "doc": self.doc, "kind": self.kind, "controller": ctrl,
            "frame": ctrl.getFrame() if ctrl else None,
            "sel": ctrl.getSelection() if ctrl and hasattr(ctrl, "getSelection") else None,
            "pv": pv, "struct": uno.createUnoStruct, "dispatch": self.dispatch,
            "salvar_macro_basic": self.save_basic, "rodar_macro_basic": self.run_basic,
            "salvar_macro_python": self.save_python, "rodar_macro_python": self.run_python,
            "msgbox": lambda m: ui.msgbox(self.ctx, str(m)),
            "mostrar": self.show,
        }

    # ------------------------------------------------ tela ao vivo
    def _toolkit(self):
        if not hasattr(self, "_tk"):
            self._tk = self.smgr.createInstanceWithContext("com.sun.star.awt.Toolkit", self.ctx)
        return self._tk

    def repaint(self):
        try:
            self._toolkit().reschedule()
        except Exception:
            pass

    def show(self, obj=None, pausa=0.4):
        ctrl = self.doc.getCurrentController()
        if obj is not None:
            try:
                if self.kind in ("impress", "draw") and obj.supportsService("com.sun.star.drawing.DrawPage"):
                    ctrl.setCurrentPage(obj)
                else:
                    ctrl.select(obj)
            except Exception:
                pass
        end = time.time() + max(0.0, float(pausa))
        self.repaint()
        while time.time() < end:
            self.repaint()
            time.sleep(0.02)

    def dispatch(self, command, props=None):
        frame = self.doc.getCurrentController().getFrame()
        dh = self.smgr.createInstanceWithContext("com.sun.star.frame.DispatchHelper", self.ctx)
        args = tuple(pv(k, v) for k, v in (props or {}).items())
        return dh.executeDispatch(frame, command, "", 0, args)

    def _basic_container(self, in_doc):
        if in_doc:
            return self.doc.BasicLibraries
        return self.smgr.createInstanceWithContext("com.sun.star.script.ApplicationScriptLibraryContainer", self.ctx)

    def save_basic(self, module, code, library="Standard", no_documento=True):
        libs = self._basic_container(no_documento)
        if not libs.hasByName(library):
            libs.createLibrary(library)
        libs.loadLibrary(library)
        lib = libs.getByName(library)
        if lib.hasByName(module):
            lib.replaceByName(module, code)
        else:
            lib.insertByName(module, code)
        if not no_documento:
            libs.storeLibraries()
        where = "documento" if no_documento else "Minhas macros"
        return "Macro Basic salva em %s > %s > %s" % (where, library, module)

    def run_basic(self, library, module, sub, args=(), no_documento=True):
        loc = "document" if no_documento else "application"
        url = "vnd.sun.star.script:%s.%s.%s?language=Basic&location=%s" % (library, module, sub, loc)
        provider = self._provider(no_documento)
        return provider.getScript(url).invoke(tuple(args), (), ())[0]

    def _provider(self, in_doc):
        if in_doc:
            return self.doc.getScriptProvider()
        f = self.smgr.createInstanceWithContext("com.sun.star.script.provider.MasterScriptProviderFactory", self.ctx)
        return f.createScriptProvider("")

    def _python_dir(self):
        ps = self.smgr.createInstanceWithContext("com.sun.star.util.PathSubstitution", self.ctx)
        path = uno.fileUrlToSystemPath(ps.substituteVariables("$(user)/Scripts/python", True))
        os.makedirs(path, exist_ok=True)
        return path

    def save_python(self, filename, code):
        name = os.path.basename(filename)
        if not name.endswith(".py"):
            name += ".py"
        path = os.path.join(self._python_dir(), name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(code)
        return "Macro Python salva em %s (Ferramentas > Macros > Executar macro > Minhas macros)" % path

    def run_python(self, filename, function, args=()):
        name = os.path.basename(filename)
        if not name.endswith(".py"):
            name += ".py"
        url = "vnd.sun.star.script:%s$%s?language=Python&location=user" % (name, function)
        return self._provider(False).getScript(url).invoke(tuple(args), (), ())[0]

    def _tracer(self):
        last = [time.time()]

        def local(frame, event, arg):
            if event == "line" and time.time() - last[0] > 0.05:
                last[0] = time.time()
                self.repaint()
            return local

        def glob(frame, event, arg):
            if frame.f_code.co_filename == "<código do agente>":
                return local
            return None
        return glob

    def execute(self, code, live=True):
        """Executa o código (no thread principal). Com live=True a tela é redesenhada durante a
        execução, para o usuário ver as mudanças acontecendo. Retorna (ok, saída)."""
        buf = io.StringIO()
        ns = self.namespace()
        old = sys.gettrace()
        try:
            with docs.UndoGroup(self.doc, "IA Agente"):
                with contextlib.redirect_stdout(buf):
                    if live:
                        sys.settrace(self._tracer())
                    try:
                        exec(compile(code, "<código do agente>", "exec"), ns)
                    finally:
                        sys.settrace(old)
            self.repaint()
            return True, buf.getvalue()
        except Exception:
            tb = traceback.format_exc()
            # mostra só a parte relevante (a partir do código do agente)
            idx = tb.find('File "<código do agente>"')
            return False, buf.getvalue() + "\n" + (tb[idx:] if idx >= 0 else tb)
