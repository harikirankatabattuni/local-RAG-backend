from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from pydantic import BaseModel
from typing import List, Optional
import os
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from database import get_db
from rag_utils import extract_text_from_file, chunk_text, generate_embedding

app = FastAPI(title="Local RAG Backend - Fedora Stack", version="1.0.0")

class QueryRequest(BaseModel):
    conversation_id: Optional[int] = None
    query: str

class MessageResponse(BaseModel):
    sender: str
    content: str
    sources: Optional[List[str]] = None

@app.get("/")
async def root():
    return {"status": "running", "environment": "air-gapped local stack"}

@app.post("/api/conversations")
async def create_conversation(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("INSERT INTO conversations (title) VALUES ('New Chat') RETURNING id;"))
    conv_id = result.scalar_one()
    await db.commit()
    return {"conversation_id": conv_id, "title": "New Chat"}

@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    os.makedirs("./storage", exist_ok=True)
    file_location = f"./storage/{file.filename}"
    
    with open(file_location, "wb+") as file_object:
        file_object.write(file.file.read())
        
    # 1. Register document in database
    result = await db.execute(
        text("INSERT INTO documents (filename, file_path) VALUES (:fname, :fpath) RETURNING id;"),
        {"fname": file.filename, "fpath": file_location}
    )
    doc_id = result.scalar_one()
    
    # 2. Extract text and create chunks
    raw_text = extract_text_from_file(file_location)
    chunks = chunk_text(raw_text)
    
    # 3. Generate local embeddings and save chunks to document_chunks
    for index, chunk_content in enumerate(chunks):
        vector = generate_embedding(chunk_content)
        # Format vector list to string representation for pgvector insertion
        vector_str = "[" + ",".join(map(str, vector)) + "]"
        
        await db.execute(
            text("""
                INSERT INTO document_chunks (document_id, chunk_index, content, embedding)
                VALUES (:doc_id, :idx, :content, CAST(:embedding AS vector));
            """),
            {
                "doc_id": doc_id,
                "idx": index,
                "content": chunk_content,
                "embedding": vector_str
            }
        )
        
    await db.commit()
    return {"document_id": doc_id, "filename": file.filename, "chunks_processed": len(chunks), "status": "Ingested successfully"}

@app.post("/api/chat", response_model=MessageResponse)
async def chat_endpoint(request: QueryRequest, db: AsyncSession = Depends(get_db)):
    user_query = request.query
    
    # 1. Generate query embedding locally
    query_vector = generate_embedding(user_query)
    q_vector_str = "[" + ",".join(map(str, query_vector)) + "]"
    
    # 2. Perform vector similarity search using pgvector (<=> cosine distance operator)
    result = await db.execute(
        text("""
            SELECT dc.content, d.filename 
            FROM document_chunks dc
            JOIN documents d ON dc.document_id = d.id
            ORDER BY dc.embedding <=> CAST(:q_vec AS vector)
            LIMIT 3;
        """),
        {"q_vec": q_vector_str}
    )
    rows = result.fetchall()
    
    sources = list(set([row.filename for row in rows]))
    context_chunks = [row.content for row in rows]
    
    if context_chunks:
        answer = f"Found relevant local data. Top matching context snippet: '{context_chunks[0][:150]}...'"
    else:
        answer = "No matching documents found in your local vector database yet. Try uploading a document first!"

    return {
        "sender": "assistant",
        "content": answer,
        "sources": sources
    }
