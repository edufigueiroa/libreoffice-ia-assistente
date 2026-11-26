#!/usr/bin/env python3
"""Gera Addons.xcu e ícones e empacota a extensão em dist/IA-Assistente.oxt.

Uso:  python3 build.py
"""
import math
import os
import re
import struct
import subprocess
import zipfile
import zlib
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
SERVICE = "service:br.ia.assistente.Job?"
REPO = "edufigueiroa/libreoffice-ia-assistente"
EXT_ID = "br.ia.assistente.libreoffice"
with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as _f:
    VERSION = _f.read().strip()

W = "com.sun.star.text.TextDocument"
C = "com.sun.star.sheet.SpreadsheetDocument"
I = "com.sun.star.presentation.PresentationDocument"
D = "com.sun.star.drawing.DrawingDocument"
M = "com.sun.star.formula.FormulaProperties"
B = "com.sun.star.sdb.OfficeDatabaseDocument"
TEXT = ",".join((W, C, I, D))
SEP = None

# (comando, rótulo, contexto, submenu)
MENU = [
    ("agente", "~Agente IA (editar o documento)...", "", None),
    ("chat", "~Chat com IA (barra lateral)", "", None),
    ("chatjanela", "Chat em ~janela flutuante...", "", None),
    SEP,
    ("instrucao", "~Editar seleção com instrução...", TEXT, None),
    ("melhorar", "~Melhorar texto", TEXT, None),
    ("corrigir", "C~orrigir gramática e ortografia", TEXT, None),
    ("traduzir", "~Traduzir...", TEXT, None),
    ("resumir", "~Resumir", TEXT, None),
    ("continuar", "Continuar escre~vendo", ",".join((W, I, D)), None),
    (None, "Rees~crever", TEXT, [
        ("simplificar", "Simplificar", TEXT),
        ("encurtar", "Encurtar", TEXT),
        ("expandir", "Expandir", TEXT),
        ("formal", "Tom formal", TEXT),
        ("informal", "Tom informal", TEXT),
        ("topicos", "Converter em tópicos", TEXT),
    ]),
    ("explicar", "E~xplicar", TEXT + "," + M, None),
    ("revisar", "Re~visão crítica", TEXT, None),
    ("gerar", "~Gerar conteúdo...", TEXT, None),
    SEP,
    ("formula", "Gerar ~fórmula da planilha...", C, None),
    ("tabela", "Gerar t~abela...", C, None),
    ("analisar", "Ana~lisar dados...", C, None),
    ("preencher", "Aplicar instrução às ~células (por linha)...", C, None),
    ("slides", "Gerar a~presentação...", I, None),
    ("notas", "Gerar ~notas do slide atual", I, None),
    ("math", "Gerar ~fórmula matemática...", M, None),
    ("sql", "Gerar consulta ~SQL...", B, None),
    SEP,
    ("config", "Confi~gurações...", "", None),
    ("atualizar", "~Atualizar extensão...", "", None),
    ("sobre", "So~bre / Ajuda", "", None),
]

TOOLBAR = [
    ("agente", "Agente IA (editar o documento)", "", "bolt"),
    ("chat", "Chat com IA", "", "chat"),
    ("instrucao", "Editar seleção com instrução", TEXT, "pencil"),
    ("melhorar", "Melhorar texto", TEXT, "wand"),
    ("config", "Configurações da IA", "", "gear"),
]
ICONS = {"agente": "bolt", "chat": "chat", "instrucao": "pencil", "melhorar": "wand", "config": "gear"}


# ---------------------------------------------------------------- Addons.xcu
def prop(name, value):
    return ('<prop oor:name="%s" oor:type="xs:string"><value>%s</value></prop>' % (name, escape(value)))


def item(node, cmd, title, context, sub=None):
    url = "private:separator" if cmd == "-" else (SERVICE + cmd if cmd else "")
    x = ['<node oor:name="%s" oor:op="replace">' % node, prop("URL", url)]
    if cmd != "-":
        x += [prop("Title", title), prop("Target", "_self"), prop("Context", context)]
    if sub:
        x.append('<node oor:name="Submenu">')
        for i, (c, t, ctx) in enumerate(sub):
            x.append(item("s%02d" % i, c, t, ctx))
        x.append("</node>")
    x.append("</node>")
    return "\n".join(x)


