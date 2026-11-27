"""Converte qualquer falha no MESMO formato JSON de erro.

{ "error", "message", "details": [{"field","issue"}], "timestamp", "path", "requestId" }
"""

import logging
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.domain import exceptions as ex

log = logging.getLogger("raizes.erros")

STATUS_POR_TIPO = {
    ex.NaoAutenticado: 401,
    ex.AcessoNegado: 403,
    ex.NaoEncontrado: 404,
    ex.Conflito: 409,
    ex.DadosInvalidos: 422,
    ex.ServicoExternoIndisponivel: 503,
}

CODIGO_HTTP = {400: "REQUISICAO_INVALIDA", 401: "NAO_AUTENTICADO", 403: "ACESSO_NEGADO", 404: "ROTA_NAO_ENCONTRADA",
               405: "METODO_NAO_PERMITIDO", 415: "TIPO_DE_CONTEUDO_INVALIDO"}


def corpo_erro(request: Request, codigo: str, mensagem: str, detalhes: list[dict] | None = None) -> dict:
    return {
        "error": codigo,
        "message": mensagem,
        "details": detalhes or [],
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "path": request.url.path,
        "requestId": getattr(request.state, "request_id", None),
    }


def _campo(loc: tuple) -> str:
    # ("body", "itens", 0, "quantidade") -> "itens[0].quantidade"
    partes = [p for p in loc if p not in ("body", "query", "path", "header")]
    texto = ""
    for parte in partes:
        texto += f"[{parte}]" if isinstance(parte, int) else (f".{parte}" if texto else str(parte))
    return texto or "body"


def registrar_handlers(app: FastAPI) -> None:
    @app.exception_handler(ex.ErroDominio)
    async def erro_dominio(request: Request, erro: ex.ErroDominio):
        status = next((s for tipo, s in STATUS_POR_TIPO.items() if isinstance(erro, tipo)), 400)
        headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
        return JSONResponse(corpo_erro(request, erro.codigo, erro.mensagem, erro.detalhes), status, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def erro_validacao(request: Request, erro: RequestValidationError):
        detalhes = [{"field": _campo(e["loc"]), "issue": e["msg"]} for e in erro.errors()]
        return JSONResponse(corpo_erro(request, "VALIDACAO", "Um ou mais campos são inválidos.", detalhes), 422)

    @app.exception_handler(StarletteHTTPException)
    async def erro_http(request: Request, erro: StarletteHTTPException):
        codigo = CODIGO_HTTP.get(erro.status_code, "ERRO_HTTP")
        return JSONResponse(corpo_erro(request, codigo, str(erro.detail)), erro.status_code)

    @app.exception_handler(Exception)
    async def erro_inesperado(request: Request, erro: Exception):
        # Detalhe técnico só no log (com requestId para rastrear); o cliente recebe mensagem genérica.
        log.exception("erro inesperado request_id=%s", getattr(request.state, "request_id", None))
        return JSONResponse(corpo_erro(request, "ERRO_INTERNO", "Erro inesperado. Tente novamente mais tarde."), 500)
