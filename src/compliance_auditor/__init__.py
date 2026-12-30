"""Construction Contract & Tender Compliance Auditor."""
from .cli import audit
from .matcher import match
from .models import AuditResult, Evidence, Finding, Requirement, Status
from .parser import extract_evidence, extract_requirements, parse_date
from .report import render_html, render_markdown, render_text
from .semantic import (EvidenceChunk, SemanticMatch, TfidfVectorizer,
                       best_semantic_match, chunk_evidence, cosine_similarity,
                       rank_chunks, similarity, tokenize)

__all__ = [
    "audit", "match", "extract_requirements", "extract_evidence", "parse_date",
    "render_text", "render_markdown", "render_html",
    "AuditResult", "Evidence", "Finding", "Requirement", "Status",
    "TfidfVectorizer", "cosine_similarity", "similarity", "tokenize",
    "chunk_evidence", "rank_chunks", "best_semantic_match",
    "EvidenceChunk", "SemanticMatch",
]
__version__ = "0.1.0"
