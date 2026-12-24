"""请求内的题目授权。仅在活动、成员和题目归属检查后生成。"""
from dataclasses import dataclass, replace
from uuid import UUID

from app.access.context import Action, Environment, GATE_ORG, GATE_VISIBILITY
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND


@dataclass(frozen=True)
class ProblemGrant:
    user_id: UUID | None
    problem_id: UUID
    action: Action
    gates: frozenset[str]
    team_id: UUID | None = None
    homework_id: UUID | None = None
    personal: bool = False

    @classmethod
    def global_set(cls, user, problem_id, action):
        return cls(getattr(user, "id", None), problem_id, action, frozenset({GATE_VISIBILITY}))

    @classmethod
    def team_reference(cls, user, team_id, problem_id, action, problem):
        gates = frozenset({GATE_VISIBILITY, GATE_ORG}) if problem.org_id else frozenset({GATE_VISIBILITY})
        return cls(user.id, problem_id, action, gates, team_id=team_id)

    def environment(self, user, problem_id, action, base=None, *, team_id=None, homework_id=None):
        if (self.user_id, self.problem_id, self.action) != (getattr(user, "id", None), problem_id, action):
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        if action == Action.SUBMIT and (self.team_id, self.homework_id) != (team_id, homework_id):
            raise APIError(RESOURCE_NOT_FOUND, "题目不存在", 404)
        return replace(base or Environment.empty(), gates=self.gates)
