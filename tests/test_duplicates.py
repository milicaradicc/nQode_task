from expense_pipeline.duplicates import SubmittedDocument, find_duplicates
from expense_pipeline.models import ExtractedDocument, LineItem


def submitted(claim_id, pdf, issuer, number):
    return SubmittedDocument(claim_id, pdf, ExtractedDocument(
        document_type="receipt", issuer=issuer, document_number=number, date=None, time=None, currency="EUR",
        total=1, line_items=[LineItem(description="Item", amount=1, nights=None)],
    ))


def test_same_issuer_and_number_is_a_duplicate_even_in_a_different_file():
    found = find_duplicates([
        submitted(1, b"a", "Kod Lale", "33311/2026"),
        submitted(2, b"b", "KOD LALE", "No. 33311/2026"),
        submitted(3, b"c", "Other", "33311/2026"),
    ])

    assert found == {1: [2], 2: [1], 3: []}


def test_same_file_is_a_duplicate_even_without_a_document_number():
    found = find_duplicates([submitted(1, b"a", "A", ""), submitted(2, b"a", "B", ""), submitted(3, b"c", "A", "")])

    assert found == {1: [2], 2: [1], 3: []}
