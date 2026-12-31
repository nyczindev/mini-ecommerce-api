import os, tempfile
os.environ["ECOMMERCE_DB"] = tempfile.mktemp(suffix=".db")
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)

def auth(email="ana@exemplo.com"):
    r = c.post("/auth/cadastro", json={"nome":"Ana","email":email,"senha":"senha-forte-123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

def test_health_e_catalogo():
    assert c.get("/health").json() == {"status":"ok"}
    produtos = c.get("/produtos").json()
    assert len(produtos) == 6 and produtos[0]["preco"].startswith("R$")

def test_busca_e_404():
    assert len(c.get("/produtos", params={"busca":"mouse"}).json()) == 1
    assert c.get("/produtos/999").status_code == 404

def test_cadastro_duplicado_e_login_errado():
    auth("bia@exemplo.com")
    assert c.post("/auth/cadastro", json={"nome":"Bia","email":"bia@exemplo.com","senha":"outra-senha-123"}).status_code == 409
    assert c.post("/auth/login", json={"email":"bia@exemplo.com","senha":"errada-123"}).status_code == 401
    assert c.post("/auth/login", json={"email":"bia@exemplo.com","senha":"senha-forte-123"}).status_code == 200

def test_carrinho_exige_login_e_respeita_estoque():
    assert c.get("/carrinho").status_code == 401
    h = auth("caio@exemplo.com")
    assert c.post("/carrinho/itens", json={"produto_id":4,"quantidade":99}, headers=h).status_code == 409
    r = c.post("/carrinho/itens", json={"produto_id":1,"quantidade":2}, headers=h)
    assert r.status_code == 201 and r.json()["total_centavos"] == 49980

def test_checkout_aprovado_limpa_carrinho_e_cria_pedido():
    h = auth("duda@exemplo.com")
    c.post("/carrinho/itens", json={"produto_id":2}, headers=h)
    r = c.post("/checkout", json={"cartao_teste":"4242 4242 4242 4242"}, headers=h)
    assert r.status_code == 201 and r.json()["email_simulado"] is True
    assert c.get("/carrinho", headers=h).json()["itens"] == []
    pedidos = c.get("/pedidos", headers=h).json()
    assert len(pedidos) == 1 and "pago" in pedidos[0]["status"]

def test_checkout_recusado_mantem_carrinho():
    h = auth("edu@exemplo.com")
    c.post("/carrinho/itens", json={"produto_id":2}, headers=h)
    r = c.post("/checkout", json={"cartao_teste":"4000000000000002"}, headers=h)
    assert "recusado" in r.json()["status"]
    assert len(c.get("/carrinho", headers=h).json()["itens"]) == 1

def test_checkout_carrinho_vazio():
    h = auth("fabi@exemplo.com")
    assert c.post("/checkout", json={"cartao_teste":"4242424242424242"}, headers=h).status_code == 400

def test_token_invalido_e_rejeitado():
    assert c.get("/carrinho", headers={"Authorization":"Bearer token-invalido"}).status_code == 401

def test_quantidade_invalida_e_rejeitada():
    h = auth("gabi@exemplo.com")
    assert c.post("/carrinho/itens", json={"produto_id":1,"quantidade":0}, headers=h).status_code == 422

def test_vitrine_html():
    r = c.get("/")
    assert r.status_code == 200 and "Mini E-commerce" in r.text
