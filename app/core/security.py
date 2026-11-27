"""Hash de senha (bcrypt) e emissão/validação de token JWT."""

import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings


def gerar_hash_senha(senha: str) -> str:
    rounds = get_settings().bcrypt_rounds
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt(rounds=rounds)).decode("utf-8")


def senha_confere(senha: str, senha_hash: str) -> bool:
    try:
        return bcrypt.checkpw(senha.encode("utf-8"), senha_hash.encode("utf-8"))
    except ValueError:
        return False


def criar_token(usuario_id: int, perfil: str, unidade_id: int | None) -> tuple[str, int]:
    cfg = get_settings()
    agora = datetime.now(timezone.utc)
    expira_em = cfg.jwt_expira_minutos * 60
    payload = {
        "sub": str(usuario_id),
        "perfil": perfil,
        "unidade_id": unidade_id,
        "iat": agora,
        "exp": agora + timedelta(seconds=expira_em),
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algoritmo)
    return token, expira_em


def decodificar_token(token: str) -> dict:
    """Lança jwt.PyJWTError se o token for inválido ou estiver expirado."""
    cfg = get_settings()
    return jwt.decode(token, cfg.jwt_secret, algorithms=[cfg.jwt_algoritmo])
