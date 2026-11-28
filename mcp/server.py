"""MCP do Painel Caju (somente leitura).

Toda consulta roda com o login da própria pessoa, então o RLS do Supabase decide
o que ela vê (equipe não enxerga financeiro nem contratos; ver seção 10 do SQL).

Dois modos, escolhidos pelas variáveis de ambiente (veja .env.example):
- HTTP (publicado): defina CAJU_MCP_BASE_URL. Cada pessoa faz login pelo OAuth do Supabase.
- Local (stdio): defina CAJU_EMAIL e CAJU_SENHA. Roda no seu computador com o seu login.
"""

import functools
import os
from datetime import date, datetime, timezone

import anthropic
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_access_token
from postgrest import APIError, AsyncPostgrestClient, SyncPostgrestClient
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_ANON_KEY = os.environ["SUPABASE_ANON_KEY"]
BASE_URL = os.environ.get("CAJU_MCP_BASE_URL")

auth = None
if BASE_URL:
    from fastmcp.server.auth.providers.supabase import SupabaseProvider

    auth = SupabaseProvider(
        project_url=SUPABASE_URL,
        base_url=BASE_URL,
        algorithm=os.environ.get("SUPABASE_JWT_ALG", "ES256"),
    )

mcp = FastMCP("Painel Caju", auth=auth)

_local = None  # cliente Supabase logado no modo stdio (renova o token sozinho)


def _token() -> str:
    access = get_access_token()
    if access:
        return access.token
    if BASE_URL:
        raise PermissionError("Faça login para usar o MCP do Painel Caju.")
    global _local
    if _local is None:
        from supabase import create_client

        _local = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)
        _local.auth.sign_in_with_password(
            {"email": os.environ["CAJU_EMAIL"], "password": os.environ["CAJU_SENHA"]}
        )
    return _local.auth.get_session().access_token


def _db() -> SyncPostgrestClient:
    return SyncPostgrestClient(
        f"{SUPABASE_URL}/rest/v1",
        headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {_token()}"},
    )


