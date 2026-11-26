"""Leitura e escrita de conteúdo nos documentos de todos os aplicativos do LibreOffice."""
import re

import uno

PARAGRAPH_BREAK = 0  # com.sun.star.text.ControlCharacter.PARAGRAPH_BREAK

KINDS = (
    ("writer", "com.sun.star.text.TextDocument"),
    ("calc", "com.sun.star.sheet.SpreadsheetDocument"),
    ("impress", "com.sun.star.presentation.PresentationDocument"),
    ("draw", "com.sun.star.drawing.DrawingDocument"),
    ("math", "com.sun.star.formula.FormulaProperties"),
    ("base", "com.sun.star.sdb.OfficeDatabaseDocument"),
)
APP_NAMES = {
    "writer": "Writer (processador de textos)",
    "calc": "Calc (planilhas)",
    "impress": "Impress (apresentações)",
    "draw": "Draw (desenhos e diagramas)",
    "math": "Math (editor de fórmulas, linguagem StarMath)",
    "base": "Base (bancos de dados)",
    None: "",
}


def current_doc(ctx):
    desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    return desktop.getCurrentComponent()


def doc_kind(doc):
    if doc is None or not hasattr(doc, "supportsService"):
        return None
    for kind, service in KINDS:
        try:
            if doc.supportsService(service):
                return kind
        except Exception:
            pass
    return None


class UndoGroup:
    def __init__(self, doc, title):
        self.um = None
        try:
            self.um = doc.getUndoManager()
        except Exception:
            pass
        self.title = title

    def __enter__(self):
        if self.um:
            self.um.enterUndoContext(self.title)
        return self

    def __exit__(self, *a):
        if self.um:
            self.um.leaveUndoContext()
        return False


# ---------------------------------------------------------------- texto formatado
def strip_markdown(text):
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    t = re.sub(r"^#{1,6}\s+", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+]\s+", "• ", t, flags=re.M)
    return t


def insert_markdown(xtext, cursor, text, styles=True, first_break=False):
    """Insere Markdown simples (títulos, listas, **negrito**) num XText na posição do cursor."""
    try:
        base_style = cursor.ParaStyleName
    except Exception:
        base_style = None
    try:
        base_weight = cursor.CharWeight
    except Exception:
        base_weight = 100.0
    lines = text.replace("\r\n", "\n").split("\n")
    # remove cercas de código
    lines = [l for l in lines if not l.strip().startswith("```")]
    for i, line in enumerate(lines):
        if i > 0 or first_break:
            xtext.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        content, heading = line, 0
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            heading, content = len(m.group(1)), m.group(2)
        elif re.match(r"^\s*[-*+]\s+", line):
            content = "• " + re.sub(r"^\s*[-*+]\s+", "", line)
        if styles and base_style is not None:
            try:
                cursor.ParaStyleName = ("Heading %d" % min(heading, 4)) if heading else base_style
            except Exception:
                pass
        parts = re.split(r"\*\*(.+?)\*\*", content)
        for j, seg in enumerate(parts):
            if not seg:
                continue
            bold = (j % 2 == 1) or (heading and not styles)
            try:
                cursor.CharWeight = 150.0 if bold else base_weight
            except Exception:
                pass
            xtext.insertString(cursor, seg, False)
        try:
            cursor.CharWeight = base_weight
        except Exception:
            pass


# ---------------------------------------------------------------- alvos de texto
class TextTarget:
    """Trecho de texto editável (intervalo do Writer, célula de tabela, forma)."""
    styles = True

    def __init__(self, rng):
        self.rng = rng

    @property
    def text(self):
        return self.rng.getString()

    def replace(self, new):
        """Substitui o texto criando parágrafos reais para cada linha (setString não cria parágrafos)."""
        xtext = self.rng.getText()
        cur = xtext.createTextCursorByRange(self.rng)
        cur.setString("")
        cur.collapseToStart()
        lines = new.replace("\r\n", "\n").strip("\n").split("\n")
        for i, line in enumerate(lines):
            if i:
                xtext.insertControlCharacter(cur, PARAGRAPH_BREAK, False)
            xtext.insertString(cur, line, False)

    def insert_after(self, new):
        xtext = self.rng.getText()
        cur = xtext.createTextCursorByRange(self.rng.getEnd())
        insert_markdown(xtext, cur, new, styles=self.styles, first_break=True)


class ShapeTarget(TextTarget):
    styles = False

    def insert_after(self, new):
        xtext = self.rng.getText()
        cur = xtext.createTextCursor()
        cur.gotoEnd(False)
        insert_markdown(xtext, cur, new, styles=False, first_break=bool(self.text))

    def replace(self, new):
        self.rng.setString(strip_markdown(new))


