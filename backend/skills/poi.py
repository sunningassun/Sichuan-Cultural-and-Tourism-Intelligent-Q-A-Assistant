# skills/poi.py
import re
from .base import Skill, SkillResult
from ..node_bridge import search_poi
from ..amap_api import geocode,extract_city
from ..place_config import DEFAULT_CITY
from ..database import get_session_route_context
import asyncio
from typing import Dict

class POISkill(Skill):
    name = "poi"
    description = "搜索周边POI（景点、餐厅、酒店等）"
    priority = 4

    def can_handle(self, query: str, context: Dict) -> bool:
        return bool(re.search(r'附近|周围|哪里有|好吃|酒店|餐厅|住宿|购物|超市|银行|医院|加油站', query, re.I))

    async def execute(self, query: str, context: Dict) -> SkillResult:
        city = extract_city(query, default=DEFAULT_CITY)
        # 尝试从会话路线上下文获取位置
        session_id = context.get("session_id")
        location = None
        if session_id:
            route_context = await self._get_route_context(session_id)
            if route_context:
                dest = route_context[-1]
                loc = geocode(dest)
                if loc:
                    location = loc
        result = search_poi(keywords=query, city=city, location=location, radius=5000)
        if result and result.get("pois"):
            pois = result["pois"][:5]
            lines = [f"📍 在{city}找到以下地点："]
            for i, poi in enumerate(pois, 1):
                name = poi.get("name", "未知")
                address = poi.get("address", "")
                lines.append(f"{i}. {name} - {address}")
            return SkillResult(success=True, data="\n".join(lines))
        else:
            return SkillResult(success=False, data=f"未找到与“{query}”相关的地点")

    async def _get_route_context(self, session_id):
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, get_session_route_context, session_id)