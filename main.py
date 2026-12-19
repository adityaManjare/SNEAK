import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from sneak.config import BASE_DIR
from sneak.database import Base, SessionLocal, engine, get_db
from sneak.pipeline import reset_all, run_pipeline
from sneak.schemas import CrawlRequest
from sneak.search.engine import search_engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        search_engine.reload(db)
    yield


app = FastAPI(title="SNEAK Search Engine", lifespan=lifespan)


@app.get("/", include_in_schema=False)
def serve_frontend():
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.post("/dev/crawler")
def crawl_site(request: CrawlRequest, db: Session = Depends(get_db)):
    summary = run_pipeline(request.url, request.depth, db)
    return {"status": "success", **summary}


@app.post("/dev/reset")
def reset_engine(db: Session = Depends(get_db)):
    summary = reset_all(db)
    return {"status": "reset", **summary}


@app.get("/search")
def search_documents(query: str, db: Session = Depends(get_db)):
    return search_engine.search(query, db)


@app.get("/cache/stats")
def get_cache_stats():
    return search_engine.cache.stats()


@app.get("/autocomplete")
def get_autocomplete(query: str):
    return search_engine.suggest(query)


@app.get("/spellcorrect")
def get_spell_correction(query: str):
    return search_engine.spell_correct(query)


@app.get("/benchmark")
def benchmark_query(query: str, db: Session = Depends(get_db)):
    normalized = query.strip()
    search_engine.cache.cache.pop(normalized, None)

    start = time.perf_counter()
    search_engine.search(normalized, db, record_history=False)
    cold_ms = (time.perf_counter() - start) * 1000

    start = time.perf_counter()
    search_engine.search(normalized, db, record_history=False)
    warm_ms = (time.perf_counter() - start) * 1000

    return {
        "query": normalized,
        "without_cache_ms": cold_ms,
        "with_cache_ms": warm_ms,
    }
