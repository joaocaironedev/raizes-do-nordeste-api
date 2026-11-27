"""Rotas de gestão: estoque por unidade, auditoria, relatórios da matriz e health check."""

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.deps import Paginacao, exigir_perfis, pagina, paginacao
from app.api.routers.contas import erros
from app.application import estoque_service, relatorio_service
from app.domain.enums import Perfil
from app.infrastructure.db.base import get_db
from app.infrastructure.db.models import Usuario

estoque = APIRouter(prefix="/unidades/{unidade_id}/estoque", tags=["Estoque"])
gestao = APIRouter(tags=["Matriz: relatórios e auditoria"])
saude = APIRouter(tags=["Infra"])

EQUIPE = exigir_perfis(Perfil.ATENDENTE, Perfil.COZINHA, Perfil.GERENTE, Perfil.ADMIN)
GESTAO = exigir_perfis(Perfil.GERENTE, Perfil.ADMIN)


@estoque.get("", response_model=s.Pagina[s.EstoqueOut], responses=erros(401, 403, 404),
             summary="Saldo de estoque da unidade (equipe da unidade ou ADMIN)")
def saldo(unidade_id: int, p: Paginacao = Depends(paginacao), ator: Usuario = Depends(EQUIPE),
          db: Session = Depends(get_db)):
    itens, total = estoque_service.listar(db, ator, unidade_id, p.page, p.limit)
    dados = [s.EstoqueOut(produto_id=e.produto_id, produto=e.produto.nome, quantidade=e.quantidade,
                          atualizado_em=e.atualizado_em) for e in itens]
    return pagina(dados, total, p)


@estoque.post("/movimentacoes", response_model=s.MovimentacaoOut, status_code=201,
              responses=erros(401, 403, 404, 409, 422), summary="Registrar entrada, saída ou ajuste (GERENTE/ADMIN)")
def movimentar(unidade_id: int, body: s.MovimentacaoIn, ator: Usuario = Depends(GESTAO),
               db: Session = Depends(get_db)):
    return estoque_service.movimentar(db, ator, unidade_id, body.produto_id, body.tipo, body.quantidade, body.motivo)


@estoque.get("/movimentacoes", response_model=s.Pagina[s.MovimentacaoOut], responses=erros(401, 403, 404),
             summary="Histórico de movimentações da unidade")
def historico(unidade_id: int, p: Paginacao = Depends(paginacao), ator: Usuario = Depends(EQUIPE),
              db: Session = Depends(get_db)):
    return pagina(*estoque_service.historico(db, ator, unidade_id, p.page, p.limit), p)


@gestao.get("/relatorios/vendas", responses=erros(401, 403, 422),
            summary="Vendas consolidadas por canal, unidade ou produto (GERENTE: sua unidade; ADMIN: rede)")
def relatorio_vendas(
    de: date = Query(default_factory=lambda: date.today() - timedelta(days=30)),
    ate: date = Query(default_factory=date.today),
    unidade_id: int | None = Query(None, alias="unidadeId"),
    agrupar_por: Literal["canal", "unidade", "produto"] = Query("canal", alias="agruparPor"),
    ator: Usuario = Depends(GESTAO),
    db: Session = Depends(get_db),
):
    return relatorio_service.vendas(db, ator, de, ate, unidade_id, agrupar_por)


@gestao.get("/auditoria", response_model=s.Pagina[s.AuditoriaOut], responses=erros(401, 403),
            summary="Trilha de auditoria de ações sensíveis (GERENTE: sua unidade; ADMIN: rede)")
def consultar_auditoria(acao: str | None = None, entidade: str | None = None,
                        entidade_id: str | None = Query(None, alias="entidadeId"),
                        unidade_id: int | None = Query(None, alias="unidadeId"), p: Paginacao = Depends(paginacao),
                        ator: Usuario = Depends(GESTAO), db: Session = Depends(get_db)):
    return pagina(*relatorio_service.auditoria(db, ator, p.page, p.limit, acao, entidade, entidade_id, unidade_id), p)


@saude.get("/health", summary="Verifica se a API e o banco estão respondendo")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "banco": "ok"}
    except Exception:
        return JSONResponse({"status": "degradado", "banco": "indisponivel"}, status_code=503)
