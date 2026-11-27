"""Rotas do fluxo crítico: pedidos e pagamentos."""

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.deps import Paginacao, pagina, paginacao, usuario_atual
from app.api.routers.contas import erros
from app.application import pagamento_service, pedido_service
from app.application.pedido_service import NovoPedido
from app.domain.enums import CanalPedido, StatusPedido
from app.infrastructure.db.base import get_db
from app.infrastructure.db.models import Usuario
from app.infrastructure.gateways.pagamento_mock import obter_gateway

pedidos = APIRouter(prefix="/pedidos", tags=["Pedidos"])
pagamentos = APIRouter(prefix="/pagamentos", tags=["Pagamentos (mock)"])


@pedidos.post("", response_model=s.PedidoOut, status_code=201, responses=erros(401, 403, 404, 409, 422),
              summary="Realizar pedido (valida cardápio e estoque da unidade e calcula o total)")
def criar_pedido(
    body: s.PedidoIn,
    response: Response,
    idempotency_key: str | None = Header(default=None, max_length=60,
                                         description="Evita pedido duplicado em reenvio (ex.: rede instável no totem)."),
    eu: Usuario = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    dados = NovoPedido(unidade_id=body.unidade_id, canal_pedido=body.canal_pedido,
                       itens=[(i.produto_id, i.quantidade) for i in body.itens], forma_pagamento=body.forma_pagamento,
                       cliente_id=body.cliente_id, codigo_cupom=body.codigo_cupom,
                       pontos_resgatar=body.pontos_resgatar, observacao=body.observacao)
    pedido, criado = pedido_service.criar(db, eu, dados, idempotency_key)
    if not criado:
        response.status_code = 200  # reenvio idempotente: devolve o pedido já existente
    return pedido


@pedidos.get("", response_model=s.Pagina[s.PedidoOut], responses=erros(401, 403, 422),
             summary="Listar pedidos (filtros por canal, status e unidade)")
def listar_pedidos(
    canal_pedido: CanalPedido | None = Query(None, alias="canalPedido"),
    status: StatusPedido | None = None,
    unidade_id: int | None = Query(None, alias="unidadeId"),
    p: Paginacao = Depends(paginacao),
    eu: Usuario = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    itens, total = pedido_service.listar(db, eu, p.page, p.limit, canal_pedido, status, unidade_id)
    return pagina(itens, total, p)


@pedidos.get("/{pedido_id}", response_model=s.PedidoOut, responses=erros(401, 404),
             summary="Acompanhar pedido (status, itens e pagamentos)")
def obter_pedido(pedido_id: int, eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return pedido_service.obter(db, eu, pedido_id)


@pedidos.patch("/{pedido_id}/status", response_model=s.PedidoOut, responses=erros(401, 403, 404, 409, 422),
               summary="Avançar status: EM_PREPARO/PRONTO (cozinha) e ENTREGUE (atendente)")
def mudar_status(pedido_id: int, body: s.StatusIn, eu: Usuario = Depends(usuario_atual),
                 db: Session = Depends(get_db)):
    return pedido_service.mudar_status(db, eu, pedido_id, body.status)


@pedidos.post("/{pedido_id}/cancelar", response_model=s.PedidoOut, responses=erros(401, 403, 404, 409, 422),
              summary="Cancelar pedido (devolve estoque e pontos; pedido pago exige gerente e motivo)")
def cancelar(pedido_id: int, body: s.CancelamentoIn, eu: Usuario = Depends(usuario_atual),
             db: Session = Depends(get_db)):
    return pedido_service.cancelar(db, eu, pedido_id, body.motivo)


MENSAGENS = {
    "APROVADO": "Pagamento aprovado. Pedido enviado para a cozinha.",
    "RECUSADO": "Pagamento recusado. Tente outra forma de pagamento.",
    "PENDENTE": "Pagamento em processamento. A confirmação chegará pelo gateway.",
}


@pagamentos.post("", response_model=s.PagamentoResultadoOut, status_code=201,
                 responses=erros(401, 403, 404, 409, 422, 503),
                 summary="Solicitar pagamento ao gateway externo (simulado)")
def solicitar_pagamento(body: s.PagamentoIn, eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    pagamento = pagamento_service.solicitar(db, eu, body.pedido_id, body.token_pagamento, obter_gateway())
    pedido = pagamento.pedido
    mensagem = MENSAGENS[pagamento.status.value]
    if pedido.status == StatusPedido.CANCELADO:
        mensagem = "Pagamento recusado pela 3ª vez. O pedido foi cancelado e os itens voltaram ao estoque."
    return s.PagamentoResultadoOut(pagamento=pagamento, pedido_id=pedido.id, status_pedido=pedido.status,
                                   mensagem=mensagem)


@pagamentos.get("/{pagamento_id}", response_model=s.PagamentoOut, responses=erros(401, 404),
                summary="Consultar pagamento")
def obter_pagamento(pagamento_id: int, eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return pagamento_service.obter(db, eu, pagamento_id)


@pagamentos.post("/webhook", responses=erros(401, 404, 422),
                 summary="Callback do gateway (assinatura HMAC-SHA256 no header X-Assinatura)",
                 openapi_extra={"requestBody": {"content": {"application/json": {
                     "schema": s.WebhookIn.model_json_schema(by_alias=True)}}}})
async def webhook(request: Request, x_assinatura: str | None = Header(default=None),
                  db: Session = Depends(get_db)):
    corpo = await request.body()  # assinatura é calculada sobre os bytes exatos recebidos
    pagamento, processado = pagamento_service.processar_webhook(db, corpo, x_assinatura)
    return {"pagamentoId": pagamento.id, "status": pagamento.status, "statusPedido": pagamento.pedido.status,
            "processado": processado}
