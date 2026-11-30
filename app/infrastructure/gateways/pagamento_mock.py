import uuid
from decimal import Decimal

from app.application.portas import GatewayPagamento, RespostaGateway


class GatewayPagamentoMock(GatewayPagamento):
    def __init__(self):
        # Guarda as respostas por chave de idempotência: reenviar a mesma
        # cobrança devolve o mesmo resultado, sem cobrar duas vezes.
        self._processados: dict[str, RespostaGateway] = {}

    def cobrar(self, chave_idempotencia: str, valor: Decimal, forma: str, token: str) -> RespostaGateway:
        if chave_idempotencia in self._processados:
            return self._processados[chave_idempotencia]

        if token == "tok_indisponivel":
            raise TimeoutError("Gateway de pagamento não respondeu dentro do tempo limite.")

        transacao = f"mock_{uuid.uuid4().hex[:16]}"
        if token == "tok_recusado":
            resposta = RespostaGateway("RECUSADO", transacao, "51", "Pagamento recusado pelo emissor: saldo insuficiente.")
        elif token == "tok_pendente":
            resposta = RespostaGateway("PENDENTE", transacao, "PENDING", "Aguardando confirmação do PIX.")
        elif token == "tok_aprovado":
            resposta = RespostaGateway("APROVADO", transacao, "00", "Pagamento aprovado.")
        else:
            resposta = RespostaGateway("RECUSADO", transacao, "14", "Token de pagamento inválido.")

        self._processados[chave_idempotencia] = resposta
        return resposta


_gateway = GatewayPagamentoMock()


def obter_gateway() -> GatewayPagamento:
    return _gateway
