"""Critérios de aceite da main, medidos pela borda (localhost:8000) e conferidos no /admin/calls.

Cada teste coloca o provider simulado num modo de falha, exercita a feature e confere o efeito
observável que os ADRs 0004, 0005 e 0007 declaram.
"""

import json
import os
import time

import httpx
import pytest

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
PROVIDER_URL = os.environ.get("PROVIDER_URL", "http://localhost:8090")
TICKET = {"ticket_id": "TK-00042", "text": "Meu pedido #481516 não chegou e já passou do prazo, urgente"}
MONTH = {"start": "2026-08-01", "end": "2026-08-31"}
MAX_ATTEMPTS_PER_DESTINATION = 2


@pytest.fixture(autouse=True)
def provider():
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()
    yield
    httpx.post(f"{PROVIDER_URL}/admin/reset", timeout=10).raise_for_status()


@pytest.fixture
def client():
    with httpx.Client(base_url=BASE_URL, timeout=70) as c:
        yield c


def fail(provider: str, mode: str, model: str | None = None):
    body = {"provider": provider, "mode": mode} | ({"model": model} if model else {})
    httpx.post(f"{PROVIDER_URL}/admin/failures", json=body, timeout=10).raise_for_status()


def calls(task: str | None = None) -> list[dict]:
    """Chamadas recebidas pelo provider, da mais antiga para a mais recente."""
    items = httpx.get(f"{PROVIDER_URL}/admin/calls", params={"last": 5000}, timeout=10).json()
    return [c for c in reversed(items) if task is None or c["task"] == task]


def read_stream(client, ticket=TICKET):
    start, first, events = time.monotonic(), None, []
    with client.stream("POST", "/tickets/reply-suggestion", json=ticket) as r:
        status, ctype = r.status_code, r.headers.get("content-type", "")
        event = "message"
        for line in r.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                if first is None:
                    first = time.monotonic() - start
                events.append((event, json.loads(line.split(":", 1)[1])))
                event = "message"
    return status, ctype, first, time.monotonic() - start, events


def wait_report(client, location, limit_s=70):
    start = time.monotonic()
    while time.monotonic() - start < limit_s:
        r = client.get(location, follow_redirects=False)
        if r.status_code == 303 or r.json()["state"] == "failed":
            return r, time.monotonic() - start
        assert r.status_code == 200 and r.json()["state"] in {"pending", "running"}
        time.sleep(1)
    pytest.fail("relatório não terminou")


# ---------------------------------------------------------------- fluxos em modo normal

def test_f1_sincrono_em_ate_3s(client):
    start = time.monotonic()
    r = client.post("/tickets/classification", json=TICKET)
    assert time.monotonic() - start <= 3
    assert r.status_code == 200
    assert r.json() == {"ticket_id": "TK-00042", "category": "delivery", "priority": "high"}


def test_f2_primeiro_trecho_em_ate_1_5s_e_antes_da_metade(client):
    status, ctype, first, total, events = read_stream(client)
    assert status == 200 and ctype.startswith("text/event-stream")
    assert first <= 1.5 and first < total / 2
    assert events[-1] == ("end", {"ticket_id": "TK-00042"})
    assert len("".join(e[1]["chunk"] for e in events[:-1])) > 2000


def test_f3_aceita_em_ate_1s_e_entrega_5000_tickets(client):
    start = time.monotonic()
    r = client.post("/reports/topics", json=MONTH)
    assert time.monotonic() - start <= 1
    assert r.status_code == 202
    assert r.headers["location"].startswith("/reports/topics/status/")
    assert int(r.headers["retry-after"]) > 0
    done, _ = wait_report(client, r.headers["location"])
    assert done.status_code == 303
    report = client.get(done.headers["location"])
    assert report.status_code == 200 and report.json()["total_tickets"] == 5000
    assert len([c for c in calls("topics") if c["status"] == 200]) == 34


