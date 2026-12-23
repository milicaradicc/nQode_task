from decimal import Decimal
from typing import Dict, Iterable, List, NamedTuple

from .models import (
    Assessment,
    Category,
    Claim,
    ClaimResult,
    Decision,
    DocumentType,
    ExtractedDocument,
    LineAssessment,
    LineItem,
    PolicyLimits,
    PurposeStatus,
    Timing,
    TransportType,
)

TOLERANCE = Decimal("0.01")
PURCHASE_CATEGORIES = (Category.EQUIPMENT, Category.SOFTWARE, Category.SERVICES)


class Line(NamedTuple):
    item: LineItem
    assessment: LineAssessment


class Review(NamedTuple):
    reason: str
    check: str  # what the reviewer should check


class PolicyEngine:
    def __init__(self, limits: PolicyLimits):
        self._limits = limits

    def evaluate(
        self, claim: Claim, document: ExtractedDocument, assessment: Assessment, duplicate_ids: List[int]
    ) -> ClaimResult:
        lines = [Line(document.line_items[line.index], line) for line in assessment.lines]
        category = _main_category(lines)
        amount = document.total if _is_euro(document) else claim.amount_eur

        # Blocking reviews come first: these cases always need a person, whatever the other rules say.
        blocking = _blocking_reviews(document, duplicate_ids)
        rejections = self._rejections(claim, document, assessment, lines)
        reviews = self._reviews(claim, document, assessment, lines, category)

        if blocking:
            decision, reasoning = Decision.MANUAL_REVIEW, _describe_reviews(blocking)
        elif rejections:
            # Two reasons are enough to act on, and they keep the explanation short.
            decision, reasoning = Decision.REJECTED, " ".join(_sentence(reason) for reason in rejections[:2])
        elif reviews:
            decision, reasoning = Decision.MANUAL_REVIEW, _describe_reviews(reviews)
        else:
            decision, reasoning = Decision.APPROVED, self._describe_approval(assessment, lines)

        return ClaimResult(id=claim.id, category=category, amount_eur=amount, decision=decision, reasoning=reasoning)

    def _rejections(
        self, claim: Claim, document: ExtractedDocument, assessment: Assessment, lines: List[Line]
    ) -> List[str]:
        reasons = []

        alcohol = [line for line in lines if line.assessment.is_alcohol]
        if alcohol:
            reasons.append(f"Alcohol is not reimbursed ({_names(alcohol)})")

        personal = [line for line in lines if line.assessment.is_personal]
        if personal:
            reasons.append(
                f"Personal expenses are not reimbursed: the document lists {_names(personal)}, "
                f'while the claim says "{claim.description}"'
            )

        if _needs_purpose(lines) and assessment.purpose.status == PurposeStatus.MISSING:
            reasons.append(f"The claim has no clear business purpose. {_sentence(assessment.purpose.explanation)}")

        if abs(claim.amount_eur - document.total) > TOLERANCE:
            reasons.append(
                f"The claimed amount of {_eur(claim.amount_eur)} does not match "
                f"the document total of {_eur(document.total)}"
            )

        meals = _total(lines, Category.MEAL)
        if meals > self._meal_limit(assessment):
            reasons.append(
                f"The meal costs {_eur(meals)}, over the {_eur(self._meal_limit(assessment))} limit "
                f"for {_meal_kind(assessment)}"
            )

        price_per_night = max(_prices_per_night(lines), default=Decimal(0))
        if price_per_night > self._limits.accommodation_per_night_eur:
            reasons.append(
                f"Accommodation costs {_eur(price_per_night)} per night, "
                f"over the {_eur(self._limits.accommodation_per_night_eur)} limit"
            )

        return reasons

    def _reviews(
        self, claim: Claim, document: ExtractedDocument, assessment: Assessment, lines: List[Line], category: Category
    ) -> List[Review]:
        reviews = []

        if _needs_purpose(lines) and not assessment.purpose.items_match_claim:
            reviews.append(Review(
                f'The document lists {_names(lines)}, which does not match the claim "{claim.description}"',
                "with the employee what was bought and why",
            ))

        if _needs_purpose(lines) and assessment.purpose.timing == Timing.UNUSUAL:
            reviews.append(Review(
                f'The document is from {document.weekday or document.date} at {document.time}, '
                f'an unusual time for "{claim.description}"',
                "with the employee whether this was a business expense",
            ))

        purchases = _total(lines, *PURCHASE_CATEGORIES)
        if purchases > self._limits.purchase_eur:
            reviews.append(Review(
                f"Equipment, software and services cost {_eur(purchases)}, "
                f"over the {_eur(self._limits.purchase_eur)} automatic approval limit",
                f"whether the purchase was needed and agreed in advance ({_names(lines)})",
            ))

        if any(line.assessment.category == Category.ACCOMMODATION and not _has_nights(line) for line in lines):
            reviews.append(Review(
                "The number of nights is not stated on the document",
                f"that the price per night is at most {_eur(self._limits.accommodation_per_night_eur)}",
            ))

        if category == Category.OTHER:
            reviews.append(Review(
                f"No policy rule covers this expense ({_names(lines)})", "whether it can be reimbursed"
            ))

        return reviews

    def _describe_approval(self, assessment: Assessment, lines: List[Line]) -> str:
        passed = []

        meals = _total(lines, Category.MEAL)
        if meals > 0:
            passed.append(
                f"{_eur(meals)} is within the {_eur(self._meal_limit(assessment))} limit for {_meal_kind(assessment)}"
            )

        prices = _prices_per_night(lines)
        if prices:
            passed.append(
                f"{_eur(max(prices))} per night is within the "
                f"{_eur(self._limits.accommodation_per_night_eur)} accommodation limit"
            )

        purchases = _total(lines, *PURCHASE_CATEGORIES)
        if purchases > 0:
            passed.append(
                f"{_eur(purchases)} is within the {_eur(self._limits.purchase_eur)} limit "
                "for equipment, software and services"
            )

        if not _needs_purpose(lines):
            passed.append("public transport is always approved")
        elif any(line.assessment.transport_type == TransportType.TAXI for line in lines):
            passed.append("the taxi ride was for business")

        checks = ", ".join(passed) + (", and " if passed else "") + "the claimed amount matches the document"
        return f"{_sentence(assessment.purpose.explanation)} {_sentence(checks)}"

    def _meal_limit(self, assessment: Assessment) -> Decimal:
        return self._limits.client_meal_eur if _client(assessment) else self._limits.meal_eur


