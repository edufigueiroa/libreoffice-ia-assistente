# Arquitetura

## Visão geral

```
LibreOffice
 ├─ menu IA / barra de ferramentas ──► service:br.ia.assistente.Job?<comando>
 │                                       └─ ia_assistente.py (XJobExecutor) ─► ia_lib.actions.dispatch()
 ├─ barra lateral (deck IAAssistenteDeck) ─► br.ia.assistente.PanelFactory (XUIElementFactory)
 │                                       └─ ia_lib.sidebar.ChatPanel (XToolPanel + XSidebarPanel)
 └─ Gerenciador de extensões ──► update.xml (raw.githubusercontent) ─► GitHub Release (.oxt)

ia_lib.ai_client.chat()
 ├─ claude_cli  ─► `claude -p --output-format json --tools "" ...`  (assinatura Claude)
 ├─ codex_cli   ─► `codex exec --sandbox read-only -`                (assinatura ChatGPT)
 ├─ anthropic   ─► POST /v1/messages                                 (chave de API)
 └─ openai/compat ─► POST /chat/completions                          (chave ou servidor local)
```

## Arquivos

| Arquivo | Função |
|---|---|
| `VERSION` | versão única; o `build.py` propaga para `description.xml`, `build_info.py` e `update.xml` |
| `build.py` | gera os ícones PNG, `Addons.xcu` (menu e barra de ferramentas), `Sidebar.xcu`, `Factories.xcu`, `build_info.py` e `update.xml`, e empacota `dist/IA-Assistente.oxt` |
| `release.sh` | atualiza a versão, faz commit, cria a tag e envia; o GitHub Actions publica a Release |
| `update.xml` | manifesto de atualização lido pelo Gerenciador de extensões |
| `src/description.xml` | metadados da extensão (id `br.ia.assistente.libreoffice`, `update-information`) |
| `src/ia_assistente.py` | componentes UNO: `br.ia.assistente.Job` e `br.ia.assistente.PanelFactory` |
| `src/pythonpath/ia_lib/actions.py` | comandos do menu e prompts |
| `src/pythonpath/ia_lib/agent.py` | Modo Agente: retrato do documento, prompt do agente, `Runtime` (exec ao vivo, macros, `dispatch`, `mostrar`) |
| `src/pythonpath/ia_lib/sidebar.py` | painel lateral assíncrono (thread da IA + `AsyncCallback` para voltar ao thread principal) |
| `src/pythonpath/ia_lib/chat.py` | chat em janela flutuante (alternativa e fallback para o Base) |
| `src/pythonpath/ia_lib/ai_client.py` | HTTP (urllib) para APIs e despacho para as CLIs |
| `src/pythonpath/ia_lib/cli.py` | integração com Claude Code e Codex: PATH, login, erros |
| `src/pythonpath/ia_lib/docs.py` | leitura e escrita em Writer, Calc, Impress, Draw, Math e Base; Markdown para formatação |
| `src/pythonpath/ia_lib/ui.py` | diálogos UNO criados em tempo de execução; progresso em thread |
| `src/pythonpath/ia_lib/settings.py` | diálogo de configurações |
| `src/pythonpath/ia_lib/updater.py` | atualização via git ou GitHub Releases + verificação diária |
| `src/pythonpath/ia_lib/config.py` | `ia_assistente.json` no perfil do usuário |

Os arquivos `src/*.xcu`, `src/icons/` e `src/pythonpath/ia_lib/build_info.py` são **gerados** pelo `build.py` e não vão para o git.

## Modo Agente em detalhe

1. `agent.snapshot()` descreve o documento: até 120 elementos no Writer; planilhas, áreas usadas e as primeiras 40×20 células da planilha ativa no Calc; formas por página no Impress e no Draw.
2. O prompt `agent.SYSTEM` define as variáveis do ambiente de execução (`doc`, `controller`, `pv`, `dispatch`, `mostrar`, macros…) e traz dicas da API UNO.
3. A resposta é dividida em explicação e um bloco ```python```.
4. Depois da aprovação, `Runtime.execute()` roda o código no **thread principal**, dentro de um `UndoGroup`, com `sys.settrace` chamando `Toolkit.reschedule()` a cada 50 ms. É isso que faz a tela se redesenhar durante a execução.
5. `print()` e o traceback voltam para a IA como a próxima mensagem do usuário. O ciclo para quando a IA responde sem código, quando a execução não imprime nada ou no limite de 6 passos.

## Adicionar um comando

1. Crie a função em `actions.py` (`def meu_comando(ctx): ...`).
2. Registre em `dispatch()`: `"meucomando": meu_comando`.
3. Acrescente em `MENU` no `build.py`: `("meucomando", "Meu comando...", CONTEXTO, None)`.
   Em `CONTEXTO` vão os serviços dos documentos (`W`, `C`, `I`, `D`, `M`, `B`), separados por vírgula; vazio vale para todos.
4. `python3 build.py && unopkg add -f dist/IA-Assistente.oxt` e reinicie o LibreOffice.

## Testes

Os testes de integração rodam num **perfil isolado**, sem tocar no seu perfil do LibreOffice:
```bash
P=/tmp/lo-teste
unopkg add -f -env:UserInstallation=file://$P dist/IA-Assistente.oxt
soffice -env:UserInstallation=file://$P --headless --norestore "--accept=socket,host=localhost,port=2099;urp;" &
# conecte-se com python3 + uno e chame ia_lib.docs / agent.Runtime, ou crie o painel com
# smgr.createInstanceWithContext("br.ia.assistente.PanelFactory", ctx).createUIElement(...)
```
O comando `service:br.ia.assistente.Job?diag` grava no log quantos painéis estão abertos. Com a variável
`IA_ASSISTENTE_TESTE="pedido"` definida no ambiente do soffice, ele também envia esse pedido ao painel.

## Publicar uma versão

```bash
./release.sh 1.2.0
```
O script grava `VERSION`, roda `build.py` (que atualiza `update.xml`), faz o commit "Versão 1.2.0", cria a tag `v1.2.0` e envia.
O workflow `.github/workflows/release.yml` gera o `.oxt` e cria a Release com o arquivo anexado e as notas do `CHANGELOG.md`.
Instalações existentes encontram a versão nova pelo menu **IA > Atualizar extensão**, pelo aviso diário no painel
ou pelo Gerenciador de extensões.
