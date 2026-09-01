import json
import re
from datetime import datetime
from typing import List, Dict, Any
from .database import get_connection
from .config import MEMORY_RETRIEVAL_LIMIT

async def retrieve_memories(user_id: int, query: str, limit: int = MEMORY_RETRIEVAL_LIMIT) -> List[Dict]:
    if not user_id:
        return []
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT memory_type, `key`, value, confidence FROM user_memories WHERE user_id = %s", (user_id,))
        rows = cur.fetchall()
    query_words = set(query.lower().split())
    scored = []
    for memory_type, key, value, conf in rows:
        text = f"{memory_type} {key} {value}".lower()
        score = sum(1 for w in query_words if w in text) * conf
        if score > 0:
            scored.append((score, memory_type, key, value))
    scored.sort(reverse=True)
    return [{"type": t, "key": k, "value": v} for _, t, k, v in scored[:limit]]

async def save_memory(user_id: int, memory_type: str, key: str, value: Any, confidence: float = 1.0):
    conn = get_connection()
    now = datetime.now()
    value_str = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM user_memories WHERE user_id = %s AND memory_type = %s AND `key` = %s",
            (user_id, memory_type, key)
        )
        row = cur.fetchone()
        if row:
            cur.execute(
                "UPDATE user_memories SET value = %s, confidence = %s, updated_at = %s WHERE id = %s",
                (value_str, confidence, now, row[0])
            )
        else:
            cur.execute(
                "INSERT INTO user_memories (user_id, memory_type, `key`, value, confidence, created_at, updated_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (user_id, memory_type, key, value_str, confidence, now, now)
            )
        conn.commit()

def detect_intent_and_extract(user_msg: str) -> Dict[str, Any]:
    """分析用户消息，返回意图和可能提取的实体"""
    msg_lower = user_msg.lower()
    intent = "general"
    extracted = {}

    # 路线规划
    if re.search(r'怎么去|路线|驾车|导航|从哪里|到哪|距离|多远|规划.*路线|从.*到', msg_lower):
        intent = "route"
        # 尝试提取起点终点
        match = re.search(r'从(.+?)到(.+?)(?:$|[\s，,。])', user_msg)
        if match:
            extracted["start"] = match.group(1).strip()
            extracted["destination"] = match.group(2).strip()
        else:
            match = re.search(r'(?:去|到)(.+)', user_msg)
            if match:
                extracted["destination"] = match.group(1).strip()
    # 天气查询
    elif re.search(r'天气|气温|会不会下雨|温度|预报|下雨吗|晴天', msg_lower):
        intent = "weather"
        # 尝试提取城市
        city_match = re.search(r'([\u4e00-\u9fa5]{2,}?)天气', user_msg)
        if city_match:
            extracted["city"] = city_match.group(1)
    # 旅游推荐
    elif re.search(r'推荐|好玩|景点|旅游|攻略|一日游|哪里值得去|有什么好玩的', msg_lower):
        intent = "travel_recommend"
    # 酒店住宿
    elif re.search(r'酒店|住宿|民宿|旅馆|住哪里', msg_lower):
        intent = "accommodation"
    # 美食
    elif re.search(r'美食|餐厅|吃饭|小吃|好吃的', msg_lower):
        intent = "food"
    # 具体景点介绍
    else:
        from .place_config import STANDARD_PLACES
        for std_name, aliases in STANDARD_PLACES.items():
            for alias in aliases:
                if alias in user_msg:
                    intent = "attraction_info"
                    extracted["attraction"] = std_name
                    break
            if intent == "attraction_info":
                break
    return {"intent": intent, "extracted": extracted}

async def extract_memories_from_conversation(user_id: int, user_msg: str, assistant_msg: str):
    """从对话中提取长期记忆：意图统计 + 实体偏好 + 原有规则"""
    if not user_id:
        return

    # 1. 意图分析
    analysis = detect_intent_and_extract(user_msg)
    intent = analysis["intent"]
    extracted = analysis["extracted"]

    # 更新意图计数
    key = f"intent_count_{intent}"
    conn = get_connection()
    current_count = 0
    with conn.cursor() as cur:
        cur.execute(
            "SELECT value FROM user_memories WHERE user_id = %s AND memory_type = 'intent_stats' AND `key` = %s",
            (user_id, key)
        )
        row = cur.fetchone()
        if row:
            try:
                current_count = int(json.loads(row[0]) if isinstance(row[0], str) else row[0])
            except:
                current_count = 0
    new_count = current_count + 1
    await save_memory(user_id, "intent_stats", key, new_count, confidence=0.8)
    await save_memory(user_id, "intent_stats", "last_intent", intent, confidence=0.9)

    # 2. 提取实体偏好（如城市、景点、交通方式等）
    if intent == "weather" and "city" in extracted:
        await save_memory(user_id, "preference", "frequent_city", extracted["city"], confidence=0.6)
    if intent == "attraction_info" and "attraction" in extracted:
        await save_memory(user_id, "interest", "attraction", extracted["attraction"], confidence=0.7)
    if intent == "route":
        if "destination" in extracted:
            await save_memory(user_id, "preference", "often_visit", extracted["destination"], confidence=0.6)
        # 检测交通方式偏好
        if "自驾" in user_msg or "开车" in user_msg:
            await save_memory(user_id, "preference", "travel_style", "自驾", 0.8)
        elif "公交" in user_msg or "地铁" in user_msg:
            await save_memory(user_id, "preference", "travel_style", "公共交通", 0.7)

    # 3. 原有的简单规则（保留）
    if "不喜欢" in user_msg and "爬山" in user_msg:
        await save_memory(user_id, "preference", "dislike_activity", "爬山", 0.8)
    if "喜欢自驾" in user_msg:
        await save_memory(user_id, "preference", "travel_style", "自驾", 0.9)
    if "喜欢" in user_msg and "美食" in user_msg:
        await save_memory(user_id, "preference", "like", "美食", 0.7)
    if "不喜欢" in user_msg and "人多" in user_msg:
        await save_memory(user_id, "preference", "dislike", "拥挤", 0.7)
