"""比赛域榜单：实时榜 / 封榜快照 / 缓存 / 排名回写与计分端口。"""
from __future__ import annotations
import asyncio
import logging
import uuid
from datetime import datetime
from pydantic import ValidationError
from app.core.exceptions import APIError, RESOURCE_STATE_CONFLICT
from app.core.redis import RANK_CONTEST_KEY_PREFIX, get_redis
from app.enums import (
    ContestStatus,
    RuleType,
    SubmissionStatus,
    SubmitType,
)
from app.models.contest import Contest, ContestRanking
from app.models.judge import Submission
from app.models.user import User
from app.schemas.contest import (
    BoardCell,
    BoardOut,
    BoardRow,
    ContestProblemItemOut,
    ScoreboardShowOut,
)
from app.utils.datetime import ensure_utc as _aware
from app.services.contest.scoring import (
    _aggregate_cells,
    _aggregate_final_rows,
    _freeze_moment,
    _row_key,
    build_reveal_steps,
)

DEFAULT_PENALTY_FACTOR_MINUTES = 20
BOARD_CACHE_TTL_RUNNING = 20
BOARD_CACHE_TTL_FROZEN = 24 * 3600
BOARD_CACHE_TTL_FINISHED = 300
BOARD_CACHE_LOCK_TTL_SECONDS = 10
BOARD_CACHE_LOCK_WAIT_SECONDS = 3
logger = logging.getLogger(__name__)

