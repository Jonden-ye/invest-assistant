"""Append-only, simulated investment research. No transactions, no private vault."""
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from time import sleep
import sqlite3, json, os, tempfile, sys, re, unicodedata
from urllib.parse import urlsplit,unquote
from contextlib import closing
from datetime import datetime, timezone, timedelta
from hashlib import sha256

ROOT=Path(__file__).resolve().parent
OUTPUT="AI理财师_对话工作台.html"
TOKEN="__DESK_EVENTS__"
BJ=timezone(timedelta(hours=8))
SAMPLE_IDS=('s3','s6','s8')
LIMITS=dict(topic=48,title=80,summary=360,source=460,counter=280,evidence=320,change=280,next=230)
PRIVATE=re.compile(r'(?:\d[ ()（）+-]*){11,}|@|私钥|真实持仓|验证码|身份证|手机号|银行卡|家庭住址|保单号|密码|口令|密钥|登录凭证|账户余额|我的存款|我的资产|不要记|唔好记|别记录|不留档|不要保存|sk-[a-z0-9]{10,}|(?:https?://\S*[?#]\S*(?:key|token|sig|auth|pass)=)',re.I)
DENY=re.compile(r'(?:别|不要|不用|不许|唔好|禁止|无需|不想|不准|请勿|不需要).{0,8}(?:留档|记|存|归档|写|沉淀|同步|上屏)|不留痕|不记|不保存|不留档|不记录|我(?:的|家|本人|自己)?(?:持有|持仓|买了|卖了|存款|资产|账户|保单|余额)|客户姓名|证件号|微信号|住址|off the record|do not (?:save|record)',re.I)
def sensitive(s):
    v=unicodedata.normalize('NFKC',unquote(s))
    v=re.sub(r'(?<!\d)20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}(?!\d)','[date]',v)
    v=re.sub(r'(?<!\d)\d{6}\s+(?=20\d{2}年)','[symbol] ',v)
    return bool(DENY.search(v) or '@' in v or PRIVATE.search(re.sub(r'https://[^\s?#]+','',v,flags=re.I)) or re.search(r'(?i)(?:https?://\S*[?#]\S*(?:key|sig|auth|token|pass|password|secret|session|credential|code)=|bearer\s+[a-z0-9._-]+)',v))
def date_and_source(src):
    found=False
    for y,m,d in re.findall(r'(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)',src):
        try:date=datetime(int(y),int(m),int(d),tzinfo=BJ)
        except ValueError:return False
        if date>datetime.now(BJ):return False
        found=True
    urls=re.findall(r'https://[^\s，。；（）]+',src)
    if not found or not urls:return False
    for uri in urls:
        parts=urlsplit(uri)
        host=parts.hostname or ''
        if parts.username or parts.password or not re.fullmatch(r'(?:[a-z0-9][\w-]*\.)+[a-z]{2,}',host,re.ASCII):return False
    return True
class Invalid(ValueError): pass
class Pending(Invalid):
    def __init__(self,oid):
        self.oid=oid
        super().__init__('摘要已入库，工作台尚未确认。请用 invest.py export 重建，不要重录。')
def check(ok,msg):
    if not ok: raise Invalid(msg)
def clean(s,n):
    check(isinstance(s,str) and 0<len(s.strip())<=n and not any(unicodedata.category(c).startswith('C') for c in s),'字段为空、过长或含换行等控制字符')
    s=s.strip()
    check(not sensitive(s),'检测到敏感内容、长号或拒绝记录')
    return s

def norm(x):return re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',x).casefold())
def key(x):return sha256(x.encode('utf-8')).hexdigest()
def now():return datetime.now(BJ).strftime('%Y-%m-%dT%H:%M:%S')
def storage_path(check_all=False):
    path=ROOT/'records.db'
    # Never overwrite a remaining snapshot with an empty one or follow redirected data.
    names=('records.db','records.db-wal','records.db-shm','records.db-journal')
    for name in names+((OUTPUT,'.runtime') if check_all else ()):
        item=ROOT/name
        try: info=item.lstat()
        except FileNotFoundError:continue
        check(S_ISDIR(info.st_mode) if name=='.runtime' else S_ISREG(info.st_mode) and info.st_nlink==1,
              '运行文件路径异常，请保留原件后检查')
    if not path.exists():
        check(not any((ROOT/name).exists() for name in (OUTPUT,'records.db-wal','records.db-shm','records.db-journal')),
              '缺少研究库，已保留现有页面和附属文件，请先核对备份')
    return path


def check_storage():
    path=storage_path(check_all=True)
    if path.exists():
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=8)) as db:
            check(db.execute('PRAGMA quick_check').fetchone()==('ok',),'研究库校验未通过')
            for oid, payload in db.execute('SELECT id,payload FROM notes'):
                event=json.loads(payload)
                check(isinstance(event,dict) and event['id']==oid and event['topic'],'记录格式异常')


def connect():
    db=sqlite3.connect(storage_path(),timeout=8)
    db.execute('CREATE TABLE IF NOT EXISTS notes (id TEXT PRIMARY KEY, topic TEXT NOT NULL, at TEXT NOT NULL, payload TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS idx_topic ON notes(topic)')
    return db

def entries(db):
    return [json.loads(x[0]) for x in db.execute("SELECT payload FROM notes ORDER BY rowid")]

