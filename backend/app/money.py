"""Indian money amounts in free text: ₹6,00,000 · Rs. 250000 · 10L · 5 lakh · 1 crore · 50k."""

import re

_PATTERNS = [
    (r"(\d+(?:\.\d+)?)\s*(?:crores?|cr)\b(?!-)", 10_000_000),
    (r"(\d+(?:\.\d+)?)\s*(?:lakhs?|lacs?|l)\b", 100_000),
    (r"(?:₹|\brs\.?|\binr)\s*(\d[\d,]*(?:\.\d+)?)", 1),
    (r"(?:budget|cut|spend)[^\d]{0,16}(\d[\d,]{4,})", 1),
    (r"(\d+(?:\.\d+)?)\s*(?:k|thousand|hazaa?r)\b", 1_000),
]


def parse_inr(text: str) -> int | None:
    for rx, scale in _PATTERNS:
        m = re.search(rx, text, re.IGNORECASE)
        if m:
            value = round(float(m.group(1).replace(",", "")) * scale)
            if 0 < value <= 500_000_000:
                return value
    return None
