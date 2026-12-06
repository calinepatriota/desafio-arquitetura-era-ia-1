import asyncio
import json
import uuid
from collections.abc import Callable

from .ports import JobStore, LanguageModel, ModelUnavailable, TicketRepository
from .schemas import PeriodInput, ReportJob, Ticket, Topic, TopicsReport

CAPABILITY = "helpdesk-topics"


class InvalidPeriod(ValueError):
    pass


class TopicsReporter:
    """Relatório de temas: o período não cabe numa chamada, então vai em lotes, alguns em paralelo."""

    def __init__(self, model: LanguageModel, tickets: TicketRepository, tickets_per_call: int,
                 concurrency: int, call_timeout_s: float):
        self._model = model
        self._tickets = tickets
        self._tickets_per_call = tickets_per_call
        self._concurrency = concurrency
        self._call_timeout_s = call_timeout_s

    def validate(self, period: PeriodInput) -> None:
        if period.start > period.end:
            raise InvalidPeriod("A data inicial é posterior à data final")

    async def topics(self, period: PeriodInput,
                     on_progress: Callable[[int, int], None] = lambda done, total: None) -> TopicsReport:
        self.validate(period)
        selected = self._tickets.in_period(period.start, period.end)
        batches = [selected[i:i + self._tickets_per_call]
                   for i in range(0, len(selected), self._tickets_per_call)]
        on_progress(0, len(selected))

        limit = asyncio.Semaphore(self._concurrency)
        processed = 0

        async def run(batch: list[Ticket]) -> dict:
            nonlocal processed
            async with limit:
                content = "\n".join(f"[{t.id}] {t.text}" for t in batch)
                answer = json.loads(await self._model.complete(CAPABILITY, "topics", content,
                                                               self._call_timeout_s))
            processed += len(batch)
            on_progress(processed, len(selected))
            return answer

        # TaskGroup: se um lote falha de vez, os outros são cancelados (ninguém paga por tokens órfãos).
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(run(batch)) for batch in batches]

        # A agregação segue a ordem dos lotes, como na versão síncrona: mesmo resultado.
        totals: dict[str, dict] = {}
        for task in tasks:
            for item in task.result()["topics"]:
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]

        items = [Topic(topic=name, **data) for name, data in totals.items()]
        items.sort(key=lambda t: (-t.count, t.topic))
        return TopicsReport(start=period.start, end=period.end, total_tickets=len(selected),
                            topics=items)


class ReportJobs:
    """Asynchronous Request-Reply do relatório: aceita, roda em segundo plano, guarda o estado.

    Toda tarefa termina em done ou failed em até `deadline_s`: nunca fica presa em running.
    """

    def __init__(self, reporter: TopicsReporter, store: JobStore, deadline_s: float):
        self._reporter = reporter
        self._store = store
        self._deadline_s = deadline_s
        self._running: set[asyncio.Task] = set()

    def submit(self, period: PeriodInput) -> ReportJob:
        self._reporter.validate(period)
        job = ReportJob(id=uuid.uuid4().hex[:12], state="pending")
        self._store.save(job)
        task = asyncio.create_task(self._run(job, period))
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        return job

    def get(self, job_id: str) -> ReportJob | None:
        return self._store.get(job_id)

    async def _run(self, job: ReportJob, period: PeriodInput) -> None:
        def progress(done: int, total: int) -> None:
            job.state, job.progress = "running", f"{done}/{total}"
            self._store.save(job)

        try:
            job.result = await asyncio.wait_for(self._reporter.topics(period, progress),
                                                timeout=self._deadline_s)
            job.state = "done"
        except asyncio.TimeoutError:
            job.state, job.reason = "failed", f"O relatório não terminou em {self._deadline_s:.0f} s"
        except ExceptionGroup as group:
            job.state, job.reason = "failed", _reason(group)
        except Exception as error:  # noqa: BLE001 - a tarefa nunca pode ficar presa em running
            job.state, job.reason = "failed", f"Falha inesperada: {type(error).__name__}"
        self._store.save(job)


def _reason(group: ExceptionGroup) -> str:
    unavailable, rest = group.split(ModelUnavailable)
    if unavailable:
        return str(unavailable.exceptions[0])
    return f"Falha inesperada: {type(rest.exceptions[0]).__name__}"
