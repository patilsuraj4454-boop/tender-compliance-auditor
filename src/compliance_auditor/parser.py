"""Parse tender / invoice / lab-report text (e.g. PDF-extracted text).

Input is plain text. Page markers such as ``[Page 3]`` (also ``--- Page 3 ---``
or ``Page 3 of 12`` on its own line) set the current page for following lines,
so every extracted item can cite an exact page. Text without markers is p.1.
"""
from __future__ import annotations

import re
from datetime import date

from .models import Evidence, Requirement

_PAGE_RE = re.compile(
    r"^\s*(?:\[\s*page\s+(\d+)\s*\]|[-=]{2,}\s*page\s+(\d+)\b.*|page\s+(\d+)\s+of\s+\d+\s*)$",
    re.IGNORECASE,
)

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july",
     "august", "september", "october", "november", "december"])}
_MONTHS.update({m[:3]: v for m, v in list(_MONTHS.items())})
_MONTHS["sept"] = 9

_DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"),                                  # 2027-01-15
    re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b"),                            # 15/01/2027 (DMY)
    re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s-]+([A-Za-z]+)\.?[\s-]+(\d{4})\b"),   # 15 January 2027 / 15-Jan-2027
    re.compile(r"\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b"),       # January 15, 2027
]


def parse_date(text: str) -> str:
    """Return first date in *text* as ISO ``YYYY-MM-DD``, or ''."""
    for i, pat in enumerate(_DATE_PATTERNS):
        m = pat.search(text)
        if not m:
            continue
        try:
            if i == 0:
                y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif i == 1:
                d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif i == 2:
                d, mo, y = int(m.group(1)), _MONTHS[m.group(2).lower()], int(m.group(3))
            else:
                mo, d, y = _MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3))
            return date(y, mo, d).isoformat()
        except (KeyError, ValueError):
            continue
    return ""


def paged_lines(text: str) -> list[tuple[int, str]]:
    """Split text into (page, line) pairs honouring page markers."""
    page, out = 1, []
    for line in text.splitlines():
        m = _PAGE_RE.match(line)
        if m:
            page = int(next(g for g in m.groups() if g))
            continue
        if line.strip():
            out.append((page, line.strip()))
    return out


# --- specification catalogue -------------------------------------------------
# (key, label, regex with one numeric group, default comparator, unit)
_NUMERIC_SPECS = [
    ("compressive_strength", "Compressive strength",
     r"compressive strength[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*(?:mpa|n/mm2|n/mm²)", ">=", "MPa"),
    ("concrete_grade", "Concrete grade",
     r"\bM\s?(\d{2,3})\b(?=[^.\n]{0,30}\b(?:concrete|grade|mix)\b)|\b(?:concrete|grade|mix)\b[^.\n]{0,30}?\bM\s?(\d{2,3})\b", ">=", "M-grade"),
    ("steel_grade", "Steel grade",
     r"\bFe\s?-?\s?(\d{3})\b", ">=", "Fe-grade"),
    ("cement_grade", "Cement grade",
     r"cement[^0-9]{0,30}?(\d{2})\s*(?:grade|mpa)?\b|(\d{2})\s*grade\s+(?:opc\s+)?cement", ">=", "grade"),
    ("thickness", "Thickness",
     r"thickness[^0-9]{0,30}?(\d+(?:\.\d+)?)\s*mm", ">=", "mm"),
    ("slump", "Slump",
     r"slump[^0-9]{0,30}?(\d+(?:\.\d+)?)\s*mm", "<=", "mm"),
    ("water_cement_ratio", "Water-cement ratio",
     r"water[\s-]?cement ratio[^0-9]{0,30}?(0?\.\d+)", "<=", "ratio"),
    ("curing_period", "Curing period",
     r"curing[^0-9]{0,30}?(\d+(?:\.\d+)?)\s*days?", ">=", "days"),
    ("defect_liability", "Defect liability period",
     r"defect liability[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*(months?|years?)", ">=", "months"),
    ("warranty", "Warranty period",
     r"warranty[^0-9]{0,40}?(\d+(?:\.\d+)?)\s*(months?|years?)", ">=", "months"),
    ("quantity", "Quantity",
     r"quantity[^0-9]{0,20}?(\d+(?:\.\d+)?)\s*(cum|m3|m³|sqm|tonnes?|mt|bags?|nos?\.?)\b", ">=", ""),
]

# (key, label, regex, canonical extra extractor group or None)
_CERT_SPECS = [
    ("iso_9001", "ISO 9001 certificate", r"ISO\s*9001(?::\d{4})?", None),
    ("iso_14001", "ISO 14001 certificate", r"ISO\s*14001(?::\d{4})?", None),
    ("bis_isi", "BIS / ISI certification", r"\b(?:BIS|ISI)\b[^.\n]{0,20}?(?:certif\w*|mark|licen[cs]e)?", None),
    ("gst", "GST registration", r"\bGST(?:IN)?\b", None),
    ("pan", "PAN card", r"\bPAN\b", None),
    ("emd", "Earnest Money Deposit (EMD)", r"\bEMD\b|earnest money deposit", None),
    ("performance_guarantee", "Performance guarantee / bank guarantee",
     r"performance (?:guarantee|security)|bank guarantee", None),
    ("insurance", "Insurance cover", r"\binsurance\b", None),
    ("lab_accreditation", "NABL lab accreditation", r"\bNABL\b", None),
    ("test_certificate", "Material test certificate",
     r"(?:material\s+)?test certificate|mill test certificate|\bMTC\b", None),
]

