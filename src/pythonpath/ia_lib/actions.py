"""Comandos do menu IA para todos os aplicativos."""
import datetime
import json

from . import ai_client, config, docs, ui

MAX_CHARS_WARN = 400_000

PLAIN_RULES = ("Responda SOMENTE com o texto resultante: sem introduções, comentários, explicações, "
               "aspas ou blocos de código. Preserve as quebras de parágrafo.")

# chave: (rótulo, modo, instrução). modo: replace | insert_after | show
TEXT_ACTIONS = {
    "instrucao": ("Editar com instrução", "replace", None),
    "melhorar": ("Melhorar texto", "replace",
                 "Melhore a redação do texto: mais claro, fluido e bem escrito, mantendo o sentido, o tom e o idioma original."),
    "corrigir": ("Corrigir gramática", "replace",
                 "Corrija ortografia, gramática, concordância e pontuação. Não altere estilo, sentido nem idioma. "
                 "Se não houver erros, devolva o texto exatamente igual."),
    "traduzir": ("Traduzir", "replace",
                 "Traduza o texto para {lang} com naturalidade, preservando nomes próprios e a estrutura de parágrafos."),
    "simplificar": ("Simplificar", "replace",
                    "Reescreva o texto em linguagem simples e acessível, com frases curtas, mantendo o idioma original."),
    "formal": ("Tom formal", "replace",
               "Reescreva o texto em tom formal e profissional, mantendo o sentido e o idioma original."),
    "informal": ("Tom informal", "replace",
                 "Reescreva o texto em tom leve, amigável e informal, mantendo o sentido e o idioma original."),
    "expandir": ("Expandir", "replace",
                 "Expanda o texto desenvolvendo as ideias com mais detalhes, exemplos e explicações, mantendo o tom e o idioma."),
    "encurtar": ("Encurtar", "replace",
                 "Reescreva o texto de forma mais concisa (cerca de metade do tamanho), sem perder informações essenciais."),
    "resumir": ("Resumir", "insert_after",
                "Escreva um resumo conciso do texto, destacando os pontos principais."),
    "topicos": ("Converter em tópicos", "replace",
                "Transforme o texto numa lista de tópicos objetiva, um tópico por linha iniciando com '- '."),
    "continuar": ("Continuar escrevendo", "insert_after",
                  "Continue escrevendo a partir de onde o texto termina, mantendo estilo, tom e idioma. "
                  "Responda apenas com a continuação, sem repetir o texto original."),
    "explicar": ("Explicar", "show", "Explique o conteúdo de forma clara e didática."),
    "revisar": ("Revisão crítica", "show",
                "Faça uma revisão crítica: aponte problemas de clareza, coerência, argumentação, gramática e estilo, "
                "com sugestões concretas de melhoria (cite os trechos)."),
}


# ---------------------------------------------------------------- utilidades
def log(ctx, text):
    try:
        with open(config.log_path(ctx), "a", encoding="utf-8") as f:
            f.write("[%s]\n%s\n" % (datetime.datetime.now().isoformat(timespec="seconds"), text))
    except Exception:
        pass


def system_prompt(cfg, kind, extra=""):
    s = ("Você é o IA Assistente, integrado ao LibreOffice %s. Ajude o usuário em qualquer tarefa de escrita, "
         "análise, dados, fórmulas, apresentações e bancos de dados. Responda em %s, a menos que o usuário peça "
         "outro idioma ou a tarefa exija manter o idioma do texto original. Seja preciso e direto."
         % (docs.APP_NAMES.get(kind, ""), cfg.get("language") or "português do Brasil"))
    if cfg.get("custom_instructions"):
        s += "\n\nInstruções do usuário:\n" + cfg["custom_instructions"]
    if extra:
        s += "\n\n" + extra
    return s


