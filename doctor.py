"""Deployment checks. No model, login, browser, or investment records required."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
MAC_HOOK = 'sh ./run.sh .codex/invest_hook.py'
WIN_HOOK = 'python -B -X utf8 .codex/invest_hook.py'


def check():
    if sys.version_info < (3, 10):
        sys.exit('需要 Python 3.10 或更高版本。请按 README.md 检查解释器。')
    try:
        import sqlite3
        import socket
        import webbrowser
        from http.server import ThreadingHTTPServer
    except ImportError as err:
        sys.exit(f'缺少 Python 标准库模块 {err.name}，请安装带 SQLite 的完整 Python 3。')

    needed = [
        'AGENTS.md', 'PLAYBOOK.md', 'desk.py', 'invest.py', 'view.py', 'start.py',
        'template.html', 'samples.json', 'calc.py', 'run.sh', '.codex/invest_hook.py',
        '.codex/hooks.json', '打开工作台.command', '开始和理财师对话.command',
        *[f'.codex/agents/{name}.toml' for name in ('facts','challenger','suitability')],
    ]
    for name in needed:
        file = ROOT / name
        if not file.is_file() or file.resolve() != file or not file.stat().st_size:
            sys.exit(f'缺少或无法读取项目文件 {name}，请确认打开了完整项目，保留隐藏目录 .codex。')
        if name.endswith(('.sh', '.command')) and not file.read_bytes().startswith(b'#!/bin/sh\n'):
            sys.exit(f'{name} 格式不正确，请恢复 UTF-8 无 BOM 和 LF 换行的原版脚本。')

    import desk
    try:
        hooks = json.loads((ROOT/'.codex/hooks.json').read_text('utf8'))['hooks']
        for event in ('UserPromptSubmit', 'Stop'):
            action = hooks[event][0]['hooks'][0]
            if action['command'] != MAC_HOOK or action['commandWindows'] != WIN_HOOK:
                raise ValueError()
        desk.sample()
        if (ROOT / 'template.html').read_text('utf8').count(desk.TOKEN) != 1:
            raise ValueError()
    except (KeyError, IndexError, TypeError, OSError, ValueError):
        sys.exit('工作台模板、模拟样例或项目钩子配置不完整，请恢复相应的发布版文件。')
    try:
        with tempfile.TemporaryFile(dir=ROOT) as probe:
            probe.write(b'ok')
            probe.flush()
    except OSError:
        sys.exit('项目目录不可写。请打开已解压、本人可读写的项目文件夹。')
    try:
        desk.check_storage()
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
        sys.exit('本地记录或路径异常。请停用工作台，保留数据库、附属文件和快照，核对备份后再恢复。')


if __name__ == '__main__':
    check()
    print(f'自检通过 · Python {sys.version.split()[0]} · SQLite 可用 · 项目文件齐全 · 目录可写')
    print('未启动浏览器、登录或调用模型。角色与钩子的实际加载请在 Codex 新对话里验证。')
    if os.name == 'posix':
        for name in ('打开工作台.command', '开始和理财师对话.command'):
            if not os.access(ROOT / name, os.X_OK):
                print(f'提示：{name} 无双击执行权限，可在终端运行 sh "./{name}"。')
