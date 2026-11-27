"""Erros de negócio.

O domínio não conhece HTTP: cada classe representa um *tipo* de falha e a camada
de API (app/api/errors.py) decide o status code correspondente.
"""


class ErroDominio(Exception):
    codigo = "ERRO_DE_NEGOCIO"

    def __init__(self, mensagem: str, codigo: str | None = None, detalhes: list[dict] | None = None):
        super().__init__(mensagem)
        self.mensagem = mensagem
        if codigo:
            self.codigo = codigo
        self.detalhes = detalhes or []


class NaoAutenticado(ErroDominio):
    codigo = "NAO_AUTENTICADO"


class AcessoNegado(ErroDominio):
    codigo = "ACESSO_NEGADO"


class NaoEncontrado(ErroDominio):
    codigo = "RECURSO_NAO_ENCONTRADO"


class Conflito(ErroDominio):
    """Viola uma regra de negócio com o estado atual (ex.: estoque insuficiente)."""

    codigo = "CONFLITO"


class DadosInvalidos(ErroDominio):
    """Requisição bem formada, mas semanticamente inválida (ex.: cupom vencido)."""

    codigo = "DADOS_INVALIDOS"


class ServicoExternoIndisponivel(ErroDominio):
    codigo = "SERVICO_EXTERNO_INDISPONIVEL"
