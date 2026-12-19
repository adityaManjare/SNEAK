from sqlalchemy.orm import Session

from sneak.crawler.spider import crawl
from sneak.indexing.index_builder import build_index, save_index
from sneak.search.engine import search_engine
from sneak.search.pagerank import rank_pages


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
