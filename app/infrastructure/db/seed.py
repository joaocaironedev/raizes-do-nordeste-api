"""Dados iniciais para demonstração e testes. Uso: python -m app.infrastructure.db.seed

Idempotente: se já houver unidades cadastradas, não insere de novo.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import gerar_hash_senha
from app.domain.enums import CanalPedido, FormatoUnidade, Perfil, TipoConsentimento, TipoDesconto, TipoMovimentacao
from app.infrastructure.db.models import (
    Campanha,
    CardapioItem,
    Consentimento,
    Estoque,
    MovimentacaoEstoque,
    Produto,
    Unidade,
    Usuario,
)

# (nome, descrição, categoria, preço base, sazonal, exige cozinha completa)
PRODUTOS = [
    ("Tapioca de carne de sol com queijo coalho", "Goma fresca, carne de sol desfiada e coalho", "TAPIOCAS", "18.90", False, False),
    ("Tapioca de coco com leite condensado", "Opção doce da casa", "TAPIOCAS", "14.50", False, False),
    ("Cuscuz recheado com charque", "Cuscuz de milho com charque acebolada", "CUSCUZ", "21.00", False, True),
    ("Cuscuz com ovo e manteiga de garrafa", "Clássico do café da manhã", "CUSCUZ", "13.90", False, True),
    ("Bolo de macaxeira", "Fatia generosa", "BOLOS", "8.50", False, False),
    ("Suco de cajá 400ml", "Polpa natural", "BEBIDAS", "9.00", False, False),
    ("Café coado na hora", "Copo de 200ml", "BEBIDAS", "5.50", False, False),
    ("Canjica de milho verde", "Disponível no período junino", "JUNINOS", "11.00", True, False),
]

# (nome, cidade, UF, formato, ajuste de preço regional)
UNIDADES = [
    ("Raízes Recife - Boa Vista", "Recife", "PE", FormatoUnidade.COMPLETA, Decimal("1.00")),
    ("Raízes Fortaleza - Aldeota", "Fortaleza", "CE", FormatoUnidade.COMPLETA, Decimal("1.05")),
    ("Raízes São Paulo - Quiosque Paulista", "São Paulo", "SP", FormatoUnidade.REDUZIDA, Decimal("1.15")),
]

SENHA_PADRAO = {
    Perfil.ADMIN: "Admin@123", Perfil.GERENTE: "Gerente@123", Perfil.ATENDENTE: "Atendente@123",
    Perfil.COZINHA: "Cozinha@123", Perfil.CLIENTE: "Cliente@123",
}


def popular(db: Session) -> bool:
    if db.scalar(select(Unidade.id).limit(1)):
        return False
    hoje = date.today()
    produtos = [Produto(nome=n, descricao=d, categoria=c, preco_base=Decimal(p), sazonal=s, exige_cozinha_completa=k)
                for n, d, c, p, s, k in PRODUTOS]
    unidades = [Unidade(nome=n, cidade=c, uf=uf, formato=f) for n, c, uf, f, _ in UNIDADES]
    db.add_all(produtos + unidades)
    db.flush()

    for unidade, (_, _, _, formato, fator) in zip(unidades, UNIDADES):
        for produto in produtos:
            if produto.exige_cozinha_completa and formato == FormatoUnidade.REDUZIDA:
                continue  # quiosque não faz cuscuz (sem cozinha completa)
            janela = (date(hoje.year, 6, 1), date(hoje.year, 7, 31)) if produto.sazonal else (None, None)
            preco = (produto.preco_base * fator).quantize(Decimal("0.01"))
            db.add(CardapioItem(unidade_id=unidade.id, produto_id=produto.id, preco=preco,
                                disponivel_de=janela[0], disponivel_ate=janela[1]))
            qtd = 3 if produto.nome.startswith("Bolo") else 50  # bolo com pouco estoque para testar o 409
            db.add(Estoque(unidade_id=unidade.id, produto_id=produto.id, quantidade=qtd))
            db.add(MovimentacaoEstoque(unidade_id=unidade.id, produto_id=produto.id, tipo=TipoMovimentacao.ENTRADA,
                                       quantidade=qtd, saldo_apos=qtd, motivo="Carga inicial"))

    recife, fortaleza = unidades[0].id, unidades[1].id
    usuarios = [
        ("Administrador da Matriz", "admin@raizes.com", Perfil.ADMIN, None),
        ("Gerente Recife", "gerente.recife@raizes.com", Perfil.GERENTE, recife),
        ("Gerente Fortaleza", "gerente.fortaleza@raizes.com", Perfil.GERENTE, fortaleza),
        ("Atendente Recife", "atendente.recife@raizes.com", Perfil.ATENDENTE, recife),
        ("Cozinha Recife", "cozinha.recife@raizes.com", Perfil.COZINHA, recife),
        ("Cliente Demonstração", "cliente@raizes.com", Perfil.CLIENTE, None),
        ("Cliente Sem Fidelidade", "cliente2@raizes.com", Perfil.CLIENTE, None),
    ]
    for nome, email, perfil, unidade_id in usuarios:
        u = Usuario(nome=nome, email=email, senha_hash=gerar_hash_senha(SENHA_PADRAO[perfil]), perfil=perfil,
                    unidade_id=unidade_id)
        db.add(u)
        db.flush()
        if perfil == Perfil.CLIENTE:
            aceitou = email == "cliente@raizes.com"
            db.add(Consentimento(usuario_id=u.id, tipo=TipoConsentimento.FIDELIDADE, concedido=aceitou, versao_termo="2026.1"))
            db.add(Consentimento(usuario_id=u.id, tipo=TipoConsentimento.MARKETING_SEGMENTADO, concedido=False,
                                 versao_termo="2026.1"))

    db.add_all([
        Campanha(codigo="BEMVINDO5", descricao="R$ 5 de desconto em pedidos acima de R$ 30 pelo app",
                 tipo_desconto=TipoDesconto.VALOR_FIXO, valor=Decimal("5.00"), inicio=date(hoje.year, 1, 1),
                 fim=date(hoje.year, 12, 31), canal=CanalPedido.APP, valor_minimo=Decimal("30.00")),
        Campanha(codigo="SAOJOAO10", descricao="10% no período junino em toda a rede",
                 tipo_desconto=TipoDesconto.PERCENTUAL, valor=Decimal("10"), inicio=date(hoje.year, 6, 1),
                 fim=date(hoje.year, 7, 31)),
    ])
    db.commit()
    return True


if __name__ == "__main__":
    from app.infrastructure.db.base import SessionLocal

    with SessionLocal() as sessao:
        print("Seed aplicado." if popular(sessao) else "Banco já possui dados; seed ignorado.")
