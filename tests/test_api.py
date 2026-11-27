"""Testes de API. Os IDs (T01...) são os mesmos do Plano de Testes e da coleção Postman."""

import json

from app.application.pagamento_service import assinar
from tests.conftest import PEDIDO_APP

FORMATO_ERRO = {"error", "message", "details", "timestamp", "path", "requestId"}


def criar_pedido(client, headers, **extra):
    return client.post("/pedidos", headers=headers, json={**PEDIDO_APP, **extra})


def pagar(client, headers, pedido_id, token="tok_aprovado"):
    return client.post("/pagamentos", headers=headers, json={"pedidoId": pedido_id, "tokenPagamento": token})


# --- Autenticação e autorização -------------------------------------------

def test_T01_login_valido_retorna_token(client):
    r = client.post("/auth/login", json={"email": "cliente@raizes.com", "senha": "Cliente@123"})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tokenType"] == "Bearer" and corpo["accessToken"]
    assert corpo["user"]["perfil"] == "CLIENTE"
    assert "senhaHash" not in json.dumps(corpo)


def test_T02_login_senha_errada_401(client):
    r = client.post("/auth/login", json={"email": "cliente@raizes.com", "senha": "errada"})
    assert r.status_code == 401
    assert r.json()["error"] == "CREDENCIAIS_INVALIDAS"


def test_T03_sem_token_401_com_erro_padrao(client):
    r = client.get("/pedidos")
    assert r.status_code == 401
    assert set(r.json()) == FORMATO_ERRO
    assert r.json()["error"] == "TOKEN_AUSENTE"


def test_T04_perfil_sem_permissao_403(client, cliente):
    r = client.post("/unidades/1/estoque/movimentacoes", headers=cliente,
                    json={"produtoId": 1, "tipo": "ENTRADA", "quantidade": 10})
    assert r.status_code == 403
    assert r.json()["error"] == "PERFIL_SEM_PERMISSAO"


def test_T05_gerente_nao_acessa_outra_unidade_403(client, gerente):
    r = client.get("/unidades/2/estoque", headers=gerente)
    assert r.status_code == 403
    assert r.json()["error"] == "UNIDADE_SEM_PERMISSAO"


# --- Validação de dados ----------------------------------------------------

def test_T06_pedido_sem_canal_422(client, cliente):
    corpo = {k: v for k, v in PEDIDO_APP.items() if k != "canalPedido"}
    r = client.post("/pedidos", headers=cliente, json=corpo)
    assert r.status_code == 422
    assert r.json()["error"] == "VALIDACAO"
    assert any(d["field"] == "canalPedido" for d in r.json()["details"])


def test_T07_canal_invalido_e_quantidade_negativa_422(client, cliente):
    r = criar_pedido(client, cliente, canalPedido="DRONE", itens=[{"produtoId": 1, "quantidade": -1}])
    assert r.status_code == 422
    campos = {d["field"] for d in r.json()["details"]}
    assert {"canalPedido", "itens[0].quantidade"} <= campos


def test_T08_registro_email_invalido_422(client):
    r = client.post("/auth/registro", json={"nome": "Ana", "email": "ana-sem-arroba", "senha": "Senha@123"})
    assert r.status_code == 422
    assert r.json()["details"][0]["field"] == "email"


# --- Regras do fluxo principal --------------------------------------------

def test_T09_pedido_valido_criado_201(client, cliente):
    r = criar_pedido(client, cliente)
    assert r.status_code == 201
    corpo = r.json()
    assert corpo["status"] == "AGUARDANDO_PAGAMENTO"
    assert corpo["canalPedido"] == "APP"
    assert corpo["total"] == 46.80  # 2 x 18,90 + 9,00 (preços da unidade Recife)


def test_T10_produto_inexistente_404(client, cliente):
    r = criar_pedido(client, cliente, itens=[{"produtoId": 999, "quantidade": 1}])
    assert r.status_code == 404
    assert r.json()["error"] == "PRODUTO_NAO_ENCONTRADO"


def test_T11_unidade_inexistente_404(client, cliente):
    r = criar_pedido(client, cliente, unidadeId=999)
    assert r.status_code == 404
    assert r.json()["error"] == "UNIDADE_NAO_ENCONTRADA"


def test_T12_estoque_insuficiente_409_e_nada_baixado(client, cliente, gerente):
    r = criar_pedido(client, cliente, itens=[{"produtoId": 1, "quantidade": 1}, {"produtoId": 5, "quantidade": 4}])
    assert r.status_code == 409
    assert r.json()["error"] == "ESTOQUE_INSUFICIENTE"
    assert "disponível: 3" in r.json()["details"][0]["issue"]
    saldo = {e["produtoId"]: e["quantidade"] for e in client.get("/unidades/1/estoque", headers=gerente).json()["items"]}
    assert saldo[1] == 50  # transação desfeita: a tapioca também não foi baixada


