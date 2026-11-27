"""Caso de uso central: realizar pedido, acompanhar, mudar status e cancelar."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.application import estoque_service, fidelidade_service
from app.application.usuario_service import PERFIS_DE_LOJA, garantir_acesso_unidade
from app.core.config import get_settings
from app.domain import regras
from app.domain.enums import CanalPedido, FormaPagamento, Perfil, StatusPagamento, StatusPedido
from app.domain.exceptions import AcessoNegado, Conflito, DadosInvalidos, NaoEncontrado
from app.infrastructure import auditoria
from app.infrastructure.db.models import Campanha, CardapioItem, ItemPedido, Pedido, Produto, Unidade, Usuario


@dataclass
class NovoPedido:
    unidade_id: int
    canal_pedido: CanalPedido
    itens: list[tuple[int, int]]  # (produto_id, quantidade)
    forma_pagamento: FormaPagamento
    cliente_id: int | None = None
    codigo_cupom: str | None = None
    pontos_resgatar: int = 0
    observacao: str | None = None


def _validar_cupom(db: Session, codigo: str, unidade_id: int, canal: CanalPedido, subtotal: Decimal,
                   hoje: date) -> Campanha:
    campanha = db.scalar(select(Campanha).where(Campanha.codigo == codigo.upper().strip()))
    motivo = None
    if not campanha or not campanha.ativa:
        motivo = "cupom inexistente ou inativo"
    elif not (campanha.inicio <= hoje <= campanha.fim):
        motivo = "fora do período da campanha"
    elif campanha.unidade_id and campanha.unidade_id != unidade_id:
        motivo = "não vale nesta unidade"
    elif campanha.canal and campanha.canal != canal:
        motivo = f"válido apenas no canal {campanha.canal}"
    elif subtotal < campanha.valor_minimo:
        motivo = f"pedido mínimo de R$ {campanha.valor_minimo}"
    if motivo:
        raise DadosInvalidos("Cupom não pode ser aplicado.", codigo="CUPOM_INVALIDO",
                             detalhes=[{"field": "codigoCupom", "issue": motivo}])
    return campanha


def criar(db: Session, ator: Usuario, dados: NovoPedido, idempotency_key: str | None) -> tuple[Pedido, bool]:
    """Retorna (pedido, criado_agora). Reenvio com a mesma Idempotency-Key devolve o pedido original."""
    if idempotency_key:
        chave = f"{ator.id}:{idempotency_key}"
        existente = db.scalar(select(Pedido).where(Pedido.idempotency_key == chave))
        if existente:
            return existente, False
    else:
        chave = None

    regras.validar_canal_para_perfil(ator.perfil, dados.canal_pedido)
    unidade = db.get(Unidade, dados.unidade_id)
    if not unidade or not unidade.ativa:
        raise NaoEncontrado(f"Unidade {dados.unidade_id} não encontrada ou inativa.", codigo="UNIDADE_NAO_ENCONTRADA")

    if ator.perfil == Perfil.CLIENTE:
        cliente_id = ator.id
    else:
        garantir_acesso_unidade(ator, unidade.id)
        cliente_id = dados.cliente_id  # balcão: cliente pode informar a conta para pontuar
        if cliente_id:
            cliente = db.get(Usuario, cliente_id)
            if not cliente or cliente.perfil != Perfil.CLIENTE or not cliente.ativo:
                raise NaoEncontrado("Cliente informado não encontrado.", codigo="CLIENTE_NAO_ENCONTRADO")

    # Itens repetidos são somados; o preço vem SEMPRE do cardápio da unidade (nunca do cliente).
    quantidades: dict[int, int] = {}
    for produto_id, qtd in dados.itens:
        quantidades[produto_id] = quantidades.get(produto_id, 0) + qtd

    hoje = date.today()
    linhas, subtotal = [], Decimal("0")
    for indice, (produto_id, qtd) in enumerate(quantidades.items()):
        produto = db.get(Produto, produto_id)
        if not produto or not produto.ativo:
            raise NaoEncontrado(f"Produto {produto_id} não encontrado.", codigo="PRODUTO_NAO_ENCONTRADO",
                                detalhes=[{"field": f"itens[{indice}].produtoId", "issue": "inexistente"}])
        item_cardapio = db.scalar(select(CardapioItem).where(
            CardapioItem.unidade_id == unidade.id, CardapioItem.produto_id == produto_id))
        if not item_cardapio or not regras.item_disponivel_em(
            item_cardapio.disponivel, item_cardapio.disponivel_de, item_cardapio.disponivel_ate, hoje
        ):
            raise Conflito(f"{produto.nome} não está disponível nesta unidade hoje.",
                           codigo="PRODUTO_INDISPONIVEL_NA_UNIDADE",
                           detalhes=[{"field": f"itens[{indice}].produtoId", "issue": "fora do cardápio da unidade"}])
        valor = regras.dinheiro(item_cardapio.preco * qtd)
        subtotal += valor
        linhas.append(ItemPedido(produto_id=produto_id, quantidade=qtd, preco_unitario=item_cardapio.preco,
                                 subtotal=valor))

    desconto, campanha = Decimal("0"), None
    if dados.codigo_cupom:
        campanha = _validar_cupom(db, dados.codigo_cupom, unidade.id, dados.canal_pedido, subtotal, hoje)
        desconto = regras.calcular_desconto_campanha(subtotal, campanha.tipo_desconto, campanha.valor)

    pontos = dados.pontos_resgatar or 0
    if pontos:
        if not cliente_id:
            raise DadosInvalidos("Resgate de pontos exige um cliente identificado.", codigo="CLIENTE_OBRIGATORIO")
        fidelidade_service.exigir_consentimento(db, cliente_id)
        cfg = get_settings()
        desconto += regras.calcular_desconto_pontos(
            pontos, fidelidade_service.saldo(db, cliente_id), subtotal - desconto,
            cfg.pontos_por_bloco, cfg.valor_bloco_pontos, cfg.limite_desconto_pontos)

    pedido = Pedido(
        unidade_id=unidade.id, cliente_id=cliente_id, criado_por_id=ator.id, canal_pedido=dados.canal_pedido,
        status=StatusPedido.AGUARDANDO_PAGAMENTO, forma_pagamento=dados.forma_pagamento,
        subtotal=regras.dinheiro(subtotal), desconto=regras.dinheiro(desconto),
        total=regras.dinheiro(subtotal - desconto), campanha_id=campanha.id if campanha else None,
        pontos_resgatados=pontos, idempotency_key=chave, observacao=dados.observacao, itens=linhas,
    )
    db.add(pedido)
    db.flush()
    estoque_service.reservar_itens(db, unidade.id, quantidades, ator.id, pedido.id)
    if pontos:
        fidelidade_service.debitar_resgate(db, cliente_id, pedido.id, pontos)
    auditoria.registrar(db, "PEDIDO_CRIADO", "pedido", pedido.id, ator.id, unidade.id,
                        {"canalPedido": dados.canal_pedido.value, "total": str(pedido.total),
                         "itens": len(linhas), "cupom": campanha.codigo if campanha else None})
    db.commit()
    return pedido, True


def _pode_ver(ator: Usuario, pedido: Pedido) -> bool:
    if ator.perfil == Perfil.ADMIN:
        return True
    if ator.perfil == Perfil.CLIENTE:
        return pedido.cliente_id == ator.id
    return ator.perfil in PERFIS_DE_LOJA and ator.unidade_id == pedido.unidade_id


def obter(db: Session, ator: Usuario, pedido_id: int) -> Pedido:
    pedido = db.get(Pedido, pedido_id)
    # Pedido de outra pessoa responde 404 (e não 403) para não revelar que o ID existe.
    if not pedido or not _pode_ver(ator, pedido):
        raise NaoEncontrado(f"Pedido {pedido_id} não encontrado.", codigo="PEDIDO_NAO_ENCONTRADO")
    return pedido


def listar(db: Session, ator: Usuario, page: int, limit: int, canal: CanalPedido | None,
           status: StatusPedido | None, unidade_id: int | None):
    filtros = []
    if ator.perfil == Perfil.CLIENTE:
        filtros.append(Pedido.cliente_id == ator.id)
    elif ator.perfil in PERFIS_DE_LOJA:
        if unidade_id and unidade_id != ator.unidade_id:
            raise AcessoNegado("Você não tem acesso a esta unidade.", codigo="UNIDADE_SEM_PERMISSAO")
        filtros.append(Pedido.unidade_id == ator.unidade_id)
    elif unidade_id:
        filtros.append(Pedido.unidade_id == unidade_id)
    if canal:
        filtros.append(Pedido.canal_pedido == canal)
    if status:
        filtros.append(Pedido.status == status)
    total = db.scalar(select(func.count()).select_from(Pedido).where(*filtros))
    itens = db.scalars(select(Pedido).where(*filtros).order_by(desc(Pedido.id))
                       .offset((page - 1) * limit).limit(limit)).all()
    return itens, total


def mudar_status(db: Session, ator: Usuario, pedido_id: int, novo: StatusPedido) -> Pedido:
    pedido = obter(db, ator, pedido_id)
    if ator.perfil == Perfil.CLIENTE:
        raise AcessoNegado("Clientes não alteram o status do pedido.")
    anterior = pedido.status
    regras.validar_mudanca_manual(anterior, novo, ator.perfil)
    pedido.status = novo
    auditoria.registrar(db, "STATUS_PEDIDO_ALTERADO", "pedido", pedido.id, ator.id, pedido.unidade_id,
                        {"de": anterior.value, "para": novo.value})
    db.commit()
    return pedido


def efetivar_cancelamento(db: Session, pedido: Pedido, ator_id: int | None, motivo: str) -> None:
    """Devolve estoque e pontos; marca pagamento aprovado como ESTORNADO. Não faz commit."""
    anterior = pedido.status
    estoque_service.devolver_itens(db, pedido, ator_id)
    fidelidade_service.estornar_pedido(db, pedido)
    for pag in pedido.pagamentos:
        if pag.status == StatusPagamento.APROVADO:
            pag.status = StatusPagamento.ESTORNADO  # em produção: chamada de estorno ao gateway
    pedido.status = StatusPedido.CANCELADO
    auditoria.registrar(db, "PEDIDO_CANCELADO", "pedido", pedido.id, ator_id, pedido.unidade_id,
                        {"statusAnterior": anterior.value, "motivo": motivo})


def cancelar(db: Session, ator: Usuario, pedido_id: int, motivo: str | None) -> Pedido:
    pedido = obter(db, ator, pedido_id)
    regras.validar_cancelamento(pedido.status, ator.perfil, pedido.cliente_id == ator.id, motivo)
    efetivar_cancelamento(db, pedido, ator.id, motivo or "cancelado antes do pagamento")
    db.commit()
    return pedido
