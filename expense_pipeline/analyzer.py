"""The two AI steps: reading the document and judging the expense."""

import base64
import json
from pathlib import Path

from .gemini import GeminiClient
from .models import Assessment, Claim, ExpensePolicy, ExtractedDocument

PROMPTS = Path(__file__).parent / "prompts"


class ExpenseAnalyzer:
    def __init__(self, client: GeminiClient, policy: ExpensePolicy):
        rules = "\n".join(f"{number}. {rule}" for number, rule in enumerate(policy.rules, start=1))
        self._client = client
        self._extract_prompt = _read("extract.md")
        self._extract_schema = json.loads(_read("extract.schema.json"))
        self._assess_prompt = _read("assess.md").replace("{{policy}}", rules)
        self._assess_schema = json.loads(_read("assess.schema.json"))

    def extract(self, pdf: bytes) -> ExtractedDocument:
        part = {"inlineData": {"mimeType": "application/pdf", "data": base64.b64encode(pdf).decode()}}
        return self._client.generate(
            _build_request(self._extract_prompt, part, self._extract_schema), ExtractedDocument.model_validate_json
        )

    def assess(self, claim: Claim, document: ExtractedDocument) -> Assessment:
        facts = {
            "claim": {"description": claim.description, "submitted_date": claim.submitted_date.isoformat()},
            "document": {
                "type": document.document_type.value,
                "issuer": document.issuer,
                "date": document.date,
                "weekday": document.weekday,
                "time": document.time,
                "line_items": [
                    {"index": index, "description": item.description, "amount": float(item.amount)}
                    for index, item in enumerate(document.line_items)
                ],
            },
        }

        def parse(answer: str) -> Assessment:
            assessment = Assessment.model_validate_json(answer)
            if sorted(line.index for line in assessment.lines) != list(range(len(document.line_items))):
                raise ValueError("the assessment does not cover every line item exactly once")
            return assessment

        part = {"text": json.dumps(facts, ensure_ascii=False)}
        return self._client.generate(_build_request(self._assess_prompt, part, self._assess_schema), parse)


def _build_request(instructions: str, part: dict, schema: dict) -> dict:
    return {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema},
    }


def _read(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")
