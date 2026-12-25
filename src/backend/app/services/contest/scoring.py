from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.enums import RuleType, SubmissionStatus
from app.models.contest import Contest
from app.repositories.contest_submission import ContestSubmissionRow
from app.schemas.contest import BoardCell, BoardRow, RevealStep
from app.utils.datetime import ensure_utc as _aware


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


def _is_ranked_submission(status: str, rule_type: str) -> bool:
    """判题记录不等于计分记录：ACM 编译失败不产生尝试数、罚时或滚榜步骤。"""
    if status in (SubmissionStatus.PENDING, SubmissionStatus.JUDGING, SubmissionStatus.SYSTEM_ERROR):
        return False
    return rule_type != RuleType.ACM or status != SubmissionStatus.COMPILE_ERROR


def _group_terminal(
    subs: list[ContestSubmissionRow], rule_type: str,
) -> dict[tuple[uuid.UUID, uuid.UUID], list[ContestSubmissionRow]]:
    """按 (user, problem) 分组可计分终态提交（榜单聚合唯一事实源预处理）。"""
    grouped: dict[tuple[uuid.UUID, uuid.UUID], list[ContestSubmissionRow]] = {}
    for s in subs:
        if _is_ranked_submission(s.status, rule_type):
            grouped.setdefault((s.user_id, s.problem_id), []).append(s)
    return grouped


def _aggregate_cells(
    contest: Contest,
    subs: list[ContestSubmissionRow],
    factor: int,
    start_time: datetime | None = None,
) -> dict[tuple[uuid.UUID, uuid.UUID], tuple[CellState, ContestSubmissionRow | None]]:
    """榜单聚合唯一实现：终态提交 → 每格 CellState + 首过提交。

    _aggregate_final_rows（榜单展示）与 _recompute_rankings（落库重建）共用，
    保证两条路径口径恒等。ACM：attempts = 首过前可计罚的错误提交数（不含 CE / SE），
    penalty = 分钟差 + attempts × 系数；IOI：score = 组内历史最高分。纯函数不落库。
    """
    start = _aware(start_time or contest.start_time)
    grouped = _group_terminal(subs, contest.rule_type)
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
    start_time: datetime | None = None,
) -> tuple[list[BoardRow], dict[tuple[uuid.UUID, uuid.UUID], CellState]]:
    """以 submissions 现算最终榜（与 _recompute_rankings 同口径，纯函数不落库）。

    返回 (rows, cell_state)：cell_state[(user_id, problem_id)] 为每格终局真值
    CellState（accepted / attempts / penalty / score），供揭晓序列逐步演化。
    每格带上首过提交时刻（accepted_at）：滚榜大屏据此算「一血」，
    与实时榜口径一致，不改动缓存与落库字段。
    """
    cell_state_full = _aggregate_cells(contest, subs, factor, start_time)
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
        if _is_ranked_submission(s.status, RuleType.ACM):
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

