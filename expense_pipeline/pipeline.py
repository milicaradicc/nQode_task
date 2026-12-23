from pathlib import Path
from typing import Callable, Dict, List

from .analyzer import ExpenseAnalyzer
from .duplicates import SubmittedDocument, find_duplicates
from .gemini import AiUnavailableError
from .models import Category, Claim, ClaimResult, Decision
from .policy import PolicyEngine


def process_claims(
    claims: List[Claim],
    documents_dir: Path,
    analyzer: ExpenseAnalyzer,
    engine: PolicyEngine,
    log: Callable[[str], None] = print,
) -> List[ClaimResult]:
    submitted: Dict[int, SubmittedDocument] = {}
    failures: Dict[int, str] = {}

    log("Step 1/2: reading documents")
    for claim in claims:
        log(f"  claim {claim.id}: {claim.document}")
        try:
            pdf = (documents_dir / Path(claim.document).name).read_bytes()
            submitted[claim.id] = SubmittedDocument(claim.id, pdf, analyzer.extract(pdf))
        except OSError:
            failures[claim.id] = f"the document {claim.document} could not be opened"
        except AiUnavailableError as error:
            failures[claim.id] = str(error)

    duplicates = find_duplicates(list(submitted.values()))

    log("Step 2/2: assessing claims")
    results = []
    for claim in claims:
        if claim.id not in failures:
            document = submitted[claim.id].document
            try:
                assessment = analyzer.assess(claim, document)
                results.append(engine.evaluate(claim, document, assessment, duplicates[claim.id]))
            except AiUnavailableError as error:
                failures[claim.id] = str(error)
        if claim.id in failures:
            results.append(_not_processed(claim, failures[claim.id]))
        log(f"  claim {claim.id}: {results[-1].decision.value}")

    if failures:
        log(f"Warning: {len(failures)} claim(s) could not be processed and went to manual review.")
    return results


def _not_processed(claim: Claim, problem: str) -> ClaimResult:
    return ClaimResult(
        id=claim.id,
        category=Category.OTHER,
        amount_eur=claim.amount_eur,
        decision=Decision.MANUAL_REVIEW,
        reasoning=(
            f"The claim could not be processed automatically: {problem}. "
            "Reviewer should check the whole document by hand; the amount shown is the claimed one."
        ),
    )
