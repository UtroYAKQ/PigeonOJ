from __future__ import annotations
import uuid
from pydantic import BaseModel
from app.enums import (
    RoleCode,
    RoleLevel,
    TeamVisibility,
)
from app.models.team import Team
from app.models.user import User
from app.schemas.team import (
    TeamSummary,
)
class TeamInvitePayload(BaseModel):
    """团队邀请链接 Redis 载荷（team:invite:<token>）。"""

    team_id: str
def summarize_teams(
    rows: list[Team],
    counts: dict[uuid.UUID, int],
    role_map: dict[uuid.UUID, set[str]],
    *,

    user: User | None,
    member_team_ids: set[uuid.UUID] | None = None,
    default_member: bool = False,
) -> list[TeamSummary]:
    """团队列表汇总装配（组织 / 我的 / 公开列表共用，docs/contracts.md §6）。

    - member_team_ids=None：假定全部行都是查看者的在册团队（我的团队分支）
    - member_team_ids 提供时仅其中在册团队带角色，其余 my_role=None（公开列表分支）
    - default_member=True：无角色码但确认为在册时兜底「member」
    """
    items: list[TeamSummary] = []

    for team in rows:
        my_role: str | None = None
        if user is not None and (member_team_ids is None or team.id in member_team_ids):
            codes = role_map.get(team.id, set())
            if team.creator_id == user.id:
                my_role = RoleLevel.CREATOR
            elif RoleCode.TEAM_ADMIN in codes:
                my_role = RoleLevel.ADMIN
            elif RoleCode.TEAM_MEMBER in codes or default_member:
                my_role = RoleLevel.MEMBER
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
            )
        )
    return items
