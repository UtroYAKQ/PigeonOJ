"""团队路由（docs/contracts.md §6 /teams* 端点，统一前缀 /api/v1）。

团队角色经 user_roles（scope='team'）应用层判定；路由仅做 HTTP 装配，
权限 / 状态校验收敛在 TeamService 与各域 team_cases。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.api.deps import (
    get_current_user,
    get_optional_user,
    TeamServiceDep,
    ProblemTeamCasesDep,
    SetTeamCasesDep,
    ContestTeamCasesDep,
)
from app.core.exceptions import AUTH_NOT_LOGGED_IN, APIError
from app.enums import SubmissionStatus
from app.models.user import User
from app.schemas.judge import (
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreatedResponse,
    SubmissionDetailOut,
)
from app.schemas.problem import ProblemDetail, ProblemUpdate
from app.schemas.problem_set import (
    ProblemSetDetail,
    ProblemSetItemsUpdate,
    ProblemSetSubmissionCreate,
)
from app.schemas.team import (
    TeamAdminFlag,
    TeamApplicationOut,
    TeamApplicationReview,
    TeamApplicationSubmit,
    TeamContestCreate,
    TeamDetail,
    TeamInviteCreated,
    TeamInviteResolved,
    TeamMemberNote,
    TeamMemberOut,
    TeamProblemReferenceBatch,
    TeamProblemReferenceBatchResult,
    TeamProblemReferenceCreate,
    TeamProblemSetCreate,
    TeamSummary,
    TeamUpdate,
)
from app.schemas.contest import (
    AnnouncementUpdate,
    BoardOut,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestSubmissionItem,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    ScoreboardShowOut,
)
from app.schemas.problem import TeamProblemSummary
from app.schemas.problem_set import ProblemSetSummary
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(prefix="/teams", tags=["teams"])


@router.get("", response_model=ApiResponse[PaginatedResponse[TeamSummary]])
async def list_teams(
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    mine: bool = Query(default=False),
    user: User | None = Depends(get_optional_user),
) -> ApiResponse[PaginatedResponse[TeamSummary]]:
    """团队中心列表：默认仅公开在册团队（匿名可看）；mine=true 为「我的团队」
    勾选（须登录，匿名 401），返回本人在册的团队（公开 + 私有）。
    团队创建已收敛到组织端点 POST /orgs/{org_id}/teams（docs/contracts.md §5）。"""
    if mine and user is None:
        raise APIError(AUTH_NOT_LOGGED_IN, "查看我的团队需要登录", 401)
    items, total = await service.list_public_teams(
        user, page, page_size, keyword, mine=mine
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/invites/{token}", response_model=ApiResponse[TeamInviteResolved])
async def resolve_invite(token: str, service: TeamServiceDep) -> ApiResponse[TeamInviteResolved]:
    """解析邀请链接（public）：返回团队与有效期（落地页展示用）。"""
    return ok(await service.resolve_invite(token))


@router.get("/mine", response_model=ApiResponse[PaginatedResponse[TeamSummary]])
async def list_my_teams(
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamSummary]]:
    """我的团队列表（在册成员，创建时间倒序；keyword 模糊匹配团队名称）。"""
    items, total = await service.list_my_teams(user, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/{team_id}", response_model=ApiResponse[TeamDetail])
async def get_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamDetail]:
    """团队详情（成员可见）。"""
    return ok(await service.get_detail(user, team_id))


@router.put("/{team_id}", response_model=ApiResponse[TeamDetail])
async def update_team(
    team_id: uuid.UUID,
    body: TeamUpdate,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamDetail]:
    """编辑团队信息（team_creator / team_admin；缺省不动）。"""
    detail = await service.update(user, team_id, body)
    return ok(detail)


@router.get("/{team_id}/members", response_model=ApiResponse[PaginatedResponse[TeamMemberOut]])
async def list_members(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=64),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamMemberOut]]:
    """成员列表（team 角色可查；带创建者 / 管理员标记；keyword 模糊昵称）。"""
    items, total = await service.list_members(user, team_id, status, page, page_size, keyword)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/{team_id}/invites", response_model=ApiResponse[TeamInviteCreated])
async def create_invite(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamInviteCreated]:
    """生成邀请链接（team_creator / team_admin；写 Redis，TTL 取配置）。"""
    return ok(await service.create_invite(user, team_id))


@router.post("/{team_id}/applications", response_model=ApiResponse[None])
async def submit_application(
    team_id: uuid.UUID,
    body: TeamApplicationSubmit,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """提交加入申请（已入队或已有 pending 申请返回 3003；邀请链接经校验记录来源）。"""
    await service.submit_application(user, team_id, body)
    return ok(None)


@router.get(
    "/{team_id}/applications", response_model=ApiResponse[PaginatedResponse[TeamApplicationOut]]
)
async def list_applications(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamApplicationOut]]:
    """申请列表（team_creator / team_admin；status 缺省 = pending）。"""
    items, total = await service.list_applications(user, team_id, status, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/{team_id}/applications/{application_id}/review", response_model=ApiResponse[None])
async def review_application(
    team_id: uuid.UUID,
    application_id: uuid.UUID,
    body: TeamApplicationReview,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """审批加入申请（通过写在册成员 + team_member 授权；拒绝仅记录状态）。"""
    await service.review_application(user, team_id, application_id, body)
    return ok(None)


@router.put("/{team_id}/members/{user_id}/admin", response_model=ApiResponse[None])
async def set_member_admin(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    body: TeamAdminFlag,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """分配 / 取消团队管理员（创建者或站点 admin 兜底；分配即写授权，取消即删除）。

    方法与组织端点 PUT /orgs/{id}/members/{uid}/admin 对齐（幂等置位语义用 PUT）。
    """
    await service.set_admin(user, team_id, user_id, body)
    return ok(None)


@router.put("/{team_id}/members/{user_id}/note", response_model=ApiResponse[None])
async def set_member_note(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    body: TeamMemberNote,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """设置成员备注（本人可备注自己；团队创建者 / 管理员可备注任意成员；空串 = 清除）。"""
    await service.set_member_note(user, team_id, user_id, body)
    return ok(None)


@router.delete("/{team_id}/members/{user_id}", response_model=ApiResponse[None])
async def kick_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """踢出成员（team_creator / team_admin；清理成员状态与团队授权）。"""
    await service.kick(user, team_id, user_id)
    return ok(None)


@router.post("/{team_id}/exit", response_model=ApiResponse[None])
async def exit_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """主动退出（成员本人；创建者不可退出，只能解散）。"""
    await service.exit(user, team_id)
    return ok(None)


@router.delete("/{team_id}", response_model=ApiResponse[None])
async def disband_team(
    team_id: uuid.UUID,
    service: TeamServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """解散团队（软解散，仅创建者；清理全部团队授权与成员状态）。"""
    await service.disband(user, team_id)
    return ok(None)


# ==================== 团队空间（docs/contracts.md §6.4） ====================
# 注意：/problems/references、/problems/arrangeable 等静态段路由必须先于
# /problems/{problem_id} 注册（FastAPI 按注册顺序匹配，UUID 路径参数会吞掉静态段）。


@router.get(
    "/{team_id}/problems", response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]]
)
async def list_team_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队题库列表：成员见已发布（引用即授权，团队侧只读）；
    草稿 / 归档不在团队空间返回；支持 keyword / status 过滤。"""
    items, total = await problem_team.list_problems(
        user, team_id, keyword=keyword, status=status, visibility=visibility,
        page=page, page_size=page_size,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post(
    "/{team_id}/problems/references", response_model=ApiResponse[TeamProblemSummary]
)
async def reference_team_problem(
    team_id: uuid.UUID,
    body: TeamProblemReferenceCreate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemSummary]:
    """引用题目进入团队题库（team_creator / team_admin）：来源 = 本组织组织题库
    ∪ 全站公开题，薄引用壳行（单向，无移出通道；docs/contracts.md §6 / orgs.md）。"""
    item = await problem_team.reference_problem(user, team_id, body)
    return ok(item)


@router.post(
    "/{team_id}/problems/references/batch",
    response_model=ApiResponse[TeamProblemReferenceBatchResult],
)
async def reference_team_problems_batch(
    team_id: uuid.UUID,
    body: TeamProblemReferenceBatch,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemReferenceBatchResult]:
    """批量引用题目（team_creator / team_admin，一次 ≤50 题）：
    逐题校验、部分成功照常落库，失败项随响应返回。"""
    return ok(await problem_team.reference_problems(user, team_id, body))


@router.get(
    "/{team_id}/problems/arrangeable",
    response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]],
)
async def search_team_arrangeable_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队编排候选搜索（team_creator / team_admin）：已发布且
    （本团队题目 ∪ 全站公开 ∪ 本人私有）；团队题单编排挑题用。"""
    rows, total = await problem_team.list_arrangeable_problems(
        user, team_id, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.get(
    "/{team_id}/problems/referenceable",
    response_model=ApiResponse[PaginatedResponse[TeamProblemSummary]],
)
async def search_team_referenceable_problems(
    team_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[TeamProblemSummary]]:
    """团队题目引用候选搜索（team_creator / team_admin）：已发布 + 非团队题 +
    （本组织组织题 ∪ 全站公开）+ 未被该团队引用过（同团队同源仅一份快照）；引用页列表用。"""
    rows, total = await problem_team.list_referenceable_problems(
        user, team_id, keyword=keyword, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.put(
    "/{team_id}/problems/{problem_id}/statement",
    response_model=ApiResponse[TeamProblemSummary],
)
async def update_team_problem_statement(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemUpdate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[TeamProblemSummary]:
    """团队题只读：旧题面编辑端点保留兼容，写入统一返回 2003。"""
    item = await problem_team.update_team_problem_statement(user, team_id, problem_id, body)
    return ok(item)


@router.get("/{team_id}/problems/{problem_id}", response_model=ApiResponse[ProblemDetail])
async def get_team_problem(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """团队题库内题目详情（统一入口）：团队可见 + 归属校验后复用题库详情装配。"""
    return ok(await problem_team.get_problem_detail(user, team_id, problem_id))


@router.post(
    "/{team_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_problem_submission(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    """团队题库内交题（统一入口）：团队门控通过后走统一判题链路（submit_type='practice'）。"""
    return ok(
        await problem_team.create_problem_submission(
            user, team_id, problem_id, language=body.language, code=body.code
        )
    )


@router.post(
    "/{team_id}/problems/{problem_id}/run-code",
    response_model=ApiResponse[SelfTestResultOut],
)
async def run_team_problem_code(
    team_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    problem_team: ProblemTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    """团队题库内用户自测：团队门控通过后豁免题库可见性，经网关派发一次性运行。"""
    return ok(await problem_team.run_problem_code(user, team_id, problem_id, body))


@router.get(
    "/{team_id}/problem-sets", response_model=ApiResponse[PaginatedResponse[ProblemSetSummary]]
)
async def list_team_problem_sets(
    team_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ProblemSetSummary]]:
    """团队题单列表：默认仅未下线；status 显式传入时按值过滤（团队管理视图）。"""
    items, total = await set_team.list_problem_sets(
        user, team_id, keyword=keyword, status=status, page=page, page_size=page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.post("/{team_id}/problem-sets", response_model=ApiResponse[ProblemSetSummary])
async def create_team_problem_set(
    team_id: uuid.UUID,
    body: TeamProblemSetCreate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """创建团队题单（team_creator / team_admin；team_id 由路径给定；团队题单恒 team_visible）。"""
    summary = await set_team.create_problem_set(user, team_id, body)
    return ok(summary)


@router.put("/{team_id}/problem-sets/{set_id}/items", response_model=ApiResponse[None])
async def replace_team_problem_set_items(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    body: ProblemSetItemsUpdate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """编排团队题单（team_creator / team_admin）：候选 = 已发布且
    （本团队题目 ∪ 全站公开）；同一题单内不得重复。"""
    await set_team.replace_set_items(user, team_id, set_id, body.items)
    return ok(None)


@router.post("/{team_id}/problem-sets/{set_id}/archive", response_model=ApiResponse[ProblemSetSummary])
async def archive_team_problem_set(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetSummary]:
    """下线团队题单（team_creator / team_admin；不做物理删除）。"""
    summary = await set_team.archive_problem_set(user, team_id, set_id)
    return ok(summary)


# ---- 团队题单上下文（限界上下文：详情 / 题目 / 交题 / 自测走团队端点，不走题单统一入口） ----


@router.get(
    "/{team_id}/problem-sets/{set_id}", response_model=ApiResponse[ProblemSetDetail]
)
async def get_team_problem_set(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemSetDetail]:
    """团队题单详情（团队上下文统一入口）：成员门 + 归属校验后复用题单详情装配。"""
    return ok(await set_team.get_set_detail(user, team_id, set_id))


@router.get(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}",
    response_model=ApiResponse[ProblemDetail],
)
async def get_team_set_problem(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    """团队题单内题目详情（团队上下文统一入口）：归属校验后复用题库详情装配。"""
    return ok(await set_team.get_set_problem_detail(user, team_id, set_id, problem_id))


@router.post(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_set_submission(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    """团队题单内交题（团队上下文统一入口）：门控通过后走统一判题链路。"""
    return ok(
        await set_team.create_set_submission(
            user, team_id, set_id, problem_id, language=body.language, code=body.code
        )
    )


@router.post(
    "/{team_id}/problem-sets/{set_id}/problems/{problem_id}/run-code",
    response_model=ApiResponse[SelfTestResultOut],
)
async def run_team_set_problem_code(
    team_id: uuid.UUID,
    set_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    set_team: SetTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    """团队题单内用户自测：门控复用题目详情端点，豁免题库可见性后经网关派发。"""
    return ok(await set_team.run_set_problem_code(user, team_id, set_id, problem_id, body))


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
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ContestSummary]]:
    """团队比赛列表：本团队全部状态比赛（成员可见）。"""
    items, total = await contest_team.list_contests(
        user, team_id, keyword=keyword, status=status, page=page, page_size=page_size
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
    编排候选在公开比赛规则之上放开本团队题目。"""
    summary = await contest_team.create_contest(user, team_id, body)
    return ok(summary)


