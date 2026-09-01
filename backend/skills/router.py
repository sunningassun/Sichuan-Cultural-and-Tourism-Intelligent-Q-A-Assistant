# skills/router.py
from typing import Dict, List
from .base import Skill, SkillRegistry

class SkillRouter:
    @classmethod
    async def select_skills(cls, query: str, context: Dict) -> List[Skill]:
        matched = []
        for skill in SkillRegistry.get_all():
            if skill.can_handle(query, context):
                matched.append(skill)
        matched.sort(key=lambda s: s.priority, reverse=True)
        return matched