def check_size(ctx, text):
    if len(text) > MAX_CHARS_WARN:
        if not ui.confirm(ctx, "O conteúdo tem %d caracteres e pode exceder o limite do modelo ou custar caro.\n"
                               "Enviar mesmo assim?" % len(text)):
            raise ui.Cancelled()


def _ai(ctx, cfg, system, prompt, msg=None, max_tokens=None):
    return ui.run_with_progress(ctx, msg or "%s está trabalhando..." % config.provider_name(cfg),
                                lambda: ai_client.ask(cfg, system, prompt, max_tokens))


def _need_doc(ctx, kinds=None):
    doc = docs.current_doc(ctx)
    kind = docs.doc_kind(doc)
    if kind is None or (kinds and kind not in kinds):
        ui.msgbox(ctx, "Abra um documento %s para usar este comando."
                  % ("do " + "/".join(k.capitalize() for k in kinds) if kinds else "do LibreOffice"))
        raise ui.Cancelled()
    return doc, kind


# ---------------------------------------------------------------- ações de texto (todos os apps)
def transform_many(ctx, cfg, kind, instruction, texts):
    """Aplica a mesma instrução a vários textos com poucas chamadas (lotes em JSON)."""
    system = system_prompt(cfg, kind)
    results = []
    batch, size = [], 0
    batches = []
    for t in texts:
        if batch and (len(batch) >= 40 or size + len(t) > 30_000):
            batches.append(batch)
            batch, size = [], 0
        batch.append(t)
        size += len(t)
    if batch:
        batches.append(batch)

    def run():
        out = []
        for b in batches:
            prompt = ("Instrução: %s\n\nA seguir há um array JSON com %d textos. Aplique a instrução a CADA item, "
                      "de forma independente. Responda SOMENTE com um array JSON de %d strings, na mesma ordem, "
                      "sem Markdown.\n\n%s" % (instruction, len(b), len(b), json.dumps(b, ensure_ascii=False)))
            data = ai_client.extract_json(ai_client.ask(cfg, system, prompt))
            if isinstance(data, dict):
                data = next((v for v in data.values() if isinstance(v, list)), None)
            if not isinstance(data, list) or len(data) != len(b):
                # fallback: um a um
                data = [ai_client.ask(cfg, system, "%s %s\n\n<texto>\n%s\n</texto>" % (instruction, PLAIN_RULES, t))
                        for t in b]
            out.extend(str(x) for x in data)
        return out
    results = ui.run_with_progress(ctx, "Processando %d itens com %s..." % (len(texts), config.provider_name(cfg)), run)
    return results