def test_T13_estoque_baixa_ao_criar_pedido(client, cliente, gerente):
    criar_pedido(client, cliente)
    saldo = {e["produtoId"]: e["quantidade"] for e in client.get("/unidades/1/estoque", headers=gerente).json()["items"]}
    assert saldo[1] == 48 and saldo[6] == 49


def test_T14_filtrar_pedidos_por_canal(client, cliente, atendente):
    criar_pedido(client, cliente)
    criar_pedido(client, atendente, canalPedido="BALCAO")
    r = client.get("/pedidos?canalPedido=BALCAO", headers=atendente)
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert all(p["canalPedido"] == "BALCAO" for p in r.json()["items"])


def test_T15_cliente_nao_pode_usar_canal_balcao_403(client, cliente):
    r = criar_pedido(client, cliente, canalPedido="BALCAO")
    assert r.status_code == 403
    assert r.json()["error"] == "CANAL_NAO_PERMITIDO_PARA_PERFIL"


def test_T16_idempotency_key_nao_duplica_pedido(client, cliente):
    h = {**cliente, "Idempotency-Key": "totem-abc-123"}
    primeiro = criar_pedido(client, h)
    segundo = criar_pedido(client, h)
    assert primeiro.status_code == 201 and segundo.status_code == 200
    assert primeiro.json()["id"] == segundo.json()["id"]


# --- Pagamento mock e status ----------------------------------------------

def test_T17_pagamento_aprovado_atualiza_status_e_pontua(client, cliente):
    pid = criar_pedido(client, cliente).json()["id"]
    r = pagar(client, cliente, pid)
    assert r.status_code == 201
    assert r.json()["pagamento"]["status"] == "APROVADO"
    assert r.json()["statusPedido"] == "PAGO"
    assert client.get("/fidelidade/saldo", headers=cliente).json()["pontos"] == 46


def test_T18_pagamento_recusado_status_coerente(client, cliente):
    pid = criar_pedido(client, cliente).json()["id"]
    r = pagar(client, cliente, pid, "tok_recusado")
    assert r.status_code == 201
    assert r.json()["pagamento"]["status"] == "RECUSADO"
    assert r.json()["statusPedido"] == "PAGAMENTO_RECUSADO"
    assert "recusado" in r.json()["mensagem"].lower()


def test_T19_tres_recusas_cancelam_e_devolvem_estoque(client, cliente, gerente):
    pid = criar_pedido(client, cliente).json()["id"]
    for _ in range(3):
        r = pagar(client, cliente, pid, "tok_recusado")
    assert r.json()["statusPedido"] == "CANCELADO"
    saldo = {e["produtoId"]: e["quantidade"] for e in client.get("/unidades/1/estoque", headers=gerente).json()["items"]}
    assert saldo[1] == 50


def test_T20_gateway_indisponivel_503_pedido_continua_aguardando(client, cliente):
    pid = criar_pedido(client, cliente).json()["id"]
    r = pagar(client, cliente, pid, "tok_indisponivel")
    assert r.status_code == 503
    assert r.json()["error"] == "GATEWAY_INDISPONIVEL"
    assert client.get(f"/pedidos/{pid}", headers=cliente).json()["status"] == "AGUARDANDO_PAGAMENTO"
    assert pagar(client, cliente, pid).json()["statusPedido"] == "PAGO"  # nova tentativa funciona


def test_T21_pagar_pedido_ja_pago_409(client, cliente):
    pid = criar_pedido(client, cliente).json()["id"]
    pagar(client, cliente, pid)
    r = pagar(client, cliente, pid)
    assert r.status_code == 409 and r.json()["error"] == "PEDIDO_JA_PAGO"


def test_T22_pix_pendente_confirmado_por_webhook(client, cliente):
    pid = criar_pedido(client, cliente).json()["id"]
    pag = pagar(client, cliente, pid, "tok_pendente").json()["pagamento"]
    corpo = json.dumps({"transacaoId": pag["transacaoExternaId"], "status": "APROVADO"}).encode()
    falso = client.post("/pagamentos/webhook", content=corpo, headers={"X-Assinatura": "x"})
    assert falso.status_code == 401
    r = client.post("/pagamentos/webhook", content=corpo,
                    headers={"X-Assinatura": assinar(corpo), "Content-Type": "application/json"})
    assert r.status_code == 200 and r.json()["statusPedido"] == "PAGO"
    repetido = client.post("/pagamentos/webhook", content=corpo, headers={"X-Assinatura": assinar(corpo)})
    assert repetido.json()["processado"] is False  # idempotente


