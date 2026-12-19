import json

from sneak.config import (
    METADATA_PATH,
    PAGERANK_DAMPING,
    PAGERANK_EPSILON,
    PAGERANK_ITERATIONS,
)


def rank_pages() -> dict[str, dict]:
    """Run iterative PageRank over metadata.json with dangling-node handling."""
    if not METADATA_PATH.exists():
        return {}

    with METADATA_PATH.open("r", encoding="utf-8") as file:
        metadata: dict[str, dict] = json.load(file)

    total_docs = len(metadata)
    if total_docs == 0:
        return metadata

    damping = PAGERANK_DAMPING
    base_score = (1.0 - damping) / total_docs

    for _ in range(PAGERANK_ITERATIONS):
        new_ranks = {doc_id: base_score for doc_id in metadata}
        dangling_share = 0.0

        for info in metadata.values():
            valid_links = [str(n) for n in info.get("outgoing_links", []) if str(n) in new_ranks]
            current_rank = info["pagerank"]
            if valid_links:
                share = current_rank / len(valid_links)
                for neighbor in valid_links:
                    new_ranks[neighbor] += damping * share
            else:
                dangling_share += current_rank / total_docs

        dangling_bonus = damping * dangling_share
        max_change = 0.0
        for doc_id in metadata:
            updated = new_ranks[doc_id] + dangling_bonus
            max_change = max(max_change, abs(metadata[doc_id]["pagerank"] - updated))
            metadata[doc_id]["pagerank"] = updated

        if max_change < PAGERANK_EPSILON:
            break

    with METADATA_PATH.open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=4)

    return metadata