def _month_range(mes: str | None) -> tuple[str, str]:
    """'2026-11' -> ('2026-11-01', '2026-12-01'). Sem mês = mês atual."""
    first = date.fromisoformat((mes or date.today().strftime("%Y-%m")) + "-01")
    nxt = date(first.year + first.month // 12, first.month % 12 + 1, 1)
    return first.isoformat(), nxt.isoformat()


@mcp.tool
def listar_clientes() -> list[dict]:
    """Lista os clientes da agência com contato e pasta do Drive."""
    return (
        _db().from_("clients")
        .select("id,name,contact,contact_email,contact_phone,drive_folder_url")
        .order("name").execute().data
    )


@mcp.tool
def listar_conteudos(status: str | None = None, mes: str | None = None, cliente_id: str | None = None) -> list[dict]:
    """Lista posts de conteúdo.

    status: idea, production, review, approved, scheduled ou published.
    mes: 'AAAA-MM' para filtrar pela data de publicação.
    """
    q = _db().from_("content_posts").select(
        "id,title,format,status,publish_at,published_at,client_feedback,client_decided_at,clients(name)"
    )
    if status:
        q = q.eq("status", status)
    if cliente_id:
        q = q.eq("client_id", cliente_id)
    if mes:
        start, end = _month_range(mes)
        q = q.gte("publish_at", start).lt("publish_at", end)
    return q.order("publish_at").execute().data


@mcp.tool
def listar_tarefas(so_abertas: bool = True) -> list[dict]:
    """Lista as tarefas da equipe."""
    q = _db().from_("team_tasks").select("id,title,notes,owner,due_date,status,done")
    if so_abertas:
        q = q.eq("done", False)
    return q.order("due_date").execute().data


@mcp.tool
def listar_leads(status: str | None = None) -> list[dict]:
    """Lista os leads da captação. status: new, contacted, qualified, won ou lost."""
    q = _db().from_("leads").select("id,name,contact,source,next_step,status,created_at")
    if status:
        q = q.eq("status", status)
    return q.order("created_at", desc=True).execute().data


@mcp.tool
def aniversariantes(mes: int | None = None) -> list[dict]:
    """Aniversariantes do mês (1-12). Sem mês = mês atual."""
    m = mes or date.today().month
    rows = _db().from_("birthdays").select("name,birthday,kind").execute().data
    return sorted((r for r in rows if int(r["birthday"][5:7]) == m), key=lambda r: r["birthday"][8:10])


@mcp.tool
def financeiro_mes(mes: str | None = None) -> dict:
    """Lançamentos do mês ('AAAA-MM') com totais. Só administradores têm acesso."""
    start, end = _month_range(mes)
    rows = (
        _db().from_("finance_entries")
        .select("kind,title,category,amount,due_date,paid_at,clients(name)")
        .gte("due_date", start).lt("due_date", end).order("due_date").execute().data
    )
    total = lambda kind, paid: round(sum(float(r["amount"]) for r in rows if r["kind"] == kind and bool(r["paid_at"]) == paid), 2)
    return {
        "mes": start[:7],
        "aviso": None if rows else "Nenhum lançamento, ou seu usuário não tem acesso ao financeiro.",
        "receitas_recebidas": total("income", True),
        "receitas_a_receber": total("income", False),
        "despesas_pagas": total("expense", True),
        "despesas_a_pagar": total("expense", False),
        "lancamentos": rows,
    }


@mcp.tool
def contratos_ativos() -> list[dict]:
    """Contratos ativos com valor mensal. Só administradores têm acesso."""
    return (
        _db().from_("client_contracts")
        .select("title,amount,due_day,start_date,end_date,clients(name)")
        .eq("active", True).order("start_date").execute().data
    )


@mcp.tool
def listar_entregas(status: str | None = None, cliente_id: str | None = None) -> list[dict]:
    """Entregas dos clientes. status: pending, ready ou done."""
    q = _db().from_("deliveries").select("id,title,type,due,publication_date,owner,status,done_at,clients(name)")
    if status:
        q = q.eq("status", status)
    if cliente_id:
        q = q.eq("client_id", cliente_id)
    return q.order("due").execute().data


@mcp.tool
def checklist_semana() -> list[dict]:
    """Checklist fixo da semana (weekday 1 = segunda ... 7 = domingo). marcado = feito nesta semana."""
    monday = date.fromordinal(date.today().toordinal() - date.today().weekday()).isoformat()
    rows = _db().from_("team_checklist").select("title,weekday,done_week").order("weekday").order("position").execute().data
    return [{"title": r["title"], "weekday": r["weekday"], "marcado": r["done_week"] == monday} for r in rows]


@mcp.tool
def recorrencias_financeiras() -> list[dict]:
    """Receitas e despesas recorrentes ativas (projeção mensal). Só administradores têm acesso."""
    return (
        _db().from_("finance_recurring")
        .select("kind,title,category,amount,day_of_month,start_date,end_date,clients(name)")
        .eq("active", True).order("day_of_month").execute().data
    )


@mcp.tool
def resumo_cliente(nome: str) -> list[dict]:
    """Busca clientes pelo nome (parte do nome serve) com entregas e conteúdos de cada um."""
    return (
        _db().from_("clients")
        .select("id,name,contact,contact_email,contact_phone,drive_folder_url,"
                "deliveries(title,status,due),content_posts(title,status,publish_at)")
        .ilike("name", f"%{nome}%").order("name").limit(5).execute().data
    )


# ---------------------------------------------------------------------------
# Assistente do painel: POST /chat. O navegador manda o token do Supabase; o Claude
# consulta este mesmo servidor MCP com esse token, então o RLS vale igual.
SITE_URL = os.environ.get("CAJU_SITE_URL", "")
SYSTEM = (
    "Você é o assistente interno da Agência Caju, uma agência de marketing. Responda em português, "
    "de forma curta e direta, usando as ferramentas do painel para buscar dados reais. "
    "Nunca invente números. Se uma ferramenta voltar vazia por falta de acesso, diga isso."
)


@mcp.custom_route("/chat", methods=["POST", "OPTIONS"])
async def chat(request: Request) -> Response:
    cors = {
        "Access-Control-Allow-Origin": SITE_URL,
        "Access-Control-Allow-Headers": "authorization, content-type",
        "Access-Control-Allow-Methods": "POST",
        "Vary": "Origin",
    }
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=cors)

    def erro(msg: str, status: int) -> JSONResponse:
        return JSONResponse({"erro": msg}, status_code=status, headers=cors)

    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    try:
        body = await request.json()
    except ValueError:
        body = {}
    mensagem = str(body.get("mensagem") or "").strip()[:4000]
    conversa_id = body.get("conversa_id")
    if not token or not mensagem:
        return erro("Faça login e escreva uma mensagem.", 400)
    if not BASE_URL or not os.environ.get("ANTHROPIC_API_KEY"):
        return erro("Assistente não configurado no servidor.", 503)

    db = AsyncPostgrestClient(
        f"{SUPABASE_URL}/rest/v1", headers={"apikey": SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"}
    )
    # Barra quem não está em allowed_emails antes de gastar com o Claude (token inválido também cai aqui).
    try:
        membro = (await db.rpc("am_i_member", {}).execute()).data
    except APIError:
        membro = False
    if membro is not True:
        return erro("Sem acesso ao painel.", 401)

    mensagens = []
    if conversa_id:
        try:
            rows = (await db.from_("conversas").select("mensagens").eq("id", conversa_id).execute()).data
        except APIError:  # id que não é uuid
            rows = []
        if not rows:
            return erro("Conversa não encontrada.", 404)
        mensagens = rows[0]["mensagens"]
    mensagens.append({"role": "user", "content": mensagem})

    try:
        for _ in range(4):  # pause_turn: o laço de ferramentas do lado da Anthropic pediu para continuar
            resp = await _claude().beta.messages.create(
                model="claude-opus-5-5",
                max_tokens=16000,
                system=f"{SYSTEM} Hoje é {date.today().isoformat()}.",
                messages=mensagens,
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                betas=["mcp-client-2025-11-20", "server-side-fallback-2026-07-01"],
                fallbacks="default",
                mcp_servers=[{"type": "url", "url": f"{BASE_URL.rstrip('/')}/mcp", "name": "caju", "authorization_token": token}],
                tools=[{"type": "mcp_toolset", "mcp_server_name": "caju"}],
            )
            mensagens.append({"role": "assistant", "content": [b.model_dump(mode="json", exclude_none=True) for b in resp.content]})
            if resp.stop_reason != "pause_turn":
                break
    except anthropic.APIError as e:
        return erro(f"O assistente falhou ({type(e).__name__}). Tente de novo.", 502)

    texto = "".join(b.text for b in resp.content if b.type == "text").strip()
    if resp.stop_reason == "refusal" or not texto:
        texto = "Não consegui responder a essa pergunta."

    if conversa_id:
        await db.from_("conversas").update({"mensagens": mensagens, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", conversa_id).execute()
    else:
        conversa_id = (await db.from_("conversas").insert({"titulo": mensagem[:80], "mensagens": mensagens}).execute()).data[0]["id"]
    return JSONResponse({"conversa_id": conversa_id, "resposta": texto}, headers=cors)


@functools.cache
def _claude() -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic()  # criado na 1ª conversa: sem ANTHROPIC_API_KEY o MCP sobe igual


if __name__ == "__main__":
    if BASE_URL:
        mcp.run(transport="http", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))
    else:
        mcp.run()
