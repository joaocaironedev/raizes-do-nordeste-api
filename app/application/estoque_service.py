"""Estoque por unidade: consulta, movimentação manual e reserva/estorno por pedido."""

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.application.usuario_service import garantir_acesso_unidade
from app.domain.enums import Perfil, TipoMovimentacao
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos, NaoEncontrado
from app.infrastructure import auditoria
from app.infrastructure.db.models import Estoque, MovimentacaoEstoque, Produto, Unidade, Usuario


def _unidade(db: Session, unidade_id: int) -> Unidade:
    unidade = db.get(Unidade, unidade_id)
    if not unidade:
        raise NaoEncontrado(f"Unidade {unidade_id} não encontrada.", codigo="UNIDADE_NAO_ENCONTRADA")
    return unidade


def _linha_bloqueada(db: Session, unidade_id: int, produto_id: int) -> Estoque | None:
    # FOR UPDATE: em horário de pico, dois pedidos simultâneos não "vendem" a mesma unidade.
    return db.scalar(
        select(Estoque).where(Estoque.unidade_id == unidade_id, Estoque.produto_id == produto_id).with_for_update()
    )


def listar(db: Session, ator: Usuario, unidade_id: int, page: int, limit: int):
    _unidade(db, unidade_id)
    garantir_acesso_unidade(ator, unidade_id)
    filtro = Estoque.unidade_id == unidade_id
    total = db.scalar(select(func.count()).select_from(Estoque).where(filtro))
    itens = db.scalars(select(Estoque).where(filtro).order_by(Estoque.produto_id)
                       .offset((page - 1) * limit).limit(limit)).all()
    return itens, total


def historico(db: Session, ator: Usuario, unidade_id: int, page: int, limit: int):
    _unidade(db, unidade_id)
    garantir_acesso_unidade(ator, unidade_id)
    filtro = MovimentacaoEstoque.unidade_id == unidade_id
    total = db.scalar(select(func.count()).select_from(MovimentacaoEstoque).where(filtro))
    itens = db.scalars(select(MovimentacaoEstoque).where(filtro).order_by(desc(MovimentacaoEstoque.id))
                       .offset((page - 1) * limit).limit(limit)).all()
    return itens, total


def movimentar(db: Session, ator: Usuario, unidade_id: int, produto_id: int, tipo: TipoMovimentacao,
               quantidade: int, motivo: str | None) -> MovimentacaoEstoque:
    if ator.perfil not in (Perfil.GERENTE, Perfil.ADMIN):
        raise AcessoNegado("Somente gerente ou administrador movimenta estoque.")
    if tipo not in (TipoMovimentacao.ENTRADA, TipoMovimentacao.SAIDA, TipoMovimentacao.AJUSTE):
        raise DadosInvalidos("Tipo de movimentação manual inválido.", codigo="TIPO_MOVIMENTACAO_INVALIDO")
    if tipo != TipoMovimentacao.ENTRADA and not motivo:
        raise DadosInvalidos("Saídas e ajustes exigem motivo.", codigo="MOTIVO_OBRIGATORIO",
                             detalhes=[{"field": "motivo", "issue": "obrigatório para SAIDA e AJUSTE"}])
    _unidade(db, unidade_id)
    garantir_acesso_unidade(ator, unidade_id)
    if not db.get(Produto, produto_id):
        raise NaoEncontrado(f"Produto {produto_id} não encontrado.", codigo="PRODUTO_NAO_ENCONTRADO")

    linha = _linha_bloqueada(db, unidade_id, produto_id)
    if not linha:
        linha = Estoque(unidade_id=unidade_id, produto_id=produto_id, quantidade=0)
        db.add(linha)
    anterior = linha.quantidade
    if tipo == TipoMovimentacao.ENTRADA:
        linha.quantidade += quantidade
    elif tipo == TipoMovimentacao.SAIDA:
        if quantidade > linha.quantidade:
            raise Conflito("Saída maior que o saldo em estoque.", codigo="ESTOQUE_INSUFICIENTE",
                           detalhes=[{"field": "quantidade", "issue": f"Disponível: {linha.quantidade}"}])
        linha.quantidade -= quantidade
    else:  # AJUSTE = contagem física (inventário): define o saldo absoluto
        linha.quantidade = quantidade

    mov = MovimentacaoEstoque(unidade_id=unidade_id, produto_id=produto_id, tipo=tipo, quantidade=quantidade,
                              saldo_apos=linha.quantidade, motivo=motivo, usuario_id=ator.id)
    db.add(mov)
    db.flush()
    auditoria.registrar(db, "ESTOQUE_MOVIMENTADO", "estoque", f"{unidade_id}:{produto_id}", ator.id, unidade_id,
                        {"tipo": tipo.value, "quantidade": quantidade, "saldoAnterior": anterior,
                         "saldoAtual": linha.quantidade, "motivo": motivo})
    db.commit()
    return mov


def reservar_itens(db: Session, unidade_id: int, itens: dict[int, int], ator_id: int, pedido_id: int) -> None:
    """Baixa o estoque de todos os itens ou de nenhum (tudo na mesma transação)."""
    faltas = []
    linhas = {}
    for indice, (produto_id, qtd) in enumerate(itens.items()):
        linha = _linha_bloqueada(db, unidade_id, produto_id)
        disponivel = linha.quantidade if linha else 0
        if disponivel < qtd:
            faltas.append({"field": f"itens[{indice}].quantidade", "issue": f"Produto {produto_id} - disponível: {disponivel}"})
        linhas[produto_id] = linha
    if faltas:
        raise Conflito("Não há quantidade suficiente para um ou mais itens.", codigo="ESTOQUE_INSUFICIENTE",
                       detalhes=faltas)
    for produto_id, qtd in itens.items():
        linha = linhas[produto_id]
        linha.quantidade -= qtd
        db.add(MovimentacaoEstoque(unidade_id=unidade_id, produto_id=produto_id, tipo=TipoMovimentacao.RESERVA_PEDIDO,
                                   quantidade=qtd, saldo_apos=linha.quantidade, usuario_id=ator_id,
                                   pedido_id=pedido_id))


def devolver_itens(db: Session, pedido, ator_id: int | None) -> None:
    for item in pedido.itens:
        linha = _linha_bloqueada(db, pedido.unidade_id, item.produto_id)
        linha.quantidade += item.quantidade
        db.add(MovimentacaoEstoque(unidade_id=pedido.unidade_id, produto_id=item.produto_id,
                                   tipo=TipoMovimentacao.ESTORNO_PEDIDO, quantidade=item.quantidade,
                                   saldo_apos=linha.quantidade, pedido_id=pedido.id, usuario_id=ator_id,
                                   motivo=f"Cancelamento do pedido #{pedido.id}"))
