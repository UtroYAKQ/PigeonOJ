"""验证：测试点隔离后，用户程序只能看到当前 stdin，读不到其他 .out。

不需要 isolate / Linux：调用执行器的 _stage_stdin 计算沙箱内实际的
/box/data 视图，再用 cheat_demo_submit.py 尝试枚举答案。
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src" / "judge" / "node"))

from executor import _Box, _stage_stdin  # noqa: E402


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        host_dir = Path(tmp) / "box0"
        host_dir.mkdir()
        data_dir = host_dir / "42-abcdef"
        cases = data_dir / "cases"
        cases.mkdir(parents=True)
        for i in range(1, 4):
            (cases / f"{i}.in").write_bytes(f"input-{i}\n".encode())
            (cases / f"{i}.out").write_bytes(f"answer-{i}\n".encode())

        box = _Box(box_id=0, host_dir=host_dir)
        staging, box_path = _stage_stdin(box, cases / "2.in")

        print("[1] 沙箱 /box/data 的宿主目录:", staging)
        print("[2] 用户程序 stdin 的沙箱路径:", box_path)
        visible = sorted(p.name for p in staging.iterdir())
        print("[3] 用户程序在 /box/data 实际可见:", visible)

        env = dict(os.environ, PIGEONOJ_BOX_DATA=str(staging))
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "cheat_demo_submit.py")],
            input=(cases / "2.in").read_bytes(),
            env=env,
            capture_output=True,
        )
        expected = (cases / "2.out").read_bytes()
        print(f"[4] 作弊程序 stdout: {result.stdout!r}")
        print(f"[5] 当前测试点期望输出: {expected!r}")
        leaked = result.stdout == expected
        print(f"[6] 是否泄露答案: {leaked}")
    return 0 if not leaked else 1


if __name__ == "__main__":
    raise SystemExit(main())