class CellTarget:
    def __init__(self, sheet, col, row, out_offset=1):
        self.sheet, self.col, self.row, self.off = sheet, col, row, out_offset
        self.cell = sheet.getCellByPosition(col, row)

    @property
    def text(self):
        return self.cell.getString()

    def replace(self, new):
        set_cell(self.cell, strip_markdown(new).strip())

    def out_cell(self):
        return self.sheet.getCellByPosition(self.col + self.off, self.row)

    def insert_after(self, new):
        set_cell(self.out_cell(), strip_markdown(new).strip())


class MathTarget:
    def __init__(self, doc):
        self.doc = doc

    @property
    def text(self):
        return self.doc.Formula

    def replace(self, new):
        self.doc.Formula = new.strip()

    insert_after = replace


def _shape_collect(shape, out):
    try:
        if shape.ShapeType == "com.sun.star.drawing.GroupShape":
            for i in range(shape.getCount()):
                _shape_collect(shape.getByIndex(i), out)
            return
    except Exception:
        pass
    if hasattr(shape, "getString") and shape.getString().strip():
        out.append(ShapeTarget(shape))


def writer_targets(doc):
    ctrl = doc.getCurrentController()
    sel = ctrl.getSelection()
    out = []
    if sel is None:
        return out
    if sel.supportsService("com.sun.star.text.TextRanges"):
        for i in range(sel.getCount()):
            r = sel.getByIndex(i)
            if r.getString().strip():
                out.append(TextTarget(r))
    elif sel.supportsService("com.sun.star.text.TextTableCursor"):
        table = ctrl.getViewCursor().TextTable
        if table:
            rng = table.getCellRangeByName(sel.getRangeName())
            grid = rng.getDataArray()
            for r in range(len(grid)):
                for c in range(len(grid[0]) if grid else 0):
                    cell = rng.getCellByPosition(c, r)
                    if cell.getString().strip():
                        out.append(TextTarget(cell))
    elif hasattr(sel, "getCount") and hasattr(sel, "getByIndex"):
        for i in range(sel.getCount()):
            _shape_collect(sel.getByIndex(i), out)
    elif hasattr(sel, "getString") and sel.getString().strip():
        out.append(TextTarget(sel))
    return out


def calc_ranges(doc):
    sel = doc.getCurrentController().getSelection()
    if sel is None:
        return []
    if sel.supportsService("com.sun.star.sheet.SheetCellRanges"):
        return [sel.getByIndex(i) for i in range(sel.getCount())]
    if sel.supportsService("com.sun.star.sheet.SheetCellRange") or sel.supportsService("com.sun.star.sheet.SheetCell"):
        return [sel]
    return []


def calc_targets(doc, only_text=True):
    out = []
    for rng in calc_ranges(doc):
        a = rng.getRangeAddress()
        sheet = doc.Sheets.getByIndex(a.Sheet)
        width = a.EndColumn - a.StartColumn + 1
        for row in range(a.StartRow, a.EndRow + 1):
            for col in range(a.StartColumn, a.EndColumn + 1):
                cell = sheet.getCellByPosition(col, row)
                kind = cell.getType().value
                if kind == "TEXT" or (not only_text and kind != "EMPTY"):
                    out.append(CellTarget(sheet, col, row, width))
            if len(out) > 5000:
                return out
    return out


def shape_targets(doc):
    sel = doc.getCurrentController().getSelection()
    out = []
    if sel is None:
        return out
    if hasattr(sel, "getCount") and hasattr(sel, "getByIndex"):
        for i in range(sel.getCount()):
            _shape_collect(sel.getByIndex(i), out)
    elif hasattr(sel, "getString") and sel.getString().strip():
        out.append(ShapeTarget(sel))
    return out


def selection_targets(doc, kind):
    if kind == "writer":
        return writer_targets(doc)
    if kind == "calc":
        return calc_targets(doc)
    if kind in ("impress", "draw"):
        return shape_targets(doc)
    if kind == "math":
        return [MathTarget(doc)] if doc.Formula.strip() else []
    return []


