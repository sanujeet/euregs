"""
app.py
End-User Query Microservice for the Legal Intelligence OS.
"""
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import List, Optional
import io
import os
import time

from analyze import LegalAnalyzer
from storage import SupabaseGraphStore

app = FastAPI(title="EUREGS", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
#app.mount("/static", StaticFiles(directory="static"), name="static")

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    message: str
    history: List[ChatMessage] = []
    persona_instruction: Optional[str] = None
    compliance_document: Optional[str] = None
    use_web_search: bool = False
    filter_eli: Optional[str] = None

class ChatResponse(BaseModel):
    answer: str
    sources_used: List[str]
    web_search_used: bool
    execution_time: float  # Added to track backend latency

@app.get("/api/v1/personas")
async def get_personas():
    store = SupabaseGraphStore()
    roles = store.get_roles()
    if not roles:
        return [
            {"role_name": "Compliance Checker", "prompt_instruction": "You are a regulatory auditor checking product specs."},
            {"role_name": "General Counsel", "prompt_instruction": "You are a helpful EU legal assistant. Be clear and objective."}
        ]
    return roles

@app.post("/api/v1/documents/extract")
async def extract_document_text(file: UploadFile = File(...)):
    try:
        file_bytes = await file.read()
        ext = file.filename.lower().split('.')[-1]
        text = ""
        if ext == 'pdf':
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            text = "\n\n".join([p.extract_text() for p in reader.pages if p.extract_text()])
        elif ext in ['html', 'htm']:
            from bs4 import BeautifulSoup
            text = BeautifulSoup(file_bytes.decode('utf-8', errors='ignore'), "html.parser").get_text(separator=' ', strip=True)
        else:
            text = file_bytes.decode('utf-8', errors='ignore')
            
        text = text[:30000]
        return {"status": "success", "filename": file.filename, "extracted_text": text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse document: {str(e)}")

@app.get("/api/v1/health", tags=["System"])
async def health_check():
    """Lightweight ping to verify Supabase Database connectivity."""
    try:
        store = SupabaseGraphStore()
        # Perform a tiny, fast query to ensure the DB is actually responding
        store.client.table("user_roles").select("role_name").limit(1).execute()
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        # 503 Service Unavailable is the correct HTTP code for database downtime
        raise HTTPException(status_code=503, detail="Database connection failed")

@app.post("/api/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    try:
        start_time = time.time()  # Start timing
        
        analyzer = LegalAnalyzer(filter_eli=req.filter_eli)
        formatted_history = [{"role": msg.role, "content": msg.content} for msg in req.history]
        
        result = analyzer.ask_natural_language(
            user_question=req.message,
            role_instruction=req.persona_instruction,
            chat_history=formatted_history,
            compliance_document=req.compliance_document,
            use_web_search=req.use_web_search
        )
        
        exec_time = round(time.time() - start_time, 2)  # End timing
        
        return ChatResponse(
            answer=result["answer"],
            sources_used=result.get("raw_results", {}).get("sub_queries_used", []),
            web_search_used=result.get("raw_results", {}).get("web_search_used", False),
            execution_time=exec_time
        )
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

os.makedirs("static/css", exist_ok=True)
os.makedirs("static/js", exist_ok=True)
app.mount("/", StaticFiles(directory="static", html=True), name="static")