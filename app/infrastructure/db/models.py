"""Mapeamento ORM das tabelas. Deve estar sempre alinhado com o DER (docs/diagramas/der)."""

from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import (
    CanalPedido,
    FormaPagamento,
    FormatoUnidade,
    Perfil,
    StatusPagamento,
    StatusPedido,
    TipoConsentimento,
    TipoDesconto,
    TipoLancamento,
    TipoMovimentacao,
)
from app.infrastructure.db.base import Base


def agora() -> datetime:
    return datetime.now(timezone.utc)


def enum_texto(enum_cls, tamanho: int = 30):
    # Gravado como VARCHAR (portável entre PostgreSQL e SQLite) com CHECK dos valores.
    return Enum(
        enum_cls,
        native_enum=False,
        length=tamanho,
        create_constraint=True,
        name=f"ck_{enum_cls.__name__.lower()}",
        values_callable=lambda e: [m.value for m in e],
    )


DINHEIRO = Numeric(10, 2)


class Unidade(Base):
    __tablename__ = "unidades"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), unique=True)
    cidade: Mapped[str] = mapped_column(String(80))
    uf: Mapped[str] = mapped_column(String(2))
    formato: Mapped[FormatoUnidade] = mapped_column(enum_texto(FormatoUnidade))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    senha_hash: Mapped[str] = mapped_column(String(100))
    perfil: Mapped[Perfil] = mapped_column(enum_texto(Perfil, 15))
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"))
    telefone: Mapped[str | None] = mapped_column(String(20))
    data_nascimento: Mapped[date | None] = mapped_column(Date)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    anonimizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)

    unidade: Mapped[Unidade | None] = relationship()


