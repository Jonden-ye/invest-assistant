"""No I/O except arguments and stdout. Same-unit, same-period simulated inputs."""
from decimal import Decimal as D,InvalidOperation,localcontext
import sys,json
def num(x):
    v=D(str(x))
    if not v.is_finite() or abs(v)>D('1e14') or v.as_tuple().exponent < -10:raise ValueError()
    return v

def fmt(x):
    return str(x.quantize(D('0.01')))
def ratio(a,b):
    return fmt(a/b*100)+'%' if b>0 else '基数非正，需单独解释'
def growth(a,b):
    return ratio(b-a,a)
def company(p0,p1,c0,c1,r0,r1):
    p0,p1,c0,c1,r0,r1=map(num,(p0,p1,c0,c1,r0,r1))
    if min(r0,r1)<0:raise ValueError()
    return {'净利润同比':growth(p0,p1),'经营现金流净额同比':growth(c0,c1),'应收账款余额同比':growth(r0,r1),
        '上期经营现金流净额/净利润':ratio(c0,p0),'本期经营现金流净额/净利润':ratio(c1,p1),
        '提示':'经营现金流受多项因素影响。不能直接当作客户回款率或买入信号。'}
def policy(paid,guaranteed,illustration,needed):
    paid,guaranteed,illustration,needed=map(num,(paid,guaranteed,illustration,needed))
    if min(paid,guaranteed,illustration,needed)<0 or not paid:raise ValueError()
    return {'保证退保现金价值':fmt(guaranteed),'相对已交保费差额':fmt(guaranteed-paid),
        '按保证价值计算的资金缺口':fmt(max(needed-guaranteed,D(0))),
        '包括演示增量的合计':fmt(guaranteed+illustration),'提示':'演示部分不计入保证可用金额。仅比较同一时点、同一币种的数值。'}
if __name__=='__main__':
    try:
        with localcontext() as ctx:
            ctx.prec=50
            result={'company':company,'policy':policy}[sys.argv[1]](*sys.argv[2:])
            print(json.dumps(result,ensure_ascii=False))
    except (KeyError,IndexError,ValueError,InvalidOperation,TypeError,OverflowError):
        sys.exit('company 上期净利 本期净利 上期经营现金流净额 本期经营现金流净额 上期应收 本期应收 | policy 已交保费 保证退保价值 演示增量 资金需求。只填同单位数字。')
