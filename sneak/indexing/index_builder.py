import json
import struct
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from sneak.config import INDEX_PATH, POSTINGS_PATH
from sneak.indexing.tokenizer import tokenize
from sneak.models import WebPage


@dataclass
class Posting:
    doc_id: int
    positions: list[int] = field(default_factory=list)
    term_freq: int = 0

    def to_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "tf": self.term_freq,
            "positions": self.positions,
        }


def build_index(db: Session) -> dict[str, list[Posting]]:
    """Build an in-memory positional inverted index from all WebPages rows."""
    dictionary: dict[str, list[Posting]] = {}
    docs = db.query(WebPage).order_by(WebPage.id).all()

    for doc in docs:
        text = f"{doc.title or ''} {doc.body or ''}"
        for pos, term in enumerate(tokenize(text)):
            postings = dictionary.setdefault(term, [])
            if not postings or postings[-1].doc_id != doc.id:
                postings.append(Posting(doc_id=doc.id))
            post = postings[-1]
            post.term_freq += 1
            post.positions.append(pos)

    return dictionary


def save_index(dictionary: dict[str, list[Posting]]) -> dict[str, int]:
    """Serialize posting lists to postings.bin and term offsets to index.json."""
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    term_offsets: dict[str, int] = {}

    with POSTINGS_PATH.open("wb") as post_file:
        for term in sorted(dictionary):
            term_offsets[term] = post_file.tell()
            postings = dictionary[term]
            post_file.write(struct.pack("I", len(postings)))
            for post in postings:
                post_file.write(struct.pack("I", post.doc_id))
                post_file.write(struct.pack("I", post.term_freq))
                for pos in post.positions:
                    post_file.write(struct.pack("I", pos))

    with INDEX_PATH.open("w", encoding="utf-8") as index_file:
        json.dump(term_offsets, index_file)

    return term_offsets
