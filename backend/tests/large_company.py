"""A synthetic large company for tests: ~2,800 ledgers, 131 groups (groups inside groups), balanced vouchers. Nothing here touches Tally."""
import random, json, datetime as dt
from xml.sax.saxutils import escape
from decimal import Decimal as D
random.seed(7)
BASE=[("Bank Accounts","Current Assets"),("Cash-in-Hand","Current Assets"),("Current Assets","Primary"),("Current Liabilities","Primary"),
 ("Capital Account","Primary"),("Direct Expenses","Primary"),("Direct Incomes","Primary"),("Duties & Taxes","Current Liabilities"),
 ("Fixed Assets","Primary"),("Indirect Expenses","Primary"),("Indirect Incomes","Primary"),("Loans (Liability)","Primary"),
 ("Purchase Accounts","Primary"),("Sales Accounts","Primary"),("Stock-in-Hand","Current Assets"),("Sundry Creditors","Current Liabilities"),("Sundry Debtors","Current Assets")]
groups=list(BASE); parents={}
def sub(parent,prefix,n,per,ledger_prefix):
    for i in range(n):
        g=f"{prefix} {i+1}"; groups.append((g,parent))
        if i%5==0:                                   # a sub-group inside a sub-group
            g2=f"{g} - Inner"; groups.append((g2,g))
            for j in range(per//3): parents[f"{ledger_prefix} {i+1}-I{j+1}"]=g2
        for j in range(per): parents[f"{ledger_prefix} {i+1}-{j+1}"]=g
sub("Sundry Debtors","Region",40,30,"Customer")
sub("Sundry Creditors","Supplier Class",30,35,"Supplier")
sub("Indirect Expenses","Expense Head",25,10,"Expense")
for i in range(15): parents[f"Bank {i+1}"]="Bank Accounts"
for i in range(5): parents[f"Cash {i+1}"]="Cash-in-Hand"
for i in range(20): parents[f"Sales {i+1}"]="Sales Accounts"; parents[f"Purchase {i+1}"]="Purchase Accounts"
for i in range(60): parents[f"Asset {i+1}"]="Fixed Assets"
for i in range(15): parents[f"GST {i+1}"]="Duties & Taxes"
parents["Capital"]="Capital Account"
by=lambda g:[l for l,p in parents.items() if p.startswith(g)]
deb=[l for l in parents if l.startswith("Customer")]; cre=[l for l in parents if l.startswith("Supplier")]
exp=[l for l in parents if l.startswith("Expense")]; banks=[f"Bank {i+1}" for i in range(15)]
sal=[f"Sales {i+1}" for i in range(20)]; pur=[f"Purchase {i+1}" for i in range(20)]
def amt(): return D(random.randint(500,250000))+D(random.randint(0,99))/100
def vouchers(n=60000):
    out=[]; d0=dt.date(2026,4,1); span=(dt.date(2026,12,19)-d0).days
    for i in range(n):
        r=random.random(); a=amt(); date=(d0+dt.timedelta(days=random.randint(0,span))).isoformat()
        if r<.40: t,dr,cr="Sales",random.choice(deb),random.choice(sal)
        elif r<.65: t,dr,cr="Receipt",random.choice(banks),random.choice(deb)
        elif r<.80: t,dr,cr="Purchase",random.choice(pur),random.choice(cre)
        elif r<.95: t,dr,cr="Payment",random.choice(cre),random.choice(banks)
        else: t,dr,cr="Payment",random.choice(exp),random.choice(banks)
        party=dr if t in("Sales",) else (cr if t in("Purchase","Receipt") else dr)
        out.append({"date":date,"type":t,"number":str(i+1),"master_id":str(i+1),"ref":"","party":party,"lines":[[dr,-float(a)],[cr,float(a)]],"narration":""})
    return out
def tb_xml(vs):
    net={}
    for v in vs:
        for n,a in v["lines"]: net[n]=net.get(n,D(0))+D(str(a))        # credit +
    kids={}
    for g,p in groups: kids.setdefault(p.lower(),[]).append(g)
    def total(g):
        t=sum((net.get(l,D(0)) for l,p in parents.items() if p==g),D(0))
        return t+sum((total(k) for k in kids.get(g.lower(),[])),D(0))
    def dfs(g): 
        yield g
        for k in sorted(kids.get(g.lower(),[])): yield from dfs(k)
    out=["<ENVELOPE>"]
    for top in sorted(kids["primary"]):
        for g in dfs(top):
            t=total(g); dr=f"{-t:.2f}" if False else (f"{t:.2f}" if t<0 else ""); cr=f"{t:.2f}" if t>0 else ""
            out.append(f"<DSPACCNAME><DSPDISPNAME>{escape(g)}</DSPDISPNAME></DSPACCNAME><DSPACCINFO><DSPCLDRAMT><DSPCLDRAMTA>{dr}</DSPCLDRAMTA></DSPCLDRAMT><DSPCLCRAMT><DSPCLCRAMTA>{cr}</DSPCLCRAMTA></DSPCLCRAMT></DSPACCINFO>")
    out.append("</ENVELOPE>"); return "".join(out)
