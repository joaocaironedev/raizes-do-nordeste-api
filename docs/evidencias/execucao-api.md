# Evidências de execução da API (requisições reais)

Gerado contra a API local recém-criada (migration + seed). Cada bloco mostra a requisição e a resposta recebida.

| ID | Cenário | Requisição | HTTP |
|---|---|---|---|
| T01 | Login válido | `POST /auth/login` | 200 |
| T03 | Acesso sem token | `GET /pedidos` | 401 |
| T04 | Perfil sem permissão (cliente movimentando estoque) | `POST /unidades/1/estoque/movimentacoes` | 403 |
| T06 | Pedido sem canalPedido | `POST /pedidos` | 422 |
| T09 | Pedido válido pelo TOTEM | `POST /pedidos` | 201 |
| T10 | Produto inexistente | `POST /pedidos` | 404 |
| T12 | Estoque insuficiente | `POST /pedidos` | 409 |
| T17 | Pagamento mock aprovado | `POST /pagamentos` | 201 |
| T23 | Cozinha inicia preparo | `PATCH /pedidos/1/status` | 200 |
| T09b | Segundo pedido (para recusa) | `POST /pedidos` | 201 |
| T18 | Pagamento mock recusado | `POST /pagamentos` | 201 |
| T20 | Gateway indisponível (retentativas esgotadas) | `POST /pagamentos` | 503 |
| T14 | Filtrar pedidos por canal | `GET /pedidos` | 200 |
| T26 | Auditoria do pedido | `GET /auditoria` | 200 |
| — | Saldo de fidelidade após pagamento | `GET /fidelidade/saldo` | 200 |

## T01 — Login válido

**POST /auth/login** → **HTTP 200**

Requisição:
```json
{
  "email": "cliente@raizes.com",
  "senha": "Cliente@123"
}
```
Resposta:
```json
{
  "accessToken": "eyJhbGciOiJIUzI1NiIsInR5...(truncado)",
  "tokenType": "Bearer",
  "expiresIn": 3600,
  "user": {
    "id": 6,
    "nome": "Cliente Demonstração",
    "perfil": "CLIENTE",
    "unidadeId": null
  }
}
```

## T03 — Acesso sem token

**GET /pedidos** → **HTTP 401**

Resposta:
```json
{
  "error": "TOKEN_AUSENTE",
  "message": "Token de acesso não informado.",
  "details": [],
  "timestamp": "2026-11-27T16:18:43Z",
  "path": "/pedidos",
  "requestId": "521d032463cc4b0e8d16ed864b733384"
}
```

## T04 — Perfil sem permissão (cliente movimentando estoque)

**POST /unidades/1/estoque/movimentacoes** → **HTTP 403**

Requisição:
```json
{
  "produtoId": 1,
  "tipo": "ENTRADA",
  "quantidade": 10
}
```
Resposta:
```json
{
  "error": "PERFIL_SEM_PERMISSAO",
  "message": "Esta operação exige um dos perfis: GERENTE, ADMIN.",
  "details": [],
  "timestamp": "2026-11-27T16:18:43Z",
  "path": "/unidades/1/estoque/movimentacoes",
  "requestId": "2aa66ab214cc4e85b5d4d3eb08604dbc"
}
```

## T06 — Pedido sem canalPedido

**POST /pedidos** → **HTTP 422**

Requisição:
```json
{
  "unidadeId": 1,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2
    },
    {
      "produtoId": 6,
      "quantidade": 1
    }
  ],
  "formaPagamento": "PIX"
}
```
Resposta:
```json
{
  "error": "VALIDACAO",
  "message": "Um ou mais campos são inválidos.",
  "details": [
    {
      "field": "canalPedido",
      "issue": "Field required"
    }
  ],
  "timestamp": "2026-11-27T16:18:43Z",
  "path": "/pedidos",
  "requestId": "0c1e99e4641748339f66d5c3783d88ca"
}
```

## T09 — Pedido válido pelo TOTEM

**POST /pedidos** → **HTTP 201**

