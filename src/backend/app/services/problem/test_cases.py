from __future__ import annotations
import uuid
from app.core.exceptions import (
    APIError,
    PARAM_FORMAT_INVALID,
    RESOURCE_NOT_FOUND,
    RESOURCE_STATE_CONFLICT,
    SYSTEM_UPSTREAM_FAILURE,
)
from app.core.storage import get_storage
from app.models.problem import (
    Problem, language_choices,
    TestCase,
)
from app.schemas.problem import (
    SamplesUpdate,
    SpjOut,
    SpjUpdate,
    TestCaseItem,
    TestCaseListOut,
    TestCaseOut,
    TestCasesOut,
    TestCasesPatch,
    TestCasesUpdate,
)
from app.utils.datetime import utcnow
from app.services.problem.case_state import derive_case_status, staged_target
from app.services.problem.support import _discard_uploaded, schedule_object_cleanup


def _optional_output(problem: Problem) -> bool:
    return language_choices(problem.pending_languages or problem.allowed_languages) == ("sqlite",)


def _include_output(item: TestCaseItem, optional: bool) -> bool:
    if optional:
        if item.input is None:
            raise APIError(PARAM_FORMAT_INVALID, "SQLite 测试点必须提供初始化 SQL，可为空串", 400)
        return item.includes_output
    if item.has_output is False:
        raise APIError(PARAM_FORMAT_INVALID, "缺少 .out 时可选语言须仅包含 SQLite", 400)
    if not item.input and not item.expected_output:
        raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能为空", 400)
    return True


def _stage_cases(problem: Problem, ids: list[str]) -> None:
    problem.pending_case_ids = ids
    problem.pending_sqlite_standards = None
    problem.pending_verified = False
    problem.case_status = derive_case_status(problem)
    problem.cases_revision += 1


