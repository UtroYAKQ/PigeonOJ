"""admin 路由子域：teams。"""
from __future__ import annotations

import uuid

from fastapi import Query

from app.api.deps import (
    ContestTeamCasesDep,
    HomeworkCasesDep,
    ProblemTeamCasesDep,
    SetTeamCasesDep,
    TeamAdminServiceDep,
    TeamServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.enums import TeamStatus
from app.models.user import User
from app.schemas.contest import ContestSummary
from app.schemas.homework import HomeworkAdminSummary
from app.schemas.problem import (
    TeamProblemSummary,
)
from app.schemas.problem_set import ProblemSetSummary
from app.schemas.team import TeamAdminDetail, TeamAdminSummary, TeamMemberOut
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get("/teams", response_model=ApiResponse[PaginatedResponse[TeamAdminSummary]])
async def admin_list_teams(
    service: TeamAdminServiceDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: TeamStatus | None = Query(default=None),
    org_name: str | None = Query(default=None, max_length=64),
) -> ApiResponse[PaginatedResponse[TeamAdminSummary]]:
    """团队管理列表（admin 全量，含已解散）：成员数 / 资源计数 / 创建人昵称 / 状态。"""
    items, total = await service.list_teams(
        page, page_size, keyword, status, org_name=org_name,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get("/teams/{team_id}", response_model=ApiResponse[TeamAdminDetail])
async def admin_get_team(
    team_id: uuid.UUID,
    service: TeamAdminServiceDep,
    admin: User = _admin,
) -> ApiResponse[TeamAdminDetail]:
    """团队管理详情（免团队成员校验，含已解散团队与创建人昵称 / 资源计数）。"""
    return ok(await service.get_team(team_id))

@router.get("/teams/{team_id}/members", response_model=ApiResponse[PaginatedResponse[TeamMemberOut]])
async def admin_list_team_members(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[TeamMemberOut]]:
    """团队成员列表（admin 管理视图；status 缺省 = 在册成员，keyword 模糊昵称）。"""
    items, total = await service.admin_list_members(team_id, status, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/teams/{team_id}/problems", response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]]
)
async def admin_list_team_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队题库列表（admin 管理视图：全部状态 / 可见性，含草稿与归档）。"""
    items, total = await problem_team.admin_list_problems(
        team_id, keyword=keyword, status=status, visibility=visibility,
        page=page, page_size=page_size,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/teams/{team_id}/problem-sets", response_model=ApiResponse[PaginatedResponse[ProblemSetSummary]]
)
async def admin_list_team_problem_sets(
    team_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[ProblemSetSummary]]:
    """团队题单列表（admin 管理视图：含已下线）。"""
    items, total = await set_team.admin_list_problem_sets(
        team_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/teams/{team_id}/contests", response_model=ApiResponse[PaginatedResponse[ContestSummary]]
)
async def admin_list_team_contests(
    team_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """团队比赛列表（admin 管理视图：全部状态比赛）。"""
    items, total = await contest_team.admin_list_contests(
        team_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/teams/{team_id}/homeworks", response_model=ApiResponse[PaginatedResponse[HomeworkAdminSummary]]
)
async def admin_list_team_homeworks(
    team_id: uuid.UUID,
    homework_team: HomeworkCasesDep,
    admin: User = _admin,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
) -> ApiResponse[PaginatedResponse[HomeworkAdminSummary]]:
    """团队作业列表（admin 管理视图：含已解散团队，附题目数与在册成员数）。"""
    items, total = await homework_team.admin_list_tasks(
        team_id, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.post("/teams/{team_id}/disband", response_model=ApiResponse[None])
async def admin_disband_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    admin: User = _admin,
) -> ApiResponse[None]:
    """站点 admin 代解散团队（治理逃生门；创建者账号缺失时的兜底通道）。"""
    await service.disband(admin, team_id)
    return ok(None)
