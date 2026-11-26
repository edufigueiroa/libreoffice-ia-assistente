# Changelog

## 1.1.0 - 2026-11-26
- **Barra lateral**: o chat virou um deck próprio (ícone ✦), que se expande e se recolhe, com uma conversa por documento.
- **Modo Agente**: a IA altera o documento executando código Python-UNO, com aprovação no painel
  (Aprovar, Editar e Recusar), execução **ao vivo** na tela, correção automática de erros e Ctrl+Z por passo.
- O agente cria e roda macros Basic (no documento ou em Minhas macros) e Python.
- **Assinaturas sem chave de API**: provedores "Claude (Pro/Max)" via Claude Code e "ChatGPT (Plus/Pro)" via Codex CLI,
  com botão **Fazer login...**.
- Botão **Obter chave...** nas configurações dos provedores por API.
- **Atualização**: o comando IA > Atualizar extensão usa `git pull` ou GitHub Releases; há verificação diária e suporte
  ao Gerenciador de extensões (`update.xml`).

## 1.0.0 - 2026-11-26
- Primeira versão: menu IA em Writer, Calc, Impress, Draw, Math e Base; chat; comandos de texto; fórmulas, tabelas,
  análise e "aplicar instrução às células" no Calc; geração de apresentações; SQL; Claude, OpenAI e servidores compatíveis.
