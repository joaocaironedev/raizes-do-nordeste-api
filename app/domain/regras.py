"""Regras de negócio puras (sem banco, sem HTTP), fáceis de testar isoladamente."""

from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

from app.domain.enums import CanalPedido, Perfil, StatusPedido, TipoDesconto
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos

CENTAVOS = Decimal("0.01")


def dinheiro(valor) -> Decimal:
    return Decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


# --- Multicanalidade -------------------------------------------------------

CANAIS_POR_PERFIL: dict[Perfil, set[CanalPedido]] = {
    Perfil.CLIENTE: {CanalPedido.APP, CanalPedido.WEB, CanalPedido.PICKUP, CanalPedido.TOTEM},
    Perfil.ATENDENTE: {CanalPedido.BALCAO},
    Perfil.GERENTE: {CanalPedido.BALCAO},
}


def validar_canal_para_perfil(perfil: Perfil, canal: CanalPedido) -> None:
    if canal not in CANAIS_POR_PERFIL.get(perfil, set()):
        raise AcessoNegado(
            f"O perfil {perfil} não pode abrir pedidos pelo canal {canal}.",
            codigo="CANAL_NAO_PERMITIDO_PARA_PERFIL",
        )


# --- Ciclo de vida do pedido ----------------------------------------------

TRANSICOES: dict[StatusPedido, set[StatusPedido]] = {
    StatusPedido.AGUARDANDO_PAGAMENTO: {StatusPedido.PAGO, StatusPedido.PAGAMENTO_RECUSADO, StatusPedido.CANCELADO},
    StatusPedido.PAGAMENTO_RECUSADO: {StatusPedido.PAGO, StatusPedido.PAGAMENTO_RECUSADO, StatusPedido.CANCELADO},
    StatusPedido.PAGO: {StatusPedido.EM_PREPARO, StatusPedido.CANCELADO},
    StatusPedido.EM_PREPARO: {StatusPedido.PRONTO, StatusPedido.CANCELADO},
    StatusPedido.PRONTO: {StatusPedido.ENTREGUE},
    StatusPedido.ENTREGUE: set(),
    StatusPedido.CANCELADO: set(),
}

# Quem pode mover o pedido manualmente para cada status (PAGO só via pagamento).
PERFIS_POR_DESTINO: dict[StatusPedido, set[Perfil]] = {
    StatusPedido.EM_PREPARO: {Perfil.COZINHA, Perfil.GERENTE},
    StatusPedido.PRONTO: {Perfil.COZINHA, Perfil.GERENTE},
    StatusPedido.ENTREGUE: {Perfil.ATENDENTE, Perfil.GERENTE},
}


def validar_transicao(atual: StatusPedido, novo: StatusPedido) -> None:
    if novo not in TRANSICOES[atual]:
        raise Conflito(
            f"Não é possível mudar o pedido de {atual} para {novo}.",
            codigo="TRANSICAO_DE_STATUS_INVALIDA",
        )


def validar_mudanca_manual(atual: StatusPedido, novo: StatusPedido, perfil: Perfil) -> None:
    if novo not in PERFIS_POR_DESTINO:
        raise DadosInvalidos(
            f"O status {novo} não pode ser definido manualmente. "
            "Use o endpoint de pagamento ou o de cancelamento.",
            codigo="STATUS_NAO_MANUAL",
        )
    if perfil not in PERFIS_POR_DESTINO[novo]:
        raise AcessoNegado(f"O perfil {perfil} não pode mover pedidos para {novo}.")
    validar_transicao(atual, novo)


def validar_cancelamento(atual: StatusPedido, perfil: Perfil, eh_dono: bool, motivo: str | None) -> None:
    validar_transicao(atual, StatusPedido.CANCELADO)
    if atual in (StatusPedido.AGUARDANDO_PAGAMENTO, StatusPedido.PAGAMENTO_RECUSADO):
        if perfil == Perfil.CLIENTE and not eh_dono:
            raise AcessoNegado("Você só pode cancelar os seus próprios pedidos.")
        if perfil == Perfil.COZINHA:
            raise AcessoNegado("A cozinha não cancela pedidos.")
        return
    # Pedido já pago: operação sensível, exige gerente e justificativa.
    if perfil not in (Perfil.GERENTE, Perfil.ADMIN):
        raise AcessoNegado(
            "Pedido já pago só pode ser cancelado pelo gerente.", codigo="CANCELAMENTO_EXIGE_GERENTE"
        )
    if not motivo or len(motivo.strip()) < 5:
        raise DadosInvalidos(
            "Informe o motivo do cancelamento (mínimo 5 caracteres).",
            codigo="MOTIVO_OBRIGATORIO",
            detalhes=[{"field": "motivo", "issue": "obrigatório para pedidos pagos"}],
        )


# --- Cardápio --------------------------------------------------------------

def item_disponivel_em(disponivel: bool, de: date | None, ate: date | None, dia: date) -> bool:
    """Produtos sazonais (ex.: período junino) só aparecem dentro da janela."""
    if not disponivel:
        return False
    if de and dia < de:
        return False
    if ate and dia > ate:
        return False
    return True


# --- Promoções -------------------------------------------------------------

def calcular_desconto_campanha(subtotal: Decimal, tipo: TipoDesconto, valor: Decimal) -> Decimal:
    if tipo == TipoDesconto.PERCENTUAL:
        desconto = subtotal * valor / Decimal(100)
    else:
        desconto = valor
    return dinheiro(min(desconto, subtotal))


# --- Fidelidade ------------------------------------------------------------

def pontos_ganhos(total_pago: Decimal, pontos_por_real: int) -> int:
    return int(total_pago.to_integral_value(rounding=ROUND_DOWN)) * pontos_por_real


def calcular_desconto_pontos(
    pontos: int, saldo: int, base: Decimal, pontos_por_bloco: int, valor_bloco: Decimal, limite: Decimal
) -> Decimal:
    if pontos <= 0:
        return Decimal("0.00")
    if pontos % pontos_por_bloco:
        raise DadosInvalidos(
            f"O resgate deve ser em múltiplos de {pontos_por_bloco} pontos.",
            codigo="RESGATE_INVALIDO",
            detalhes=[{"field": "pontosResgatar", "issue": f"múltiplo de {pontos_por_bloco}"}],
        )
    if pontos > saldo:
        raise Conflito(
            "Saldo de pontos insuficiente.",
            codigo="SALDO_PONTOS_INSUFICIENTE",
            detalhes=[{"field": "pontosResgatar", "issue": f"Saldo disponível: {saldo}"}],
        )
    desconto = dinheiro(Decimal(pontos // pontos_por_bloco) * valor_bloco)
    teto = dinheiro(base * limite)
    if desconto > teto:
        raise DadosInvalidos(
            f"O desconto com pontos não pode passar de {int(limite * 100)}% do pedido (R$ {teto}).",
            codigo="RESGATE_ACIMA_DO_LIMITE",
        )
    return desconto


# --- Privacidade -----------------------------------------------------------

def mascarar_email(email: str) -> str:
    usuario, _, dominio = email.partition("@")
    if len(usuario) <= 2:
        return f"{usuario[:1]}***@{dominio}"
    return f"{usuario[0]}***{usuario[-1]}@{dominio}"
