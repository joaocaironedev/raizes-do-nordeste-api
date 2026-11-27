"""Integração (desacoplada) com o serviço externo de pagamento.

O sistema só: solicita a cobrança, recebe a resposta, registra e atualiza o pedido.
Falhas técnicas do gateway têm retentativa com espera crescente; se persistirem, o
pedido continua aguardando pagamento e o cliente recebe 503 (pode tentar de novo).
"""

import hashlib
import hmac
import json
import logging
import time
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application import fidelidade_service, pedido_service
from app.application.portas import GatewayPagamento
from app.core.config import get_settings
from app.domain.enums import Perfil, StatusPagamento, StatusPedido
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos, NaoAutenticado, NaoEncontrado, ServicoExternoIndisponivel
from app.infrastructure import auditoria
from app.infrastructure.db.models import Pagamento, Pedido, Usuario

log = logging.getLogger("raizes.pagamentos")


def _aplicar_resultado(db: Session, pagamento: Pagamento, pedido: Pedido, status: str, codigo: str,
                       mensagem: str, ator_id: int | None) -> None:
    pagamento.codigo_retorno = codigo
    pagamento.mensagem_retorno = mensagem
    if status == "APROVADO":
        pagamento.status = StatusPagamento.APROVADO
        pedido.status = StatusPedido.PAGO
        pontos = fidelidade_service.creditar_por_pedido(db, pedido)
        auditoria.registrar(db, "PAGAMENTO_APROVADO", "pedido", pedido.id, ator_id, pedido.unidade_id,
                            {"pagamentoId": pagamento.id, "valor": str(pagamento.valor), "pontosCreditados": pontos})
    elif status == "RECUSADO":
        pagamento.status = StatusPagamento.RECUSADO
        pedido.tentativas_recusadas += 1
        auditoria.registrar(db, "PAGAMENTO_RECUSADO", "pedido", pedido.id, ator_id, pedido.unidade_id,
                            {"pagamentoId": pagamento.id, "codigo": codigo, "tentativa": pedido.tentativas_recusadas})
        if pedido.tentativas_recusadas >= get_settings().max_tentativas_recusadas:
            pedido_service.efetivar_cancelamento(db, pedido, ator_id, "limite de pagamentos recusados atingido")
        else:
            pedido.status = StatusPedido.PAGAMENTO_RECUSADO
    else:
        pagamento.status = StatusPagamento.PENDENTE


