# IA Assistente para LibreOffice (Claude / ChatGPT)

Extensão que coloca o **Claude** e o **ChatGPT** dentro do LibreOffice: **Writer, Calc, Impress, Draw, Math e Base**.

- **Chat na barra lateral**, que se expande e se recolhe, com uma conversa separada para cada documento.
- **Modo Agente**: a IA altera o documento (edita, insere, apaga, formata, cria tabelas, gráficos e slides, cria e roda macros).
  Ela propõe o código, **você aprova** e as mudanças aparecem **ao vivo** na tela. Um Ctrl+Z desfaz cada passo.
- **Usa a sua assinatura**: Claude Pro/Max e ChatGPT Plus/Pro **sem chave de API e sem pagar créditos**.
  Também aceita chaves de API e modelos locais (Ollama, LM Studio, OpenRouter, Groq…).
- Comandos prontos: melhorar, corrigir, traduzir, resumir e reescrever texto; gerar fórmulas e tabelas;
  analisar dados; criar apresentações com notas; gerar SQL e fórmulas do Math.
- **Atualiza sozinha** pelo GitHub (ou via `git pull`).

> A interface está em português do Brasil. Não há dependências: a extensão usa só o Python que já vem com o LibreOffice.

---

## Sumário
- [Instalação](#instalação)
- [Conectar a IA](#conectar-a-ia)
- [Barra lateral e Modo Agente](#barra-lateral-e-modo-agente)
- [Comandos do menu IA](#comandos-do-menu-ia)
- [Atualização](#atualização)
- [Configurações](#configurações)
- [Privacidade e segurança](#privacidade-e-segurança)
- [Solução de problemas](#solução-de-problemas)
- [Desenvolvimento](#desenvolvimento)

---

## Instalação

### Opção 1: arquivo pronto (recomendado)
1. Baixe o `IA-Assistente.oxt` da [última versão](https://github.com/edufigueiroa/libreoffice-ia-assistente/releases/latest).
2. No LibreOffice, vá em **Ferramentas > Gerenciador de extensões > Adicionar** e escolha o arquivo.
   No terminal, o equivalente é `unopkg add IA-Assistente.oxt`.
3. Reinicie o LibreOffice. O menu **IA** e o ícone ✦ na barra lateral vão aparecer.

### Opção 2: a partir do código (atualiza via git)
```bash
git clone https://github.com/edufigueiroa/libreoffice-ia-assistente.git
cd libreoffice-ia-assistente
python3 build.py                      # gera dist/IA-Assistente.oxt
unopkg add -f dist/IA-Assistente.oxt
```
Com essa instalação, **IA > Atualizar extensão** faz `git pull`, gera o `.oxt` de novo e reinstala.

Requisitos: LibreOffice 7.0 ou mais recente (testado no 26.2) em Linux, Windows ou macOS.

---

## Conectar a IA

Vá em **IA > Configurações** e escolha o provedor:

| Provedor | Custo | Como conectar |
|---|---|---|
| **Claude: minha assinatura Pro/Max** (padrão) | Sem custo extra; entra no limite do seu plano | Instale o [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) e clique em **Fazer login...** |
| **ChatGPT: minha assinatura Plus/Pro** | Sem custo extra; entra no limite do seu plano | Rode `npm install -g @openai/codex` e clique em **Fazer login...** (entre com a conta do ChatGPT) |
| Anthropic Claude: API | Pago por uso | **Obter chave...** abre console.anthropic.com |
| OpenAI ChatGPT: API | Pago por uso | **Obter chave...** abre platform.openai.com |
| Compatível com OpenAI | Grátis quando local | Ollama `http://localhost:11434/v1`, LM Studio `http://localhost:1234/v1`, OpenRouter, Groq… |

Depois clique em **Testar conexão**.

**Como funciona o uso da assinatura:** os sites do Claude e do ChatGPT não deixam outros programas usarem o login
do navegador. O caminho oficial são os programas de linha de comando das duas empresas, que aceitam esse login:
o **Claude Code** (`claude -p`) e o **Codex CLI** (`codex exec`). A extensão roda esses programas no seu
computador, sem ferramentas próprias e sem acesso a arquivos, e eles respondem pela sua conta.
Você faz login uma única vez.

---

## Barra lateral e Modo Agente

Clique no ícone **✦ IA Assistente** na faixa de abas da barra lateral para expandir ou recolher o painel.
Ele também abre por **IA > Agente IA**, pelo botão ⚡ da barra de ferramentas ou por **IA > Chat com IA**.

**Modo Agente** (caixa marcada): peça em linguagem natural, por exemplo:
- "apague a segunda tabela e deixe todos os títulos em azul"
- "crie uma aba Resumo com o total por mês e um gráfico de colunas"
- "crie uma macro que numera as linhas da planilha e rode"
- "adicione 3 slides sobre o projeto, com um retângulo de destaque em cada um"

Como funciona:
1. A IA recebe um **retrato do documento**: parágrafos e estilos, planilhas e células, slides e formas, e a seleção.
2. Ela responde com **código Python-UNO**, que aparece no painel com os botões **Aprovar e executar**, **Editar código** e **Recusar**.
3. Depois de aprovado, o código roda **ao vivo**: a tela é redesenhada durante a execução e a IA usa `mostrar()`
   para rolar até cada parte alterada.
4. A saída e os erros voltam para a IA, que corrige ou continua (até 6 passos), pedindo aprovação a cada passo.
5. **Ctrl+Z** desfaz cada passo. O botão **Parar** interrompe a qualquer momento.

O agente pode salvar e rodar **macros Basic** (no documento ou em Minhas macros) e **macros Python**
(em `Scripts/python` do seu perfil). Macros salvas dentro do documento só ficam guardadas em formatos ODF (.odt/.ods/.odp).

Com o **Modo agente** desmarcado, o painel vira um chat comum: ele pode enviar a seleção ou o documento como contexto,
e o botão **Inserir resposta** coloca a última resposta no documento.

---

## Comandos do menu IA

| Aplicativo | Comandos |
|---|---|
| Todos | Agente IA, Chat (barra lateral ou janela flutuante), Configurações, Atualizar extensão, Sobre |
| Writer, Calc, Impress, Draw | Editar seleção com instrução, Melhorar, Corrigir, Traduzir, Resumir, Continuar escrevendo, Reescrever (simplificar, encurtar, expandir, tom formal ou informal, tópicos), Explicar, Revisão crítica, Gerar conteúdo |
| Calc | Gerar fórmula (lê os cabeçalhos da planilha), Gerar tabela, Analisar dados, **Aplicar instrução às células** (uma linha por vez, com o resultado na coluna à direita) |
| Impress | Gerar apresentação completa (capa, tópicos e notas do apresentador), Gerar notas do slide atual |
| Math | Gerar fórmula StarMath a partir de uma descrição, Explicar |
| Base | Gerar consulta SQL a partir do esquema real do banco |

Sem seleção, os comandos de texto do Writer podem ser aplicados ao documento inteiro (a extensão pede confirmação antes).
No Writer, títulos, listas e **negrito** em Markdown viram formatação de verdade.

---

## Atualização

| Como você instalou | Como atualizar |
|---|---|
| A partir de um clone git | **IA > Atualizar extensão** faz `git pull --ff-only`, roda `build.py` e reinstala |
| Arquivo `.oxt` | **IA > Atualizar extensão** baixa a última versão do GitHub e reinstala |
| Qualquer uma | **Ferramentas > Gerenciador de extensões > Verificar atualizações**, que usa o mecanismo nativo do LibreOffice via `update.xml` |

O painel lateral verifica uma vez por dia se há versão nova e avisa na linha de status.
Depois de atualizar, reinicie o LibreOffice.

---

## Configurações

- **Modelo**: `opus`, `sonnet` ou `haiku` na assinatura Claude; vazio usa o padrão da conta no ChatGPT.
  **Listar modelos** consulta a API.
- **Raciocínio (Claude)**: *Baixo* é rápido e gasta menos; *Alto* serve para tarefas difíceis.
- **Idioma das respostas** e **Instruções personalizadas**: entram em todas as solicitações
  (ex.: "use linguagem jurídica", "padrão ABNT").
- **Agente: executar sem confirmar**: pula a aprovação. Não recomendado.

As configurações ficam em `<perfil do LibreOffice>/user/config/ia_assistente.json` (permissão 600) e os erros
em `ia_assistente.log`, na mesma pasta. O caminho aparece em **IA > Sobre**.

---

## Privacidade e segurança

- O texto selecionado, ou o documento inteiro quando nada está selecionado, é enviado ao provedor escolhido.
  Para documentos sigilosos, use um modelo local (Ollama ou LM Studio).
- No Modo Agente, o código gerado pela IA **roda com as permissões do seu usuário**. Por isso a aprovação vem
  ligada por padrão: leia o código antes de aprovar. Ctrl+Z não desfaz arquivos gravados nem macros salvas.
- Chaves de API, quando usadas, ficam em texto puro no arquivo de configuração. Prefira as variáveis de ambiente
  `ANTHROPIC_API_KEY` e `OPENAI_API_KEY` ou o login por assinatura.

---

## Solução de problemas

| Sintoma | O que fazer |
|---|---|
| O menu IA não aparece | Feche **todas** as janelas do LibreOffice e abra de novo (inclusive o início rápido) |
| "Claude Code não encontrado" | Instale o Claude Code e confira o caminho em Configurações > Programa |
| "Você não está logado" | Configurações > **Fazer login...** ou, no terminal, `claude auth login` / `codex login` |
| "Limite de uso atingido" | O limite do seu plano acabou; espere ele renovar ou troque de provedor |
| A IA altera o lugar errado | Selecione o trecho antes de pedir, ou diga explicitamente onde mexer ("no 3º parágrafo", "na aba Vendas") |
| Outro erro | Veja `ia_assistente.log` (caminho em IA > Sobre) e abra uma [issue](https://github.com/edufigueiroa/libreoffice-ia-assistente/issues) |

---

## Desenvolvimento

Veja [docs/ARQUITETURA.md](docs/ARQUITETURA.md) para a estrutura do código, como adicionar comandos e como publicar versões.

```bash
python3 build.py                       # gera dist/IA-Assistente.oxt
unopkg add -f dist/IA-Assistente.oxt   # instala; reinicie o LibreOffice
./release.sh 1.2.0                     # cria uma versão: VERSION + tag + push (o GitHub Actions publica o .oxt)
```

Licença: [MIT](LICENSE).
