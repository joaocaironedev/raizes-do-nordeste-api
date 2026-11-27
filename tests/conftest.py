"""Cada teste roda num banco SQLite novo, já com o seed aplicado."""

import os
import tempfile

_arquivo = os.path.join(tempfile.mkdtemp(), "teste.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_arquivo}"
os.environ["BCRYPT_ROUNDS"] = "4"  # hash mais rápido só nos testes

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.infrastructure.db import models  # noqa: E402,F401
from app.infrastructure.db.base import Base, SessionLocal, engine  # noqa: E402
from app.infrastructure.db.seed import popular  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as sessao:
        popular(sessao)
    with TestClient(app) as c:
        yield c


def token(client: TestClient, email: str, senha: str) -> dict:
    resp = client.post("/auth/login", json={"email": email, "senha": senha})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['accessToken']}"}


@pytest.fixture()
def cliente(client):
    return token(client, "cliente@raizes.com", "Cliente@123")


@pytest.fixture()
def cozinha(client):
    return token(client, "cozinha.recife@raizes.com", "Cozinha@123")


@pytest.fixture()
def atendente(client):
    return token(client, "atendente.recife@raizes.com", "Atendente@123")


@pytest.fixture()
def gerente(client):
    return token(client, "gerente.recife@raizes.com", "Gerente@123")


@pytest.fixture()
def admin(client):
    return token(client, "admin@raizes.com", "Admin@123")


PEDIDO_APP = {
    "canalPedido": "APP",
    "unidadeId": 1,
    "itens": [{"produtoId": 1, "quantidade": 2}, {"produtoId": 6, "quantidade": 1}],
    "formaPagamento": "PIX",
}