def encoded(items):
    return json.dumps(items,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')

def sample():
    items=json.loads((ROOT/'samples.json').read_text('utf-8'))
    check([i['id'] for i in items]==list(SAMPLE_IDS),'样例索引不符')
    return items

def publish(db):
    template=(ROOT/'template.html').read_text('utf-8-sig')
    check(template.count(TOKEN)==1,"工作台模板标记错误")
    rows=entries(db)
    blob=encoded(sample()+rows)
    dest=ROOT/OUTPUT
    tmp=tempfile.NamedTemporaryFile(dir=ROOT,delete=False)
    try:
        with tmp:
            tmp.write(template.replace(TOKEN,blob).encode('utf-8'))
            tmp.flush()
            os.fsync(tmp.fileno())
        # A Windows browser or indexer can briefly hold the previous snapshot open.
        for attempt in range(6):
            try:
                os.replace(tmp.name,dest)
                break
            except PermissionError:
                if attempt==5:raise
                sleep(0.04)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    check(blob in dest.read_text('utf-8'),'页面回读不符')
    return len(rows)

def export():
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        return dict(count=publish(db),page=OUTPUT)

def recall(query='',*,exact=False):
    """Explicit topic or phrase. Do not infer an identity from a partial match."""
    term=norm(query)
    with closing(connect()) as db:
        rows=entries(db)
    topics={}
    for event in reversed(rows):
        topics.setdefault(event['topic'],[]).append(event)
    if not term:return dict(total=len(rows),topics=[dict(topic=n,last=v[0]['id']) for n,v in list(topics.items())[:64]])
    matches=[(n,v) for n,v in topics.items() if norm(n)==term]
    if len(matches)!=1:
        names=[n for n in topics if len(term)>=2 and (norm(n) in term or term in norm(n))] if not exact else []
        return dict(total=len(rows),matches=names[:8],head='new',history=[])
    name,items=matches[0]
    result=dict(total=len(rows),topic=name,head=items[0]['id'],count=len(items),history=items[:3])
    last=next((r for r in items if r['stage']=='更正'),None)
    if last and last not in items[:3]:result['last_correction']=last
    return result

def save(fields):
    fields=dict(fields)
    check(set(fields)==set(LIMITS)|{'prev','basis','stage','kind'},'字段不完整或多余，研究不能修改资产或行情')
    for k,n in LIMITS.items():fields[k]=clean(fields[k],n)
    check(not re.search(r'(?i)https?://|[<>{}]',fields['topic']),'请提供纯文本标的名')
    check(len(norm(fields['topic']))>=2 and fields['topic'] not in ('资产分布','收盘与关注板块'),'请使用唯一的标的名')
    check(fields['kind'] in ('company','insurance','fund','sector'),'标的类型无效')
    check(fields['basis'] in ('模拟材料','公开资料','用户陈述'),'依据分类无效')
    check(fields['stage'] in ('研究','计划','更正','复盘','待核'),'阶段无效')
    if fields['basis']=='公开资料':
        check(date_and_source(fields['source']),'公开资料须有日期及原文 https 链接')
    for name in ('evidence','counter','next','summary'):
        check(len(norm(fields[name]))>=6 and fields[name] not in ('暂无更多信息','暂无反方意见','暂无其他资料'),'请补足具体的证据、反证、结论和改判条件')
    check(len({norm(fields[x]) for x in ['evidence','counter','summary','next']})==4,'各项分析不可重复凑数')
    check(not re.search(r'保证盈利|稳赚不赔|肯定翻倍|必定上涨|必赚|一定会涨|包赚不赔|直接满仓',fields['title']+fields['summary']),'不能将收益承诺当成研究结论')
    prev=fields.pop('prev')
    check(prev=='new' or (isinstance(prev,str) and re.fullmatch(r'r[a-f0-9]{14}',prev)),'前序编号无效')
    topic=norm(fields['topic'])
    def fp(e):return key(json.dumps({k:e[k] for k in fields},sort_keys=True,ensure_ascii=False))
    with closing(connect()) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            last=db.execute('SELECT payload FROM notes WHERE topic=? ORDER BY rowid DESC LIMIT 1',(topic,)).fetchone()
            older=json.loads(last[0]) if last else None
            if older:
                check(older['kind']==fields['kind'],'同一主题的类型不一致，请核实标的')
                fields['topic']=older['topic']
            if older and fp(fields)==fp(older):
                check(prev in (older['id'],older.get('prev','new')),'旧摘要不能覆盖最新记录')
                row=older
                action='duplicate'
            else:
                check(prev==(older['id'] if older else 'new'),'出现新版本。先重新查本主题，再判断有无新增依据')
                check(older or fields['stage']!='更正','更正必须关联旧结论')
                status={'更正':'已更正','待核':'待核实'}.get(fields['stage'],'待跟进')
                oid='r'+key(prev+'|'+fp(fields))[:14]
                row=dict(fields,id=oid,at=now(),status=status)
                if older:row['prev']=prev
                db.execute('INSERT INTO notes VALUES (?,?,?,?)',(oid,topic,row['at'],json.dumps(row,ensure_ascii=False)))
                action='added'
        try:
            with db:
                db.execute('BEGIN IMMEDIATE')
                stored=db.execute('SELECT payload FROM notes WHERE id=?',(row['id'],)).fetchone()
                check(stored and json.loads(stored[0])==row,'数据库未能回读')
                count=publish(db)
        except (OSError,ValueError,sqlite3.Error,KeyError,TypeError):
            raise Pending(row['id']) from None
    return dict(result=action,id=row['id'],previous=row.get("prev","new"),topic=row['topic'],count=count,page=OUTPUT,verified=True)

def run(action):
    if action=='export':return export()
    raise Invalid('只支持重建，业务写入请使用 invest.py')
if __name__=='__main__':
    if sys.argv[1:]==['export']:print(export())
    else:print('使用 invest.py 进行查询和记录');sys.exit(2)
