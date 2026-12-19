from collections.abc import Iterable

from sneak.config import SPELLCHECK_TOP_K


def edit_distance(word1: str, word2: str) -> int:
    """Compute Levenshtein edit distance between two strings."""
    rows = len(word1) + 1
    cols = len(word2) + 1
    dp = [[0] * cols for _ in range(rows)]

    for i in range(rows):
        dp[i][0] = i
    for j in range(cols):
        dp[0][j] = j

    for i in range(1, rows):
        for j in range(1, cols):
            if word1[i - 1] == word2[j - 1]:
                dp[i][j] = dp[i - 1][j - 1]
            else:
                dp[i][j] = min(dp[i - 1][j], dp[i][j - 1], dp[i - 1][j - 1]) + 1

    return dp[rows - 1][cols - 1]


class BKNode:
    def __init__(self, value: str) -> None:
        self.value = value
        self.children: dict[int, BKNode] = {}


class BKTree:
    """Metric tree for approximate string matching via Levenshtein distance."""

    def __init__(self) -> None:
        self.root: BKNode | None = None

    def insert(self, word: str) -> None:
        if not word:
            return
        if self.root is None:
            self.root = BKNode(word)
            return

        node = self.root
        distance = edit_distance(node.value, word)
        while distance in node.children:
            if distance == 0:
                return
            node = node.children[distance]
            distance = edit_distance(node.value, word)
        if distance != 0:
            node.children[distance] = BKNode(word)

    def load_terms(self, terms: Iterable[str]) -> None:
        self.root = None
        for term in terms:
            self.insert(term)

    def _collect(
        self,
        query: str,
        node: BKNode | None,
        threshold: int,
        matches: list[tuple[int, str]],
    ) -> None:
        if node is None:
            return
        distance = edit_distance(query, node.value)
        if distance <= threshold:
            matches.append((distance, node.value))
        for edge, child in node.children.items():
            if distance - threshold <= edge <= distance + threshold:
                self._collect(query, child, threshold, matches)

    def search(self, query: str, threshold: int, limit: int = SPELLCHECK_TOP_K) -> list[str]:
        if self.root is None or not query:
            return []
        matches: list[tuple[int, str]] = []
        self._collect(query.strip().lower(), self.root, threshold, matches)
        matches.sort(key=lambda item: (item[0], item[1]))
        return [word for _, word in matches[:limit]]
