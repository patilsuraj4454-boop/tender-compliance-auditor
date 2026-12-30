"""Local TF-IDF semantic matching between requirements and evidence.

This is a small, deterministic machine-learning / information-retrieval
component implemented with the Python standard library only: no network,
no API key and no third-party packages.

How it works
------------
1. Evidence documents are split into chunks, one non-empty line per chunk,
   keeping the source name and page of every chunk for citations.
2. Requirement lines and evidence chunks are tokenised together, so the
   inverse-document-frequency (IDF) weights are learned from this audit's
   own corpus: terms that appear in many chunks (``certificate``,
   ``shall``-style boilerplate that survives stopword removal) count for
   less than rare, discriminating terms (``compressive``, ``nabl``).
3. Each text becomes a sparse TF-IDF vector (a ``dict`` of term -> weight,
   sublinear term frequency, smoothed IDF, L2-normalised).
4. The cosine similarity between a requirement vector and every evidence
   chunk vector is the semantic score, in ``[0.0, 1.0]``.  The best chunk,
   its citation and the terms that contributed most to the score are
   attached to the finding.

The score measures *wording overlap*, not compliance: an expired
insurance certificate can score highly against an insurance requirement
while the rule-based matcher still (correctly) reports FAIL.  The verdict
always comes from :mod:`compliance_auditor.matcher`; this module only
retrieves and explains the closest evidence.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Iterable, Sequence

from .parser import paged_lines

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .models import Finding

# Common English function words plus tender boilerplate that carries no
# discriminating meaning for retrieval.  Domain words (must/shall are
# boilerplate, but e.g. "minimum"/"maximum" are kept: they do discriminate).
STOPWORDS = frozenset("""
a an and are as at be been before being below between by copy during each
enclosed enclose for from furnished furnish has have in into is it its must
of on or per provide provided shall should submit submitted than that the
their this to under upon was were will with within without
""".split())

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")

# Small domain normalisation map: spelling variants of the same concept
# that would otherwise never match lexically.
_SYNONYMS = {"gstin": "gst", "laboratory": "lab", "testing": "test"}


def _stem(token: str) -> str:
    """Very light plural normalisation: certificates -> certificate."""
    if token.isdigit() or len(token) <= 3:
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith(("sses", "xes", "zes", "ches", "shes")):
        return token[:-2]
    if token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase word/number tokens, stopwords removed, plurals folded.

    Numbers are kept (``25``, ``0.50``, ``9001``) because grades, strengths
    and certificate codes are strong matching signals in this domain.
    Single letters are dropped, except single digits.
    """
    tokens = []
    for raw in _TOKEN_RE.findall((text or "").lower()):
        if raw in STOPWORDS:
            continue
        if len(raw) == 1 and not raw.isdigit():
            continue
        tokens.append(_stem(_SYNONYMS.get(raw, raw)))
    return tokens