def test_f3_periodo_invalido_continua_422(client):
    r = client.post("/reports/topics", json={"start": "2026-08-10", "end": "2026-08-01"})
    assert r.status_code == 422


# ---------------------------------------------------------------- fallback técnico

@pytest.mark.parametrize("route, task, primary, fallback", [
    ("/tickets/classification", "classify", ("openai", "gpt-fake-large"), ("anthropic", "claude-fake-large")),
    ("/tickets/extraction", "extract", ("openai", "gpt-fake-large"), ("anthropic", "claude-fake-large")),
])
def test_primario_em_500_cai_no_equivalente_do_outro_provider(client, route, task, primary, fallback):
    fail(primary[0], "error_500")
    r = client.post(route, json=TICKET)
    assert r.status_code == 200
    seen = [(c["provider"], c["model"], c["status"]) for c in calls(task)]
    assert 1 <= len([s for s in seen if s[:2] == primary]) <= MAX_ATTEMPTS_PER_DESTINATION
    assert seen[-1] == (*fallback, 200)


def test_f2_primario_em_500_cai_no_outro_provider(client):
    fail("anthropic", "error_500")
    status, _, _, _, events = read_stream(client)
    assert status == 200 and events[-1][0] == "end"
    seen = [(c["model"], c["status"]) for c in calls("suggest")]
    assert seen[-1] == ("gpt-fake-large", 200)
    assert len([s for s in seen if s[0] == "claude-fake-large"]) <= MAX_ATTEMPTS_PER_DESTINATION


def test_f1_primario_em_timeout_responde_em_ate_15s(client):
    fail("openai", "timeout")
    start = time.monotonic()
    r = client.post("/tickets/classification", json=TICKET)
    assert time.monotonic() - start <= 15
    assert r.status_code == 200


def test_f2_midstream_error_vira_evento_error(client):
    fail("anthropic", "midstream_error")
    status, _, _, _, events = read_stream(client)
    assert status == 200
    assert events[0][0] == "message" and "chunk" in events[0][1]
    assert events[-1] == ("error", {"ticket_id": "TK-00042", "message": "A geração foi interrompida"})


# ---------------------------------------------------------------- sem nenhum modelo large

@pytest.fixture
def no_large_models():
    fail("openai", "error_500", "gpt-fake-large")
    fail("anthropic", "error_500", "claude-fake-large")


def test_sem_large_f1_responde_com_mini(client, no_large_models):
    r = client.post("/tickets/classification", json=TICKET)
    assert r.status_code == 200
    assert calls("classify")[-1]["model"] == "gpt-fake-mini"


def test_sem_large_f2_responde_com_mini(client, no_large_models):
    status, _, _, _, events = read_stream(client)
    assert status == 200 and events[-1][0] == "end"
    assert calls("suggest")[-1]["model"] == "claude-fake-mini"


def test_sem_large_f3_responde_com_mini(client, no_large_models):
    r = client.post("/reports/topics", json={"start": "2026-08-01", "end": "2026-08-02"})
    done, _ = wait_report(client, r.headers["location"])
    assert done.status_code == 303
    assert client.get(done.headers["location"]).json()["total_tickets"] == 274
    assert {c["model"] for c in calls("topics") if c["status"] == 200} == {"claude-fake-mini"}


def test_sem_large_f4_falha_explicitamente_sem_chamar_mini(client, no_large_models):
    r = client.post("/tickets/extraction", json=TICKET)
    assert r.status_code == 503
    assert "detail" in r.json()
    assert not [c for c in calls("extract") if "mini" in c["model"]]


# ---------------------------------------------------------------- providers inteiros fora

def test_f3_com_os_dois_providers_fora_falha_com_motivo_em_ate_60s(client):
    fail("openai", "error_500")
    fail("anthropic", "error_500")
    r = client.post("/reports/topics", json=MONTH)
    assert r.status_code == 202
    status, elapsed = wait_report(client, r.headers["location"])
    assert elapsed <= 60
    assert status.status_code == 200
    assert status.json()["state"] == "failed" and status.json()["reason"]