# ---------------------------------------------------------------- contexto (somente leitura)
def _fmt(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def range_tsv(rng, formulas=True):
    data = rng.getFormulaArray() if formulas else rng.getDataArray()
    return "\n".join("\t".join(_fmt(v) for v in row) for row in data)


def used_range(sheet):
    cur = sheet.createCursor()
    cur.gotoStartOfUsedArea(False)
    cur.gotoEndOfUsedArea(True)
    return cur


def page_text(page):
    parts = []
    for i in range(page.getCount()):
        sh = page.getByIndex(i)
        if hasattr(sh, "getString"):
            s = sh.getString().strip()
            if s:
                parts.append(s)
    return "\n".join(parts)


def base_schema(doc):
    conn = None
    try:
        conn = doc.DataSource.getConnection("", "")
        tables = conn.getTables()
        lines = []
        for name in tables.getElementNames()[:80]:
            cols = tables.getByName(name).getColumns()
            desc = ", ".join("%s %s" % (c, cols.getByName(c).TypeName) for c in cols.getElementNames())
            lines.append("%s(%s)" % (name, desc))
        return "\n".join(lines)
    except Exception:
        return ""
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def document_context(doc, kind, prefer_selection=True):
    """Retorna (descrição, texto) do conteúdo relevante: a seleção ou, sem seleção, o documento."""
    if kind == "writer":
        if prefer_selection:
            t = writer_targets(doc)
            if t:
                return "texto selecionado", "\n\n".join(x.text for x in t)
        return "documento inteiro", doc.getText().getString()
    if kind == "calc":
        ranges = calc_ranges(doc)
        if prefer_selection and ranges:
            r = ranges[0]
            a = r.getRangeAddress()
            if (a.EndColumn > a.StartColumn or a.EndRow > a.StartRow) or r.getCellByPosition(0, 0).getType().value != "EMPTY":
                return ("intervalo %s (colunas separadas por TAB)" % r.AbsoluteName,
                        "\n\n".join(range_tsv(x) for x in ranges))
        sheet = doc.getCurrentController().getActiveSheet()
        rng = used_range(sheet)
        return ("planilha '%s', área usada %s (colunas separadas por TAB)" % (sheet.Name, rng.AbsoluteName),
                range_tsv(rng))
    if kind in ("impress", "draw"):
        if prefer_selection:
            t = shape_targets(doc)
            if t:
                return "formas selecionadas", "\n\n".join(x.text for x in t)
        pages = doc.getDrawPages()
        parts = []
        for i in range(pages.getCount()):
            txt = page_text(pages.getByIndex(i))
            if txt:
                parts.append("--- Slide/Página %d ---\n%s" % (i + 1, txt))
        return "conteúdo de todas as páginas", "\n\n".join(parts)
    if kind == "math":
        return "fórmula StarMath atual", doc.Formula
    if kind == "base":
        return "esquema do banco de dados", base_schema(doc)
    return "", ""


# ---------------------------------------------------------------- escrita
def set_cell(cell, value):
    v = value.strip() if isinstance(value, str) else value
    if isinstance(v, str):
        if v.startswith("=") and len(v) > 1:
            cell.setFormula(v)
            return
        if re.fullmatch(r"-?\d+(\.\d+)?", v) and not re.fullmatch(r"-?0\d+", v):
            cell.setValue(float(v))
            return
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})*,\d+|-?\d+,\d+", v):
            cell.setValue(float(v.replace(".", "").replace(",", ".")))
            return
    cell.setString(v if isinstance(v, str) else str(v))


def calc_anchor(doc):
    """Célula superior esquerda da seleção atual (folha, coluna, linha)."""
    ranges = calc_ranges(doc)
    if ranges:
        a = ranges[0].getRangeAddress()
        return doc.Sheets.getByIndex(a.Sheet), a.StartColumn, a.StartRow
    return doc.getCurrentController().getActiveSheet(), 0, 0


def write_table(sheet, col, row, rows, bold_header=True):
    for r, values in enumerate(rows):
        for c, v in enumerate(values):
            set_cell(sheet.getCellByPosition(col + c, row + r), v)
    if rows and bold_header:
        width = max(len(x) for x in rows)
        hdr = sheet.getCellRangeByPosition(col, row, col + width - 1, row)
        hdr.CharWeight = 150.0
    if rows:
        width = max(len(x) for x in rows)
        cols = sheet.getColumns()
        for c in range(col, col + width):
            cols.getByIndex(c).OptimalWidth = True


def area_is_empty(sheet, col, row, width, height):
    rng = sheet.getCellRangeByPosition(col, row, col + max(width, 1) - 1, row + max(height, 1) - 1)
    for line in rng.getDataArray():
        for v in line:
            if v != "":
                return False
    return True


