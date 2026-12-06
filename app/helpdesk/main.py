"""Ponto de composição: lê o ambiente, monta os adaptadores e as features, expõe as rotas HTTP.

Modo de execução de cada feature: docs/adr/0004-modo-de-execucao.md
  F1 classificação ... síncrono, timeout explícito
  F2 sugestão ........ streaming (SSE)
  F3 relatório ....... assíncrono (Asynchronous Request-Reply: 202 + status + 303)
  F4 extração ........ síncrono, timeout explícito, sem fallback com modelo fraco
"""

import json
import os
from collections.abc import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse

from .adapters.gateway import GatewayLanguageModel
from .adapters.memory_jobs import InMemoryJobStore
from .adapters.ticket_file import JsonlTicketRepository
from .classification import Classifier
from .extraction import OrderExtractor
from .ports import InvalidModelOutput, ModelUnavailable, QuotaExceeded
from .report import InvalidPeriod, ReportJobs, TopicsReporter
from .schemas import Classification, OrderData, PeriodInput, TicketInput, TopicsReport
from .suggestion import ReplySuggester


def env_float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


model = GatewayLanguageModel(
    base_url=os.environ.get("GATEWAY_URL", "http://gateway:4000/v1"),
    api_key=os.environ["GATEWAY_API_KEY"],
    max_output_tokens=2000,
)
tickets = JsonlTicketRepository(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

# Orçamentos de latência (ADR 0004 e 0007). Todos abaixo dos 30 s da borda.
classifier = Classifier(model, timeout_s=env_float("CLASSIFICATION_TIMEOUT_S", 12))
extractor = OrderExtractor(model, timeout_s=env_float("EXTRACTION_TIMEOUT_S", 12))
suggester = ReplySuggester(model, first_chunk_timeout_s=env_float("SUGGESTION_FIRST_CHUNK_TIMEOUT_S", 14),
                           idle_timeout_s=env_float("SUGGESTION_IDLE_TIMEOUT_S", 10))
reporter = TopicsReporter(model, tickets, tickets_per_call=150,
                          concurrency=int(env_float("REPORT_CONCURRENCY", 17)),
                          call_timeout_s=env_float("REPORT_CALL_TIMEOUT_S", 40))
report_jobs = ReportJobs(reporter, InMemoryJobStore(), deadline_s=env_float("REPORT_DEADLINE_S", 55))

app = FastAPI(title="Helpdesk")


@app.exception_handler(ModelUnavailable)
async def model_unavailable(request: Request, error: ModelUnavailable):
    status = 429 if isinstance(error, QuotaExceeded) else 503
    return JSONResponse(status_code=status, content={"detail": str(error)})


@app.exception_handler(InvalidModelOutput)
async def invalid_model_output(request: Request, error: InvalidModelOutput):
    return JSONResponse(status_code=502, content={"detail": str(error)})


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------------------------------------------------------------- F1 (síncrono)

@app.post("/tickets/classification")
async def classify_ticket(ticket: TicketInput) -> Classification:
    return await classifier.classify(ticket)


# ---------------------------------------------------------------- F2 (streaming SSE)

def sse(data: dict, event: str | None = None) -> str:
    head = f"event: {event}\n" if event else ""
    return f"{head}data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.post("/tickets/reply-suggestion")
async def suggest_reply(ticket: TicketInput):
    chunks = suggester.suggest(ticket)
    # Espera o primeiro trecho antes de responder: se nenhum destino da capacidade responder,
    # o cliente recebe um erro HTTP explícito (503) em vez de um stream vazio.
    try:
        first = await anext(chunks)
    except StopAsyncIteration:
        first = ""

    async def events() -> AsyncIterator[str]:
        try:
            if first:
                yield sse({"chunk": first})
            async for chunk in chunks:
                yield sse({"chunk": chunk})
        except ModelUnavailable:
            # O 200 já foi enviado: a falha vira um evento dentro do próprio stream.
            yield sse({"ticket_id": ticket.ticket_id, "message": "A geração foi interrompida"},
                      event="error")
            return
        yield sse({"ticket_id": ticket.ticket_id}, event="end")

    # X-Accel-Buffering: no desliga o buffer do nginx da borda só para esta resposta.
    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- F3 (assíncrono)

RETRY_AFTER_S = "5"


@app.post("/reports/topics", status_code=202)
async def request_topics_report(period: PeriodInput):
    try:
        job = report_jobs.submit(period)
    except InvalidPeriod as error:
        raise HTTPException(status_code=422, detail=str(error))
    return JSONResponse(status_code=202, content={"id": job.id, "state": job.state},
                        headers={"Location": f"/reports/topics/status/{job.id}",
                                 "Retry-After": RETRY_AFTER_S})


@app.get("/reports/topics/status/{job_id}")
async def topics_report_status(job_id: str):
    job = report_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    if job.state == "done":
        return RedirectResponse(f"/reports/topics/{job.id}", status_code=303)
    body = {"state": job.state, "progress": job.progress}
    headers = {}
    if job.state == "failed":
        body["reason"] = job.reason
    else:
        headers["Retry-After"] = RETRY_AFTER_S
    return JSONResponse(status_code=200, content=body, headers=headers)


@app.get("/reports/topics/{job_id}")
async def topics_report_result(job_id: str) -> TopicsReport:
    job = report_jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    if job.state != "done":
        raise HTTPException(status_code=409, detail=f"Relatório ainda não está pronto ({job.state})",
                            headers={"Location": f"/reports/topics/status/{job.id}"})
    return job.result


# ---------------------------------------------------------------- F4 (síncrono)

@app.post("/tickets/extraction")
async def extract_order_data(ticket: TicketInput) -> OrderData:
    return await extractor.extract(ticket)
