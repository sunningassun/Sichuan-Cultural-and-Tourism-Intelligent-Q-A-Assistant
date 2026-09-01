# skills/weather.py
import re
from .base import Skill, SkillResult
from ..amap_api import get_weather,extract_city
from ..place_config import DEFAULT_CITY
from typing import Dict

class WeatherSkill(Skill):
    name = "weather"
    description = "查询天气"
    priority = 5

    def can_handle(self, query: str, context: Dict) -> bool:
        return bool(re.search(r'天气|气温|会不会下雨|温度|预报|下雨吗|晴天', query, re.I))

    async def execute(self, query: str, context: Dict) -> SkillResult:
        city = extract_city(query, default=DEFAULT_CITY)
        weather_info = get_weather(city)
        if weather_info and "失败" not in weather_info:
            return SkillResult(success=True, data=f"{city}天气：{weather_info}", metadata={"city": city})
        else:
            return SkillResult(success=False, data="天气查询失败")