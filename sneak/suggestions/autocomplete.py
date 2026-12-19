class TrieNode:
    def __init__(self) -> None:
        self.children: dict[str, TrieNode] = {}
        self.top_k: list[str] = []


class Autocomplete:
    """Frequency-ranked prefix trie returning up to k query suggestions."""

    def __init__(self, k: int) -> None:
        self.root: TrieNode | None = None
        self.k = k

    def _update_top_k(self, node: TrieNode, query: str, query_history: dict[str, int]) -> None:
        if query not in node.top_k:
            node.top_k.append(query)
        node.top_k.sort(key=lambda item: -query_history.get(item, 0))
        del node.top_k[self.k:]

    def insert(self, query: str, query_history: dict[str, int]) -> None:
        query = query.strip()
        if not query:
            return
        if self.root is None:
            self.root = TrieNode()

        node = self.root
        for char in query:
            self._update_top_k(node, query, query_history)
            if char not in node.children:
                node.children[char] = TrieNode()
            node = node.children[char]
        self._update_top_k(node, query, query_history)

    def load_from_history(self, query_history: dict[str, int]) -> None:
        self.root = None
        for query in query_history:
            self.insert(query, query_history)

    def search(self, query: str) -> list[str]:
        if self.root is None:
            return []
        query = query.strip()
        node = self.root
        ancestor_candidates: list[str] = []
        seen: set[str] = set()
        stopped_early = False

        for char in query:
            if char not in node.children:
                stopped_early = True
                break
            for word in node.top_k:
                if word not in seen:
                    seen.add(word)
                    ancestor_candidates.append(word)
            node = node.children[char]

        if not stopped_early or len(node.top_k) >= self.k:
            return list(node.top_k)

        results = list(node.top_k)
        for word in reversed(ancestor_candidates):
            if len(results) == self.k:
                break
            if word not in results:
                results.append(word)
        return results
