"""Grades the real models against the answer key.

uv run python -m evals.run                 every case once
uv run python -m evals.run --trials 3      every case three times, to see how steady it is
uv run python -m evals.run --model openai/gpt-oss-20b     one model on its own
"""

import argparse
import asyncio
import json
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from followup.agent.contract import Reading
from followup.agent.interpret import claims_from
from followup.agent.quota import MemoryQuota
from followup.agent.reader import AllModelsBusy, Attempt, Reader
from followup.config import get_settings
from followup.services.context import build_models

from .cases import Case, load_cases, problems

REPORTS = Path(__file__).parent / "reports"


class NoCache:
    """An eval must ask the models every time."""

    async def get(self, key: str) -> Reading | None:
        return None

    async def put(self, key: str, reading: Reading, model: str) -> None:
        return None


@dataclass(frozen=True, slots=True)
class Result:
    case: Case
    problems: list[str]
    attempts: tuple[Attempt, ...]
    seconds: float


async def grade(reader: Reader, case: Case, slots: asyncio.Semaphore) -> Result:
    async with slots:
        while True:
            started = time.perf_counter()
            try:
                result = await reader.read(case.email)
                break
            except AllModelsBusy as busy:
                await asyncio.sleep(min(busy.retry_after, 60) + 0.2)
        seconds = time.perf_counter() - started
    claims = claims_from(result.reading, case.email) if result.reading else None
    return Result(case, problems(case, claims), result.attempts, seconds)


def report(results: list[Result], trials: int) -> dict[str, object]:
    passed = [result for result in results if not result.problems]
    by_case: defaultdict[str, list[bool]] = defaultdict(list)
    for result in results:
        by_case[f"{result.case.group}/{result.case.id}"].append(not result.problems)
    groups: defaultdict[str, list[bool]] = defaultdict(list)
    for result in results:
        groups[result.case.group].append(not result.problems)
    final = Counter((r.attempts[-1].model or r.attempts[-1].source) if r.attempts else "a person" for r in results)
    model_times = [a.latency_ms for r in results for a in r.attempts if a.source == "model" and a.latency_ms]
    cost = sum(a.cost_usd or 0 for r in results for a in r.attempts)

    print(f"\n{len(passed)} of {len(results)} right ({len(passed) / len(results):.1%})")
    for group, outcomes in groups.items():
        print(f"  {group:<8} {sum(outcomes)} of {len(outcomes)}")
    if trials > 1:
        steady = sum(all(outcomes) for outcomes in by_case.values())
        print(f"  right every time: {steady} of {len(by_case)}")
    print("\nRead by:", ", ".join(f"{name} {count}" for name, count in final.most_common()))
    if model_times:
        p95 = statistics.quantiles(model_times, n=20)[-1] if len(model_times) > 1 else model_times[0]
        print(f"Model time: {statistics.median(model_times):.0f} ms typical, {p95:.0f} ms at the slow end")
    print(f"Cost: ${cost:.4f} for {len(results)} emails")
    wrong = [result for result in results if result.problems]
    if wrong:
        print("\nWrong:")
    for result in wrong:
        print(f"  {result.case.group}/{result.case.id}: {'; '.join(result.problems)}\n    “{result.case.email.text}”")
        for attempt in result.attempts:
            failed = [check.detail for check in attempt.checks if not check.passed]
            print(f"    {attempt.model or attempt.source}: {attempt.error or '; '.join(failed) or 'passed its checks'}")
    return {
        "at": datetime.now(UTC).isoformat(),
        "right": len(passed),
        "total": len(results),
        "cost_usd": cost,
        "wrong": {f"{r.case.group}/{r.case.id}": r.problems for r in wrong},
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--model")
    parser.add_argument("--group", choices=["samples", "messy", "hostile", "unseen"])
    parser.add_argument("--only", nargs="+", help="Case ids, such as 21 or new-year")
    options = parser.parse_args()

    settings = get_settings()
    if options.model:
        settings = settings.model_copy(update={"models": [options.model]})
    models = build_models(settings, MemoryQuota())
    if not models:
        raise SystemExit("Set GROQ_API_KEY in .env first")
    reader = Reader(models, NoCache())
    cases = [
        case
        for case in load_cases()
        if options.group in {None, case.group} and (not options.only or case.id in options.only)
    ]
    slots = asyncio.Semaphore(8)
    results = await asyncio.gather(*(grade(reader, case, slots) for case in cases * options.trials))
    await reader.close()

    summary = report(list(results), options.trials)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / f"{datetime.now(UTC):%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps({"models": settings.models, **summary}, indent=2, ensure_ascii=False))
    print(f"\nSaved to {path.relative_to(REPORTS.parent.parent)}")


if __name__ == "__main__":
    asyncio.run(main())
