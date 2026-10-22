from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# Sales number: company code (2-3 letters) + monthly sequence (3 digits) +
# employee/date segment (6-9 digits). Newer sales forms append -F-<monthly count>.
# Purchase numbers append -CG-<line number> to either sales-number form.
_SALES_CORE = r"[A-Z]{2,3}\d{3}-\d{6,9}"
PURCHASE_RE = re.compile(
    rf"(?<![A-Z0-9])({_SALES_CORE}(?:-F-\d+)?-CG-\d+)(?![A-Z0-9-])"
)
SALES_RE = re.compile(rf"(?<![A-Z0-9])({_SALES_CORE}(?:-F-\d+)?)(?![A-Z0-9-])")
CONTRACT_LIKE_RE = re.compile(r"[A-Za-z0-9]{2,6}\d{1,6}\s*[-—－]?\s*[A-Za-z0-9—－-]{4,}")


@dataclass(frozen=True)
class ContractExtraction:
    sales: list[str]
    purchases: list[str]
    has_contract_like_text: bool


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _normalize_remark(remark: str | None) -> str:
    """Normalize known OCR/typing variants before contract-number matching."""
    text = (remark or "").strip().upper().replace("—", "-").replace("－", "-")

    # Correct only contract-like prefixes, so ordinary remark text is untouched.
    text = re.sub(r"(?<![A-Z0-9])0Z(?=\d{3})", "OZ", text)
    text = re.sub(r"(?<![A-Z0-9])FT(?=\d{3})", "FJ", text)

    # Contract numbers require a hyphen after the 2-3 letter company code and
    # its fixed three-digit monthly sequence. Add it when the remark omitted it.
    text = re.sub(r"(?<![A-Z0-9])([A-Z]{2,3}\d{3})(?=\d)", r"\1-", text)
    return text


def extract_contracts(remark: str | None) -> ContractExtraction:
    text = _normalize_remark(remark)
    purchase_matches = list(PURCHASE_RE.finditer(text))
    purchases = _unique(match.group(1) for match in purchase_matches)
    # SALES_RE intentionally rejects a sales-number prefix immediately followed
    # by "-CG-". Add that prefix back from purchase matches, then sort all sales
    # candidates by their first position in the remark.
    sales_candidates = [(match.start(1), match.group(1)) for match in SALES_RE.finditer(text)]
    sales_candidates.extend(
        (match.start(1), match.group(1).split("-CG-", 1)[0]) for match in purchase_matches
    )
    sales = _unique(value for _, value in sorted(sales_candidates, key=lambda item: item[0]))
    return ContractExtraction(
        sales=sales,
        purchases=purchases,
        has_contract_like_text=bool(CONTRACT_LIKE_RE.search(text)),
    )
