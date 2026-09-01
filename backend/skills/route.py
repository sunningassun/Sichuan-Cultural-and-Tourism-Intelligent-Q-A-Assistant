# skills/route.py (替换原文件)
import re
from .base import Skill, SkillResult
from ..amap_api import geocode
from ..node_bridge import driving_route
from ..database import get_session_route_context, update_session_route_context
from ..place_config import extract_places_from_query, canonicalize_address
from ..utils import run_sync
from typing import Dict


class RouteSkill(Skill):
    name = "route"
    description = "驾车路线规划"
    priority = 5

    def can_handle(self, query: str, context: Dict) -> bool:
        # 优先处理明确包含“怎么去”“路线”“从...到...”的查询
        return bool(re.search(r'怎么去|路线|驾车|导航|从.*到|规划.*路线', query, re.I))

    async def execute(self, query: str, context: Dict) -> SkillResult:
        session_id = context.get("session_id")
        if not session_id:
            return SkillResult(success=False, data="缺少会话ID")

        # 获取会话历史中的位置上下文
        route_context = await run_sync(get_session_route_context, session_id)
        start, dest = self._extract_route_points(query, route_context)

        # 检查关键参数
        if not dest:
            return SkillResult(success=False, data="请问您想去哪里？我帮您规划路线。")
        if not start:
            start = route_context[-1] if route_context else "都江堰"
            # 如果起点是默认值，提醒用户
            if start == "都江堰" and "都江堰" not in query:
                return SkillResult(success=False, data=f"请告知您的出发地点，或直接说“从{start}到{dest}”。")

        start_canon = canonicalize_address(start)
        dest_canon = canonicalize_address(dest)
        start_loc = geocode(start_canon)
        dest_loc = geocode(dest_canon)
        if not start_loc or not dest_loc:
            return SkillResult(success=False, data=f"地名无法识别：{start} → {dest}，请使用标准名称。")

        result = driving_route(start_loc, dest_loc)
        if result and result.get("success") and result.get("route"):
            route = result["route"]
            dist_km = round(float(route.get("distance", 0)) / 1000, 2)
            dur_min = round(float(route.get("duration", 0)) / 60)
            steps = route.get("steps", [])
            lines = [f"🚗 驾车路线：{start_canon} → {dest_canon}", f"📏 总距离：{dist_km} 公里",
                     f"⏱ 预计时间：{dur_min} 分钟"]
            if steps:
                lines.append("🛣️ 行驶步骤：")
                lines.extend([f"{i}. {step}" for i, step in enumerate(steps, 1)])
            map_link = result.get("mapLink")
            # 更新会话上下文（同步函数，用 run_sync 调用）
            await run_sync(update_session_route_context, session_id, [start_canon, dest_canon])
            return SkillResult(success=True, data="\n".join(lines), metadata={"map_link": map_link})
        else:
            return SkillResult(success=False, data=f"路线规划失败：{start} → {dest}")

    def _extract_route_points(self, query: str, route_context: list):
        # 优先从查询中提取两个地点
        clean_q = re.sub(r"规划一条路线|帮我规划|路线|怎么去|如何前往|求路线", "", query)
        places = extract_places_from_query(clean_q)
        if len(places) >= 2:
            return places[0], places[1]
        if len(places) == 1:
            dest = places[0]
            # 如果历史有起点，取最后一个作为起点
            start = route_context[-1] if route_context else None
            return start, dest
        # 正则提取“从A到B”
        match = re.search(r'从(.+?)到(.+?)(?:$|[\s，,。])', query)
        if match:
            return match.group(1).strip(), match.group(2).strip()
        # 单独“去X”
        match = re.search(r'(?:去|到)(.+)', query)
        if match:
            dest = match.group(1).strip()
            start = route_context[-1] if route_context else None
            return start, dest
        return None, None