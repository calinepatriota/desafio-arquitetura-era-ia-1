from fastapi import FastAPI, HTTPException

from . import classification, extraction, report, suggestion
from .adapters.gateway import GatewayLanguageModel
from .ports import InvalidModelOutput
from .schemas import (Classification, OrderData, PeriodInput, ReplySuggestion, TicketInput,
                      TopicsReport)

app = FastAPI(title="Helpdesk")

classifier = classification.Classifier(GatewayLanguageModel())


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
def suggest_reply(ticket: TicketInput) -> ReplySuggestion:
    return suggestion.suggest(ticket)


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extraction.extract(ticket)


@app.post("/reports/topics")
def topics_report(period: PeriodInput) -> TopicsReport:
    return report.topics(period)
