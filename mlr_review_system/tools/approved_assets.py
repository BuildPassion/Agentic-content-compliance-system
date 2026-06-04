"""Check content blocks against previously approved assets."""

import os
from tools.reference_search import ensure_index_exists, search_reference_impl
from config import APPROVED_DIR


def check_approved_impl(content_text: str, max_results: int = 5) -> dict:
    """Search all approved assets for content similar to the given text."""
    approved_files = [f for f in os.listdir(APPROVED_DIR)
                      if f.endswith('.pdf')] if os.path.exists(APPROVED_DIR) else []

    if not approved_files:
        return {"found": False, "reason": "No approved assets available"}

    words = content_text.split()
    stop_words = {'the', 'a', 'an', 'is', 'was', 'were', 'are', 'been', 'be',
                  'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would',
                  'could', 'should', 'may', 'might', 'shall', 'can', 'to',
                  'of', 'in', 'for', 'on', 'with', 'at', 'by', 'from', 'and',
                  'or', 'not', 'that', 'this', 'it', 'as'}

    significant_words = [w for w in words if w.lower() not in stop_words and len(w) > 2]

    search_terms = []
    if len(significant_words) >= 3:
        for i in range(0, min(len(significant_words) - 2, 5)):
            search_terms.append(" ".join(significant_words[i:i+3]))
    else:
        search_terms = significant_words[:5]

    if not search_terms:
        return {"found": False, "reason": "Could not generate search terms"}

    all_matches = []
    for approved_file in approved_files:
        try:
            results = search_reference_impl(
                approved_file, search_terms, max_results=3,
                references_dir=APPROVED_DIR
            )
            if results.total_matches > 0:
                for match in results.results:
                    all_matches.append({
                        "approved_file": approved_file,
                        "page": match.page_number,
                        "matched_text": match.matched_text[:300],
                        "relevance": match.relevance_score,
                    })
        except Exception:
            pass

    if all_matches:
        all_matches.sort(key=lambda x: x["relevance"], reverse=True)
        return {
            "found": True,
            "matches": all_matches[:5],
            "best_match_file": all_matches[0]["approved_file"],
        }

    return {"found": False, "reason": "No matching content found in approved assets"}
