import json
from collections import deque

import requests
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from sneak.config import METADATA_PATH, REQUEST_TIMEOUT, URL_TO_DOCID_PATH
from sneak.crawler.data_extractor import extract_data
from sneak.crawler.url_extractor import get_links
from sneak.indexing.tokenizer import tokenize
from sneak.models import WebPage


def _load_json(path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def crawl(seed_url: str, depth: int, db: Session) -> dict[str, dict]:
    """Perform BFS crawl from seed_url and persist pages and link metadata."""
    existing_metadata = _load_json(METADATA_PATH)
    url_to_doc_id = _load_json(URL_TO_DOCID_PATH)

    # Keep metadata aligned with existing WebPages rows during re-crawls.
    metadata: dict[str, dict] = dict(existing_metadata)
    crawled_links: dict[str, set[str]] = {}
    existing_by_url = {page.url: page for page in db.query(WebPage).all()}

    queue = deque([seed_url])
    visited = {seed_url}

    for _ in range(depth):
        for _ in range(len(queue)):
            current_url = queue.popleft()
            try:
                response = requests.get(current_url, timeout=REQUEST_TIMEOUT)
                response.raise_for_status()
            except requests.RequestException:
                continue

            page = BeautifulSoup(response.content, "lxml")
            links = get_links(current_url, page)
            doc = extract_data(current_url, page)

            record = existing_by_url.get(doc.url)
            if record is None:
                record = WebPage(url=doc.url, title=doc.title, body=doc.body_text)
                db.add(record)
                db.commit()
                db.refresh(record)
                existing_by_url[doc.url] = record
            else:
                record.title = doc.title
                record.body = doc.body_text
                db.commit()

            doc_id_str = str(record.id)
            url_to_doc_id[doc.url] = record.id
            crawled_links[doc_id_str] = links
            metadata[doc_id_str] = {
                "url": doc.url,
                "title": doc.title,
                "length": len(tokenize(f"{doc.title} {doc.body_text}")),
                "pagerank": 0.0,
                "outgoing_links": [],
            }

            for link in links:
                if link not in visited:
                    visited.add(link)
                    queue.append(link)

    total_docs = len(metadata)
    if total_docs == 0:
        return {}

    initial_rank = 1.0 / total_docs
    for doc_id_str, info in metadata.items():
        info["pagerank"] = initial_rank
        if doc_id_str in crawled_links:
            info["outgoing_links"] = [
                url_to_doc_id[url] for url in sorted(crawled_links[doc_id_str]) if url in url_to_doc_id
            ]

    METADATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    with METADATA_PATH.open("w", encoding="utf-8") as file:
        json.dump(metadata, file, indent=4)
    with URL_TO_DOCID_PATH.open("w", encoding="utf-8") as file:
        json.dump(url_to_doc_id, file, indent=4)

    return metadata
