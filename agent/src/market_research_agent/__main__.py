import argparse
import json

from .config import clamp_config
from .graph import run_research


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the market research graph locally.")
    parser.add_argument("idea", help="Startup or product idea to research")
    parser.add_argument("--target-customer", default="")
    parser.add_argument("--geography", default="")
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--subquestions", type=int, default=None)
    parser.add_argument("--sources", type=int, default=None)
    args = parser.parse_args()
    config = clamp_config(
        max_rounds=args.rounds,
        max_subquestions=args.subquestions,
        max_sources_per_subquestion=args.sources,
    )
    result = run_research(
        idea=args.idea,
        target_customer=args.target_customer,
        geography=args.geography,
        config=config,
    )
    print(result["report"])
    print(json.dumps(result["metrics"], indent=2))


if __name__ == "__main__":
    main()
