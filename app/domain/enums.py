"""Vocabulário do domínio. Os valores são gravados como texto no banco."""

from enum import StrEnum


class Perfil(StrEnum):
    CLIENTE = "CLIENTE"
    ATENDENTE = "ATENDENTE"
    COZINHA = "COZINHA"
    GERENTE = "GERENTE"
    ADMIN = "ADMIN"


class CanalPedido(StrEnum):
    APP = "APP"
    TOTEM = "TOTEM"
    BALCAO = "BALCAO"
    PICKUP = "PICKUP"
    WEB = "WEB"


class StatusPedido(StrEnum):
    AGUARDANDO_PAGAMENTO = "AGUARDANDO_PAGAMENTO"
    PAGAMENTO_RECUSADO = "PAGAMENTO_RECUSADO"
    PAGO = "PAGO"
    EM_PREPARO = "EM_PREPARO"
    PRONTO = "PRONTO"
    ENTREGUE = "ENTREGUE"
    CANCELADO = "CANCELADO"


class FormaPagamento(StrEnum):
    PIX = "PIX"
    CARTAO_CREDITO = "CARTAO_CREDITO"
    CARTAO_DEBITO = "CARTAO_DEBITO"
    MOCK = "MOCK"


class StatusPagamento(StrEnum):
    PENDENTE = "PENDENTE"
    APROVADO = "APROVADO"
    RECUSADO = "RECUSADO"
    ERRO = "ERRO"
    ESTORNADO = "ESTORNADO"


class FormatoUnidade(StrEnum):
    COMPLETA = "COMPLETA"  # cozinha completa
    REDUZIDA = "REDUZIDA"  # quiosque / formato compacto


class TipoMovimentacao(StrEnum):
    ENTRADA = "ENTRADA"
    SAIDA = "SAIDA"
    AJUSTE = "AJUSTE"
    RESERVA_PEDIDO = "RESERVA_PEDIDO"
    ESTORNO_PEDIDO = "ESTORNO_PEDIDO"


class TipoLancamento(StrEnum):
    CREDITO = "CREDITO"
    RESGATE = "RESGATE"
    ESTORNO_CREDITO = "ESTORNO_CREDITO"
    ESTORNO_RESGATE = "ESTORNO_RESGATE"


class TipoConsentimento(StrEnum):
    FIDELIDADE = "FIDELIDADE"
    MARKETING_SEGMENTADO = "MARKETING_SEGMENTADO"


class TipoDesconto(StrEnum):
    PERCENTUAL = "PERCENTUAL"
    VALOR_FIXO = "VALOR_FIXO"
