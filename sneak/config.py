from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

DB_PATH = DATA_DIR / "app.db"
DATABASE_URL = f"sqlite:///{DB_PATH}"

INDEX_PATH = DATA_DIR / "index.json"
POSTINGS_PATH = DATA_DIR / "postings.bin"
METADATA_PATH = DATA_DIR / "metadata.json"
URL_TO_DOCID_PATH = DATA_DIR / "url_to_docid.json"
QUERY_HISTORY_PATH = DATA_DIR / "query_history.json"

# Crawler defaults
REQUEST_TIMEOUT = 4

# Ranking parameters
TFIDF_WEIGHT = 0.8
PAGERANK_WEIGHT = 0.2
PAGERANK_DAMPING = 0.85
PAGERANK_ITERATIONS = 30
PAGERANK_EPSILON = 1e-8

# Cache & suggestion parameters
CACHE_CAPACITY = 1000
AUTOCOMPLETE_TOP_K = 4
SPELLCHECK_MAX_DISTANCE = 4
SPELLCHECK_TOP_K = 5
