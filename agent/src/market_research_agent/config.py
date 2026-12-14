from dataclasses import asdict, dataclass
from typing import Any

FANOUT_CONCURRENCY = 1
RECURSION_LIMIT = 80
MAX_IDEA_CHARS = 1500
MAX_PDF_CHARS = 50_000
MAX_WEB_CHARS = 10_000
MAX_PDFS_PER_RUN = 2


@dataclass(frozen=True)
class RunConfig:
    max_rounds: int
    max_subquestions: int
    max_sources_per_subquestion: int


DEFAULTS = RunConfig(max_rounds=2, max_subquestions=4, max_sources_per_subquestion=3)
CEILINGS = RunConfig(max_rounds=3, max_subquestions=6, max_sources_per_subquestion=5)
MINIMUMS = RunConfig(max_rounds=1, max_subquestions=1, max_sources_per_subquestion=1)


def _clamp(value: Any, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return low
    return max(low, min(high, number))


def clamp_config(
    max_rounds: Any = None,
    max_subquestions: Any = None,
    max_sources_per_subquestion: Any = None,
) -> RunConfig:
    return RunConfig(
        max_rounds=_clamp(
            DEFAULTS.max_rounds if max_rounds is None else max_rounds,
            MINIMUMS.max_rounds,
            CEILINGS.max_rounds,
        ),
        max_subquestions=_clamp(
            DEFAULTS.max_subquestions if max_subquestions is None else max_subquestions,
            MINIMUMS.max_subquestions,
            CEILINGS.max_subquestions,
        ),
        max_sources_per_subquestion=_clamp(
            DEFAULTS.max_sources_per_subquestion
            if max_sources_per_subquestion is None
            else max_sources_per_subquestion,
            MINIMUMS.max_sources_per_subquestion,
            CEILINGS.max_sources_per_subquestion,
        ),
    )


def config_to_dict(config: RunConfig) -> dict[str, int]:
    return asdict(config)
