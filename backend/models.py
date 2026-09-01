from pydantic import BaseModel
from typing import List, Optional

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    session_id: str
    messages: List[ChatMessage]
    user_token: Optional[str] = None
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = 2048
    retrieval_mode: Optional[str] = "hybrid"
    top_k: Optional[int] = None
    doc_content: Optional[str] = None
    image_base64: Optional[str] = None          # 新增：图片 base64（不含 data:image/... 前缀）
    model_provider: Optional[str] = "local"     # "local" 或 "siliconflow"

class ChatResponse(BaseModel):
    answer: str
    response_time: float
    retrieved_chunks: Optional[List[str]] = None
    amap_called: bool = False
    map_link: Optional[str] = None

class SessionOut(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str

class MessageOut(BaseModel):
    role: str
    content: str
    timestamp: str

class RegisterRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = None

class LoginRequest(BaseModel):
    username: str
    password: str

class TokenResponse(BaseModel):
    token: str
    user_id: int
    username: str