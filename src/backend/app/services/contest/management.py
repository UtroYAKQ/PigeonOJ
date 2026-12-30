"""比赛域管理：建赛 / 编辑 / 编排 / 团队比赛 / 赛时生命周期。"""
from __future__ import annotations
import logging
import re
import uuid
from datetime import datetime, timedelta
from app.access import contest_phase
from app.core.exceptions import APIError, PARAM_FORMAT_INVALID, RESOURCE_STATE_CONFLICT
from app.enums import (
    ContestStatus,
    ContestType,
    RuleType,
)
from app.models.contest import Contest, ContestProblem
from app.models.user import User
from app.schemas.contest import (
    AnnouncementUpdate,
    ContestCreate,
    ContestDelayStart,
    ContestExtend,
    
    ContestSummary,
    ContestUpdate,
    FreezeTimeUpdate,
)
from app.utils.datetime import ensure_utc as _aware, utcnow as _now
from app.services.contest.scoring import (
    _letter,
)

ANNOUNCEMENT_EDITABLE_FIELDS: set[str] = {"announcement"}
logger = logging.getLogger(__name__)

class ContestManagementCases:

    async def _create_contest(
        self, user: User, body: ContestCreate, *, team_id: uuid.UUID | None = None
    ) -> ContestSummary:
        """建赛唯一实现：公开赛（team_id=None）与团队赛仅 contest_type / team_id / 编排候选范围不同。"""
        self._validate_times(
            body.start_time, body.end_time, body.register_start_time, body.register_end_time
        )
        await self._validate_problem_ids(
            [p.problem_id for p in body.problems], viewer_id=user.id, team_id=team_id
        )
        contest = await self.repo.create(
            Contest(
                title=body.title.strip(),
                description=body.description,
                logo=body.logo,
                identifier_prompt=body.identifier_prompt,
                contest_type=ContestType.TEAM if team_id is not None else ContestType.PUBLIC,
                visibility=body.visibility,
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
        await self.require_site_admin(user)
        return await self._create_contest(user, body)

    async def update(
        self, contest_id: uuid.UUID, user: User, body: ContestUpdate
    ) -> ContestSummary:
        contest = await self.require_manage(user, contest_id, for_update=True)
        phase = contest_phase(contest, _now())
        if "identifier_prompt" in body.model_fields_set:
            if body.identifier_prompt != contest.identifier_prompt:
                counts = await self.repo.count_registrations([contest.id])
                if counts.get(contest.id) or phase != ContestStatus.SCHEDULED:
                    raise APIError(RESOURCE_STATE_CONFLICT, "已有选手报名或比赛已开始，不可变更参赛标识要求", 409)
                contest.identifier_prompt = body.identifier_prompt
        # 赛时守卫：比赛开始后结构性信息冻结（docs/contracts.md §9 状态守卫节）——
        # 影响比赛公平 / 结构的字段一律拒绝；赛中调整走受控端点（公告 / 延时 / 封榜时间）。
        # 守卫字段从 ContestUpdate 模型定义推导（杜绝与 schema 脱节的「魔法字段清单」）：
        # 即「全部字段 - 公告类」，freeze_time 的显式 null（取消封榜）同样计入
        if phase != ContestStatus.SCHEDULED:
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
        if body.visibility is not None and body.visibility != contest.visibility:
            contest.visibility = body.visibility
            contest.invite_token_hash = None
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
            await self._validate_problem_ids(
                [p.problem_id for p in body.problems], viewer_id=user.id, team_id=contest.team_id, contest_id=contest.id
            )
            await self._replace_problems(
                contest.id, body.problems, rule_type=body.rule_type or contest.rule_type
            )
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


    async def create_team_contest(
        self, user: User, team_id: uuid.UUID, body: object
    ) -> ContestSummary:
        """创建团队比赛（团队空间端点用；团队角色校验由各域团队用例前置完成）。

        contest_type='team' + team_id 落库；编排候选为已发布的全站公开题和本团队已引用题。
        """
        return await self._create_contest(user, body, team_id=team_id)

    async def unfreeze(self, user: User, contest_id: uuid.UUID) -> ContestSummary:
        """手动解冻（admin）：从 submissions 权威重算榜单，回填封榜期间结果。

        仅赛后可执行（running 时返回 3002）——封榜是赛时公平性机制，
        赛中解冻会提前泄露封榜期提交结果；比赛结束前榜单保持冻结快照。
        """
        contest = await self.require_manage(user, contest_id)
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
        contest = await self.require_manage(user, contest_id)
        # Preserve intentional Markdown first-line ideographic spacing, while
        # still trimming ordinary whitespace and treating blank content as empty.
        content = re.sub(r"^[^\S\u3000]+", "", body.announcement.rstrip())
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
        contest = await self.require_manage(user, contest_id, for_update=True)
        now = _now()
        if contest_phase(contest, now) != ContestStatus.SCHEDULED:
            raise APIError(RESOURCE_STATE_CONFLICT, "仅未开始的比赛可延迟开赛", 409)
        delta = timedelta(minutes=body.minutes)
        new_start = _aware(contest.start_time) + delta
        if new_start <= now:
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
        contest = await self.require_manage(user, contest_id)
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
        contest = await self.require_manage(user, contest_id)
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

    async def transition(self) -> None:
        """周期状态推进：开赛 → running；封榜（自动）；结束 → finished（不自动解冻）。

        解冻由 admin 手动触发（unfreeze），结束后榜单保持冻结快照直到人工解冻。
        本方法运行在独立后台会话（init_app.contest_transition_loop），
        请求级 get_db 不会为其提交，故由本方法显式 commit。
        """
        now = _now()
        # 开赛
        await self.lifecycle.start_due_contests(now)
        # 封榜：到达封榜时间（freeze_time <= now，repo 直接筛出候选）。
        # 快照 cutoff 用配置的 freeze_time 而非调度执行时刻，避免巡检延迟多算封榜期提交。
        freezing = await self.lifecycle.list_freeze_candidates(now)
        if freezing:
            freeze_moments = {
                c.id: _aware(c.freeze_time) if c.freeze_time else now for c in freezing
            }
            await self.lifecycle.freeze_contests(list(freeze_moments), now)
            for contest in freezing:
                contest.frozen_at = freeze_moments[contest.id]
                await self._snapshot_board(contest, frozen_at=freeze_moments[contest.id])
        # 结束（不自动解冻：真实榜单回填由人工解冻触发）
        await self.lifecycle.finish_due_contests(now)
        await self.db.commit()
        # 封榜改变 board_frozen 快照标记，commit 后失效对应榜单缓存（并发读不可见未提交数据）
        if freezing:
            await self._invalidate_board_caches([c.id for c in freezing])


    @staticmethod
    def _validate_times(start: datetime, end: datetime, reg_start: datetime, reg_end: datetime) -> None:
        if _aware(start) >= _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "结束时间必须晚于开始时间", 400)
        if _aware(reg_start) > _aware(reg_end):
            raise APIError(PARAM_FORMAT_INVALID, "报名开始时间不能晚于报名截止时间", 400)
        if _aware(reg_end) > _aware(end):
            raise APIError(PARAM_FORMAT_INVALID, "报名截止不能晚于比赛结束", 400)

    async def _validate_problem_ids(
        self, problem_ids: list[uuid.UUID], *, viewer_id: uuid.UUID, team_id: uuid.UUID | None = None,
        contest_id: uuid.UUID | None = None,
    ) -> None:
        """按比赛类型校验已发布题目，范围与候选搜索一致（docs/contracts.md §3.3）。"""
        seen = list(dict.fromkeys(problem_ids))
        found = await self.repo.list_arrangeable(seen, team_id=team_id, viewer_id=viewer_id, contest_id=contest_id)
        if len(found) != len(seen):
            raise APIError(PARAM_FORMAT_INVALID, "题目未发布或不可见，不可加入比赛", 400)
