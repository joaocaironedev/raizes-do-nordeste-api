"""Rotas de autenticação, usuários (incluindo direitos LGPD) e fidelidade."""

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api import schemas as s
from app.api.deps import Paginacao, exigir_perfis, pagina, paginacao, usuario_atual
from app.application import auth_service, fidelidade_service, usuario_service
from app.core.config import get_settings
from app.domain.enums import Perfil
from app.domain.regras import mascarar_email
from app.infrastructure.db.base import get_db
from app.infrastructure.db.models import Usuario


def erros(*codigos: int) -> dict:
    return {c: {"model": s.Erro} for c in codigos}


auth = APIRouter(prefix="/auth", tags=["Auth"])
usuarios = APIRouter(prefix="/usuarios", tags=["Usuários e LGPD"])
fidelidade = APIRouter(prefix="/fidelidade", tags=["Fidelidade"])


@auth.post("/registro", response_model=s.UsuarioOut, status_code=201, responses=erros(409, 422),
           summary="Cadastrar cliente (com consentimentos LGPD)")
def registrar(body: s.RegistroIn, db: Session = Depends(get_db)):
    return auth_service.registrar_cliente(db, body.nome, body.email, body.senha, body.telefone,
                                          body.data_nascimento, body.aceita_fidelidade, body.aceita_marketing)


@auth.post("/login", response_model=s.TokenOut, responses=erros(401, 422), summary="Autenticar e obter token JWT")
def login(body: s.LoginIn, db: Session = Depends(get_db)):
    token, expira, usuario = auth_service.autenticar(db, body.email, body.senha)
    return s.TokenOut(access_token=token, expires_in=expira, user=s.UsuarioResumo.model_validate(usuario))


@usuarios.get("/me", response_model=s.UsuarioOut, responses=erros(401), summary="Meus dados")
def meus_dados(eu: Usuario = Depends(usuario_atual)):
    return eu


@usuarios.get("/me/dados", responses=erros(401), summary="Exportar todos os meus dados (direito de acesso LGPD)")
def exportar(eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return usuario_service.exportar_dados(db, eu)


@usuarios.get("/me/consentimentos", responses=erros(401), summary="Consultar meus consentimentos")
def ver_consentimentos(eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    return usuario_service.consentimentos(db, eu.id)


@usuarios.put("/me/consentimentos", responses=erros(401, 422), summary="Conceder ou revogar consentimentos")
def alterar_consentimentos(body: s.ConsentimentosIn, eu: Usuario = Depends(usuario_atual),
                           db: Session = Depends(get_db)):
    return usuario_service.atualizar_consentimentos(db, eu, body.fidelidade, body.marketing_segmentado)


@usuarios.delete("/me", status_code=204, responses=erros(401, 403),
                 summary="Excluir minha conta (anonimização LGPD)")
def excluir_conta(eu: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    usuario_service.anonimizar(db, eu)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@usuarios.post("", response_model=s.UsuarioOut, status_code=201, responses=erros(401, 403, 409, 422),
               summary="Cadastrar funcionário (ADMIN)")
def criar_funcionario(body: s.FuncionarioIn, admin: Usuario = Depends(exigir_perfis(Perfil.ADMIN)),
                      db: Session = Depends(get_db)):
    return usuario_service.criar_funcionario(db, admin, body.nome, body.email, body.senha, body.perfil, body.unidade_id)


@usuarios.get("", response_model=s.Pagina[s.UsuarioMascaradoOut], responses=erros(401, 403),
              summary="Listar usuários com e-mail mascarado (ADMIN)")
def listar_usuarios(perfil: Perfil | None = None, p: Paginacao = Depends(paginacao),
                    _: Usuario = Depends(exigir_perfis(Perfil.ADMIN)), db: Session = Depends(get_db)):
    itens, total = usuario_service.listar(db, p.page, p.limit, perfil)
    dados = [s.UsuarioMascaradoOut(id=u.id, nome=u.nome, email_mascarado=mascarar_email(u.email), perfil=u.perfil,
                                   unidade_id=u.unidade_id, ativo=u.ativo) for u in itens]
    return pagina(dados, total, p)


@usuarios.get("/{usuario_id}", response_model=s.UsuarioOut, responses=erros(401, 403, 404),
              summary="Consultar dados de um usuário (ADMIN, acesso auditado)")
def obter_usuario(usuario_id: int, admin: Usuario = Depends(exigir_perfis(Perfil.ADMIN)),
                  db: Session = Depends(get_db)):
    return usuario_service.obter_para_admin(db, admin, usuario_id)


@fidelidade.get("/saldo", response_model=s.SaldoOut, responses=erros(401, 403), summary="Saldo de pontos")
def saldo(eu: Usuario = Depends(exigir_perfis(Perfil.CLIENTE)), db: Session = Depends(get_db)):
    fidelidade_service.exigir_consentimento(db, eu.id)
    cfg = get_settings()
    pontos = fidelidade_service.saldo(db, eu.id)
    reais = (pontos // cfg.pontos_por_bloco) * cfg.valor_bloco_pontos
    return s.SaldoOut(pontos=pontos, equivalente_em_reais=reais,
                      regra=f"{cfg.pontos_por_real} ponto por real pago; cada {cfg.pontos_por_bloco} pontos valem "
                            f"R$ {cfg.valor_bloco_pontos} (até {int(cfg.limite_desconto_pontos * 100)}% do pedido).")


@fidelidade.get("/extrato", response_model=s.Pagina[s.LancamentoOut], responses=erros(401, 403),
                summary="Extrato de pontos")
def extrato(p: Paginacao = Depends(paginacao), eu: Usuario = Depends(exigir_perfis(Perfil.CLIENTE)),
            db: Session = Depends(get_db)):
    fidelidade_service.exigir_consentimento(db, eu.id)
    itens, total = fidelidade_service.extrato(db, eu.id, p.page, p.limit)
    return pagina(itens, total, p)