def addons_xcu():
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<oor:component-data xmlns:oor="http://openoffice.org/2001/registry" '
           'xmlns:xs="http://www.w3.org/2001/XMLSchema" oor:name="Addons" oor:package="org.openoffice.Office">',
           '<node oor:name="AddonUI">',
           '<node oor:name="OfficeMenuBar">',
           '<node oor:name="br.ia.assistente.menu" oor:op="replace">',
           prop("Title", "~IA"), prop("Target", "_self"),
           '<node oor:name="Submenu">']
    for i, entry in enumerate(MENU):
        if entry is SEP:
            out.append(item("m%02d" % i, "-", "", ""))
        else:
            cmd, title, ctx, sub = entry
            out.append(item("m%02d" % i, cmd, title, ctx, sub))
    out += ["</node>", "</node>", "</node>"]
    out += ['<node oor:name="OfficeToolBar">', '<node oor:name="br.ia.assistente.toolbar" oor:op="replace">']
    for i, (cmd, title, ctx, _icon) in enumerate(TOOLBAR):
        out.append(item("t%02d" % i, cmd, title, ctx))
    out += ["</node>", "</node>"]
    out.append('<node oor:name="Images">')
    for cmd, icon in ICONS.items():
        out += ['<node oor:name="br.ia.assistente.img.%s" oor:op="replace">' % cmd,
                prop("URL", SERVICE + cmd),
                '<node oor:name="UserDefinedImages">',
                prop("ImageSmallURL", "%%origin%%/icons/%s_16.png" % icon),
                prop("ImageBigURL", "%%origin%%/icons/%s_26.png" % icon),
                "</node>", "</node>"]
    out += ["</node>", "</node>", "</oor:component-data>"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- ícones (PNG gerado sem dependências)
def png(path, size, pixels):
    raw = b"".join(b"\x00" + bytes(pixels[y * size * 4:(y + 1) * size * 4]) for y in range(size))

    def chunk(t, data):
        c = struct.pack(">I", len(data)) + t + data
        return c + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def star(x, y, cx, cy, r):
    ax, ay = abs(x - cx) / r, abs(y - cy) / r
    return math.sqrt(ax) + math.sqrt(ay) <= 1.0


def in_poly(x, y, pts):
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


BOLT = [(.58, .12), (.26, .56), (.47, .56), (.40, .88), (.74, .42), (.53, .42), (.62, .12)]

GLYPHS = {
    "bolt": lambda x, y: in_poly(x, y, BOLT),
    "chat": lambda x, y: star(x, y, .45, .55, .36) or star(x, y, .76, .25, .15),
    "wand": lambda x, y: seg_dist(x, y, .22, .80, .60, .42) < .075 or star(x, y, .72, .28, .24),
    "pencil": lambda x, y: (seg_dist(x, y, .30, .70, .74, .26) < .10) or (seg_dist(x, y, .22, .78, .30, .70) < .05),
    "gear": lambda x, y: (lambda r, a: (.13 < r < .27) or (.13 < r < .36 and math.cos(8 * a) > .3))(
        math.hypot(x - .5, y - .5), math.atan2(y - .5, x - .5)),
}


def icon(path, size, glyph):
    px = []
    ss = 4
    rad = .22
    for j in range(size):
        for i in range(size):
            bg = fg = 0
            for sj in range(ss):
                for si in range(ss):
                    x, y = (i + (si + .5) / ss) / size, (j + (sj + .5) / ss) / size
                    qx, qy = max(abs(x - .5) - (.5 - rad), 0), max(abs(y - .5) - (.5 - rad), 0)
                    if math.hypot(qx, qy) <= rad:
                        bg += 1
                        if GLYPHS[glyph](x, y):
                            fg += 1
            t = (i + j) / (2.0 * size)
            r = int(124 + (249 - 124) * t)
            g = int(58 + (115 - 58) * t)
            b = int(237 + (22 - 237) * t)
            k = fg / (bg or 1)
            px += [int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k), int(255 * bg / ss / ss)]
    png(path, size, px)


SIDEBAR_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:component-data xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
    oor:name="Sidebar" oor:package="org.openoffice.Office.UI">
 <node oor:name="Content">
  <node oor:name="DeckList">
   <node oor:name="IAAssistenteDeck" oor:op="replace">
    <prop oor:name="Title" oor:type="xs:string"><value>IA Assistente</value></prop>
    <prop oor:name="Id" oor:type="xs:string"><value>IAAssistenteDeck</value></prop>
    <prop oor:name="IconURL" oor:type="xs:string"><value>%origin%/icons/chat_26.png</value></prop>
    <prop oor:name="HighContrastIconURL" oor:type="xs:string"><value>%origin%/icons/chat_26.png</value></prop>
    <prop oor:name="ContextList"><value oor:separator=";">any, any, visible ;</value></prop>
    <prop oor:name="OrderIndex" oor:type="xs:int"><value>50</value></prop>
   </node>
  </node>
  <node oor:name="PanelList">
   <node oor:name="IAAssistenteChatPanel" oor:op="replace">
    <prop oor:name="Title" oor:type="xs:string"><value>Chat e Agente IA</value></prop>
    <prop oor:name="Id" oor:type="xs:string"><value>IAAssistenteChatPanel</value></prop>
    <prop oor:name="DeckId" oor:type="xs:string"><value>IAAssistenteDeck</value></prop>
    <prop oor:name="ContextList"><value oor:separator=";">any, any, visible ;</value></prop>
    <prop oor:name="ImplementationURL" oor:type="xs:string"><value>private:resource/toolpanel/IAAssistentePanelFactory/ChatPanel</value></prop>
    <prop oor:name="OrderIndex" oor:type="xs:int"><value>100</value></prop>
    <prop oor:name="TitleBarIsOptional" oor:type="xs:boolean"><value>true</value></prop>
   </node>
  </node>
 </node>
