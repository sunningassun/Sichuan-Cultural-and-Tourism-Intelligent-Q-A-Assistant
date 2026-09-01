# skills/__init__.py
from .base import Skill, SkillResult, SkillRegistry
from .router import SkillRouter
from .weather import WeatherSkill
from .route import RouteSkill
from .poi import POISkill
from .travel import TravelPlanSkill
from .attraction import AttractionSkill

def register_all_skills():
    SkillRegistry.clear()
    SkillRegistry.register(WeatherSkill())
    SkillRegistry.register(RouteSkill())
    SkillRegistry.register(POISkill())
    SkillRegistry.register(TravelPlanSkill())
    SkillRegistry.register(AttractionSkill())