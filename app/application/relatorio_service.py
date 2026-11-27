"""Relatórios consolidados para a matriz (vendas por canal, unidade ou produto) e consulta de auditoria."""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.domain.enums import Perfil, StatusPedido
from app.domain.exceptions import AcessoNegado, DadosInvalidos
from app.infrastructure.db.models import Auditoria, ItemPedido, Pedido, Produto, Unidade, Usuario

STATUS_VENDIDOS = (StatusPedido.PAGO, StatusPedido.EM_PREPARO, StatusPedido.PRONTO, StatusPedido.ENTREGUE)


def _escopo_unidade(ator: Usuario, unidade_id: int | None) -> int | None:
    if ator.perfil == Perfil.ADMIN:
        return unidade_id
    if ator.perfil == Perfil.GERENTE:
        if unidade_id and unidade_id != ator.unidade_id:
            raise AcessoNegado("Gerente só consulta a própria unidade.", codigo="UNIDADE_SEM_PERMISSAO")
        return ator.unidade_id
    raise AcessoNegado("Relatórios são restritos a gerentes e à matriz.")


def vendas(db: Session, ator: Usuario, de: date, ate: date, unidade_id: int | None, agrupar_por: str) -> dict:
    if ate < de:
        raise DadosInvalidos("Período inválido: 'ate' é anterior a 'de'.", codigo="PERIODO_INVALIDO")
    unidade_id = _escopo_unidade(ator, unidade_id)
    inicio = datetime.combine(de, time.min, tzinfo=timezone.utc)
    fim = datetime.combine(ate + timedelta(days=1), time.min, tzinfo=timezone.utc)
    filtros = [Pedido.status.in_(STATUS_VENDIDOS), Pedido.criado_em >= inicio, Pedido.criado_em < fim]
    if unidade_id:
        filtros.append(Pedido.unidade_id == unidade_id)

    if agrupar_por == "produto":
        consulta = (select(Produto.nome, func.sum(ItemPedido.quantidade), func.sum(ItemPedido.subtotal))
                    .join(ItemPedido.produto).join(ItemPedido.pedido).where(*filtros)
                    .group_by(Produto.nome).order_by(desc(func.sum(ItemPedido.quantidade))))
        linhas = [{"chave": n, "quantidade": int(q), "valor": float(v)} for n, q, v in db.execute(consulta)]
    else:
        coluna = Pedido.canal_pedido if agrupar_por == "canal" else Unidade.nome
        consulta = select(coluna, func.count(Pedido.id), func.sum(Pedido.total)).where(*filtros)
        if agrupar_por == "unidade":
            consulta = consulta.join(Unidade, Unidade.id == Pedido.unidade_id)
        consulta = consulta.group_by(coluna).order_by(desc(func.sum(Pedido.total)))
        linhas = [{"chave": str(c), "pedidos": int(n), "valor": float(v)} for c, n, v in db.execute(consulta)]

    return {"de": de.isoformat(), "ate": ate.isoformat(), "unidadeId": unidade_id, "agruparPor": agrupar_por,
            "totalGeral": round(sum(l["valor"] for l in linhas), 2), "linhas": linhas}


def auditoria(db: Session, ator: Usuario, page: int, limit: int, acao: str | None, entidade: str | None,
              entidade_id: str | None, unidade_id: int | None):
    unidade_id = _escopo_unidade(ator, unidade_id)
    filtros = []
    if unidade_id:
        filtros.append(Auditoria.unidade_id == unidade_id)
    if acao:
        filtros.append(Auditoria.acao == acao)
    if entidade:
        filtros.append(Auditoria.entidade == entidade)
    if entidade_id:
        filtros.append(Auditoria.entidade_id == entidade_id)
    total = db.scalar(select(func.count()).select_from(Auditoria).where(*filtros))
    itens = db.scalars(select(Auditoria).where(*filtros).order_by(desc(Auditoria.id))
                       .offset((page - 1) * limit).limit(limit)).all()
    return itens, total