def text_action(ctx, key):
    label, mode, instruction = TEXT_ACTIONS[key]
    doc, kind = _need_doc(ctx, ("writer", "calc", "impress", "draw", "math"))
    cfg = config.load(ctx)

    if key == "instrucao":
        instruction = ui.input_dialog(ctx, "Editar com instrução",
                                      "O que a IA deve fazer com o texto selecionado?\n"
                                      "Ex.: \"transforme em e-mail educado\", \"deixe mais persuasivo\"")
    elif key == "traduzir":
        lang = ui.input_dialog(ctx, "Traduzir", "Traduzir para qual idioma?", "inglês", multiline=False)
        instruction = instruction.format(lang=lang)

    targets = docs.selection_targets(doc, kind)
    whole_doc = False
    if not targets:
        if kind == "writer":
            if mode == "replace" and not ui.confirm(
                    ctx, "Nenhum texto selecionado.\nAplicar \"%s\" ao documento inteiro?\n"
                         "(A formatação interna do texto pode ser simplificada; use Desfazer se necessário.)" % label):
                raise ui.Cancelled()
            targets = [docs.TextTarget(doc.getText())]
            whole_doc = True
        elif mode == "show":
            desc, text = docs.document_context(doc, kind, prefer_selection=False)
            if not text.strip():
                ui.msgbox(ctx, "Não há conteúdo para analisar.")
                return
            targets = None
        else:
            what = {"calc": "células com texto", "impress": "caixas de texto", "draw": "formas com texto",
                    "math": "uma fórmula"}.get(kind, "um texto")
            ui.msgbox(ctx, "Selecione %s antes de usar \"%s\"." % (what, label))
            return

    if mode == "show":
        if targets is None:
            pass  # text já definido acima
        elif kind == "calc":
            desc, text = docs.document_context(doc, kind)
        else:
            text = "\n\n".join(t.text for t in targets)
        check_size(ctx, text)
        prompt = "%s\n\n<conteudo>\n%s\n</conteudo>" % (instruction, text)
        answer = _ai(ctx, cfg, system_prompt(cfg, kind), prompt)
        act, edited = ui.result_dialog(ctx, label, answer, [("insert", "Inserir no documento")])
        if act == "insert":
            with docs.UndoGroup(doc, "IA: " + label):
                docs.insert_text(doc, kind, edited)
        return

    texts = [t.text for t in targets]
    check_size(ctx, "".join(texts))
    markdown_ok = kind == "writer" and mode == "insert_after"
    rules = ("Você pode usar Markdown simples (# títulos, - listas, **negrito**)." if markdown_ok
             else "Não use Markdown. " + PLAIN_RULES)
    if mode == "insert_after" and kind == "calc":
        out = [t.out_cell() for t in targets]
        if any(c.getString() for c in out) and not ui.confirm(
                ctx, "As células à direita da seleção, onde o resultado será escrito, não estão vazias.\nSobrescrever?"):
            raise ui.Cancelled()

    if len(targets) == 1:
        prompt = "%s %s\n\n<texto>\n%s\n</texto>" % (instruction, rules, texts[0])
        results = [_ai(ctx, cfg, system_prompt(cfg, kind), prompt)]
    else:
        results = transform_many(ctx, cfg, kind, instruction + " " + rules, texts)

    with docs.UndoGroup(doc, "IA: " + label):
        for t, r in zip(targets, results):
            if mode == "replace":
                t.replace(r)
            else:
                t.insert_after(r)
    if whole_doc and mode == "replace":
        ui.msgbox(ctx, "Concluído. Use Editar > Desfazer (Ctrl+Z) se quiser voltar ao texto original.")


def generate_text(ctx):
    doc, kind = _need_doc(ctx, ("writer", "calc", "impress", "draw"))
    cfg = config.load(ctx)
    request = ui.input_dialog(ctx, "Gerar conteúdo com IA",
                              "O que você quer que a IA escreva?\nEx.: \"um ofício solicitando...\", "
                              "\"introdução sobre energia solar\", \"5 ideias de títulos\"")
    targets = docs.selection_targets(doc, kind)
    ref = "\n\n".join(t.text for t in targets) if targets else ""
    rules = ("Use Markdown simples (# títulos, - listas, **negrito**) quando ajudar a estrutura. " + PLAIN_RULES
             if kind == "writer" else "Não use Markdown. " + PLAIN_RULES)
    prompt = "Pedido: %s\n\n%s" % (request, rules)
    if ref:
        prompt += "\n\nTexto de referência selecionado pelo usuário:\n<referencia>\n%s\n</referencia>" % ref
    answer = _ai(ctx, cfg, system_prompt(cfg, kind), prompt)
    with docs.UndoGroup(doc, "IA: gerar conteúdo"):
        docs.insert_text(doc, kind, answer)


# ---------------------------------------------------------------- Calc
FORMULA_RULES = ("Use nomes de funções em INGLÊS (SUM, IF, VLOOKUP, XLOOKUP, SUMIFS...) e ponto e vírgula (;) como "
                 "separador de argumentos, ponto como separador decimal, referências no estilo A1.")


