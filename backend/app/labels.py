import re


def strip_per_match_suffix(label: str) -> str:
    return re.sub(r"\s+(?:per match|par match)$", "", label, flags=re.IGNORECASE)