class TfidfVectorizer:
    """Sparse TF-IDF vectorizer over a small in-memory corpus.

    ``fit`` learns IDF weights; ``transform`` returns an L2-normalised
    sparse vector as ``dict[str, float]``.  Term frequency is sublinear
    (``1 + log(count)``) so repeating a word cannot dominate a chunk, and
    IDF is smoothed (``log((1 + N) / (1 + df)) + 1``) so weights stay
    positive even for terms present in every document.
    """

    def __init__(self) -> None:
        self.idf_: dict[str, float] = {}
        self.vocabulary_: set[str] = set()
        self.n_documents_: int = 0

    def fit(self, documents: Iterable[str]) -> "TfidfVectorizer":
        docs = [tokenize(doc) for doc in documents]
        self.n_documents_ = len(docs)
        doc_freq: Counter[str] = Counter()
        for tokens in docs:
            doc_freq.update(set(tokens))
        n = self.n_documents_
        self.idf_ = {
            term: math.log((1 + n) / (1 + df)) + 1.0
            for term, df in doc_freq.items()
        }
        self.vocabulary_ = set(self.idf_)
        return self

    def transform(self, text: str) -> dict[str, float]:
        """TF-IDF vector for *text*; unseen terms get the maximum IDF."""
        counts = Counter(tokenize(text))
        if not counts:
            return {}
        # A term never seen during fit is, by definition, rare: give it
        # the smoothed IDF of a term occurring in zero fitted documents.
        unseen_idf = math.log(1 + self.n_documents_) + 1.0
        vector = {
            term: (1.0 + math.log(count)) * self.idf_.get(term, unseen_idf)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        if norm == 0.0:
            return {}
        return {term: weight / norm for term, weight in vector.items()}

    def fit_transform(self, documents: Sequence[str]) -> list[dict[str, float]]:
        self.fit(documents)
        return [self.transform(doc) for doc in documents]


def cosine_similarity(a: dict[str, float], b: dict[str, float]) -> float:
    """Cosine similarity of two sparse vectors, clamped to ``[0, 1]``."""
    if not a or not b:
        return 0.0
    # Iterate over the smaller vector; missing terms contribute zero.
    if len(a) > len(b):
        a, b = b, a
    dot = sum(weight * b.get(term, 0.0) for term, weight in a.items())
    norm_a = math.sqrt(sum(w * w for w in a.values()))
    norm_b = math.sqrt(sum(w * w for w in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def similarity(text_a: str, text_b: str) -> float:
    """TF-IDF cosine similarity of two texts (IDF fitted on the pair)."""
    vectorizer = TfidfVectorizer().fit([text_a, text_b])
    return cosine_similarity(vectorizer.transform(text_a),
                             vectorizer.transform(text_b))


@dataclass
class EvidenceChunk:
    """One evidence line, with the citation needed to verify it."""
    source: str
    page: int
    text: str

    @property
    def citation(self) -> str:
        return f"{self.source} p.{self.page}"


@dataclass
class SemanticMatch:
    """Best-matching evidence chunk for one requirement."""
    score: float = 0.0
    source: str = ""
    page: int | None = None
    text: str = ""
    matched_terms: list[str] = field(default_factory=list)

    @property
    def citation(self) -> str:
        if not self.source or self.page is None:
            return "—"
        return f"{self.source} p.{self.page}"

    def to_dict(self) -> dict:
        return {
            "score": round(self.score, 4),
            "source": self.source,
            "page": self.page,
            "citation": self.citation,
            "text": self.text,
            "matched_terms": list(self.matched_terms),
        }


def chunk_evidence(evidence_texts: Sequence[tuple[str, str]]) -> list[EvidenceChunk]:
    """Split ``[(source_name, text), ...]`` into cited line chunks.

    Page markers in the text set each chunk's page (see
    :func:`compliance_auditor.parser.paged_lines`).  Exact duplicate lines
    from the same source/page are kept once.
    """
    chunks: list[EvidenceChunk] = []
    seen: set[tuple[str, int, str]] = set()
    for source, text in evidence_texts:
        for page, line in paged_lines(text or ""):
            key = (source, page, line)
            if key in seen:
                continue
            seen.add(key)
            chunks.append(EvidenceChunk(source=source, page=page, text=line))
    return chunks


def _matched_terms(query: dict[str, float], chunk: dict[str, float],
                   limit: int = 8) -> list[str]:
    """Shared terms ranked by their contribution to the cosine score."""
    shared = [(query[term] * chunk[term], term)
              for term in query.keys() & chunk.keys()]
    shared.sort(reverse=True)
    return [term for _, term in shared[:limit]]


def rank_chunks(requirement_text: str, chunks: Sequence[EvidenceChunk],
                vectorizer: TfidfVectorizer | None = None,
                chunk_vectors: Sequence[dict[str, float]] | None = None,
                ) -> list[SemanticMatch]:
    """All chunks ranked by TF-IDF cosine similarity to the requirement.

    When *vectorizer*/*chunk_vectors* are not supplied they are fitted on
    the requirement plus the chunks, so IDF reflects this corpus.
    """
    if vectorizer is None:
        vectorizer = TfidfVectorizer().fit(
            [requirement_text] + [chunk.text for chunk in chunks])
    if chunk_vectors is None:
        chunk_vectors = [vectorizer.transform(chunk.text) for chunk in chunks]
    query = vectorizer.transform(requirement_text)
    matches = []
    for chunk, vector in zip(chunks, chunk_vectors):
        score = cosine_similarity(query, vector)
        matches.append(SemanticMatch(
            score=round(score, 4),
            source=chunk.source if score > 0 else "",
            page=chunk.page if score > 0 else None,
            text=chunk.text if score > 0 else "",
            matched_terms=_matched_terms(query, vector) if score > 0 else [],
        ))
    matches.sort(key=lambda m: m.score, reverse=True)
    return matches


def best_semantic_match(requirement_text: str,
                        chunks: Sequence[EvidenceChunk]) -> SemanticMatch:
    """The single best-matching chunk, or an empty match scoring 0.0."""
    ranked = rank_chunks(requirement_text, chunks)
    return ranked[0] if ranked else SemanticMatch()


def annotate_findings(findings: Sequence["Finding"],
                      evidence_texts: Sequence[tuple[str, str]]) -> None:
    """Attach semantic score / best chunk / matched terms to each finding.

    IDF is fitted once over every requirement line plus every evidence
    chunk, then each requirement is compared with all chunks.  Findings
    whose best chunk shares no terms keep score 0.0 and no best-evidence
    reference, rather than pointing at an unrelated line.
    """
    chunks = chunk_evidence(evidence_texts)
    if not findings:
        return
    if not chunks:
        for finding in findings:
            finding.semantic_score = 0.0
            finding.semantic_evidence_source = ""
            finding.semantic_evidence_page = None
            finding.semantic_evidence_text = ""
            finding.semantic_matched_terms = []
        return
    vectorizer = TfidfVectorizer().fit(
        [f.requirement.raw for f in findings] + [c.text for c in chunks])
    chunk_vectors = [vectorizer.transform(c.text) for c in chunks]
    for finding in findings:
        ranked = rank_chunks(finding.requirement.raw, chunks,
                             vectorizer=vectorizer,
                             chunk_vectors=chunk_vectors)
        best = ranked[0] if ranked else SemanticMatch()
        finding.semantic_score = best.score
        finding.semantic_evidence_source = best.source
        finding.semantic_evidence_page = best.page
        finding.semantic_evidence_text = best.text
        finding.semantic_matched_terms = best.matched_terms
