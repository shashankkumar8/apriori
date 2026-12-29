"""Indian money amounts in free text: ₹6,00,000 · Rs. 250000 · 500 rupees · 10L · 1 crore · 50k · ५ लाख."""

import re

_NUM = r"(\d[\d,]*(?:\.\d+)?)"
_PATTERNS = [
    (_NUM + r"\s*(?:(?:crores?|cr)\b(?!-)|करोड़|करोड)", 10_000_000),
    (_NUM + r"\s*(?:(?:lakhs?|lacs?|l)\b|लाख)", 100_000),
    (_NUM + r"\s*(?:(?:k|thousand|hazaa?r)\b|हज़ार|हजार)", 1_000),
    (r"(?:₹|\brs\.?|\binr)\s*" + _NUM, 1),
    (_NUM + r"\s*(?:rupees?|rs\b|रुपये|रुपए)", 1),
    (r"(?:budget|cut|spend|बजट)[^\d]{0,16}" + _NUM, 1),
]


def parse_inr(text: str) -> int | None:
    """First amount found, including zero (the caller must say it cannot plan, not invent a budget)."""
    for rx, scale in _PATTERNS:
        m = re.search(rx, text, re.IGNORECASE)
        if m:
            value = round(float(m.group(1).replace(",", "")) * scale)
            if value <= 500_000_000:
                return value
    return None
