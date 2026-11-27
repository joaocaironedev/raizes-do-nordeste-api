"""Registro de auditoria de ações sensíveis.

O request_id e o IP vêm de variáveis de contexto preenchidas pelo middleware da API,
assim os serviços não precisam conhecer o objeto Request do FastAPI.
"""

from contextvars import ContextVar

from sqlalchemy.orm import Session

from app.infrastructure.db.models import Auditoria

request_id_atual: ContextVar[str | None] = ContextVar("request_id_atual", default=None)
ip_atual: ContextVar[str | None] = ContextVar("ip_atual", default=None)


def registrar(
    db: Session,
    acao: str,
    entidade: str,
    entidade_id=None,
    usuario_id: int | None = None,
    unidade_id: int | None = None,
    detalhes: dict | None = None,
) -> None:
    """Adiciona o registro na mesma transação da operação auditada (commit feito pelo serviço)."""
    db.add(
        Auditoria(
            acao=acao,
            entidade=entidade,
            entidade_id=str(entidade_id) if entidade_id is not None else None,
            usuario_id=usuario_id,
            unidade_id=unidade_id,
            detalhes=detalhes,
            request_id=request_id_atual.get(),
            ip=ip_atual.get(),
        )
    )