</oor:component-data>
"""

FACTORIES_XCU = """<?xml version="1.0" encoding="UTF-8"?>
<oor:component-data xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
    oor:name="Factories" oor:package="org.openoffice.Office.UI">
 <node oor:name="Registered">
  <node oor:name="UIElementFactories">
   <node oor:name="br.ia.assistente.PanelFactory" oor:op="replace">
    <prop oor:name="Type"><value>toolpanel</value></prop>
    <prop oor:name="Name"><value>IAAssistentePanelFactory</value></prop>
    <prop oor:name="Module"><value/></prop>
    <prop oor:name="FactoryImplementation"><value>br.ia.assistente.PanelFactory</value></prop>
   </node>
  </node>
 </node>
</oor:component-data>
"""


UPDATE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<description xmlns="http://openoffice.org/extensions/update/2006"
             xmlns:d="http://openoffice.org/extensions/description/2006"
             xmlns:xlink="http://www.w3.org/1999/xlink">
  <identifier value="{ext_id}"/>
  <version value="{version}"/>
  <update-download>
    <src xlink:href="https://github.com/{repo}/releases/download/v{version}/IA-Assistente.oxt"/>
  </update-download>
  <release-notes>
    <src xlink:href="https://github.com/{repo}/releases/tag/v{version}" lang="pt-BR"/>
  </release-notes>
</description>
"""


def git_commit():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def write_metadata():
    # versão no description.xml
    p = os.path.join(SRC, "description.xml")
    with open(p, encoding="utf-8") as f:
        s = f.read()
    s = re.sub(r'<version value="[^"]*"/>', '<version value="%s"/>' % VERSION, s, count=1)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)
    # informações de build lidas pelo atualizador (REPO_DIR só vale se for um clone git)
    is_clone = os.path.isdir(os.path.join(ROOT, ".git")) and not os.environ.get("GITHUB_ACTIONS")
    with open(os.path.join(SRC, "pythonpath", "ia_lib", "build_info.py"), "w", encoding="utf-8") as f:
        f.write("# Gerado por build.py - não editar\n")
        f.write("VERSION = %r\nREPO = %r\nCOMMIT = %r\nREPO_DIR = %r\n"
                % (VERSION, REPO, git_commit(), ROOT if is_clone else ""))
    with open(os.path.join(ROOT, "update.xml"), "w", encoding="utf-8") as f:
        f.write(UPDATE_XML.format(ext_id=EXT_ID, version=VERSION, repo=REPO))


def build():
    write_metadata()
    icons_dir = os.path.join(SRC, "icons")
    os.makedirs(icons_dir, exist_ok=True)
    for g in GLYPHS:
        for s in (16, 26):
            icon(os.path.join(icons_dir, "%s_%d.png" % (g, s)), s, g)
    icon(os.path.join(icons_dir, "logo.png"), 64, "chat")
    with open(os.path.join(SRC, "Addons.xcu"), "w", encoding="utf-8") as f:
        f.write(addons_xcu())
    with open(os.path.join(SRC, "Sidebar.xcu"), "w", encoding="utf-8") as f:
        f.write(SIDEBAR_XCU)
    with open(os.path.join(SRC, "Factories.xcu"), "w", encoding="utf-8") as f:
        f.write(FACTORIES_XCU)

    os.makedirs(DIST, exist_ok=True)
    oxt = os.path.join(DIST, "IA-Assistente.oxt")
    with zipfile.ZipFile(oxt, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(SRC):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fn in sorted(files):
                if fn.endswith(".pyc"):
                    continue
                full = os.path.join(base, fn)
                z.write(full, os.path.relpath(full, SRC))
    print("Gerado: %s (versão %s)" % (oxt, VERSION))


if __name__ == "__main__":
    build()
