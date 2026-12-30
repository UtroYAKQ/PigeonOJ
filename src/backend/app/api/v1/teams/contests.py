"""teams 路由子域：contests。"""
from __future__ import annotations

import uuid

from fastapi import Depends, Query

from app.api.deps import (
    ContestTeamCasesDep,
    get_current_user,
)
from app.api.v1.teams import router
from app.core.exceptions import APIError
from app.enums import SubmissionStatus
from app.models.user import User
from app.schemas.contest import (
    AnnouncementUpdate,
    BoardOut,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestProblemItemOut,
    ContestSubmissionItem,
    ContestRegistrationIn,
    RegistrationIdentifierIn,
    AdminContestRegistration,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    ScoreboardShowOut,
)
from app.schemas.judge import (
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreatedResponse,
    SubmissionDetailOut,
)
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import (
    ProblemSetSubmissionCreate,
)
from app.schemas.team import (
    TeamContestCreate,
)
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok


@router.get(
    "/{team_id}/contests", response_model=ApiResponse[PaginatedResponse[ContestSummary]]
)
async def list_team_contests(
    team_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    manage: bool = Query(default=False),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """团队普通列表隐藏链接赛；管理视角另行校验团队管理权限。"""
    items, total = await contest_team.list_contests(
        user, team_id, keyword=keyword, status=status, page=page, page_size=page_size, manage=manage,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.post("/{team_id}/contests", response_model=ApiResponse[ContestSummary])
async def create_team_contest(
    team_id: uuid.UUID,
    body: TeamContestCreate,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """创建团队比赛（team_creator / team_admin；contest_type='team'）；
    编排候选为已发布的全站公开题和本团队已引用题。"""
    summary = await contest_team.create_contest(user, team_id, body)
    return ok(summary)

@router.get("/{team_id}/contests/{contest_id}", response_model=ApiResponse[ContestDetail])
async def get_team_contest(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestDetail]:
    """团队比赛详情（团队上下文统一入口）：成员门 + 归属校验后复用比赛详情装配。"""
    return ok(await contest_team.get_contest_detail(user, team_id, contest_id))

@router.put("/{team_id}/contests/{contest_id}", response_model=ApiResponse[ContestSummary])
async def update_team_contest(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: ContestUpdate,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """编辑团队比赛（team_creator / team_admin）。"""
    summary = await contest_team.update_contest(user, team_id, contest_id, body)
    return ok(summary)

@router.post("/{team_id}/contests/{contest_id}/register", response_model=ApiResponse[None])
async def register_team_contest(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    body: ContestRegistrationIn | None = None,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """团队比赛报名（成员门 + 归属校验后走比赛报名，叠加团队成员校验）。"""
    await contest_team.register_contest(user, team_id, contest_id, body.participant_identifier if body else None)
    return ok(None)


@router.put("/{team_id}/contests/{contest_id}/registration/identifier", response_model=ApiResponse[None])
async def update_registration_identifier(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: RegistrationIdentifierIn,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await contest_team.update_participant_identifier(user, team_id, contest_id, body.participant_identifier)
    return ok(None)


@router.get("/{team_id}/contests/{contest_id}/registrations", response_model=ApiResponse[PaginatedResponse[AdminContestRegistration]])
async def team_registration_roster(
    team_id: uuid.UUID, contest_id: uuid.UUID, contest_team: ContestTeamCasesDep,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = Query(None, max_length=64), user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[AdminContestRegistration]]:
    rows, total = await contest_team.list_registrations(user, team_id, contest_id, page=page, page_size=page_size, keyword=keyword)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get(
    "/{team_id}/contests/{contest_id}/problems",
    response_model=ApiResponse[list[ContestProblemItemOut]],
)
async def list_team_contest_problems(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[list[ContestProblemItemOut]]:
    return ok(await contest_team.list_contest_problems(user, team_id, contest_id))

@router.get(
    "/{team_id}/contests/{contest_id}/problems/search",
    response_model=ApiResponse[PaginatedResponse[ContestProblemItemOut]],
)
async def search_team_contest_problems(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    org_only: bool = Query(default=False),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse]:
    rows, total = await contest_team.search_contest_problems(
        user, team_id, contest_id, keyword=keyword, page=page, page_size=page_size, org_only=org_only
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))

@router.get(
    "/{team_id}/contests/{contest_id}/problems/{problem_id}",
    response_model=ApiResponse[ProblemDetail],
)
async def get_team_contest_problem(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    return ok(await contest_team.get_contest_problem_detail(user, team_id, contest_id, problem_id))

@router.post(
    "/{team_id}/contests/{contest_id}/problems/{problem_id}/run-code",
    response_model=ApiResponse[SelfTestResultOut],
)
async def run_team_contest_problem_code(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    return ok(await contest_team.run_contest_problem_code(user, team_id, contest_id, problem_id, body))


@router.post(
    "/{team_id}/contests/{contest_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_contest_submission(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    contest_team: ContestTeamCasesDep,
    test_only: bool = Query(False),
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    return ok(
        await contest_team.submit_contest_problem(
            user, team_id, contest_id, problem_id, language=body.language, test_only=test_only, code=body.code
        )
    )

@router.get("/{team_id}/contests/{contest_id}/board", response_model=ApiResponse[BoardOut])
async def get_team_contest_board(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    reveal: bool = Query(default=False, description="团队管理角色查看真实榜单（含封榜期成绩）"),
    user: User = Depends(get_current_user),
) -> ApiResponse[BoardOut]:
    return ok(await contest_team.get_contest_board(user, team_id, contest_id, reveal=reveal))

@router.get(
    "/{team_id}/contests/{contest_id}/board/{cell_user_id}/{problem_id}/accepted",
    response_model=ApiResponse[list[ContestSubmissionItem]],
)
async def list_team_contest_cell_accepted(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    cell_user_id: uuid.UUID,
    problem_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[list[ContestSubmissionItem]]:
    return ok(
        await contest_team.list_contest_cell_accepted(
            user, team_id, contest_id, cell_user_id, problem_id
        )
    )

@router.get(
    "/{team_id}/contests/{contest_id}/submissions",
    response_model=ApiResponse[PaginatedResponse[ContestSubmissionItem]],
)
async def list_team_contest_submissions(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    language: str | None = Query(default=None, max_length=32),
    status: str | None = Query(default=None),
    problem_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ContestSubmissionItem]]:
    try:
        status_value = SubmissionStatus(status) if status else None
    except ValueError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await contest_team.list_contest_submissions(
        user, team_id, contest_id, page=page, page_size=page_size,
        keyword=keyword, language=language, status=status_value, problem_id=problem_id,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))

@router.get(
    "/{team_id}/contests/{contest_id}/submissions/{submission_id}",
    response_model=ApiResponse[SubmissionDetailOut],
)
async def get_team_contest_submission(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    submission_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    return ok(
        await contest_team.get_contest_submission(user, team_id, contest_id, submission_id)
    )

@router.post(
    "/{team_id}/contests/{contest_id}/unfreeze", response_model=ApiResponse[ContestSummary]
)
async def unfreeze_team_contest_board(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    return ok(await contest_team.unfreeze_contest(user, team_id, contest_id))

@router.put(
    "/{team_id}/contests/{contest_id}/announcement", response_model=ApiResponse[ContestSummary]
)
async def update_team_contest_announcement(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: AnnouncementUpdate,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    summary = await contest_team.update_contest_announcement(user, team_id, contest_id, body)
    return ok(summary)

@router.post(
    "/{team_id}/contests/{contest_id}/delay-start", response_model=ApiResponse[ContestSummary]
)
async def delay_team_contest_start(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: ContestDelayStart,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """赛前延迟开赛（团队管理角色）：开始 / 结束 / 封榜整体后移，比赛时长不变。"""
    summary = await contest_team.delay_contest_start(user, team_id, contest_id, body)
    return ok(summary)

@router.post(
    "/{team_id}/contests/{contest_id}/extend", response_model=ApiResponse[ContestSummary]
)
async def extend_team_contest(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: ContestExtend,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    summary = await contest_team.extend_contest(user, team_id, contest_id, body)
    return ok(summary)

@router.put(
    "/{team_id}/contests/{contest_id}/freeze-time", response_model=ApiResponse[ContestSummary]
)
async def update_team_contest_freeze_time(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    body: FreezeTimeUpdate,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    return ok(await contest_team.update_contest_freeze_time(user, team_id, contest_id, body))

@router.get(
    "/{team_id}/contests/{contest_id}/scoreboard-show",
    response_model=ApiResponse[ScoreboardShowOut],
)
async def get_team_contest_scoreboard_show(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ScoreboardShowOut]:
    return ok(await contest_team.get_contest_scoreboard_show(user, team_id, contest_id))
