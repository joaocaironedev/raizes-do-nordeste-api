"""Ponto de entrada da API Raízes do Nordeste."""

import logging
import time
import uuid

from fastapi import FastAPI, Request

from app.api.errors import registrar_handlers
from app.api.routers import catalogo, contas, gestao, pedidos
from app.core.config import get_settings
from app.infrastructure.auditoria import ip_atual, request_id_atual

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("raizes.http")

DESCRICAO = """
API back-end da rede de lanchonetes **Raízes do Nordeste**, atendendo App, Totem, Balcão, Pick-up e Web.

**Como testar no Swagger**
1. `POST /auth/login` com um usuário do seed (ex.: `cliente@raizes.com` / `Cliente@123`).
2. Clique em **Authorize** e cole o `accessToken`.
3. Fluxo principal: `POST /pedidos` → `POST /pagamentos` → `PATCH /pedidos/{id}/status`.

Tokens do gateway simulado: `tok_aprovado`, `tok_recusado`, `tok_pendente`, `tok_indisponivel`.

Todas as falhas seguem o mesmo formato: `error`, `message`, `details`, `timestamp`, `path`, `requestId`.
"""

app = FastAPI(
    title=get_settings().app_nome,
    version="1.0.0",
    description=DESCRICAO,
    contact={"name": "Projeto Multidisciplinar - Trilha Back-end"},
)
registrar_handlers(app)


@app.middleware("http")
async def contexto_da_requisicao(request: Request, call_next):
    """Gera/propaga o X-Request-ID e registra um log por requisição (sem dados pessoais nem corpo)."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    token_rid = request_id_atual.set(request_id)
    token_ip = ip_atual.set(request.client.host if request.client else None)
    inicio = time.perf_counter()
    try:
        resposta = await call_next(request)
    finally:
        request_id_atual.reset(token_rid)
        ip_atual.reset(token_ip)
    duracao = (time.perf_counter() - inicio) * 1000
    resposta.headers["X-Request-ID"] = request_id
    log.info("%s %s -> %s (%.1f ms) rid=%s", request.method, request.url.path, resposta.status_code, duracao, request_id)
    return resposta


for router in (
    contas.auth, contas.usuarios, catalogo.unidades, catalogo.produtos, gestao.estoque, pedidos.pedidos,
    pedidos.pagamentos, contas.fidelidade, catalogo.campanhas, gestao.gestao, gestao.saude,
):
    app.include_router(router)
