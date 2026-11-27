"""Usuários, permissões por unidade e direitos do titular (LGPD)."""

import secrets
from datetime import datetime, timezone

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.application.auth_service import VERSAO_TERMO
from app.core.security import gerar_hash_senha
from app.domain.enums import Perfil, TipoConsentimento
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos, NaoEncontrado
from app.infrastructure import auditoria
from app.infrastructure.db.models import Consentimento, LancamentoFidelidade, Pedido, Unidade, Usuario

PERFIS_DE_LOJA = (Perfil.ATENDENTE, Perfil.COZINHA, Perfil.GERENTE)


def garantir_acesso_unidade(ator: Usuario, unidade_id: int) -> None:
    """Funcionário de loja só enxerga e opera a própria unidade; o admin (matriz) vê todas."""
    if ator.perfil == Perfil.ADMIN:
        return
    if ator.perfil in PERFIS_DE_LOJA and ator.unidade_id == unidade_id:
        return
    raise AcessoNegado("Você não tem acesso a esta unidade.", codigo="UNIDADE_SEM_PERMISSAO")


def criar_funcionario(db: Session, ator: Usuario, nome: str, email: str, senha: str, perfil: Perfil,
                      unidade_id: int | None) -> Usuario:
    if perfil == Perfil.CLIENTE:
        raise DadosInvalidos("Clientes se cadastram por /auth/registro.", codigo="PERFIL_INVALIDO")
    if perfil in PERFIS_DE_LOJA:
        if not unidade_id or not db.get(Unidade, unidade_id):
            raise DadosInvalidos("Funcionário de loja precisa de uma unidade válida.", codigo="UNIDADE_OBRIGATORIA",
                                 detalhes=[{"field": "unidadeId", "issue": "obrigatório para este perfil"}])
    email = email.lower().strip()
    if db.scalar(select(Usuario.id).where(Usuario.email == email)):
        raise Conflito("Já existe uma conta com este e-mail.", codigo="EMAIL_JA_CADASTRADO")
    usuario = Usuario(nome=nome, email=email, senha_hash=gerar_hash_senha(senha), perfil=perfil,
                      unidade_id=unidade_id if perfil in PERFIS_DE_LOJA else None)
    db.add(usuario)
    db.flush()
    auditoria.registrar(db, "FUNCIONARIO_CRIADO", "usuario", usuario.id, ator.id, usuario.unidade_id,
                        {"perfil": perfil.value})
    db.commit()
    return usuario


def listar(db: Session, page: int, limit: int, perfil: Perfil | None):
    consulta = select(Usuario)
    contagem = select(func.count()).select_from(Usuario)
    if perfil:
        consulta = consulta.where(Usuario.perfil == perfil)
        contagem = contagem.where(Usuario.perfil == perfil)
    itens = db.scalars(consulta.order_by(Usuario.id).offset((page - 1) * limit).limit(limit)).all()
    return itens, db.scalar(contagem)


def obter_para_admin(db: Session, ator: Usuario, usuario_id: int) -> Usuario:
    usuario = db.get(Usuario, usuario_id)
    if not usuario:
        raise NaoEncontrado("Usuário não encontrado.", codigo="USUARIO_NAO_ENCONTRADO")
    # Todo acesso de terceiros a dados pessoais fica registrado (rastreabilidade LGPD).
    auditoria.registrar(db, "ACESSO_DADOS_PESSOAIS", "usuario", usuario.id, ator.id, None,
                        {"motivo": "consulta administrativa"})
    db.commit()
    return usuario


def consentimentos(db: Session, usuario_id: int) -> dict[str, bool]:
    from app.application.fidelidade_service import consentimento_atual

    return {t.value: consentimento_atual(db, usuario_id, t) for t in TipoConsentimento}


def atualizar_consentimentos(db: Session, ator: Usuario, fidelidade: bool | None, marketing: bool | None) -> dict:
    atuais = consentimentos(db, ator.id)
    for tipo, novo in ((TipoConsentimento.FIDELIDADE, fidelidade), (TipoConsentimento.MARKETING_SEGMENTADO, marketing)):
        if novo is None or atuais[tipo.value] == novo:
            continue
        db.add(Consentimento(usuario_id=ator.id, tipo=tipo, concedido=novo, versao_termo=VERSAO_TERMO))
        auditoria.registrar(db, "CONSENTIMENTO_ALTERADO", "usuario", ator.id, ator.id, None,
                            {"tipo": tipo.value, "concedido": novo})
        if tipo == TipoConsentimento.MARKETING_SEGMENTADO and not novo:
            ator.data_nascimento = None  # sem finalidade, o dado deixa de ser guardado
    db.commit()
    return consentimentos(db, ator.id)


def exportar_dados(db: Session, ator: Usuario) -> dict:
    """Direito de acesso/portabilidade (art. 18 da LGPD)."""
    historico = db.scalars(select(Consentimento).where(Consentimento.usuario_id == ator.id)
                           .order_by(Consentimento.id)).all()
    pedidos = db.scalars(select(Pedido).where(Pedido.cliente_id == ator.id).order_by(desc(Pedido.id))).all()
    pontos = db.scalars(select(LancamentoFidelidade).where(LancamentoFidelidade.usuario_id == ator.id)).all()
    auditoria.registrar(db, "DADOS_EXPORTADOS", "usuario", ator.id, ator.id)
    db.commit()
    return {
        "titular": {"id": ator.id, "nome": ator.nome, "email": ator.email, "telefone": ator.telefone,
                    "dataNascimento": ator.data_nascimento.isoformat() if ator.data_nascimento else None,
                    "criadoEm": ator.criado_em.isoformat()},
        "consentimentos": [{"tipo": c.tipo, "concedido": c.concedido, "versaoTermo": c.versao_termo,
                            "registradoEm": c.registrado_em.isoformat()} for c in historico],
        "pedidos": [{"id": p.id, "unidadeId": p.unidade_id, "canalPedido": p.canal_pedido, "status": p.status,
                     "total": float(p.total), "criadoEm": p.criado_em.isoformat()} for p in pedidos],
        "fidelidade": [{"tipo": l.tipo, "pontos": l.pontos, "descricao": l.descricao,
                        "criadoEm": l.criado_em.isoformat()} for l in pontos],
    }


def anonimizar(db: Session, ator: Usuario) -> None:
    """Direito de eliminação. Os pedidos ficam (obrigação fiscal), mas sem dado que identifique a pessoa."""
    if ator.perfil != Perfil.CLIENTE:
        raise AcessoNegado("Contas de funcionário são desativadas pelo administrador.")
    ator.nome = "Cliente anonimizado"
    ator.email = f"anonimizado-{ator.id}-{secrets.token_hex(4)}@anonimizado.local"
    ator.telefone = None
    ator.data_nascimento = None
    ator.senha_hash = gerar_hash_senha(secrets.token_urlsafe(24))
    ator.ativo = False
    ator.anonimizado_em = datetime.now(timezone.utc)
    for tipo in TipoConsentimento:
        db.add(Consentimento(usuario_id=ator.id, tipo=tipo, concedido=False, versao_termo=VERSAO_TERMO))
    auditoria.registrar(db, "TITULAR_ANONIMIZADO", "usuario", ator.id, ator.id)
    db.commit()
