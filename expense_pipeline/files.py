import csv
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import List

from pydantic import ValidationError

from .models import Claim, ClaimResult, ExpensePolicy

RESULT_COLUMNS = ["id", "category", "amount_eur", "decision", "reasoning"]


class InputError(Exception):
    """An input file is missing or not valid."""


def read_claims(path: Path) -> List[Claim]:
    claims = []
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            try:
                claims.append(Claim.model_validate(row))
            except ValidationError as error:
                problem = error.errors()[0]
                field = ".".join(str(part) for part in problem["loc"])
                raise InputError(f"{path}, line {reader.line_num}, {field}: {problem['msg']}") from error
    if not claims:
        raise InputError(f"{path} contains no claims.")
    return claims


def read_policy(path: Path) -> ExpensePolicy:
    try:
        return ExpensePolicy.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as error:
        raise InputError(f"{path} is not valid: {error}") from error


def write_results(path: Path, results: List[ClaimResult]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(RESULT_COLUMNS)
        for result in results:
            amount = result.amount_eur.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            writer.writerow([result.id, result.category.value, amount, result.decision.value, result.reasoning])
