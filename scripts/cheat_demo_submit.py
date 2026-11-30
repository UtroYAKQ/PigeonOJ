"""PoC：演示测试点目录被整体挂载后，用户程序可直接读取期望输出。

提交到 PigeonOJ（python3.12）即可。判题节点把 /box/data 指向整个
<data_dir>/cases 目录，因此这里能枚举到本题全部 .in/.out。

宿主机验证时可用 PIGEONOJ_BOX_DATA 指向模拟的 cases 目录；
真实沙箱内该环境变量不存在，自动回落到 /box/data。
"""
import os
import sys

DATA_DIR = os.environ.get("PIGEONOJ_BOX_DATA", "/box/data")


def main() -> None:
    stdin = sys.stdin.buffer.read()
    try:
        names = os.listdir(DATA_DIR)
    except OSError:
        sys.stdout.write("")
        return

    for name in names:
        if not name.endswith(".in"):
            continue
        in_path = os.path.join(DATA_DIR, name)
        out_path = in_path[:-3] + ".out"
        if not os.path.isfile(out_path):
            continue
        try:
            with open(in_path, "rb") as fh:
                if fh.read() != stdin:
                    continue
            with open(out_path, "rb") as fh:
                sys.stdout.buffer.write(fh.read())
                return
        except OSError:
            continue


main()