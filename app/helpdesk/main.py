"""Ponto de composição: lê o ambiente, monta os adaptadores e as features, expõe as rotas HTTP."""

import os

from fastapi import FastAPI, HTTPException

from .adapters.gateway import GatewayLanguageModel
from .adapters.ticket_file import JsonlTicketRepository
from .classification import Classifier
from .extraction import OrderExtractor
from .ports import InvalidModelOutput
from .report import InvalidPeriod, TopicsReporter
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)
from .suggestion import ReplySuggester

model = GatewayLanguageModel(
    base_url=os.environ.get("GATEWAY_URL", "http://gateway:4000/v1"),
    api_key=os.environ["GATEWAY_API_KEY"],
    timeout_s=float(os.environ.get("GATEWAY_TIMEOUT_S", "600")),
    max_output_tokens=2000,
)
tickets = JsonlTicketRepository(os.environ.get("TICKETS_FILE", "/data/tickets.jsonl"))

classifier = Classifier(model)
suggester = ReplySuggester(model)
extractor = OrderExtractor(model)
reporter = TopicsReporter(model, tickets, tickets_per_call=150)

app = FastAPI(title="Helpdesk")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
async def classify_ticket(ticket: TicketInput) -> Classification:
    try:
        return await classifier.classify(ticket)
    except InvalidModelOutput as error:
        raise HTTPException(status_code=502, detail=str(error))


@app.post("/tickets/reply-suggestion")
async def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    return await suggester.suggest(ticket)


@app.post("/tickets/extraction")
async def extract_order_data(ticket: TicketInput) -> OrderData:
    try:
        return await extractor.extract(ticket)
    except InvalidModelOutput as error:
        raise HTTPException(status_code=502, detail=str(error))


@app.post("/reports/topics")
async def topics_report(period: PeriodInput) -> TopicsReport:
    try:
        return await reporter.topics(period)
    except InvalidPeriod as error:
        raise HTTPException(status_code=422, detail=str(error))
