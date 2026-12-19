from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup


def get_links(current_url: str, page: BeautifulSoup) -> set[str]:
    """Return normalized same-domain HTTP(S) links found on a page."""
    urls: set[str] = set()
    current_domain = urlparse(current_url).netloc

    for anchor in page.find_all("a"):
        href = anchor.get("href")
        if not href:
            continue

        resolved = urlparse(urljoin(current_url, href))
        if resolved.scheme not in {"http", "https"} or resolved.netloc != current_domain:
            continue

        clean_link = f"{resolved.scheme}://{resolved.netloc}{resolved.path}"
        urls.add(clean_link)

    return urls
