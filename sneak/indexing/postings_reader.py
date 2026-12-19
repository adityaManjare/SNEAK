import struct
from pathlib import Path

from sneak.config import POSTINGS_PATH
from sneak.indexing.index_builder import Posting


def read_postings(
    term: str,
    index: dict[str, int],
    postings_path: Path = POSTINGS_PATH,
) -> list[Posting]:
    """Read all positional postings for a term from the binary postings file."""
    offset = index.get(term)
    if offset is None:
        return []

    docs: list[Posting] = []
    with postings_path.open("rb") as file:
        file.seek(offset)
        df = struct.unpack("I", file.read(4))[0]
        for _ in range(df):
            doc_id = struct.unpack("I", file.read(4))[0]
            tf = struct.unpack("I", file.read(4))[0]
            positions = list(struct.unpack(f"{tf}I", file.read(4 * tf))) if tf else []
            docs.append(Posting(doc_id=doc_id, positions=positions, term_freq=tf))
    return docs


def doc_freq(
    term: str,
    index: dict[str, int],
    postings_path: Path = POSTINGS_PATH,
) -> int:
    """Return document frequency for a term by reading only its 4-byte header."""
    offset = index.get(term)
    if offset is None:
        return 0

    with postings_path.open("rb") as file:
        file.seek(offset)
        return struct.unpack("I", file.read(4))[0]
