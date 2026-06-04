"""Resolve reference citations to actual file names in the repository."""

import os
from difflib import SequenceMatcher
from models.reference import ResolvedReference
from config import REFERENCES_DIR, FUZZY_MATCH_THRESHOLD


def list_reference_files(references_dir: str = None) -> list[str]:
    """List all reference files in the repository."""
    references_dir = references_dir or REFERENCES_DIR
    if not os.path.exists(references_dir):
        return []
    return [f for f in os.listdir(references_dir)
            if os.path.isfile(os.path.join(references_dir, f))]


def normalize_name(name: str) -> str:
    """Normalize a file name for fuzzy matching."""
    return name.lower().replace(" ", "").replace("_", "").replace("-", "")


def resolve_reference_impl(citation_text: str,
                           available_files: list[str]) -> ResolvedReference:
    """Resolve a single citation to a file in the repository.
    
    Strategy:
    1. Exact match
    2. Exact match ignoring case/spaces/underscores
    3. Fuzzy match (>threshold similarity)
    4. If no match, return with confidence=0
    """
    if citation_text in available_files:
        return ResolvedReference(
            citation_marker="",
            asset_citation_text=citation_text,
            resolved_file_name=citation_text,
            resolution_method="exact_match",
            confidence=1.0,
        )

    norm_citation = normalize_name(citation_text)
    for f in available_files:
        if normalize_name(f) == norm_citation:
            return ResolvedReference(
                citation_marker="",
                asset_citation_text=citation_text,
                resolved_file_name=f,
                resolution_method="normalized_match",
                confidence=0.95,
            )

    # Substring/prefix match: if the normalized citation is contained
    # within a file name (or vice versa), it's likely a match
    for f in available_files:
        norm_f = normalize_name(f)
        if norm_citation and len(norm_citation) > 5:
            if norm_citation in norm_f or norm_f.startswith(norm_citation):
                return ResolvedReference(
                    citation_marker="",
                    asset_citation_text=citation_text,
                    resolved_file_name=f,
                    resolution_method="substring_match",
                    confidence=0.85,
                )

    best_match = None
    best_score = 0.0
    for f in available_files:
        norm_f = normalize_name(f)
        score = SequenceMatcher(None, norm_citation, norm_f).ratio()
        # Also check if all key tokens from the citation appear in the file name
        citation_tokens = [t for t in norm_citation.replace(".", "").split() if len(t) > 2] if " " in citation_text else []
        if citation_tokens and all(t.lower() in norm_f for t in citation_tokens):
            score = max(score, 0.85)
        if score > best_score:
            best_score = score
            best_match = f

    if best_match and best_score > FUZZY_MATCH_THRESHOLD:
        return ResolvedReference(
            citation_marker="",
            asset_citation_text=citation_text,
            resolved_file_name=best_match,
            resolution_method="fuzzy_match",
            confidence=best_score,
        )

    return ResolvedReference(
        citation_marker="",
        asset_citation_text=citation_text,
        resolved_file_name=citation_text,
        resolution_method="unresolved",
        confidence=0.0,
    )
