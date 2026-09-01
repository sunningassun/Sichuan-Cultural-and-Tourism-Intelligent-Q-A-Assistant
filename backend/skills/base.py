# skills/base.py
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from dataclasses import dataclass

@dataclass
class SkillResult:
    success: bool
    data: Any           # 文本、字典等
    metadata: Dict = None

class Skill(ABC):
    name: str
    description: str
    priority: int = 0   # 越大越优先

    @abstractmethod
    def can_handle(self, query: str, context: Dict) -> bool:
        pass

    @abstractmethod
    async def execute(self, query: str, context: Dict) -> SkillResult:
        pass

class SkillRegistry:
    _skills: List[Skill] = []

    @classmethod
    def register(cls, skill: Skill):
        cls._skills.append(skill)

    @classmethod
    def get_all(cls) -> List[Skill]:
        return cls._skills

    @classmethod
    def clear(cls):
        cls._skills = []