"""Rotas de unidades, cardápio por unidade, produtos e campanhas."""

from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.deps import Paginacao, exigir_perfis, pagina, paginacao
from app.api.routers.contas import erros
from app.application import catalogo_service as cat
from app.domain.enums import CanalPedido, Perfil
from app.infrastructure.db.base import get_db
from app.infrastructure.db.models import Usuario

unidades = APIRouter(prefix="/unidades", tags=["Unidades e cardápio"])
produtos = APIRouter(prefix="/produtos", tags=["Produtos"])
campanhas = APIRouter(prefix="/campanhas", tags=["Promoções e campanhas"])

ADMIN = exigir_perfis(Perfil.ADMIN)
GESTAO = exigir_perfis(Perfil.GERENTE, Perfil.ADMIN)


def _item_out(item, quantidade: int) -> s.CardapioItemOut:
    return s.CardapioItemOut(id=item.id, produto_id=item.produto_id, nome=item.produto.nome,
                             categoria=item.produto.categoria, preco=item.preco, disponivel_de=item.disponivel_de,
                             disponivel_ate=item.disponivel_ate, em_estoque=quantidade > 0)


@unidades.get("", response_model=s.Pagina[s.UnidadeOut], summary="Listar unidades ativas (público)")
def listar_unidades(uf: str | None = None, p: Paginacao = Depends(paginacao), db: Session = Depends(get_db)):
    return pagina(*cat.listar_unidades(db, p.page, p.limit, uf), p)


@unidades.get("/{unidade_id}", response_model=s.UnidadeOut, responses=erros(404), summary="Detalhar unidade")
def obter_unidade(unidade_id: int, db: Session = Depends(get_db)):
    return cat.obter_unidade(db, unidade_id)


@unidades.post("", response_model=s.UnidadeOut, status_code=201, responses=erros(401, 403, 409, 422),
               summary="Cadastrar unidade (ADMIN)")
def criar_unidade(body: s.UnidadeIn, admin: Usuario = Depends(ADMIN), db: Session = Depends(get_db)):
    return cat.salvar_unidade(db, admin, body.model_dump())


@unidades.patch("/{unidade_id}", response_model=s.UnidadeOut, responses=erros(401, 403, 404, 409, 422),
                summary="Alterar unidade (ADMIN)")
def alterar_unidade(unidade_id: int, body: s.UnidadePatch, admin: Usuario = Depends(ADMIN),
                    db: Session = Depends(get_db)):
    return cat.salvar_unidade(db, admin, body.model_dump(exclude_unset=True), unidade_id)


@unidades.get("/{unidade_id}/cardapio", response_model=s.Pagina[s.CardapioItemOut], responses=erros(404),
              summary="Cardápio da unidade disponível hoje (público)")
def ver_cardapio(unidade_id: int, p: Paginacao = Depends(paginacao), db: Session = Depends(get_db)):
    linhas, total = cat.cardapio(db, unidade_id, p.page, p.limit)
    return pagina([_item_out(item, qtd) for item, qtd in linhas], total, p)


@unidades.post("/{unidade_id}/cardapio", response_model=s.CardapioItemOut, status_code=201,
               responses=erros(401, 403, 404, 409, 422), summary="Incluir produto no cardápio (GERENTE/ADMIN)")
def incluir_no_cardapio(unidade_id: int, body: s.CardapioItemIn, ator: Usuario = Depends(GESTAO),
                        db: Session = Depends(get_db)):
    item = cat.salvar_item_cardapio(db, ator, unidade_id, body.model_dump())
    return _item_out(item, 0)


@unidades.patch("/{unidade_id}/cardapio/{item_id}", response_model=s.CardapioItemOut,
                responses=erros(401, 403, 404, 422), summary="Alterar preço/disponibilidade (GERENTE/ADMIN)")
def alterar_cardapio(unidade_id: int, item_id: int, body: s.CardapioItemPatch, ator: Usuario = Depends(GESTAO),
                     db: Session = Depends(get_db)):
    item = cat.salvar_item_cardapio(db, ator, unidade_id, body.model_dump(exclude_unset=True), item_id)
    return _item_out(item, 0)


@produtos.get("", response_model=s.Pagina[s.ProdutoOut], summary="Listar produtos da rede (público)")
def listar_produtos(categoria: str | None = None, p: Paginacao = Depends(paginacao), db: Session = Depends(get_db)):
    return pagina(*cat.listar_produtos(db, p.page, p.limit, categoria), p)


@produtos.get("/{produto_id}", response_model=s.ProdutoOut, responses=erros(404), summary="Detalhar produto")
def obter_produto(produto_id: int, db: Session = Depends(get_db)):
    return cat.obter_produto(db, produto_id)


@produtos.post("", response_model=s.ProdutoOut, status_code=201, responses=erros(401, 403, 409, 422),
               summary="Cadastrar produto (ADMIN)")
def criar_produto(body: s.ProdutoIn, admin: Usuario = Depends(ADMIN), db: Session = Depends(get_db)):
    return cat.salvar_produto(db, admin, body.model_dump())


@produtos.patch("/{produto_id}", response_model=s.ProdutoOut, responses=erros(401, 403, 404, 409, 422),
                summary="Alterar produto (ADMIN)")
def alterar_produto(produto_id: int, body: s.ProdutoPatch, admin: Usuario = Depends(ADMIN),
                    db: Session = Depends(get_db)):
    return cat.salvar_produto(db, admin, body.model_dump(exclude_unset=True), produto_id)


@produtos.delete("/{produto_id}", status_code=204, responses=erros(401, 403, 404),
                 summary="Desativar produto (exclusão lógica, ADMIN)")
def desativar_produto(produto_id: int, admin: Usuario = Depends(ADMIN), db: Session = Depends(get_db)):
    cat.desativar_produto(db, admin, produto_id)
    return Response(status_code=204)


@campanhas.get("/vigentes", response_model=s.Pagina[s.CampanhaOut], summary="Campanhas válidas hoje (público)")
def campanhas_vigentes(unidade_id: int | None = Query(None, alias="unidadeId"), canal: CanalPedido | None = None,
                       p: Paginacao = Depends(paginacao), db: Session = Depends(get_db)):
    return pagina(*cat.listar_campanhas(db, p.page, p.limit, date.today(), unidade_id, canal), p)


@campanhas.get("", response_model=s.Pagina[s.CampanhaOut], responses=erros(401, 403),
               summary="Listar todas as campanhas (GERENTE/ADMIN)")
def listar_campanhas(p: Paginacao = Depends(paginacao), _: Usuario = Depends(GESTAO), db: Session = Depends(get_db)):
    return pagina(*cat.listar_campanhas(db, p.page, p.limit), p)


@campanhas.post("", response_model=s.CampanhaOut, status_code=201, responses=erros(401, 403, 404, 409, 422),
                summary="Criar campanha/cupom (ADMIN)")
def criar_campanha(body: s.CampanhaIn, admin: Usuario = Depends(ADMIN), db: Session = Depends(get_db)):
    return cat.criar_campanha(db, admin, body.model_dump())
