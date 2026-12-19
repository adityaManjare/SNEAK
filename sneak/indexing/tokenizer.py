import re

from nltk.stem import PorterStemmer

STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were",
    "of", "to", "in", "on", "at", "for", "by",
    "and", "or", "but", "if", "then", "this", "that",
})

_WORD_PATTERN = re.compile(r"\b[a-zA-Z]+\b")
_STEMMER = PorterStemmer()


def extract_words(text: str) -> list[str]:
    """Extract lowercase alphabetic tokens with stop words removed (unstemmed)."""
    if not text:
        return []
    return [
        lower
        for word in _WORD_PATTERN.findall(text)
        if (lower := word.lower()) not in STOP_WORDS
    ]


def tokenize(text: str) -> list[str]:
    """Extract lowercase alphabetic tokens, drop stop words, and Porter-stem."""
    return [_STEMMER.stem(word) for word in extract_words(text)]
