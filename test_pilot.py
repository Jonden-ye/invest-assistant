"""Regression tests use throwaway copies exclusively."""
from pathlib import Path
import json,os,sys,subprocess,re,shutil,tempfile,unittest,sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from contextlib import closing
import desk,calc,invest
HERE=Path(__file__).resolve().parent
class Pilot(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t=self.t=Path(self.tmp.name).resolve()
        for name in ['desk.py','invest.py','samples.json','template.html','calc.py','.codex/invest_hook.py','.codex/hooks.json']:
            (t/name).parent.mkdir(exist_ok=True)
            shutil.copyfile(HERE/name,t/name)
        self.swap=patch.object(desk,'ROOT',t)
        self.swap.start()
        self.addCleanup(self.swap.stop)
        self.event=dict(topic='虚构样本甲',prev='new',title='利润增长需核实回款',stage='研究',kind='company',basis='模拟材料',
            evidence='同口径净利润 +5.0%',summary='利润变化不能直接推出估值合理',change='首次核查应收账款',
            source='模拟材料 2025 年度',next='核对应收账款期后是否按时到账',counter='集中交货也可能令期末余额上升')
    def runcli(self,*a):
        p=subprocess.run([sys.executable,'-B','-X','utf8','invest.py',*a],capture_output=True,cwd=self.t,encoding='utf-8',timeout=15)
        return json.loads(p.stdout)
    def hook(self,event='UserPromptSubmit',text='虚构样本甲又有新财报',**kw):
        data=dict(cwd=str(self.t),hook_event_name=event,session_id='testmock',turn_id='t1',prompt=text)
        data.update(kw)
        p=subprocess.run([sys.executable,'-B','-X','utf8','.codex/invest_hook.py'],input=json.dumps(data),capture_output=True,cwd=self.t,encoding='utf-8',timeout=15,check=True)
        return json.loads(p.stdout)
    def test_fresh_process(self):
        self.assertEqual(self.runcli('recall')['total'],0)
        s=self.runcli('save',*[v for k,t in self.event.items() for v in ['--'+k,t]])
        self.assertTrue(s['verified'])
        self.assertEqual(self.runcli('recall','虚构样本甲')['history'][0]['id'],s['id'])
    def test_dedup(self):
        a=desk.save(self.event)
        self.assertEqual(desk.save(self.event)['result'],'duplicate')
        for f in [dict(evidence='同口径净利润 -5.0%'),dict(evidence='同口径净利润 50%'),dict(next='下次如果收回货款就可减轻担忧')]:
            a=desk.save(dict(self.event,prev=a['id'],**f))
            self.assertEqual(a['result'],'added')
        self.assertEqual(a['count'],4)
    def test_ambiguous(self):
        desk.save(dict(self.event,topic='远岭'))
        self.assertEqual(desk.recall('远岭工业')['history'],[])
        desk.save(dict(self.event,topic='远岭工业'))
        self.assertEqual(desk.recall('远岭工业')['topic'],'远岭工业')
        self.assertEqual(desk.recall('远岭')['topic'],'远岭')
        self.assertNotIn('history',desk.recall())
    def test_correction(self):
        a=desk.save(self.event)
        b=desk.save(dict(self.event,stage='更正',prev=a['id']))
        self.assertEqual(desk.recall(self.event['topic'])['history'][0]['prev'],a['id'])
        curr=b
        for i in range(5):curr=desk.save(dict(self.event,prev=curr['id'],next='新的年度核查重点'+str(i)))
        self.assertEqual(desk.recall(self.event['topic'])['last_correction']['id'],b['id'])
        for f in (dict(prev=a['id'],stage='计划'),dict(prev=curr['id'],kind='insurance')):
            with self.assertRaises(desk.Invalid):desk.save(dict(self.event,**f))
    def test_privacy_and_scope(self):
        for text in ['我持仓300股','请勿记录','不记','唔好保存','别保存','https://name:pass@x.co/','https://x.co/?password=s','手机号13500001111','我家资产100万']:
            with self.assertRaises(desk.Invalid):desk.save(dict(self.event,source=text))
        for field in [dict(data={'cash':20}),dict(kind='asset'),dict(summary='这单是可以保证盈利的'),dict(counter='无'),dict(raw='text')]:
            with self.assertRaises(desk.Invalid):desk.save(dict(self.event,**field))
        for text in ('600001 2026-04-30','归母净利润123.45 2026-04-30'):self.assertFalse(desk.sensitive(text))
    def test_sources(self):
        for t in ('模拟材料','2026-99-99 https://./','2025-01-01 https://./','2025-13-30 https://example.org/'):
            with self.assertRaises(desk.Invalid):desk.save(dict(self.event,basis='公开资料',source=t))
        self.assertTrue(desk.date_and_source('示例链接 2025-01-31 https://example.org/test/'))
    def test_independent_math(self):
        self.assertEqual(calc.company(8,10,9,6,5,11)['本期经营现金流净额/净利润'],'60.00%')
        self.assertEqual(calc.company(8,10,9,8.4,5,11)['经营现金流净额同比'],'-6.67%')
        self.assertEqual(calc.policy(50,47,9,50)['按保证价值计算的资金缺口'],'3.00')
        self.assertIn('基数非正',calc.company(-5,2,4,5,2,3)['净利润同比'])
    def test_injection(self):
        desk.save(dict(self.event,summary='分析摘要</script><img src=x onerror=alert(1)>'))
        self.assertNotIn('</script><img',(self.t/desk.OUTPUT).read_text('utf-8'))
    def test_failure_recovery(self):
        with patch.object(desk,'publish',side_effect=OSError()):
            with self.assertRaises(desk.Pending):desk.save(self.event)
        self.assertEqual(desk.export()['count'],1)
        self.assertEqual(desk.save(self.event)['result'],'duplicate')
    def test_concurrent(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results=list(pool.map(desk.save,[self.event]*6))
        self.assertEqual(sum(r['result']=='added' for r in results),1)
    def test_prompt_and_stop(self):
        desk.save(self.event)
        msg=self.hook()['hookSpecificOutput']['additionalContext']
        self.assertIn('同口径净利润',msg)
        ticket=re.search(r'ticket ([0-9a-f]{24})',msg)[1]
        self.assertEqual(self.hook('Stop')['decision'],'block')
        self.assertNotIn('decision',self.hook('Stop',stop_hook_active=True))
        self.assertEqual(self.runcli('skip','--ticket',ticket,'--reason','重复')['result'],'skipped')
        self.assertEqual(self.hook('Stop'),{})
        self.assertEqual(desk.recall()['total'],1)
    def test_private_input(self):
        self.assertEqual(self.hook(text='今天天气如何'),{})
        self.assertIn('本轮禁止保存',str(self.hook(text='这次说个保险的事情，唔好记录')))
        ticket=desk.key('pilot|testmock|t1')[:24]
        with self.assertRaises(desk.Invalid):invest.commit('save',self.event,ticket)
        with patch.dict(os.environ,CODEX_THREAD_ID='testmock'):
            with self.assertRaises(desk.Invalid):invest.check_session(None)
            with self.assertRaises(desk.Invalid):invest.check_session(ticket)
        self.assertEqual(self.hook('Stop'),{})
        self.assertEqual(desk.recall()['total'],0)
    def test_ticket_concurrent(self):
        msg=self.hook()['hookSpecificOutput']['additionalContext']
        ticket=re.search(r'ticket ([0-9a-f]{24})',msg)[1]
        def save(i):
            event=dict(self.event,topic='虚构公司'+str(i))
            return self.runcli('save','--ticket',ticket,*[v for k,t in event.items() for v in ['--'+k,t]])
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(save,range(5)))
        self.assertEqual(sum(r['result']=='added' for r in results),1,results)
        self.assertEqual(desk.recall()['total'],1)
        self.assertEqual(self.hook('Stop'),{})
    def test_wrong_folder(self):
        self.assertEqual(self.hook(cwd=str(self.t.parent)),{})
        self.assertEqual(self.hook(agent_id='sim'),{})
    def test_project_roles(self):
        config=json.loads((HERE/'.codex/hooks.json').read_text('utf8'))
        self.assertEqual(set(config['hooks']),{'Stop','UserPromptSubmit'})
        for name in ['facts','challenger','suitability']:
            body=(HERE/'.codex/agents'/(name+'.toml')).read_text('utf8')
            self.assertIn('name = "'+name+'"',body)
            if sys.version_info>=(3,11):
                import tomllib
                self.assertFalse(tomllib.loads(body)['features']['shell_tool'])
if __name__=='__main__':unittest.main()
