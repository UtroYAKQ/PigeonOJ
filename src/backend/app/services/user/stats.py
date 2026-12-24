"""个人做题统计：汇总、近一年活跃、最近提交、标签与语言分布。

口径：
- 只统计当前用户，排除验题提交（submit_type=verify）
- 日期按 Asia/Shanghai 本地日切分，避免东八区跨日错位
- summary 为历史累计；activity 为近 365 天，供热力图直接消费
- summary 的 active_days 为近 365 天活跃天数（与热力图口径一致）
- 统计结果 Redis 缓存 30s，允许个人中心短暂最终一致；新提交最多延迟 30s 体现
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, distinct, func, select

from app.access import PracticeEligibilityFilter
from app.core.exceptions import APIError, RESOURCE_NOT_FOUND
from app.core.redis import get_redis
from app.enums import SubmissionStatus
from app.repositories.problem_access import practice_predicates
from app.repositories.submission import learning_history
from app.models.contest import ContestRegistration
from app.models.judge import Submission
from app.models.problem import Problem, ProblemTag, ProblemTagRelation, UserProblemBookmark
from app.models.user import User
from app.repositories.follow import VISIBLE_USER_STATUSES
from app.schemas.user import (
    ActivityDayOut,
    LanguageStatOut,
    RecentSubmissionOut,
    TagStatOut,
    UserPublicActivityOut,
    UserPublicSummaryOut,
    UserStatsOut,
    UserStatsSummaryOut,
)
from app.services.ports import ProblemDetailPort
from app.services.user.constants import logger

_STATS_LOCAL_ZONE = "Asia/Shanghai"
_ACTIVITY_DAYS = 365
_TAG_LIMIT = 8
_STATS_CACHE_TTL_SECONDS = 30


def stats_cache_key(user_id: uuid.UUID) -> str:
    """个人统计缓存 key（提交后最多容忍 30s 旧值）。"""
    return f"user:stats:{user_id}"


class UserStatsCases:
    async def get_stats(self, user: User, problems: ProblemDetailPort) -> UserStatsOut:
        stats = await self._cached_stats(user)
        criteria = await problems.practice_filter(user)
        stats.summary.bookmark_count = (
            await self.db.execute(
                select(func.count())
                .select_from(UserProblemBookmark)
                .where(UserProblemBookmark.user_id == user.id)
            )
        ).scalar() or 0

        stats.tag_stats = await self._visible_tags(user, criteria)
        return stats

    async def _visible_tags(self, user: User, criteria: PracticeEligibilityFilter) -> list[TagStatOut]:
        # Collapse repeated submissions before joining tags and applying current
        # authorization. An accepted result on any eligible learning attempt is enough.
        attempts = (
            select(
                Submission.problem_id,
                func.bool_or(Submission.status == SubmissionStatus.ACCEPTED).label("solved"),
            )
            .where(*learning_history(user.id))
            .group_by(Submission.problem_id)
        ).subquery()
        attempted_count = func.count()
        solved_count = func.count().filter(attempts.c.solved)
        tag_rows = (
            await self.db.execute(
                select(
                    ProblemTag.name,
                    ProblemTag.color,
                    attempted_count.label("attempted"),
                    solved_count.label("solved"),
                )
                .select_from(attempts)
                .join(
                    ProblemTagRelation,
                    ProblemTagRelation.problem_id == attempts.c.problem_id,
                )
                .join(ProblemTag, ProblemTag.id == ProblemTagRelation.tag_id)
                .join(Problem, Problem.id == attempts.c.problem_id)
                .where(practice_predicates(criteria).eligible)
                .group_by(ProblemTag.id, ProblemTag.name, ProblemTag.color)
                .order_by(attempted_count.desc())
                .limit(_TAG_LIMIT)
            )
        ).all()

        return [
            TagStatOut(
                tag=row[0],
                color=row[1],
                attempted=int(row[2]),
                solved=int(row[3]),
            )
            for row in tag_rows
        ]

    async def _cached_stats(self, user: User) -> UserStatsOut:
        cache_key = stats_cache_key(user.id)
        try:
            raw = await get_redis().get(cache_key)
            if raw:
                try:
                    return UserStatsOut.model_validate_json(raw)
                except Exception:  # noqa: BLE001 - 缓存损坏时回源，不阻断页面
                    logger.warning("个人统计缓存载荷损坏，回源重算 key=%s", cache_key)
        except Exception:  # noqa: BLE001 - Redis 不可用时直接回源
            logger.warning("个人统计缓存读取失败，回源重算 key=%s", cache_key)

        result = await self._compute_stats(user)
        try:
            await get_redis().set(
                cache_key, result.model_dump_json(), ex=_STATS_CACHE_TTL_SECONDS
            )
        except Exception:  # noqa: BLE001 - 缓存写失败不影响结果
            logger.warning("个人统计缓存写入失败 key=%s", cache_key)
        return result

    async def _compute_stats(self, user: User) -> UserStatsOut:
        base = learning_history(user.id)
        accepted_cond = Submission.status == SubmissionStatus.ACCEPTED

        # 汇总一次聚合：总提交 / AC 提交 / AC 题目数
        total, accepted, solved = (
            await self.db.execute(
                select(
                    func.count(),
                    func.count().filter(accepted_cond),
                    func.count(
                        distinct(case((accepted_cond, Submission.problem_id), else_=None))
                    ),
                ).where(*base)
            )
        ).one()

        local_date = func.date(func.timezone(_STATS_LOCAL_ZONE, Submission.created_at))
        cutoff = datetime.now(timezone.utc) - timedelta(days=_ACTIVITY_DAYS)
        rows = (
            await self.db.execute(
                select(
                    local_date.label("day"),
                    func.count(),
                    func.count().filter(accepted_cond),
                )
                .where(*base, Submission.created_at >= cutoff)
                .group_by(local_date)
                .order_by(local_date)
            )
        ).all()

        contest_count = (
            await self.db.execute(
                select(func.count(distinct(ContestRegistration.contest_id))).where(
                    ContestRegistration.user_id == user.id
                )
            )
        ).scalar() or 0

        language_rows = (
            await self.db.execute(
                select(Submission.language, func.count())
                .where(*base)
                .group_by(Submission.language)
                .order_by(func.count().desc())
            )
        ).all()

        activity = [
            ActivityDayOut(
                date=row[0].isoformat(), submissions=int(row[1]), accepted=int(row[2])
            )
            for row in rows
        ]
        total = int(total)
        accepted = int(accepted)
        return UserStatsOut(
            summary=UserStatsSummaryOut(
                solved_problems=int(solved),
                total_submissions=total,
                accepted_submissions=accepted,
                pass_rate=round(accepted / total * 100, 1) if total else 0.0,
                active_days=sum(1 for day in activity if day.submissions > 0),
                bookmark_count=0,
                contest_count=int(contest_count),
            ),
            activity=activity,
            tag_stats=[],
            language_stats=[
                LanguageStatOut(language=row[0], count=int(row[1]))
                for row in language_rows
            ],
        )

    async def get_public_activity(self, user_id: uuid.UUID) -> UserPublicActivityOut:
        """对外主页题海星图：仅每日提交 / 通过的聚合计数与精简汇总。

        只读聚合，不含提交内容 / 题目 / 代码；目标不可见 → 404。
        """
        target = await self.users.get_by_id(user_id)
        if target is None or target.status not in VISIBLE_USER_STATUSES:
            raise APIError(RESOURCE_NOT_FOUND, "用户不存在", 404)

        accepted_cond = Submission.status == SubmissionStatus.ACCEPTED
        base = learning_history(target.id)
        total, accepted, solved = (
            await self.db.execute(
                select(
                    func.count(),
                    func.count().filter(accepted_cond),
                    func.count(
                        distinct(case((accepted_cond, Submission.problem_id), else_=None))
                    ),
                ).where(*base)
            )
        ).one()

        local_date = func.date(func.timezone(_STATS_LOCAL_ZONE, Submission.created_at))
        cutoff = datetime.now(timezone.utc) - timedelta(days=_ACTIVITY_DAYS)
        rows = (
            await self.db.execute(
                select(
                    local_date.label("day"),
                    func.count(),
                    func.count().filter(accepted_cond),
                )
                .where(*base, Submission.created_at >= cutoff)
                .group_by(local_date)
                .order_by(local_date)
            )
        ).all()
        activity = [
            ActivityDayOut(
                date=row[0].isoformat(), submissions=int(row[1]), accepted=int(row[2])
            )
            for row in rows
        ]
        total = int(total)
        accepted = int(accepted)
        return UserPublicActivityOut(
            summary=UserPublicSummaryOut(
                solved_problems=int(solved),
                total_submissions=total,
                accepted_submissions=accepted,
                pass_rate=round(accepted / total * 100, 1) if total else 0.0,
                active_days=sum(1 for day in activity if day.submissions > 0),
            ),
            activity=activity,
        )


class UserSubmissionCases:
    async def list_my_submissions(
        self, user: User, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[RecentSubmissionOut], int]:
        """本人最近提交分页（排除验题），带题目标题。"""
        base = learning_history(user.id)
        total = (
            await self.db.execute(select(func.count()).where(*base))
        ).scalar() or 0
        rows = (
            await self.db.execute(
                select(
                    Submission.id,
                    Submission.problem_id,
                    Problem.title,
                    Submission.status,
                    Submission.language,
                    Submission.context_type, Submission.submit_type, Submission.contest_phase,
                    Submission.created_at,
                )
                .join(Problem, Problem.id == Submission.problem_id)
                .where(*base)
                .order_by(Submission.created_at.desc(), Submission.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        routes = await self._require_problem_detail().practice_routes(user, {row.problem_id for row in rows})
        return [
            RecentSubmissionOut(
                locked=row.problem_id not in routes,
                id=str(row.id),
                problem_id=str(row.problem_id),
                problem_title=row.title if row.problem_id in routes else None,
                context_type=row.context_type, submit_type=row.submit_type, contest_phase=row.contest_phase,
                status=row.status,
                language=row.language,
                created_at=row.created_at.isoformat(),
            )
            for row in rows
        ], int(total)