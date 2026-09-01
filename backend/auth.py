import jwt
import hashlib
from datetime import datetime, timedelta
from typing import Optional
from .config import JWT_SECRET_KEY, JWT_ALGORITHM, JWT_EXPIRE_HOURS
from .database import get_connection

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def verify_password(password: str, hashed: str) -> bool:
    return hash_password(password) == hashed

def create_token(user_id: int, username: str) -> str:
    payload = {
        "user_id": user_id,
        "username": username,
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRE_HOURS)
    }
    return jwt.encode(payload, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)

def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None

async def register_user(username: str, password: str, email: str = None):
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE username = %s", (username,))
        if cur.fetchone():
            return {"success": False, "error": "用户名已存在"}
        now = datetime.now()
        cur.execute(
            "INSERT INTO users (username, password_hash, email, created_at) VALUES (%s, %s, %s, %s)",
            (username, hash_password(password), email, now)
        )
        conn.commit()
        user_id = cur.lastrowid
    return {"success": True, "user_id": user_id}

async def login_user(username: str, password: str):
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT id, username, password_hash FROM users WHERE username = %s", (username,))
        row = cur.fetchone()
        if not row or not verify_password(password, row[2]):
            return {"success": False, "error": "用户名或密码错误"}
        user_id, username = row[0], row[1]
        cur.execute("UPDATE users SET last_login = %s WHERE id = %s", (datetime.now(), user_id))
        conn.commit()
        token = create_token(user_id, username)
        return {"success": True, "token": token, "user_id": user_id, "username": username}