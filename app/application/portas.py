"""Portas (interfaces) que a camada de aplicação usa e a infraestrutura implementa.

Trocar o gateway simulado por um provedor real (Mercado Pago, Stripe, Cielo...)
exige apenas uma nova classe que implemente GatewayPagamento.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class RespostaGateway:
    status: str  # APROVADO | RECUSADO | PENDENTE
    transacao_id: str
    codigo: str
    mensagem: str


class GatewayPagamento(ABC):
    @abstractmethod
    def cobrar(self, chave_idempotencia: str, valor: Decimal, forma: str, token: str) -> RespostaGateway:
        """Pode lançar TimeoutError/ConnectionError em falhas técnicas."""
