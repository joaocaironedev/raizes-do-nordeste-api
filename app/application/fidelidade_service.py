"""Programa de fidelidade: saldo, extrato, crédito e resgate de pontos."""

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain import regras
from app.domain.enums import TipoConsentimento, TipoLancamento
from app.domain.exceptions import AcessoNegado
from app.infrastructure.db.models import Consentimento, LancamentoFidelidade, Pedido


def consentimento_atual(db: Session, usuario_id: int, tipo: TipoConsentimento) -> bool:
    ultimo = db.scalar(
        select(Consentimento)
        .where(Consentimento.usuario_id == usuario_id, Consentimento.tipo == tipo)
        .order_by(desc(Consentimento.id))
        .limit(1)
    )
    return bool(ultimo and ultimo.concedido)


def exigir_consentimento(db: Session, usuario_id: int) -> None:
    if not consentimento_atual(db, usuario_id, TipoConsentimento.FIDELIDADE):
        raise AcessoNegado(
            "Para usar o programa de fidelidade é preciso aceitar o termo de fidelidade.",
            codigo="CONSENTIMENTO_FIDELIDADE_NECESSARIO",
        )


def saldo(db: Session, usuario_id: int) -> int:
    return int(
        db.scalar(select(func.coalesce(func.sum(LancamentoFidelidade.pontos), 0)).where(
            LancamentoFidelidade.usuario_id == usuario_id
        ))
    )


def extrato(db: Session, usuario_id: int, page: int, limit: int):
    filtro = LancamentoFidelidade.usuario_id == usuario_id
    total = db.scalar(select(func.count()).select_from(LancamentoFidelidade).where(filtro))
    itens = db.scalars(
        select(LancamentoFidelidade).where(filtro).order_by(desc(LancamentoFidelidade.id))
        .offset((page - 1) * limit).limit(limit)
    ).all()
    return itens, total


def creditar_por_pedido(db: Session, pedido: Pedido) -> int:
    """Chamado quando o pagamento é aprovado. Sem consentimento, não acumula."""
    if not pedido.cliente_id or not consentimento_atual(db, pedido.cliente_id, TipoConsentimento.FIDELIDADE):
        return 0
    pontos = regras.pontos_ganhos(pedido.total, get_settings().pontos_por_real)
    if pontos > 0:
        db.add(LancamentoFidelidade(
            usuario_id=pedido.cliente_id, pedido_id=pedido.id, tipo=TipoLancamento.CREDITO,
            pontos=pontos, descricao=f"Pontos do pedido #{pedido.id}",
        ))
    return pontos


def debitar_resgate(db: Session, usuario_id: int, pedido_id: int, pontos: int) -> None:
    db.add(LancamentoFidelidade(
        usuario_id=usuario_id, pedido_id=pedido_id, tipo=TipoLancamento.RESGATE,
        pontos=-pontos, descricao=f"Resgate no pedido #{pedido_id}",
    ))


def estornar_pedido(db: Session, pedido: Pedido) -> None:
    """Pedido cancelado: devolve pontos resgatados e retira pontos ganhos."""
    if not pedido.cliente_id:
        return
    lancamentos = db.scalars(select(LancamentoFidelidade).where(LancamentoFidelidade.pedido_id == pedido.id)).all()
    for lanc in lancamentos:
        if lanc.tipo == TipoLancamento.CREDITO:
            tipo, desc_ = TipoLancamento.ESTORNO_CREDITO, f"Estorno dos pontos do pedido #{pedido.id}"
        elif lanc.tipo == TipoLancamento.RESGATE:
            tipo, desc_ = TipoLancamento.ESTORNO_RESGATE, f"Devolução do resgate do pedido #{pedido.id}"
        else:
            continue
        db.add(LancamentoFidelidade(
            usuario_id=pedido.cliente_id, pedido_id=pedido.id, tipo=tipo, pontos=-lanc.pontos, descricao=desc_,
        ))
