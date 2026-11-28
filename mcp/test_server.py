import asyncio, os
os.environ.setdefault("SUPABASE_URL", "https://exemplo.supabase.co")
os.environ.setdefault("SUPABASE_ANON_KEY", "anon")
import server
from fastmcp import Client
from starlette.testclient import TestClient

assert server._month_range("2026-11") == ("2026-11-01", "2026-12-01")
assert server._month_range("2026-12") == ("2026-12-01", "2027-01-01")

async def main():
    async with Client(server.mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert names == {"listar_clientes", "listar_conteudos", "listar_tarefas", "listar_leads",
                     "aniversariantes", "financeiro_mes", "contratos_ativos", "listar_entregas",
                     "checklist_semana", "recorrencias_financeiras", "resumo_cliente"}, names
asyncio.run(main())

# /chat: recusa sem token ou sem mensagem antes de tocar no banco ou no Claude
http = TestClient(server.mcp.http_app())
assert http.options("/chat").status_code == 204
assert http.post("/chat", json={"mensagem": "oi"}).status_code == 400
assert http.post("/chat", json={}, headers={"Authorization": "Bearer x"}).status_code == 400
print("ok")
