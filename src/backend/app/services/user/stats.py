"""个人做题统计：汇总、近一年活跃、最近提交、标签与语言分布。

口径：
- 只统计当前用户，排除验题提交（submit_type=verify）
- 日期按 Asia/Shanghai 本地日切分，避免东八区跨日错位
- 汇总为历史累计；activity 为近 365 天，供热力图直接消费
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import case, distinct, func, select

from app.enums import SubmissionStatus, SubmitType
from app.models.contest import ContestRegistration
from app.models.judge import Submission
from app.models.problem import Problem, ProblemTag, ProblemTagRelation, UserProblemBookmark
from app.models.user import User
from app.schemas.user import (
    ActivityDayOut,
    LanguageStatOut,
    RecentSubmissionOut,
    TagStatOut,
    UserStatsOut,
    UserStatsSummaryOut,
)

_STATS_LOCAL_ZONE = "Asia/Shanghai"
_ACTIVITY_DAYS = 365

_TAG_LIMIT = 8


class UserStatsCases:
    async def get_stats(self, user: User) -> UserStatsOut:
        base = (
            Submission.user_id == user.id,
            Submission.submit_type != SubmitType.VERIFY,
        )
        accepted_cond = Submission.status == SubmissionStatus.ACCEPTED

        total, accepted = (
            await self.db.execute(
                select(
                    func.count(),
                    func.count().filter(accepted_cond),
                ).where(*base)
            )
        ).one()

        solved = (
            await self.db.execute(
                select(func.count(distinct(Submission.problem_id))).where(
                    *base, accepted_cond
                )
            )
        ).scalar() or 0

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

        bookmark_count = (
            await self.db.execute(
                select(func.count())
                .select_from(UserProblemBookmark)
                .where(UserProblemBookmark.user_id == user.id)
            )
        ).scalar() or 0

        contest_count = (
            await self.db.execute(
                select(func.count(distinct(ContestRegistration.contest_id))).where(
                    ContestRegistration.user_id == user.id
                )
            )
        ).scalar() or 0


        attempted_count = func.count(distinct(Submission.problem_id))
        solved_count = func.count(
            distinct(case((accepted_cond, Submission.problem_id), else_=None))
        )
        tag_rows = (
            await self.db.execute(
                select(
                    ProblemTag.name,
                    ProblemTag.color,
                    attempted_count.label("attempted"),
                    solved_count.label("solved"),
                )
                .select_from(Submission)
                .join(ProblemTagRelation, ProblemTagRelation.problem_id == Submission.problem_id)
                .join(ProblemTag, ProblemTag.id == ProblemTagRelation.tag_id)
                .where(*base)
                .group_by(ProblemTag.id, ProblemTag.name, ProblemTag.color)
                .order_by(attempted_count.desc())
                .limit(_TAG_LIMIT)
            )
        ).all()

        language_rows = (
            await self.db.execute(
                select(Submission.language, func.count())
                .where(*base)
                .group_by(Submission.language)
                .order_by(func.count().desc())
            )
        ).all()

        activity = [
            ActivityDayOut(date=row[0].isoformat(), submissions=int(row[1]), accepted=int(row[2]))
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
                bookmark_count=int(bookmark_count),
                contest_count=int(contest_count),
            ),
            activity=activity,

            tag_stats=[
                TagStatOut(
                    tag=row[0],
                    color=row[1],
                    attempted=int(row[2]),
                    solved=int(row[3]),
                )
                for row in tag_rows
            ],
            language_stats=[
                LanguageStatOut(language=row[0], count=int(row[1])) for row in language_rows
            ],
        )
    async def list_my_submissions(
        self, user: User, *, page: int = 1, page_size: int = 20
    ) -> tuple[list[RecentSubmissionOut], int]:
        """本人最近提交分页（排除验题），带题目标题。"""
        base = (
            Submission.user_id == user.id,
            Submission.submit_type != SubmitType.VERIFY,
        )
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
                    Submission.created_at,
                )
                .join(Problem, Problem.id == Submission.problem_id)
                .where(*base)
                .order_by(Submission.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return [
            RecentSubmissionOut(
                id=str(row[0]),
                problem_id=str(row[1]),
                problem_title=row[2],
                status=row[3],
                language=row[4],
                created_at=row[5].isoformat(),

            )
            for row in rows
        ], int(total)