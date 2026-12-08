import os
from pathlib import Path
from docx import Document as DocxDocument
from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma
from django.conf import settings


def extract_text(file_path: str) -> str:
    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(file_path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    if suffix == ".docx":
        doc = DocxDocument(file_path)
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    cell.text.strip() for cell in row.cells if cell.text.strip()
                )
                if row_text:
                    parts.append(row_text)
        return "\n".join(parts)

    if suffix == ".txt":
        return Path(file_path).read_text(encoding="utf-8", errors="ignore")

    raise ValueError("Supported formats: PDF, DOCX and TXT.")


def get_vector_store() -> Chroma:
    embeddings = OllamaEmbeddings(
        model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    )
    default_dir = str(Path(settings.BASE_DIR) / "chroma_db")
    persist_dir = os.getenv("CHROMA_PERSIST_DIRECTORY", default_dir)
    return Chroma(
        collection_name="enterprise_knowledge",
        embedding_function=embeddings,
        persist_directory=persist_dir,
    )


def delete_document_chunks(
    source_name: str | None = None,
    owner_id: int | None = None,
    document_id: int | None = None,
) -> None:
    store = get_vector_store()
    if document_id is not None:
        store._collection.delete(where={"document_id": document_id})
    elif source_name is not None and owner_id is not None:
        store._collection.delete(
            where={"$and": [{"source": source_name}, {"owner_id": owner_id}]}
        )
    elif source_name is not None:
        store._collection.delete(where={"source": source_name})


def index_document(
    file_path: str,
    source_name: str,
    owner_id: int | None = None,
    document_id: int | None = None,
) -> int:
    text = extract_text(file_path)
    if not text.strip():
        raise ValueError("No readable text found in the uploaded document.")

    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=150)
    chunks = splitter.split_text(text)

    docs = []
    for i, chunk in enumerate(chunks):
        metadata = {"source": source_name, "chunk": i}
        if owner_id is not None:
            metadata["owner_id"] = owner_id
        if document_id is not None:
            metadata["document_id"] = document_id
        docs.append(Document(page_content=chunk, metadata=metadata))

    delete_document_chunks(
        source_name=source_name,
        owner_id=owner_id,
        document_id=document_id,
    )
    get_vector_store().add_documents(docs)
    return len(docs)


def get_document_chunks(
    document_id: int | None = None,
    source_name: str | None = None,
    owner_id: int | None = None,
    limit: int = 20,
) -> list[Document]:
    """Fetch ordered chunks from a single document (useful for summarization)."""
    store = get_vector_store()
    filters = []
    if document_id is not None:
        filters.append({"document_id": document_id})
    if source_name is not None:
        filters.append({"source": source_name})
    if owner_id is not None:
        filters.append({"owner_id": owner_id})

    if not filters:
        where_clause = None
    elif len(filters) == 1:
        where_clause = filters[0]
    else:
        where_clause = {"$and": filters}

    raw = store._collection.get(where=where_clause, include=["documents", "metadatas"])
    paired = list(zip(raw.get("documents") or [], raw.get("metadatas") or []))
    paired.sort(key=lambda item: item[1].get("chunk", 0))

    return [
        Document(page_content=text, metadata=meta)
        for text, meta in paired[:limit]
    ]