"""Full-text keyword search across reference documents using Whoosh."""

import os
import logging
from pathlib import Path
from threading import Lock

import pdfplumber
from whoosh import index
from whoosh.fields import Schema, TEXT, ID, NUMERIC
from whoosh.qparser import MultifieldParser, OrGroup
from whoosh.analysis import StemmingAnalyzer

from models.reference import ReferenceSearchResults, SearchResult
from config import INDEXES_DIR, REFERENCES_DIR, SEARCH_MAX_RESULTS

logger = logging.getLogger("mlr_review")

_index_locks: dict[str, Lock] = {}
_global_lock = Lock()

SCHEMA = Schema(
    file_name=ID(stored=True),
    page_number=NUMERIC(stored=True),
    content=TEXT(analyzer=StemmingAnalyzer(), stored=True),
)


def ensure_index_exists(reference_file: str, references_dir: str = None) -> str:
    """Build a Whoosh index for a reference file if it doesn't exist. Returns index path.
    Thread-safe: uses per-file locks to prevent concurrent index creation.
    """
    references_dir = references_dir or REFERENCES_DIR
    safe_name = Path(reference_file).stem.replace(" ", "_")
    idx_path = os.path.join(INDEXES_DIR, safe_name)

    if os.path.exists(idx_path) and index.exists_in(idx_path):
        logger.debug(f"Reusing existing index for {reference_file}")
        return idx_path

    with _global_lock:
        if safe_name not in _index_locks:
            _index_locks[safe_name] = Lock()
        file_lock = _index_locks[safe_name]

    with file_lock:
        if os.path.exists(idx_path) and index.exists_in(idx_path):
            return idx_path

        logger.info(f"Building search index for {reference_file}...")
        os.makedirs(idx_path, exist_ok=True)
        ix = index.create_in(idx_path, SCHEMA)
        writer = ix.writer()

        ref_path = os.path.join(references_dir, reference_file)
        if not os.path.exists(ref_path):
            raise FileNotFoundError(f"Reference file not found: {ref_path}")

        with pdfplumber.open(ref_path) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                if text.strip():
                    writer.add_document(
                        file_name=reference_file,
                        page_number=i + 1,
                        content=text,
                    )

        writer.commit()
        logger.info(f"Index built for {reference_file}")
        return idx_path


def search_reference_impl(reference_file: str, search_terms: list[str],
                          max_results: int = None, references_dir: str = None) -> ReferenceSearchResults:
    """Search a reference document for the given terms. Uses OR semantics to cast a wide net."""
    max_results = max_results or SEARCH_MAX_RESULTS
    idx_path = ensure_index_exists(reference_file, references_dir)
    ix = index.open_dir(idx_path)

    results_list = []
    pages_with_matches = set()

    with ix.searcher() as searcher:
        parser = MultifieldParser(["content"], schema=ix.schema, group=OrGroup)

        for term in search_terms:
            query = parser.parse(term)
            hits = searcher.search(query, limit=max_results)

            for hit in hits:
                page_num = hit['page_number']
                pages_with_matches.add(page_num)

                content = hit['content']
                term_lower = term.lower()
                content_lower = content.lower()
                idx = content_lower.find(term_lower)
                if idx >= 0:
                    start = max(0, idx - 200)
                    end = min(len(content), idx + len(term) + 200)
                    context = content[start:end]
                else:
                    context = content[:400]

                results_list.append(SearchResult(
                    page_number=page_num,
                    matched_text=content[:500],
                    matched_term=term,
                    context=context,
                    relevance_score=hit.score,
                ))

    seen_pages = {}
    deduped = []
    for r in results_list:
        key = (r.page_number, r.matched_term)
        if key not in seen_pages:
            seen_pages[key] = True
            deduped.append(r)

    return ReferenceSearchResults(
        reference_file=reference_file,
        search_terms_used=search_terms,
        results=deduped,
        total_matches=len(deduped),
        pages_with_matches=sorted(pages_with_matches),
    )
