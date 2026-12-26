"""Cloud drafts: authorization through the same problem-entry paths as the editor."""

from uuid import UUID

from sqlalchemy import delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, SYSTEM_UPSTREAM_FAILURE
from app.models.code_draft import UserCodeDraft
from app.models.problem import Problem, language_choices
from app.models.user import User
from app.schemas.code_draft import DraftContext, DraftLanguage, DraftOut

MAX_DRAFTS = 200


class CodeDraftService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        problems,
        personal,
        organizations,
        teams,
        problem_sets,
        team_sets,
        contests,
        team_contests,
        homework,
    ):
        self.db = db
        self.problems = problems
        self.personal = personal
        self.organizations = organizations
        self.teams = teams
        self.problem_sets = problem_sets
        self.team_sets = team_sets
        self.contests = contests
        self.team_contests = team_contests
        self.homework = homework

    async def authorize(
        self, user: User, pid: UUID, language: DraftLanguage, context: DraftContext, invite: str | None
    ) -> None:
        kind = context.context
        if bool(invite) != (kind == "verify-invite"):
            raise APIError(PARAM_FORMAT_INVALID, "草稿上下文参数不合法", 400)
        if kind in {"verify", "verify-invite"}:
            await self.problems.authorize_verify_submission(user, pid, invite)
            problem = await self.db.get(Problem, pid)
            scope = problem.pending_languages or problem.allowed_languages
        else:
            if kind == "problems":
                detail = await self.problems.get_detail_view(pid, user)
            elif kind == "personal":
                detail = await self.personal.get_entered_problem_detail(user, pid)
            elif kind == "orgs":
                detail = await self.organizations.get_problem(user, context.org_id, pid)
            elif kind == "teams":
                detail = await self.teams.get_problem_detail(user, context.team_id, pid)
            elif kind == "problem-sets":
                detail = await self.problem_sets.get_problem_detail(context.set_id, pid, user)
            elif kind == "team-sets":
                detail = await self.team_sets.get_set_problem_detail(user, context.team_id, context.set_id, pid)
            elif kind == "contests":
                detail = await self.contests.get_problem_detail(user, context.contest_id, pid)
            elif kind == "team-contests":
                detail = await self.team_contests.get_contest_problem_detail(
                    user, context.team_id, context.contest_id, pid
                )
            elif kind == "homework":
                detail = await self.homework.problem(user, context.team_id, context.homework_id, pid)
            else:
                raise APIError(PARAM_FORMAT_INVALID, "草稿上下文参数不合法", 400)
            scope = detail.allowed_languages
        if language not in language_choices(scope):
            raise APIError(PARAM_FORMAT_INVALID, "该题目不支持此语言", 400)

    async def get(
        self, user: User, pid: UUID, language: DraftLanguage, context: DraftContext, invite: str | None
    ) -> DraftOut | None:
        await self.authorize(user, pid, language, context, invite)
        row = await self.db.get(UserCodeDraft, (user.id, pid, language))
        return DraftOut.model_validate(row) if row is not None else None

    async def put(
        self,
        user: User,
        pid: UUID,
        language: DraftLanguage,
        code: str,
        context: DraftContext,
        invite: str | None,
        *,
        if_absent: bool = False,
    ) -> DraftOut:
        await self.authorize(user, pid, language, context, invite)
        try:
            # Per-owner lock makes check+insert atomic at the capacity boundary.
            # FOR NO KEY UPDATE permits foreign-key KEY SHARE on this user row.
            await self.db.execute(select(User.id).where(User.id == user.id).with_for_update(key_share=True))
            existing = await self.db.get(UserCodeDraft, (user.id, pid, language))
            if existing is not None and (if_absent or existing.code == code):
                return DraftOut.model_validate(existing)
            if existing is None:
                count = await self.db.scalar(
                    select(func.count()).select_from(UserCodeDraft).where(UserCodeDraft.user_id == user.id)
                )
                if count >= MAX_DRAFTS:
                    # Remove only this owner's least recently modified drafts.
                    # Stable tie-breakers keep selection deterministic; the owner
                    # lock serializes deletion and insertion in one transaction.
                    oldest = (
                        select(UserCodeDraft.problem_id, UserCodeDraft.language)
                        .where(UserCodeDraft.user_id == user.id)
                        .order_by(UserCodeDraft.updated_at, UserCodeDraft.problem_id, UserCodeDraft.language)
                        .limit(count - MAX_DRAFTS + 1)
                    )
                    await self.db.execute(
                        delete(UserCodeDraft).where(
                            UserCodeDraft.user_id == user.id,
                            tuple_(UserCodeDraft.problem_id, UserCodeDraft.language).in_(oldest),
                        )
                    )
            stmt = insert(UserCodeDraft).values(
                user_id=user.id,
                problem_id=pid,
                language=language,
                code=code,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id", "problem_id", "language"],
                set_={"code": stmt.excluded.code, "updated_at": func.clock_timestamp()},
            ).returning(UserCodeDraft.code, UserCodeDraft.updated_at)
            row = (await self.db.execute(stmt)).one()
            await self.db.commit()
            return DraftOut(code=row.code, updated_at=row.updated_at)
        except SQLAlchemyError:
            # asyncpg diagnostics may include data values even with SQLAlchemy
            # parameter hiding. Do not pass a draft DB exception through logs.
            await self.db.rollback()
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "云端代码草稿保存失败", 503) from None
