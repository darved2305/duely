"""Every setting, read from the environment. See .env.example for what each one is for."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]


class Mailbox(BaseSettings):
    """One email account: how to sign in, send and receive."""

    address: str = ""
    password: SecretStr = SecretStr("")
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    #: Off only for the local test server.
    tls: bool = True
    sent_folder: str = "[Gmail]/Sent Mail"

    @property
    def ready(self) -> bool:
        return bool(self.address and self.password.get_secret_value())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_nested_delimiter="__", extra="ignore")

    database_url: str = "postgresql+asyncpg://followup@localhost:5544/followup"
    data_dir: Path = ROOT / "data"

    agent_mail: Mailbox = Field(default_factory=Mailbox)
    #: Plays all twenty customers in a demo. Each gets their own +tag address.
    customer_mail: Mailbox = Field(default_factory=Mailbox)
    #: A last line of defence: mail is refused for anyone not matching, whatever the database says.
    allowed_recipients: Annotated[list[str], NoDecode] = []
    emails_per_day: int = 450
    sender_name: str = "Accounts Receivable"

    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str | None = None
    groq_timeout: float = 15.0
    #: Tried in order. The next one runs when the last is busy, down, or fails the checks.
    models: Annotated[list[str], NoDecode] = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]

    worker_concurrency: int = 16
    api_host: str = "127.0.0.1"
    api_port: int = 8010
    #: How many changes and questions one visitor can send in a minute. 0 means no limit.
    visitor_changes_per_minute: int = 0
    visitor_questions_per_minute: int = 0
    log_json: bool = False

    @field_validator("database_url")
    @classmethod
    def _use_asyncpg(cls, value: str) -> str:
        """Hosts hand out postgres:// addresses. SQLAlchemy needs to be told which driver to use."""
        return re.sub(r"^postgres(ql)?://", "postgresql+asyncpg://", value)

    @field_validator("allowed_recipients", "models", mode="before")
    @classmethod
    def _split(cls, value: object) -> object:
        return [item.strip() for item in value.split(",") if item.strip()] if isinstance(value, str) else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
