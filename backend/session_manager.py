import tiktoken
from .database import get_connection

_tokenizer = tiktoken.get_encoding("cl100k_base")

def count_tokens(text: str) -> int:
    return len(_tokenizer.encode(text))

async def compress_session_history(session_id: str, messages: list, model_func):
    total_tokens = sum(count_tokens(m["content"]) for m in messages)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT summary FROM sessions WHERE id = %s", (session_id,))
        row = cur.fetchone()
        old_summary = row[0] if row else None
    # 阈值 3000（可调）
    if total_tokens > 3000:
        keep_messages = messages[-10:]  # 保留最后5轮（10条）
        # 构造需要总结的历史（去掉保留的最近消息）
        history_to_summarize = messages[:-10] if len(messages) > 10 else []
        if history_to_summarize:
            history_text = "\n".join([f"{m['role']}: {m['content']}" for m in history_to_summarize])
            summary_prompt = f"请将以下对话历史总结为一段简短摘要（50字以内）：\n{old_summary or ''}\n{history_text}"
            summary, _, _ = await model_func([{"role": "user", "content": summary_prompt}], max_new_tokens=200)
            # 更新数据库中的摘要
            with conn.cursor() as cur:
                cur.execute("UPDATE sessions SET summary = %s WHERE id = %s", (summary, session_id))
                conn.commit()
            compressed = [{"role": "system", "content": f"历史摘要：{summary}"}] + keep_messages
            return compressed
    return messages