def test_T23_ciclo_cozinha_ate_entrega(client, cliente, cozinha, atendente):
    pid = criar_pedido(client, cliente).json()["id"]
    pagar(client, cliente, pid)
    for headers, status in ((cozinha, "EM_PREPARO"), (cozinha, "PRONTO"), (atendente, "ENTREGUE")):
        r = client.patch(f"/pedidos/{pid}/status", headers=headers, json={"status": status})
        assert r.status_code == 200 and r.json()["status"] == status


def test_T24_transicao_invalida_409(client, cliente, cozinha):
    pid = criar_pedido(client, cliente).json()["id"]
    r = client.patch(f"/pedidos/{pid}/status", headers=cozinha, json={"status": "EM_PREPARO"})
    assert r.status_code == 409 and r.json()["error"] == "TRANSICAO_DE_STATUS_INVALIDA"


def test_T25_cancelar_pedido_pago_exige_gerente_e_motivo(client, cliente, gerente):
    pid = criar_pedido(client, cliente).json()["id"]
    pagar(client, cliente, pid)
    assert client.post(f"/pedidos/{pid}/cancelar", headers=cliente, json={}).status_code == 403
    assert client.post(f"/pedidos/{pid}/cancelar", headers=gerente, json={}).status_code == 422
    r = client.post(f"/pedidos/{pid}/cancelar", headers=gerente, json={"motivo": "Cliente desistiu na fila"})
    assert r.status_code == 200 and r.json()["status"] == "CANCELADO"
    assert r.json()["pagamentos"][0]["status"] == "ESTORNADO"
    assert client.get("/fidelidade/saldo", headers=cliente).json()["pontos"] == 0


# --- Auditoria, fidelidade, cupons e LGPD ----------------------------------

def test_T26_acoes_sensiveis_geram_auditoria(client, cliente, cozinha, gerente):
    pid = criar_pedido(client, cliente).json()["id"]
    pagar(client, cliente, pid)
    client.patch(f"/pedidos/{pid}/status", headers=cozinha, json={"status": "EM_PREPARO"})
    r = client.get(f"/auditoria?entidade=pedido&entidadeId={pid}", headers=gerente)
    acoes = [a["acao"] for a in r.json()["items"]]
    assert {"PEDIDO_CRIADO", "PAGAMENTO_APROVADO", "STATUS_PEDIDO_ALTERADO"} <= set(acoes)
    assert all(a["requestId"] for a in r.json()["items"])


def test_T27_fidelidade_sem_consentimento_403(client):
    from tests.conftest import token

    h = token(client, "cliente2@raizes.com", "Cliente@123")
    r = client.get("/fidelidade/saldo", headers=h)
    assert r.status_code == 403 and r.json()["error"] == "CONSENTIMENTO_FIDELIDADE_NECESSARIO"


def test_T28_resgate_de_pontos(client, cliente):
    for _ in range(3):  # 3 pedidos de 46,80 = 138 pontos
        pid = criar_pedido(client, cliente).json()["id"]
        pagar(client, cliente, pid)
    r = criar_pedido(client, cliente, pontosResgatar=100)
    assert r.status_code == 201 and r.json()["desconto"] == 5.0
    assert client.get("/fidelidade/saldo", headers=cliente).json()["pontos"] == 38
    assert criar_pedido(client, cliente, pontosResgatar=50).status_code == 422


def test_T29_cupom_fora_do_canal_422(client, atendente):
    r = criar_pedido(client, atendente, canalPedido="BALCAO", codigoCupom="BEMVINDO5")
    assert r.status_code == 422 and r.json()["error"] == "CUPOM_INVALIDO"


def test_T30_lgpd_exportar_e_anonimizar(client):
    client.post("/auth/registro", json={"nome": "Joana Teste", "email": "joana@email.com", "senha": "Senha@123",
                                        "dataNascimento": "1990-05-10", "aceitaFidelidade": True})
    from tests.conftest import token

    h = token(client, "joana@email.com", "Senha@123")
    dados = client.get("/usuarios/me/dados", headers=h).json()
    assert dados["titular"]["dataNascimento"] is None  # minimização: sem consentimento de marketing
    assert client.delete("/usuarios/me", headers=h).status_code == 204
    assert client.post("/auth/login", json={"email": "joana@email.com", "senha": "Senha@123"}).status_code == 401


def test_T31_listagem_de_usuarios_mascara_email(client, admin):
    r = client.get("/usuarios?perfil=CLIENTE", headers=admin)
    assert r.status_code == 200
    assert all("***" in u["emailMascarado"] for u in r.json()["items"])


def test_T32_cardapio_reflete_formato_da_unidade(client):
    nomes = [i["nome"] for i in client.get("/unidades/3/cardapio?limit=50").json()["items"]]
    assert not any(n.startswith("Cuscuz") for n in nomes)  # quiosque sem cozinha completa