Requisição:
```json
{
  "canalPedido": "TOTEM",
  "unidadeId": 1,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2
    },
    {
      "produtoId": 6,
      "quantidade": 1
    }
  ],
  "formaPagamento": "PIX"
}
```
Resposta:
```json
{
  "id": 1,
  "unidadeId": 1,
  "clienteId": 6,
  "canalPedido": "TOTEM",
  "status": "AGUARDANDO_PAGAMENTO",
  "formaPagamento": "PIX",
  "subtotal": 46.8,
  "desconto": 0.0,
  "total": 46.8,
  "pontosResgatados": 0,
  "observacao": null,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2,
      "precoUnitario": 18.9,
      "subtotal": 37.8
    },
    {
      "produtoId": 6,
      "quantidade": 1,
      "precoUnitario": 9.0,
      "subtotal": 9.0
    }
  ],
  "pagamentos": [],
  "criadoEm": "2026-11-27T16:18:43.426650Z",
  "atualizadoEm": "2026-11-27T16:18:43.426659Z"
}
```

## T10 — Produto inexistente

**POST /pedidos** → **HTTP 404**

Requisição:
```json
{
  "canalPedido": "TOTEM",
  "unidadeId": 1,
  "itens": [
    {
      "produtoId": 999,
      "quantidade": 1
    }
  ],
  "formaPagamento": "PIX"
}
```
Resposta:
```json
{
  "error": "PRODUTO_NAO_ENCONTRADO",
  "message": "Produto 999 não encontrado.",
  "details": [
    {
      "field": "itens[0].produtoId",
      "issue": "inexistente"
    }
  ],
  "timestamp": "2026-11-27T16:18:43Z",
  "path": "/pedidos",
  "requestId": "a824537e8fb44b6a910cadd3102b54c2"
}
```

## T12 — Estoque insuficiente

**POST /pedidos** → **HTTP 409**

Requisição:
```json
{
  "canalPedido": "TOTEM",
  "unidadeId": 1,
  "itens": [
    {
      "produtoId": 5,
      "quantidade": 4
    }
  ],
  "formaPagamento": "PIX"
}
```
Resposta:
```json
{
  "error": "ESTOQUE_INSUFICIENTE",
  "message": "Não há quantidade suficiente para um ou mais itens.",
  "details": [
    {
      "field": "itens[0].quantidade",
      "issue": "Produto 5 - disponível: 3"
    }
  ],
  "timestamp": "2026-11-27T16:18:43Z",
  "path": "/pedidos",
  "requestId": "06b6f4cf4e62496a86ac543586622522"
}
```

## T17 — Pagamento mock aprovado

**POST /pagamentos** → **HTTP 201**

Requisição:
```json
{
  "pedidoId": 1,
  "tokenPagamento": "tok_aprovado"
}
```
Resposta:
```json
{
  "pagamento": {
    "id": 1,
    "pedidoId": 1,
    "valor": 46.8,
    "forma": "PIX",
    "status": "APROVADO",
    "transacaoExternaId": "mock_8135d7e9d5d14630",
    "codigoRetorno": "00",
    "mensagemRetorno": "Pagamento aprovado.",
    "chamadasGateway": 1,
    "criadoEm": "2026-11-27T16:18:43.517739Z"
  },
  "pedidoId": 1,
  "statusPedido": "PAGO",
  "mensagem": "Pagamento aprovado. Pedido enviado para a cozinha."
}
```

## T23 — Cozinha inicia preparo

**PATCH /pedidos/1/status** → **HTTP 200**

Requisição:
```json
{
  "status": "EM_PREPARO"
}
```
Resposta:
```json
{
  "id": 1,
  "unidadeId": 1,
  "clienteId": 6,
  "canalPedido": "TOTEM",
  "status": "EM_PREPARO",
  "formaPagamento": "PIX",
  "subtotal": 46.8,
  "desconto": 0.0,
  "total": 46.8,
  "pontosResgatados": 0,
  "observacao": null,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2,
      "precoUnitario": 18.9,
      "subtotal": 37.8
    },
    {
      "produtoId": 6,
      "quantidade": 1,
      "precoUnitario": 9.0,
      "subtotal": 9.0
    }
  ],
  "pagamentos": [
    {
      "id": 1,
      "pedidoId": 1,
      "valor": 46.8,
      "forma": "PIX",
      "status": "APROVADO",
      "transacaoExternaId": "mock_8135d7e9d5d14630",
      "codigoRetorno": "00",
      "mensagemRetorno": "Pagamento aprovado.",
      "chamadasGateway": 1,
      "criadoEm": "2026-11-27T16:18:43.517739"
    }
  ],
  "criadoEm": "2026-11-27T16:18:43.426650",
  "atualizadoEm": "2026-11-27T16:18:43.570715Z"
}
```

