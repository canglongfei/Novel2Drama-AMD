# ==========================================
# Project: Novel2Drama-AMD (A卡短剧流水线)
# Author: B站：弑神者十香，github：canglongfei
# GitHub: https://github.com/canglongfei/Novel2Drama-AMD
# ==========================================
# -*- coding: utf-8 -*-
"""Start-Py 的包装器：跑完把退出码写进环境变量 DSH_EXIT_FILE 指的文件。

GUI 用 Start-Process 拿不到子进程退出码（PowerShell 的老毛病），
所以让 python 自己把真实退出码写下来，GUI 再读文件。

  python runner.py assemble.py --shots shots.json --tts
"""
import os
import runpy
import sys
import traceback


def main():
    if len(sys.argv) < 2:
        print("runner.py: 缺少要执行的脚本", file=sys.stderr)
        return 2
    script = sys.argv[1]
    sys.argv = sys.argv[1:]
    code = 0
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    except BaseException:
        traceback.print_exc()
        code = 1
    finally:
        dst = os.environ.get("DSH_EXIT_FILE")
        if dst:
            try:
                with open(dst, "w", encoding="utf-8") as f:
                    f.write(str(code))
            except Exception:
                pass
    return code


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)