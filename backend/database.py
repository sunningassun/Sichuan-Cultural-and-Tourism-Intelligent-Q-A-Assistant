import pymysql
from dbutils.pooled_db import PooledDB
from typing import List, Dict, Optional
from datetime import datetime
import json
from .config import MYSQL_CONFIG
import os
import re

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        _pool = PooledDB(
            creator=pymysql,
            maxconnections=20,
            mincached=2,
            maxcached=10,
            blocking=True,
            ping=1,
            host=MYSQL_CONFIG["host"],
            user=MYSQL_CONFIG["user"],
            password=MYSQL_CONFIG["password"],
            database=MYSQL_CONFIG["database"],
            charset=MYSQL_CONFIG.get("charset", "utf8mb4"),
            autocommit=False
        )
    return _pool


def get_connection():
    return _get_pool().connection()


def init_db():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            # ========== 1. 原有的 sessions 和 messages 表（保持不变） ==========
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id VARCHAR(255) PRIMARY KEY,
                    title VARCHAR(255) NOT NULL DEFAULT '新对话',
                    created_at VARCHAR(50) NOT NULL,
                    updated_at VARCHAR(50) NOT NULL,
                    route_context TEXT DEFAULT NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)
            # 兼容旧表：增加 route_context 列（如果不存在）
            cursor.execute("""
                SELECT COLUMN_NAME FROM information_schema.COLUMNS 
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sessions' AND COLUMN_NAME = 'route_context'
            """)
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE sessions ADD COLUMN route_context TEXT DEFAULT NULL")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    session_id VARCHAR(255) NOT NULL,
                    role VARCHAR(20) NOT NULL,
                    content TEXT NOT NULL,
                    timestamp VARCHAR(50) NOT NULL,
                    INDEX idx_session_id (session_id),
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

            # ========== 2. 新增：用户表 users ==========
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    username VARCHAR(50) UNIQUE NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    email VARCHAR(100),
                    created_at DATETIME NOT NULL,
                    last_login DATETIME
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

            # ========== 3. 修改 sessions 表：增加 user_id, summary, total_tokens 列 ==========
            # 检查并添加 user_id 列
            cursor.execute("""
                SELECT COLUMN_NAME FROM information_schema.COLUMNS 
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sessions' AND COLUMN_NAME = 'user_id'
            """)
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE sessions ADD COLUMN user_id INT DEFAULT NULL")
                # 添加外键约束（需确保 users 表已存在）
                cursor.execute("""
                    ALTER TABLE sessions 
                    ADD CONSTRAINT fk_sessions_user 
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
                """)
                # 添加索引
                cursor.execute("CREATE INDEX idx_user_id ON sessions(user_id)")

            # 检查并添加 summary 列
            cursor.execute("""
                SELECT COLUMN_NAME FROM information_schema.COLUMNS 
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sessions' AND COLUMN_NAME = 'summary'
            """)
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE sessions ADD COLUMN summary TEXT DEFAULT NULL")

            # 检查并添加 total_tokens 列
            cursor.execute("""
                SELECT COLUMN_NAME FROM information_schema.COLUMNS 
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sessions' AND COLUMN_NAME = 'total_tokens'
            """)
            if not cursor.fetchone():
                cursor.execute("ALTER TABLE sessions ADD COLUMN total_tokens INT DEFAULT 0")

            # ========== 4. 新增：长期记忆表 user_memories ==========
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_memories (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_id INT NOT NULL,
                    memory_type VARCHAR(50) NOT NULL,
                    `key` VARCHAR(100) NOT NULL,
                    value TEXT NOT NULL,
                    confidence FLOAT DEFAULT 1.0,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    last_accessed DATETIME,
                    INDEX idx_user_type (user_id, memory_type),
                    INDEX idx_user_key (user_id, `key`),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """)

        conn.commit()


def create_session(session_id: str, title: str = "新对话") -> dict:
    now = datetime.now().isoformat()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (%s, %s, %s, %s)",
                (session_id, title, now, now)
            )
        conn.commit()
    return {"id": session_id, "title": title, "created_at": now, "updated_at": now}


def get_session(session_id: str) -> dict | None:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, title, created_at, updated_at, route_context FROM sessions WHERE id = %s",
                           (session_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return {
                "id": row[0],
                "title": row[1],
                "created_at": row[2],
                "updated_at": row[3],
                "route_context": json.loads(row[4]) if row[4] else None
            }


def get_all_sessions() -> List[dict]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC")
            rows = cursor.fetchall()
            return [{"id": r[0], "title": r[1], "created_at": r[2], "updated_at": r[3]} for r in rows]


def update_session_title(session_id: str, title: str):
    now = datetime.now().isoformat()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("UPDATE sessions SET title = %s, updated_at = %s WHERE id = %s", (title, now, session_id))
        conn.commit()


def delete_session(session_id: str):
    # 正则表达式匹配 img 标签中的 src 属性
    img_pattern = re.compile(r'src="([^"]+)"')
    conn = get_connection()
    image_paths = []

    # 1. 获取该会话的所有消息，提取图片路径
    with conn.cursor() as cursor:
        cursor.execute("SELECT content FROM messages WHERE session_id = %s", (session_id,))
        rows = cursor.fetchall()
        for row in rows:
            content = row[0]
            # 查找所有图片 URL
            for match in img_pattern.finditer(content):
                src = match.group(1)
                # 只处理本地 static/generated 目录下的图片
                if src.startswith("/static/generated/"):
                    # 将 URL 路径转换为文件系统路径
                    backend_dir = os.path.dirname(os.path.abspath(__file__))
                    filename = os.path.basename(src)
                    full_path = os.path.join(backend_dir, "static", "generated", filename)
                    image_paths.append(full_path)

    # 2. 删除数据库中的消息和会话
    with conn.cursor() as cursor:
        cursor.execute("DELETE FROM messages WHERE session_id = %s", (session_id,))
        cursor.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
    conn.commit()
    conn.close()

    # 3. 删除图片文件（如果存在）
    for img_path in image_paths:
        try:
            if os.path.exists(img_path):
                os.remove(img_path)
                print(f"已删除图片文件: {img_path}")
            else:
                print(f"图片文件不存在: {img_path}")
        except Exception as e:
            print(f"删除图片文件失败 {img_path}: {e}")


def add_message(session_id: str, role: str, content: str):
    now = datetime.now().isoformat()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO messages (session_id, role, content, timestamp) VALUES (%s, %s, %s, %s)",
                (session_id, role, content, now)
            )
            cursor.execute("UPDATE sessions SET updated_at = %s WHERE id = %s", (now, session_id))
        conn.commit()


def get_messages(session_id: str) -> List[dict]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT role, content, timestamp FROM messages WHERE session_id = %s ORDER BY timestamp",
                (session_id,)
            )
            rows = cursor.fetchall()
            return [{"role": r[0], "content": r[1], "timestamp": r[2]} for r in rows]


# ---------- 会话路线上下文操作 ----------
def get_session_route_context(session_id: str) -> list:
    """返回该会话的地点上下文列表（如 ['起点','终点']），若不存在则返回空列表"""
    session = get_session(session_id)
    if session and session.get("route_context"):
        return session["route_context"]
    return []


def update_session_route_context(session_id: str, context: list):
    """更新会话的地点上下文（存储 JSON 字符串）"""
    context_json = json.dumps(context) if context else None
    now = datetime.now().isoformat()
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE sessions SET route_context = %s, updated_at = %s WHERE id = %s",
                (context_json, now, session_id)
            )
        conn.commit()

def create_session_with_user(session_id: str, user_id: int, title: str = "新对话") -> dict:
    now = datetime.now()  # 原生 datetime 对象
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at, user_id) VALUES (%s, %s, %s, %s, %s)",
                (session_id, title, now, now, user_id)
            )
        conn.commit()
    return {"id": session_id, "title": title, "created_at": now.isoformat(), "updated_at": now.isoformat()}

def get_sessions_by_user(user_id: int) -> List[dict]:
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, title, created_at, updated_at FROM sessions WHERE user_id = %s ORDER BY updated_at DESC",
                (user_id,)
            )
            rows = cursor.fetchall()
            return [{"id": r[0], "title": r[1], "created_at": r[2].isoformat() if hasattr(r[2], 'isoformat') else r[2], "updated_at": r[3].isoformat() if hasattr(r[3], 'isoformat') else r[3]} for r in rows]

def close_pool():
    global _pool
    if _pool:
        _pool.close()
        _pool = None

def get_anonymous_sessions() -> List[dict]:
    """获取所有未关联用户的会话（user_id IS NULL）"""
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT id, title, created_at, updated_at FROM sessions WHERE user_id IS NULL ORDER BY updated_at DESC"
            )
            rows = cursor.fetchall()
            return [{"id": r[0], "title": r[1], "created_at": r[2].isoformat() if hasattr(r[2], 'isoformat') else r[2], "updated_at": r[3].isoformat() if hasattr(r[3], 'isoformat') else r[3]} for r in rows]

init_db()