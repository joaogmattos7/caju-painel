# MCP do Painel Caju

Servidor [FastMCP](https://gofastmcp.com) que deixa o Claude **consultar** o painel (somente leitura):
clientes, conteúdos, tarefas, leads, aniversariantes, financeiro do mês e contratos ativos.

Cada pessoa usa **o próprio login do painel**. O servidor nunca usa a chave `service_role`:
quem decide o que cada um vê é o RLS do Supabase. Depois da seção 10 do `supabase.sql`,
só `role = 'admin'` vê financeiro e contratos (no painel e no MCP).

## 1. Banco
Rode a **seção 10** de `../supabase.sql` no SQL Editor, trocando o e-mail do `update` pelo do admin.

## 2. Testar no seu computador (stdio)
```sh
cd mcp
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt   # Windows
cp .env.example .env    # preencha SUPABASE_URL, SUPABASE_ANON_KEY, CAJU_EMAIL, CAJU_SENHA
claude mcp add caju --env-file .env -- .venv/Scripts/python server.py
```
Se a sua versão do Claude Code não aceitar `--env-file`, passe cada variável com `-e NOME=valor`.

## 3. Publicar (Streamable HTTP, para a equipe)
1. **Supabase → Authentication → OAuth Server**: ative o servidor OAuth, ative o *registro dinâmico de clientes*
   e defina o *Authorization path* como `/autorizar.html` (a página já está neste repositório).
2. **Supabase → Authentication → JWT Keys**: use chaves assimétricas (ES256 ou RS256). Com a chave legada
   HS256 o servidor não consegue validar o login.
3. Em `../autorizar.html`, preencha `SUPABASE_URL` e `SUPABASE_ANON_KEY` (os mesmos do `index.html`) e publique o site.
4. **FastMCP Cloud** (fastmcp.cloud): conecte o repositório, entrypoint `mcp/server.py:mcp`, e configure as
   variáveis `SUPABASE_URL`, `SUPABASE_ANON_KEY` e `CAJU_MCP_BASE_URL` (a URL que o FastMCP Cloud der ao projeto).
   Deixe a autenticação do próprio FastMCP Cloud desligada: quem autentica é o Supabase.
5. Cada pessoa adiciona a URL `.../mcp` no Claude (claude.ai → Conectores, ou `claude mcp add --transport http caju <url>`)
   e faz login com o e-mail e a senha do painel.

Para tirar o acesso de alguém: remova o e-mail de `allowed_emails`, como no painel.

## 4. Assistente dentro do painel
A tela **Assistente** do painel conversa com o Claude pela rota `POST /chat` deste servidor. O Claude
consulta as tools deste mesmo MCP com o token de quem está logado, então o RLS vale igual (equipe não vê financeiro).
O histórico fica na tabela `conversas` (seção 11 do SQL): cada pessoa só vê as próprias conversas.

1. Rode a **seção 11** de `../supabase.sql`.
2. No FastMCP Cloud, adicione `ANTHROPIC_API_KEY` e `CAJU_SITE_URL` (a URL do painel, para o CORS).
3. Em `../index.html`, preencha `ASSISTENTE_URL` com a URL do servidor **sem** `/mcp`.
   Se o servidor não estiver em `*.fastmcp.app`, libere o domínio no `connect-src` de `../_headers`.

Custo: cada mensagem é uma chamada ao Claude Opus 5.5 que reenvia a conversa inteira (com cache). Para conversas
longas, clique em *Nova conversa*.

## Teste
```sh
.venv/Scripts/python test_server.py
```
