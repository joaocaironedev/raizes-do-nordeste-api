"""Unidades, produtos, cardápio por unidade e campanhas promocionais."""

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.application.usuario_service import garantir_acesso_unidade
from app.domain.enums import CanalPedido, FormatoUnidade, Perfil
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos, NaoEncontrado
from app.infrastructure import auditoria
from app.infrastructure.db.models import Campanha, CardapioItem, Estoque, Produto, Unidade, Usuario


def paginar(db: Session, consulta, contagem, page: int, limit: int):
    return db.scalars(consulta.offset((page - 1) * limit).limit(limit)).all(), db.scalar(contagem)


# --- Unidades --------------------------------------------------------------

def obter_unidade(db: Session, unidade_id: int) -> Unidade:
    unidade = db.get(Unidade, unidade_id)
    if not unidade:
        raise NaoEncontrado(f"Unidade {unidade_id} não encontrada.", codigo="UNIDADE_NAO_ENCONTRADA")
    return unidade


def listar_unidades(db: Session, page: int, limit: int, uf: str | None):
    filtros = [Unidade.ativa.is_(True)]
    if uf:
        filtros.append(Unidade.uf == uf.upper())
    return paginar(db, select(Unidade).where(*filtros).order_by(Unidade.id),
                   select(func.count()).select_from(Unidade).where(*filtros), page, limit)


def salvar_unidade(db: Session, ator: Usuario, dados: dict, unidade_id: int | None = None) -> Unidade:
    unidade = obter_unidade(db, unidade_id) if unidade_id else Unidade()
    nome = dados.get("nome")
    if nome and db.scalar(select(Unidade.id).where(Unidade.nome == nome, Unidade.id != (unidade_id or 0))):
        raise Conflito("Já existe uma unidade com este nome.", codigo="UNIDADE_DUPLICADA")
    for campo, valor in dados.items():
        if valor is not None:
            setattr(unidade, campo, valor)
    db.add(unidade)
    db.flush()
    auditoria.registrar(db, "UNIDADE_ATUALIZADA" if unidade_id else "UNIDADE_CRIADA", "unidade", unidade.id,
                        ator.id, unidade.id, {k: str(v) for k, v in dados.items() if v is not None})
    db.commit()
    return unidade


# --- Produtos --------------------------------------------------------------

def obter_produto(db: Session, produto_id: int) -> Produto:
    produto = db.get(Produto, produto_id)
    if not produto:
        raise NaoEncontrado(f"Produto {produto_id} não encontrado.", codigo="PRODUTO_NAO_ENCONTRADO")
    return produto


def listar_produtos(db: Session, page: int, limit: int, categoria: str | None):
    filtros = [Produto.ativo.is_(True)]
    if categoria:
        filtros.append(Produto.categoria == categoria)
    return paginar(db, select(Produto).where(*filtros).order_by(Produto.id),
                   select(func.count()).select_from(Produto).where(*filtros), page, limit)


def salvar_produto(db: Session, ator: Usuario, dados: dict, produto_id: int | None = None) -> Produto:
    produto = obter_produto(db, produto_id) if produto_id else Produto()
    nome = dados.get("nome")
    if nome and db.scalar(select(Produto.id).where(Produto.nome == nome, Produto.id != (produto_id or 0))):
        raise Conflito("Já existe um produto com este nome.", codigo="PRODUTO_DUPLICADO")
    for campo, valor in dados.items():
        if valor is not None:
            setattr(produto, campo, valor)
    db.add(produto)
    db.flush()
    auditoria.registrar(db, "PRODUTO_ATUALIZADO" if produto_id else "PRODUTO_CRIADO", "produto", produto.id, ator.id)
    db.commit()
    return produto


def desativar_produto(db: Session, ator: Usuario, produto_id: int) -> None:
    produto = obter_produto(db, produto_id)
    produto.ativo = False  # exclusão lógica: pedidos antigos continuam apontando para ele
    auditoria.registrar(db, "PRODUTO_DESATIVADO", "produto", produto.id, ator.id)
    db.commit()


# --- Cardápio por unidade --------------------------------------------------