class Consentimento(Base):
    """Histórico (só inserção) de aceites e revogações: prova do consentimento exigida pela LGPD."""

    __tablename__ = "consentimentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    tipo: Mapped[TipoConsentimento] = mapped_column(enum_texto(TipoConsentimento))
    concedido: Mapped[bool] = mapped_column(Boolean)
    versao_termo: Mapped[str] = mapped_column(String(20))
    registrado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Produto(Base):
    __tablename__ = "produtos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120), unique=True)
    descricao: Mapped[str | None] = mapped_column(String(400))
    categoria: Mapped[str] = mapped_column(String(40))
    preco_base: Mapped[Decimal] = mapped_column(DINHEIRO)
    sazonal: Mapped[bool] = mapped_column(Boolean, default=False)
    exige_cozinha_completa: Mapped[bool] = mapped_column(Boolean, default=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (CheckConstraint("preco_base > 0", name="ck_produto_preco_positivo"),)


class CardapioItem(Base):
    """Produto oferecido numa unidade, com preço e janela de disponibilidade próprios."""

    __tablename__ = "cardapio_itens"

    id: Mapped[int] = mapped_column(primary_key=True)
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidades.id"))
    produto_id: Mapped[int] = mapped_column(ForeignKey("produtos.id"))
    preco: Mapped[Decimal] = mapped_column(DINHEIRO)
    disponivel: Mapped[bool] = mapped_column(Boolean, default=True)
    disponivel_de: Mapped[date | None] = mapped_column(Date)
    disponivel_ate: Mapped[date | None] = mapped_column(Date)

    produto: Mapped[Produto] = relationship()

    __table_args__ = (
        UniqueConstraint("unidade_id", "produto_id", name="uq_cardapio_unidade_produto"),
        CheckConstraint("preco > 0", name="ck_cardapio_preco_positivo"),
    )


class Estoque(Base):
    __tablename__ = "estoques"

    id: Mapped[int] = mapped_column(primary_key=True)
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidades.id"))
    produto_id: Mapped[int] = mapped_column(ForeignKey("produtos.id"))
    quantidade: Mapped[int] = mapped_column(Integer, default=0)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    produto: Mapped[Produto] = relationship()

    __table_args__ = (
        UniqueConstraint("unidade_id", "produto_id", name="uq_estoque_unidade_produto"),
        CheckConstraint("quantidade >= 0", name="ck_estoque_nao_negativo"),
    )


class MovimentacaoEstoque(Base):
    __tablename__ = "movimentacoes_estoque"

    id: Mapped[int] = mapped_column(primary_key=True)
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidades.id"), index=True)
    produto_id: Mapped[int] = mapped_column(ForeignKey("produtos.id"))
    tipo: Mapped[TipoMovimentacao] = mapped_column(enum_texto(TipoMovimentacao))
    quantidade: Mapped[int] = mapped_column(Integer)
    saldo_apos: Mapped[int] = mapped_column(Integer)
    motivo: Mapped[str | None] = mapped_column(String(200))
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"))
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Campanha(Base):
    __tablename__ = "campanhas"

    id: Mapped[int] = mapped_column(primary_key=True)
    codigo: Mapped[str] = mapped_column(String(30), unique=True)
    descricao: Mapped[str] = mapped_column(String(200))
    tipo_desconto: Mapped[TipoDesconto] = mapped_column(enum_texto(TipoDesconto))
    valor: Mapped[Decimal] = mapped_column(DINHEIRO)
    inicio: Mapped[date] = mapped_column(Date)
    fim: Mapped[date] = mapped_column(Date)
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"))  # nulo = rede toda
    canal: Mapped[CanalPedido | None] = mapped_column(enum_texto(CanalPedido, 10))  # nulo = todos
    valor_minimo: Mapped[Decimal] = mapped_column(DINHEIRO, default=Decimal("0"))
    ativa: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (
        CheckConstraint("valor > 0", name="ck_campanha_valor_positivo"),
        CheckConstraint("fim >= inicio", name="ck_campanha_periodo"),
    )


class Pedido(Base):
    __tablename__ = "pedidos"

    id: Mapped[int] = mapped_column(primary_key=True)
    unidade_id: Mapped[int] = mapped_column(ForeignKey("unidades.id"), index=True)
    cliente_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"), index=True)
    criado_por_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"))
    canal_pedido: Mapped[CanalPedido] = mapped_column(enum_texto(CanalPedido, 10), index=True)
    status: Mapped[StatusPedido] = mapped_column(enum_texto(StatusPedido), index=True)
    forma_pagamento: Mapped[FormaPagamento] = mapped_column(enum_texto(FormaPagamento, 20))
    subtotal: Mapped[Decimal] = mapped_column(DINHEIRO)
    desconto: Mapped[Decimal] = mapped_column(DINHEIRO, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(DINHEIRO)
    campanha_id: Mapped[int | None] = mapped_column(ForeignKey("campanhas.id"))
    pontos_resgatados: Mapped[int] = mapped_column(Integer, default=0)
    tentativas_recusadas: Mapped[int] = mapped_column(Integer, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    observacao: Mapped[str | None] = mapped_column(String(200))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    itens: Mapped[list["ItemPedido"]] = relationship(back_populates="pedido", cascade="all, delete-orphan")
    pagamentos: Mapped[list["Pagamento"]] = relationship(back_populates="pedido", order_by="Pagamento.id")
    unidade: Mapped[Unidade] = relationship()
    campanha: Mapped[Campanha | None] = relationship()

    __table_args__ = (
        CheckConstraint("total >= 0", name="ck_pedido_total_nao_negativo"),
        CheckConstraint("desconto >= 0", name="ck_pedido_desconto_nao_negativo"),
    )


class ItemPedido(Base):
    __tablename__ = "itens_pedido"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    produto_id: Mapped[int] = mapped_column(ForeignKey("produtos.id"))
    quantidade: Mapped[int] = mapped_column(Integer)
    preco_unitario: Mapped[Decimal] = mapped_column(DINHEIRO)  # preço "congelado" no momento da compra
    subtotal: Mapped[Decimal] = mapped_column(DINHEIRO)

    pedido: Mapped[Pedido] = relationship(back_populates="itens")
    produto: Mapped[Produto] = relationship()

    __table_args__ = (CheckConstraint("quantidade > 0", name="ck_item_quantidade_positiva"),)


class Pagamento(Base):
    """Registro de cada tentativa enviada ao gateway externo (o sistema não processa cartão)."""

    __tablename__ = "pagamentos"

    id: Mapped[int] = mapped_column(primary_key=True)
    pedido_id: Mapped[int] = mapped_column(ForeignKey("pedidos.id"), index=True)
    valor: Mapped[Decimal] = mapped_column(DINHEIRO)
    forma: Mapped[FormaPagamento] = mapped_column(enum_texto(FormaPagamento, 20))
    status: Mapped[StatusPagamento] = mapped_column(enum_texto(StatusPagamento, 15))
    transacao_externa_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    chave_idempotencia: Mapped[str] = mapped_column(String(80), unique=True)
    codigo_retorno: Mapped[str | None] = mapped_column(String(40))
    mensagem_retorno: Mapped[str | None] = mapped_column(String(200))
    chamadas_gateway: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, onupdate=agora)

    pedido: Mapped[Pedido] = relationship(back_populates="pagamentos")


class LancamentoFidelidade(Base):
    """Extrato de pontos. O saldo é a soma dos lançamentos (nada é sobrescrito)."""

    __tablename__ = "lancamentos_fidelidade"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    pedido_id: Mapped[int | None] = mapped_column(ForeignKey("pedidos.id"))
    tipo: Mapped[TipoLancamento] = mapped_column(enum_texto(TipoLancamento))
    pontos: Mapped[int] = mapped_column(Integer)
    descricao: Mapped[str] = mapped_column(String(200))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class Auditoria(Base):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuarios.id"))
    unidade_id: Mapped[int | None] = mapped_column(ForeignKey("unidades.id"), index=True)
    acao: Mapped[str] = mapped_column(String(50), index=True)
    entidade: Mapped[str] = mapped_column(String(40))
    entidade_id: Mapped[str | None] = mapped_column(String(40))
    detalhes: Mapped[dict | None] = mapped_column(JSON)
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(45))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora, index=True)
