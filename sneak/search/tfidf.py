import math
from collections import defaultdict

from sneak.indexing.postings_reader import doc_freq, read_postings
from sneak.indexing.tokenizer import tokenize


def rank_tfidf(
    query: str,
    candidate_docs: list[int] | None,
    index: dict[str, int],
    doc_lengths: dict[int, int],
    total_docs: int,
) -> dict[int, float]:
    """Compute length-normalized TF-IDF scores for matching documents."""
    allowed = set(candidate_docs) if candidate_docs is not None else None
    terms = set(tokenize(query))
    scores: dict[int, float] = defaultdict(float)

    for term in terms:
        if term not in index:
            continue
        df = doc_freq(term, index)
        idf = math.log((total_docs + 1) / (df + 1)) + 1
        for posting in read_postings(term, index):
            if allowed is not None and posting.doc_id not in allowed:
                continue
            length = doc_lengths.get(posting.doc_id, 0)
            if length == 0:
                continue
            tf = posting.term_freq / length
            scores[posting.doc_id] += tf * idf

    return dict(scores)
