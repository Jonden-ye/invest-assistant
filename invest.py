"""Project-only CLI used by Codex. No raw chat logging."""
import sys,json,argparse,sqlite3,os,re
from pathlib import Path
from datetime import datetime
import desk

def send(data):
    print(json.dumps(data,ensure_ascii=False))
def ticket_file(ticket):
    desk.check(re.fullmatch(r'[0-9a-f]{24}',ticket),'回执编号错误')
    return desk.ROOT/'.runtime'/(ticket+'.json')

def read_ticket(ticket):
    path=ticket_file(ticket)
    desk.check(not path.is_symlink() and path.resolve()==path and path.is_file(),'回执不存在或已过期')
    state=json.loads(path.read_text(encoding='utf-8'))
    desk.check(0<=(datetime.now(desk.BJ).timestamp()-state['time'])<7200,'回执已过期')
    return state

def write_ticket(ticket,obj):
    path=ticket_file(ticket)
    desk.check(path.resolve()==path,'无效目录')
    path.parent.mkdir(exist_ok=True)
    temp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    try:
        with temp.open('x',encoding='utf-8') as f: json.dump(obj,f)
        os.replace(temp,path)
    finally:temp.unlink(missing_ok=True)

def check_session(ticket):
    # Optional defense when the local command carries Codex's thread identifier.
    # Non-Codex local processes are not authenticated by this marker.
    session=os.environ.get('CODEX_THREAD_ID') or os.environ.get('CODEX_SESSION_ID')
    folder=desk.ROOT/'.runtime'
    if not session or not folder.is_dir():return
    desk.check(folder.resolve()==folder,'回执目录不正确')
    scope=desk.key('scope|'+session)
    for f in folder.glob('*.json'):
        if not re.fullmatch('[0-9a-f]{24}',f.stem):continue
        try:state=read_ticket(f.stem)
        except (ValueError,FileNotFoundError):continue
        if state.get('scope')==scope:
            desk.check(state.get('allow') and f.stem==ticket,'当前会话禁止记录，或缺少该轮归档回执')
def main():
    parser=argparse.ArgumentParser(description="查询、追加去敏研究摘要，或重建只读页面",allow_abbrev=False)
    subs=parser.add_subparsers(dest='cmd',required=True)
    s=subs.add_parser('recall')
    s.add_argument('query',nargs='?',default='')
    subs.add_parser('export')
    s=subs.add_parser('save',allow_abbrev=False)
    s.add_argument('--ticket')
    for f in [*desk.LIMITS,'prev','basis','kind','stage']:
        s.add_argument('--'+f,required=True)
    s=subs.add_parser('skip')
    s.add_argument('--ticket',required=True)
    s.add_argument('--reason',required=True,choices=['重复','闲聊','无新增','拒绝','隐私','不确定','只查','失败'])
    args=vars(parser.parse_args())
    action=args.pop('cmd')
    if action=='recall':return desk.recall(args['query'])
    if action=='export':return desk.export()
    ticket=args.pop('ticket',None)
    if action=='save':check_session(ticket)
    if not ticket:return desk.save(args)
    lock=ticket_file(ticket).with_suffix('.lock')
    try:
        lock.mkdir()
    except FileExistsError:
        raise desk.Invalid('本轮有未结束的操作，请先核对记录') from None
    try:return commit(action,args,ticket)
    finally:lock.rmdir()

def commit(action,args,ticket):
    state=read_ticket(ticket)
    if action=='skip':
        desk.check(not state.get('done'),'本轮已经有回执')
        write_ticket(ticket,dict(state,done='skipped',why=args['reason']))
        return dict(result='skipped',reason=args['reason'])
    if ticket:
        desk.check(state.get('allow') and not state.get('done'),'本轮不允许写入，或已有回执')
    try:result=desk.save(args)
    except desk.Pending as error:
        write_ticket(ticket,dict(state,done='saved',id=error.oid))
        raise
    if ticket:write_ticket(ticket,dict(state,done='saved',id=result['id']))
    return result

if __name__=='__main__':
    try:send(main())
    except (ValueError,sqlite3.Error,OSError,KeyError,TypeError) as err:
        send(dict(result='error',detail=str(err) if isinstance(err,desk.Invalid) else '读写失败。请检查权限、备份及工作台文件。'))
        sys.exit(1)
