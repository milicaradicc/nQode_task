from datetime import date
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    TICKET = "ticket"
    CREDIT_NOTE = "credit_note"
    OTHER = "other"


class Category(str, Enum):
    MEAL = "meal"
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    EQUIPMENT = "equipment"
    SOFTWARE = "software"
    SERVICES = "services"
    OTHER = "other"


class TransportType(str, Enum):
    NONE = "none"
    PUBLIC_TRANSPORT = "public_transport"
    TAXI = "taxi"
    OTHER = "other"


class PurposeStatus(str, Enum):
    CLEAR = "clear"
    MISSING = "missing"


class Timing(str, Enum):
    USUAL = "usual"
    UNUSUAL = "unusual"
    NOT_PRINTED = "not_printed"


class Decision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class Claim(BaseModel):
    # one row of claims.csv

    id: int
    employee: str
    submitted_date: date
    amount_eur: Decimal
    description: str
    document: str


class LineItem(BaseModel):
    description: str
    amount: Decimal  
    nights: Optional[int]  


class ExtractedDocument(BaseModel):
    # facts the AI read from the PDF 
    document_type: DocumentType
    issuer: str
    document_number: str
    date: Optional[str]
    time: Optional[str]
    currency: str
    total: Decimal
    line_items: List[LineItem] = Field(min_length=1)

    @property
    def weekday(self) -> Optional[str]:
        # calculated here because language models are unreliable at working out weekdays
        try:
            return date.fromisoformat(self.date or "").strftime("%A")
        except ValueError:
            return None


class LineAssessment(BaseModel):
    index: int  # zero-based position of the line item in the document
    category: Category
    transport_type: TransportType
    is_alcohol: bool
    is_personal: bool


class BusinessPurpose(BaseModel):
    # narrow questions are easier for a small model than one broad question
    items_match_claim: bool
    timing: Timing  # does the printed time fit the stated activity?
    status: PurposeStatus
    explanation: str = Field(min_length=1)


class Assessment(BaseModel):
    # what the AI concluded about the meaning of the expense

    lines: List[LineAssessment]
    client_name: Optional[str]
    purpose: BusinessPurpose


class ClaimResult(BaseModel):
    # one row of results.csv
    id: int
    category: Category
    amount_eur: Decimal
    decision: Decision
    reasoning: str


class PolicyLimits(BaseModel):
    meal_eur: Decimal
    client_meal_eur: Decimal
    accommodation_per_night_eur: Decimal
    purchase_eur: Decimal


class ExpensePolicy(BaseModel):
    rules: List[str]
    limits: PolicyLimits