class ProblemTestCases:
    async def get_cases_managed(self, user: object, problem_id: uuid.UUID) -> TestCaseListOut:
        """测试点列表（独立管理端点）：仅题目管理者（admin 或创建者）可读。

        详情响应一律不携带测试点（docs/contracts.md §3.1），
        编辑器经本端点回读目标状态（暂存优先）。
        """
        problem = await self.require_manage(user, problem_id)
        cases = await self.list_cases_view(problem)
        ids, _staged = staged_target(problem)
        updated_at = await self.test_cases.max_updated_at(problem_id, ids)
        return TestCaseListOut(cases=cases, updated_at=updated_at)

    async def get_spj_managed(self, user: object, problem_id: uuid.UUID) -> SpjOut:
        """特判程序目标状态回读（暂存优先；docs/contracts.md §7.5）。

        仅题目管理者可读；暂存 ''（暂存移除）与无特判程序同样返回 code=None。
        """
        problem = await self.require_manage(user, problem_id)
        staged = problem.pending_spj_oss_id is not None
        key = problem.pending_spj_oss_id if staged else problem.spj_oss_id
        code = None
        if key:
            raw, _ = await get_storage().get_bytes(key)
            code = raw.decode("utf-8", errors="replace")
        return SpjOut(code=code, staged=staged)

    async def replace_spj(self, user: object, problem_id: uuid.UUID, body: SpjUpdate) -> None:
        """设置 / 覆盖**暂存**特判程序（生效集不动，验题通过后随 apply 晋升）。"""
        problem = await self._require_editable(user, problem_id, action="编辑特判程序", lock=True)
        if "sqlite" in language_choices(problem.pending_languages or problem.allowed_languages):
            raise APIError(PARAM_FORMAT_INVALID, "SQLite 题不支持特判程序", 400)
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc
        key = f"problems/{problem_id}/spj/{uuid.uuid4()}/code"
        try:
            stored = await storage.put_bytes(key, body.code.encode("utf-8"), "text/x-c++src; charset=utf-8")
        except Exception as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "特判程序上传失败", 502) from exc
        key = stored.object_key
        stale = [k for k in (problem.pending_spj_oss_id,) if k and k != key]
        problem.pending_spj_oss_id = key
        problem.cases_revision += 1
        problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
        problem.case_status = derive_case_status(problem)
        problem.updated_at = utcnow()
        await self.db.flush()
        schedule_object_cleanup(stale)

    async def remove_spj(self, user: object, problem_id: uuid.UUID) -> None:
        """暂存移除特判程序（写 pending_spj_oss_id=''，apply 晋升后生效集置 NULL）。"""
        problem = await self._require_editable(user, problem_id, action="编辑特判程序", lock=True)
        if problem.spj_oss_id is None and problem.pending_spj_oss_id is None:
            raise APIError(RESOURCE_STATE_CONFLICT, "题目未配置特判程序", 409)
        if problem.pending_spj_oss_id == "":
            return  # 已处于暂存移除状态（幂等）
        stale = [k for k in (problem.pending_spj_oss_id,) if k]
        problem.pending_spj_oss_id = ""
        problem.cases_revision += 1
        problem.pending_verified = False  # 任何新的暂存写入都会使「已验」标记失效
        problem.case_status = derive_case_status(problem)
        problem.updated_at = utcnow()
        await self.db.flush()
        schedule_object_cleanup(stale)

    async def replace_cases(self, user: object, problem_id: uuid.UUID, body: TestCasesUpdate) -> None:
        """全量替换**暂存集**（PUT 语义；生效集不动，验题通过后晋升）。"""
        problem = await self._require_editable(user, problem_id, action="编辑测试点", lock=True)
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc
        created: list[TestCase] = []
        uploaded_keys: list[str] = []
        try:
            for idx, item in enumerate(body.cases):
                include_output = _include_output(item, _optional_output(problem))
                input_key = f"problems/{problem_id}/cases/{uuid.uuid4()}/input"
                output_key = f"problems/{problem_id}/cases/{uuid.uuid4()}/output"
                stored_input = await storage.put_bytes(input_key, (item.input or "").encode("utf-8"), "text/plain; charset=utf-8")
                input_key = stored_input.object_key
                uploaded_keys.append(input_key)
                if not include_output:
                    output_key = None
                else:
                    stored_output = await storage.put_bytes(
                        output_key, (item.expected_output or "").encode("utf-8"), "text/plain; charset=utf-8"
                    )
                    output_key = stored_output.object_key
                    uploaded_keys.append(output_key)
                created.append(TestCase(
                    problem_id=problem_id,
                    name=item.name or str(idx + 1),
                    input_oss_id=input_key,
                    expected_output_oss_id=output_key,
                    sort_order=item.sort_order or idx + 1,
                ))
        except Exception as exc:
            await _discard_uploaded(storage, uploaded_keys)
            if isinstance(exc, APIError):
                raise
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "测试点上传失败", 502) from exc
        # 行不可变：旧行退役留档（历史判题结果外键恒有效），目标状态整体写入暂存集
        await self.test_cases.add_test_cases(created)
        _stage_cases(problem, [str(row.id) for row in created])
        await self.db.flush()

    async def list_cases_view(self, problem: Problem) -> list[TestCaseOut]:
        """管理角色编辑用：目标状态（暂存优先）回读内容，附 staged 标记。"""
        ids, staged = staged_target(problem)
        rows = await self.test_cases.list_by_ids(problem.id, ids)
        return await self._cases_out(problem.id, rows, staged=staged)

    async def patch_cases(self, user: object, problem_id: uuid.UUID, body: TestCasesPatch) -> None:
        """增量更新**暂存集**（PATCH /problems/{id}/test-cases）：只改动提交的行。

        行不可变版本化：对既有点的任何有效变更生成新行（origin_id 指回原行），
        未改动点在目标状态中沿用原 id；delete_ids 表示目标状态中不含该点。
        生效集在晋升前不受影响。

        - upserts 带 id：改名 / 调序 / 换内容。input / expected_output 缺省或 null = 保持
          不变。传字符串则整体替换该侧内容，空字符串写入空对象，has_output=False 移除 .out。
        - upserts 不带 id：新增，允许空输入和可选输出。
        - 至少保留一个测试点：目标状态不允许为空（生效集非空后永不为空的不变式）
        """
        problem = await self._require_editable(user, problem_id, action="编辑测试点", lock=True)
        if not body.upserts and not body.delete_ids:
            return  # 空 PATCH：不触碰任何集合状态

        base_ids, _staged = staged_target(problem)
        base_set = set(base_ids)
        rows_by_id = {tc.id: tc for tc in await self.test_cases.list_by_problem(problem_id)}
        upsert_ids = [item.id for item in body.upserts if item.id is not None]
        if len(upsert_ids) != len(set(upsert_ids)):
            raise APIError(PARAM_FORMAT_INVALID, "同一测试点被重复更新", 400)
        overlap = set(upsert_ids) & set(body.delete_ids)
        if overlap:
            raise APIError(PARAM_FORMAT_INVALID, "测试点不能同时更新和删除", 400)
        unknown = [cid for cid in upsert_ids + list(body.delete_ids) if cid not in base_set]
        if unknown:
            raise APIError(RESOURCE_NOT_FOUND, "测试点不存在", 404)
        try:
            storage = get_storage()
        except OSError as exc:
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "对象存储服务未配置或不可用", 502) from exc

        uploaded_keys: list[str] = []

        async def _upload(kind: str, content: str) -> str:
            key = f"problems/{problem_id}/cases/{uuid.uuid4()}/{'input' if kind == 'input' else 'output'}"
            stored = await storage.put_bytes(key, content.encode("utf-8"), "text/plain; charset=utf-8")
            uploaded_keys.append(stored.object_key)
            return stored.object_key

        async def _resolve_side(row: TestCase, field: str, content: str | None) -> str | None:
            """None=沿用原引用；与存储内容一致则复用（避免无谓新版本）；否则上传新对象。"""
            oss_field = "input_oss_id" if field == "input" else "expected_output_oss_id"
            current_key = getattr(row, oss_field)
            if content is None:
                return current_key
            if not current_key:
                return await _upload(field, content)
            raw, _ = await storage.get_bytes(current_key)
            if raw.decode("utf-8", errors="replace") == content:
                return current_key
            return await _upload(field, content)

        # 目标序列：(位置键, id)。未触碰成员保持其在目标视图中的相对位置；
        # 被 upsert 触碰的成员 / 新增行使用提交的 sort_order（前端按全列表下标下发，允许空洞）
        entries: list[tuple[int, uuid.UUID]] = []
        sort_overrides: dict[uuid.UUID, int] = {
            item.id: item.sort_order for item in body.upserts if item.id is not None and item.sort_order
        }
        deleted = set(body.delete_ids)

        try:
            id_map: dict[uuid.UUID, uuid.UUID] = {}
            brand_new: list[tuple[int, uuid.UUID]] = []
            for index, item in enumerate(body.upserts):
                if item.id is None:
                    new_input = item.input or ""
                    new_output = item.expected_output or ""
                    include_output = _include_output(item, _optional_output(problem))
                    if not _optional_output(problem) and not new_input.strip() and not new_output.strip():
                        raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能为空", 400)
                    row = TestCase(
                        problem_id=problem_id,
                        name=item.name or str(index + 1),
                        input_oss_id=await _upload("input", new_input),
                        expected_output_oss_id=(
                            await _upload("output", new_output) if include_output else None
                        ),
                        origin_id=None,
                        sort_order=item.sort_order or index + 1,
                    )
                    await self.test_cases.add_test_case(row)
                    brand_new.append((item.sort_order or index + 1, row.id))
                    continue
                row = rows_by_id[item.id]
                provided = {
                    field: getattr(item, field)
                    for field in ("input", "expected_output")
                    if getattr(item, field) is not None
                }
                if not _optional_output(problem) and len(provided) == 2 and all(not value.strip() for value in provided.values()):
                    raise APIError(PARAM_FORMAT_INVALID, "测试点输入和输出不能同时为空", 400)
                new_input_key = await _resolve_side(row, "input", item.input)
                if item.has_output is False:
                    if not _optional_output(problem):
                        raise APIError(PARAM_FORMAT_INVALID, "缺少 .out 时可选语言须仅包含 SQLite", 400)
                    new_output_key = None
                else:
                    output = item.expected_output
                    if item.has_output and output is None and row.expected_output_oss_id is None:
                        output = ""
                    new_output_key = await _resolve_side(row, "expected_output", output)
                new_name = item.name if item.name is not None else row.name
                changed = (
                    new_input_key != row.input_oss_id
                    or new_output_key != row.expected_output_oss_id
                    or new_name != row.name
                )
                if changed:
                    # 行不可变：生成新版本行，origin_id 指回原行；原行退役留档（外键恒有效）
                    new_row = TestCase(
                        problem_id=problem_id,
                        origin_id=row.id,
                        name=new_name,
                        input_oss_id=new_input_key,
                        expected_output_oss_id=new_output_key,
                        sort_order=row.sort_order,
                    )
                    await self.test_cases.add_test_case(new_row)
                    id_map[item.id] = new_row.id

            position_of = {cid: idx + 1 for idx, cid in enumerate(base_ids)}
            for cid in base_ids:
                if cid in deleted:
                    continue
                key = sort_overrides.get(cid) or position_of[cid]
                entries.append((key, id_map.get(cid, cid)))
            entries.extend(brand_new)
            entries.sort(key=lambda pair: pair[0])
            target = [cid for _, cid in entries]
            if not target:
                # 目标状态为空 = 删除全部测试点：违反「生效集非空后永不为空」不变式
                raise APIError(PARAM_FORMAT_INVALID, "至少保留一个测试点", 400)
            _stage_cases(problem, [str(cid) for cid in target])
            await self.db.flush()
        except Exception as exc:
            await _discard_uploaded(storage, uploaded_keys)
            if isinstance(exc, APIError):
                raise
            raise APIError(SYSTEM_UPSTREAM_FAILURE, "测试点上传失败", 502) from exc

    async def apply_pending_cases(self, user: object, problem_id: uuid.UUID) -> Problem:
        """显式生效（点「保存」才晋升）：把已通过验题的暂存改动晋升为生效集。

        测试点与特判程序一并晋升（docs/contracts.md §7.5）。
        前置：存在暂存改动且已打「已验待生效」标记；任何新的暂存写入都会清除标记。
        """
        problem = await self._require_editable(user, problem_id, action="应用测试点", lock=True)
        if problem.pending_case_ids is None and problem.pending_spj_oss_id is None:
            raise APIError(RESOURCE_STATE_CONFLICT, "没有待生效的改动", 409)
        if not problem.pending_verified:
            raise APIError(RESOURCE_STATE_CONFLICT, "暂存改动尚未通过验题，不能生效", 409)
        if problem.pending_languages is not None:
            problem.allowed_languages = problem.pending_languages
            problem.pending_languages = None
        if "sqlite" not in language_choices(problem.allowed_languages):
            problem.sqlite_standards = None
        else:
            if not problem.pending_case_ids or set(problem.pending_sqlite_standards or {}) != set(problem.pending_case_ids):
                raise APIError(RESOURCE_STATE_CONFLICT, "SQLite 标准库不完整，请重新验题", 409)
            problem.sqlite_standards = problem.pending_sqlite_standards
            problem.pending_sqlite_standards = None
        if problem.pending_case_ids is not None:
            problem.active_case_ids = problem.pending_case_ids
            problem.pending_case_ids = None
        pending_spj = problem.pending_spj_oss_id
        if pending_spj is not None:
            # '' = 暂存移除特判程序（生效置 NULL）；非空 key = 暂存覆盖
            stale = [k for k in (problem.spj_oss_id,) if k and k != (pending_spj or None)]
            problem.spj_oss_id = pending_spj or None
            problem.pending_spj_oss_id = None
            schedule_object_cleanup(stale)
        problem.pending_verified = False
        problem.case_status = derive_case_status(problem)
        problem.cases_revision += 1
        await self.db.flush()
        return problem

    async def replace_samples(self, user: object, problem_id: uuid.UUID, body: SamplesUpdate) -> None:
        problem = await self._require_editable(user, problem_id, action="编辑样例")
        # explanation 仅在非空时落键（JSONB 存量格式保持 {"input", "output"} 干净）
        problem.samples = [
            {
                "input": s.input,
                "output": s.output if _optional_output(problem) else (s.output or ""),
                **({"explanation": s.explanation} if s.explanation else {}),
            }
            for s in body.samples
        ]
        problem.samples_updated_at = utcnow()
        problem.updated_at = utcnow()
        await self.db.flush()

    async def patch_cases_view(
        self, user: object, problem_id: uuid.UUID, body: TestCasesPatch
    ) -> TestCasesOut:
        """增量更新测试点并回读目标状态（路由层不再直读 service.problems）。"""
        await self.patch_cases(user, problem_id, body)
        problem = await self.problems.get_by_id(problem_id)
        cases = await self.list_cases_view(problem) if problem else []
        return TestCasesOut(cases=cases)
