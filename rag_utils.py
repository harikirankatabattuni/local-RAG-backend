import os
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

# Load the lightweight local embedding model (runs completely offline)
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

def extract_text_from_file(file_path: str) -> str:
    """Extracts text from PDF or text files."""
    if file_path.endswith(".pdf"):
        reader = PdfReader(file_path)
        text = ""
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
        return text
    else:
        with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    """Splits raw text into overlapping chunks for precise retrieval."""
    words = text.split()
    chunks = []
    for i in range(0, len(words), chunk_size - overlap):
        chunk = " ".join(words[i:i + chunk_size])
        if chunk.strip():
            chunks.append(chunk)
    return chunks

def generate_embedding(text: str) -> list[float]:
    """Generates a 384-dimensional vector embedding locally."""
    vector = embedding_model.encode(text)
    return vector.tolist()
