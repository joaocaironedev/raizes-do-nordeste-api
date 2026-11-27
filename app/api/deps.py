"""Dependências do FastAPI: sessão, usuário autenticado, autorização por perfil e paginação."""

from dataclasses import dataclass

import jwt
from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decodificar_token
from app.domain.enums import Perfil
from app.domain.exceptions import AcessoNegado, NaoAutenticado
from app.infrastructure.db.base import get_db
from app.infrastructure.db.models import Usuario

bearer = HTTPBearer(auto_error=False, description="Token JWT obtido em POST /auth/login")


def usuario_atual(
    credenciais: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> Usuario:
    if not credenciais:
        raise NaoAutenticado("Token de acesso não informado.", codigo="TOKEN_AUSENTE")
    try:
        payload = decodificar_token(credenciais.credentials)
    except jwt.ExpiredSignatureError:
        raise NaoAutenticado("Token expirado. Faça login novamente.", codigo="TOKEN_EXPIRADO")
    except jwt.PyJWTError:
        raise NaoAutenticado("Token inválido.", codigo="TOKEN_INVALIDO")
    usuario = db.get(Usuario, int(payload["sub"]))
    if not usuario or not usuario.ativo:
        raise NaoAutenticado("Usuário inativo ou inexistente.", codigo="TOKEN_INVALIDO")
    return usuario


def exigir_perfis(*perfis: Perfil):
    def verificar(usuario: Usuario = Depends(usuario_atual)) -> Usuario:
        if usuario.perfil not in perfis:
            raise AcessoNegado(
                f"Esta operação exige um dos perfis: {', '.join(p.value for p in perfis)}.",
                codigo="PERFIL_SEM_PERMISSAO",
            )
        return usuario

    return verificar


@dataclass
class Paginacao:
    page: int
    limit: int


def paginacao(
    page: int = Query(1, ge=1, description="Página (começa em 1)"),
    limit: int = Query(10, ge=1, le=100, description="Itens por página (máx. 100)"),
) -> Paginacao:
    return Paginacao(page, limit)


def pagina(itens, total: int, p: Paginacao) -> dict:
    return {"items": itens, "page": p.page, "limit": p.limit, "total": total or 0}
