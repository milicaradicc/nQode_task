import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from .analyzer import ExpenseAnalyzer
from .files import InputError, read_claims, read_policy, write_results
from .gemini import AiConfigurationError, GeminiClient
from .pipeline import process_claims
from .policy import PolicyEngine


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m expense_pipeline", description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"),
                        help="folder with claims.csv, expense_policy.json and documents/ (default: data)")
    parser.add_argument("--output", type=Path, default=Path("results.csv"), help="result file (default: results.csv)")
    parser.add_argument("--no-cache", action="store_true", help="ask the AI again instead of using saved answers")
    args = parser.parse_args()

    load_dotenv(Path(".env"))
    try:
        return run(args)
    except KeyboardInterrupt:
        print("\nStopped. Run the command again to continue from the saved answers.", file=sys.stderr)
        return 130
    except (InputError, AiConfigurationError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def run(args: argparse.Namespace) -> int:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise InputError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")

    model = os.environ.get("GEMINI_MODEL") or "gemini-flash-lite-latest"
    limit = os.environ.get("GEMINI_REQUESTS_PER_MINUTE") or "12"
    if not limit.isdigit() or int(limit) == 0:
        raise InputError("GEMINI_REQUESTS_PER_MINUTE must be a positive whole number.")

    claims = read_claims(args.data / "claims.csv")
    policy = read_policy(args.data / "expense_policy.json")
    client = GeminiClient(
        api_key=api_key,
        model=model,
        requests_per_minute=int(limit),
        cache_dir=None if args.no_cache else Path(".cache"),
        api_url=os.environ.get("GEMINI_API_URL") or "https://generativelanguage.googleapis.com",
    )

    print(f"{len(claims)} claims, model {model}, at most {limit} requests per minute")
    results = process_claims(
        claims, args.data / "documents", ExpenseAnalyzer(client, policy), PolicyEngine(policy.limits)
    )
    write_results(args.output, results)

    counts = Counter(result.decision.value for result in results)
    print(f"Saved {args.output}: " + ", ".join(f"{name} {count}" for name, count in sorted(counts.items())))
    return 0


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and not name.strip().startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


if __name__ == "__main__":
    sys.exit(main())
