# Raízes do Nordeste — API Back-end

API REST da rede de lanchonetes **Raízes do Nordeste**, desenvolvida para o Projeto Multidisciplinar
(trilha Back-end, UNINTER 2026). Atende os canais **App, Totem, Balcão, Pick-up e Web** com uma única
base de regras: cardápio por unidade, estoque local, pedidos, pagamento por serviço externo (simulado),
fidelidade com consentimento (LGPD), campanhas, auditoria e relatórios para a matriz.

- **Repositório:** https://github.com/joaocaironedev/raizes-do-nordeste-api
- **Swagger (local):** http://localhost:8000/docs · **OpenAPI JSON:** http://localhost:8000/openapi.json
- **Coleção Postman:** [`postman/raizes-do-nordeste.postman_collection.json`](postman/raizes-do-nordeste.postman_collection.json)
- **Diagramas (DER, casos de uso, classes, sequência, arquitetura):** [`docs/diagramas/`](docs/diagramas/)

## Fluxo crítico entregue (Fluxo A + estoque)

`POST /pedidos` (valida canal, unidade, cardápio do dia e **reserva o estoque**) →
`POST /pagamentos` (chama o gateway simulado, registra a tentativa) →
pedido vai para `PAGO` ou `PAGAMENTO_RECUSADO` →
`PATCH /pedidos/{id}/status` (`EM_PREPARO` → `PRONTO` → `ENTREGUE`).
Cancelamento devolve estoque e pontos; após 3 recusas o pedido é cancelado automaticamente.

## Tecnologias

| Item | Escolha |
|---|---|
| Linguagem | Python 3.13+ (testado em 3.14) |
| Framework | FastAPI (OpenAPI/Swagger gerado a partir do código) |
| Persistência | SQLAlchemy 2 (ORM) + Alembic (migrations) |
| Banco | PostgreSQL 16 (Docker) — ou SQLite para rodar sem instalar nada |
| Segurança | JWT (PyJWT), senha com bcrypt, perfis CLIENTE / ATENDENTE / COZINHA / GERENTE / ADMIN |
| Testes | pytest (32 testes automatizados) + coleção Postman |

## Como executar

### Opção 1 — Docker (PostgreSQL)

Requisito: Docker Desktop.

```bash
docker compose up --build
```

O container aplica as migrations, carrega o seed e sobe a API em http://localhost:8000/docs.

### Opção 2 — Local com Python (SQLite ou PostgreSQL)

Requisito: Python 3.13 ou superior.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # Windows: copy .env.example .env
# Para usar SQLite, troque no .env:  DATABASE_URL=sqlite:///./raizes.db

alembic upgrade head                      # cria as tabelas
python -m app.infrastructure.db.seed      # dados de demonstração
uvicorn app.main:app --reload             # http://localhost:8000/docs
```

### Variáveis de ambiente

| Variável | Para que serve | Exemplo |
|---|---|---|
| `DATABASE_URL` | Conexão com o banco | `postgresql+psycopg://raizes:raizes@localhost:5432/raizes` |
| `JWT_SECRET` | Chave de assinatura do token (mín. 32 caracteres) | gere com `python -c "import secrets;print(secrets.token_urlsafe(48))"` |
| `JWT_EXPIRA_MINUTOS` | Validade do token | `60` |
| `BCRYPT_ROUNDS` | Custo do hash de senha | `12` |
| `WEBHOOK_SECRET` | Segredo HMAC do webhook do gateway | igual à variável `webhookSecret` da coleção |
| `GATEWAY_RETENTATIVAS` | Novas tentativas em falha técnica do gateway | `2` |
| `MAX_TENTATIVAS_RECUSADAS` | Recusas até cancelar o pedido | `3` |

## Usuários do seed

| Perfil | E-mail | Senha | Unidade |
|---|---|---|---|
| ADMIN (matriz) | admin@raizes.com | Admin@123 | — |
| GERENTE | gerente.recife@raizes.com | Gerente@123 | 1 — Recife |
| GERENTE | gerente.fortaleza@raizes.com | Gerente@123 | 2 — Fortaleza |
| ATENDENTE | atendente.recife@raizes.com | Atendente@123 | 1 — Recife |
| COZINHA | cozinha.recife@raizes.com | Cozinha@123 | 1 — Recife |
| CLIENTE (aceitou fidelidade) | cliente@raizes.com | Cliente@123 | — |
| CLIENTE (não aceitou) | cliente2@raizes.com | Cliente@123 | — |

