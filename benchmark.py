import time
from statistics import mean

from sneak.database import Base, SessionLocal, engine
from sneak.search.engine import search_engine

QUERIES = [
    "travel",
    "mystery",
    "history",
    "science",
    "love",
    "adventure",
    '"harry potter"',
    "science AND history",
    "travel OR mystery",
    "science NOT history",
    "science",
    "children",
    "poetry",
    "romance",
    "fiction",
    "horror",
    "philosophy AND crime",
    "crime",
    "fantasy",
    '"music"',
    "art",
    "war OR magic",
    "magic",
    "school",
    "family",
    "women NOT girl",
    "boy",
    "girl",
    "lion",
    "tiger",
    '"tiger"',
    "billionare",
    "modi",
]

RUNS = 100


def main() -> None:
    Base.metadata.create_all(bind=engine)
    cold_times: list[float] = []
    warm_times: list[float] = []

    with SessionLocal() as db:
        search_engine.reload(db)
        search_engine.cache.reset()
        for query in QUERIES:
            search_engine.cache.cache.clear()

            start = time.perf_counter()
            search_engine.search(query, db, record_history=False)
            cold_times.append((time.perf_counter() - start) * 1000)

            start = time.perf_counter()
            search_engine.search(query, db, record_history=False)
            warm_times.append((time.perf_counter() - start) * 1000)

            for _ in range(RUNS - 2):
                search_engine.search(query, db, record_history=False)

    stats = search_engine.cache.stats()

    print("=" * 50)
    print("SEARCH PERFORMANCE")
    print("=" * 50)
    print(f"Queries Tested        : {len(QUERIES)}")
    print(f"Runs per Query        : {RUNS}")
    print(f"Average Cold Search   : {mean(cold_times):.3f} ms")
    print(f"Fastest Cold Search   : {min(cold_times):.3f} ms")
    print(f"Slowest Cold Search   : {max(cold_times):.3f} ms")
    print(f"Average Warm Search   : {mean(warm_times):.3f} ms")
    print(f"Fastest Warm Search   : {min(warm_times):.3f} ms")
    print(f"Slowest Warm Search   : {max(warm_times):.3f} ms")
    print()
    print("=" * 50)
    print("CACHE STATISTICS")
    print("=" * 50)
    print(f"Cache Hits            : {stats['hits']}")
    print(f"Cache Misses          : {stats['misses']}")
    print(f"Hit Rate              : {stats['hit_rate'] * 100:.2f}%")
    print(f"Evictions             : {stats['evictions']}")
    print(f"Cached Queries        : {stats['cached_queries']}")


if __name__ == "__main__":
    main()