# Invalidations revoke in-flight cache fills as well as deleting the cached payload.
# The unique owner prevents an expired reader from publishing or releasing a successor's lock.
# Legacy finished boards had no TTL. Discard rather than trust a possibly stale value.
_READ_FINISHED = """
if redis.call('TTL', KEYS[1]) == -1 then
    redis.call('DEL', KEYS[1])
    return false
end
return redis.call('GET', KEYS[1])
"""
_PUBLISH_IF_OWNER = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3])
end
return false
"""
_RELEASE_IF_OWNER = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


def _board_cache_key(contest_id: uuid.UUID, mode: str = "live") -> str:
    """榜单缓存 key：live=实时榜 / frozen=封榜快照，两者互不影响。"""
    return f"{RANK_CONTEST_KEY_PREFIX}{contest_id}:{mode}"

class ContestBoardCases:
    async def board(
        self, contest_id: uuid.UUID, viewer: User | None = None, *, reveal: bool = False
    ) -> BoardOut:
        """榜单：实时榜与封榜快照分离（docs/contracts.md §9.4）。

        - 实时榜（contest_rankings）始终随判题更新，封榜期提交也计入；
        - 封榜时另存只读快照，普通用户封榜期读快照，不会提前看到封榜期结果；
        - 解冻 / 管理真实榜（reveal）读实时榜。
        两层 Redis 缓存互不影响：live 进行中 20s / 结束 5min，frozen 24h；
        写路径在 DB commit 后失效对应 key（判题回写删 live/frozen，封榜/解冻删双 key）。
        `me` 与昵称按 viewer / 当前资料单独附加，不进入共享缓存。
        并发未命中以 Redis SETNX 重建锁防击穿，Redis 异常一律降级直查数据库。
        """
        contest = await self._get_contest(contest_id)
        await self._ensure_team_view(contest, viewer)
        if reveal:
            await self.require_manage(viewer, contest_id)
        board = (await self._frozen_board(contest) if contest.board_frozen and not reveal
                 else await self._live_board(contest))
        # Only this formal contest's authorized board receives registration identifiers;
        # virtual replays, shared score caches and durable score snapshots never do.
        if contest.identifier_prompt is not None and board.rows:
            identifiers = await self.repo.list_participant_identifiers(contest.id, [row.user_id for row in board.rows])
            for row in board.rows:
                row.participant_identifier = identifiers.get(row.user_id)
        return await self._attach_me(board, viewer)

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
        snapshot = await self.rankings.get_latest_board_snapshot(contest.id)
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
            await self.rankings.save_board_snapshot(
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
            ttl=BOARD_CACHE_TTL_FROZEN,
        )
        return board

    async def _cached_board(
        self, contest: Contest, *, mode: str, ttl: int
    ) -> BoardOut:
        cache_key = _board_cache_key(contest.id, mode)
        cached = await self._load_board_cache(cache_key, discard_permanent=ttl == BOARD_CACHE_TTL_FINISHED)
        if cached is not None:
            return cached
        lock_key = f"{cache_key}:lock"
        token = uuid.uuid4().hex
        acquired = False
        try:
            try:
                acquired = bool(
                    await get_redis().set(
                        lock_key, token, nx=True, ex=BOARD_CACHE_LOCK_TTL_SECONDS
                    )
                )
            except Exception:
                return await self._compute_board(contest)  # 无有效锁：直算，不回填

            if not acquired:
                deadline = asyncio.get_running_loop().time() + BOARD_CACHE_LOCK_WAIT_SECONDS
                while asyncio.get_running_loop().time() < deadline:
                    await asyncio.sleep(0.1)
                    cached = await self._load_board_cache(cache_key, discard_permanent=ttl == BOARD_CACHE_TTL_FINISHED)
                    if cached is not None:
                        return cached
                return await self._compute_board(contest)

            result = await self._compute_board(contest)
            # 实时榜此时尚未附加昵称与 me，无需逐行复制。
            try:
                await get_redis().eval(
                    _PUBLISH_IF_OWNER, 2, lock_key, cache_key, token,
                    result.model_dump_json(), ttl,
                )
            except Exception:
                logger.warning("实时榜缓存回填失败 contest_id=%s", contest.id, exc_info=True)
            return result
        finally:
            if acquired:
                try:
                    await get_redis().eval(_RELEASE_IF_OWNER, 1, lock_key, token)
                except Exception:
                    pass

    def _live_board_ttl(self, contest: Contest) -> int:
        if contest.status == ContestStatus.FINISHED:
            return BOARD_CACHE_TTL_FINISHED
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


    async def _load_board_cache(
        self, cache_key: str, *, discard_permanent: bool = False,
    ) -> BoardOut | None:
        try:
            if discard_permanent:
                raw = await get_redis().eval(_READ_FINISHED, 1, cache_key)
            else:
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


    async def invalidate_live_board_cache(self, contest_id: uuid.UUID) -> None:
        """判题回写 commit 后失效实时榜缓存。"""
        await self._invalidate_live_cache(contest_id)

    async def invalidate_frozen_board_cache(self, contest_id: uuid.UUID) -> None:
        """迟到终态重建快照后 commit 再失效封榜缓存，消除旧快照回填竞态。"""
        await self._invalidate_frozen_cache(contest_id)

    async def _invalidate_board_cache(self, contest_id: uuid.UUID) -> None:
        """全量失效：封榜 / 解冻 / 状态切换（Redis 异常仅告警，TTL 兜底）。"""
        try:
            live = _board_cache_key(contest_id, "live")
            await get_redis().delete(live, f"{live}:lock", _board_cache_key(contest_id, "frozen"))
        except Exception:
            logger.warning(
                "榜单缓存失效失败 contest_id=%s（等待 TTL 兜底）", contest_id, exc_info=True
            )

    async def _invalidate_live_cache(self, contest_id: uuid.UUID) -> None:
        """判题回写只失效实时榜；封榜快照不变，不应被普通榜读路径重建。"""
        try:
            key = _board_cache_key(contest_id, "live")
            await get_redis().delete(key, f"{key}:lock")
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
                    live = _board_cache_key(contest_id, "live")
                    pipe.delete(live, f"{live}:lock", _board_cache_key(contest_id, "frozen"))
                await pipe.execute()
        except Exception:
            logger.warning("榜单缓存批量失效失败（等待 TTL 兜底）", exc_info=True)

    async def _compute_board(self, contest: Contest) -> BoardOut:
        """实时榜装配：按赛制排序（ACM 通过数↓罚时↑；IOI 总分↓通过数↑）。

        封榜由 board() 选择只读快照，本方法只负责实时榜（contest_rankings）。
        """
        contest_problems = await self.repo.list_contest_problems(contest.id)
        rows = await self.rankings.list_rows(contest.id)

        # 与缓存命中路径共用 _attach_me 的批量昵称查询，避免每个计分格重复加载用户。
        cell_by_key = {(row.user_id, row.problem_id): row for row in rows}
        user_order = dict.fromkeys(row.user_id for row in rows)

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
                    nickname="",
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

    async def full_score_for(self, contest_id: uuid.UUID, problem_id: uuid.UUID) -> int | None:
        """单题满分基准（比赛上下文自持的计分知识，docs/contracts.md §9.4）。

        返回比赛配置的单题分值；未配置（<= 0）或题目不在比赛中返回 None（调用方用练习满分兜底）。
        判题上下文不直查 ContestProblem，经本方法获取。
        """
        contest_problem = await self.repo.get_contest_problem(contest_id, problem_id)
        if contest_problem is not None and contest_problem.score > 0:
            return contest_problem.score
        return None

    async def on_submission_finalized(
        self, submission: Submission, status: str, *, defer_frozen_rebuild: bool = False
    ) -> bool:
        """判题终态回写榜单（按提交时刻重算单格，docs/contracts.md §9.4）。

        仅统计比赛内正式提交：赛后补题与 system_error（平台故障）不计；
        封榜按「提交时刻」判定边界——封榜后提交才不入榜，封榜前提交的迟到终态
        仍计入封榜快照（封榜 = 只统计封榜时刻前的榜单，不是不统计榜单）。

        返回 True 表示需要重建封榜快照（defer_frozen_rebuild=True 时由调用方
        commit 后异步调度；False 时本方法内同步重建，保持既有调用语义）。
        """
        if submission.submit_type != SubmitType.CONTEST or submission.contest_id is None:
            return False
        if submission.contest_phase != "official":
            return False
        contest = await self.repo.get_by_id(submission.contest_id)
        if contest is None:
            return False
        # 实时榜始终更新（含封榜期提交）；普通用户封榜期读的是封榜时刻快照，
        # 不会因此提前看到封榜期结果（docs/contracts.md §9.4）。

        # 同一选手同一题的多个判题结果可能逆序抵达。只锁当前格，并在持锁后
        # 读取该格正式提交（READ COMMITTED）：按提交时刻复用封榜/解冻的聚合，
        # 不依赖回包顺序，也不扫描全场。提交终态与格子更新仍在同一事务。
        row = await self.rankings.lock_live_cell(
            contest.id, submission.user_id, submission.problem_id,
            create=status != SubmissionStatus.SYSTEM_ERROR,
        )
        if row is None:
            # 只有平台故障、从未形成成绩的格子不建行，避免产生零分选手。
            return False
        if not row.is_frozen:
            cell = (row.user_id, row.problem_id)
            subs = await self.submissions.list_contest_submissions(contest.id, cell=cell)
            factor = int(await self.config.get_value(
                "contest", "contest.penalty_factor_minutes", DEFAULT_PENALTY_FACTOR_MINUTES
            )) if contest.rule_type == RuleType.ACM else 0
            aggregated = _aggregate_cells(contest, subs, factor).get(cell)
            if aggregated is None:
                # 更正后已无任何有效终态，撤销旧格，而非继续显示旧成绩。
                await self.db.delete(row)
            else:
                state, first = aggregated
                row.accepted = state.accepted
                row.accepted_at = first.created_at if first else None
                row.attempts = state.attempts
                row.penalty = state.penalty
                row.score = state.score
        await self._invalidate_live_cache(contest.id)
        if not (contest.board_frozen and _aware(submission.created_at) < _freeze_moment(contest)):
            return False
        if defer_frozen_rebuild:
            return True
        # 封榜前提交、封榜后才出终态：实时榜与封榜快照都要补上
        await self._rebuild_frozen_snapshot(contest)
        return False

    async def update_ranking_on_result(self, submission: Submission, status: str) -> None:
        """兼容历史调用名（测试与旧内部入口）：等价 on_submission_finalized。"""
        await self.on_submission_finalized(submission, status)

    def schedule_frozen_rebuild(self, contest_id: uuid.UUID) -> None:
        """迟到终态只登记后台重建：commit 后调用，不阻塞结果事务与上行泵。"""
        _schedule_frozen_rebuild(contest_id)

    async def _snapshot_board(
        self, contest: Contest, *, frozen_at: datetime | None = None
    ) -> None:
        """封榜时按提交时间 cutoff 生成只读快照；实时榜继续更新，解冻直接切回实时榜。"""
        moment = _aware(frozen_at) if frozen_at is not None else _freeze_moment(contest)
        rows = await self._snapshot_rows(contest, moment)
        await self.rankings.save_board_snapshot(
            contest.id,
            moment,
            [row.model_dump(mode="json") for row in rows],
        )

    async def _rebuild_frozen_snapshot(self, contest: Contest) -> None:
        """封榜前提交的迟到终态到达：按封榜边界重建快照（缓存由调用方 commit 后失效）。"""
        moment = _freeze_moment(contest)
        rows = await self._snapshot_rows(contest, moment)
        await self.rankings.save_board_snapshot(
            contest.id,
            moment,
            [row.model_dump(mode="json") for row in rows],
        )

    async def _snapshot_rows(
        self, contest: Contest, cutoff: datetime
    ) -> list[BoardRow]:
        """按 `created_at < cutoff` 聚合封榜快照行：迟到终态只要提交在 cutoff 前即计入。"""
        contest_problems = await self.repo.list_contest_problems(contest.id)
        subs = await self.submissions.list_contest_submissions(contest.id, before=_aware(cutoff))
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

    async def scoreboard_show(self, user: User, contest_id: uuid.UUID) -> ScoreboardShowOut:
        """滚榜数据包：冻结快照榜（起点）+ 最终榜（终点）+ 封榜期提交揭晓序列。

        管理角色专用（require_manage）；**仅 ACM**——IOI 是部分分制，没有「过 / 没过」
        的翻盘叙事，滚榜揭晓失去意义，直接 3002 拒绝（与前端入口禁用一致）。
        不落库、不解冻。两端都由 submissions 现算且同一聚合口径：起点只取封榜时刻前
        的提交，终点取全部，二者之差即揭晓序列。封榜时刻以 frozen_at 为界，
        历史数据缺失时回退封榜配置 freeze_time。
        """
        contest = await self.require_manage(user, contest_id)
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

_FROZEN_REBUILD_TASKS: set[asyncio.Task] = set()
_FROZEN_REBUILD_SEMAPHORE = asyncio.Semaphore(1)
_FROZEN_REBUILD_LOCK_TTL_SECONDS = 30


async def _rebuild_frozen_snapshot_async(contest_id: uuid.UUID) -> None:
    """后台重建封榜快照：独立会话 + Redis 去抖锁，失败只记日志等待下次触发。"""
    from app.core.database import SessionLocal
    from app.services.contest import ContestService

    lock_key = f"{RANK_CONTEST_KEY_PREFIX}{contest_id}:frozen:rebuild"
    try:
        try:
            locked = await get_redis().set(
                lock_key, "1", nx=True, ex=_FROZEN_REBUILD_LOCK_TTL_SECONDS
            )
        except Exception:  # noqa: BLE001 - Redis 故障时降级直接重建
            locked = True
        if not locked:
            return
        async with _FROZEN_REBUILD_SEMAPHORE:
            async with SessionLocal() as db:
                service = ContestService(db)
                contest = await service.repo.get_by_id(contest_id)
                if contest is None or not contest.board_frozen:
                    return
                await service._rebuild_frozen_snapshot(contest)
                await db.commit()
            await service.invalidate_frozen_board_cache(contest_id)
    except Exception:  # noqa: BLE001 - 后台重建失败不影响结果落库
        logger.exception("封榜快照异步重建失败 contest_id=%s", contest_id)


def _schedule_frozen_rebuild(contest_id: uuid.UUID) -> None:
    task = asyncio.create_task(_rebuild_frozen_snapshot_async(contest_id))
    _FROZEN_REBUILD_TASKS.add(task)
    task.add_done_callback(_FROZEN_REBUILD_TASKS.discard)
