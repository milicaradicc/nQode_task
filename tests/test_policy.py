from datetime import date
from decimal import Decimal

import pytest

from expense_pipeline.models import (
    Assessment, BusinessPurpose, Claim, ExtractedDocument, LineAssessment, LineItem, PolicyLimits,
)
from expense_pipeline.policy import PolicyEngine

ENGINE = PolicyEngine(PolicyLimits(meal_eur=30, client_meal_eur=80, accommodation_per_night_eur=120, purchase_eur=200))


def line(amount, category, nights=None, transport="none", alcohol=False, personal=False):
    return Decimal(str(amount)), category, nights, transport, alcohol, personal


def evaluate(*lines, claimed=None, client=None, purpose="clear", items_match=True, timing="usual",
             type="receipt", currency="EUR", total=None,
             duplicates=()):
    total = sum(item[0] for item in lines) if total is None else Decimal(total)
    document = ExtractedDocument(
        document_type=type, issuer="Shop", document_number="1/2026", date="2026-12-10", time="13:00",
        currency=currency, total=total,
        line_items=[LineItem(description="Item", amount=item[0], nights=item[2]) for item in lines],
    )
    assessment = Assessment(
        lines=[
            LineAssessment(index=i, category=item[1], transport_type=item[3], is_alcohol=item[4], is_personal=item[5])
            for i, item in enumerate(lines)
        ],
        client_name=client,
        purpose=BusinessPurpose(
            items_match_claim=items_match, timing=timing, status=purpose, explanation="The claim describes it."
        ),
    )
    claim = Claim(id=1, employee="Ana", submitted_date=date(2026, 12, 10), description="Description",
                  amount_eur=total if claimed is None else claimed, document="document.pdf")
    return ENGINE.evaluate(claim, document, assessment, list(duplicates))


@pytest.mark.parametrize("amount, client, expected", [
    ("30.00", None, "APPROVED"),
    ("30.01", None, "REJECTED"),
    ("80.00", "Beta Ltd", "APPROVED"),
    ("80.01", "Beta Ltd", "REJECTED"),
])
def test_meal_limit_depends_on_a_named_client(amount, client, expected):
    assert evaluate(line(amount, "meal"), client=client).decision == expected


@pytest.mark.parametrize("category", ["equipment", "software", "services"])
def test_purchase_goes_to_review_only_above_200(category):
    assert evaluate(line("200.00", category)).decision == "APPROVED"
    assert evaluate(line("200.01", category)).decision == "MANUAL_REVIEW"


def test_accommodation_limit_applies_per_night():
    assert evaluate(line(240, "accommodation", nights=2)).decision == "APPROVED"
    assert evaluate(line(300, "accommodation", nights=2)).decision == "REJECTED"
    assert evaluate(line(100, "accommodation")).decision == "MANUAL_REVIEW"


def test_hotel_invoice_is_checked_line_by_line():
    result = evaluate(line(110, "accommodation", nights=1), line(20, "meal"), line(10, "transport", transport="other"))

    assert (result.decision, result.category, result.amount_eur) == ("APPROVED", "accommodation", 140)


def test_category_is_the_one_with_the_largest_total_not_the_largest_line():
    assert evaluate(line(50, "software"), line(40, "equipment"), line(40, "equipment")).category == "equipment"


def test_alcohol_and_personal_items_are_rejected():
    assert evaluate(line(4, "meal", alcohol=True)).decision == "REJECTED"
    assert evaluate(line(40, "equipment", personal=True)).decision == "REJECTED"


def test_taxi_needs_a_business_purpose():
    taxi = line(12, "transport", transport="taxi")

    assert evaluate(taxi).decision == "APPROVED"
    assert evaluate(taxi, purpose="missing").decision == "REJECTED"


def test_doubtful_purpose_goes_to_review_with_the_reason():
    taxi = line(12, "transport", transport="taxi")

    unusual_time = evaluate(taxi, timing="unusual")
    assert unusual_time.decision == "MANUAL_REVIEW"
    assert "Thursday at 13:00" in unusual_time.reasoning
    assert evaluate(taxi, items_match=False).decision == "MANUAL_REVIEW"


def test_public_transport_is_approved_without_a_stated_purpose():
    assert evaluate(line(12, "transport", transport="public_transport"), purpose="missing").decision == "APPROVED"


def test_different_claimed_amount_is_rejected_and_the_document_amount_is_reported():
    result = evaluate(line(10, "transport", transport="public_transport"), claimed=30)

    assert (result.decision, result.amount_eur) == ("REJECTED", 10)


def test_duplicate_goes_to_review_and_names_the_other_claim():
    result = evaluate(line(18, "meal"), duplicates=[23])

    assert result.decision == "MANUAL_REVIEW"
    assert "claim 23" in result.reasoning
    assert "Reviewer should check" in result.reasoning


def test_credit_note_goes_to_review_with_a_negative_amount():
    result = evaluate(line(-20, "equipment"), type="credit_note")

    assert (result.decision, result.amount_eur) == ("MANUAL_REVIEW", -20)


def test_unreliable_or_foreign_amounts_go_to_review():
    assert evaluate(line(10, "meal"), total=20).decision == "MANUAL_REVIEW"
    assert evaluate(line(10, "meal"), currency="USD").decision == "MANUAL_REVIEW"
