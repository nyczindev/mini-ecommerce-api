"""Mini E-commerce API — loja demonstrativa com FastAPI + SQLite.

Fluxo completo de uma loja pequena: cadastro com senha hasheada,
catálogo, carrinho, checkout com pagamento SIMULADO (nenhuma cobrança
real, nenhuma chave de gateway) e e-mail de confirmação simulado
(gravado em log/tabela outbox, nada é enviado de verdade).
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

logger = logging.getLogger("mini-ecommerce")
DB_PATH = Path(os.environ.get("ECOMMERCE_DB", "loja.db"))

CATALOGO_INICIAL = [
    ("Teclado mecânico ABNT2", "Switch silencioso, cabo USB-C removível.", 24990, 12),
    ("Mouse sem fio", "1600 DPI, bateria recarregável.", 12990, 20),
    ("Monitor 24\" Full HD", "IPS, 75Hz, HDMI.", 89990, 5),
    ("Cadeira ergonômica", "Apoio lombar e braços ajustáveis.", 119990, 3),
    ("Headset com microfone", "Som estéreo, conector P2.", 17990, 15),
    ("Hub USB-C 4 portas", "USB 3.0, alumínio.", 8990, 30),
]


def _conectar() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _criar_tabelas() -> None:
    with closing(_conectar()) as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS usuarios(
              id INTEGER PRIMARY KEY, nome TEXT NOT NULL,
              email TEXT UNIQUE NOT NULL, senha_hash TEXT NOT NULL,
              token TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS produtos(
              id INTEGER PRIMARY KEY, nome TEXT NOT NULL,
              descricao TEXT NOT NULL, preco_centavos INTEGER NOT NULL,
              estoque INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS carrinho(
              usuario_id INTEGER NOT NULL, produto_id INTEGER NOT NULL,
              quantidade INTEGER NOT NULL,
              PRIMARY KEY(usuario_id, produto_id));
            CREATE TABLE IF NOT EXISTS pedidos(
              id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL,
              total_centavos INTEGER NOT NULL, status TEXT NOT NULL,
              criado_em TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS pedido_itens(
              pedido_id INTEGER NOT NULL, produto_id INTEGER NOT NULL,
              quantidade INTEGER NOT NULL, preco_centavos INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS emails_simulados(
              id INTEGER PRIMARY KEY, destinatario TEXT NOT NULL,
              assunto TEXT NOT NULL, corpo TEXT NOT NULL);
            """
        )
        if con.execute("SELECT COUNT(*) FROM produtos").fetchone()[0] == 0:
            con.executemany(
                "INSERT INTO produtos(nome,descricao,preco_centavos,estoque)"
                " VALUES(?,?,?,?)", CATALOGO_INICIAL)
        con.commit()