## T09b — Segundo pedido (para recusa)

**POST /pedidos** → **HTTP 201**

Requisição:
```json
{
  "canalPedido": "TOTEM",
  "unidadeId": 1,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2
    },
    {
      "produtoId": 6,
      "quantidade": 1
    }
  ],
  "formaPagamento": "PIX"
}
```
Resposta:
```json
{
  "id": 2,
  "unidadeId": 1,
  "clienteId": 6,
  "canalPedido": "TOTEM",
  "status": "AGUARDANDO_PAGAMENTO",
  "formaPagamento": "PIX",
  "subtotal": 46.8,
  "desconto": 0.0,
  "total": 46.8,
  "pontosResgatados": 0,
  "observacao": null,
  "itens": [
    {
      "produtoId": 1,
      "quantidade": 2,
      "precoUnitario": 18.9,
      "subtotal": 37.8
    },
    {
      "produtoId": 6,
      "quantidade": 1,
      "precoUnitario": 9.0,
      "subtotal": 9.0
    }
  ],
  "pagamentos": [],
  "criadoEm": "2026-11-27T16:18:43.608412Z",
  "atualizadoEm": "2026-11-27T16:18:43.608418Z"
}
```

## T18 — Pagamento mock recusado

**POST /pagamentos** → **HTTP 201**

Requisição:
```json
{
  "pedidoId": 2,
  "tokenPagamento": "tok_recusado"
}
```
Resposta:
```json
{
  "pagamento": {
    "id": 2,
    "pedidoId": 2,
    "valor": 46.8,
    "forma": "PIX",
    "status": "RECUSADO",
    "transacaoExternaId": "mock_47bdaf4a891f4a60",
    "codigoRetorno": "51",
    "mensagemRetorno": "Pagamento recusado pelo emissor: saldo insuficiente.",
    "chamadasGateway": 1,
    "criadoEm": "2026-11-27T16:18:43.652448Z"
  },
  "pedidoId": 2,
  "statusPedido": "PAGAMENTO_RECUSADO",
  "mensagem": "Pagamento recusado. Tente outra forma de pagamento."
}
```

## T20 — Gateway indisponível (retentativas esgotadas)

**POST /pagamentos** → **HTTP 503**

Requisição:
```json
{
  "pedidoId": 2,
  "tokenPagamento": "tok_indisponivel"
}
```
Resposta:
```json
{
  "error": "GATEWAY_INDISPONIVEL",
  "message": "O serviço de pagamento está indisponível. O pedido continua reservado; tente novamente.",
  "details": [],
  "timestamp": "2026-11-27T16:18:44Z",
  "path": "/pagamentos",
  "requestId": "a901dccb4cb14c2fabe06f39852dcc3e"
}
```

## T14 — Filtrar pedidos por canal

**GET /pedidos?canalPedido=TOTEM&page=1&limit=5** → **HTTP 200**

