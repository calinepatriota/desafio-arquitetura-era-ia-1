"""Comportamento observado das 4 features na v1-coupled (síncrono, resultado no corpo)."""

import pytest

from conftest import golden

URGENT = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
DOUBLE_CHARGE = {"ticket_id": "TK-00007", "text": "Fui cobrado duas vezes no cartão pela mesma compra"}
QUESTION = {"ticket_id": "TK-00003", "text": "Gostaria de saber como uso meu cupom"}
INVOICE_AND_ORDER = {
    "ticket_id": "TK-00002",
    "text": "Tenho aqui a nota fiscal 530720. O produto veio quebrado na caixa, pedido #605065. "
            "Comprei um smartwatch.",
}


def assert_validation_error(response, field):
    assert response.status_code == 422
    locs = [tuple(e["loc"]) for e in response.json()["detail"]]
    assert ("body", field) in locs


# ---------------------------------------------------------------- F1 classificação

@pytest.mark.parametrize("ticket, expected", [
    (URGENT, {"category": "delivery", "priority": "high"}),
    (DOUBLE_CHARGE, {"category": "payment", "priority": "high"}),
    (QUESTION, {"category": "other", "priority": "low"}),
    (INVOICE_AND_ORDER, {"category": "product_defect", "priority": "medium"}),
])
def test_f1_classifica(client, ticket, expected):
    r = client.post("/tickets/classification", json=ticket)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/json"
    assert r.json() == {"ticket_id": ticket["ticket_id"], **expected}


def test_f1_texto_vazio_e_recusado(client):
    r = client.post("/tickets/classification", json={"ticket_id": "TK-1", "text": ""})
    assert_validation_error(r, "text")


def test_f1_sem_ticket_id_e_recusado(client):
    r = client.post("/tickets/classification", json={"text": "Meu pedido não chegou"})
    assert_validation_error(r, "ticket_id")


# ---------------------------------------------------------------- F2 sugestão

@pytest.mark.parametrize("ticket, file", [
    (URGENT, "suggestion_TK-00042.json"),
    (DOUBLE_CHARGE, "suggestion_TK-00007.json"),
])
def test_f2_sugere_resposta(client, ticket, file):
    r = client.post("/tickets/reply-suggestion", json=ticket)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/json"
    assert r.json() == golden(file)


def test_f2_sem_texto_e_recusado(client):
    r = client.post("/tickets/reply-suggestion", json={"ticket_id": "TK-1"})
    assert_validation_error(r, "text")


# ---------------------------------------------------------------- F3 relatório

@pytest.mark.parametrize("period, file", [
    ({"start": "2026-08-01", "end": "2026-08-01"}, "topics_2026-08-01.json"),
    ({"start": "2026-08-01", "end": "2026-08-02"}, "topics_2026-08-01_2026-08-02.json"),
])
def test_f3_relatorio_de_temas(client, period, file):
    r = client.post("/reports/topics", json=period)
    assert r.status_code == 200
    assert r.json() == golden(file)


def test_f3_periodo_sem_tickets(client):
    r = client.post("/reports/topics", json={"start": "2026-09-01", "end": "2026-09-02"})
    assert r.status_code == 200
    assert r.json() == {"start": "2026-09-01", "end": "2026-09-02", "total_tickets": 0, "topics": []}


def test_f3_inicio_depois_do_fim_e_recusado(client):
    r = client.post("/reports/topics", json={"start": "2026-08-10", "end": "2026-08-01"})
    assert r.status_code == 422
    assert r.json() == {"detail": "A data inicial é posterior à data final"}


def test_f3_data_invalida_e_recusada(client):
    r = client.post("/reports/topics", json={"start": "ontem", "end": "2026-08-01"})
    assert_validation_error(r, "start")


# ---------------------------------------------------------------- F4 extração

@pytest.mark.parametrize("ticket, expected", [
    (URGENT, {"order_number": "#481516", "product": None}),
    (INVOICE_AND_ORDER, {"order_number": "#605065", "product": "smartwatch"}),
    (QUESTION, {"order_number": None, "product": None}),
])
def test_f4_extrai_dados_do_pedido(client, ticket, expected):
    r = client.post("/tickets/extraction", json=ticket)
    assert r.status_code == 200
    assert r.json() == {"ticket_id": ticket["ticket_id"], **expected}


def test_f4_ticket_id_vazio_e_recusado(client):
    r = client.post("/tickets/extraction", json={"ticket_id": "", "text": "pedido #123456"})
    assert_validation_error(r, "ticket_id")


# ---------------------------------------------------------------- health

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
