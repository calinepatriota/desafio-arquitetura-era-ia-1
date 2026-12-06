"""Estado das tarefas assíncronas em memória do processo (ADR 0009).

Sobreviver a reinício está fora de escopo; trocar por Redis/Postgres é implementar a mesma porta.
"""

from ..ports import JobStore
from ..schemas import ReportJob


class InMemoryJobStore(JobStore):
    def __init__(self):
        self._jobs: dict[str, ReportJob] = {}

    def save(self, job: ReportJob) -> None:
        self._jobs[job.id] = job.model_copy()

    def get(self, job_id: str) -> ReportJob | None:
        job = self._jobs.get(job_id)
        return job.model_copy() if job else None