def calc_formula(ctx):
    doc, kind = _need_doc(ctx, ("calc",))
    cfg = config.load(ctx)
    sheet, col, row = docs.calc_anchor(doc)
    target = sheet.getCellByPosition(col, row)
    tname = target.AbsoluteName.split(".")[-1].replace("$", "")
    request = ui.input_dialog(ctx, "Gerar fórmula",
                              "Descreva o cálculo. A fórmula será colocada na célula %s.\n"
                              "Ex.: \"soma da coluna C quando a coluna A for 'Pago'\"" % tname)
    used = docs.used_range(sheet)
    sample = docs.range_tsv(used)
    lines = sample.split("\n")
    if len(lines) > 60:
        sample = "\n".join(lines[:60]) + "\n... (%d linhas no total)" % len(lines)
    prompt = ("Planilha '%s'. Área usada: %s. Célula destino: %s.\nAmostra dos dados (TAB entre colunas; a 1ª linha "
              "da área usada costuma ser o cabeçalho):\n%s\n\nPedido: %s\n\n%s\nResponda SOMENTE com JSON: "
              "{\"formula\": \"=...\", \"explicacao\": \"explicação curta em %s\"}"
              % (sheet.Name, used.AbsoluteName, tname, sample, request, FORMULA_RULES, cfg["language"]))
    data = ai_client.extract_json(_ai(ctx, cfg, system_prompt(cfg, kind), prompt))
    formula = str(data.get("formula", "")).strip()
    if not formula.startswith("="):
        formula = "=" + formula
    act, edited = ui.result_dialog(ctx, "Fórmula gerada",
                                   "%s\n\n%s" % (formula, data.get("explicacao", "")),
                                   [("insert", "Inserir em %s" % tname)])
    if act != "insert":
        return
    formula = edited.strip().split("\n")[0].strip()
    with docs.UndoGroup(doc, "IA: fórmula"):
        target.setFormula(formula)
        if target.getError() != 0 and "," in formula:
            target.setFormula(_commas_to_semicolons(formula))


def _commas_to_semicolons(f):
    out, quoted = [], False
    for ch in f:
        if ch == '"':
            quoted = not quoted
        out.append(";" if ch == "," and not quoted else ch)
    return "".join(out)


def calc_analyze(ctx):
    doc, kind = _need_doc(ctx, ("calc",))
    cfg = config.load(ctx)
    desc, data = docs.document_context(doc, kind)
    if not data.strip():
        ui.msgbox(ctx, "Não há dados para analisar.")
        return
    question = ui.input_dialog(ctx, "Analisar dados",
                               "O que você quer saber sobre os dados (%s)?" % desc,
                               "Faça uma análise: principais totais e médias, tendências, destaques, anomalias "
                               "e recomendações.")
    check_size(ctx, data)
    prompt = "Dados — %s:\n<dados>\n%s\n</dados>\n\nPergunta: %s" % (desc, data, question)
    answer = _ai(ctx, cfg, system_prompt(cfg, kind), prompt)
    act, edited = ui.result_dialog(ctx, "Análise dos dados", answer, [("sheet", "Inserir em nova planilha")])
    if act == "sheet":
        sheets = doc.Sheets
        name, n = "Análise IA", 1
        while sheets.hasByName(name):
            n += 1
            name = "Análise IA %d" % n
        sheets.insertNewByName(name, sheets.getCount())
        sh = sheets.getByName(name)
        for i, line in enumerate(docs.strip_markdown(edited).split("\n")):
            sh.getCellByPosition(0, i).setString(line)
        doc.getCurrentController().setActiveSheet(sh)


