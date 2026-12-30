"""团队列表汇总装配（组织 / 我的 / 公开列表共用）。"""
from __future__ import annotations

import uuid

from app.access import team_level
from app.enums import TeamVisibility
from app.models.team import Team
from app.schemas.team import TeamSummary


def to_summaries(
    rows: list[Team],
    counts: dict[uuid.UUID, int],
    role_map: dict[uuid.UUID, set[str]],
    pending_counts: dict[uuid.UUID, int] | None = None,
) -> list[TeamSummary]:
    """仅展示已同时校验团队状态、在册身份和角色的结果。"""
    items: list[TeamSummary] = []
    for team in rows:
        my_role = team_level(role_map.get(team.id, set()))
        items.append(
            TeamSummary(
                id=team.id,
                name=team.name,
                description=team.description,
                avatar_url=team.avatar_url,
                created_at=team.created_at,
                visibility=TeamVisibility(team.visibility),
                member_count=counts.get(team.id, 0),
                my_role=my_role,
                pending_application_count=(pending_counts or {}).get(team.id, 0)
                if my_role in {"creator", "admin"} else 0,
            )
        )
    return items