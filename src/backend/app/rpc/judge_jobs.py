"""判题作业的构建与结果落库（远程 gRPC 节点共用）。

- build_job_bundle：读取提交/题目/测试点（仅元数据），换算有效限制，
  原子认领（pending→judging），产出 JobBundle 作业描述（含 data_version 指纹）；
  测试点数据本体由节点经 FetchProblemData 拉取（stream_problem_data）。
- apply_job_result：把节点回传的判题结果写回 DB（幂等，可重复应用；运行输出不落库）。

data_version 指纹 = sha256(测试点数量 | 最大 updated_at | 特判程序对象 key)，按**判定集**计算：
练习/比赛=生效集（active_case_ids + spj_oss_id），验题=暂存集（pending_case_ids / pending_spj_oss_id，
空则退化生效集）；晋升必然改变生效集指纹，节点据此做 <problem_id>-<version> 本地缓存。
题目 / 测试点经 problems.api 读取；终态回写（通过率计数 / 验题状态机 / 榜单 / 满分基准）
经 ProblemService / ContestService 上下文端口，本模块不直查比赛模型（check_import_rules 规则 6）。
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import defer

from app.core.storage_catalog_io import storage_transaction
from app.core.database import SessionLocal
from app.enums import RuleType, SubmissionContextType, SubmissionStatus, SubmitType
from app.models.judge import Submission
from app.models.problem import Problem, TestCase, language_choices
from app.models.team import TeamUserProblemStat
from app.repositories.submission import SubmissionRepository
from app.schemas.judge import CaseResultRow
from app.schemas.sandbox import LanguageConfig
from app.core.exceptions import APIError
from app.services.sandbox_config import SandboxSnapshot, load_sandbox_snapshot
from app.services.system_config import ConfigService
from app.services import problem as problems
from app.services.problem import ProblemService

# ContestService 延迟到使用点导入：judge_jobs 位于 contest → judge → gateway → jobs
# 回路的末端，顶层导入会构成模块启动环（check_import_rules 允许，原因注明于此）

from app.core.storage import get_storage

# 练习 / 验题单题满分（docs/contracts.md §10：得分由服务端按通过比例派生）
_FULL_SCORE = 100
# FetchProblemData 数据包内的固定文件名（判题节点 datacache 按同名约定解析）
_MANIFEST_OBJECT_NAME = "manifest.json"
# 数据包内特判程序源码文件名（题目配置了 SPJ 时随流下发，节点编译后逐测试点运行）
SPJ_DATA_NAME = "spj.cpp"


def case_data_name(test_case_id: str, kind: str) -> str:
    """数据包内测试点文件名：cases/<id>.in | .out（节点缓存目录相对路径）。"""
    return f"cases/{test_case_id}.{kind}"


def data_fingerprint(rows: list, *, spj_key: str | None) -> str:
    """数据指纹 = sha256(测试点数量 | 最大 updated_at | 特判程序对象 key)。

    按判定集计算；特判程序对象 key 变更（覆盖 / 移除 / 晋升）自然使指纹变化，
    节点据此失效 <problem_id>-<version> 本地缓存（docs/contracts.md §10「节点网关协议」）。
    """
    latest = max((r.updated_at for r in rows), default=None)
    raw = f"{len(rows)}|{latest.isoformat() if latest else 'empty'}|{spj_key or 'none'}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


@dataclass(frozen=True)
class ResourceLimits:
    """有效资源限制（已按语言比例换算；与节点侧 executor 同语义）。"""
    time_limit_ms: int = 1000
    memory_limit_mb: int = 256
    output_limit_kb: int = 1024
    process_limit: int = 32
    cpu_cores: int = 1
    disk_quota_mb: int = 0  # 沙箱可写区配额；0 = 不限制


@dataclass(frozen=True)
class TestCaseFile:
    """单个测试点的派发元数据（数据本体不进作业描述：节点经 FetchProblemData
    按 data_version 拉取并本地缓存，见 stream_problem_data / docs/contracts.md §10）。"""
    test_case_id: str
    name: str
    has_output: bool = True
    sqlite_standard_sha256: bytes = b""


@dataclass(frozen=True)
class JobBundle:
    """作业描述：build_job_bundle 的产物，send_job 逐字段序列化为 judge_pb2.SubmitJob 下发。"""
    submission_id: str
    language: str
    code: bytes
    limits: ResourceLimits
    compile_limits: ResourceLimits
    problem_id: str
    data_version: str
    cases: tuple[TestCaseFile, ...]
    # ACM 赛制短路：节点在首个非 accepted 测试点后停止执行（docs/contracts.md §10.5）
    stop_on_failure: bool = False
    # SPJ 特判：数据包内含 spj.cpp，节点编译一次后逐测试点运行特判程序判定
    spj: bool = False
    # 本次派发的唯一令牌；节点须在 JudgeResult 原样回传（旧节点为空 → 结果被拒）
    dispatch_token: str = ""
    sqlite_reference: bool = False


@dataclass(frozen=True)
class CaseOutcome:
    """单个测试点的回传结果（judge_pb2.CaseResult 的进程内表示）。"""
    test_case_id: str
    status: str
    time_used_ms: int
    memory_used_kb: int | None
    output: bytes
    # SPJ 判定信息（特判程序 stdout，UTF-8 bytes；非 SPJ 提交为 None）
    message: bytes | None = None
    sqlite_standard: bytes = b""


@dataclass(frozen=True)
class JudgeOutcome:
    """节点回传的判题结果整体：apply_job_result 的入参（落库前进程内表示）。"""
    submission_id: str
    status: str
    time_used_ms: int
    memory_used_kb: int | None
    error_message: str | None
    cases: tuple[CaseOutcome, ...]
    # 派发令牌原样回传；空令牌（旧节点）由 apply_job_result 拒绝
    dispatch_token: str = ""
    expected_case_count: int | None = None


@dataclass(frozen=True)
class DispatchProblem:
    """派发所需题面字段（不含 description / solution / samples 等大字段）。"""

    id: uuid.UUID
    time_limit_ms: int
    memory_limit_mb: int
    active_case_ids: list
    pending_case_ids: list | None
    spj_oss_id: str | None
    pending_spj_oss_id: str | None
    cases_revision: int
    sqlite_standards: dict | None
    allowed_languages: str | list
    pending_languages: str | list | None


@dataclass(frozen=True)
class DispatchCase:
    """判定集测试点元数据（数据本体由节点按 data_version 自行拉取）。"""

    id: uuid.UUID
    name: str | None
    sort_order: int
    input_oss_id: str | None
    expected_output_oss_id: str | None
    updated_at: datetime


@dataclass(frozen=True)
class DispatchContext:
    """一次会话内装配的派发快照，供 SPJ 节点选择与 build_job_bundle 复用。

    Submission 仅延迟 error_message（终态错误由 UPDATE 写入）；题面大字段不读取。
    """

    submission: Submission
    problem: DispatchProblem
    config: LanguageConfig | None
    cases: tuple[DispatchCase, ...]
    spj_key: str | None
    data_version: str

    @property
    def is_verify(self) -> bool:
        return self.submission.submit_type == SubmitType.VERIFY

    @property
    def spj(self) -> bool:
        return self.spj_key is not None


@dataclass(frozen=True)
class RunCodeOutcome:
    """节点回传的用户自测结果：dispatch_run_code 的返回值（不落库）。"""
    request_id: str
    status: str
    output: bytes
    error_message: str | None
    time_used_ms: int
    memory_used_kb: int | None


def resolve_limits(problem, config: LanguageConfig) -> tuple[ResourceLimits, ResourceLimits]:
    """按 sandbox.languages 语言比例换算有效限制（docs/contracts.md §10.4）。"""
    time_ratio = config.time_ratio
    memory_ratio = config.memory_ratio
    memory_min = config.memory_min_mb
    output_kb = config.output_limit_kb or 1024
    cores = config.cpu_cores or 1
    procs = config.process_limit or 32
    disk_mb = config.disk_quota_mb or 0
    eff_time = max(1, int(problem.time_limit_ms * time_ratio))
    eff_mem = max(int(problem.memory_limit_mb * memory_ratio), memory_min)
    limits = ResourceLimits(
        time_limit_ms=eff_time,
        memory_limit_mb=eff_mem,
        output_limit_kb=output_kb,
        cpu_cores=cores,
        process_limit=procs,
        disk_quota_mb=disk_mb,
    )
    compile_limits = ResourceLimits(
        time_limit_ms=max(10_000, eff_time * 10),
        memory_limit_mb=eff_mem,
        output_limit_kb=output_kb,
        cpu_cores=cores,
        process_limit=procs,
        disk_quota_mb=disk_mb,
    )
    return limits, compile_limits


def _version(problem, rows, spj_key, *, reference: bool = False, plain: bool = False) -> str:
    if plain or (not reference and problem.sqlite_standards is None):
        return data_fingerprint(rows, spj_key=spj_key)
    # The same immutable cases can be verified against a different reference.
    identity = ("sqlite-v2", reference,
                [(str(c.id), c.input_oss_id, c.expected_output_oss_id) for c in rows],
                None if reference else problem.sqlite_standards)
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:32]


async def compute_data_version(db, problem, *, verify: bool = False) -> tuple[str, list[problems.TestCase]]:
    """数据指纹 + 判定集排序行。

    练习 / 比赛 = 生效集；验题提交（verify=True）= 暂存集（NULL 退化生效集）。
    特判程序随判定集同规则取用（judged_spj_key），指纹一并覆盖。
    """
    rows = await problems.list_judged_cases(db, problem, verify=verify)
    spj_key = problems.judged_spj_key(problem, verify=verify)
    return _version(problem, rows, spj_key, plain=verify), rows


async def _load_dispatch_cases(
    db, problem_id: uuid.UUID, case_ids: list[uuid.UUID]
) -> tuple[DispatchCase, ...]:
    """判定集测试点元数据（显式投影 + 保持集合顺序）。"""
    if not case_ids:
        return ()
    rows = {
        row.id: DispatchCase(
            id=row.id,
            name=row.name,
            sort_order=row.sort_order,
            input_oss_id=row.input_oss_id,
            expected_output_oss_id=row.expected_output_oss_id,
            updated_at=row.updated_at,
        )
        for row in (
            await db.execute(
                select(
                    TestCase.id,
                    TestCase.name,
                    TestCase.sort_order,
                    TestCase.input_oss_id,
                    TestCase.expected_output_oss_id,
                    TestCase.updated_at,
                ).where(TestCase.problem_id == problem_id, TestCase.id.in_(case_ids))
            )
        ).all()
    }
    return tuple(rows[cid] for cid in case_ids if cid in rows)


async def load_dispatch_context(
    db, submission_id: uuid.UUID, *, sandbox: SandboxSnapshot | None = None,
) -> DispatchContext | None:
    """单次会话装配派发快照：提交（含 code）/ 题目派发列 / 沙箱配置 / 判定集元数据。

    题目只取派发列，绝不读取 description / solution / samples；返回 None 表示
    提交或题目不存在。后续 SPJ 节点筛选与 build_job_bundle 均复用本快照。
    """
    submission = (
        await db.execute(
            select(Submission)
            .options(defer(Submission.error_message))
            .where(Submission.id == submission_id)
        )
    ).scalar_one_or_none()
    if submission is None:
        return None
    dispatch_columns = (
        Problem.id,
        Problem.time_limit_ms,
        Problem.memory_limit_mb,
        Problem.active_case_ids,
        Problem.pending_case_ids,
        Problem.spj_oss_id,
        Problem.pending_spj_oss_id,
        Problem.cases_revision, Problem.sqlite_standards, Problem.allowed_languages, Problem.pending_languages,
    )
    row = (
        await db.execute(
            select(*dispatch_columns).where(
                Problem.id == submission.problem_id
            )
        )
    ).one_or_none()
    if row is None:
        return None
    problem = DispatchProblem(*row)
    try:
        sandbox = sandbox if sandbox is not None else await load_sandbox_snapshot(ConfigService(db))
        config = sandbox.languages.get(submission.language)
    except APIError:
        # 无效的持久配置不允许派发默认资源限制；认领后以 system_error 收口。
        config = None
    is_verify = submission.submit_type == SubmitType.VERIFY
    cases = await _load_dispatch_cases(
        db, problem.id, problems.judged_case_ids(problem, verify=is_verify)
    )
    spj_key = problems.judged_spj_key(problem, verify=is_verify)
    return DispatchContext(
        submission=submission,
        problem=problem,
        config=config,
        cases=cases,
        spj_key=spj_key,
        data_version=_version(problem, cases, spj_key, reference=is_verify and submission.language == "sqlite",
                              plain=submission.language != "sqlite"),
    )


async def build_job_bundle(
    db, submission_id: uuid.UUID, *, context: DispatchContext | None = None
) -> JobBundle | None:
    """构建作业描述（测试点仅元数据）并原子认领（pending→judging）。

    context 由派发入口一次会话预加载；缺省时自行加载，保持旧调用方 / 测试兼容。
    返回 None 表示提交不存在 / 已被其他执行方认领 / 前置校验失败（校验失败会直接落 system_error）。
    """
    repository = SubmissionRepository(db)
    if context is None:
        context = await load_dispatch_context(db, submission_id)
    if context is None:
        return None
    submission = context.submission
    # 每次派发生成新令牌：重新派发即作废旧执行者，迟到结果因令牌不匹配被拒
    dispatch_token = uuid.uuid4().hex
    # 原子认领：仅当仍为 pending 时置 judging，杜绝双执行方并发判同一题；
    # 认领失败说明已被其他执行方处理，静默放弃
    if not await _claim_submission(
        db, submission_id, [SubmissionStatus.PENDING], clear_error=True, dispatch_token=dispatch_token
    ):
        return None
    if context.config is None:
        await _finish_with_error(db, repository, submission, "invalid judge configuration")
        return None
    if not context.config.is_enabled:
        await _finish_with_error(db, repository, submission, "language is disabled")
        return None
    if not context.cases:
        await _finish_with_error(db, repository, submission, "no test cases")
        return None
    problem = context.problem
    sqlite = submission.language == "sqlite"
    verifying = sqlite and context.is_verify
    standards = problem.sqlite_standards or {}
    scope = (problem.pending_languages or problem.allowed_languages) if context.is_verify else problem.allowed_languages
    if submission.language not in language_choices(scope) or (sqlite and context.spj):
        await _finish_with_error(db, repository, submission, "invalid judge configuration")
        return None
    if sqlite:
        ids = problems.judged_case_ids(problem, verify=verifying)
        if [c.id for c in context.cases] != ids or (verifying and submission.sqlite_revision != problem.cases_revision):
            await _finish_with_error(db, repository, submission, "SQLite test cases changed")
            return None
        if not verifying:
            try:
                for cid in ids:
                    item = standards[str(cid)]
                    if not item["key"] or len(bytes.fromhex(item["sha256"])) != 32:
                        raise ValueError
            except (KeyError, TypeError, ValueError):
                await _finish_with_error(db, repository, submission, "invalid SQLite standard")
                return None
    missing = [c for c in context.cases if not c.input_oss_id or (not sqlite and not c.expected_output_oss_id)]
    if missing:
        await _finish_with_error(db, repository, submission, "test case storage reference is missing")
        return None

    code = submission.code.encode("utf-8")
    # ACM 赛制短路标记：首个非 accepted 测试点后节点停止执行后续测试点
    stop_on_failure = (
        submission.submit_type == SubmitType.CONTEST
        and submission.contest_id is not None
        and submission.rule_type == RuleType.ACM
    )
    # 仅携带元数据；测试点数据本体由节点经 FetchProblemData 拉取（本地缓存按 data_version）
    case_files = tuple(
        TestCaseFile(
            test_case_id=str(case.id), name=case.name or str(case.sort_order),
            has_output=case.expected_output_oss_id is not None,
            sqlite_standard_sha256=(bytes.fromhex(standards[str(case.id)]["sha256"])
                                    if sqlite and not verifying else b""),
        )
        for case in context.cases
    )

    limits, compile_limits = resolve_limits(problem, context.config)
    await db.commit()
    return JobBundle(
        submission_id=str(submission_id),
        language=submission.language,
        code=code,
        limits=limits,
        compile_limits=compile_limits,
        problem_id=str(submission.problem_id),
        data_version=context.data_version,
        cases=case_files,
        stop_on_failure=stop_on_failure,
        spj=context.spj,
        sqlite_reference=verifying,
        dispatch_token=dispatch_token,
    )


async def _claim_submission(
    db,
    submission_id: uuid.UUID,
    from_statuses: list[SubmissionStatus],
    *,
    clear_error: bool = False,
    dispatch_token: str | None = None,
) -> bool:
    """原子认领：仅当提交仍处于 from_statuses 时置 judging（防双执行方并发判同一题）。

    updated_at 刷新为认领时刻：judging 滞留判定（5 分钟判死）以此为基准；
    clear_error=True 供正常认领入口顺带清空旧 error_message（收口路径不清）。
    dispatch_token 仅在正常派发认领时写入；收口路径（重派耗尽 / 无 SPJ 节点）保留原值。
    返回是否认领成功。"""
    values: dict = {"status": SubmissionStatus.JUDGING, "updated_at": datetime.now(timezone.utc)}
    if clear_error:
        values["error_message"] = None
    if dispatch_token is not None:
        values["dispatch_token"] = dispatch_token
    claimed = (
        await db.execute(
            update(Submission)
            .where(Submission.id == submission_id, Submission.status.in_(from_statuses))
            .values(**values)
        )
    ).rowcount
    return bool(claimed)


async def _commit_and_refresh_board(db, contest_service, submission: Submission, needs_frozen_rebuild: bool) -> None:
    await db.commit()
    # 3. commit 后失效榜单缓存：服务层失效发生在事务提交前，并发读可能在删除与提交
    #    之间回填旧榜单；迟到终态还可能重建封榜快照，live/frozen 均需补删保证最终一致
    if submission.contest_phase == "official" and submission.contest_id is not None:
        await contest_service.invalidate_live_board_cache(submission.contest_id)
        await contest_service.invalidate_frozen_board_cache(submission.contest_id)
        # 封榜前提交的迟到终态：commit 后异步重建快照，避免全量重算阻塞结果上行
        if needs_frozen_rebuild:
            contest_service.schedule_frozen_rebuild(submission.contest_id)


async def _finish_with_error(db, repository: SubmissionRepository, submission: Submission, message: str) -> None:
    await repository.finish_submission(
        submission, status=SubmissionStatus.SYSTEM_ERROR, score=0, time_used_ms=0, memory_used_kb=None, error_message=message
    )
    # 终态回写（验题状态机推进 / 通过率计数豁免）经题目上下文端口
    await ProblemService(db).on_submission_finalized(submission, SubmissionStatus.SYSTEM_ERROR)
    if submission.contest_phase == "official" and submission.contest_id is not None:
        # 网关直接收口（重派耗尽等）和节点回包须一致地撤销原先可计分的终态。
        from app.services.contest import ContestService

        contests = ContestService(db)
        rebuild = await contests.on_submission_finalized(
            submission, SubmissionStatus.SYSTEM_ERROR, defer_frozen_rebuild=True
        )
        await _commit_and_refresh_board(db, contests, submission, rebuild)
    else:
        await db.commit()


def _derive_scores(
    cases: tuple[CaseOutcome, ...],
    case_map: dict[uuid.UUID, object],
    *,
    acm: bool,
    base: int,
    extra: int,
    case_count: int,
) -> tuple[list[tuple[CaseOutcome, object, int]], int, int, int | None]:
    """计分推导（纯函数，不做 IO / 不改库）：逐测试点推导分值并聚合总分 / 总耗时 / 峰值内存。

    返回 (scored, total_score, max_time, max_memory)：
    - scored = [(回传测试点, 对应 TestCase 行, 单点分值)]；未知 / 重复 test_case_id 跳过，
      节点可能回传少于全部测试点的结果（ACM 短路），未执行测试点不落结果行。
    - 单点分值（docs/contracts.md §10.5）：ACM 恒 0（总分收口时按整体结果
      给满/零，见 apply_job_result）；部分计分单点 = base + 前 extra 点补偿，仅通过计分。
    """
    scored: list[tuple[CaseOutcome, object, int]] = []
    total_score = 0
    max_time = 0
    max_memory: int | None = None
    seen_case_ids: set[uuid.UUID] = set()
    for index, case in enumerate(cases):
        cid = uuid.UUID(case.test_case_id)
        test_case = case_map.get(cid)
        if test_case is None or cid in seen_case_ids:
            continue
        seen_case_ids.add(cid)
        accepted = case.status == SubmissionStatus.ACCEPTED
        if acm:
            score = 0
        else:
            score = base + (1 if index < extra else 0) if accepted and case_count else 0
            total_score += score
        scored.append((case, test_case, score))
        max_time = max(max_time, case.time_used_ms)
        if case.memory_used_kb:
            max_memory = max(max_memory or 0, case.memory_used_kb)
    return scored, total_score, max_time, max_memory


async def _persist_result(
    db,
    repository: SubmissionRepository,
    submission: Submission,
    outcome: JudgeOutcome,
    scored: list[tuple[CaseOutcome, object, int]],
    *,
    total_score: int,
    max_time: int,
    max_memory: int | None,
    storage,
    defer_frozen_rebuild: bool = False,
) -> None:
    """持久化与副作用：结果行批量 upsert → 提交收口落库
    → 终态回写（题目 / 比赛双上下文，同事务内顺序执行，任一失败整体回滚）→ 提交
    → 榜单缓存失效。"""
    from app.services.contest import ContestService  # 局部导入：打破 services 启动环（见文件头注释）

    contest_service = ContestService(db)
    problem_service = ProblemService(db)
    result_rows: list[CaseResultRow] = []
    for case, test_case, score in scored:
        # 运行输出不落对象存储、不在详情回传（详见 docs/contracts.md §10.2）：
        # 生产单点上限 5MB，20 点即 100MB，上传/读取都是纯内存放大；保留列兼容历史数据。
        # SPJ 判定信息（特判程序 stdout ≤2KB；非 SPJ 提交为空）
        message = (case.message or b"").decode("utf-8", errors="replace")[:2000].strip() or None
        result_rows.append(CaseResultRow(
            submission_id=submission.id,
            test_case_id=test_case.id,
            status=case.status,
            time_used_ms=case.time_used_ms,
            memory_used_kb=case.memory_used_kb,
            score=score,
            output="",
            message=message,
        ))
    # 结果行单次批量 upsert（替代逐点 SELECT + INSERT/UPDATE + flush）
    await repository.write_case_results(result_rows)
    await repository.finish_submission(
        submission,
        status=outcome.status or SubmissionStatus.SYSTEM_ERROR,
        score=total_score,
        time_used_ms=max_time,
        memory_used_kb=max_memory,
        error_message=outcome.error_message,
    )
    # 终态回写（同事务内顺序执行，任一失败整体回滚）：
    # 1. 题目上下文：通过率计数 + 验题状态机推进（verify/system_error 豁免由端口内判断）
    await problem_service.on_submission_finalized(submission, outcome.status or SubmissionStatus.SYSTEM_ERROR)
    # 2. 比赛上下文：榜单条件更新（封榜期 / 补题 / system_error 不计）
    needs_frozen_rebuild = await contest_service.on_submission_finalized(
        submission,
        outcome.status or SubmissionStatus.SYSTEM_ERROR,
        defer_frozen_rebuild=defer_frozen_rebuild,
    )
    # 3. 团队上下文：团队×成员×题统计累加（仅团队来源的终态提交，docs/contracts.md §6）
    if (
        submission.contest_phase != "pre"
        and submission.submit_type != SubmitType.VERIFY
        and submission.context_type == SubmissionContextType.TEAM
        and submission.context_team_id is not None
        and (outcome.status or SubmissionStatus.SYSTEM_ERROR)
        not in (SubmissionStatus.PENDING, SubmissionStatus.JUDGING, SubmissionStatus.SYSTEM_ERROR)
    ):
        accepted = outcome.status == SubmissionStatus.ACCEPTED
        now_team = datetime.now(timezone.utc)
        await db.execute(
            pg_insert(TeamUserProblemStat)
            .values(
                team_id=submission.context_team_id,
                problem_id=submission.problem_id,
                user_id=submission.user_id,
                submission_count=1,
                accepted_count=1 if accepted else 0,
                first_accepted_at=now_team if accepted else None,
                last_submitted_at=now_team,
            )
            .on_conflict_do_update(
                index_elements=["team_id", "problem_id", "user_id"],
                set_={
                    "submission_count": TeamUserProblemStat.submission_count + 1,
                    "accepted_count": TeamUserProblemStat.accepted_count + (1 if accepted else 0),
                    "first_accepted_at": func.coalesce(
                        TeamUserProblemStat.first_accepted_at, now_team if accepted else None
                    ),
                    "last_submitted_at": now_team,
                },
            )
        )
    await _commit_and_refresh_board(db, contest_service, submission, needs_frozen_rebuild)


_SQLITE_MESSAGES = frozenset({
    b"SQLite schema mismatch", b"SQLite data mismatch", b"SQLite query result missing",
    b"SQLite output mismatch", b"SQLite execution failed", b"Unsupported SQLite schema",
    b"Invalid SQLite test data or standard", b"SQLite snapshot or output limit exceeded",
})
_MAX_STANDARD_BYTES = 8 * 1024 * 1024 + 70
_MAX_STANDARDS_BYTES = 64 * 1024 * 1024


async def _check_sqlite_outcome(db, submission: Submission, outcome: JudgeOutcome, storage) -> JudgeOutcome:
    """Only fixed categories may leave the private judging path, even on protocol errors."""
    cases = tuple(replace(c, message=c.message if c.message in _SQLITE_MESSAGES else None)
                  for c in outcome.cases)
    error_message = None
    if outcome.status == SubmissionStatus.SYSTEM_ERROR:
        error_message = "SQLite configuration error"
        if submission.submit_type == SubmitType.VERIFY:
            if any(c.message == b"Unsupported SQLite schema" for c in cases):
                error_message = "Unsupported SQLite schema"
            elif any(c.message == b"Invalid SQLite test data or standard" for c in cases):
                error_message = "Invalid SQLite initialization script"
    outcome = replace(outcome, cases=cases, error_message=error_message)
    if outcome.status != SubmissionStatus.ACCEPTED:
        return outcome
    failed = replace(outcome, status=SubmissionStatus.SYSTEM_ERROR, cases=(),
                     error_message="Invalid SQLite standard or stale verification")
    if outcome.expected_case_count is not None and len(cases) != outcome.expected_case_count:
        return failed
    if not cases or any(c.status != SubmissionStatus.ACCEPTED for c in cases):
        return failed
    if submission.submit_type != SubmitType.VERIFY:
        return outcome
    if sum(len(c.sqlite_standard) for c in cases) > _MAX_STANDARDS_BYTES:
        return failed
    standards = {}
    for case in cases:
        data = case.sqlite_standard
        # PSDB2 + reserved byte + two hashes, then PSQ1 + framed schema + typed rows.
        if (not 80 <= len(data) <= _MAX_STANDARD_BYTES or data[:6] != b"PSDB2\0"
                or data[70:74] != b"PSQ1" or not 2 <= int.from_bytes(data[74:78]) <= len(data) - 78):
            return failed
        with storage_transaction(db):
            stored = await storage.put_bytes(
                f"problems/{submission.problem_id}/standards/{submission.id}/{case.test_case_id}",
                data, "application/octet-stream",
            )
        standards[case.test_case_id] = {"key": stored.object_key, "sha256": hashlib.sha256(data).hexdigest()}
    # Never hold the problem lock across storage I/O. Unused private blobs are collected by GC.
    problem = await db.get(Problem, submission.problem_id, with_for_update=True, populate_existing=True)
    if problem is None or problem.cases_revision != submission.sqlite_revision or problems.judged_spj_key(problem, verify=True):
        return failed
    ids = problems.judged_case_ids(problem, verify=True)
    if [str(cid) for cid in ids] != [c.test_case_id for c in cases]:
        return failed
    # Re-verifying the same inputs can change the reference. Always require explicit apply.
    problem.pending_case_ids = [str(cid) for cid in ids]
    problem.pending_sqlite_standards = standards
    problem.cases_revision += 1
    return outcome


async def apply_job_result(
    db, outcome: JudgeOutcome, *, storage, defer_frozen_rebuild: bool = False
) -> bool:
    """节点回传结果落库；返回是否成功应用（提交不存在/非 judging 返回 False）。

    编排：赛制满分基准 → 计分推导（纯函数 _derive_scores）→ 持久化与副作用
    （_persist_result，含落库 / 双上下文回调 / 缓存失效）。
    """
    repository = SubmissionRepository(db)
    sid = uuid.UUID(outcome.submission_id)
    token = outcome.dispatch_token
    if not token:
        return False
    # 原子消费当前派发令牌：只有“judging + 令牌匹配”的结果能抢先消费，
    # 其他结果（旧执行者迟到 / 重复送达）条件不满足直接拒绝，杜绝双写。
    consumed = (
        await db.execute(
            update(Submission)
            .where(
                Submission.id == sid,
                Submission.status == SubmissionStatus.JUDGING,
                Submission.dispatch_token == token,
            )
            .values(dispatch_token=None)
        )
    ).rowcount
    if not consumed:
        return False
    submission = await db.get(Submission, sid)
    if submission is None:
        return False

    # 分数在服务端按赛制派生（docs/contracts.md §10.5）：
    # - ACM（二值）：全部测试点通过 = 单题满分，否则 0；测试点不设分值。
    #   短路执行（stop_on_failure）下节点仅回传已执行测试点，无部分分可泄露。
    # - IOI / 练习 / 验题（部分计分）：测试点分值一致，单点 = 满分 ÷ 测试点数，
    #   仅通过计分；比赛提交的单题满分基准经比赛上下文端口获取（不直查 ContestProblem）。
    from app.services.contest import ContestService  # 局部导入：打破 services 启动环（见文件头注释）

    contest_service = ContestService(db)
    if submission.language == "sqlite":
        outcome = await _check_sqlite_outcome(db, submission, outcome, storage)
    cases = outcome.cases
    case_count = len(cases)
    full = _FULL_SCORE
    if submission.submit_type == SubmitType.CONTEST and submission.contest_id is not None:
        full = (
            await contest_service.full_score_for(submission.contest_id, submission.problem_id)
            or _FULL_SCORE
        )
    acm = submission.rule_type == RuleType.ACM
    base, extra = divmod(full, case_count) if case_count else (0, 0)

    # 批量取回本次涉及测试点（单次 IN 查询替代逐点单查的 N+1）
    case_ids = [uuid.UUID(c.test_case_id) for c in cases]
    case_map: dict[uuid.UUID, object] = {}
    if case_ids:
        for row in (await db.execute(select(TestCase).where(TestCase.id.in_(case_ids)))).scalars():
            case_map[row.id] = row

    scored, total_score, max_time, max_memory = _derive_scores(
        cases, case_map, acm=acm, base=base, extra=extra, case_count=case_count,
    )
    # ACM 总分二值收口：全部通过给满分，否则 0（与节点是否短路无关）
    if acm:
        total_score = full if outcome.status == SubmissionStatus.ACCEPTED else 0

    await _persist_result(
        db, repository, submission, outcome, scored,
        total_score=total_score, max_time=max_time, max_memory=max_memory, storage=storage,
        defer_frozen_rebuild=defer_frozen_rebuild,
    )
    return True


@dataclass(frozen=True)
class ProblemDataPlan:
    """FetchProblemData 的元数据快照：组完即可关 DB，再按 oss key 拉对象。"""

    data_version: str
    case_count: int
    spj: bool
    manifest: bytes
    inputs: tuple[tuple[str, str], ...]
    expected: tuple[tuple[str, str], ...]
    spj_key: str | None


async def build_problem_data_plan(
    db, problem_id: uuid.UUID, requested_version: str | None = None
) -> ProblemDataPlan | None:
    """只读库：选出判定集与对象 key。S3 不在此会话内访问。"""
    problem = await problems.get_problem(db, problem_id)
    if problem is None:
        return None

    active = await problems.list_active_cases(db, problem)
    target = await problems.list_judged_cases(db, problem, verify=True)
    active_spj = problems.judged_spj_key(problem)
    target_spj = problems.judged_spj_key(problem, verify=True)
    # Before the first verification, nothing on the problem declares a language.
    # Distinct versions keep the reference bundle free of active standards.
    candidates = [
        (active, active_spj, False, _version(problem, active, active_spj)),
        (target, target_spj, True, _version(problem, target, target_spj, reference=True)),
        (target, target_spj, True, _version(problem, target, target_spj, plain=True)),
        (active, active_spj, True, _version(problem, active, active_spj, plain=True)),
    ]
    chosen_rows, chosen_spj, reference, data_version = candidates[0]
    if requested_version:
        match = next((item for item in candidates if item[3] == requested_version), None)
        if match is None:
            return None
        chosen_rows, chosen_spj, reference, data_version = match
    expected = [(case_data_name(str(row.id), "out"), row.expected_output_oss_id)
                for row in chosen_rows if row.expected_output_oss_id is not None]
    if problem.sqlite_standards is not None and not reference:
        for row in chosen_rows:
            item = (problem.sqlite_standards or {}).get(str(row.id))
            if not item:
                return None
            expected.append((case_data_name(str(row.id), "dbref"), item["key"]))
    manifest = json.dumps({
        "data_version": data_version,
        "case_count": len(chosen_rows),
        "spj": chosen_spj is not None,
    }).encode()
    return ProblemDataPlan(
        data_version=data_version,
        case_count=len(chosen_rows),
        spj=chosen_spj is not None,
        manifest=manifest,
        inputs=tuple((case_data_name(str(case.id), "in"), case.input_oss_id) for case in chosen_rows),
        expected=tuple(expected),
        spj_key=chosen_spj,
    )


async def stream_plan_files(plan: ProblemDataPlan, *, chunk_size: int = 1024 * 1024):
    """按 case 顺序逐块下发文件；任一时点仅持有一个 chunk，不与 DB 会话耦合。

    同一 path 连续多块由节点按序追加（契约 §10.10）；空对象发一个空块，保持
    旧实现「每文件至少一个 FileChunk」的语义。
    """
    storage = get_storage()
    yield _MANIFEST_OBJECT_NAME, plan.manifest

    async def _yield_file(path: str, key: str):
        sent = False
        async for chunk in storage.iter_object(key, chunk_size):
            sent = True
            yield path, chunk
        if not sent:
            yield path, b""

    for path, key in plan.inputs:
        async for item in _yield_file(path, key):
            yield item
    for path, key in plan.expected:
        async for item in _yield_file(path, key):
            yield item
    if plan.spj_key:
        async for item in _yield_file(SPJ_DATA_NAME, plan.spj_key):
            yield item


async def stream_problem_data(
    db, problem_id: uuid.UUID, requested_version: str | None = None, *, chunk_size: int = 1024 * 1024
):
    """兼容测试：组 plan 后逐块拉文件（网关走 build + stream_plan_files）。"""
    plan = await build_problem_data_plan(db, problem_id, requested_version=requested_version)
    if plan is None:
        return
    async for item in stream_plan_files(plan, chunk_size=chunk_size):
        yield item


async def submission_needs_spj(
    submission_id: uuid.UUID, *, context: DispatchContext | None = None
) -> bool:
    """提交是否需要 SPJ 特判（派发前节点能力过滤依据；提交 / 题目缺失按 False）。

    dispatch_submission 传入已加载的 context 时不额外查库；独立调用保留薄包装语义。
    """
    if context is not None:
        return context.spj
    async with SessionLocal() as db:
        loaded = await load_dispatch_context(db, submission_id)
        return loaded.spj if loaded is not None else False


async def fail_no_spj_node(submission_id: uuid.UUID) -> None:
    await fail_unsupported(submission_id, "no judge node supports special judge (spj)")


async def fail_unsupported(submission_id: uuid.UUID, reason: str) -> None:
    """无所需能力的在线节点时原子认领，记录 system_error。"""
    async with SessionLocal() as db:
        if not await _claim_submission(db, submission_id, [SubmissionStatus.PENDING]):
            return
        submission = await db.get(Submission, submission_id)
        await _finish_with_error(
            db, SubmissionRepository(db), submission, reason
        )


async def fail_retry_exhausted(submission_id: uuid.UUID) -> None:
    """重派超过阈值：judging/pending 收口为 system_error（契约「超过阈值转 system_error」）。"""
    async with SessionLocal() as db:
        if not await _claim_submission(
            db, submission_id, [SubmissionStatus.PENDING, SubmissionStatus.JUDGING]
        ):
            return
        submission = await db.get(Submission, submission_id)
        await _finish_with_error(db, SubmissionRepository(db), submission, "judge retry exhausted")