def calc_fill(ctx):
    doc, kind = _need_doc(ctx, ("calc",))
    cfg = config.load(ctx)
    ranges = docs.calc_ranges(doc)
    if not ranges:
        ui.msgbox(ctx, "Selecione as células de entrada.")
        return
    rng = ranges[0]
    a = rng.getRangeAddress()
    sheet = doc.Sheets.getByIndex(a.Sheet)
    out_col = a.EndColumn + 1
    rows = rng.getDataArray()
    inputs = [" | ".join(docs._fmt(v) for v in r if v != "") for r in rows]
    idx = [i for i, t in enumerate(inputs) if t.strip()]
    if not idx:
        ui.msgbox(ctx, "A seleção está vazia.")
        return
    instruction = ui.input_dialog(
        ctx, "Aplicar instrução às células",
        "Para cada LINHA selecionada (%d linhas), o resultado vai para a coluna à direita.\n"
        "Ex.: \"classifique o sentimento\", \"extraia o e-mail\", \"traduza para inglês\"" % len(idx))
    if not docs.area_is_empty(sheet, out_col, a.StartRow, 1, len(rows)) and not ui.confirm(
            ctx, "A coluna de saída à direita da seleção não está vazia. Sobrescrever?"):
        raise ui.Cancelled()
    results = transform_many(ctx, cfg, kind, instruction + " Responda de forma curta, adequada para uma célula. "
                             "Não use Markdown.", [inputs[i] for i in idx])
    with docs.UndoGroup(doc, "IA: aplicar instrução"):
        for i, r in zip(idx, results):
            docs.set_cell(sheet.getCellByPosition(out_col, a.StartRow + i), docs.strip_markdown(r))


def calc_table(ctx):
    doc, kind = _need_doc(ctx, ("calc",))
    cfg = config.load(ctx)
    sheet, col, row = docs.calc_anchor(doc)
    request = ui.input_dialog(ctx, "Gerar tabela",
                              "Descreva a tabela que deseja criar a partir da célula selecionada.\n"
                              "Ex.: \"orçamento mensal doméstico com categorias e valores\"")
    prompt = ("Pedido: %s\n\nResponda SOMENTE com JSON: {\"linhas\": [[\"Cabeçalho1\", \"Cabeçalho2\"], [\"valor\", 123]]}. "
              "A primeira linha é o cabeçalho. Números como números JSON. Se usar fórmulas, escreva-as como strings "
              "iniciando com '=' e %s A tabela começará na célula %s (coluna %d, linha %d, base 1)."
              % (request, FORMULA_RULES, sheet.getCellByPosition(col, row).AbsoluteName, col + 1, row + 1))
    data = ai_client.extract_json(_ai(ctx, cfg, system_prompt(cfg, kind), prompt))
    rows = data.get("linhas") if isinstance(data, dict) else data
    if not rows or not isinstance(rows, list):
        raise ai_client.AIError("A IA não devolveu uma tabela.")
    rows = [r if isinstance(r, list) else [r] for r in rows]
    width = max(len(r) for r in rows)
    if not docs.area_is_empty(sheet, col, row, width, len(rows)) and not ui.confirm(
            ctx, "A área de destino (%d x %d células) não está vazia. Sobrescrever?" % (len(rows), width)):
        raise ui.Cancelled()
    with docs.UndoGroup(doc, "IA: gerar tabela"):
        docs.write_table(sheet, col, row, [[v if isinstance(v, str) else (v if v is not None else "") for v in r]
                                           for r in rows])


