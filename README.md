<p align="center"><img src="docs/banner.png" alt="Mini E-commerce API" width="100%"></p>

<p align="center"><a href="https://github.com/nyczindev/mini-ecommerce-api/actions/workflows/tests.yml"><img alt="tests" src="https://github.com/nyczindev/mini-ecommerce-api/actions/workflows/tests.yml/badge.svg?branch=main"></a> <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a></p>

Loja demonstrativa completa em **FastAPI + SQLite**: cadastro com senha
hasheada, catálogo, carrinho, pedidos e checkout com pagamento
**simulado** — nenhuma cobrança real, nenhuma chave de gateway.

![Vitrine da loja](docs/screenshot.png)

## O problema

Projetos de estudo costumam parar no CRUD. Uma loja de verdade junta
várias peças ao mesmo tempo: autenticação, estoque, carrinho por
usuário, pedido com itens e confirmação. Este projeto monta esse
fluxo inteiro, pequeno o bastante para ler de ponta a ponta.

## Funcionalidades

- 🔐 `POST /auth/cadastro` e `POST /auth/login` — senha com hash
  PBKDF2-SHA256 (200 mil iterações, salt por usuário), token Bearer
- 🛍️ `GET /produtos` — catálogo com busca (`?busca=mouse`), preço em
  reais e estoque; `GET /produtos/{id}`
- 🛒 `POST /carrinho/itens`, `GET /carrinho`,
  `DELETE /carrinho/itens/{id}` — carrinho por usuário, respeitando estoque
- 💳 `POST /checkout` — pagamento **simulado**: cartão de teste
  `4242...` aprova, `4000...0002` recusa; aprovado baixa o estoque,
  limpa o carrinho e gera e-mail de confirmação simulado (log + tabela
  `emails_simulados`, nada é enviado)
- 📦 `GET /pedidos` — histórico de pedidos do usuário
- 🖥️ `GET /` — vitrine HTML do catálogo; `GET /health` — health check
- ✅ 10 testes automatizados cobrindo auth, estoque, checkout aprovado
  e recusado; CI em Python 3.10 e 3.12

## Como rodar

```bash
git clone https://github.com/nyczindev/mini-ecommerce-api.git
cd mini-ecommerce-api
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abra http://localhost:8000 (vitrine) e http://localhost:8000/docs
(documentação interativa). Com Docker: `docker build -t loja . &&
docker run -p 8000:8000 loja`.

## Demo rápida (terminal)

```bash
TOKEN=$(curl -s -X POST localhost:8000/auth/cadastro \
  -H 'Content-Type: application/json' \
  -d '{"nome":"Ana","email":"ana@exemplo.com","senha":"senha-forte-123"}' \
  | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s localhost:8000/produtos
curl -s -X POST localhost:8000/carrinho/itens \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"produto_id":1,"quantidade":1}'
curl -s -X POST localhost:8000/checkout \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"cartao_teste":"4242424242424242"}'
```

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest -q   # 10 testes
```

## Tecnologias

Python 3.10+ · FastAPI · Pydantic · SQLite (`sqlite3`, sem ORM) ·
pytest + TestClient · Docker

## Limites honestos

É um projeto de portfólio/estudo: sem gateway de pagamento real, sem
envio de e-mail real, token simples sem expiração e catálogo de
exemplo. Nada aqui processa dinheiro de verdade.

## Changelog

- **v1.0.0** — primeira versão: auth, catálogo, carrinho, pedidos,
  checkout e e-mail simulados, vitrine, testes, CI e Docker.

## Próximos passos

- Expiração e revogação de token.
- Paginação do catálogo e dos pedidos.
- Testes de concorrência na baixa de estoque.
