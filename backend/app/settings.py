import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    kill_switch: bool = False
    max_concurrent_runs: int = 2
    run_timeout_seconds: int = 1200
    per_ip_per_hour: int = 2
    per_ip_per_day: int = 5
    max_idea_chars: int = 1500
    trust_forwarded_headers: bool = False
    ip_hash_salt: str = ""
    agent_mode: str = "local"
    foundry_project_endpoint: str = ""
    foundry_agent_name: str = ""
    foundry_model: str = "gpt-5-mini"
    static_dir: str = ""
    log_level: str = "INFO"
    rate_limit_backend: str = "memory"
    cosmos_endpoint: str = ""
    cosmos_database: str = "market-research"
    cosmos_container: str = "rate-limits"


def load_settings() -> Settings:
    return Settings(
        kill_switch=_env_bool("KILL_SWITCH"),
        max_concurrent_runs=_env_int("MAX_CONCURRENT_RUNS", 2),
        run_timeout_seconds=_env_int("RUN_TIMEOUT_SECONDS", 1200),
        per_ip_per_hour=_env_int("PER_IP_PER_HOUR", 2),
        per_ip_per_day=_env_int("PER_IP_PER_DAY", 5),
        max_idea_chars=_env_int("MAX_IDEA_CHARS", 1500),
        trust_forwarded_headers=_env_bool("TRUST_FORWARDED_HEADERS"),
        ip_hash_salt=os.environ.get("IP_HASH_SALT", ""),
        agent_mode=os.environ.get("AGENT_MODE", "local"),
        foundry_project_endpoint=os.environ.get("FOUNDRY_PROJECT_ENDPOINT", ""),
        foundry_agent_name=os.environ.get("FOUNDRY_AGENT_NAME", ""),
        foundry_model=os.environ.get("AZURE_AI_MODEL_DEPLOYMENT_NAME", "gpt-5-mini"),
        static_dir=os.environ.get("STATIC_DIR", ""),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
        rate_limit_backend=os.environ.get("RATE_LIMIT_BACKEND", "memory"),
        cosmos_endpoint=os.environ.get("COSMOS_ENDPOINT", ""),
        cosmos_database=os.environ.get("COSMOS_DATABASE", "market-research"),
        cosmos_container=os.environ.get("COSMOS_CONTAINER", "rate-limits"),
    )