def _blocking_reviews(document: ExtractedDocument, duplicate_ids: List[int]) -> List[Review]:
    reviews = []

    if document.document_type == DocumentType.CREDIT_NOTE or document.total < 0:
        reviews.append(Review(
            f"The document is a credit note for {_eur(document.total)}",
            "which original claim the refund belongs to and whether that claim was already paid",
        ))

    if duplicate_ids:
        reviews.append(Review(
            f"The same document (No. {document.document_number}, {document.issuer}) "
            f"is also submitted in claim {', '.join(map(str, duplicate_ids))}",
            "which of the claims is valid, so the document is paid only once",
        ))

    sum_of_lines = sum(item.amount for item in document.line_items)
    if abs(sum_of_lines - document.total) > TOLERANCE:
        reviews.append(Review(
            f"The line items add up to {sum_of_lines:.2f}, but the document total is {document.total:.2f}",
            "the amounts on the document",
        ))

    if not _is_euro(document):
        reviews.append(Review(
            f"The document is in {document.currency}, not in EUR", "the exchange rate and the amount in EUR"
        ))

    return reviews


def _main_category(lines: List[Line]) -> Category:
    """The category with the largest total. Absolute values keep credit notes comparable."""
    totals: Dict[Category, Decimal] = {}
    for line in lines:
        category = line.assessment.category
        totals[category] = totals.get(category, Decimal(0)) + line.item.amount
    return max(totals, key=lambda category: abs(totals[category]))


def _needs_purpose(lines: List[Line]) -> bool:
    """The policy always approves public transport, so only other expenses need a purpose."""
    return any(line.assessment.transport_type != TransportType.PUBLIC_TRANSPORT for line in lines)


def _is_euro(document: ExtractedDocument) -> bool:
    return document.currency.strip().upper() == "EUR"


def _has_nights(line: Line) -> bool:
    return line.item.nights is not None and line.item.nights > 0


def _prices_per_night(lines: List[Line]) -> List[Decimal]:
    return [
        line.item.amount / line.item.nights
        for line in lines
        if line.assessment.category == Category.ACCOMMODATION and _has_nights(line)
    ]


def _total(lines: List[Line], *categories: Category) -> Decimal:
    return sum((line.item.amount for line in lines if line.assessment.category in categories), Decimal(0))


def _client(assessment: Assessment) -> str:
    return (assessment.client_name or "").strip()


def _meal_kind(assessment: Assessment) -> str:
    client = _client(assessment)
    return f"a meal with a client ({client})" if client else "a meal without a named client"


def _describe_reviews(reviews: List[Review]) -> str:
    reasons = "; ".join(review.reason for review in reviews)
    checks = ", and ".join(review.check for review in reviews)
    return f"{_sentence(reasons)} Reviewer should check {checks}."


def _names(lines: Iterable[Line]) -> str:
    return ", ".join(line.item.description for line in lines)


def _clause(text: str) -> str:
    return text.strip().rstrip(".")


def _sentence(text: str) -> str:
    text = _clause(text)
    return text[:1].upper() + text[1:] + "."


def _eur(amount: Decimal) -> str:
    return f"{amount:.2f} EUR"
