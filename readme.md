# 🔎 SNEAK — Lightweight Search Engine from Scratch

SNEAK is an end-to-end Information Retrieval engine built from scratch in Python for learning search engine internals—using **FastAPI**, **SQLAlchemy / SQLite**, **BeautifulSoup (`lxml`)**, and **NLTK (`PorterStemmer`)**. It implements every layer of a classical search engine—web crawling, HTML cleaning, tokenization & stemming, a binary positional inverted index, Boolean and exact-phrase retrieval, hybrid TF-IDF + PageRank ranking, an LRU query cache, a frequency-ranked autocomplete trie, a BK-tree spell corrector, a minimal single-file web UI, and a full reset flow—with minimal, readable code and zero search-framework dependencies.

This document is both the project overview and the **complete implementation manual**: every module, data structure, algorithm, wire format, API contract, invariant, and design trade-off is explained so you can navigate, debug, or extend any part of the codebase confidently.

---

## Table of Contents

1. [Features](#1-features)
2. [Architecture & Data Flow](#2-architecture--data-flow)
3. [Project Structure & Module Map](#3-project-structure--module-map)
4. [Configuration & Constants](#4-configuration--constants)
5. [Persistence & On-Disk Formats](#5-persistence--on-disk-formats)
6. [Deep Dive: How Every Component Works](#6-deep-dive-how-every-component-works)
   - [6.1 BFS Web Crawler & Link Extraction](#61-bfs-web-crawler--link-extraction)
   - [6.2 Text Preprocessing (`extract_words` & `tokenize`)](#62-text-preprocessing-extract_words--tokenize)
   - [6.3 Positional Inverted Index & Binary Serialization](#63-positional-inverted-index--binary-serialization)
   - [6.4 PageRank Link Authority](#64-pagerank-link-authority)
   - [6.5 Query Dispatch & `SearchEngine` Lifecycle](#65-query-dispatch--searchengine-lifecycle)
   - [6.6 Boolean Search (`AND` / `OR` / Binary & Unary `NOT`)](#66-boolean-search-and--or--binary--unary-not)
   - [6.7 Phrase Search (Positional Adjacency)](#67-phrase-search-positional-adjacency)
   - [6.8 Hybrid Ranking (TF-IDF + PageRank)](#68-hybrid-ranking-tf-idf--pagerank)
   - [6.9 LRU Query Cache](#69-lru-query-cache)
   - [6.10 Query Autocomplete (Prefix Trie)](#610-query-autocomplete-prefix-trie)
   - [6.11 Spell Correction (BK-Tree + Levenshtein Distance)](#611-spell-correction-bk-tree--levenshtein-distance)
7. [API Reference](#7-api-reference)
8. [Dataset & Benchmarks](#8-dataset--benchmarks)
9. [Running Locally](#9-running-locally)
10. [Design Trade-offs & Known Limitations](#10-design-trade-offs--known-limitations)
11. [Future Improvements](#11-future-improvements)

---

## 1. Features

- **BFS Web Crawler** with exact same-domain filtering, URL normalization, HTML script/style stripping, and URL-based upsert on re-crawls.
- **Text Preprocessing**: regex alphabetic tokenization, lowercasing, 21-word stop-word filtering, and Porter stemming (plus an unstemmed variant dedicated to spell correction).
- **Positional Inverted Index** storing `(doc_id, term_freq, positions[])` per term.
- **Binary Posting Serialization** (`postings.bin`) paired with a term-to-byte-offset map (`index.json`) for O(1) disk seeks (~90% smaller than indented JSON).
- **PageRank** power iteration with damping factor `0.85`, dangling-node redistribution, and convergence-based early stopping.
- **Boolean Search** with case-insensitive `AND` / `OR` / binary `NOT` / unary `NOT` and proper operator precedence via a two-stack evaluator.
- **Exact Phrase Search** using tokenized two-pointer positional adjacency matching (`pos2 == pos1 + 1`).
- **Hybrid Ranking** blending max-normalized TF-IDF (`0.8`) and max-normalized PageRank (`0.2`).
- **LRU Query Cache** backed by `OrderedDict` with hit/miss/eviction telemetry and identical response shapes on cold and warm requests.
- **Query Autocomplete** via a frequency-ranked prefix trie returning up to `k = 4` suggestions, persisted in `data/query_history.json` and preloaded at startup.
- **Spell Correction** via a Levenshtein BK-tree indexed over the **unstemmed** corpus vocabulary (so corrections return real words like `"ability"` and `"science"`, not stems).
- **Minimal Web UI** (`static/index.html`) served directly by FastAPI at `GET /` with autocomplete dropdown, zero-result "Did you mean" suggestions, and built-in tools.
- **Full Reset Endpoint** (`POST /dev/reset`) that clears the SQLite database, generated files in `data/`, LRU cache, autocomplete trie, and BK-tree in one call.
- **FastAPI Service & Benchmark Suite** (`GET /benchmark` and CLI `benchmark.py`).

---

## 2. Architecture & Data Flow

SNEAK splits work into two pipelines wired together by [sneak/pipeline.py](sneak/pipeline.py) and [main.py](main.py):

1. **Offline Indexing Pipeline (`POST /dev/crawler`)**:
   Crawls pages → extracts clean text and same-domain links → upserts into SQLite → merges link graph into `metadata.json` → builds positional inverted index over all `WebPages` rows → serializes `postings.bin` & `index.json` → computes PageRank → reloads the in-memory `SearchEngine`.
2. **Online Query Pipeline (FastAPI `lifespan` + HTTP handlers)**:
   On startup, `lifespan` ensures the `WebPages` table exists and calls `search_engine.reload(db)`, loading `index.json`, `metadata.json`, `query_history.json` (into the autocomplete trie), and the unstemmed SQLite vocabulary (into the BK-tree). Queries hit the in-memory engine directly without re-reading the index from disk.

```mermaid
flowchart TD
    subgraph Indexing["Offline Indexing Pipeline (POST /dev/crawler)"]
        A["pipeline.run_pipeline()"] --> B["crawler.spider.crawl() (BFS)"]
        B --> C["url_extractor.get_links()"]
        B --> D["data_extractor.extract_data()"]
        D --> E[("data/app.db (WebPages)")]
        B --> F[("data/metadata.json & url_to_docid.json")]
        E --> G["index_builder.build_index()"]
        G --> H["index_builder.save_index()"]
        H --> I[("data/postings.bin & index.json")]
        F --> K["pagerank.rank_pages()"]
        K --> F
        I --> R["search_engine.reload(db)"]
        E --> R
    end

    subgraph Querying["Online Query Pipeline (FastAPI)"]
        Q["GET /search?query=..."] --> SE["SearchEngine.search()"]
        SE --> QH["Autocomplete + query_history.json"]
        SE --> LC{"LRUCache (cap=1000)"}
        LC -- "Hit" --> OUT["Identical hydrated JSON list (0 DB queries)"]
        LC -- "Miss" --> TD{"Query Type?"}
        TD -- "Contains quotes" --> PS["phrase_search()"]
        TD -- "AND / OR / NOT" --> BS["boolean_search()"]
        TD -- "Free text" --> FT["All matching postings"]
        PS --> TF["rank_tfidf()"]
        BS --> TF
        FT --> TF
        TF --> HY["0.8 * norm(TF-IDF) + 0.2 * norm(PageRank)"]
        HY --> DB["db.get(WebPage, doc_id)"]
        DB --> STORE["cache.put(query, results)"]
        STORE --> OUT
    end
```

---

## 3. Project Structure & Module Map

```text
SNEAK/
├── main.py                        # FastAPI entry point, lifespan startup, HTTP routes
├── benchmark.py                   # CLI cold/warm latency & cache benchmark (33 × 100 runs)
├── requirements.txt               # requests, bs4, lxml, nltk, fastapi, uvicorn, sqlalchemy
├── readme.md                      # This document
├── .gitignore                     # Ignores data/, sneak_venv/, caches, legacy filenames
├── static/
│   └── index.html                 # Minimal single-file frontend served at GET /
├── data/                          # Git-ignored runtime artifacts (created automatically)
│   ├── app.db                     # SQLite database (WebPages table)
│   ├── index.json                 # Stemmed term → byte offset in postings.bin
│   ├── postings.bin               # Binary positional posting lists
│   ├── metadata.json              # doc_id → {url, title, length, pagerank, outgoing_links}
│   ├── url_to_docid.json          # URL → doc_id mapping
│   └── query_history.json         # Query string → frequency count
└── sneak/
    ├── __init__.py
    ├── config.py                  # All paths and tunable hyperparameters
    ├── database.py                # SQLAlchemy engine, SessionLocal, shared Base, get_db()
    ├── models.py                  # WebPage ORM model (__tablename__ = "WebPages")
    ├── schemas.py                 # CrawlRequest Pydantic model
    ├── pipeline.py                # run_pipeline(url, depth, db) & reset_all(db)
    ├── crawler/
    │   ├── __init__.py
    │   ├── spider.py              # BFS crawler with upsert & metadata merging
    │   ├── url_extractor.py       # Same-domain HTTP(S) anchor extraction
    │   └── data_extractor.py      # Script/style removal & ProcessedDocument dataclass
    ├── indexing/
    │   ├── __init__.py
    │   ├── tokenizer.py           # STOP_WORDS, _STEMMER, extract_words(), tokenize()
    │   ├── index_builder.py       # Posting dataclass, build_index(), save_index()
    │   └── postings_reader.py     # Random-access read_postings() & doc_freq()
    ├── search/
    │   ├── __init__.py
    │   ├── engine.py              # SearchEngine class & module-level singleton search_engine
    │   ├── boolean_search.py      # Two-stack Boolean evaluator & two-pointer set ops
    │   ├── phrase_search.py       # Tokenized positional adjacency matcher
    │   ├── tfidf.py               # Length-normalized TF × smoothed IDF scorer
    │   └── pagerank.py            # Power-iteration PageRank with dangling-node handling
    └── suggestions/
        ├── __init__.py
        ├── cache.py               # OrderedDict-based LRUCache
        ├── autocomplete.py        # Frequency-ranked top-k prefix Trie
        └── bk_tree.py             # Levenshtein edit_distance() & BKTree
```

### Dependency Direction
Every subpackage stays cleanly layered with no circular imports:
- `config.py` → standard library only.
- `database.py` → `config.py` + SQLAlchemy.
- `models.py` → `database.py` (single shared `Base`).
- `indexing/tokenizer.py` → standard library + NLTK.
- `crawler/*` → `config.py`, `models.py`, `indexing/tokenizer.py`.
- `indexing/*` → `config.py`, `models.py`, `indexing/tokenizer.py`.
- `suggestions/*` → `config.py` (pure Python).
- `search/*` → `config.py`, `models.py`, `indexing/*`, `suggestions/*`.
- `pipeline.py` → `crawler.spider`, `indexing.index_builder`, `search.pagerank`, `search.engine`.
- `main.py` / `benchmark.py` → `database.py`, `schemas.py`, `pipeline.py`, `search.engine`.

---

## 4. Configuration & Constants

All paths and tunable values live in [sneak/config.py](sneak/config.py):

| Constant | Default | Used By | Purpose |
|---|---:|---|---|
| `DATA_DIR` | `<repo>/data` | All persistence | Runtime directory created automatically if missing |
| `DATABASE_URL` | `sqlite:///<DATA_DIR>/app.db` | `database.py` | SQLite connection string |
| `REQUEST_TIMEOUT` | `4` (sec) | `spider.py` | Per-request HTTP timeout |
| `TFIDF_WEIGHT` | `0.8` | `engine.py` | Weight $\alpha$ for normalized TF-IDF score |
| `PAGERANK_WEIGHT` | `0.2` | `engine.py` | Weight $\beta$ for normalized PageRank score |
| `PAGERANK_DAMPING` | `0.85` | `pagerank.py` | Random-surfer continuation probability $d$ |
| `PAGERANK_ITERATIONS` | `30` | `pagerank.py` | Maximum power-iteration steps |
| `PAGERANK_EPSILON` | `1e-8` | `pagerank.py` | Early-stopping convergence threshold |
| `CACHE_CAPACITY` | `1000` | `engine.py` | Max cached queries before LRU eviction |
| `AUTOCOMPLETE_TOP_K` | `4` | `engine.py` | Max suggestions stored per trie node |
| `SPELLCHECK_MAX_DISTANCE` | `4` | `engine.py` | Default Levenshtein threshold for `/spellcorrect` |
| `SPELLCHECK_TOP_K` | `5` | `bk_tree.py` | Max spell-correction candidates returned |

---

## 5. Persistence & On-Disk Formats

### 5.1 SQLite (`data/app.db`)
Single table `WebPages` defined by `WebPage` in [sneak/models.py](sneak/models.py):

| Column | Type | Constraints / Index | Notes |
|---|---|---|---|
| `id` | `INTEGER` | Primary key, autoincrement | Canonical `doc_id` used everywhere |
| `url` | `TEXT` | Indexed, NOT NULL | Matched on re-crawl to upsert existing rows |
| `title` | `TEXT` | Indexed, NOT NULL | Cleaned with `get_text(separator=" ", strip=True)` |
| `body` | `TEXT` | NOT NULL | Visible body text with scripts/styles removed |
| `crawled_at` | `DATETIME` | `server_default=func.now()` | Timestamp of initial insert |

SQLAlchemy uses `connect_args={"check_same_thread": False}` so FastAPI worker threads can share SQLite connections safely.

### 5.2 Binary Postings (`data/postings.bin`) + Offset Map (`data/index.json`)
`index.json` maps each sorted, stemmed term string to its exact byte offset in `postings.bin`:
```json
{"aaron": 0, "abil": 28, "about": 44}
```

At each offset, `postings.bin` stores packed unsigned 32-bit integers (`struct.pack("I", ...)`, 4 bytes each, native endianness):

```text
Offset = index[term]
┌──────────────────────┐
│ doc_freq (uint32, 4B)│   ← number of documents containing this term
└──────────────────────┘
  repeated doc_freq times (sorted by ascending doc_id):
┌──────────────────────┐
│ doc_id   (uint32, 4B)│
├──────────────────────┤
│ tf       (uint32, 4B)│   ← term frequency in this document
├──────────────────────┤
│ pos_0    (uint32, 4B)│   ┐
│ ...                  │   ├─ tf positions (sorted ascending, post-stopword)
│ pos_tf-1 (uint32, 4B)│   ┘
└──────────────────────┘
```

Example: `"aaron"` starts at byte `0`, has `doc_freq = 1`, `doc_id = 36`, `tf = 4`, `positions = [41, 62, 94, 115]`:
- Header: `1 × 4B = 4B` (`doc_freq`)
- Entry: `(1 doc_id + 1 tf + 4 positions) × 4B = 24B`
- Total: `28 bytes` → next term `"abil"` starts at byte `28`.

### 5.3 Link Graph & Metadata (`data/metadata.json` & `data/url_to_docid.json`)
`metadata.json` is keyed by stringified `doc_id` (JSON object keys are always strings):
```json
{
  "1": {
    "url": "https://books.toscrape.com/",
    "title": "All products | Books to Scrape - Sandbox",
    "length": 210,
    "pagerank": 0.002027027027027027,
    "outgoing_links": [2, 3, 4, 5, 6]
  }
}
```
- `length` is `len(tokenize(f"{title} {body_text}"))` (post-stopword token count, matching the positions in `postings.bin`).
- `outgoing_links` stores integer `doc_id`s filtered to targets present in `url_to_docid.json`.

### 5.4 Query History (`data/query_history.json`)
Maps each stripped query string to its cumulative execution count:
```json
{"Book": 1, "Science Fiction": 1, "America": 2}
```

---

## 6. Deep Dive: How Every Component Works

### 6.1 BFS Web Crawler & Link Extraction
Files: [spider.py](sneak/crawler/spider.py), [url_extractor.py](sneak/crawler/url_extractor.py), [data_extractor.py](sneak/crawler/data_extractor.py)

1. **Frontier traversal (`crawl`)**: Uses a `collections.deque` initialized with `[seed_url]` and a `visited` set. Runs `for _ in range(depth):`, draining exactly `len(queue)` items per level so `depth = 1` fetches only `seed_url`, `depth = 2` fetches `seed_url` plus its direct links, and so on.
2. **HTTP fetch**: `requests.get(current_url, timeout=4)` followed by `raise_for_status()`; any `RequestException` skips the URL without aborting the crawl.
3. **Link extraction (`get_links`)**:
   - Finds all `<a>` tags with a non-empty `href` and resolves relative paths via `urljoin(current_url, href)`.
   - Rejects non-HTTP(S) schemes (`mailto:`, `javascript:`, etc.) and enforces **exact host equality**: `resolved.netloc == current_domain` (preventing subdomain spoofing like `books.toscrape.com.evil.com`).
   - Rebuilds canonical URLs as `f"{resolved.scheme}://{resolved.netloc}{resolved.path}"`, stripping query strings, params, and fragments.
4. **Content extraction (`extract_data`)**:
   - Decomposes all `<script>` and `<style>` tags from the DOM.
   - Extracts `title` and `body_text` with `.get_text(separator=" ", strip=True)` (handling nested tags and stripping stray newlines/whitespace).
5. **Re-crawl consistency**:
   - Loads existing `metadata.json`, `url_to_docid.json`, and all `WebPage` rows into `existing_by_url`.
   - Upserts by URL: updates `title`/`body` in place if the URL already exists, otherwise inserts a new row and refreshes to capture its autoincrement `id`.
   - After BFS finishes, resets initial `pagerank = 1.0 / len(metadata)` across all known docs and converts each newly crawled page's `outgoing_links` from URLs to sorted integer `doc_id`s (keeping only targets in `url_to_docid`). This keeps `metadata.json` synchronized with `build_index(db)`, which indexes every row in `WebPages`.

### 6.2 Text Preprocessing (`extract_words` & `tokenize`)
File: [sneak/indexing/tokenizer.py](sneak/indexing/tokenizer.py)

Two functions share the compiled regex `_WORD_PATTERN = re.compile(r"\b[a-zA-Z]+\b")`, a 21-word `frozenset` `STOP_WORDS`, and a **single module-level** `_STEMMER = PorterStemmer()`:

```python
STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were",
    "of", "to", "in", "on", "at", "for", "by",
    "and", "or", "but", "if", "then", "this", "that",
})
```

1. **`extract_words(text)`**: extracts alphabetic tokens, lowercases them, and drops `STOP_WORDS` **without stemming**. Used to populate the BK-tree so `/spellcorrect` returns real English words.
2. **`tokenize(text)`**: runs `extract_words(text)` and applies Porter stemming to each token. Used consistently everywhere the inverted index is built or queried: `spider.py` (document lengths), `index_builder.py` (index keys & positions), `boolean_search.py`, `phrase_search.py`, and `tfidf.py`.

> **Key Invariant**: Because stop words are removed *before* enumerating token positions during indexing, position `i` and `i + 1` represent adjacent non-stopword stems. Calling `tokenize(query)` in `phrase_search()` preserves the exact same positional alignment (e.g. `"Books to Scrape"` → `["book", "scrape"]`, matching adjacent positions in indexed docs).

### 6.3 Positional Inverted Index & Binary Serialization
Files: [index_builder.py](sneak/indexing/index_builder.py), [postings_reader.py](sneak/indexing/postings_reader.py)

- **`Posting` dataclass**: `(doc_id: int, positions: list[int], term_freq: int)` with `to_dict()`. Using `@dataclass` guarantees safe `repr()` output.
- **`build_index(db)`**: queries `db.query(WebPage).order_by(WebPage.id).all()`. Because documents are processed in ascending `id` order and tokens in ascending `pos` order, every posting list is automatically sorted by `doc_id` and every `positions` list is automatically sorted ascending—no post-sort step required.
- **`save_index(dictionary)`**: iterates terms in sorted order, records `post_file.tell()` into `term_offsets[term]`, writes the binary block described in Section 5.2, and dumps `index.json`.
- **`read_postings(term, index)`**: seeks directly to `index[term]`, unpacks `doc_freq`, then for each posting unpacks `doc_id`, `tf`, and all `tf` positions in a single `struct.unpack(f"{tf}I", file.read(4 * tf))` call.
- **`doc_freq(term, index)`**: seeks to `index[term]` and reads only the 4-byte `doc_freq` header (returns `0` if the term is absent).

### 6.4 PageRank Link Authority
File: [sneak/search/pagerank.py](sneak/search/pagerank.py)

Implements power iteration on the directed internal link graph from `metadata.json`:

1. Guards against missing or empty `metadata.json` (`total_docs == 0`).
2. Each iteration (`max = 30`) initializes every node's score to the teleportation baseline:
   $$\text{base} = \frac{1 - d}{N}, \qquad d = 0.85$$
3. For each page `info`:
   - Filters `outgoing_links` to IDs present in `new_ranks` (guarding against dangling references).
   - If the page has valid outgoing links, each target receives $d \cdot \frac{\text{PR}(u)}{\text{outdeg}(u)}$.
   - If the page is a **dangling node** (0 outgoing links), its rank is added to `dangling_share += current_rank / N`.
4. Adds `d * dangling_share` uniformly to every node so total probability mass remains conserved ($\sum_u \text{PR}(u) = 1.0$).
5. Computes `max_change = max(|old - new|)` and stops early when `max_change < 1e-8`, then writes updated ranks back to `metadata.json`.

### 6.5 Query Dispatch & `SearchEngine` Lifecycle
File: [sneak/search/engine.py](sneak/search/engine.py)

A single `search_engine = SearchEngine()` instance owns the in-memory `index`, `doc_lengths`, `page_ranks`, `all_doc_ids`, `query_history`, `cache`, `autocomplete`, and `bk_tree`.

- **`reload(db=None)`**:
  - Reads `index.json` and `metadata.json` into memory (building `all_doc_ids = sorted(doc_lengths)` for unary `NOT`).
  - Reads `query_history.json` and rebuilds the `Autocomplete` trie.
  - If `db` is provided, extracts the unstemmed vocabulary via `SELECT title, body FROM WebPages` and builds the `BKTree` (falling back to `index.keys()` if the DB is empty or `db is None`).
  - Resets the LRU cache so stale post-crawl results are never served.
- **Query classification order** in `search(query, db, record_history=True)`:
  1. Strip whitespace; return `[]` if empty.
  2. If `record_history=True`, increment `query_history[query]`, update `autocomplete`, and persist `query_history.json`.
  3. Check `cache.get(query)`. On hit, return the cached `list[dict]` immediately (zero DB queries, zero disk reads).
  4. Dispatch in strict order:
     - **Phrase** if `'"' in query`: strips quotes → `phrase_search()` → `rank_tfidf()` over candidates.
     - **Boolean** if any whitespace-split token uppercased is in `{"AND", "OR", "NOT"}`: runs `boolean_search()` → removes operator tokens by exact token comparison (`token.upper() not in BOOLEAN_OPERATORS`, avoiding substring corruption like `"ANDROID"` or `"NOTE"`) → `rank_tfidf()` over candidates.
     - **Free-text** otherwise: `rank_tfidf()` across all documents matching any query term.
  5. Combine TF-IDF and PageRank, sort descending, hydrate each `doc_id` with `db.get(WebPage, doc_id)` (skipping any missing record), cache the final `list[dict]` (including `[]` for zero-hit queries), and return it.

### 6.6 Boolean Search (`AND` / `OR` / Binary & Unary `NOT`)
File: [sneak/search/boolean_search.py](sneak/search/boolean_search.py)

Uses a two-stack (`operators` / `operands`) shunting-yard evaluator over whitespace-split tokens:

- **Case-insensitive operators**: `raw_token.upper() in {"AND", "OR", "NOT"}`.
- **Context-sensitive `NOT`**: An `expect_operand` flag distinguishes:
  - **Unary `NOT`** (precedence `3`): whenever `NOT` appears at the start of a query or immediately after another operator (e.g., `NOT science`, `science AND NOT history`). Evaluated as `bool_not(all_doc_ids, operand)`.
  - **Binary `NOT`** (precedence `2`): set difference `A NOT B` when following an operand.
  - **`AND`** (precedence `1`): intersection.
  - **`OR`** (precedence `0`): union.
- **Two-pointer posting merges** (`bool_and`, `bool_or`, `bool_not`): run in $O(|A| + |B|)$ time using the sorted `doc_id` invariant from `index_builder.py`.
- **Non-operator tokens**: passed through `tokenize(raw_token)` (empty result pushes `[]`; otherwise loads `doc_id`s from `read_postings(processed[0], index)`).
- **Malformed queries** (e.g., `"science AND"`, `"AND science"`, missing operands, leftover operands): safely return `[]` instead of raising `IndexError`.

### 6.7 Phrase Search (Positional Adjacency)
File: [sneak/search/phrase_search.py](sneak/search/phrase_search.py)

1. Calls `words = tokenize(query)`. Returns `[]` if empty.
2. Fetches posting lists for each stemmed word. Initializes `current: dict[int, list[int]] = {p.doc_id: p.positions for p in postings[0]}`.
3. For each subsequent word, intersects matching `doc_id`s and calls `merge_positions(pos1, pos2)`: a two-pointer scan retaining every `pos2[j]` such that `pos2[j] == pos1[i] + 1`.
4. Stores the matched *end positions* as the new `current[doc_id]` so chains of length 3+ enforce contiguous adjacency. Exits early with `[]` the moment `current` empties.

### 6.8 Hybrid Ranking (TF-IDF + PageRank)
Files: [sneak/search/tfidf.py](sneak/search/tfidf.py), [sneak/search/engine.py](sneak/search/engine.py)

1. **TF-IDF (`rank_tfidf`)** sums over unique stemmed query terms:
   $$\text{tf}(t, d) = \frac{\text{term\_freq}_{t, d}}{\text{length}_d}, \qquad \text{idf}(t) = \ln\!\left(\frac{N + 1}{\text{df}_t + 1}\right) + 1$$
   $$\text{TF-IDF}(q, d) = \sum_{t \in \text{set}(\text{tokenize}(q))} \text{tf}(t, d) \cdot \text{idf}(t)$$
   Documents with `length == 0` are safely skipped. When `candidate_docs` is given (phrase/Boolean search), only those `doc_id`s are scored.
2. **Max-normalized linear blend**:
   $$\text{Score}(q, d) = 0.8 \cdot \frac{\text{TF-IDF}(q, d)}{\max_{d'} \text{TF-IDF}(q, d')} + 0.2 \cdot \frac{\text{PR}(d)}{\max_{d'} \text{PR}(d')}$$
   Both denominators guard against `0` (`or 1.0`), and missing `doc_id`s in `page_ranks` default to `0.0`.

### 6.9 LRU Query Cache
File: [sneak/suggestions/cache.py](sneak/suggestions/cache.py)

Backed by `collections.OrderedDict` (`capacity = 1000`):
- **`get(key)`**: $O(1)$. On miss, increments `misses` and returns `None`. On hit, increments `hits`, calls `move_to_end(key)` (MRU position), and returns the cached value.
- **`put(key, value)`**: $O(1)$. Updates/moves `key` to MRU end; if `len > capacity`, pops the oldest entry with `popitem(last=False)` and increments `evictions`.
- **`stats()`**: returns `{hits, misses, hit_rate, evictions, cached_queries}`.
- **`reset()`**: clears entries and resets all counters.

Because `SearchEngine` caches the final hydrated `list[dict]`, cold and warm `/search` responses have the **exact same JSON structure** and warm hits skip both ranking and SQLite hydration.

### 6.10 Query Autocomplete (Prefix Trie)
File: [sneak/suggestions/autocomplete.py](sneak/suggestions/autocomplete.py)

A prefix trie (`TrieNode` with `children: dict[str, TrieNode]` and `top_k: list[str]`) precomputes the top `k = 4` most frequent queries along every prefix path:

- **`insert(query, query_history)`**: strips the query and walks every character from root to leaf, keeping each visited node's `top_k` deduplicated and sorted by `-query_history.get(item, 0)`, truncated to `k`.
- **`load_from_history(query_history)`**: rebuilds the trie cleanly from `data/query_history.json` on startup.
- **`search(prefix)`**: walks down the trie in $O(|\text{prefix}|)$ time while collecting ancestor `top_k` entries:
  - If the full prefix exists (or the stopping node already has `k` suggestions), returns `node.top_k`.
  - If traversal stops early with fewer than `k` suggestions, backfills remaining slots from ancestor nodes in **deepest-first** (`reversed`) order without duplicates.

### 6.11 Spell Correction (BK-Tree + Levenshtein Distance)
File: [sneak/suggestions/bk_tree.py](sneak/suggestions/bk_tree.py)

- **`edit_distance(word1, word2)`**: standard dynamic-programming Levenshtein distance ($O(|w_1|\cdot|w_2|)$) over insert, delete, and substitute operations.
- **`BKTree`**: metric tree where each node's `children` dict is keyed by exact integer edit distance from that node to its child. Duplicate inserts (`distance == 0`) are ignored cleanly.
- **`load_terms(terms)`**: resets and rebuilds the tree. Populated by `SearchEngine.reload(db)` using the **unstemmed** lowercase corpus vocabulary from SQLite (`extract_words()`), so queries like `"abilit"` suggest `"ability"` instead of the stem `"abil"`.
- **`search(query, threshold=4, limit=5)`**: lowercases/strips the query and exploits the **triangle inequality**: at a node with distance $x = d(q, v)$, any match within threshold $t$ must lie in a subtree whose edge weight $e$ satisfies:
  $$x - t \le e \le x + t$$
  Matches are sorted by `(edit_distance, word)` and capped at `limit = 5`.

---

## 7. API Reference

Interactive OpenAPI docs are available automatically at `http://127.0.0.1:8000/docs` when running uvicorn.

| Method | Endpoint | Input | Response |
|---|---|---|---|
| `GET` | `/` | — | Minimal HTML/JS frontend ([static/index.html](static/index.html)) |
| `POST` | `/dev/crawler` | JSON body `{"url": str, "depth": int >= 1}` | `{"status": "success", "documents": int, "terms": int}` |
| `POST` | `/dev/reset` | — | `{"status": "reset", "deleted_documents": int}` |
| `GET` | `/search` | `?query=<str>` | `[{"doc_id", "title", "url", "score", "body"}, ...]` |
| `GET` | `/cache/stats` | — | `{"hits", "misses", "hit_rate", "evictions", "cached_queries"}` |
| `GET` | `/autocomplete` | `?query=<str>` | `list[str]` (up to 4 suggestions) |
| `GET` | `/spellcorrect` | `?query=<str>` | `list[str]` (up to 5 unstemmed words within distance 4) |
| `GET` | `/benchmark` | `?query=<str>` | `{"query", "without_cache_ms", "with_cache_ms"}` |

### Reset Behavior (`POST /dev/reset`)
Implemented by `reset_all(db)` in [sneak/pipeline.py](sneak/pipeline.py):
1. Deletes all rows from `WebPages` in `data/app.db` and commits.
2. Deletes `index.json`, `postings.bin`, `metadata.json`, `url_to_docid.json`, and `query_history.json` (`missing_ok=True`).
3. Calls `search_engine.reload(db)`, clearing the in-memory index, metadata, `Autocomplete` trie, `BKTree`, and `LRUCache` (including hit/miss/eviction counters).

### Persistence Summary

| Component | Volatile? | In-Memory Structure | On-Disk Backing |
|---|---|---|---|
| **LRU Cache** | Yes | `OrderedDict[str, list[dict]]` | None (cleared on restart, crawl, or reset) |
| **Autocomplete** | No | Prefix `Trie` (`top_k = 4`) | `data/query_history.json` (reloaded on startup) |
| **Spell Correction** | No | `BKTree` (unstemmed words) | Rebuilt on startup & after crawl from `data/app.db` |

### Example Requests

```bash
# Crawl a site to BFS depth 2
curl -X POST http://127.0.0.1:8000/dev/crawler \
  -H "Content-Type: application/json" \
  -d '{"url": "https://books.toscrape.com/", "depth": 2}'

# Free-text, Boolean (case-insensitive), unary NOT, and phrase queries
curl "http://127.0.0.1:8000/search?query=mystery"
curl "http://127.0.0.1:8000/search?query=science%20and%20history"
curl "http://127.0.0.1:8000/search?query=NOT%20science"
curl "http://127.0.0.1:8000/search?query=%22books%20to%20scrape%22"

# Suggestions, diagnostics & full reset
curl "http://127.0.0.1:8000/autocomplete?query=sc"
curl "http://127.0.0.1:8000/spellcorrect?query=mistery"
curl "http://127.0.0.1:8000/cache/stats"
curl "http://127.0.0.1:8000/benchmark?query=mystery"
curl -X POST http://127.0.0.1:8000/dev/reset
```

---

## 8. Dataset & Benchmarks

### Current Local Crawl (`data/`)
Crawled from [BooksToScrape](https://books.toscrape.com/):

| Artifact | Size | Contents |
|---|---:|---|
| `data/app.db` | 196,608 B (~192 KB) | **74** documents in `WebPages` |
| `data/metadata.json` | 74,037 B (~72 KB) | **74** metadata & PageRank records |
| `data/url_to_docid.json` | 6,622 B (~6.5 KB) | **74** URL → `doc_id` entries |
| `data/index.json` | 34,120 B (~33 KB) | **2,035** unique stemmed terms |
| `data/postings.bin` | 133,820 B (~131 KB) | Binary positional postings (~90% smaller than indented JSON) |
| `data/query_history.json` | 116 B | Tracked query frequencies |
| *(in-memory BK-tree vocab)* | — | **2,327** unique unstemmed words extracted from `data/app.db` |

### Historical Depth-5 Benchmark (Earlier Full Crawl)
From an earlier BooksToScrape crawl (depth 5, **924 documents**, **11,775 terms**, **33 queries × 100 runs**):

| Metric | Value |
|---|---:|
| JSON index size (`test.json`) | 33.12 MB |
| Binary index size (`postings.bin`) | 2.93 MB (**91.15% smaller**) |
| Average cold search | 1.145 ms |
| Average warm search | 0.395 ms |
| Fastest / slowest search | 0.002 ms / 4.604 ms |
| Cache hits / misses / evictions | 2,376 / 924 / 0 (**72% hit rate**) |

*(Re-run `python benchmark.py` anytime to measure latency against your current `data/` crawl.)*

---

## 9. Running Locally

```powershell
# 1. Create & activate a virtual environment (use standard CPython 3.10–3.13 on Windows
#    for prebuilt wheels; MSYS2/MinGW Python lacks wheels for pydantic-core)
python -m venv sneak_venv
.\sneak_venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start the FastAPI server
uvicorn main:app --reload

# 4. Open the minimal web UI or Swagger docs
#    Web UI:       http://127.0.0.1:8000/
#    Swagger Docs: http://127.0.0.1:8000/docs

# 5. Run the CLI benchmark (uses record_history=False so query_history.json is untouched)
python benchmark.py
```

The frontend at [static/index.html](static/index.html) provides a search bar with debounced autocomplete, zero-result spell-correction chips, and a collapsible **Tools** panel for crawling, viewing cache stats, benchmarking the current query, and running **Reset All Data**.

---

## 10. Design Trade-offs & Known Limitations

Understanding these deliberate simplifications helps you know when to evolve them:

- **Rebuilding trie & BK-tree on startup (instead of serializing them)**: at SNEAK's scale (hundreds to a few thousand documents), rebuilding both trees from `data/query_history.json` and `data/app.db` takes milliseconds once at startup and guarantees derived structures can never drift out of sync with the sources of truth. At tens/hundreds of thousands of terms, JSON snapshots (`to_dict()` / `from_dict()`) invalidated on crawl/reset would be worth adding.
- **Query history writes on every recorded search**: `SearchEngine._record_query()` persists `data/query_history.json` whenever `record_history=True` (including cache hits) so exact query frequencies survive restarts. For high-throughput traffic, swap this to periodic flushing or a SQLite table.
- **Synchronous, single-threaded crawler**: `crawl()` uses blocking `requests.get()` calls and does not enforce `robots.txt` or per-host rate limits. Keep `depth` small when testing on live sites.
- **Fixed 4-byte `uint32` postings**: `postings.bin` stores raw `uint32` values without delta or variable-byte compression. It is simple, fast to seek, and ~90% smaller than JSON—sufficient for thousands of documents.
- **Startup vocabulary scan for BK-tree**: extracting unstemmed words from SQLite on startup avoids an extra JSON file on disk and fixes stemmed spell-correction results, at the cost of a quick linear scan of `WebPages` during `reload(db)`.
- **Minimal stop-word list**: `STOP_WORDS` contains 21 hand-picked English words rather than NLTK's full stop-word corpus (no NLTK corpus download required).
- **Case-sensitive autocomplete keys**: `query_history.json` and `Autocomplete` preserve the exact casing of submitted queries (e.g., `"America"` vs `"america"` are tracked separately), whereas `BKTree` lowercases queries.
- **No parentheses in Boolean queries**: `boolean_search()` handles `UNARY_NOT` > `NOT` > `AND` > `OR` precedence, but does not parse `(` / `)` grouping.

---

## 11. Future Improvements

- BM25 ranking as an alternative to normalized TF-IDF
- Delta + Variable Byte (VByte) encoding for `postings.bin`
- Snippet generation with highlighted query terms
- Parentheses support in Boolean queries
- Wildcard queries (permuterm / k-gram index)
- Incremental index updates without rebuilding all postings
- Concurrent async crawling (`httpx` / `asyncio`) with `robots.txt` & politeness delays
- Persisting query history in SQLite instead of rewriting `query_history.json` on each search
- Automated `pytest` test suite

---

## License

Built for educational and learning purposes.
