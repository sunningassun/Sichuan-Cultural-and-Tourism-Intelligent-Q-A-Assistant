import torch
import os
from sentence_transformers import SentenceTransformer
from .config import LOCAL_EMBEDDING_MODEL

_model = None

def get_embedding(text: str):
    global _model
    if _model is None:
        path = os.path.abspath(LOCAL_EMBEDDING_MODEL)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Embedding模型路径不存在: {path}")
        device = "cuda" if torch.cuda.is_available() else "cpu"
        _model = SentenceTransformer(path, device=device)
        _model.eval()
        print(f"Embedding模型加载完成，设备: {device}")
    text = text[:800].strip()
    # 标准化输出向量，使余弦相似度 = 点积
    return _model.encode(text, convert_to_numpy=True, normalize_embeddings=True).tolist()


# utils.py 中添加以下函数

import io
from docx import Document
import pdfplumber

async def extract_text_from_docx(file_content: bytes) -> str:
    try:
        doc = Document(io.BytesIO(file_content))
        full_text = []
        for para in doc.paragraphs:
            if para.text.strip():
                full_text.append(para.text)
        return "\n".join(full_text)
    except Exception as e:
        print(f"DOCX解析错误: {e}")
        return ""

async def extract_text_from_pdf(file_content: bytes) -> str:
    try:
        text = ""
        with pdfplumber.open(io.BytesIO(file_content)) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        return text.strip()
    except Exception as e:
        print(f"PDF解析错误: {e}")
        return ""

async def extract_text_from_file(file_content: bytes, filename: str) -> str:
    if filename.lower().endswith('.docx'):
        return await extract_text_from_docx(file_content)
    elif filename.lower().endswith('.pdf'):
        return await extract_text_from_pdf(file_content)
    elif filename.lower().endswith('.txt'):
        return file_content.decode('utf-8', errors='ignore')
    else:
        raise ValueError("不支持的文件类型，请上传 .txt, .pdf 或 .docx 文件")

# utils.py 末尾添加
import asyncio
from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=10)

async def run_sync(func, *args):
    """在线程池中执行同步函数，返回协程"""
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(_executor, func, *args)