"""Finds claims that use the same document."""

import hashlib
import re
from collections import defaultdict
from typing import Dict, List, NamedTuple

from .models import ExtractedDocument


class SubmittedDocument(NamedTuple):
    claim_id: int
    pdf: bytes
    document: ExtractedDocument


def find_duplicates(submitted: List[SubmittedDocument]) -> Dict[int, List[int]]:
    claims_by_key = defaultdict(set)
    for item in submitted:
        for key in _keys(item):
            claims_by_key[key].add(item.claim_id)

    return {
        item.claim_id: sorted(set().union(*(claims_by_key[key] for key in _keys(item))) - {item.claim_id})
        for item in submitted
    }


def _keys(item: SubmittedDocument) -> List[str]:
    keys = ["file:" + hashlib.sha256(item.pdf).hexdigest()]
    number = re.sub(r"^NO(?=\d)", "", _normalize(item.document.document_number))
    if number:
        keys.append(f"document:{_normalize(item.document.issuer)}:{number}")
    return keys


def _normalize(value: str) -> str:
    return "".join(character for character in value.upper() if character.isalnum())