# ---------------------------------------------------------------- Impress
def impress_generate(ctx):
    doc, kind = _need_doc(ctx, ("impress",))
    cfg = config.load(ctx)
    d = ui.Dialog(ctx, "Gerar apresentação com IA", 280, 170)
    d.label("l1", 8, 6, 264, 20, "Tema e orientações (público, objetivo, pontos obrigatórios).\n"
                                 "Você também pode colar aqui um texto-base para virar slides.", MultiLine=True)
    d.add("Edit", "topic", 8, 28, 264, 90, MultiLine=True, VScroll=True)
    d.label("l2", 8, 126, 90, 10, "Número de slides:")
    d.add("NumericField", "n", 100, 124, 40, 14, Value=8.0, DecimalAccuracy=0, ValueMin=1.0, ValueMax=40.0, Spin=True)
    d.add("CheckBox", "notes", 150, 126, 122, 10, Label="Gerar notas do apresentador", State=1)
    d.add("Button", "ok", 148, 150, 60, 14, Label="Gerar", PushButtonType=ui.BTN_OK, DefaultButton=True)
    d.add("Button", "cancel", 212, 150, 60, 14, Label="Cancelar", PushButtonType=ui.BTN_CANCEL)
    try:
        if d.execute() != 1:
            raise ui.Cancelled()
        topic = d.text("topic").strip()
        n = int(d.get("n").Value or 8)
        notes = d.get("notes").State == 1
    finally:
        d.dispose()
    if not topic:
        raise ui.Cancelled()
    prompt = ("Crie uma apresentação com exatamente %d slides sobre:\n%s\n\nResponda SOMENTE com JSON no formato "
              "{\"slides\": [{\"tipo\": \"capa\"|\"conteudo\", \"titulo\": \"...\", \"subtitulo\": \"(só na capa)\", "
              "\"topicos\": [\"3 a 6 tópicos curtos\"]%s}]}. O primeiro slide é a capa. Tópicos objetivos, "
              "sem Markdown." % (n, topic, ", \"notas\": \"roteiro de fala do apresentador\"" if notes else ""))
    data = ai_client.extract_json(_ai(ctx, cfg, system_prompt(cfg, kind), prompt,
                                      "%s está criando os slides..." % config.provider_name(cfg)))
    slides = data.get("slides") if isinstance(data, dict) else data
    if not slides:
        raise ai_client.AIError("A IA não devolveu slides.")
    with docs.UndoGroup(doc, "IA: gerar apresentação"):
        count = docs.build_slides(doc, slides)
    ui.msgbox(ctx, "%d slides criados. Dica: aplique um modelo em Slide > Alterar modelo de slide." % count)


def impress_notes(ctx):
    doc, kind = _need_doc(ctx, ("impress",))
    cfg = config.load(ctx)
    page = doc.getCurrentController().getCurrentPage()
    text = docs.page_text(page)
    if not text:
        ui.msgbox(ctx, "O slide atual não tem texto.")
        return
    prompt = ("Escreva as notas do apresentador (roteiro de fala natural, 80 a 150 palavras) para o slide abaixo. "
              + PLAIN_RULES + "\n\n<slide>\n%s\n</slide>" % text)
    notes = _ai(ctx, cfg, system_prompt(cfg, kind), prompt)
    with docs.UndoGroup(doc, "IA: notas"):
        docs.set_notes(doc, page, notes)
    ui.msgbox(ctx, "Notas adicionadas ao slide atual (veja em Exibir > Notas).")


# ---------------------------------------------------------------- Math
def math_formula(ctx):
    doc, kind = _need_doc(ctx, ("math",))
    cfg = config.load(ctx)
    request = ui.input_dialog(ctx, "Gerar fórmula (Math)",
                              "Descreva a fórmula. Ex.: \"fórmula de Bhaskara\", \"integral de 0 a infinito de e^-x²\"")
    current = doc.Formula.strip()
    prompt = ("Pedido: %s\n%sResponda SOMENTE com o código na linguagem StarMath do LibreOffice Math "
              "(ex.: x = {-b +- sqrt{b^2 - 4ac}} over {2a}), sem explicações e sem blocos de código."
              % (request, ("Fórmula atual (modifique se o pedido se referir a ela): %s\n" % current) if current else ""))
    answer = _ai(ctx, cfg, system_prompt(cfg, kind), prompt).strip().strip("`").strip()
    doc.Formula = answer


