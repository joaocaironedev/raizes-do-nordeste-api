"""Casos de uso de cadastro e login."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import criar_token, gerar_hash_senha, senha_confere
from app.domain.enums import Perfil, TipoConsentimento
from app.domain.exceptions import Conflito, NaoAutenticado
from app.infrastructure import auditoria
from app.infrastructure.db.models import Consentimento, Usuario

VERSAO_TERMO = "2026.1"


def registrar_cliente(
    db: Session,
    nome: str,
    email: str,
    senha: str,
    telefone: str | None,
    data_nascimento: date | None,
    aceita_fidelidade: bool,
    aceita_marketing: bool,
) -> Usuario:
    email = email.lower().strip()
    if db.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise Conflito("Já existe uma conta com este e-mail.", codigo="EMAIL_JA_CADASTRADO")

    # Minimização (LGPD): data de nascimento só é guardada se o cliente aceitou
    # campanhas segmentadas, que é a única finalidade que usa a idade.
    usuario = Usuario(
        nome=nome.strip(),
        email=email,
        senha_hash=gerar_hash_senha(senha),
        perfil=Perfil.CLIENTE,
        telefone=telefone,
        data_nascimento=data_nascimento if aceita_marketing else None,
    )
    db.add(usuario)
    db.flush()
    for tipo, aceito in (
        (TipoConsentimento.FIDELIDADE, aceita_fidelidade),
        (TipoConsentimento.MARKETING_SEGMENTADO, aceita_marketing),
    ):
        db.add(Consentimento(usuario_id=usuario.id, tipo=tipo, concedido=aceito, versao_termo=VERSAO_TERMO))
    auditoria.registrar(db, "USUARIO_REGISTRADO", "usuario", usuario.id, usuario_id=usuario.id)
    db.commit()
    return usuario


def autenticar(db: Session, email: str, senha: str) -> tuple[str, int, Usuario]:
    usuario = db.scalar(select(Usuario).where(Usuario.email == email.lower().strip()))
    if not usuario or not usuario.ativo or not senha_confere(senha, usuario.senha_hash):
        # Mesma mensagem para e-mail inexistente e senha errada: não revela quais e-mails existem.
        auditoria.registrar(db, "LOGIN_FALHOU", "usuario", usuario.id if usuario else None)
        db.commit()
        raise NaoAutenticado("E-mail ou senha inválidos.", codigo="CREDENCIAIS_INVALIDAS")
    token, expira = criar_token(usuario.id, usuario.perfil, usuario.unidade_id)
    return token, expira, usuario
