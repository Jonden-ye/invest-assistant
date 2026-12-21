"""Loopback only, read-only preview. Run with Python 3.10+."""
import doctor
if __name__ == "__main__":
    doctor.check()

import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import sys
import webbrowser
import desk

ROOT=Path(__file__).resolve().parent
class Viewer(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def do_HEAD(self): self.page(False)
    def do_GET(self): self.page(True)
    def page(self,body):
        if (self.path!="/" or self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}" or
                self.headers.get("Sec-Fetch-Site","none") not in ("none","same-origin")):
            return self.send_error(404)
        try:
            page=ROOT/desk.OUTPUT
            if page.resolve()!=page: return self.send_error(404)
            data=page.read_bytes()
        except OSError:
            return self.send_error(503)
        # Activate the same-origin version check only in the local viewer.
        tag=hashlib.sha256(data).hexdigest()
        data=data.replace(b'content="snapshot"', b'content="'+tag.encode()+b'"',1)
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("ETag",'"'+tag+'"')
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        if body: self.wfile.write(data)

def session():
    cli = shutil.which('codex.cmd' if os.name == 'nt' else 'codex')
    print('也可以直接在 Codex 桌面端打开本项目，在新对话中提问。', flush=True)
    if not cli:
        print('未找到可选的 Codex CLI。使用桌面端无需安装 CLI。', flush=True)
    elif sys.stdin.isatty():
        choice = input('是否另开 Codex 命令行对话？这可能联网并使用模型额度。输入 y 确认，回车仅查看工作台。')
        if choice.strip().lower() == 'y':
            try:
                if subprocess.run([cli, '-C', '.'], cwd=ROOT).returncode == 0:
                    return
            except OSError:
                pass
            print('未能启动命令行会话，工作台仍可用。', flush=True)
    from threading import Event
    Event().wait()


def main(offer_cli=False):
    parser = argparse.ArgumentParser(description='打开只读本机工作台')
    parser.add_argument('--no-browser', action='store_true', help='仅启动本机查看服务，不调用浏览器或 Codex')
    args = parser.parse_args()
    try:
        result = desk.export()
    except (desk.Invalid, OSError, sqlite3.Error, ValueError, TypeError, KeyError):
        sys.exit('工作台生成失败，请保留现有记录并检查可写权限和数据库，勿重复录入。')
    try:
        server = ThreadingHTTPServer(('127.0.0.1', 0), Viewer)
    except OSError:
        sys.exit('无法监听本机回环地址，请检查当前环境的本地网络权限。')
    with server:
        addr = f'http://127.0.0.1:{server.server_port}/'
        print(addr, flush=True)
        print(f'本机模拟 · 已有 {result["count"]} 条研究摘要。记录和网页未加密，请勿输入真实资产或账号。')
        print('在 Codex 中打开项目', ROOT)
        print('保留此窗口。按 Ctrl+C 停止。', flush=True)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            if not args.no_browser:
                try:
                    if not webbrowser.open(addr):
                        print('请把上方本机地址粘贴到浏览器。', flush=True)
                except (OSError, webbrowser.Error):
                    print('请把上方本机地址粘贴到浏览器。', flush=True)
            if offer_cli and not args.no_browser:
                session()
            else:
                worker.join()
        except (KeyboardInterrupt, EOFError):
            pass
        finally:
            server.shutdown()


if __name__ == '__main__':
    main()