def cardapio(db: Session, unidade_id: int, page: int, limit: int, dia: date | None = None):
    """Cardápio público: só itens disponíveis hoje (respeita sazonalidade), com indicação de estoque."""
    obter_unidade(db, unidade_id)
    dia = dia or date.today()
    filtros = [
        CardapioItem.unidade_id == unidade_id,
        CardapioItem.disponivel.is_(True),
        Produto.ativo.is_(True),
        or_(CardapioItem.disponivel_de.is_(None), CardapioItem.disponivel_de <= dia),
        or_(CardapioItem.disponivel_ate.is_(None), CardapioItem.disponivel_ate >= dia),
    ]
    junta_produto = Produto.id == CardapioItem.produto_id
    base = (select(CardapioItem, func.coalesce(Estoque.quantidade, 0)).select_from(CardapioItem)
            .join(Produto, junta_produto)
            .outerjoin(Estoque, (Estoque.unidade_id == CardapioItem.unidade_id)
                       & (Estoque.produto_id == CardapioItem.produto_id))
            .where(*filtros))
    total = db.scalar(select(func.count()).select_from(CardapioItem).join(Produto, junta_produto).where(*filtros))
    linhas = db.execute(base.order_by(Produto.categoria, Produto.nome).offset((page - 1) * limit).limit(limit)).all()
    return linhas, total


def salvar_item_cardapio(db: Session, ator: Usuario, unidade_id: int, dados: dict, item_id: int | None = None) -> CardapioItem:
    if ator.perfil not in (Perfil.GERENTE, Perfil.ADMIN):
        raise AcessoNegado("Somente gerente ou administrador altera o cardápio.")
    unidade = obter_unidade(db, unidade_id)
    garantir_acesso_unidade(ator, unidade_id)
    if item_id:
        item = db.get(CardapioItem, item_id)
        if not item or item.unidade_id != unidade_id:
            raise NaoEncontrado("Item de cardápio não encontrado.", codigo="ITEM_CARDAPIO_NAO_ENCONTRADO")
    else:
        produto = obter_produto(db, dados["produto_id"])
        # Padrão da franquia: receitas que exigem cozinha completa não vão para quiosques.
        if produto.exige_cozinha_completa and unidade.formato == FormatoUnidade.REDUZIDA:
            raise Conflito(f"{produto.nome} exige cozinha completa e esta unidade é de formato reduzido.",
                           codigo="PRODUTO_INCOMPATIVEL_COM_UNIDADE")
        if db.scalar(select(CardapioItem.id).where(CardapioItem.unidade_id == unidade_id,
                                                   CardapioItem.produto_id == produto.id)):
            raise Conflito("Produto já está no cardápio desta unidade.", codigo="ITEM_CARDAPIO_DUPLICADO")
        item = CardapioItem(unidade_id=unidade_id)
    for campo, valor in dados.items():
        if valor is not None:
            setattr(item, campo, valor)
    if item.disponivel_de and item.disponivel_ate and item.disponivel_ate < item.disponivel_de:
        raise DadosInvalidos("A data final deve ser posterior à inicial.", codigo="PERIODO_INVALIDO")
    db.add(item)
    db.flush()
    auditoria.registrar(db, "CARDAPIO_ALTERADO", "cardapio_item", item.id, ator.id, unidade_id,
                        {k: str(v) for k, v in dados.items() if v is not None})
    db.commit()
    return item


# --- Campanhas -------------------------------------------------------------

def listar_campanhas(db: Session, page: int, limit: int, vigentes_em: date | None = None,
                     unidade_id: int | None = None, canal: CanalPedido | None = None):
    filtros = []
    if vigentes_em:
        filtros += [Campanha.ativa.is_(True), Campanha.inicio <= vigentes_em, Campanha.fim >= vigentes_em]
    if unidade_id:
        filtros.append(or_(Campanha.unidade_id.is_(None), Campanha.unidade_id == unidade_id))
    if canal:
        filtros.append(or_(Campanha.canal.is_(None), Campanha.canal == canal))
    return paginar(db, select(Campanha).where(*filtros).order_by(Campanha.id),
                   select(func.count()).select_from(Campanha).where(*filtros), page, limit)


def criar_campanha(db: Session, ator: Usuario, dados: dict) -> Campanha:
    dados["codigo"] = dados["codigo"].upper().strip()
    if db.scalar(select(Campanha.id).where(Campanha.codigo == dados["codigo"])):
        raise Conflito("Já existe uma campanha com este código.", codigo="CAMPANHA_DUPLICADA")
    if dados["fim"] < dados["inicio"]:
        raise DadosInvalidos("A data final deve ser posterior à inicial.", codigo="PERIODO_INVALIDO")
    if dados["tipo_desconto"] == "PERCENTUAL" and dados["valor"] > 100:
        raise DadosInvalidos("Percentual não pode passar de 100.", codigo="PERCENTUAL_INVALIDO")
    if dados.get("unidade_id"):
        obter_unidade(db, dados["unidade_id"])
    campanha = Campanha(**dados)
    db.add(campanha)
    db.flush()
    auditoria.registrar(db, "CAMPANHA_CRIADA", "campanha", campanha.id, ator.id, campanha.unidade_id,
                        {"codigo": campanha.codigo, "valor": str(campanha.valor)})
    db.commit()
    return campanha