Resposta:
```json
{
  "items": [
    {
      "id": 2,
      "unidadeId": 1,
      "clienteId": 6,
      "canalPedido": "TOTEM",
      "status": "PAGAMENTO_RECUSADO",
      "formaPagamento": "PIX",
      "subtotal": 46.8,
      "desconto": 0.0,
      "total": 46.8,
      "pontosResgatados": 0,
      "observacao": null,
      "itens": [
        {
          "produtoId": 1,
          "quantidade": 2,
          "precoUnitario": 18.9,
          "subtotal": 37.8
        },
        {
          "produtoId": 6,
          "quantidade": 1,
          "precoUnitario": 9.0,
          "subtotal": 9.0
        }
      ],
      "pagamentos": [
        {
          "id": 2,
          "pedidoId": 2,
          "valor": 46.8,
          "forma": "PIX",
          "status": "RECUSADO",
          "transacaoExternaId": "mock_47bdaf4a891f4a60",
          "codigoRetorno": "51",
          "mensagemRetorno": "Pagamento recusado pelo emissor: saldo insuficiente.",
          "chamadasGateway": 1,
          "criadoEm": "2026-11-27T16:18:43.652448"
        },
        {
          "id": 3,
          "pedidoId": 2,
          "valor": 46.8,
          "forma": "PIX",
          "status": "ERRO",
          "transacaoExternaId": null,
          "codigoRetorno": null,
          "mensagemRetorno": "Gateway de pagamento não respondeu dentro do tempo limite.",
          "chamadasGateway": 3,
          "criadoEm": "2026-11-27T16:18:43.807287"
        }
      ],
      "criadoEm": "2026-11-27T16:18:43.608412",
      "atualizadoEm": "2026-11-27T16:18:43.655847"
    },
    {
      "id": 1,
      "unidadeId": 1,
      "clienteId": 6,
      "canalPedido": "TOTEM",
      "status": "EM_PREPARO",
      "formaPagamento": "PIX",
      "subtotal": 46.8,
      "desconto": 0.0,
      "total": 46.8,
      "pontosResgatados": 0,
      "observacao": null,
      "itens": [
        {
          "produtoId": 1,
          "quantidade": 2,
          "precoUnitario": 18.9,
          "subtotal": 37.8
        },
        {
          "produtoId": 6,
          "quantidade": 1,
          "precoUnitario": 9.0,
          "subtotal": 9.0
        }
      ],
      "pagamentos": [
        {
          "id": 1,
          "pedidoId": 1,
          "valor": 46.8,
          "forma": "PIX",
          "status": "APROVADO",
          "transacaoExternaId": "mock_8135d7e9d5d14630",
          "codigoRetorno": "00",
          "mensagemRetorno": "Pagamento aprovado.",
          "chamadasGateway": 1,
          "criadoEm": "2026-11-27T16:18:43.517739"
        }
      ],
   
```

## T26 — Auditoria do pedido

**GET /auditoria?entidade=pedido&entidadeId=1** → **HTTP 200**

Resposta:
```json
{
  "items": [
    {
      "id": 3,
      "usuarioId": 5,
      "unidadeId": 1,
      "acao": "STATUS_PEDIDO_ALTERADO",
      "entidade": "pedido",
      "entidadeId": "1",
      "detalhes": {
        "de": "PAGO",
        "para": "EM_PREPARO"
      },
      "requestId": "f00cc46917eb4b40b2b5a9cd4e377271",
      "criadoEm": "2026-11-27T16:18:43.568907"
    },
    {
      "id": 2,
      "usuarioId": 6,
      "unidadeId": 1,
      "acao": "PAGAMENTO_APROVADO",
      "entidade": "pedido",
      "entidadeId": "1",
      "detalhes": {
        "pagamentoId": 1,
        "valor": "46.80",
        "pontosCreditados": 46
      },
      "requestId": "582b847afb7e498bbf23a082fca08955",
      "criadoEm": "2026-11-27T16:18:43.524163"
    },
    {
      "id": 1,
      "usuarioId": 6,
      "unidadeId": 1,
      "acao": "PEDIDO_CRIADO",
      "entidade": "pedido",
      "entidadeId": "1",
      "detalhes": {
        "canalPedido": "TOTEM",
        "total": "46.80",
        "itens": 2,
        "cupom": null
      },
      "requestId": "98f1060163c84daf9b834338dd00f9b7",
      "criadoEm": "2026-11-27T16:18:43.437151"
    }
  ],
  "page": 1,
  "limit": 10,
  "total": 3
}
```

## — — Saldo de fidelidade após pagamento

**GET /fidelidade/saldo** → **HTTP 200**

Resposta:
```json
{
  "pontos": 46,
  "equivalenteEmReais": 0.0,
  "regra": "1 ponto por real pago; cada 100 pontos valem R$ 5.00 (até 50% do pedido)."
}
```
