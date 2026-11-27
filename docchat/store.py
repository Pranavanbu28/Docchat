import hashlib
from collections import Counter

import chromadb
from docchat.chunking import Chunk

def get_collection(db_path):
    client = chromadb.PersistentClient(path=str(db_path))
    return client.get_or_create_collection("docs")

# Bump this when loading or chunking changes. It is mixed into the file hash,
# so documents stored by an older pipeline are rebuilt instead of "skipped".
INGEST_VERSION = b"v3-sections"

def file_hash(data):
    return hashlib.sha256(INGEST_VERSION + b"\0" + data).hexdigest()

def add_chunks(collection, chunks, digest=""):
    if not chunks:
        return
    prefix = digest[:12] or "nohash"
    collection.add(
        ids=[f"{c.source}-{prefix}-p{c.page}-c{i}" for i, c in enumerate(chunks)],
        documents=[c.text for c in chunks],
        metadatas=[
            {
                "source": c.source,
                "page": c.page,
                "file_hash": digest,
                "section": c.section,
                "order": i,  # position in the document, to read a section in order
            }
            for i, c in enumerate(chunks)
        ],
    )

def add_document(collection, name, data, chunks):
    """Store a file's chunks. Returns "added", "skipped" or "replaced"."""
    digest = file_hash(data)
    existing = collection.get(where={"source": name}, include=["metadatas"])
    if not existing["ids"]:
        add_chunks(collection, chunks, digest)
        return "added"
    if existing["metadatas"][0].get("file_hash") == digest:
        return "skipped"
    collection.delete(where={"source": name})
    add_chunks(collection, chunks, digest)
    return "replaced"

def list_documents(collection):
    """Return [(file name, chunk count)], sorted by name."""
    metadatas = collection.get(include=["metadatas"])["metadatas"]
    return sorted(Counter(m["source"] for m in metadatas).items())

def delete_document(collection, name):
    collection.delete(where={"source": name})

def search(collection, query, k=4):
    r = collection.query(
        query_texts=[query],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    return [
        Chunk(
            text=doc,
            source=meta["source"],
            page=meta["page"],
            distance=dist,
            section=meta.get("section", ""),
        )
        for doc, meta, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])
    ]

def list_sections(collection):
    """Return the sorted distinct [(source, section path)] in the store."""
    metadatas = collection.get(include=["metadatas"])["metadatas"]
    return sorted({(m["source"], m["section"]) for m in metadatas if m.get("section")})

def section_chunks(collection, source, section):
    """All chunks of a section (and its subsections), in document order."""
    r = collection.get(where={"source": source}, include=["documents", "metadatas"])
    rows = [
        (m.get("order", 0), doc, m)
        for doc, m in zip(r["documents"], r["metadatas"])
        if m.get("section") == section or m.get("section", "").startswith(section + " › ")
    ]
    rows.sort(key=lambda row: row[0])
    return [
        Chunk(text=doc, source=m["source"], page=m["page"], section=m["section"])
        for _, doc, m in rows
    ]
