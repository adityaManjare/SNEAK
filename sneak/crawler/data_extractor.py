from dataclasses import dataclass

from bs4 import BeautifulSoup


@dataclass
class ProcessedDocument:
    url: str
    title: str
    body_text: str


def extract_data(current_url: str, page: BeautifulSoup) -> ProcessedDocument:
    """Strip scripts/styles and extract clean title and body text from HTML."""
    for tag in page.find_all(["script", "style"]):
        tag.decompose()

    title = page.title.get_text(separator=" ", strip=True) if page.title else ""
    body_text = page.body.get_text(separator=" ", strip=True) if page.body else ""
    return ProcessedDocument(url=current_url, title=title, body_text=body_text)
