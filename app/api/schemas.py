"""Contratos de request/response da API (JSON em camelCase)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer
from pydantic.alias_generators import to_camel

from app.domain.enums import (
    CanalPedido,
    FormaPagamento,
    FormatoUnidade,
    Perfil,
    StatusPagamento,
    StatusPedido,
    TipoDesconto,
    TipoLancamento,
    TipoMovimentacao,
)

Dinheiro = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float)]
T = TypeVar("T")


class Modelo(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


class Pagina(Modelo, Generic[T]):
    items: list[T]
    page: int
    limit: int
    total: int


class ErroDetalhe(Modelo):
    field: str
    issue: str


class Erro(Modelo):
    error: str = Field(examples=["ESTOQUE_INSUFICIENTE"])
    message: str = Field(examples=["Não há quantidade suficiente para um ou mais itens."])
    details: list[ErroDetalhe] = []
    timestamp: datetime
    path: str = Field(examples=["/pedidos"])
    request_id: str | None = None


# --- Auth / usuários -------------------------------------------------------

class RegistroIn(Modelo):
    nome: str = Field(min_length=2, max_length=120, examples=["Maria das Dores"])
    email: EmailStr = Field(examples=["maria@email.com"])
    senha: str = Field(min_length=8, max_length=64, examples=["Senha@123"])
    telefone: str | None = Field(default=None, max_length=20, pattern=r"^\+?[0-9 ()-]{8,20}$")
    data_nascimento: date | None = Field(default=None, description="Só é guardada se aceitar marketing segmentado.")
    aceita_fidelidade: bool = Field(default=False, description="Consentimento para o programa de pontos.")
    aceita_marketing: bool = Field(default=False, description="Consentimento para campanhas segmentadas.")


class LoginIn(Modelo):
    email: EmailStr = Field(examples=["cliente@raizes.com"])
    senha: str = Field(min_length=1, max_length=64, examples=["Cliente@123"])


class UsuarioResumo(Modelo):
    id: int
    nome: str
    perfil: Perfil
    unidade_id: int | None = None


class TokenOut(Modelo):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    user: UsuarioResumo


class UsuarioOut(Modelo):
    id: int
    nome: str
    email: str
    telefone: str | None = None
    perfil: Perfil
    unidade_id: int | None = None
    criado_em: datetime


class UsuarioMascaradoOut(Modelo):
    id: int
    nome: str
    email_mascarado: str
    perfil: Perfil
    unidade_id: int | None = None
    ativo: bool


class FuncionarioIn(Modelo):
    nome: str = Field(min_length=2, max_length=120)
    email: EmailStr
    senha: str = Field(min_length=8, max_length=64)
    perfil: Perfil
    unidade_id: int | None = None


class ConsentimentosIn(Modelo):
    fidelidade: bool | None = None
    marketing_segmentado: bool | None = None


# --- Catálogo --------------------------------------------------------------

class UnidadeIn(Modelo):
    nome: str = Field(min_length=3, max_length=120)
    cidade: str = Field(min_length=2, max_length=80)
    uf: str = Field(min_length=2, max_length=2, pattern=r"^[A-Z]{2}$")
    formato: FormatoUnidade


class UnidadePatch(Modelo):
    nome: str | None = Field(default=None, min_length=3, max_length=120)
    cidade: str | None = None
    formato: FormatoUnidade | None = None
    ativa: bool | None = None


class UnidadeOut(Modelo):
    id: int
    nome: str
    cidade: str
    uf: str
    formato: FormatoUnidade
    ativa: bool


class ProdutoIn(Modelo):
    nome: str = Field(min_length=2, max_length=120)
    descricao: str | None = Field(default=None, max_length=400)
    categoria: str = Field(min_length=2, max_length=40, examples=["TAPIOCAS"])
    preco_base: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    sazonal: bool = False
    exige_cozinha_completa: bool = False


class ProdutoPatch(Modelo):
    nome: str | None = Field(default=None, min_length=2, max_length=120)
    descricao: str | None = None
    categoria: str | None = None
    preco_base: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    sazonal: bool | None = None
    exige_cozinha_completa: bool | None = None


class ProdutoOut(Modelo):
    id: int
    nome: str
    descricao: str | None
    categoria: str
    preco_base: Dinheiro
    sazonal: bool
    exige_cozinha_completa: bool


class CardapioItemIn(Modelo):
    produto_id: int = Field(gt=0)
    preco: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    disponivel: bool = True
    disponivel_de: date | None = None
    disponivel_ate: date | None = None


class CardapioItemPatch(Modelo):
    preco: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=2)
    disponivel: bool | None = None
    disponivel_de: date | None = None
    disponivel_ate: date | None = None


class CardapioItemOut(Modelo):
    id: int
    produto_id: int
    nome: str
    categoria: str
    preco: Dinheiro
    disponivel_de: date | None
    disponivel_ate: date | None
    em_estoque: bool


class CampanhaIn(Modelo):
    codigo: str = Field(min_length=3, max_length=30, pattern=r"^[A-Za-z0-9_-]+$", examples=["SAOJOAO10"])
    descricao: str = Field(min_length=3, max_length=200)
    tipo_desconto: TipoDesconto
    valor: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    inicio: date
    fim: date
    unidade_id: int | None = None
    canal: CanalPedido | None = None
    valor_minimo: Decimal = Field(default=Decimal("0"), ge=0, max_digits=10, decimal_places=2)


class CampanhaOut(Modelo):
    id: int
    codigo: str
    descricao: str
    tipo_desconto: TipoDesconto
    valor: Dinheiro
    inicio: date
    fim: date
    unidade_id: int | None
    canal: CanalPedido | None
    valor_minimo: Dinheiro
    ativa: bool


# --- Estoque ---------------------------------------------------------------

class MovimentacaoIn(Modelo):
    produto_id: int = Field(gt=0)
    tipo: TipoMovimentacao = Field(description="ENTRADA, SAIDA ou AJUSTE (contagem física).")
    quantidade: int = Field(ge=0, le=100000)
    motivo: str | None = Field(default=None, max_length=200)


class MovimentacaoOut(Modelo):
    id: int
    produto_id: int
    tipo: TipoMovimentacao
    quantidade: int
    saldo_apos: int
    motivo: str | None
    pedido_id: int | None
    criado_em: datetime


class EstoqueOut(Modelo):
    produto_id: int
    produto: str
    quantidade: int
    atualizado_em: datetime


# --- Pedidos e pagamentos --------------------------------------------------

class ItemIn(Modelo):
    produto_id: int = Field(gt=0, examples=[1])
    quantidade: int = Field(gt=0, le=50, examples=[2])


class PedidoIn(Modelo):
    canal_pedido: CanalPedido = Field(description="Canal de origem (obrigatório): APP, TOTEM, BALCAO, PICKUP ou WEB.")
    unidade_id: int = Field(gt=0, examples=[1])
    itens: list[ItemIn] = Field(min_length=1, max_length=30)
    forma_pagamento: FormaPagamento = Field(examples=["PIX"])
    cliente_id: int | None = Field(default=None, description="Usado no balcão para pontuar o cliente.")
    codigo_cupom: str | None = Field(default=None, max_length=30)
    pontos_resgatar: int = Field(default=0, ge=0)
    observacao: str | None = Field(default=None, max_length=200)


class ItemOut(Modelo):
    produto_id: int
    quantidade: int
    preco_unitario: Dinheiro
    subtotal: Dinheiro


class PagamentoOut(Modelo):
    id: int
    pedido_id: int
    valor: Dinheiro
    forma: FormaPagamento
    status: StatusPagamento
    transacao_externa_id: str | None
    codigo_retorno: str | None
    mensagem_retorno: str | None
    chamadas_gateway: int
    criado_em: datetime


class PedidoOut(Modelo):
    id: int
    unidade_id: int
    cliente_id: int | None
    canal_pedido: CanalPedido
    status: StatusPedido
    forma_pagamento: FormaPagamento
    subtotal: Dinheiro
    desconto: Dinheiro
    total: Dinheiro
    pontos_resgatados: int
    observacao: str | None
    itens: list[ItemOut]
    pagamentos: list[PagamentoOut] = []
    criado_em: datetime
    atualizado_em: datetime


class StatusIn(Modelo):
    status: StatusPedido = Field(examples=["EM_PREPARO"])


class CancelamentoIn(Modelo):
    motivo: str | None = Field(default=None, max_length=200)


class PagamentoIn(Modelo):
    pedido_id: int = Field(gt=0)
    token_pagamento: str = Field(
        default="tok_aprovado", max_length=40,
        description="Token de teste do gateway simulado: tok_aprovado, tok_recusado, tok_pendente ou tok_indisponivel.",
    )


class PagamentoResultadoOut(Modelo):
    pagamento: PagamentoOut
    pedido_id: int
    status_pedido: StatusPedido
    mensagem: str


class WebhookIn(Modelo):
    transacao_id: str
    status: str = Field(examples=["APROVADO"])


# --- Fidelidade / relatórios / auditoria ----------------------------------

class SaldoOut(Modelo):
    pontos: int
    equivalente_em_reais: Dinheiro
    regra: str


class LancamentoOut(Modelo):
    id: int
    pedido_id: int | None
    tipo: TipoLancamento
    pontos: int
    descricao: str
    criado_em: datetime


class AuditoriaOut(Modelo):
    id: int
    usuario_id: int | None
    unidade_id: int | None
    acao: str
    entidade: str
    entidade_id: str | None
    detalhes: dict | None
    request_id: str | None
    criado_em: datetime
