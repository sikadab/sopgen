"""Interactive menu launcher for sopgen."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(cmd):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return subprocess.run([sys.executable, "-m", "sopgen"] + cmd, cwd=str(ROOT), env=env).returncode


def ask(prompt, default=""):
    v = input(prompt).strip()
    return v or default


def main():
    while True:
        print()
        print("=" * 52)
        print("  sopgen — 护理操作培训视频解析程序")
        print("=" * 52)
        print(" 1. 环境自检 (doctor)")
        print(" 2. 解析本地视频文件 (mp4/mkv 等)")
        print(" 3. 解析已有帧目录")
        print(" 4. 采集钉钉窗口画面 (先点开并播放视频)")
        print(" 5. 解析采集目录 (run --capture)")
        print(" 6. 查看内置操作模板")
        print(" 7. 运行单元测试")
        print(" 0. 退出")
        c = ask("请选择 [0-7]: ")
        if c == "0":
            print("已退出。")
            return 0
        if c == "1":
            run(["doctor"])
        elif c == "2":
            p = ask("视频文件路径: ")
            if p:
                out = ask("输出目录（回车自动生成）: ")
                args = ["run", "--video", p]
                if out:
                    args += ["--out", out, "--overwrite"]
                run(args)
        elif c == "3":
            p = ask("帧目录路径: ")
            if p:
                out = ask("输出目录（回车自动生成）: ")
                args = ["run", "--frames", p]
                if out:
                    args += ["--out", out, "--overwrite"]
                run(args)
        elif c == "4":
            out = ask("采集输出目录（默认 out/capture）: ", str(ROOT / "out" / "capture"))
            sec = ask("采集秒数（默认 900）: ", "900")
            print("请先确认钉钉窗口已打开目标视频并处于播放状态。")
            run(["collect", "--out", out, "--seconds", sec])
        elif c == "5":
            p = ask("采集目录路径: ")
            if p:
                out = ask("输出目录（回车自动生成）: ")
                args = ["run", "--capture", p]
                if out:
                    args += ["--out", out, "--overwrite"]
                run(args)
        elif c == "6":
            run(["profiles"])
        elif c == "7":
            env = dict(os.environ)
            env["PYTHONUTF8"] = "1"
            subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=str(ROOT), env=env)
        else:
            print("无效选择。")
        input("\n按回车返回菜单...")


if __name__ == "__main__":
    sys.exit(main())
