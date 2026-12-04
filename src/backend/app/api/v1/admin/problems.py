"""admin 路由子域：problems。"""
from __future__ import annotations

import uuid

from fastapi import File, Query, Response, UploadFile

from app.api.deps import (
    ProblemImportServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.core.exceptions import PARAM_FORMAT_INVALID, APIError
from app.models.user import User
from app.schemas.problem import (
    FpsImportItemOut,
    FpsImportResult,
)
from app.utils.response import ApiResponse, ok


@router.post("/problems/import", response_model=ApiResponse[FpsImportResult])
async def import_fps_problems(
    service: ProblemImportServiceDep,
    admin: User = _admin,
    file: UploadFile = File(...),
) -> ApiResponse[FpsImportResult]:
    """FPS 题库一键导入（admin；docs/contracts.md §7.8）。

    上传 ZIP（内含 fps XML，兼容 cp437 中文文件名）或单个 XML；逐题建库，
    有测试点直接发布、带 checker 写暂存并保持草稿；单次最多尝试 20 题，
    超出分批上传。导入人即题目 owner。格式错误经服务层转 1001 信封。"""
    # 只多读 1 字节即可判定超限，避免整包先入内存（i18n 复用「压缩包超过 NMB 上限」）
    max_bytes = service.max_archive_bytes
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise APIError(
            PARAM_FORMAT_INVALID,
            f"压缩包超过 {max_bytes // (1024 * 1024)}MB 上限",
            400,
        )
    summary = await service.import_archive(data, file.filename or "", owner=admin)
    return ok(FpsImportResult(
        total_parsed=summary.total_parsed,
        imported=summary.imported,
        truncated=summary.truncated,
        results=[FpsImportItemOut.model_validate(item, from_attributes=True) for item in summary.results],
    ))

@router.get("/problems/export")
async def export_problems_zip(
    service: ProblemImportServiceDep,
    admin: User = _admin,
    ids: str = Query(..., max_length=1000),
) -> Response:
    """批量导出为 ZIP（admin；docs/contracts.md §7.8）。

    `ids` 为逗号分隔的题目 id（≤20）；ZIP 内含单文件 fps.xml（一题一 item，
    可直接经导入端点回灌）。文件下载为原始响应，不经统一信封。"""
    try:
        pid_list = [uuid.UUID(part.strip()) for part in ids.split(",") if part.strip()]
    except ValueError as exc:
        raise APIError(PARAM_FORMAT_INVALID, "ids 必须为逗号分隔的题目 UUID", 400) from exc
    if not pid_list:
        raise APIError(PARAM_FORMAT_INVALID, "ids 不能为空", 400)
    content, filename, _count = await service.export_batch(pid_list)
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@router.get("/problems/{problem_id}/export")
async def export_problem_xml(
    problem_id: uuid.UUID,
    service: ProblemImportServiceDep,
    admin: User = _admin,
) -> Response:
    """单题导出为 fps.xml 附件（admin）：仅生效集内容（测试点 / 生效特判 / 样例）。"""
    content, filename = await service.export_single(problem_id)
    return Response(
        content=content,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