def solicitar(db: Session, ator: Usuario, pedido_id: int, token: str, gateway: GatewayPagamento) -> Pagamento:
    pedido = pedido_service.obter(db, ator, pedido_id)
    if ator.perfil == Perfil.COZINHA:
        raise AcessoNegado("A cozinha não registra pagamentos.")
    if pedido.status == StatusPedido.PAGO or any(p.status == StatusPagamento.APROVADO for p in pedido.pagamentos):
        raise Conflito("Este pedido já foi pago.", codigo="PEDIDO_JA_PAGO")
    if pedido.status not in (StatusPedido.AGUARDANDO_PAGAMENTO, StatusPedido.PAGAMENTO_RECUSADO):
        raise Conflito(f"Pedido com status {pedido.status} não aceita pagamento.", codigo="PEDIDO_NAO_PAGAVEL")
    if any(p.status == StatusPagamento.PENDENTE for p in pedido.pagamentos):
        raise Conflito("Já existe um pagamento aguardando confirmação.", codigo="PAGAMENTO_EM_ANDAMENTO")

    numero = (db.scalar(select(func.count()).select_from(Pagamento).where(Pagamento.pedido_id == pedido.id)) or 0) + 1
    pagamento = Pagamento(pedido_id=pedido.id, valor=pedido.total, forma=pedido.forma_pagamento,
                          status=StatusPagamento.PENDENTE,
                          chave_idempotencia=f"pedido-{pedido.id}-tentativa-{numero}-{uuid.uuid4().hex[:8]}")
    db.add(pagamento)
    db.flush()

    cfg = get_settings()
    resposta, ultimo_erro = None, None
    for tentativa in range(1 + cfg.gateway_retentativas):
        pagamento.chamadas_gateway = tentativa + 1
        try:
            resposta = gateway.cobrar(pagamento.chave_idempotencia, pagamento.valor, pagamento.forma.value, token)
            break
        except (TimeoutError, ConnectionError) as erro:
            ultimo_erro = erro
            log.warning("gateway falhou (pedido=%s tentativa=%s): %s", pedido.id, tentativa + 1, erro)
            if tentativa < cfg.gateway_retentativas:
                time.sleep(0.1 * 2 ** tentativa)  # backoff exponencial curto

    if resposta is None:
        pagamento.status = StatusPagamento.ERRO
        pagamento.mensagem_retorno = str(ultimo_erro)[:200]
        auditoria.registrar(db, "PAGAMENTO_FALHA_TECNICA", "pedido", pedido.id, ator.id, pedido.unidade_id,
                            {"pagamentoId": pagamento.id, "chamadas": pagamento.chamadas_gateway})
        db.commit()
        raise ServicoExternoIndisponivel(
            "O serviço de pagamento está indisponível. O pedido continua reservado; tente novamente.",
            codigo="GATEWAY_INDISPONIVEL",
        )

    pagamento.transacao_externa_id = resposta.transacao_id
    _aplicar_resultado(db, pagamento, pedido, resposta.status, resposta.codigo, resposta.mensagem, ator.id)
    db.commit()
    return pagamento


def assinar(corpo: bytes) -> str:
    return hmac.new(get_settings().webhook_secret.encode(), corpo, hashlib.sha256).hexdigest()


def processar_webhook(db: Session, corpo: bytes, assinatura: str | None) -> tuple[Pagamento, bool]:
    """Confirmação assíncrona do gateway (ex.: PIX). Idempotente: reenvio não muda nada."""
    if not assinatura or not hmac.compare_digest(assinatura, assinar(corpo)):
        raise NaoAutenticado("Assinatura do webhook inválida.", codigo="ASSINATURA_INVALIDA")
    try:
        dados = json.loads(corpo)
        transacao, status = dados["transacaoId"], dados["status"]
    except (ValueError, KeyError, TypeError):
        raise DadosInvalidos("Corpo do webhook inválido.", codigo="WEBHOOK_INVALIDO")
    if status not in ("APROVADO", "RECUSADO"):
        raise DadosInvalidos("Status do webhook deve ser APROVADO ou RECUSADO.", codigo="WEBHOOK_INVALIDO")

    pagamento = db.scalar(select(Pagamento).where(Pagamento.transacao_externa_id == transacao))
    if not pagamento:
        raise NaoEncontrado("Transação não encontrada.", codigo="TRANSACAO_NAO_ENCONTRADA")
    if pagamento.status != StatusPagamento.PENDENTE:
        return pagamento, False
    pedido = pagamento.pedido
    if pedido.status == StatusPedido.CANCELADO:
        pagamento.status = StatusPagamento.ESTORNADO if status == "APROVADO" else StatusPagamento.RECUSADO
    else:
        _aplicar_resultado(db, pagamento, pedido, status, dados.get("codigo", "WEBHOOK"),
                           dados.get("mensagem", "Confirmado pelo gateway."), None)
    db.commit()
    return pagamento, True


def obter(db: Session, ator: Usuario, pagamento_id: int) -> Pagamento:
    pagamento = db.get(Pagamento, pagamento_id)
    if not pagamento:
        raise NaoEncontrado("Pagamento não encontrado.", codigo="PAGAMENTO_NAO_ENCONTRADO")
    pedido_service.obter(db, ator, pagamento.pedido_id)  # mesma regra de visibilidade do pedido
    return pagamento
