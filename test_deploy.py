"""Offline deployment checks. Each case uses a clean, disposable project."""
import contextlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import desk


HERE = Path(__file__).resolve().parent
PYTHON = [sys.executable, '-B', '-X', 'utf8']
SCRIPTS = ('打开工作台.command', '开始和理财师对话.command')
PROJECT = (
    'calc.py', 'desk.py', 'doctor.py', 'start.py', 'view.py', 'invest.py',
    'samples.json', 'template.html', 'AGENTS.md', 'PLAYBOOK.md', 'run.sh',
    '.codex/hooks.json', '.codex/invest_hook.py', '.codex/agents/facts.toml',
    '.codex/agents/challenger.toml', '.codex/agents/suitability.toml', *SCRIPTS,
)


class Deploy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve() / '模拟 项目 甲'
        for name in PROJECT:
            f = self.project / name
            f.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(HERE / name, f)
        self.db = self.project / 'records.db'
        self.page = self.project / desk.OUTPUT

    def invoke(self, *args, payload=None, ok=True):
        result = subprocess.run([*PYTHON, *args], cwd=self.project,
                                input=payload, capture_output=True, timeout=20, encoding='utf8')
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        return result.stdout if ok else result.stderr

    def hook(self, prompt, turn):
        event = dict(cwd=str(self.project), hook_event_name='UserPromptSubmit',
                     session_id='offline', turn_id=str(turn), prompt=prompt)
        return json.loads(self.invoke('.codex/invest_hook.py', payload=json.dumps(event)))

    @contextlib.contextmanager
    def viewer(self, index=0):
        # On macOS execute the actual launcher from outside its directory.
        if os.name == 'posix':
            cmd = ['/bin/sh', str(self.project/SCRIPTS[index])]
        else:
            cmd = [*PYTHON, str(self.project/('view.py', 'start.py')[index])]
        with subprocess.Popen([*cmd, '--no-browser'], cwd=self.project.parent,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding='utf8') as child:
            output = queue.Queue()
            reader = threading.Thread(target=lambda: output.put(child.stdout.readline()), daemon=True)
            reader.start()
            try:
                addr = output.get(timeout=20).strip()
                self.assertRegex(addr, r'^http://127\.0\.0\.1:\d+/$')
                yield int(addr.rsplit(':', 1)[1][:-1])
            finally:
                child.terminate()
                child.wait(timeout=10)
                reader.join(timeout=2)

    def request(self, port, path='/', headers=None, method='GET'):
        with contextlib.closing(HTTPConnection('127.0.0.1', port, timeout=8)) as http:
            http.request(method, path, headers=headers or {})
            result = http.getresponse()
            return result.status, result.getheader('ETag'), result.read()

    def test_setup_and_research(self):
        self.assertEqual(self.hook('请在 Mac 部署 AI 理财师，检查环境并启动工作台。', 1), {})
        self.assertFalse((self.project/'.runtime').exists())
        self.assertFalse(self.db.exists())
        self.assertIn('ticket', str(self.hook('虚构甲公司的部署成本会拖累利润吗？', 2)))
        self.assertIn('本轮禁止保存', str(self.hook('只聊不记，虚构甲公司现金流怎样？', 3)))
        self.assertEqual(json.loads(self.invoke('invest.py', 'recall'))['total'], 0)

    def test_repeat_launch(self):
        self.assertIn('自检通过', self.invoke('doctor.py'))
        self.assertFalse(self.db.exists())
        with self.viewer() as port:
            status, before, html = self.request(port)
            self.assertEqual(status, 200)
            self.assertIn(b'content="'+before.strip('"').encode()+b'"', html)
            self.assertEqual(json.loads(self.invoke('invest.py','recall'))['total'], 0)
            added = json.loads(self.invoke(
                'invest.py', 'save', '--topic', '虚构甲公司', '--prev', 'new', '--kind', 'company',
                '--stage', '研究', '--basis', '模拟材料', '--title', '回款需要核实',
                '--summary', '利润增加不代表经营现金流增加', '--evidence', '上期利润三亿本期五亿',
                '--counter', '可能存在季度结算差异', '--source', '模拟财报', '--change', '首次核对',
                '--next', '下期核对实际到账数据'))
            self.assertTrue(added['verified'])
            status, after, body = self.request(port, method='HEAD')
            self.assertEqual((status, body), (200, b''))
            self.assertNotEqual(before, after)
            self.assertIn(added['id'].encode(), self.request(port)[2])
        with self.viewer(1) as port:
            self.assertEqual(self.request(port)[1], after)
            info = json.loads(self.invoke('invest.py', 'recall', '虚构甲公司'))
            self.assertEqual((info['total'], info['head']), (1, added['id']))

    def test_local_only(self):
        with self.viewer() as port:
            for path in ['/records.db', '/.codex/hooks.json', '/?file=records.db']:
                self.assertEqual(self.request(port, path)[0], 404)
            for header in [{'Host': 'localhost'}, {'Sec-Fetch-Site': 'cross-site'}]:
                self.assertEqual(self.request(port, headers=header)[0], 404)
            self.assertEqual(self.request(port, method='POST')[0], 501)

    def test_preserve_orphan_and_bad_database(self):
        self.page.write_bytes(b'old snapshot')
        self.assertIn('保留', self.invoke('view.py', '--no-browser', ok=False))
        self.assertFalse(self.db.exists())
        self.db.write_bytes(b'not a database' * 16)
        self.assertIn('保留', self.invoke('start.py', '--no-browser', ok=False))
        self.assertEqual(self.page.read_bytes(), b'old snapshot')
        self.assertEqual(self.db.read_bytes(), b'not a database' * 16)

    def test_incomplete_download(self):
        (self.project/'template.html').unlink()
        self.assertIn('template.html', self.invoke('view.py', '--no-browser', ok=False))
        self.assertFalse(self.db.exists())
        self.assertFalse(self.page.exists())


if __name__ == '__main__':
    unittest.main()