_DEADLINE_WORDS = ("deadline", "submission", "submit", "completion", "complete by",
                   "delivery", "deliver by", "last date", "due date", "handover")
_EVIDENCE_DATE_WORDS = ("delivery", "delivered", "submission", "submitted",
                        "invoice date", "dispatch", "completion", "completed",
                        "test date", "report date", "date:")
_MANDATORY = re.compile(r"\b(must|shall|mandatory|required|compulsory|obligatory)\b", re.I)
_NEGATED = re.compile(r"\b(expired|invalid|not enclosed|not submitted|missing|"
                      r"rejected|failed|non-?compliant)\b", re.I)


def _comparator(line: str, default: str) -> str:
    low = line.lower()
    if re.search(r"(not (?:more|exceed)|maximum|max\.?|up to|≤|<=|less than|below)", low):
        return "<="
    if re.search(r"(not less|minimum|min\.?|at least|≥|>=|more than|above)", low):
        return ">="
    return default


def _num_from_match(m: re.Match) -> tuple[float | None, str]:
    """First numeric group + trailing unit-ish group (months/years conversion)."""
    groups = [g for g in m.groups() if g]
    for g in groups:
        try:
            value = float(g)
        except ValueError:
            continue
        unit = ""
        for other in groups:
            if other.lower().startswith("year"):
                value, unit = value * 12, "months"
            elif other.lower().startswith("month"):
                unit = "months"
        return value, unit
    return None, ""


def _extract(text: str, source: str, is_tender: bool):
    items, seen = [], set()
    for page, line in paged_lines(text):
        low = line.lower()

        # deadlines (tender) / dated events (evidence), split by type so a
        # delivery date cannot satisfy a bid-submission deadline.
        iso = parse_date(line)
        if iso:
            if re.search(r"submission|submit|last date|bid", low):
                key, label = "deadline_submission", "Bid submission deadline"
            elif re.search(r"completion|complete|delivery|deliver|handover|dispatch", low):
                key, label = "deadline_completion", "Completion / delivery deadline"
            else:
                key = label = ""
            if key and (is_tender or True):
                # Evidence lines only count with an explicit event word.
                if is_tender or re.search(
                        r"submitted|submission|delivered|delivery|completed|completion|dispatch", low):
                    if (key, iso, page) not in seen:
                        seen.add((key, iso, page))
                        items.append(("deadline", key, label, line, page, None, "", iso, ""))

        # numeric specs / grades
        for key, label, pattern, default_cmp, unit in _NUMERIC_SPECS:
            m = re.search(pattern, line, re.I)
            if not m:
                continue
            value, conv_unit = _num_from_match(m)
            if value is None:
                continue
            sig = (key, value, page)
            if sig in seen:
                continue
            seen.add(sig)
            cmp_ = _comparator(line, default_cmp) if is_tender else ""
            items.append(("numeric", key, label, line, page, value,
                          conv_unit or unit, "", cmp_))

        # certificates / mandatory clauses
        for key, label, pattern, _ in _CERT_SPECS:
            if not re.search(pattern, line, re.I):
                continue
            # In a tender, only treat as a requirement when phrased as
            # mandatory or as a submission item; in evidence, presence counts.
            if is_tender and not (_MANDATORY.search(line) or
                                  re.search(r"submit|enclose|attach|furnish|provide|copy of", low)):
                continue
            sig = (key, page)
            if sig in seen:
                continue
            seen.add(sig)
            items.append(("certificate", key, label, line, page, None, "", "", "present"))
    return items


def extract_requirements(text: str, source: str = "tender") -> list[Requirement]:
    """Extract deadlines, numeric specs/grades and mandatory certificates."""
    out = []
    for kind, key, label, raw, page, value, unit, iso, cmp_ in _extract(text, source, True):
        out.append(Requirement(key=key, label=label, kind=kind, raw=raw, page=page,
                               source=source, value=value, unit=unit,
                               comparator=cmp_ or ">=", date=iso))
    return out


def extract_evidence(text: str, source: str = "evidence") -> list[Evidence]:
    """Extract measured values, dates and certificates from invoice/lab text."""
    out = []
    for kind, key, label, raw, page, value, unit, iso, _ in _extract(text, source, False):
        out.append(Evidence(key=key, label=label, kind=kind, raw=raw, page=page,
                            source=source, value=value, unit=unit, date=iso,
                            negated=bool(_NEGATED.search(raw))))
    return out