def _hash_senha(senha: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(salt), 200_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def _senha_confere(senha: str, armazenado: str) -> bool:
    try:
        _, salt, _ = armazenado.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(_hash_senha(senha, salt), armazenado)


class Cadastro(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nome: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    senha: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def email_valido(cls, v: str) -> str:
        v = v.strip().lower()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError("e-mail inválido")
        return v


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    senha: str


class ItemCarrinho(BaseModel):
    model_config = ConfigDict(extra="forbid")
    produto_id: int
    quantidade: int = Field(default=1, ge=1, le=99)


class Checkout(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Cartão de TESTE apenas: 4242... aprova, 4000...0002 recusa (simulado).
    cartao_teste: str = Field(min_length=12, max_length=19)


def _usuario_atual(authorization: str | None = Header(default=None)) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "faça login para continuar")
    with closing(_conectar()) as con:
        usuario = con.execute("SELECT * FROM usuarios WHERE token=?",
                              (authorization[7:],)).fetchone()
    if usuario is None:
        raise HTTPException(401, "token inválido")
    return usuario


def _reais(centavos: int) -> str:
    return f"R$ {centavos / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


app = FastAPI(title="Mini E-commerce API", version="1.0.0",
              description="Loja demonstrativa: auth, catálogo, carrinho, "
                          "pedidos e checkout simulado.")
_criar_tabelas()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/auth/cadastro", status_code=201)
def cadastro(dados: Cadastro) -> dict:
    token = secrets.token_urlsafe(32)
    try:
        with closing(_conectar()) as con:
            cur = con.execute(
                "INSERT INTO usuarios(nome,email,senha_hash,token) VALUES(?,?,?,?)",
                (dados.nome.strip(), dados.email, _hash_senha(dados.senha), token))
            con.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "e-mail já cadastrado") from None
    return {"id": cur.lastrowid, "nome": dados.nome.strip(),
            "email": dados.email, "token": token}


@app.post("/auth/login")
def login(dados: Login) -> dict:
    with closing(_conectar()) as con:
        usuario = con.execute("SELECT * FROM usuarios WHERE email=?",
                              (dados.email.strip().lower(),)).fetchone()
        if usuario is None or not _senha_confere(dados.senha, usuario["senha_hash"]):
            raise HTTPException(401, "e-mail ou senha incorretos")
        token = secrets.token_urlsafe(32)
        con.execute("UPDATE usuarios SET token=? WHERE id=?", (token, usuario["id"]))
        con.commit()
    return {"id": usuario["id"], "nome": usuario["nome"], "token": token}


@app.get("/produtos")
def produtos(busca: str = "") -> list[dict]:
    with closing(_conectar()) as con:
        linhas = con.execute(
            "SELECT * FROM produtos WHERE nome LIKE ? ORDER BY id",
            (f"%{busca}%",)).fetchall()
    return [{"id": p["id"], "nome": p["nome"], "descricao": p["descricao"],
             "preco": _reais(p["preco_centavos"]),
             "preco_centavos": p["preco_centavos"], "estoque": p["estoque"]}
            for p in linhas]


@app.get("/produtos/{produto_id}")
def produto(produto_id: int) -> dict:
    achados = [p for p in produtos() if p["id"] == produto_id]
    if not achados:
        raise HTTPException(404, "produto não encontrado")
    return achados[0]


@app.post("/carrinho/itens", status_code=201)
def adicionar(item: ItemCarrinho, usuario=Depends(_usuario_atual)) -> dict:
    with closing(_conectar()) as con:
        prod = con.execute("SELECT * FROM produtos WHERE id=?",
                           (item.produto_id,)).fetchone()
        if prod is None:
            raise HTTPException(404, "produto não encontrado")
        atual = con.execute(
            "SELECT quantidade FROM carrinho WHERE usuario_id=? AND produto_id=?",
            (usuario["id"], item.produto_id)).fetchone()
        total_qtd = item.quantidade + (atual["quantidade"] if atual else 0)
        if total_qtd > prod["estoque"]:
            raise HTTPException(409, "estoque insuficiente")
        con.execute(
            "INSERT INTO carrinho VALUES(?,?,?) ON CONFLICT(usuario_id,produto_id)"
            " DO UPDATE SET quantidade=excluded.quantidade",
            (usuario["id"], item.produto_id, total_qtd))
        con.commit()
    return ver_carrinho(usuario)


@app.get("/carrinho")
def ver_carrinho(usuario=Depends(_usuario_atual)) -> dict:
    with closing(_conectar()) as con:
        linhas = con.execute(
            "SELECT c.quantidade, p.* FROM carrinho c JOIN produtos p"
            " ON p.id=c.produto_id WHERE c.usuario_id=? ORDER BY p.id",
            (usuario["id"],)).fetchall()
    itens = [{"produto_id": l["id"], "nome": l["nome"],
              "quantidade": l["quantidade"],
              "subtotal": _reais(l["preco_centavos"] * l["quantidade"])}
             for l in linhas]
    total = sum(l["preco_centavos"] * l["quantidade"] for l in linhas)
    return {"itens": itens, "total": _reais(total), "total_centavos": total}


@app.delete("/carrinho/itens/{produto_id}")
def remover(produto_id: int, usuario=Depends(_usuario_atual)) -> dict:
    with closing(_conectar()) as con:
        con.execute("DELETE FROM carrinho WHERE usuario_id=? AND produto_id=?",
                    (usuario["id"], produto_id))
        con.commit()
    return ver_carrinho(usuario)


@app.post("/checkout", status_code=201)
def checkout(dados: Checkout, usuario=Depends(_usuario_atual)) -> dict:
    """Pagamento 100% simulado: nenhum gateway, nenhuma cobrança real."""
    carrinho = ver_carrinho(usuario)
    if not carrinho["itens"]:
        raise HTTPException(400, "carrinho vazio")
    numero = dados.cartao_teste.replace(" ", "").replace("-", "")
    if not numero.isdigit():
        raise HTTPException(422, "cartão de teste inválido")
    aprovado = numero.startswith("4242")
    status = "pago (simulado)" if aprovado else "pagamento recusado (simulado)"
    agora = datetime.now(timezone.utc).isoformat()
    with closing(_conectar()) as con:
        cur = con.execute(
            "INSERT INTO pedidos(usuario_id,total_centavos,status,criado_em)"
            " VALUES(?,?,?,?)",
            (usuario["id"], carrinho["total_centavos"], status, agora))
        pedido_id = cur.lastrowid
        for item in carrinho["itens"]:
            prod = con.execute("SELECT preco_centavos FROM produtos WHERE id=?",
                               (item["produto_id"],)).fetchone()
            con.execute("INSERT INTO pedido_itens VALUES(?,?,?,?)",
                        (pedido_id, item["produto_id"], item["quantidade"],
                         prod["preco_centavos"]))
            if aprovado:
                con.execute("UPDATE produtos SET estoque=estoque-? WHERE id=?",
                            (item["quantidade"], item["produto_id"]))
        if aprovado:
            con.execute("DELETE FROM carrinho WHERE usuario_id=?", (usuario["id"],))
            corpo = (f"Olá, {usuario['nome']}! Pedido #{pedido_id} confirmado "
                     f"no valor de {carrinho['total']} (pagamento simulado, "
                     "nenhuma cobrança real).")
            con.execute("INSERT INTO emails_simulados(destinatario,assunto,corpo)"
                        " VALUES(?,?,?)",
                        (usuario["email"], f"Pedido #{pedido_id} confirmado", corpo))
            logger.info("e-mail simulado para %s: pedido #%s", usuario["email"], pedido_id)
        con.commit()
    return {"pedido_id": pedido_id, "status": status,
            "total": carrinho["total"],
            "email_simulado": aprovado}


@app.get("/pedidos")
def pedidos(usuario=Depends(_usuario_atual)) -> list[dict]:
    with closing(_conectar()) as con:
        linhas = con.execute(
            "SELECT * FROM pedidos WHERE usuario_id=? ORDER BY id DESC",
            (usuario["id"],)).fetchall()
    return [{"id": p["id"], "total": _reais(p["total_centavos"]),
             "status": p["status"], "criado_em": p["criado_em"]} for p in linhas]


@app.get("/", response_class=HTMLResponse)
def vitrine() -> str:
    cards = "".join(
        f"<article><h2>{p['nome']}</h2><p>{p['descricao']}</p>"
        f"<strong>{p['preco']}</strong><span>{p['estoque']} em estoque</span></article>"
        for p in produtos())
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>Mini E-commerce</title><style>
body{{font-family:system-ui;margin:0;background:#f6f7f9;color:#14202e}}
header{{background:#0f766e;color:#fff;padding:28px 6vw}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));
gap:16px;padding:24px 6vw}}article{{background:#fff;border-radius:14px;
padding:18px;display:grid;gap:8px}}strong{{color:#0f766e;font-size:1.25rem}}
span{{color:#5b6b7a;font-size:.9rem}}</style></head><body>
<header><h1>Mini E-commerce</h1><p>Catálogo demonstrativo — checkout simulado,
nenhuma cobrança real. API em <code>/docs</code>.</p></header>
<main>{cards}</main></body></html>"""
