from pathlib import Path
from docx import Document as DocxDocument
from pypdf import PdfReader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma
from django.conf import settings
import os

def extract_text(file_path: str) -> str:
    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(file_path)
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if suffix == ".docx":
        doc = DocxDocument(file_path)
        return "\n".join(p.text for p in doc.paragraphs)
    if suffix == ".txt":
        return Path(file_path).read_text(encoding="utf-8", errors="ignore")
    raise ValueError("Supported formats: PDF, DOCX and TXT.")

def get_vector_store():
    embeddings = OllamaEmbeddings(
        model=os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text"),
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    )
    persist_dir = os.getenv("CHROMA_PERSIST_DIRECTORY", "./chroma_db")
    return Chroma(
        collection_name="enterprise_knowledge",
        embedding_function=embeddings,
        persist_directory=persist_dir,
    )

def index_document(file_path: str, source_name: str):
    text = extract_text(file_path)
    if not text.strip():
        raise ValueError("No readable text found in the uploaded document.")
    splitter = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=150)
    chunks = splitter.split_text(text)
    docs = [
        Document(page_content=chunk, metadata={"source": source_name, "chunk": i})
        for i, chunk in enumerate(chunks)
    ]
    get_vector_store().add_documents(docs)
    return len(docs)