# ---- 团队比赛上下文（限界上下文：详情 / 报名 / 题目 / 交题 / 榜单 / 提交走团队端点） ----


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
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    """团队比赛报名（成员门 + 归属校验后走比赛报名，叠加团队成员校验）。"""
    await contest_team.register_contest(user, team_id, contest_id)
    return ok(None)


@router.get("/{team_id}/contests/{contest_id}/problems", response_model=ApiResponse[list])
async def list_team_contest_problems(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[list]:
    return ok(await contest_team.list_contest_problems(user, team_id, contest_id))


@router.get(
    "/{team_id}/contests/{contest_id}/problems/search",
    response_model=ApiResponse[PaginatedResponse],
)
async def search_team_contest_problems(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    contest_team: ContestTeamCasesDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str | None = Query(default=None, max_length=128),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse]:
    rows, total = await contest_team.search_contest_problems(
        user, team_id, contest_id, keyword=keyword, page=page, page_size=page_size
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
    "/{team_id}/contests/{contest_id}/problems/{problem_id}/submissions",
    response_model=ApiResponse[SubmissionCreatedResponse],
)
async def create_team_contest_submission(
    team_id: uuid.UUID,
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    body: ProblemSetSubmissionCreate,
    contest_team: ContestTeamCasesDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    return ok(
        await contest_team.submit_contest_problem(
            user, team_id, contest_id, problem_id, language=body.language, code=body.code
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