Unidades: **1** Recife (cozinha completa), **2** Fortaleza (completa, preços +5%), **3** São Paulo (quiosque, formato
reduzido: sem cuscuz). O bolo de macaxeira (produto 5) começa com só 3 unidades para demonstrar o erro 409.
Cupons: `BEMVINDO5` (R$ 5 no APP acima de R$ 30) e `SAOJOAO10` (10% em junho/julho).

### Gateway de pagamento simulado

O resultado depende do `tokenPagamento` enviado em `POST /pagamentos`, como nos "cartões de teste" dos gateways reais:

| Token | Resultado |
|---|---|
| `tok_aprovado` (padrão) | APROVADO → pedido `PAGO` e pontos creditados |
| `tok_recusado` | RECUSADO → pedido `PAGAMENTO_RECUSADO` (3ª recusa cancela) |
| `tok_pendente` | PENDENTE (PIX) → confirmação por `POST /pagamentos/webhook` com assinatura HMAC |
| `tok_indisponivel` | Gateway fora do ar → 3 tentativas com backoff → **503**, pedido continua aguardando |

## Como rodar os testes

**Automatizados (pytest)** — usam um SQLite temporário, não precisam de servidor:

```bash
pytest
```

**Coleção Postman / Newman** — com a API rodando e o banco **recém-criado com o seed**:

1. Postman → *Import* → `postman/raizes-do-nordeste.postman_collection.json`.
2. Confira a variável `baseUrl` (padrão `http://localhost:8000`).
3. *Run collection* na ordem das pastas (01 Auth → 06 Fidelidade/LGPD/Auditoria). Os tokens e IDs são salvos
   automaticamente nas variáveis da coleção.

Pela linha de comando: `npx newman run postman/raizes-do-nordeste.postman_collection.json`

## Padrão de erro

Toda falha (validação, regra de negócio, autenticação, erro interno) devolve o mesmo formato:

```json
{
  "error": "ESTOQUE_INSUFICIENTE",
  "message": "Não há quantidade suficiente para um ou mais itens.",
  "details": [{ "field": "itens[0].quantidade", "issue": "Produto 5 - disponível: 3" }],
  "timestamp": "2026-11-27T15:00:00Z",
  "path": "/pedidos",
  "requestId": "3f2c9d0e8b7a4c1d9e0f1a2b3c4d5e6f"
}
```

Status usados: 200, 201, 204, 401, 403, 404, 409, 422, 503.

## Estrutura do projeto

```
app/
├── domain/          # enums, erros e regras de negócio puras (status, descontos, pontos, canais)
├── application/     # casos de uso: pedido, pagamento, estoque, fidelidade, usuários/LGPD, catálogo, relatórios
├── infrastructure/  # banco (models, sessão, seed), gateway de pagamento simulado, auditoria
├── api/             # rotas, contratos (schemas), autenticação/autorização, tratamento de erros
├── core/            # configurações e segurança (JWT, bcrypt)
└── main.py          # app FastAPI, middleware de requestId e log
alembic/             # migrations
tests/               # pytest
postman/             # coleção de testes
docs/                # diagramas e evidências
```

## Principais endpoints

| Recurso | Endpoints |
|---|---|
| Auth | `POST /auth/registro`, `POST /auth/login` |
| Usuários / LGPD | `GET /usuarios/me`, `GET /usuarios/me/dados`, `PUT /usuarios/me/consentimentos`, `DELETE /usuarios/me`, `POST/GET /usuarios`, `GET /usuarios/{id}` |
| Unidades e cardápio | `GET/POST /unidades`, `GET/PATCH /unidades/{id}`, `GET/POST /unidades/{id}/cardapio`, `PATCH /unidades/{id}/cardapio/{itemId}` |
| Produtos | `GET/POST /produtos`, `GET/PATCH/DELETE /produtos/{id}` |
| Estoque | `GET /unidades/{id}/estoque`, `GET/POST /unidades/{id}/estoque/movimentacoes` |
| Pedidos | `POST/GET /pedidos?canalPedido=&status=&unidadeId=`, `GET /pedidos/{id}`, `PATCH /pedidos/{id}/status`, `POST /pedidos/{id}/cancelar` |
| Pagamentos | `POST /pagamentos`, `GET /pagamentos/{id}`, `POST /pagamentos/webhook` |
| Fidelidade | `GET /fidelidade/saldo`, `GET /fidelidade/extrato` |
| Campanhas | `GET /campanhas/vigentes`, `GET/POST /campanhas` |
| Matriz | `GET /relatorios/vendas?agruparPor=canal\|unidade\|produto`, `GET /auditoria` |
| Infra | `GET /health` |

A documentação completa (parâmetros, exemplos e códigos de status) está no Swagger.