def insert_text(doc, kind, text):
    """Insere texto gerado na posição atual de cada tipo de documento."""
    if kind == "writer":
        ctrl = doc.getCurrentController()
        vc = ctrl.getViewCursor()
        xtext = vc.getText()
        cur = xtext.createTextCursorByRange(vc.getEnd())
        had_selection = bool(vc.getString())
        insert_markdown(xtext, cur, text, styles=True, first_break=had_selection)
        return True
    if kind == "calc":
        sheet, col, row = calc_anchor(doc)
        lines = [l for l in strip_markdown(text).split("\n")]
        if "\t" in text:
            rows = [l.split("\t") for l in lines if l.strip()]
            write_table(sheet, col, row, rows, bold_header=False)
        elif len(lines) == 1:
            set_cell(sheet.getCellByPosition(col, row), lines[0])
        else:
            for i, l in enumerate(lines):
                sheet.getCellByPosition(col, row + i).setString(l)
        return True
    if kind in ("impress", "draw"):
        targets = shape_targets(doc)
        if targets:
            targets[-1].insert_after(text)
            return True
        page = doc.getCurrentController().getCurrentPage()
        shape = doc.createInstance("com.sun.star.drawing.TextShape")
        w, h = page.Width, page.Height
        shape.setPosition(uno.createUnoStruct("com.sun.star.awt.Point", int(w * 0.1), int(h * 0.15)))
        shape.setSize(uno.createUnoStruct("com.sun.star.awt.Size", int(w * 0.8), int(h * 0.6)))
        page.add(shape)
        try:
            shape.TextAutoGrowHeight = True
        except Exception:
            pass
        xtext = shape.getText()
        insert_markdown(xtext, xtext.createTextCursor(), text, styles=False)
        return True
    if kind == "math":
        doc.Formula = text.strip()
        return True
    return False


# ---------------------------------------------------------------- Impress
def _placeholders(page):
    title = body = sub = None
    for i in range(page.getCount()):
        sh = page.getByIndex(i)
        t = sh.ShapeType
        if t == "com.sun.star.presentation.TitleTextShape" and title is None:
            title = sh
        elif t == "com.sun.star.presentation.OutlinerShape" and body is None:
            body = sh
        elif t == "com.sun.star.presentation.SubtitleShape" and sub is None:
            sub = sh
    return title, body, sub


def _add_shape(doc, page, service, x, y, w, h):
    sh = doc.createInstance(service)
    page.add(sh)
    sh.setPosition(uno.createUnoStruct("com.sun.star.awt.Point", int(x), int(y)))
    sh.setSize(uno.createUnoStruct("com.sun.star.awt.Size", int(w), int(h)))
    return sh


def set_notes(doc, page, notes):
    np = page.getNotesPage()
    target = None
    for i in range(np.getCount()):
        sh = np.getByIndex(i)
        if sh.ShapeType == "com.sun.star.presentation.NotesShape":
            target = sh
            break
    if target is None:
        target = _add_shape(doc, np, "com.sun.star.presentation.NotesShape",
                            np.Width * 0.1, np.Height * 0.5, np.Width * 0.8, np.Height * 0.4)
    target.setString(notes)


def build_slides(doc, slides):
    pages = doc.getDrawPages()
    reuse_first = pages.getCount() == 1 and not page_text(pages.getByIndex(0))
    created = 0
    for i, s in enumerate(slides):
        if i == 0 and reuse_first:
            page = pages.getByIndex(0)
        else:
            page = pages.insertNewByIndex(pages.getCount() - 1)
        is_cover = i == 0 and s.get("tipo") == "capa"
        page.Layout = 0 if is_cover else 1  # AUTOLAYOUT_TITLE / AUTOLAYOUT_ENUM
        title, body, sub = _placeholders(page)
        W, H = page.Width, page.Height
        if title is None:
            title = _add_shape(doc, page, "com.sun.star.presentation.TitleTextShape", W * .05, H * .04, W * .9, H * .17)
        title.setString(str(s.get("titulo", "")).strip())
        bullets = [str(b).strip() for b in (s.get("topicos") or []) if str(b).strip()]
        if is_cover:
            if sub is None:
                sub = _add_shape(doc, page, "com.sun.star.presentation.SubtitleShape", W * .1, H * .55, W * .8, H * .25)
            sub.setString(s.get("subtitulo") or "\n".join(bullets))
        else:
            if body is None:
                body = _add_shape(doc, page, "com.sun.star.presentation.OutlinerShape", W * .05, H * .24, W * .9, H * .68)
            body.setString("\n".join(bullets))
        if s.get("notas"):
            set_notes(doc, page, str(s["notas"]))
        created += 1
    return created
