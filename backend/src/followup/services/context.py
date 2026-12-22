"""Everything the services share, built once when a process starts."""

import json
from dataclasses import dataclass
from pathlib import Path

from followup.agent.groq import GroqClient
from followup.agent.model import Model
from followup.agent.quota import Quota
from followup.agent.reader import Reader
from followup.config import Settings
from followup.db.engine import Sessions
from followup.db.reading_store import PostgresQuota, PostgresReadingCache
from followup.domain.decide import Rules
from followup.domain.playbook import Playbook, Step


@dataclass(frozen=True, slots=True)
class Context:
    settings: Settings
    sessions: Sessions
    rules: Rules


def load_playbook(path: Path) -> Playbook:
    steps = json.loads(path.read_text())["steps"]
    return Playbook(
        tuple(Step(item["step"], item["name"], item["day"], item["subject"], item["body"]) for item in steps)
    )


def build_context(settings: Settings, sessions: Sessions) -> Context:
    return Context(settings, sessions, Rules(load_playbook(settings.data_dir / "playbook.json")))


def build_models(settings: Settings, quota: Quota) -> list[Model]:
    key = settings.groq_api_key.get_secret_value()
    if not key:
        return []
    client = GroqClient(api_key=key, timeout=settings.groq_timeout, base_url=settings.groq_base_url or None)
    return [Model(name, client, quota) for name in settings.models]


def build_reader(settings: Settings, sessions: Sessions) -> Reader:
    return Reader(build_models(settings, PostgresQuota(sessions)), PostgresReadingCache(sessions))
