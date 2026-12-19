import json

from sqlalchemy.orm import Session

from sneak.config import (
    AUTOCOMPLETE_TOP_K,
    CACHE_CAPACITY,
    INDEX_PATH,
    METADATA_PATH,
    PAGERANK_WEIGHT,
    QUERY_HISTORY_PATH,
    SPELLCHECK_MAX_DISTANCE,
    TFIDF_WEIGHT,
)
from sneak.indexing.tokenizer import extract_words
from sneak.models import WebPage
from sneak.search.boolean_search import BOOLEAN_OPERATORS, boolean_search
from sneak.search.phrase_search import phrase_search
from sneak.search.tfidf import rank_tfidf
from sneak.suggestions.autocomplete import Autocomplete
from sneak.suggestions.bk_tree import BKTree
from sneak.suggestions.cache import LRUCache


def is_boolean_query(query: str) -> bool:
    return any(token.upper() in BOOLEAN_OPERATORS for token in query.split())


def is_phrase_query(query: str) -> bool:
    return '"' in query


def _strip_boolean_operators(query: str) -> str:
    return " ".join(
        token for token in query.split() if token.upper() not in BOOLEAN_OPERATORS
    )


def _read_json(path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


class SearchEngine:
    """Coordinates query dispatch, hybrid ranking, caching, and suggestions."""

    def __init__(self) -> None:
        self.cache = LRUCache(CACHE_CAPACITY)
        self.autocomplete = Autocomplete(AUTOCOMPLETE_TOP_K)
        self.bk_tree = BKTree()
        self.index: dict[str, int] = {}
        self.doc_lengths: dict[int, int] = {}
        self.page_ranks: dict[int, float] = {}
        self.all_doc_ids: list[int] = []
        self.query_history: dict[str, int] = {}
        self._loaded = False

    def reload(self, db: Session | None = None) -> None:
        """Load persisted index, metadata, query history, and spellcheck vocab."""
        self.index = _read_json(INDEX_PATH)
        metadata = _read_json(METADATA_PATH)
        self.doc_lengths = {int(k): v["length"] for k, v in metadata.items()}
        self.page_ranks = {int(k): v["pagerank"] for k, v in metadata.items()}
        self.all_doc_ids = sorted(self.doc_lengths)

        self.query_history = _read_json(QUERY_HISTORY_PATH)
        self.autocomplete.load_from_history(self.query_history)
        if db is not None:
            vocab = self._extract_vocabulary(db)
            self.bk_tree.load_terms(vocab or self.index.keys())
        else:
            self.bk_tree.load_terms(self.index.keys())
        self.cache.reset()
        self._loaded = True

    @staticmethod
    def _extract_vocabulary(db: Session) -> set[str]:
        vocab: set[str] = set()
        for doc in db.query(WebPage.title, WebPage.body).all():
            vocab.update(extract_words(f"{doc.title or ''} {doc.body or ''}"))
        return vocab

    def _record_query(self, query: str) -> None:
        self.query_history[query] = self.query_history.get(query, 0) + 1
        self.autocomplete.insert(query, self.query_history)
        QUERY_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        with QUERY_HISTORY_PATH.open("w", encoding="utf-8") as file:
            json.dump(self.query_history, file, indent=2)

    def search(self, query: str, db: Session, record_history: bool = True) -> list[dict]:
        """Run a ranked search query and return hydrated document dictionaries."""
        if not self._loaded:
            self.reload(db)

        query = query.strip()
        if not query:
            return []

        if record_history:
            self._record_query(query)

        cached = self.cache.get(query)
        if cached is not None:
            return cached

        total_docs = len(self.doc_lengths)
        if not self.index or total_docs == 0:
            return []

        if is_phrase_query(query):
            phrase = query.replace('"', "")
            candidates = phrase_search(phrase, self.index)
            scores = rank_tfidf(phrase, candidates, self.index, self.doc_lengths, total_docs)
        elif is_boolean_query(query):
            candidates = boolean_search(query, self.index, self.all_doc_ids)
            clean_query = _strip_boolean_operators(query)
            scores = rank_tfidf(clean_query, candidates, self.index, self.doc_lengths, total_docs)
        else:
            scores = rank_tfidf(query, None, self.index, self.doc_lengths, total_docs)

        if not scores:
            self.cache.put(query, [])
            return []

        max_score = max(scores.values()) or 1.0
        max_pr = max(self.page_ranks.values(), default=0.0) or 1.0

        combined = {
            doc_id: (
                TFIDF_WEIGHT * (score / max_score)
                + PAGERANK_WEIGHT * (self.page_ranks.get(doc_id, 0.0) / max_pr)
            )
            for doc_id, score in scores.items()
        }
        ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)

        results: list[dict] = []
        for doc_id, score in ranked:
            doc = db.get(WebPage, doc_id)
            if doc is None:
                continue
            results.append({
                "doc_id": doc_id,
                "title": doc.title,
                "url": doc.url,
                "score": score,
                "body": doc.body,
            })

        self.cache.put(query, results)
        return results

    def suggest(self, prefix: str) -> list[str]:
        if not self._loaded:
            self.reload()
        return self.autocomplete.search(prefix)

    def spell_correct(self, query: str, threshold: int = SPELLCHECK_MAX_DISTANCE) -> list[str]:
        if not self._loaded:
            self.reload()
        return self.bk_tree.search(query, threshold)


search_engine = SearchEngine()