# ---------------------------------------------------------------- Base
def base_sql(ctx):
    doc, kind = _need_doc(ctx, ("base",))
    cfg = config.load(ctx)
    request = ui.input_dialog(ctx, "Gerar consulta SQL",
                              "Descreva a consulta. Ex.: \"total de vendas por cliente em 2025, do maior para o menor\"")
    schema = docs.base_schema(doc)
    url = ""
    try:
        url = doc.DataSource.URL
    except Exception:
        pass
    prompt = ("Banco de dados do LibreOffice Base (%s).\nEsquema (tabela(coluna tipo, ...)):\n%s\n\nPedido: %s\n\n"
              "Escreva a consulta SQL compatível com esse banco (use aspas duplas em nomes de tabelas/colunas). "
              "Depois uma explicação curta." % (url or "motor desconhecido", schema or "(não disponível)", request))
    answer = _ai(ctx, cfg, system_prompt(cfg, kind), prompt)
    ui.result_dialog(ctx, "SQL gerado", answer + "\n\nDica: cole em Consultas > Criar consulta no modo SQL.")


# ---------------------------------------------------------------- outros
def _version():
    from . import updater
    return updater.current_version()


def about(ctx):
    cfg = config.load(ctx)
    p, key, model, url = config.active(cfg)
    ui.msgbox(ctx,
              "IA Assistente %s para LibreOffice\n"
              "https://github.com/edufigueiroa/libreoffice-ia-assistente\n\n" % _version() +
              "Provedor: %s\nModelo: %s\nChave configurada: %s\n\n"
              "Writer/Calc/Impress/Draw: selecione um texto e use o menu IA.\n"
              "Calc: fórmulas, análise, tabelas e instruções por linha.\n"
              "Impress: gera apresentações completas e notas.\n"
              "Math: fórmulas a partir de descrição. Base: gera SQL.\n"
              "Chat: janela que fica aberta ao lado do documento.\n"
              "Agente: a IA edita o documento, cria e roda macros executando código.\n\n"
              "Todas as alterações podem ser desfeitas com Ctrl+Z.\n"
              "Configuração: %s\nLog de erros: %s"
              % (config.PROVIDER_LABELS[config.PROVIDERS.index(p)], model or "padrão da conta",
                 "não usa (login da assinatura)" if p in config.CLI_PROVIDERS else ("sim" if key else "NÃO"),
                 config.config_path(ctx), config.log_path(ctx)))


def diag(ctx):
    """Diagnóstico (log). Com IA_ASSISTENTE_TESTE definido, envia um pedido de teste ao painel."""
    import os
    from . import sidebar
    log(ctx, "DIAG paineis=%d estados=%d" % (len(sidebar.PANELS), len(sidebar._STATES)))
    prompt = os.environ.get("IA_ASSISTENTE_TESTE")
    if prompt and sidebar.PANELS:
        p = sidebar.PANELS[-1]
        p.m("input").Text = prompt
        p.send()


def dispatch(ctx, command):
    from . import chat, settings, sidebar, updater
    command = (command or "").strip()
    if command in TEXT_ACTIONS:
        return text_action(ctx, command)
    handlers = {
        "chat": lambda c: sidebar.open_sidebar(c, False) or chat.open_chat(c, False),
        "agente": lambda c: sidebar.open_sidebar(c, True) or chat.open_chat(c, True),
        "chatjanela": lambda c: chat.open_chat(c, None),
        "diag": diag,
        "atualizar": updater.run_update_command,
        "gerar": generate_text,
        "formula": calc_formula,
        "analisar": calc_analyze,
        "preencher": calc_fill,
        "tabela": calc_table,
        "slides": impress_generate,
        "notas": impress_notes,
        "math": math_formula,
        "sql": base_sql,
        "config": settings.open_settings,
        "sobre": about,
    }
    fn = handlers.get(command)
    if fn is None:
        ui.msgbox(ctx, "Comando desconhecido: %s" % command)
        return
    try:
        fn(ctx)
    except ui.Cancelled:
        pass
    except (ai_client.AIError, updater.UpdateError) as e:
        ui.error(ctx, e)
