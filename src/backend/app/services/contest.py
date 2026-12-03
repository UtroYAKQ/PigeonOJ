"""比赛域服务：建赛编排、报名、赛内访问窗口、ACM/IOI 计分与封榜解冻。

时间语义：全部使用 UTC aware datetime（TIMESTAMPTZ 列；naive 输入按 UTC 归一）。
封榜按时间自动触发；解冻必须由 admin 手动执行，解冻时从 submissions
权威重算榜单回填封榜期间结果（docs/contracts.md §9 第 5 条修订版）。
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Protocol

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependency import get_user_role_codes, is_admin
from app.core.exceptions import APIError, AUTH_FORBIDDEN, PARAM_FORMAT_INVALID, RESOURCE_DUPLICATE, RESOURCE_NOT_FOUND, RESOURCE_STATE_CONFLICT
from app.core.redis import RANK_CONTEST_KEY_PREFIX, get_redis
from app.enums import (
    ContestStatus,
    ContestType,
    ProblemVisibility,
    RegistrationStatus,
    RoleCode,
    RoleLevel,
    RuleType,
    SubmissionContextType,
    SubmissionStatus,
    SubmitType,
)
from app.services.access import Action, Scope
from app.services.access.policies.contest import ContestAccessPolicy
from app.models.contest import Contest, ContestProblem, ContestRanking, ContestRegistration
from app.models.judge import Submission
from app.models.problem import Problem
from app.models.user import User
from app.repositories.contest import (
    ContestRankingRepository,
    ContestRepository,
    ContestSubmissionQueryRepository,
    ContestSubmissionRow,
)
from app.schemas.contest import (
    AnnouncementUpdate,
    BoardCell,
    BoardOut,
    BoardRow,
    ContestCreate,
    ContestDelayStart,
    ContestDetail,
    ContestExtend,
    ContestProblemItemOut,
    ContestSubmissionItem,
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
    MyContestItem,
    RevealStep,
    ScoreboardShowOut,
)
from app.schemas.judge import SubmissionCreatedResponse
from app.schemas.problem import ProblemDetail
from app.services.ports import (
    ProblemDetailPort,
    SubmissionDetailPort,
    SubmissionDispatcher,
    TeamRolePort,
)
from app.services.problem import to_problem_detail
from app.services.system_config import ConfigService
from app.utils.datetime import ensure_utc as _aware, utcnow as _now

# 全站比赛管理角色（docs/contracts.md §9：公开比赛由 admin 创建管理；tutor 已下线）
CONTEST_MANAGER_ROLES: set[str] = {RoleCode.ADMIN}
# 赛时仍可编辑的字段（赛时工具端点承载；PUT 守卫 = ContestUpdate 全部字段 - 本集合）。
# 从 ContestUpdate.model_fields 推导守卫清单，新增 schema 字段自动纳入锁定
ANNOUNCEMENT_EDITABLE_FIELDS: set[str] = {"announcement"}
# ACM 罚时系数默认值（分钟；system_configs contest.penalty_factor_minutes 可覆盖）
DEFAULT_PENALTY_FACTOR_MINUTES = 20
# 榜单缓存 TTL 分级（秒）：进行中 20 秒、封榜 60 秒、已结束 24 小时（永久级别）。
# 进行中 TTL 必须 > 前端榜单轮询间隔（ContestDetailView 15s）：用户可感知的刷新节奏
# 本就是轮询间隔，TTL 小于它只会让每次轮询都 miss 重算而无新鲜度收益；活跃判题期的
# 新鲜度由写路径主动失效保证（update_ranking_on_result → _invalidate_live_cache），
# TTL 仅为「失效丢失」兜底最终一致（见 docs/operations.md「缓存一致性」）。
BOARD_CACHE_TTL_RUNNING = 20
BOARD_CACHE_TTL_FROZEN = 60
BOARD_CACHE_TTL_FINISHED = 24 * 3600
# 缓存击穿重建锁
BOARD_CACHE_LOCK_TTL_SECONDS = 10
BOARD_CACHE_LOCK_WAIT_SECONDS = 3

logger = logging.getLogger(__name__)


def _board_cache_key(contest_id: uuid.UUID, mode: str = "live") -> str:
    """榜单缓存 key：live=实时榜 / frozen=封榜快照，两者互不影响。"""
    return f"{RANK_CONTEST_KEY_PREFIX}{contest_id}:{mode}"


def _freeze_moment(contest: Contest) -> datetime:
    """封榜边界：优先实际进入封榜时刻，历史数据缺失时回退配置/开赛时间。"""
    if contest.frozen_at is not None:
        return _aware(contest.frozen_at)
    if contest.freeze_time is not None:
        return _aware(contest.freeze_time)
    return _aware(contest.start_time)


def _letter(index: int) -> str:
    """比赛题号：A..Z，超出后 A1、B1…（letter VARCHAR(4)）。"""
    return chr(ord("A") + index % 26) + (str(index // 26) if index >= 26 else "")


# ---------------- 滚榜纯函数（可单测；不触库） ----------------


@dataclass
class CellState:
    """榜单单格演化状态（终局真值与揭晓序列逐步演化共用，默认零值）。"""

    accepted: bool = False
    attempts: int = 0
    penalty: int = 0
    score: int = 0


def _row_key(rule_type: str, row: BoardRow) -> tuple:
    """榜单排序键：ACM 通过数↓罚时↑；IOI 总分↓通过数↑。

    最后一级用 user_id 而不是昵称：昵称是展示字段，改名不能改变历史名次。
    """
    if rule_type == RuleType.ACM:
        return (-row.solved, row.total_penalty, str(row.user_id))
    return (-row.total_score, -row.solved, str(row.user_id))


def _group_terminal(
    subs: list[ContestSubmissionRow],
) -> dict[tuple[uuid.UUID, uuid.UUID], list[ContestSubmissionRow]]:
    """过滤非终态提交后按 (user, problem) 分组（榜单聚合唯一事实源预处理）。"""
    grouped: dict[tuple[uuid.UUID, uuid.UUID], list[ContestSubmissionRow]] = {}
    for s in subs:
        if s.status in (
            SubmissionStatus.PENDING,
            SubmissionStatus.JUDGING,
            SubmissionStatus.SYSTEM_ERROR,
        ):
            continue
        grouped.setdefault((s.user_id, s.problem_id), []).append(s)
    return grouped


def _aggregate_cells(
    contest: Contest,
    subs: list[ContestSubmissionRow],
    factor: int,
) -> dict[tuple[uuid.UUID, uuid.UUID], tuple[CellState, ContestSubmissionRow | None]]:
    """榜单聚合唯一实现：终态提交 → 每格 CellState + 首过提交。

    _aggregate_final_rows（榜单展示）与 _recompute_rankings（落库重建）共用，
    保证两条路径口径恒等。ACM：attempts = 首过前错误提交数，penalty = 分钟差 +
    attempts × 系数；IOI：score = 组内历史最高分。纯函数不落库。
    """
    start = _aware(contest.start_time)
    grouped = _group_terminal(subs)
    result: dict[tuple[uuid.UUID, uuid.UUID], tuple[CellState, ContestSubmissionRow | None]] = {}
    for key, group in grouped.items():
        group.sort(key=lambda s: s.created_at)
        accepted_subs = [s for s in group if s.status == SubmissionStatus.ACCEPTED]
        accepted = bool(accepted_subs)
        first_accepted = accepted_subs[0] if accepted else None
        if first_accepted is not None:
            attempts = sum(
                1 for s in group
                if s.status != SubmissionStatus.ACCEPTED and s.created_at < first_accepted.created_at
            )
            penalty = (
                int((_aware(first_accepted.created_at) - start).total_seconds() // 60) + attempts * factor
                if contest.rule_type == RuleType.ACM
                else 0
            )
        else:
            attempts = len(group)
            penalty = 0
        score = max((int(s.score or 0) for s in group), default=0)
        result[key] = (
            CellState(accepted=accepted, attempts=attempts, penalty=penalty, score=score),
            first_accepted,
        )
    return result


def _aggregate_final_rows(
    contest: Contest,
    subs: list[ContestSubmissionRow],
    contest_problems: list,
    factor: int,
    nickname_of: dict[uuid.UUID, str],
) -> tuple[list[BoardRow], dict[tuple[uuid.UUID, uuid.UUID], CellState]]:
    """以 submissions 现算最终榜（与 _recompute_rankings 同口径，纯函数不落库）。

    返回 (rows, cell_state)：cell_state[(user_id, problem_id)] 为每格终局真值
    CellState（accepted / attempts / penalty / score），供揭晓序列逐步演化。
    每格带上首过提交时刻（accepted_at）：滚榜大屏据此算「一血」，
    与实时榜口径一致，不改动缓存与落库字段。
    """
    cell_state_full = _aggregate_cells(contest, subs, factor)
    cell_state = {key: state for key, (state, _first) in cell_state_full.items()}
    # 首过时刻：一血判定用（无首过 = 未通过）
    accepted_at_of = {
        key: (first.created_at if first is not None else None)
        for key, (_state, first) in cell_state_full.items()
    }
    user_ids = {uid for uid, _pid in cell_state_full}
    rows: list[BoardRow] = []
    for user_id in user_ids:
        cells = [
            cell_state.get((user_id, cp.problem_id), CellState())
            for cp, _problem in contest_problems
        ]
        rows.append(
            BoardRow(
                rank=0,
                user_id=user_id,
                nickname=nickname_of.get(user_id, ""),
                solved=sum(1 for c in cells if c.accepted),
                total_penalty=sum(c.penalty for c in cells),
                total_score=sum(c.score for c in cells),
                cells=[
                    BoardCell(
                        problem_id=cp.problem_id,
                        letter=cp.letter,
                        problem_score=cp.score,
                        accepted=state.accepted,
                        attempts=state.attempts,
                        penalty=state.penalty,
                        score=state.score,
                        is_frozen=False,
                        accepted_at=accepted_at_of.get((user_id, cp.problem_id)),
                    )
                    for (cp, _problem), state in zip(contest_problems, cells, strict=True)
                ],
            )
        )
    rows.sort(key=lambda r: _row_key(contest.rule_type, r))
    for index, row in enumerate(rows):
        row.rank = index + 1
    return rows, cell_state


def build_reveal_steps(
    pending: list[ContestSubmissionRow],
    final_rows: list[BoardRow],
    base_rows: list[BoardRow],
    nickname_of: dict[uuid.UUID, str],
) -> list[RevealStep]:
    """domjudge 式揭晓序列（纯函数，可单测）。**仅 ACM**（IOI 部分分没有「通过 / 未通过」
    的翻盘叙事，滚榜不适用，端点直接拒绝）。

    队伍按「最终名次从差到好」依次结算（同队内按提交时间序）。每一步只把该队
    向其终局状态演化一格：partial 演化 ⊆ 终局 ⇒ 部分名次恒不劣于终局名次，
    已结算的更差队伍永远在其下方——动画中队伍名次单调（ICPC 滚榜不变式）。
    """
    if not pending:
        return []
    letters: dict[uuid.UUID, str | None] = {}
    for row in final_rows:
        for cell in row.cells:
            letters.setdefault(cell.problem_id, cell.letter)

    # 演化起点 = 冻结快照（base_rows）；终点真值 = final_rows
    state: dict[tuple[uuid.UUID, uuid.UUID], CellState] = {}
    for row in base_rows:
        for cell in row.cells:
            state[(row.user_id, cell.problem_id)] = CellState(
                accepted=cell.accepted,
                attempts=cell.attempts,
                penalty=cell.penalty,
            )
    final_state: dict[tuple[uuid.UUID, uuid.UUID], CellState] = {
        (row.user_id, cell.problem_id): CellState(
            accepted=cell.accepted,
            attempts=cell.attempts,
            penalty=cell.penalty,
        )
        for row in final_rows
        for cell in row.cells
    }

    queue: dict[uuid.UUID, list[ContestSubmissionRow]] = {}
    for s in sorted(pending, key=lambda s: s.created_at):
        queue.setdefault(s.user_id, []).append(s)

    # 最差终局名次先滚（rank 越大越差）
    final_rank_of = {row.user_id: row.rank for row in final_rows}
    reveal_order = sorted(queue, key=lambda uid: -final_rank_of.get(uid, 0))

    steps: list[RevealStep] = []
    for uid in reveal_order:
        for s in queue[uid]:
            key = (uid, s.problem_id)
            st = state.get(key, CellState())
            fin = final_state.get(key, CellState())
            if s.status == SubmissionStatus.ACCEPTED:
                st.accepted = True
                st.penalty = fin.penalty
                # 首过后的错误提交不计尝试数：AC 步直接对齐终局
                st.attempts = fin.attempts
            elif not st.accepted:
                # 部分演化必须 ⊆ 终局：尝试数不越过终局值
                st.attempts = min(st.attempts + 1, fin.attempts)
            state[key] = st
            steps.append(
                RevealStep(
                    user_id=uid,
                    nickname=nickname_of.get(uid, ""),
                    problem_id=s.problem_id,
                    letter=letters.get(s.problem_id),
                    submission_id=s.id,
                    created_at=s.created_at,
                    accepted=s.status == SubmissionStatus.ACCEPTED,
                    penalty=st.penalty,
                    attempts=st.attempts,
                )
            )
    return steps


class ContestSubmitter(Protocol):
    """判题上下文端口：比赛交题创建（消费方拥有接口，docs/architecture.md 依赖注入约定）。

    由 ContestService 构造注入（路由层经 app/api/deps.py 装配 SubmissionService），
    避免比赛上下文直接依赖判题服务实现。
    """

    async def create_contest_submission(
        self,
        user: object,
        *,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        language: str,
        code: str,
        after_contest: bool,
        rule_type: RuleType,
    ) -> object: ...


class ContestService:
    def __init__(
        self,
        db: AsyncSession,
        *,
        submitter: ContestSubmitter | None = None,
        dispatcher: SubmissionDispatcher | None = None,
        problem_detail: ProblemDetailPort | None = None,
        submission_detail: SubmissionDetailPort | None = None,
        team_roles: TeamRolePort | None = None,
        config: ConfigService | None = None,
        access: ContestAccessPolicy | None = None,
    ) -> None:
        self.db = db
        self.repo = ContestRepository(db)
        self.access = access or ContestAccessPolicy()
        self.rankings = ContestRankingRepository(db)
        self.submissions = ContestSubmissionQueryRepository(db)
        self.config = config or ConfigService(db)
        self._submitter = submitter
        self._dispatcher = dispatcher
        self._problem_detail = problem_detail
        self._submission_detail = submission_detail
        self._team_roles = team_roles

    def _require_submitter(self) -> ContestSubmitter:
        if self._submitter is None:
            raise RuntimeError("ContestService 未装配 ContestSubmitter（请经 deps Provider 构造）")
        return self._submitter

    def _require_dispatcher(self) -> SubmissionDispatcher:
        if self._dispatcher is None:
            raise RuntimeError("ContestService 未装配 SubmissionDispatcher（请经 deps Provider 构造）")
        return self._dispatcher

    def _require_problem_detail(self) -> ProblemDetailPort:
        if self._problem_detail is None:
            raise RuntimeError("ContestService 未装配 ProblemDetailPort（请经 deps Provider 构造）")
        return self._problem_detail

    def _require_team_roles(self) -> TeamRolePort:
        if self._team_roles is None:
            raise RuntimeError("ContestService 未装配 TeamRolePort（请经 deps Provider 构造）")
        return self._team_roles

    def _require_submission_detail(self) -> SubmissionDetailPort:
        if self._submission_detail is None:
            raise RuntimeError("ContestService 未装配 SubmissionDetailPort（请经 deps Provider 构造）")
        return self._submission_detail

    async def _is_contest_manager(self, user: User | None) -> bool:
        """比赛管理角色门（创建入口 / 管理后台列表）：admin。"""
        if user is None:
            return False
        codes = await get_user_role_codes(self.db, user.id)
        return bool(CONTEST_MANAGER_ROLES.intersection(codes))

    async def require_manager(self, user: User) -> None:
        """断言当前用户为比赛管理角色（管理后台列表入口用）。"""
        if not await self._is_contest_manager(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)

    async def list_manage(
        self, *, user: User, page: int, page_size: int, status: str | None,
        keyword: str | None = None,
        contest_type: ContestType | None = None,
    ) -> tuple[list[ContestSummary], int]:
        """管理视图：admin 全量比赛（contest_type 缺省 = 公开 + 团队全量），全部状态。"""
        owner_id = None if await is_admin(self.db, user) else user.id
        rows, total = await self.repo.list_manage(
            page=page, page_size=page_size, status=status, keyword=keyword, owner_id=owner_id,
            contest_type=contest_type,
        )
        return await self._to_summaries(self.repo, rows), total

    async def _can_manage(self, user: User | None, contest: Contest | None = None) -> bool:
        """单个比赛的管理权限（单一所有权模型，docs/architecture.md §5）：admin 管理全站比赛；
        其余用户仅可管理本人创建的比赛；团队比赛由团队创建者 / 管理员管理。"""
        if user is None:
            return False
        if await is_admin(self.db, user):
            return True
        if contest is None:
            return False
        if contest.contest_type == ContestType.TEAM and contest.team_id is not None:
            return await self._has_team_role(user, contest.team_id, level=RoleLevel.ADMIN)
        return user.id == contest.owner_id

    async def require_manage(self, contest_id: uuid.UUID, user: User) -> Contest:
        contest = await self.repo.get_by_id(contest_id)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        if not await self._can_manage(user, contest):
            raise APIError(AUTH_FORBIDDEN, "无权限管理该比赛", 403)
        return contest

    async def _get_contest(self, contest_id: uuid.UUID) -> Contest:
        contest = await self.repo.get_by_id(contest_id)
        if contest is None:
            raise APIError(RESOURCE_NOT_FOUND, "比赛不存在", 404)
        return contest

    async def _is_registered(self, contest: Contest, user: User) -> bool:
        registration = await self.repo.get_registration(contest.id, user.id)
        return registration is not None and registration.status == RegistrationStatus.REGISTERED

    async def _ensure_team_view(self, contest: Contest, user: User | None) -> None:
        """团队比赛封闭空间门（docs/contracts.md §3.1）：
        仅团队成员或全局 admin 可见（非成员 2003）；全站比赛不设门。"""
        if contest.contest_type != ContestType.TEAM or contest.team_id is None:
            return
        if user is not None and await is_admin(self.db, user):
            return
        if not await self._has_team_role(user, contest.team_id):
            raise APIError(AUTH_FORBIDDEN, "非团队成员，无权查看该比赛", 403)

    async def _ensure_submissions_visible(self, contest: Contest, user: User) -> None:
        """提交记录窗口：比赛管理者（admin / 创建者）随时可见；团队比赛限团队成员
        （封闭空间，赛后亦不向非成员泄漏）；全站比赛期间对其他人隐藏，赛后向所有登录用户开放。"""
        if await self._can_manage(user, contest):
            return
        await self._ensure_team_view(contest, user)
        if _now() < _aware(contest.end_time):
            raise APIError(AUTH_FORBIDDEN, "比赛期间提交记录不可见，结束后开放查看", 403)

    async def _ensure_problems_visible(self, contest: Contest, user: User) -> None:
        """看题窗口（docs/contracts.md §9 第 2 条）：比赛管理者随时可看
        （编排 / 验题需要，与详情 can_view_problems 的 can_manage 口径一致）；
        团队比赛限团队成员（封闭空间）；其余用户赛前不开放，赛中仅报名者，
        赛后向全站比赛的所有登录用户开放（补题浏览）。"""
        await self._ensure_team_view(contest, user)
        if await self._can_manage(user, contest):
            return
        now = _now()
        if now < _aware(contest.start_time):
            raise APIError(AUTH_FORBIDDEN, "比赛尚未开始，题目不可见", 403)
        if now <= _aware(contest.end_time) and not await self._is_registered(contest, user):
            raise APIError(AUTH_FORBIDDEN, "未报名该比赛，比赛结束后可查看题目并补题", 403)

    async def _has_full_problem_access(self, contest: Contest, user: User) -> bool:
        """报名者与管理者可见比赛全部题目；其余查看者（赛后未报名）仅见公开题
        （私有题可被编排进比赛，不对未报名者泄漏）。"""
        return await self._is_registered(contest, user) or await self._can_manage(user, contest)

    async def _visible_problem_rows(
        self, contest: Contest, *, full_access: bool
    ) -> list[tuple[ContestProblem, Problem]]:
        rows = await self.repo.list_contest_problems(contest.id)
        if full_access:
            return rows
        return [(cp, problem) for cp, problem in rows if problem.visibility == ProblemVisibility.PUBLIC]

    @staticmethod
    def _validate_times(start: datetime, end: datetime, reg_start: datetime, reg_end: datetime) -> None:
        if _aware(start) >= _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "结束时间必须晚于开始时间", 400)
        if _aware(reg_start) > _aware(reg_end):
            raise APIError(PARAM_FORMAT_INVALID, "报名开始时间不能晚于报名截止时间", 400)
        if _aware(reg_end) > _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "报名截止不能晚于比赛结束", 400)

    async def _validate_problem_ids(
        self, user: User, problem_ids: list[uuid.UUID], *, team_id: uuid.UUID | None = None
    ) -> None:
        """编排候选校验：已发布且（全站公开 或 本人私有）题目（docs/contracts.md §9）。

        team_id 非 None（团队比赛）时额外放开本团队题目；
        全站编排一律排除团队题目（团队是封闭空间，docs/contracts.md §6）。
        """
        seen: list[uuid.UUID] = []
        for pid in problem_ids:
            if pid not in seen:
                seen.append(pid)
        found = await self.repo.list_arrangeable(user.id, seen, team_id=team_id)
        if len(found) != len(seen):
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入比赛", 400)

    async def search_arrangeable_problems(
        self,
        user: User,
        *,
        contest_id: uuid.UUID,
        keyword: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ContestProblemItemOut], int]:
        """编排页题目搜索（统一入口）：公开题 + 本人私有题（已发布），标题模糊。

        团队比赛编排额外放开本团队题目；仅比赛管理角色可调（编排是管理动作）。
        """
        contest = await self.require_manage(contest_id, user)
        rows, total = await self.repo.search_arrangeable(
            user.id,
            keyword=keyword,
            page=page,
            page_size=page_size,
            team_id=contest.team_id if contest.contest_type == ContestType.TEAM else None,
        )
        return [
            ContestProblemItemOut(
                problem_id=row.id,
                letter=None,
                score=0,
                sort_order=0,
                title=row.title,
                difficulty=row.difficulty,
            )
            for row in rows
        ], total

    @staticmethod
    def _build_summary(
        contest: Contest, counts: dict[uuid.UUID, int], problems: dict[uuid.UUID, int]
    ) -> ContestSummary:
        return ContestSummary(
            id=contest.id,
            title=contest.title,
            description=contest.description,
            logo=contest.logo,
            contest_type=contest.contest_type,
            rule_type=contest.rule_type,
            start_time=contest.start_time,
            end_time=contest.end_time,
            register_start_time=contest.register_start_time,
            register_end_time=contest.register_end_time,
            freeze_time=contest.freeze_time,
            board_frozen=contest.board_frozen,
            status=contest.status,
            problem_count=problems.get(contest.id, 0),
            registered_count=counts.get(contest.id, 0),
            created_at=contest.created_at,
            updated_at=contest.updated_at,
        )

    @staticmethod
    async def _to_summaries(repo: ContestRepository, contests: list[Contest]) -> list[ContestSummary]:
        """列表页批量装配：页内全部比赛共 2 条聚合查询（逐行调用 _to_summary 是 2N 条的 N+1）。"""
        ids = [c.id for c in contests]
        counts = await repo.count_registrations(ids)
        problems = await repo.count_problems(ids)
        return [ContestService._build_summary(c, counts, problems) for c in contests]

    @staticmethod
    async def _to_summary(repo: ContestRepository, contest: Contest) -> ContestSummary:
        counts = await repo.count_registrations([contest.id])
        problems = await repo.count_problems([contest.id])
        return ContestService._build_summary(contest, counts, problems)

    # ---------------- 查询 ----------------

    async def list_center(
        self, *, page: int, page_size: int, status: str | None, keyword: str | None = None
    ) -> tuple[list[ContestSummary], int]:
        rows, total = await self.repo.list_public(
            page=page, page_size=page_size, status=status, keyword=keyword
        )
        return await self._to_summaries(self.repo, rows), total

    async def get_detail(self, contest_id: uuid.UUID, viewer: User | None) -> ContestDetail:
        contest = await self._get_contest(contest_id)
        # 团队比赛：非团队成员不可见，全局 admin 只读兜底（docs/contracts.md §6）
        await self._ensure_team_view(contest, viewer)
        summary = await self._to_summary(self.repo, contest)
        now = _now()
        start = _aware(contest.start_time)
        end = _aware(contest.end_time)
        registration = (
            await self.repo.get_registration(contest.id, viewer.id) if viewer else None
        )
        my_status = registration.status if registration else None
        registered = my_status == RegistrationStatus.REGISTERED
        can_manage = await self._can_manage(viewer, contest)
        # 题目可见性：开赛后报名者 / 结束后所有人可见；比赛管理者赛前即可见（编排需要）
        can_view_problems = (start <= now and (registered or now >= end)) or can_manage
        items: list[ContestProblemItemOut] = []
        if can_view_problems:
            rows = await self._visible_problem_rows(contest, full_access=registered or can_manage)
            solved_map = await self._contest_solve_map(contest.id, viewer, rows)
            stats_map = await self._problem_stats_map(
                contest, viewer, [problem.id for _, problem in rows], can_manage=can_manage
            )
            for cp, problem in rows:
                accepted_count, submission_count = stats_map.get(problem.id, (0, 0))
                items.append(
                    ContestProblemItemOut(
                        problem_id=problem.id,
                        letter=cp.letter,
                        score=cp.score,
                        sort_order=cp.sort_order,
                        title=problem.title,
                        difficulty=problem.difficulty,
                        solved=solved_map.get(problem.id),
                        accepted_count=accepted_count,
                        submission_count=submission_count,
                    )
                )
        in_register_window = (
            _aware(contest.register_start_time) <= now <= _aware(contest.register_end_time)
        )
        return ContestDetail(
            **summary.model_dump(),
            my_registration=my_status,
            can_register=in_register_window and not registered,
            can_view_problems=can_view_problems,
            # 交题窗口与 submit_problem 端点一致：赛中限报名者，赛后对所有登录用户开放补题
            can_submit=start <= now and (registered or now > end),
            can_manage=can_manage,
            announcement=contest.announcement,
            announcement_updated_at=contest.announcement_updated_at,
            problems=items,
        )

    async def _contest_solve_map(
        self,
        contest_id: uuid.UUID,
        viewer: User | None,
        rows: list[tuple[ContestProblem, Problem]],
    ) -> dict[uuid.UUID, bool]:
        """查看者在本场比赛的逐题作答状态（匿名 / 无查看需要时为空 map）。

        口径 = 本场比赛提交（含补题）：AC 为已解出，有提交未 AC 为已尝试；
        练习 / 验题通过不计入，避免跨场景误标「已写」。
        """
        if viewer is None:
            return {}
        return await self.repo.solve_status_map_for_contest(
            contest_id, viewer.id, [problem.id for _, problem in rows]
        )

    async def _problem_stats_map(
        self,
        contest: Contest,
        viewer: User | None,
        problem_ids: list[uuid.UUID],
        *,
        can_manage: bool | None = None,
    ) -> dict[uuid.UUID, tuple[int, int]]:
        """本场逐题统计（通过人数 / 提交数）。

        封榜期对非管理角色按封榜边界截断，与榜单同口径，避免通过题目列表
        推断封榜后的赛果；管理角色看实时值（与 reveal=true 一致）。
        """
        if can_manage is None:
            can_manage = await self._can_manage(viewer, contest)
        cutoff = _freeze_moment(contest) if contest.board_frozen and not can_manage else None
        return await self.repo.problem_submission_stats(contest.id, problem_ids, cutoff=cutoff)

    async def list_problems(
        self, user: User, contest_id: uuid.UUID
    ) -> list[ContestProblemItemOut]:
        """比赛题目列表：赛中限报名者，赛后对所有登录用户开放（补题浏览）；带本场作答状态。"""
        contest = await self._get_contest(contest_id)
        await self._ensure_problems_visible(contest, user)
        registered = await self._is_registered(contest, user)
        can_manage = await self._can_manage(user, contest)
        rows = await self._visible_problem_rows(contest, full_access=registered or can_manage)
        solved_map = await self._contest_solve_map(contest.id, user, rows)
        stats_map = await self._problem_stats_map(
            contest, user, [problem.id for _, problem in rows], can_manage=can_manage
        )
        return [
            ContestProblemItemOut(
                problem_id=problem.id,
                letter=cp.letter,
                score=cp.score,
                sort_order=cp.sort_order,
                title=problem.title,
                difficulty=problem.difficulty,
                solved=solved_map.get(problem.id),
                accepted_count=stats_map.get(problem.id, (0, 0))[0],
                submission_count=stats_map.get(problem.id, (0, 0))[1],
            )
            for cp, problem in rows
        ]

    async def get_problem_detail(
        self, user: User, contest_id: uuid.UUID, problem_id: uuid.UUID
    ) -> ProblemDetail:
        """比赛内题目详情（统一入口）：窗口校验后复用题库详情装配。

        未报名者仅赛后可见，且限公开题（私有题编排不泄漏，按不存在处理 3001）。
        """
        contest = await self._get_contest(contest_id)
        await self._ensure_problems_visible(contest, user)
        if await self.repo.get_contest_problem(contest.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        if not await self._has_full_problem_access(contest, user):
            problem = await self.db.get(Problem, problem_id)
            if problem is None or problem.visibility != ProblemVisibility.PUBLIC:
                raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        detail = await self._require_problem_detail().get_detail(
            problem_id, user, bypass_visibility=True
        )
        # 比赛未结束时隐藏题目标签，避免标签泄漏解法方向（策略统一判定）
        decision = await self.access.authorize(
            user, contest, Scope.contest(contest.id), Action.VIEW
        )
        if decision.hides("tags"):
            detail = replace(detail, tags=[])
        return to_problem_detail(detail)

    async def submit_problem(
        self,
        user: User,
        contest_id: uuid.UUID,
        problem_id: uuid.UUID,
        *,
        language: str,
        code: str,
    ) -> SubmissionCreatedResponse:
        """比赛交题（统一入口）：窗口校验 → 创建 contest 提交 → commit → 派发。

        判题协作者（ContestSubmitter / SubmissionDispatcher）一律构造注入，方法体内
        不自构。赛中限报名者；赛后向所有登录用户开放补题（自动标记 is_after_contest，
        不计榜单，docs/contracts.md §9 第 6 条）；未报名者补题限公开题（按不存在处理）。
        """
        contest = await self._get_contest(contest_id)
        now = _now()
        if now < _aware(contest.start_time):
            raise APIError(AUTH_FORBIDDEN, "比赛尚未开始，不可提交", 403)
        if now <= _aware(contest.end_time) and not await self._is_registered(contest, user):
            raise APIError(AUTH_FORBIDDEN, "未报名该比赛，比赛结束后开放补题", 403)
        if await self.repo.get_contest_problem(contest.id, problem_id) is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        if not await self._has_full_problem_access(contest, user):
            problem = await self.db.get(Problem, problem_id)
            if problem is None or problem.visibility != ProblemVisibility.PUBLIC:
                raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        after = now > _aware(contest.end_time)
        context_type = (
            SubmissionContextType.TEAM if contest.team_id else SubmissionContextType.GLOBAL
        )
        submission = await self._require_submitter().create_contest_submission(
            user,
            contest_id=contest.id,
            problem_id=problem_id,
            language=language,
            code=code,
            after_contest=after,
            rule_type=contest.rule_type,
            context_type=context_type,
            context_team_id=contest.team_id,
        )
        await self._require_dispatcher().dispatch(submission)
        return SubmissionCreatedResponse(
            submission_id=str(submission.id), status=submission.status
        )

    async def list_my_contests(
        self, user: User, *, page: int, page_size: int, status: str | None,
        keyword: str | None = None,
    ) -> tuple[list[MyContestItem], int]:
        rows, total = await self.repo.list_user_registrations(
            user.id, page=page, page_size=page_size, status=status, keyword=keyword
        )
        summaries = await self._to_summaries(self.repo, [contest for _, contest in rows])
        items = [
            MyContestItem(
                **summary.model_dump(),
                my_registration=registration.status,
                team_id=contest.team_id,
            )
            for (registration, contest), summary in zip(rows, summaries)
        ]
        return items, total

    # ---------------- 提交记录（赛后开放） ----------------

    async def list_submissions(
        self, user: User, contest_id: uuid.UUID, *, page: int, page_size: int,
        keyword: str | None = None, language: str | None = None,
        status: str | None = None, problem_id: uuid.UUID | None = None,
    ) -> tuple[list[ContestSubmissionItem], int]:
        """比赛提交记录列表（管理角色随时可见；赛后向所有登录用户开放）。

        keyword 模糊匹配提交人昵称；language / status / problem_id 精确过滤。
        """
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        rows, total = await self.submissions.list_records_with_users(
            contest.id, page=page, page_size=page_size,
            keyword=keyword, language=language, status=status, problem_id=problem_id,
        )
        letters = {
            cp.problem_id: cp.letter
            for cp, _problem in await self.repo.list_contest_problems(contest.id)
        }
        return [
            ContestSubmissionItem(
                id=submission.id,
                problem_id=submission.problem_id,
                letter=letters.get(submission.problem_id),
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                nickname=user_row.nickname,
                created_at=submission.created_at,
            )
            for submission, user_row in rows
        ], total

    async def get_visible_submission(
        self, user: User, contest_id: uuid.UUID, submission_id: uuid.UUID
    ) -> Submission:
        """比赛提交详情访问校验（窗口与归属），返回提交实体；装配由路由层复用判题服务。"""
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        submission = await self.submissions.get_contest_submission(contest.id, submission_id)
        if submission is None:
            raise APIError(RESOURCE_NOT_FOUND, "提交不存在", 404)
        return submission

    async def get_submission_detail(
        self, user: User, contest_id: uuid.UUID, submission_id: uuid.UUID
    ) -> object:
        """比赛提交详情（统一入口）：窗口 / 归属校验后复用判题详情装配。"""
        submission = await self.get_visible_submission(user, contest_id, submission_id)
        return await self._require_submission_detail().build_detail(submission)

    async def cell_submissions(
        self, user: User, contest_id: uuid.UUID, cell_user_id: uuid.UUID, problem_id: uuid.UUID
    ) -> list[ContestSubmissionItem]:
        """榜单单格成功提交：该 (选手, 题目) 比赛内的 AC 提交（不含补题），赛后向所有登录用户开放。"""
        contest = await self._get_contest(contest_id)
        await self._ensure_submissions_visible(contest, user)
        contest_problem = await self.repo.get_contest_problem(contest.id, problem_id)
        if contest_problem is None:
            raise APIError(RESOURCE_NOT_FOUND, "题目不在该比赛中", 404)
        target = await self.db.get(User, cell_user_id)
        if target is None:
            return []
        rows = await self.submissions.list_accepted_submissions(
            contest.id, cell_user_id, problem_id
        )
        return [
            ContestSubmissionItem(
                id=submission.id,
                problem_id=submission.problem_id,
                letter=contest_problem.letter,
                language=submission.language,
                status=submission.status,
                score=submission.score,
                time_used_ms=submission.time_used_ms,
                memory_used_kb=submission.memory_used_kb,
                rule_type=submission.rule_type,
                nickname=target.nickname,
                created_at=submission.created_at,
            )
            for submission in rows
        ]

    # ---------------- 报名 ----------------

    async def register(self, user: User, contest_id: uuid.UUID) -> None:
        contest = await self._get_contest(contest_id)
        if contest.contest_type == ContestType.TEAM:
            # 团队比赛：仅团队成员可报名（docs/contracts.md §3.1）
            if contest.team_id is None or not await self._has_team_role(user, contest.team_id):
                raise APIError(AUTH_FORBIDDEN, "仅团队成员可报名团队比赛", 403)
        now = _now()
        if now < _aware(contest.register_start_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名尚未开始", 409)
        if now > _aware(contest.register_end_time):
            raise APIError(RESOURCE_STATE_CONFLICT, "报名已截止", 409)
        existing = await self.repo.get_registration(contest.id, user.id)
        if existing is not None:
            if existing.status == RegistrationStatus.REGISTERED:
                raise APIError(RESOURCE_DUPLICATE, "已报名该比赛", 409)
            existing.status = RegistrationStatus.REGISTERED  # 取消后重新报名（复用唯一行）
            await self.db.flush()
            return
        await self.repo.register(
            ContestRegistration(contest_id=contest.id, user_id=user.id)
        )

    # ---------------- 创建 / 编辑 ----------------

    async def _create_contest(
        self, user: User, body: ContestCreate, *, team_id: uuid.UUID | None = None
    ) -> ContestSummary:
        """建赛唯一实现：公开赛（team_id=None）与团队赛仅 contest_type / team_id / 编排候选范围不同。"""
        self._validate_times(
            body.start_time, body.end_time, body.register_start_time, body.register_end_time
        )
        await self._validate_problem_ids(
            user, [p.problem_id for p in body.problems], team_id=team_id
        )
        contest = await self.repo.create(
            Contest(
                title=body.title.strip(),
                description=body.description,
                logo=body.logo,
                contest_type=ContestType.TEAM if team_id is not None else ContestType.PUBLIC,
                team_id=team_id,
                owner_id=user.id,
                rule_type=body.rule_type,
                start_time=_aware(body.start_time),
                end_time=_aware(body.end_time),
                register_start_time=_aware(body.register_start_time),
                register_end_time=_aware(body.register_end_time),
                freeze_time=_aware(body.freeze_time) if body.freeze_time else None,
                status=ContestStatus.SCHEDULED,
            )
        )
        await self._replace_problems(contest.id, body.problems, rule_type=body.rule_type)
        return await self._to_summary(self.repo, contest)

    async def create(self, user: User, body: ContestCreate) -> ContestSummary:
        if not await self._is_contest_manager(user):
            raise APIError(AUTH_FORBIDDEN, "无权限：需要管理角色", 403)
        return await self._create_contest(user, body)

    async def update(
        self, contest_id: uuid.UUID, user: User, body: ContestUpdate
    ) -> ContestSummary:
        contest = await self.require_manage(contest_id, user)
        # 赛时守卫：比赛开始后结构性信息冻结（docs/contracts.md §9 状态守卫节）——
        # 影响比赛公平 / 结构的字段一律拒绝；赛中调整走受控端点（公告 / 延时 / 封榜时间）。
        # 守卫字段从 ContestUpdate 模型定义推导（杜绝与 schema 脱节的「魔法字段清单」）：
        # 即「全部字段 - 公告类」，freeze_time 的显式 null（取消封榜）同样计入
        if contest.status != ContestStatus.SCHEDULED:
            structural = set(ContestUpdate.model_fields) - ANNOUNCEMENT_EDITABLE_FIELDS
            touched = {
                field
                for field in structural
                if getattr(body, field) is not None or field in body.model_fields_set
            }
            if touched:
                raise APIError(
                    RESOURCE_STATE_CONFLICT,
                    "比赛已开始，不可修改结构性信息（公告等赛时调整请使用赛时工具）",
                    409,
                )
        if body.title is not None:
            contest.title = body.title.strip()
        if body.description is not None:
            contest.description = body.description
        if body.logo is not None:
            contest.logo = body.logo
        if body.rule_type is not None:
            contest.rule_type = body.rule_type
        # 时间五元组为整体约束：合并补丁与现值后整体校验，再统一回写。
        # freeze_time 经 model_fields_set 区分「未传（不动）」与「显式 null（取消封榜）」
        start = _aware(body.start_time) if body.start_time else _aware(contest.start_time)
        end = _aware(body.end_time) if body.end_time else _aware(contest.end_time)
        reg_start = (
            _aware(body.register_start_time)
            if body.register_start_time
            else _aware(contest.register_start_time)
        )
        reg_end = (
            _aware(body.register_end_time)
            if body.register_end_time
            else _aware(contest.register_end_time)
        )
        if "freeze_time" in body.model_fields_set:
            freeze_at = _aware(body.freeze_time) if body.freeze_time else None
        else:
            freeze_at = _aware(contest.freeze_time) if contest.freeze_time else None
        self._validate_times(start, end, reg_start, reg_end)
        if freeze_at is not None and not (start < freeze_at <= end):
            raise APIError(
                PARAM_FORMAT_INVALID, "封榜时间必须晚于开始时间且不晚于结束时间", 400
            )
        contest.start_time = start
        contest.end_time = end
        contest.register_start_time = reg_start
        contest.register_end_time = reg_end
        contest.freeze_time = freeze_at
        if body.problems is not None:
            await self._validate_problem_ids(user, [p.problem_id for p in body.problems])
            await self._replace_problems(contest.id, body.problems, rule_type=body.rule_type)
        await self.db.flush()
        return await self._to_summary(self.repo, contest)

    async def _replace_problems(
        self,
        contest_id: uuid.UUID,
        items: list,
        *,
        rule_type: RuleType,
    ) -> None:
        """全量替换编排（letter 按 sort_order 自动分配）。

        IOI 赛制未配置分值（<= 0）时默认 100 分（docs/contracts.md §9 编排规则）；
        ACM 无单题分值概念，恒 0。
        """
        rows = [
            ContestProblem(
                contest_id=contest_id,
                problem_id=item.problem_id,
                letter=_letter(index),
                sort_order=index,
                score=(
                    item.score
                    if rule_type == RuleType.IOI and item.score > 0
                    else 100 if rule_type == RuleType.IOI
                    else 0
                ),
            )
            for index, item in enumerate(items)
        ]
        await self.repo.replace_problems(contest_id, rows)

    # ---------------- 团队比赛（docs/contracts.md §6.4） ----------------

    async def _has_team_role(
        self, user: User, team_id: uuid.UUID | None, *, level: str = "member"
    ) -> bool:
        """团队角色检查（团队比赛可见性 / 报名 / 管理权共用）：匿名恒 False。委托 TeamService。"""
        if user is None or team_id is None:
            return False
        return await self._require_team_roles().has_team_roles(user, team_id, level=level)

    async def list_team_contests(
        self,
        team_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        status: str | None,
        keyword: str | None = None,
    ) -> tuple[list[ContestSummary], int]:
        """团队比赛列表（团队空间端点用；成员校验由 TeamSpaceService 前置完成）。"""
        rows, total = await self.repo.list_team(
            team_id, page=page, page_size=page_size, status=status, keyword=keyword
        )
        return await self._to_summaries(self.repo, rows), total

    async def create_team_contest(
        self, user: User, team_id: uuid.UUID, body: object
    ) -> ContestSummary:
        """创建团队比赛（团队空间端点用；团队角色校验由 TeamSpaceService 前置完成）。

        contest_type='team' + team_id 落库；编排候选在公开比赛规则之上放开本团队题目。
        """
        return await self._create_contest(user, body, team_id=team_id)

    # ---------------- 榜单 ----------------

    async def board(
        self, contest_id: uuid.UUID, viewer: User | None = None, *, reveal: bool = False
    ) -> BoardOut:
        """榜单：实时榜与封榜快照分离（docs/contracts.md §9.4）。

        - 实时榜（contest_rankings）始终随判题更新，封榜期提交也计入；
        - 封榜时另存只读快照，普通用户封榜期读快照，不会提前看到封榜期结果；
        - 解冻 / 管理真实榜（reveal）读实时榜。
        两层 Redis 缓存互不影响：live 进行中 20s / 结束永久，frozen 24h；
        写路径在 DB commit 后失效对应 key（判题回写删 live/frozen，封榜/解冻删双 key）。
        `me` 与昵称按 viewer / 当前资料单独附加，不进入共享缓存。
        并发未命中以 Redis SETNX 重建锁防击穿，Redis 异常一律降级直查数据库。
        """
        contest = await self._get_contest(contest_id)
        await self._ensure_team_view(contest, viewer)
        if reveal:
            await self.require_manage(contest_id, viewer)
            return await self._attach_me(await self._live_board(contest), viewer)
        if contest.board_frozen:
            return await self._attach_me(await self._frozen_board(contest), viewer)
        return await self._attach_me(await self._live_board(contest), viewer)

    async def _live_board(self, contest: Contest) -> BoardOut:
        return await self._cached_board(
            contest, mode="live", ttl=self._live_board_ttl(contest)
        )

    async def _frozen_board(self, contest: Contest) -> BoardOut:
        """封榜快照：优先 Redis，其次数据库快照；旧数据缺失时按 cutoff 重建并固化。"""
        cache_key = _board_cache_key(contest.id, "frozen")
        cached = await self._load_board_cache(cache_key)
        if cached is not None:
            return cached
        snapshot = await self.repo.get_latest_board_snapshot(contest.id)
        if snapshot is not None:
            board = BoardOut(
                contest_id=contest.id,
                rule_type=contest.rule_type,
                board_frozen=True,
                rows=[BoardRow.model_validate(row) for row in snapshot.rows],
            )
        else:
            moment = _freeze_moment(contest)
            rows = await self._snapshot_rows(contest, moment)
            await self.repo.save_board_snapshot(
                contest.id,
                moment,
                [row.model_dump(mode="json") for row in rows],
            )
            board = BoardOut(
                contest_id=contest.id,
                rule_type=contest.rule_type,
                board_frozen=True,
                rows=rows,
            )
        await self._store_board_cache(
            contest,
            self._without_private_fields(board),
            mode="frozen",
            ttl=BOARD_CACHE_TTL_FINISHED,
        )
        return board

    async def _cached_board(
        self, contest: Contest, *, mode: str, ttl: int | None
    ) -> BoardOut:
        cache_key = _board_cache_key(contest.id, mode)
        cached = await self._load_board_cache(cache_key)
        if cached is not None:
            return cached
        lock_key = f"{cache_key}:lock"
        acquired = False
        try:
            try:
                acquired = bool(
                    await get_redis().set(
                        lock_key, "1", nx=True, ex=BOARD_CACHE_LOCK_TTL_SECONDS
                    )
                )
            except Exception:
                acquired = True  # Redis 异常：放弃互斥，正确性优先直算

            if not acquired:
                deadline = asyncio.get_running_loop().time() + BOARD_CACHE_LOCK_WAIT_SECONDS
                while asyncio.get_running_loop().time() < deadline:
                    await asyncio.sleep(0.1)
                    cached = await self._load_board_cache(cache_key)
                    if cached is not None:
                        return cached
                return await self._compute_board(contest)

            result = await self._compute_board(contest)
            await self._store_board_cache(
                contest, self._without_private_fields(result), mode=mode, ttl=ttl
            )
            return result
        finally:
            if acquired:
                try:
                    await get_redis().delete(lock_key)
                except Exception:
                    pass

    def _live_board_ttl(self, contest: Contest) -> int | None:
        if contest.status == ContestStatus.FINISHED:
            return None
        return BOARD_CACHE_TTL_RUNNING

    @staticmethod
    def _without_private_fields(board: BoardOut) -> BoardOut:
        """共享榜单缓存只存成绩与格子：剔除 me，昵称读时按当前资料补齐。"""
        return board.model_copy(
            update={
                "me": None,
                "rows": [
                    row.model_copy(update={"nickname": ""}) for row in board.rows
                ],
            }
        )

    async def _attach_me(self, board: BoardOut, viewer: User | None) -> BoardOut:
        """附加当前用户自己的榜单行：与共享榜单同源。

        未封榜时即实时成绩与真实排名；封榜后 `board.rows` 已是封榜快照，
        因此这里也只取自己的封榜成绩，**不暴露封榜期真实成绩**。
        管理角色查看真实榜直接读实时榜（`reveal=true`）。

        榜单昵称不写入缓存：这里用 users 当前昵称补齐，赛后改名立即反映。
        """
        await self._refresh_board_nicknames(board)
        board.me = (
            next((row for row in board.rows if row.user_id == viewer.id), None)
            if viewer is not None
            else None
        )
        return board

    async def _refresh_board_nicknames(self, board: BoardOut) -> None:
        """榜单展示字段不固化：按当前 users.nickname 批量回填（单次 IN 查询）。"""
        user_ids = [row.user_id for row in board.rows]
        if not user_ids:
            return
        nicknames = await self.submissions.list_user_nicknames(user_ids)
        for row in board.rows:
            row.nickname = nicknames.get(row.user_id, row.nickname)
        if board.me is not None:
            board.me.nickname = nicknames.get(board.me.user_id, board.me.nickname)


    async def _build_truth_board(self, contest: Contest) -> BoardOut:
        contest_problems = await self.repo.list_contest_problems(contest.id)
        subs = await self.submissions.list_contest_submissions(contest.id)
        nickname_of = await self.submissions.list_team_nicknames(contest.id)
        factor = int(
            await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )
        )
        rows, _cell_state = _aggregate_final_rows(
            contest, subs, contest_problems, factor, nickname_of
        )
        return BoardOut(
            contest_id=contest.id,
            rule_type=contest.rule_type,
            board_frozen=contest.board_frozen,
            rows=rows,
        )

    async def _load_board_cache(self, cache_key: str) -> BoardOut | None:
        try:
            raw = await get_redis().get(cache_key)
        except Exception:
            return None  # Redis 瞬断：降级直查数据库
        if raw is None:
            return None
        try:
            return BoardOut.model_validate_json(raw)
        except ValidationError:
            logger.warning("榜单缓存载荷损坏，回源重算 key=%s", cache_key)
            return None

    async def _store_board_cache(
        self, contest: Contest, result: BoardOut, *, mode: str, ttl: int | None
    ) -> None:
        try:
            await get_redis().set(
                _board_cache_key(contest.id, mode), result.model_dump_json(), ex=ttl
            )
        except Exception:
            logger.warning(
                "榜单缓存回填失败 contest_id=%s mode=%s（不影响本次返回）",
                contest.id,
                mode,
                exc_info=True,
            )

    async def invalidate_board_cache(self, contest_id: uuid.UUID) -> None:
        """公开失效端口：全量失效（保留给非判题写路径调用）。"""
        await self._invalidate_board_cache(contest_id)

    async def invalidate_live_board_cache(self, contest_id: uuid.UUID) -> None:
        """判题回写 commit 后失效实时榜缓存。"""
        await self._invalidate_live_cache(contest_id)

    async def invalidate_frozen_board_cache(self, contest_id: uuid.UUID) -> None:
        """迟到终态重建快照后 commit 再失效封榜缓存，消除旧快照回填竞态。"""
        await self._invalidate_frozen_cache(contest_id)

    async def _invalidate_board_cache(self, contest_id: uuid.UUID) -> None:
        """全量失效：封榜 / 解冻 / 状态切换（Redis 异常仅告警，TTL 兜底）。"""
        try:
            await get_redis().delete(
                _board_cache_key(contest_id, "live"),
                _board_cache_key(contest_id, "frozen"),
            )
        except Exception:
            logger.warning(
                "榜单缓存失效失败 contest_id=%s（等待 TTL 兜底）", contest_id, exc_info=True
            )

    async def _invalidate_live_cache(self, contest_id: uuid.UUID) -> None:
        """判题回写只失效实时榜；封榜快照不变，不应被普通榜读路径重建。"""
        try:
            await get_redis().delete(_board_cache_key(contest_id, "live"))
        except Exception:
            logger.warning(
                "实时榜缓存失效失败 contest_id=%s（等待 TTL 兜底）",
                contest_id,
                exc_info=True,
            )

    async def _invalidate_frozen_cache(self, contest_id: uuid.UUID) -> None:
        """迟到终态重建快照后失效封榜缓存（普通榜下次请求读新快照）。"""
        try:
            await get_redis().delete(_board_cache_key(contest_id, "frozen"))
        except Exception:
            logger.warning(
                "封榜快照缓存失效失败 contest_id=%s（等待 TTL 兜底）",
                contest_id,
                exc_info=True,
            )

    async def _invalidate_board_caches(self, contest_ids: list[uuid.UUID]) -> None:
        """批量全量失效（transition 状态推进后使用）。"""
        if not contest_ids:
            return
        try:
            r = get_redis()
            async with r.pipeline(transaction=False) as pipe:
                for contest_id in contest_ids:
                    pipe.delete(_board_cache_key(contest_id, "live"))
                    pipe.delete(_board_cache_key(contest_id, "frozen"))
                await pipe.execute()
        except Exception:
            logger.warning("榜单缓存批量失效失败（等待 TTL 兜底）", exc_info=True)

    async def _compute_board(self, contest: Contest) -> BoardOut:
        """实时榜装配：按赛制排序（ACM 通过数↓罚时↑；IOI 总分↓通过数↑）。

        封榜由 board() 选择只读快照，本方法只负责实时榜（contest_rankings）。
        """
        contest_problems = await self.repo.list_contest_problems(contest.id)
        rows = await self.rankings.list_rows_with_users(contest.id)

        # 预建索引：(user, problem) → 榜单行、user → 昵称、user 出现顺序
        # 避免逐格 next() 线性扫描（旧实现 O(users × rows) 嵌套，随规模二次增长）
        cell_by_key: dict[tuple[uuid.UUID, uuid.UUID], ContestRanking] = {}
        nickname_by_user: dict[uuid.UUID, str] = {}
        user_order: list[uuid.UUID] = []
        for row, user in rows:
            cell_by_key[(row.user_id, row.problem_id)] = row
            if row.user_id not in nickname_by_user:
                nickname_by_user[row.user_id] = user.nickname
                user_order.append(row.user_id)

        board_rows: list[BoardRow] = []
        for user_id in user_order:
            cells: list[BoardCell] = []
            for cp, _problem in contest_problems:
                rank_row = cell_by_key.get((user_id, cp.problem_id))
                cells.append(
                    BoardCell(
                        problem_id=cp.problem_id,
                        letter=cp.letter,
                        problem_score=cp.score,
                        accepted=rank_row.accepted if rank_row else False,
                        attempts=rank_row.attempts if rank_row else 0,
                        penalty=rank_row.penalty if rank_row else 0,
                        score=rank_row.score if rank_row else 0,
                        # 封榜快照 = 封榜时刻前的完整成绩，照常展示（不是隐藏整张榜）
                        is_frozen=False,
                        accepted_at=rank_row.accepted_at if rank_row else None,
                    )
                )
            board_rows.append(
                BoardRow(
                    rank=0,
                    user_id=user_id,
                    nickname=nickname_by_user[user_id],
                    solved=sum(1 for c in cells if c.accepted),
                    total_penalty=sum(c.penalty for c in cells),
                    total_score=sum(c.score for c in cells),
                    cells=cells,
                )
            )
        board_rows.sort(key=lambda r: _row_key(contest.rule_type, r))
        for index, row in enumerate(board_rows):
            row.rank = index + 1
        return BoardOut(
            contest_id=contest.id,
            rule_type=contest.rule_type,
            board_frozen=contest.board_frozen,
            rows=board_rows,
        )

    # ---------------- 判题挂钩（judge_jobs 终态调用） ----------------

    async def full_score_for(self, contest_id: uuid.UUID, problem_id: uuid.UUID) -> int | None:
        """单题满分基准（比赛上下文自持的计分知识，docs/contracts.md §9.4）。

        返回比赛配置的单题分值；未配置（<= 0）或题目不在比赛中返回 None（调用方用练习满分兜底）。
        判题上下文不直查 ContestProblem，经本方法获取。
        """
        contest_problem = await self.repo.get_contest_problem(contest_id, problem_id)
        if contest_problem is not None and contest_problem.score > 0:
            return contest_problem.score
        return None

    async def on_submission_finalized(self, submission: Submission, status: str) -> None:
        """判题终态回写端口：比赛提交的榜单条件更新（judge 上下文唯一入口）。

        内部委托 update_ranking_on_result；非比赛提交为无操作。
        """
        await self.update_ranking_on_result(submission, status)

    async def update_ranking_on_result(self, submission: Submission, status: str) -> None:
        """判题终态回写榜单（条件更新，docs/contracts.md §9.4）。

        仅统计比赛内正式提交：赛后补题与 system_error（平台故障）不计；
        封榜按「提交时刻」判定边界——封榜后提交才不入榜，封榜前提交的迟到终态
        仍计入封榜快照（封榜 = 只统计封榜时刻前的榜单，不是不统计榜单）。
        """
        if submission.submit_type != SubmitType.CONTEST or submission.contest_id is None:
            return
        if submission.is_after_contest or status == SubmissionStatus.SYSTEM_ERROR:
            return
        contest = await self.repo.get_by_id(submission.contest_id)
        if contest is None:
            return
        # 实时榜始终更新（含封榜期提交）；普通用户封榜期读的是封榜时刻快照，
        # 不会因此提前看到封榜期结果（docs/contracts.md §9.4）。

        user_id = submission.user_id
        problem_id = submission.problem_id
        await self.rankings.ensure_row(contest.id, user_id, problem_id, frozen=False)

        if contest.rule_type == RuleType.ACM:
            if status == SubmissionStatus.ACCEPTED:
                row = await self.rankings.get_row(contest.id, user_id, problem_id)
                if row is None or row.accepted:
                    return  # 幂等：已通过的重复结果不再计罚时
                factor = int(
                    await self.config.get_value(
                        "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
                    )
                )
                submitted_at = _aware(submission.created_at)
                elapsed = int(
                    (submitted_at - _aware(contest.start_time)).total_seconds() // 60
                )
                if elapsed < 0:
                    elapsed = 0
                await self.rankings.mark_accepted(
                    contest.id,
                    user_id,
                    problem_id,
                    accepted_at=submitted_at,
                    penalty=elapsed + row.attempts * factor,
                )
            else:
                await self.rankings.increment_attempts(contest.id, user_id, problem_id)
        else:  # IOI
            await self.rankings.bump_score(
                contest.id, user_id, problem_id, int(submission.score or 0)
            )
            if status != SubmissionStatus.ACCEPTED:
                await self.rankings.increment_attempts(contest.id, user_id, problem_id)
        await self._invalidate_live_cache(contest.id)
        if contest.board_frozen and _aware(submission.created_at) < _freeze_moment(contest):
            # 封榜前提交、封榜后才出终态：实时榜与封榜快照都要补上
            await self._rebuild_frozen_snapshot(contest)

    # ---------------- 封榜 / 解冻 / 状态推进 ----------------

    async def unfreeze(self, user: User, contest_id: uuid.UUID) -> ContestSummary:
        """手动解冻（admin）：从 submissions 权威重算榜单，回填封榜期间结果。

        仅赛后可执行（running 时返回 3002）——封榜是赛时公平性机制，
        赛中解冻会提前泄露封榜期提交结果；比赛结束前榜单保持冻结快照。
        """
        contest = await self.require_manage(contest_id, user)
        if contest.status == ContestStatus.RUNNING:
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛进行中不可解冻榜单", 409)
        if not contest.board_frozen:
            raise APIError(RESOURCE_STATE_CONFLICT, "榜单未处于冻结中", 409)
        await self._recompute_rankings(contest)
        contest.board_frozen = False
        # 先提交后失效：消除「先删缓存后提交」的回填旧榜竞态（docs/operations.md）
        await self.db.commit()
        await self._invalidate_board_cache(contest.id)
        return await self._to_summary(self.repo, contest)

    async def update_announcement(
        self, user: User, contest_id: uuid.UUID, body: AnnouncementUpdate
    ) -> ContestSummary:
        """更新比赛公告（admin / 团队管理角色；赛时受控编辑）。

        空字符串 = 清空公告（详情页公告条随之隐藏）。
        """
        contest = await self.require_manage(contest_id, user)
        content = body.announcement.strip()
        contest.announcement = content or None
        contest.announcement_updated_at = _now()
        await self.db.flush()
        return await self._to_summary(self.repo, contest)

    async def delay_start(
        self, user: User, contest_id: uuid.UUID, body: ContestDelayStart
    ) -> ContestSummary:
        """赛前延迟开赛：开始 / 结束 / 封榜时间整体后移，比赛时长与封榜相对位置不变。

        仅 scheduled 可执行（赛中延长结束请用 extend，已结束不可）；报名窗口不随之平移。
        """
        contest = await self.require_manage(contest_id, user)
        if contest.status != ContestStatus.SCHEDULED:
            raise APIError(RESOURCE_STATE_CONFLICT, "仅未开始的比赛可延迟开赛", 409)
        delta = timedelta(minutes=body.minutes)
        new_start = _aware(contest.start_time) + delta
        if new_start <= _now():
            raise APIError(PARAM_FORMAT_INVALID, "延迟后的开始时间必须晚于当前时刻", 400)
        contest.start_time = new_start
        contest.end_time = _aware(contest.end_time) + delta
        if contest.freeze_time is not None:
            contest.freeze_time = _aware(contest.freeze_time) + delta
        await self.db.flush()
        return await self._to_summary(self.repo, contest)

    async def extend(self, user: User, contest_id: uuid.UUID, body: ContestExtend) -> ContestSummary:
        """赛时延时：把结束时间推后；仅比赛进行中可用（结束即终态，不重开）。

        赛前请走 PUT 编辑；结束后不可延时——补题已按快照标记，重开会与计分 / 封榜口径冲突。
        新结束时间必须晚于当前结束时间且晚于现在。
        """
        contest = await self.require_manage(contest_id, user)
        if contest.status == ContestStatus.SCHEDULED:
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛未开始，请使用赛前管理修改时间", 409)
        if contest.status == ContestStatus.FINISHED:
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛已结束，不可延时", 409)
        new_end = _aware(body.end_time)
        now = _now()
        current_end = _aware(contest.end_time)
        if new_end <= current_end:
            raise APIError(PARAM_FORMAT_INVALID, "新结束时间必须晚于当前结束时间", 400)
        if new_end <= now:
            raise APIError(PARAM_FORMAT_INVALID, "新结束时间必须晚于当前时刻", 400)
        if new_end <= _aware(contest.start_time):
            raise APIError(PARAM_FORMAT_INVALID, "结束时间必须晚于开始时间", 400)
        contest.end_time = new_end

        await self.db.flush()
        return await self._to_summary(self.repo, contest)

    async def update_freeze_time(
        self, user: User, contest_id: uuid.UUID, body: FreezeTimeUpdate
    ) -> ContestSummary:
        """调整封榜时间（赛前 / 赛中、尚未封榜时）；null = 取消封榜。

        已封榜或已结束不可改。若新封榜时刻已到且比赛进行中，立即封榜。
        """
        contest = await self.require_manage(contest_id, user)
        if contest.status == ContestStatus.FINISHED:
            raise APIError(RESOURCE_STATE_CONFLICT, "比赛已结束，不可调整封榜时间", 409)
        if contest.board_frozen:
            raise APIError(RESOURCE_STATE_CONFLICT, "已封榜，不可再调整封榜时间", 409)
        start = _aware(contest.start_time)
        end = _aware(contest.end_time)
        freeze_at = _aware(body.freeze_time) if body.freeze_time is not None else None
        if freeze_at is not None and not (start < freeze_at <= end):
            raise APIError(
                PARAM_FORMAT_INVALID, "封榜时间必须晚于开始时间且不晚于结束时间", 400
            )
        contest.freeze_time = freeze_at
        now = _now()
        if (
            freeze_at is not None
            and contest.status == ContestStatus.RUNNING
            and freeze_at <= now
        ):
            contest.board_frozen = True
            contest.frozen_at = freeze_at
            await self._snapshot_board(contest, frozen_at=freeze_at)
            # 先提交后失效：封榜快照落库后再删缓存，避免旧榜回填
            await self.db.commit()
            await self._invalidate_board_cache(contest.id)
        else:
            await self.db.flush()
        return await self._to_summary(self.repo, contest)

    async def _snapshot_board(
        self, contest: Contest, *, frozen_at: datetime | None = None
    ) -> None:
        """封榜时按提交时间 cutoff 生成只读快照；实时榜继续更新，解冻直接切回实时榜。"""
        moment = _aware(frozen_at) if frozen_at is not None else _freeze_moment(contest)
        rows = await self._snapshot_rows(contest, moment)
        await self.repo.save_board_snapshot(
            contest.id,
            moment,
            [row.model_dump(mode="json") for row in rows],
        )

    async def _rebuild_frozen_snapshot(self, contest: Contest) -> None:
        """封榜前提交的迟到终态到达：按封榜边界重建快照（缓存由调用方 commit 后失效）。"""
        moment = _freeze_moment(contest)
        rows = await self._snapshot_rows(contest, moment)
        await self.repo.save_board_snapshot(
            contest.id,
            moment,
            [row.model_dump(mode="json") for row in rows],
        )

    async def _snapshot_rows(
        self, contest: Contest, cutoff: datetime
    ) -> list[BoardRow]:
        """按 `created_at < cutoff` 聚合封榜快照行：迟到终态只要提交在 cutoff 前即计入。"""
        contest_problems = await self.repo.list_contest_problems(contest.id)
        subs = await self.submissions.list_contest_submissions(contest.id)
        moment = _aware(cutoff)
        subs = [s for s in subs if _aware(s.created_at) < moment]
        factor = int(
            await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )
        )
        rows, _cell_state = _aggregate_final_rows(
            contest, subs, contest_problems, factor, {}
        )
        for row in rows:
            row.nickname = ""
        return rows

    async def _recompute_rankings(self, contest: Contest, *, before: datetime | None = None) -> None:
        """重算榜单：以 submissions 为唯一事实源重建 (user, problem) 行。

        before 非空 = 封榜快照：只统计该时刻「之前提交」的终态提交（封榜后的提交
        不入榜，直到解冻后全量重算回填）。聚合口径统一走 _aggregate_cells（与
        _aggregate_final_rows 同源）；ACM：attempts = 首次通过前的错误提交数
        （非 system_error），penalty = 分钟差 + attempts × 系数；IOI：score = 各题历史最高分。
        """
        subs = await self.submissions.list_contest_submissions(contest.id)
        if before is not None:
            moment = _aware(before)
            subs = [s for s in subs if _aware(s.created_at) < moment]
        factor = int(
            await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )
        )
        aggregated = _aggregate_cells(contest, subs, factor)
        fresh: list[ContestRanking] = []
        for (user_id, problem_id), (state, first_accepted) in aggregated.items():
            # 提交分数按赛制原生派生（ACM 二值 / IOI 部分计分），取组内最高即为该题得分
            fresh.append(
                ContestRanking(
                    contest_id=contest.id,
                    user_id=user_id,
                    problem_id=problem_id,
                    accepted=state.accepted,
                    accepted_at=first_accepted.created_at if first_accepted else None,
                    attempts=state.attempts,
                    penalty=state.penalty,
                    score=state.score,
                    is_frozen=False,
                )
            )
        await self.rankings.delete_rows(contest.id)
        await self.rankings.add_rows(fresh)

    # ---------------- 滚榜（赛后大屏工具；只读，不改变榜单状态） ----------------

    async def scoreboard_show(self, user: User, contest_id: uuid.UUID) -> ScoreboardShowOut:
        """滚榜数据包：冻结快照榜（起点）+ 最终榜（终点）+ 封榜期提交揭晓序列。

        管理角色专用（require_manage）；**仅 ACM**——IOI 是部分分制，没有「过 / 没过」
        的翻盘叙事，滚榜揭晓失去意义，直接 3002 拒绝（与前端入口禁用一致）。
        不落库、不解冻。两端都由 submissions 现算且同一聚合口径：起点只取封榜时刻前
        的提交，终点取全部，二者之差即揭晓序列。封榜时刻以 frozen_at 为界，
        历史数据缺失时回退封榜配置 freeze_time。
        """
        contest = await self.require_manage(contest_id, user)
        if contest.rule_type != RuleType.ACM:
            raise APIError(RESOURCE_STATE_CONFLICT, "滚榜仅支持 ACM 赛制", 409)
        contest_problems = await self.repo.list_contest_problems(contest.id)
        items = sorted(
            (
                ContestProblemItemOut(
                    problem_id=cp.problem_id, letter=cp.letter, score=cp.score,
                    sort_order=cp.sort_order, title=problem.title,
                )
                for cp, problem in contest_problems
            ),
            key=lambda i: i.sort_order,
        )

        # 揭晓边界 = 封榜时刻（frozen_at；历史数据缺失时按 freeze_time 推导，
        # 从未封榜则回退开赛时刻 = 从空榜开始滚）
        if contest.frozen_at is not None:
            freeze_moment = _aware(contest.frozen_at)
        else:
            freeze_moment = (
                _aware(contest.freeze_time) if contest.freeze_time else _aware(contest.start_time)
            )

        # 终点：以 submissions 为唯一事实源现算最终榜（不落库）
        subs = await self.submissions.list_contest_submissions(contest.id)
        nickname_of = await self.submissions.list_team_nicknames(contest.id)
        factor = int(
            await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )
        )
        final_rows, _cell_state = _aggregate_final_rows(
            contest, subs, contest_problems, factor, nickname_of
        )

        # 起点：同一聚合口径只取封榜前提交，与 base 的封榜快照严格同源。
        # 不读 board()——未封榜 / 已解冻时它返回实时榜，会让起点等于终点、
        # 揭晓序列把同一批提交再放一遍（重复计数）。
        base_rows, _base_state = _aggregate_final_rows(
            contest,
            [s for s in subs if _aware(s.created_at) < freeze_moment],
            contest_problems,
            factor,
            nickname_of,
        )

        # 揭晓序列：封榜期终态提交
        pending = [
            s
            for s in subs
            if s.status
            not in (SubmissionStatus.PENDING, SubmissionStatus.JUDGING, SubmissionStatus.SYSTEM_ERROR)
            and _aware(s.created_at) >= freeze_moment
        ]
        steps = build_reveal_steps(pending, final_rows, base_rows, nickname_of)

        return ScoreboardShowOut(
            contest_id=contest.id,
            title=contest.title,
            rule_type=contest.rule_type,
            board_frozen=contest.board_frozen,
            frozen_at=contest.frozen_at,
            problems=items,
            base_rows=base_rows,
            final_rows=final_rows,
            steps=steps,
        )

    async def transition(self) -> None:
        """周期状态推进：开赛 → running；封榜（自动）；结束 → finished（不自动解冻）。

        解冻由 admin 手动触发（unfreeze），结束后榜单保持冻结快照直到人工解冻。
        本方法运行在独立后台会话（init_app.contest_transition_loop），
        请求级 get_db 不会为其提交，故由本方法显式 commit。
        """
        now = _now()
        # 开赛
        await self.repo.start_due_contests(now)
        # 封榜：到达封榜时间（freeze_time <= now，repo 直接筛出候选）。
        # 快照 cutoff 用配置的 freeze_time 而非调度执行时刻，避免巡检延迟多算封榜期提交。
        freezing = await self.repo.list_freeze_candidates(now)
        if freezing:
            freeze_moments = {
                c.id: _aware(c.freeze_time) if c.freeze_time else now for c in freezing
            }
            await self.repo.freeze_contests(list(freeze_moments), now)
            for contest in freezing:
                contest.frozen_at = freeze_moments[contest.id]
                await self._snapshot_board(contest, frozen_at=freeze_moments[contest.id])
        # 结束（不自动解冻：真实榜单回填由人工解冻触发）
        await self.repo.finish_due_contests(now)
        await self.db.commit()
        # 封榜改变 board_frozen 快照标记，commit 后失效对应榜单缓存（并发读不可见未提交数据）
        if freezing:
            await self._invalidate_board_caches([c.id for c in freezing])


async def is_problem_locked_by_running_contest(db: AsyncSession, problem_id: uuid.UUID) -> bool:
    """题目是否被进行中的比赛引用。

    跨上下文只经本公开函数查询（architecture.md：跨模块只 import 对方
    service / repository 的公开类与函数），不读取 contest 聚合模型。
    """
    return await ContestRepository(db).is_problem_in_running_contest(problem_id)
