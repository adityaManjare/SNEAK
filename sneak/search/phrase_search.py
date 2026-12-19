from sneak.indexing.postings_reader import read_postings
from sneak.indexing.tokenizer import tokenize


def merge_positions(pos1: list[int], pos2: list[int]) -> list[int]:
    """Return positions in pos2 that immediately follow a position in pos1."""
    matched: list[int] = []
    i = j = 0
    while i < len(pos1) and j < len(pos2):
        if pos2[j] == pos1[i] + 1:
            matched.append(pos2[j])
            i += 1
            j += 1
        elif pos1[i] + 1 < pos2[j]:
            i += 1
        else:
            j += 1
    return matched


def phrase_search(query: str, index: dict[str, int]) -> list[int]:
    """Return document IDs where the tokenized query terms appear adjacently."""
    words = tokenize(query)
    if not words:
        return []

    postings = [read_postings(word, index) for word in words]
    current = {p.doc_id: p.positions for p in postings[0]}
    if not current:
        return []

    for next_postings in postings[1:]:
        nxt = {p.doc_id: p.positions for p in next_postings}
        updated: dict[int, list[int]] = {}
        for doc_id, positions in current.items():
            if doc_id not in nxt:
                continue
            matched = merge_positions(positions, nxt[doc_id])
            if matched:
                updated[doc_id] = matched
        current = updated
        if not current:
            return []

    return list(current)
