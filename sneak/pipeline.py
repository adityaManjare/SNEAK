from sqlalchemy.orm import Session

from sneak.config import (
    INDEX_PATH,
    METADATA_PATH,
    POSTINGS_PATH,
    QUERY_HISTORY_PATH,
    URL_TO_DOCID_PATH,
)
from sneak.crawler.spider import crawl
from sneak.indexing.index_builder import build_index, save_index
from sneak.models import WebPage
from sneak.search.engine import search_engine
from sneak.search.pagerank import rank_pages

_PERSISTED_FILES = (
    INDEX_PATH,
    POSTINGS_PATH,
    METADATA_PATH,
    URL_TO_DOCID_PATH,
    QUERY_HISTORY_PATH,
)


def run_pipeline(url: str, depth: int, db: Session) -> dict[str, int]:
    """Crawl, build binary inverted index, compute PageRank, and reload engine."""
    metadata = crawl(url, depth, db)
    dictionary = build_index(db)
    term_offsets = save_index(dictionary)
    rank_pages()
    search_engine.reload(db)
    return {
        "documents": len(metadata),
        "terms": len(term_offsets),
    }


def reset_all(db: Session) -> dict[str, int]:
    """Delete all crawled pages, persisted index/history files, and in-memory state."""
    deleted_docs = db.query(WebPage).delete()
    db.commit()

    for path in _PERSISTED_FILES:
        path.unlink(missing_ok=True)

    search_engine.reload(db)
    return {"deleted_documents": deleted_docs}
