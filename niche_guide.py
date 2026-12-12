"""Parser for the bundled 90-niche guide. Pure Python, no database dependency."""
from __future__ import annotations

from pathlib import Path

PDF_NICHES_FILE = Path(__file__).resolve().parent.parent / "data" / "niches_pdf.txt"


def load_pdf_niches(path: Path = PDF_NICHES_FILE) -> list[tuple[str, str, list[str]]]:
    """Parse 'Category|Niche|subtopic, subtopic' lines into (category, name, keywords)."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        category, name, subs = [p.strip() for p in line.split("|", 2)]
        keywords = [name] + [s.strip() for s in subs.split(",") if s.strip()]
        out.append((category, name, keywords[:12]))
    return out
