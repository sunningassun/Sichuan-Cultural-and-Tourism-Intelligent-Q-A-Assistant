# skills/attraction.py
import re
import asyncio
from .base import Skill, SkillResult
from ..rag import hybrid_search
from ..place_config import STANDARD_PLACES
from typing import Dict

class AttractionSkill(Skill):
    name = "attraction_info"
    description = "景点详细介绍（基于RAG知识库）"
    priority = 2

    def can_handle(self, query: str, context: Dict) -> bool:
        # 检测是否提到已知景点
        for std_name, aliases in STANDARD_PLACES.items():
            for alias in aliases:
                if alias in query:
                    return True
        if re.search(r'怎么去|路线|驾车|导航|从.*到', query, re.I):
            return False
        # 通用询问“介绍/历史/背景”等
        if re.search(r'介绍一下|介绍|是什么|怎么样|什么意思|历史|背景|故事|典故', query, re.I):
            return True
        return False

    async def execute(self, query: str, context: Dict) -> SkillResult:
        # 提取景点名
        place = None
        for std_name, aliases in STANDARD_PLACES.items():
            for alias in aliases:
                if alias in query:
                    place = std_name
                    break
            if place:
                break
        if not place:
            # 如果没有明确景点，尝试从query中提取名词（简单处理）
            # 可以调用RAG检索原始query
            place = query

        chunks = await asyncio.get_event_loop().run_in_executor(None, hybrid_search, place, 5)
        if chunks:
            summary = "\n".join([f"- {c[:200]}..." for c in chunks])
            return SkillResult(success=True, data=f"【{place}】相关资料：\n{summary}")
        else:
            return SkillResult(success=False, data=f"未找到{place}的详细介绍")