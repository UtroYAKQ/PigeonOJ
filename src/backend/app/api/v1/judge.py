"""判题路由（docs/contracts.md §10 端点，统一前缀 /api/v1）。

POST /problems/{id}/verify（验题提交）在本模块注册：该端点创建判题提交并派发，
属于判题链路；保持 judge → problems 单向依赖。
POST /problems/{id}/run-code（用户自测）：经网关派发到节点一次性运行，不落库不计分。
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query
from pydantic import ValidationError

from app.access import Action
from app.api.deps import (
    ContestServiceDep,
    ProblemServiceDep,
    SandboxServiceDep,
    SelfTestServiceDep,
    SubmissionServiceDep,
    UserEntryServiceDep,
    get_current_admin,
    get_current_user,
)
from app.core.exceptions import APIError
from app.enums import SubmissionStatus, SubmitType
from app.models.user import User
from app.schemas.judge import (
    ProblemSubmissionItem,
    SandboxHealthOut,
    SelfTestRequest,
    SelfTestResultOut,
    SubmissionCreate,
    SubmissionCreatedResponse,
    SubmissionDetailOut,
    SubmissionStatusOut,
    SubmissionQuery,
    SubmissionSummary,
    VerifyRequest,
)
from app.schemas.problem_set import ProblemSetSubmissionCreate
from app.schemas.problem import VerificationInitOut, VerificationInviteLink
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

router = APIRouter(tags=["judge"])


# ---- 验题提交 ----


@router.post(
    "/problems/{problem_id}/verify",
    response_model=ApiResponse[SubmissionCreatedResponse | VerificationInitOut],
    response_model_exclude_none=True,  # 发起模式无邀请链接时不返回 invite: null
)
async def verify_problem(
    problem_id: uuid.UUID, body: VerifyRequest,
    service: SubmissionServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse | VerificationInitOut]:
    """验题统一入口：携带代码 = 创建验题提交并派发；否则发起验题。"""
    return ok(await service.verify_problem(user, problem_id, body))


@router.get(
    "/problems/{problem_id}/verify/invite",
    response_model=ApiResponse[VerificationInviteLink | None],
)
async def get_verification_invite(
    problem_id: uuid.UUID,
    service: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[VerificationInviteLink | None]:
    """查询题目当前有效的验题邀请链接；无或已失效返回 null。"""
    return ok(await service.get_verification_invite(user, problem_id))


@router.get("/problems/{problem_id}/verify/submissions", response_model=ApiResponse[PaginatedResponse[SubmissionSummary]])
async def list_my_verification_submissions(
    problem_id: uuid.UUID,
    service: SubmissionServiceDep,
    invite_token: str | None = Query(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[SubmissionSummary]]:
    items, total = await service.list_verification_summaries(user, problem_id, invite_token, page, page_size)
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get("/contests/{contest_id}/problems/{problem_id}/my-submissions", response_model=ApiResponse[PaginatedResponse[SubmissionSummary]])
async def list_my_contest_problem_submissions(
    contest_id: uuid.UUID,
    problem_id: uuid.UUID,
    contest_service: ContestServiceDep,
    service: SubmissionServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[SubmissionSummary]]:
    include_pre = await contest_service.authorize_my_problem_submissions(user, contest_id, problem_id)
    items, total = await service.list_contest_summaries(
        user, contest_id, problem_id, page, page_size, include_pre=include_pre,
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


# ---- 提交 ----


@router.post("/users/me/problems/{problem_id}/submissions", response_model=ApiResponse[SubmissionCreatedResponse])
async def submit_personal(
    problem_id: uuid.UUID, body: ProblemSetSubmissionCreate, entry: UserEntryServiceDep,
    service: SubmissionServiceDep, user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    grant = await entry.practice_grant(user, problem_id, Action.SUBMIT)
    return ok(await service.create_and_dispatch(
        user, SubmissionCreate(problem_id=problem_id, language=body.language, code=body.code),
        grant=grant,
    ))


@router.post("/users/me/problems/{problem_id}/run-code", response_model=ApiResponse[SelfTestResultOut])
async def run_personal(
    problem_id: uuid.UUID, body: SelfTestRequest, entry: UserEntryServiceDep,
    service: SelfTestServiceDep, user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    grant = await entry.practice_grant(user, problem_id, Action.RUN)
    order = await service.create_order(user, problem_id, body, grant=grant)
    return ok(await service.run_once(order, user.id))


@router.post("/submissions", response_model=ApiResponse[SubmissionCreatedResponse])
async def create_submission(
    body: SubmissionCreate,
    service: SubmissionServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    return ok(await service.create_and_dispatch(user, body))


@router.get("/submissions", response_model=ApiResponse[PaginatedResponse[SubmissionSummary]])
async def list_submissions(
    service: SubmissionServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    problem_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[SubmissionSummary]]:
    try:
        query = SubmissionQuery(page=page, page_size=page_size, problem_id=problem_id, status=status)
    except ValidationError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await service.list_summaries(user, query)
    return ok(PaginatedResponse(items=items, total=total, page=query.page, page_size=query.page_size))


@router.get("/submissions/{submission_id}/status", response_model=ApiResponse[SubmissionStatusOut])
async def get_submission_status(
    submission_id: uuid.UUID,
    service: SubmissionServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionStatusOut]:
    return ok(SubmissionStatusOut(status=await service.get_status(user.id, submission_id)))


@router.get("/submissions/{submission_id}", response_model=ApiResponse[SubmissionDetailOut])
async def get_submission(
    problems: ProblemServiceDep,
    contests: ContestServiceDep,
    submission_id: uuid.UUID,
    service: SubmissionServiceDep,
    invite_token: str | None = Header(default=None, alias="X-Verification-Invite", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"),
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    return ok(await service.get_detail(user, submission_id, problems, contests=contests, invite_token=invite_token))


@router.get(
    "/problems/{problem_id}/submissions",
    response_model=ApiResponse[PaginatedResponse[ProblemSubmissionItem]],
)
async def list_problem_submissions(
    problem_id: uuid.UUID,
    service: SubmissionServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=64),
    language: str | None = Query(default=None, max_length=32),
    submit_type: str | None = Query(default=None, max_length=32),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[ProblemSubmissionItem]]:
    """题目全员提交（题目管理视角：创建者与管理角色可见，docs/contracts.md §10）。

    keyword 模糊匹配提交人昵称；language / status / submit_type 精确过滤。
    """
    try:
        status_value = SubmissionStatus(status) if status else None
        submit_type_value = SubmitType(submit_type) if submit_type else None
    except ValueError as exc:
        raise APIError.bad_query(exc) from exc
    items, total = await service.list_problem_summaries(
        user, problem_id, status_value, keyword, language, submit_type_value, page, page_size
    )
    return ok(PaginatedResponse(items=items, total=total, page=page, page_size=page_size))


@router.get(
    "/problems/{problem_id}/submissions/{submission_id}",
    response_model=ApiResponse[SubmissionDetailOut],
)
async def get_problem_submission(
    problem_id: uuid.UUID,
    submission_id: uuid.UUID,
    service: SubmissionServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    """题目管理视角的提交详情（统一入口）：管理权限 + 归属校验后复用判题详情装配。"""
    return ok(await service.get_problem_submission_detail(user, problem_id, submission_id))


# ---- 用户自测 ----


@router.post("/problems/{problem_id}/run-code", response_model=ApiResponse[SelfTestResultOut])
async def run_problem_code(
    problem_id: uuid.UUID,
    body: SelfTestRequest,
    service: SelfTestServiceDep,
    problems: ProblemServiceDep,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    """用户自测：代码 + 自定义输入经判题节点一次性运行，仅回传 stdout（docs/contracts.md §10）。"""
    if body.invite_token is not None:
        await problems.authorize_verify_submission(user, problem_id, body.invite_token)
    order = await service.create_order(
        user, problem_id, body, invite_authorized=body.invite_token is not None,
    )
    return ok(await service.run_once(order, user.id))


# ---- 沙箱 ----


@router.get("/sandbox/health", response_model=ApiResponse[SandboxHealthOut])
async def sandbox_health(
    service: SandboxServiceDep, admin: User = Depends(get_current_admin)
) -> ApiResponse[SandboxHealthOut]:
    """沙箱节点健康（admin；docs/contracts.md §10）：在线节点来自网关注册表。"""
    return ok(SandboxHealthOut(nodes=await service.list_nodes()))
