"""比赛路由（docs/contracts.md §9 /contests* 端点，统一前缀 /api/v1）。

比赛上下文统一入口：赛内题目详情与交题经本模块端点（归属 / 窗口校验），
不跨模块直调题库 / 判题端点（docs/frontend.md「路由上下文隔离」规则 4）。
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response

from app.api.deps import (
    ContestServiceDep,
    get_current_user,
    get_optional_user,
)
from app.core.exceptions import APIError
from app.enums import SubmissionStatus
from app.models.user import User
from app.schemas.contest import (
    VirtualCreate,
    VirtualHistoryItem,
    VirtualPreview,
    VirtualState,
    VirtualSummary,
    AnnouncementUpdate,
    BoardOut,
    ContestCreate,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestInviteDestination,
    ContestInviteLink,
    ContestInviteRedeem,
    ContestProblemItemOut,
    ContestSubmissionItem,
    ContestRegistrationIn,
    RegistrationIdentifierIn,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    MyContestItem,
    ScoreboardShowOut,
)
from app.schemas.judge import SelfTestRequest, SelfTestResultOut, SubmissionCreatedResponse, SubmissionDetailOut
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import ProblemSetSubmissionCreate as ContestSubmissionBody
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(prefix="/contests", tags=["contests"])


@router.get("/me/virtual-sessions", response_model=ApiResponse[PaginatedResponse[VirtualHistoryItem]])
async def virtual_history(
    service: ContestServiceDep,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    keyword: str = Query("", max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[VirtualHistoryItem]]:
    rows, total = await service.virtual_history(user, page, size, keyword)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=size))


@router.get("/{cid}/virtual-sessions", response_model=ApiResponse[VirtualPreview])
async def virtual_preview(
    service: ContestServiceDep, cid: uuid.UUID, user: User = Depends(get_current_user),
) -> ApiResponse[VirtualPreview]:
    return ok(await service.virtual_preview(user, cid))


@router.post("/{cid}/virtual-sessions", response_model=ApiResponse[VirtualSummary])
async def start_virtual(
    service: ContestServiceDep,
    cid: uuid.UUID,
    body: VirtualCreate | None = None,
    user: User = Depends(get_current_user),
) -> ApiResponse[VirtualSummary]:
    return ok(await service.start_virtual(user, cid, body.start_time if body else None))


@router.get("/{cid}/virtual-sessions/{sid}", response_model=ApiResponse[VirtualState])
async def virtual_state(
    service: ContestServiceDep,
    cid: uuid.UUID,
    sid: uuid.UUID,
    board: Literal["auto", "room", "history"] = "auto",
    include_records: bool = True,
    include_board: bool = True,
    user: User = Depends(get_current_user),
) -> ApiResponse[VirtualState]:
    return ok(await service.virtual_state(
        user, cid, sid, board, include_records=include_records, include_board=include_board,
    ))


@router.post("/{cid}/virtual-sessions/{sid}/join", response_model=ApiResponse[VirtualSummary])
async def join_virtual(
    service: ContestServiceDep,
    cid: uuid.UUID,
    sid: uuid.UUID,
    user: User = Depends(get_current_user),
) -> ApiResponse[VirtualSummary]:
    return ok(await service.join_virtual(user, cid, sid))


@router.get("/{cid}/virtual-sessions/{sid}/problems/{pid}", response_model=ApiResponse[ProblemDetail])
async def virtual_problem(
    service: ContestServiceDep, cid: uuid.UUID, sid: uuid.UUID, pid: uuid.UUID, user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    return ok(await service.virtual_problem(user, cid, sid, pid))


@router.post("/{cid}/virtual-sessions/{sid}/problems/{pid}/run-code", response_model=ApiResponse[SelfTestResultOut])
async def virtual_run_code(
    service: ContestServiceDep, cid: uuid.UUID, sid: uuid.UUID, pid: uuid.UUID, body: SelfTestRequest, user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    return ok(await service.virtual_run_problem_code(user, cid, sid, pid, body))


@router.post("/{cid}/virtual-sessions/{sid}/problems/{pid}/submissions", response_model=ApiResponse[SubmissionCreatedResponse])
async def virtual_submit(
    service: ContestServiceDep, cid: uuid.UUID, sid: uuid.UUID, pid: uuid.UUID, body: ContestSubmissionBody, user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    return ok(await service.virtual_submit(user, cid, sid, pid, body))


@router.get("/{cid}/virtual-sessions/{sid}/submissions/{record_id}", response_model=ApiResponse[SubmissionDetailOut])
async def virtual_result(
    service: ContestServiceDep, cid: uuid.UUID, sid: uuid.UUID, record_id: uuid.UUID, user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    return ok(await service.virtual_result(user, cid, sid, record_id))


@router.get("", response_model=ApiResponse[PaginatedResponse[ContestSummary]])
async def list_contests(
    service: ContestServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=128),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """比赛中心：公开比赛（可按状态过滤与名称关键字搜索）。"""
    rows, total = await service.list_center(
        page=page, page_size=page_size, status=status, keyword=keyword
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get("/me", response_model=ApiResponse[PaginatedResponse[MyContestItem]])
async def list_my_contests(
    service: ContestServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[MyContestItem]]:
    """我的比赛（我报名的比赛 + 报名状态；可按状态 / 名称关键字筛选）。"""
    rows, total = await service.list_my_contests(
        user, page=page, page_size=page_size, status=status, keyword=keyword
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.post("", response_model=ApiResponse[ContestSummary])
async def create_contest(
    body: ContestCreate,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """创建比赛（admin；团队赛随 teams 模块开放）。"""
    return ok(await service.create(user, body))


@router.get("/{contest_id}", response_model=ApiResponse[ContestDetail])
async def get_contest(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[ContestDetail]:
    """比赛详情（报名状态 / 时间窗口能力位；题目仅在看题窗口内携带）。"""
    return ok(await service.get_detail(contest_id, user))


@router.get("/{contest_id}/submissions", response_model=ApiResponse[PaginatedResponse[ContestSubmissionItem]])
async def list_contest_submissions(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    language: str | None = Query(default=None, max_length=32),
    status: str | None = Query(default=None),
    problem_id: uuid.UUID | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ContestSubmissionItem]]:
    """比赛提交记录（管理角色随时可见，赛后向所有登录用户开放）。

    keyword 模糊匹配提交人昵称；language / status / problem_id 精确过滤。
    """
    try:
        status_value = SubmissionStatus(status) if status else None
    except ValueError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await service.list_submissions(
        user, contest_id, page=page, page_size=page_size,
        keyword=keyword, language=language, status=status_value, problem_id=problem_id,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/{contest_id}/submissions/{submission_id}",
    response_model=ApiResponse[SubmissionDetailOut],
)
async def get_contest_submission(
    contest_id: uuid.UUID,
    submission_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    """比赛提交详情（统一入口）：窗口校验后复用判题详情装配（计分按提交行赛制快照）。"""
    return ok(await service.get_submission_detail(user, contest_id, submission_id))


@router.get(
    "/{contest_id}/board/{cell_user_id}/{problem_id}/accepted",
    response_model=ApiResponse[list[ContestSubmissionItem]],
)
async def list_board_cell_accepted(
    contest_id: uuid.UUID,
    cell_user_id: uuid.UUID,
    problem_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[list[ContestSubmissionItem]]:
    """榜单单格成功提交（赛后开放，随提交记录窗口）：该 (选手, 题目) 比赛内的 AC 提交列表。"""
    items = await service.cell_submissions(user, contest_id, cell_user_id, problem_id)
    return ok(items)


@router.put("/{contest_id}", response_model=ApiResponse[ContestSummary])
async def update_contest(
    contest_id: uuid.UUID, body: ContestUpdate,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """编辑比赛（admin）。"""
    return ok(await service.update(contest_id, user, body))


@router.put("/{contest_id}/invite-link", response_model=ApiResponse[ContestInviteLink])
async def renew_contest_invite(
    contest_id: uuid.UUID,
    response: Response,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestInviteLink]:
    response.headers["Cache-Control"] = "no-store"
    return ok(await service.renew_invite_link(contest_id, user))


@router.delete("/{contest_id}/invite-link", response_model=ApiResponse[None])
async def revoke_contest_invite(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.revoke_invite_link(contest_id, user)
    return ok(None)


@router.post("/{contest_id}/invite-link/redeem", response_model=ApiResponse[ContestInviteDestination])
async def redeem_contest_invite(
    contest_id: uuid.UUID,
    body: ContestInviteRedeem,
    response: Response,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestInviteDestination]:
    response.headers["Cache-Control"] = "no-store"
    return ok(await service.redeem_invite_link(contest_id, user, body.token))


@router.post("/{contest_id}/register", response_model=ApiResponse[None])
async def register_contest(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    body: ContestRegistrationIn | None = None,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """报名（公开比赛；重复 3003，截止 3002）。"""
    await service.register(user, contest_id, body.participant_identifier if body else None)
    return ok(None)


@router.put("/{contest_id}/registration/identifier", response_model=ApiResponse[None])
async def update_registration_identifier(
    contest_id: uuid.UUID,
    body: RegistrationIdentifierIn,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    await service.update_participant_identifier(user, contest_id, body.participant_identifier)
    return ok(None)


@router.get(
    "/{contest_id}/problems",
    response_model=ApiResponse[list[ContestProblemItemOut]],
)
async def list_contest_problems(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[list[ContestProblemItemOut]]:
    """比赛题目列表（赛中报名者可见，赛后所有登录用户可见；letter / 分值随行）。"""
    items = await service.list_problems(user, contest_id)
    return ok(items)


@router.get(
    "/{contest_id}/problems/search",
    response_model=ApiResponse[PaginatedResponse[ContestProblemItemOut]],
)
async def search_contest_problems(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ContestProblemItemOut]]:
    """编排页题目搜索（全站比赛含已发布的全站公开题和私有题），标题模糊。

    仅比赛管理角色可调（require_manage），供编排步骤从题库挑选题目。
    """
    rows, total = await service.search_arrangeable_problems(
        user,
        contest_id=contest_id,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get("/{contest_id}/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_contest_problem(
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """比赛内题目详情（统一入口）：窗口校验后与题库详情装配一致。"""
    return ok(await service.get_problem_detail(user, contest_id, problem_id))


@router.post("/{contest_id}/problems/{problem_id}/run-code", response_model=ApiResponse[SelfTestResultOut])
async def run_contest_problem_code(
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    return ok(await service.run_problem_code(user, contest_id, problem_id, body))


@router.post(
    "/{contest_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_contest_submission(
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ContestSubmissionBody,
    service: ContestServiceDep,
    test_only: bool = Query(False),
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    """比赛交题（统一入口）：窗口校验后落 contest 提交并派发判题。

    判题上下文端口（ContestSubmissionPort / SubmissionDispatchPort）由 deps.py 装配。
    赛后（end_time 之后）自动标记 contest_phase 补题，不计榜单。
    """
    return ok(
        await service.submit_problem(
            user,
            contest_id,
            problem_id,
            language=body.language,
            test_only=test_only, code=body.code,
        )
    )


@router.get("/{contest_id}/board", response_model=ApiResponse[BoardOut])
async def get_contest_board(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    reveal: bool = Query(default=False, description="管理角色查看真实榜单（含封榜期成绩）"),
    user: User = Depends(get_current_user),
) -> ApiResponse[BoardOut]:
    """榜单（封榜时按冻结快照展示；`reveal=true` 管理角色看真实榜）。团队比赛限团队成员。"""
    return ok(await service.board(contest_id, user, reveal=reveal))


@router.post("/{contest_id}/unfreeze", response_model=ApiResponse[ContestSummary])
async def unfreeze_contest_board(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """手动解冻榜单（admin）：从 submissions 权威重算并回填封榜期间结果（仅赛后）。"""
    return ok(await service.unfreeze(user, contest_id))


@router.put("/{contest_id}/announcement", response_model=ApiResponse[ContestSummary])
async def update_contest_announcement(
    contest_id: uuid.UUID,
    body: AnnouncementUpdate,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """更新比赛公告（管理角色；赛时允许，空字符串 = 清空）。"""
    return ok(await service.update_announcement(user, contest_id, body))


@router.post("/{contest_id}/delay-start", response_model=ApiResponse[ContestSummary])
async def delay_contest_start(
    contest_id: uuid.UUID,
    body: ContestDelayStart,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """赛前延迟开赛（管理角色）：开始 / 结束 / 封榜整体后移，比赛时长不变。"""
    return ok(await service.delay_start(user, contest_id, body))


@router.post("/{contest_id}/extend", response_model=ApiResponse[ContestSummary])
async def extend_contest(
    contest_id: uuid.UUID,
    body: ContestExtend,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """赛时延时（管理角色）：仅 running 可用；已结束返回 3002，新结束时间必须晚于当前结束时间。"""
    return ok(await service.extend(user, contest_id, body))


@router.put("/{contest_id}/freeze-time", response_model=ApiResponse[ContestSummary])
async def update_contest_freeze_time(
    contest_id: uuid.UUID,
    body: FreezeTimeUpdate,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ContestSummary]:
    """调整封榜时间（管理角色；未封榜时可改；null = 取消封榜）。"""
    return ok(await service.update_freeze_time(user, contest_id, body))


@router.get("/{contest_id}/scoreboard-show", response_model=ApiResponse[ScoreboardShowOut])
async def get_scoreboard_show(
    contest_id: uuid.UUID,
    service: ContestServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ScoreboardShowOut]:
    """滚榜数据（管理角色专用，只读不解冻）：快照榜 + 最终榜 + 封榜期揭晓序列。"""
    return ok(await service.scoreboard_show(user, contest_id))
