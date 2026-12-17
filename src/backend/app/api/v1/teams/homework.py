"""团队作业。"""
from uuid import UUID

from fastapi import Depends, Query

from app.api.deps import HomeworkCasesDep, get_current_user
from app.api.v1.teams import router
from app.models.user import User
from app.schemas.homework import (
    HomeworkAttempt, HomeworkCreate, HomeworkDetail, HomeworkFeedback, HomeworkSummary,
)
from app.schemas.judge import SelfTestRequest, SelfTestResultOut, SubmissionCreatedResponse, SubmissionDetailOut
from app.schemas.problem import ProblemDetail
from app.schemas.problem_set import ProblemSetSubmissionCreate
from app.utils.pagination import PaginatedResponse
from app.utils.response import ApiResponse, ok

ROOT = "/{team_id}/homeworks"
TASK = ROOT + "/{homework_id}"
PROBLEM = TASK + "/problems/{problem_id}"
MEMBER = TASK + "/members/{uid}"


@router.get(ROOT)
async def homework_list_tasks(
    service: HomeworkCasesDep, team_id: UUID,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[HomeworkSummary]]:
    rows, total = await service.list_tasks(user, team_id, page, page_size)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.post(ROOT)
async def homework_create(
    service: HomeworkCasesDep, team_id: UUID, body: HomeworkCreate,
    user: User = Depends(get_current_user),
) -> ApiResponse[HomeworkSummary]:
    return ok(await service.create(user, team_id, body))


@router.get(TASK)
async def homework_detail(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID,
    user: User = Depends(get_current_user),
) -> ApiResponse[HomeworkDetail]:
    return ok(await service.detail(user, team_id, homework_id))


@router.get(PROBLEM)
async def homework_problem(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, problem_id: UUID,
    user: User = Depends(get_current_user),
) -> ApiResponse[ProblemDetail]:
    return ok(await service.problem(user, team_id, homework_id, problem_id))


@router.post(PROBLEM + "/run-code")
async def homework_run(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, problem_id: UUID, body: SelfTestRequest,
    user: User = Depends(get_current_user),
) -> ApiResponse[SelfTestResultOut]:
    return ok(await service.run(user, team_id, homework_id, problem_id, body))


@router.post(PROBLEM + "/submissions")
async def homework_submit(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, problem_id: UUID, body: ProblemSetSubmissionCreate,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionCreatedResponse]:
    return ok(await service.submit(user, team_id, homework_id, problem_id, body))


@router.get(MEMBER + "/submissions")
async def homework_attempts(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, uid: UUID,
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
) -> ApiResponse[PaginatedResponse[HomeworkAttempt]]:
    rows, total = await service.attempts(user, team_id, homework_id, uid, page, page_size)
    return ok(PaginatedResponse(items=rows, total=total, page=page, page_size=page_size))


@router.put(MEMBER + "/feedback")
async def homework_feedback(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, uid: UUID, body: HomeworkFeedback,
    user: User = Depends(get_current_user),
) -> ApiResponse[None]:
    return ok(await service.feedback(user, team_id, homework_id, uid, body))


@router.get(TASK + "/submissions/{sid}")
async def homework_submission(
    service: HomeworkCasesDep, team_id: UUID, homework_id: UUID, sid: UUID,
    user: User = Depends(get_current_user),
) -> ApiResponse[SubmissionDetailOut]:
    return ok(await service.submission(user, team_id, homework_id, sid))
