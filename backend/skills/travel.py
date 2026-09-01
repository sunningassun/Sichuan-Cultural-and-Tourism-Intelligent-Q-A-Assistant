# skills/travel.py
import re
import json
from .base import Skill, SkillResult
from ..node_bridge import travel_planner
from ..place_config import DEFAULT_CITY, extract_places_from_query
from ..amap_api import extract_city
from typing import Dict

class TravelPlanSkill(Skill):
    name = "travel_plan"
    description = "多日游行程规划"
    priority = 5

    def can_handle(self, query: str, context: Dict) -> bool:
        return bool(re.search(r'几日游|多日游|行程|安排|攻略|玩几天', query, re.I))

    async def execute(self, query: str, context: Dict) -> SkillResult:
        city = extract_city(query, default=DEFAULT_CITY)
        interests = []
        if "美食" in query:
            interests.append("美食")
        if "景点" in query:
            interests.append("景点")
        if "酒店" in query:
            interests.append("酒店")
        if not interests:
            interests = ["景点", "美食"]

        result = travel_planner(city=city, interests=interests, route_type="driving")
        if result and result.get("plan"):
            plan = result["plan"]
            plan_text = json.dumps(plan, ensure_ascii=False, indent=2) if isinstance(plan, dict) else str(plan)
            map_link = result.get("mapLink")
            return SkillResult(success=True, data=f"🗺️ {city}旅行规划：\n{plan_text}", metadata={"map_link": map_link})
        else:
            return SkillResult(success=False, data=f"无法规划{city}的旅行路线")