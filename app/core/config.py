"""Configurações da aplicação, lidas de variáveis de ambiente (ou do arquivo .env)."""

from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_nome: str = "Raízes do Nordeste API"
    ambiente: str = "local"

    # Banco: PostgreSQL no docker-compose; SQLite como alternativa sem instalação.
    database_url: str = "sqlite:///./raizes.db"

    # Autenticação
    jwt_secret: str = "chave-local-de-desenvolvimento-troque-em-producao-123"
    jwt_algoritmo: str = "HS256"
    jwt_expira_minutos: int = 60
    bcrypt_rounds: int = 12

    # Integração de pagamento (mock)
    webhook_secret: str = "segredo-webhook-local-troque-em-producao"
    gateway_timeout_segundos: float = 2.0
    gateway_retentativas: int = 2  # novas tentativas após a primeira falha técnica
    max_tentativas_recusadas: int = 3  # após 3 recusas o pedido é cancelado

    # Fidelidade: 1 ponto por real pago; cada 100 pontos valem R$ 5,00 de desconto
    pontos_por_real: int = 1
    pontos_por_bloco: int = 100
    valor_bloco_pontos: Decimal = Decimal("5.00")
    limite_desconto_pontos: Decimal = Decimal("0.50")  # no máximo 50% do pedido


@lru_cache
def get_settings() -> Settings:
    return Settings()
