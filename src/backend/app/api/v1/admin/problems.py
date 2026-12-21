"""admin 路由子域：problems。"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import File, Query, Response, UploadFile

from app.api.deps import (
    ProblemImportServiceDep,
)
from app.api.v1.admin import router
from app.api.v1.admin.common import _admin
from app.core.exceptions import PARAM_FORMAT_INVALID, APIError
from app.enums import ProblemVisibility
from app.models.user import User
from app.schemas.problem import (
    ProblemImportItemOut,
    ProblemImportResult,
)
from app.utils.response import ApiResponse, ok

@router.post("/problems/import", response_model=ApiResponse[ProblemImportResult])
async def import_problem_packages(
    service: ProblemImportServiceDep,
    admin: User = _admin,
    file: UploadFile = File(...),
    package_format: str = Query("auto", alias="format"),
    visibility: Literal["public", "private"] = Query("public"),
) -> ApiResponse[ProblemImportResult]:
    """题目包一键导入（admin；docs/contracts.md §7.8）。

    支持 FPS XML / ZIP、Polygon standard package ZIP、Kattis/ICPC package ZIP。
    `format=auto`（默认）按 problem.xml / problem.yaml / fps 根元素自动识别。
    有测试点直接发布，无测试点保持草稿；导入人即题目 owner。
    visibility 控制整批新题的可见范围，不改变发布规则。
    """
    # 只多读 1 字节即可判定超限，避免整包先入内存（i18n 复用「压缩包超过 NMB 上限」）
    max_bytes = service.max_archive_bytes
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise APIError(
            PARAM_FORMAT_INVALID,
            f"压缩包超过 {max_bytes // (1024 * 1024)}MB 上限",
            400,
        )
    summary = await service.import_archive(
        data, file.filename or "", owner=admin, package_format=package_format,
        visibility=ProblemVisibility(visibility),
    )
    return ok(ProblemImportResult(
        total_parsed=summary.total_parsed,
        imported=summary.imported,
        truncated=summary.truncated,
        format=summary.format,
        results=[
            ProblemImportItemOut.model_validate(item, from_attributes=True)
            for item in summary.results
        ],
    ))

@router.get("/problems/export")
async def export_problems_zip(
    service: ProblemImportServiceDep,
    admin: User = _admin,
    ids: str = Query(..., max_length=1000),
    package_format: str = Query("fps", alias="format"),
    version: str = Query("2025-09"),
) -> Response:
    """批量导出为 ZIP（admin；docs/contracts.md §7.8）。

    `ids` 为逗号分隔的题目 id（≤20）。fps: ZIP 内含单文件 fps.xml；
    polygon / icpc: ZIP 内含每题一个题目包目录。文件为原始响应，不经统一信封。
    """
    try:
        pid_list = [uuid.UUID(part.strip()) for part in ids.split(",") if part.strip()]
    except ValueError as exc:
        raise APIError(PARAM_FORMAT_INVALID, "ids 必须为逗号分隔的题目 UUID", 400) from exc
    if not pid_list:
        raise APIError(PARAM_FORMAT_INVALID, "ids 不能为空", 400)
    content, filename, _count = await service.export_batch(
        pid_list, package_format=package_format, version=version,
    )
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

@router.get("/problems/{problem_id}/export")
async def export_problem_package(
    problem_id: uuid.UUID,
    service: ProblemImportServiceDep,
    admin: User = _admin,
    package_format: str = Query("fps", alias="format"),
    version: str = Query("2025-09"),
) -> Response:
    """单题导出（admin）：fps.xml 或 Polygon / Kattis-ICPC ZIP。"""
    content, filename, media_type = await service.export_single(
        problem_id, package_format=package_format, version=version,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
