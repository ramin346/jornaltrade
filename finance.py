"""Independent owner-only cash ledger. All booked amounts are integer toman."""
import os, sqlite3, uuid, csv, io, re, json
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from contextlib import contextmanager
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
TZ=ZoneInfo("Asia/Tehran")
CATS=["خرید سرور ایران","خرید سرور خارج","تمدید سرورها","خرید ترافیک","خرید IP","دامنه و CDN","هزینه پنل و ربات","تبلیغات","خسارت سرور مسدود","کارمزد تبدیل ارز","بازپرداخت مشتریان","نرم‌افزار و اشتراک","مالیات","هزینه شخصی","سایر"]
def today(): return datetime.now(TZ).date()
@contextmanager
def db():
    path=os.getenv("FINANCE_DB","finance.db")
    c=sqlite3.connect(path)
    try:
        os.chmod(path,0o600)
        c.execute("PRAGMA foreign_keys=ON")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS businesses(id INTEGER PRIMARY KEY,uid INTEGER,name TEXT,UNIQUE(uid,name));
        CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY,bid INTEGER REFERENCES businesses(id),name TEXT,opening INTEGER,UNIQUE(bid,name));
        CREATE TABLE IF NOT EXISTS entries(id TEXT PRIMARY KEY,bid INTEGER REFERENCES businesses(id),day TEXT,kind TEXT,src INTEGER REFERENCES accounts(id),dst INTEGER REFERENCES accounts(id),amount INTEGER,currency TEXT,original TEXT,rate TEXT,category TEXT,note TEXT,reversal TEXT UNIQUE REFERENCES entries(id));
        CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY,bid INTEGER REFERENCES businesses(id),kind TEXT,name TEXT,data TEXT);
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,bid INTEGER,stamp TEXT,action TEXT,detail TEXT);
        """)
        yield c
        c.commit()
    except: c.rollback(); raise
    finally: c.close()
def num(s):
    v=Decimal(str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789")).replace(",","").replace("٬",""))
    if not v.is_finite() or v<=0 or v>Decimal("1e15"): raise ValueError("amount")
    return v
def money(s): 
    v=num(s)
    if v!=v.to_integral_value(): raise ValueError("integer toman")
    return int(v)
def convert(amount,currency,rate):
    a=num(amount)
    if currency=="تومان": r=Decimal(1)
    elif currency=="ریال": r=Decimal("0.1")
    elif currency in ("USD","USDT","EUR"): r=num(rate)
    else: raise ValueError("currency")
    total=int((a*r).quantize(Decimal(1),rounding=ROUND_HALF_UP))
    if not 0<total<=10**15: raise ValueError("range")
    return total,str(a),str(r)
def active(uid,c):
    with db() as d:
        for name in ("V2Ray","فروش کفش","شخصی"): d.execute("INSERT OR IGNORE INTO businesses(uid,name) VALUES(?,?)",(uid,name))
        rows=d.execute("SELECT id,name FROM businesses WHERE uid=? ORDER BY id",(uid,)).fetchall()
    return next((x for x in rows if x[0]==c.user_data.get("finance_bid")),rows[0])
def accounts(bid):
    with db() as d: return d.execute("SELECT id,name,opening FROM accounts WHERE bid=? ORDER BY id",(bid,)).fetchall()
def balances(bid):
    with db() as d:
        return d.execute("""SELECT a.id,a.name,a.opening+COALESCE((SELECT SUM(e.amount) FROM entries e WHERE e.dst=a.id),0)-COALESCE((SELECT SUM(e.amount) FROM entries e WHERE e.src=a.id),0) FROM accounts a WHERE a.bid=?""",(bid,)).fetchall()
def totals(bid,start,end):
    with db() as d:
        rows=d.execute("SELECT kind,amount,reversal FROM entries WHERE bid=? AND day BETWEEN ? AND ?",(bid,start,end)).fetchall()
    income=sum(a*(-1 if rev else 1) for k,a,rev in rows if k=="income")
    expense=sum(a*(-1 if rev else 1) for k,a,rev in rows if k=="expense")
    return income,expense
def book(bid,records):
    with db() as d:
        valid={x[0] for x in d.execute("SELECT id FROM accounts WHERE bid=?",(bid,))}
        for e in records:
            if any(x not in valid for x in (e[4],e[5]) if x is not None): raise ValueError("account")
            d.execute("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",e)
            d.execute("INSERT INTO audit(bid,stamp,action,detail) VALUES(?,?,?,?)",(bid,datetime.now(TZ).isoformat(),"book",e[0]))
def menu():
    return K([[B("📊 داشبورد مالی",callback_data="f:dash"),B("🏢 کسب‌وکارها",callback_data="f:biz")],[B("💰 درآمد",callback_data="f:income"),B("💸 هزینه",callback_data="f:expense")],[B("🏦 حساب‌ها",callback_data="f:accounts"),B("↔️ انتقال",callback_data="f:transfer")],[B("🖥 سرورها",callback_data="f:server"),B("📅 تمدیدها",callback_data="f:renew")],[B("🎯 اهداف و صندوق‌ها",callback_data="f:goal"),B("💳 بدهی و مطالبات",callback_data="f:debt")],[B("📈 گزارش",callback_data="f:report"),B("🧠 تحلیل",callback_data="f:analysis")],[B("🔍 جستجو",callback_data="f:search"),B("↩️ برگشت تراکنش",callback_data="f:reverse")],[B("📁 CSV",callback_data="f:csv"),B("🏠 خانه",callback_data="home")]])
def fmt(v): return f"{v:,} تومان"
def report(bid):
    t=today(); i,e=totals(bid,t.replace(day=1).isoformat(),t.isoformat()); di,de=totals(bid,t.isoformat(),t.isoformat())
    return f"فروش امروز: {fmt(di)}\nهزینه امروز: {fmt(de)}\nدرآمد ثبت‌شده ماه میلادی: {fmt(i)}\nهزینه ثبت‌شده ماه: {fmt(e)}\nخالص نقدی ثبت‌شده: {fmt(i-e)}\nسود قابل برداشت: نامشخص (تعهدات، مالیات و تکمیل داده باید بررسی شوند)\nموجودی دفتری حساب‌ها: {fmt(sum(x[2] for x in balances(bid)))}"
async def callback(u,c,a):
    uid=u.effective_user.id; m=u.callback_query.message; bid,name=active(uid,c)
    if a=="f:menu": await m.reply_text("مدیریت مالی | "+name,reply_markup=menu()); return
    if a=="f:biz":
        with db() as d: rows=d.execute("SELECT id,name FROM businesses WHERE uid=?",(uid,)).fetchall()
        await m.reply_text("انتخاب کسب‌وکار",reply_markup=K([[B(n,callback_data=f"f:use:{i}")] for i,n in rows]+[[B("کسب‌وکار جدید",callback_data="f:newbiz")]])); return
    if a.startswith("f:use:"):
        key=int(a.split(":")[-1])
        with db() as d: ok=d.execute("SELECT 1 FROM businesses WHERE uid=? AND id=?",(uid,key)).fetchone()
        if ok: c.user_data["finance_bid"]=key
        await m.reply_text("انتخاب شد.",reply_markup=menu()); return
    if a in ("f:dash","f:report","f:analysis"):
        await m.reply_text(name+"\n"+report(bid),reply_markup=menu()); return
    if a=="f:accounts":
        await m.reply_text("\n".join(f"{i} | {n}: {fmt(v)}" for i,n,v in balances(bid)) or "حسابی نیست.",reply_markup=K([[B("حساب جدید",callback_data="f:addaccount")],[B("بازگشت",callback_data="f:menu")]])); return
    if a in ("f:income","f:expense"):
        ac=accounts(bid)
        if not ac:
            await m.reply_text("ابتدا یک حساب بساز.",reply_markup=K([[B("ساخت حساب",callback_data="f:addaccount")]])); return
        await m.reply_text("حساب را انتخاب کن:",reply_markup=K([[B(n,callback_data=f"f:pick:{a[2:]}:{i}")] for i,n,_ in ac])); return
    if a.startswith("f:pick:"):
        _,_,kind,key=a.split(":"); key=int(key)
        if kind not in ("income","expense") or key not in {x[0] for x in accounts(bid)}: return
        c.user_data["finance_wizard"]={"bid":bid,"kind":kind,"acc":key}
        await m.reply_text("ارز را انتخاب کن:",reply_markup=K([[B(x,callback_data="f:cur:"+x)] for x in ("تومان","ریال","USD","USDT","EUR")])); return
    if a.startswith("f:cur:"):
        w=c.user_data.get("finance_wizard"); cur=a.split(":")[-1]
        if not w or w["bid"]!=bid or cur not in ("تومان","ریال","USD","USDT","EUR"): return
        w["currency"]=cur; c.user_data["finance_action"]="wizard_amount"
        await m.reply_text("فقط مبلغ را وارد کن."); return
    if a.startswith("f:cat:"):
        w=c.user_data.get("finance_wizard"); cats=CATS if w and w["kind"]=="expense" else ["فروش","سایر درآمد"]
        if not w or w["bid"]!=bid or "amount" not in w: return
        w["category"]=cats[int(a.split(":")[-1])]; c.user_data["finance_action"]="wizard_note"
        await m.reply_text("توضیح را بنویس یا - بفرست."); return
    if a=="f:confirm":
        pending=c.user_data.pop("finance_pending",None)
        if not pending or pending[0]!=bid: await m.reply_text("درخواست منقضی شده."); return
        try: book(bid,pending[1]); await m.reply_text("ثبت شد.",reply_markup=menu())
        except sqlite3.IntegrityError: await m.reply_text("ثبت تکراری یا نامعتبر.")
        return
    if a=="f:csv":
        with db() as d: rows=d.execute("SELECT * FROM entries WHERE bid=? ORDER BY day",(bid,)).fetchall()
        out=io.StringIO(); w=csv.writer(out); w.writerow(["id","business","date","kind","source","destination","toman","currency","original","rate","category","note","reversal"])
        for row in rows: w.writerow(["'"+x if isinstance(x,str) and x.startswith(("=","+","-","@","\t","\r")) else x for x in row])
        await m.reply_document(io.BytesIO(out.getvalue().encode("utf-8-sig")),filename="finance.csv"); return
    if a in ("f:server","f:goal","f:debt","f:renew"):
        kind=a[2:]
        with db() as d: rows=d.execute("SELECT name,data FROM items WHERE bid=? AND kind=?",(bid,"server" if kind=="renew" else kind)).fetchall()
        if kind=="renew":
            t=today(); sums={7:0,15:0,30:0}
            for n,data in rows:
                x=json.loads(data); delta=(date.fromisoformat(x["due"])-t).days
                for days in sums:
                    if 0<=delta<=days: sums[days]+=x["amount"]
            await m.reply_text("\n".join(f"{k} روز: {fmt(v)}" for k,v in sums.items()),reply_markup=menu()); return
        await m.reply_text(("\n".join(n+" | "+str(json.loads(v)) for n,v in rows) or "موردی ثبت نشده.")[:3500],reply_markup=K([[B("افزودن",callback_data="f:add"+kind)],[B("بازگشت",callback_data="f:menu")]])); return
    prompts={"income":"شناسه حساب | مبلغ | ارز (تومان/ریال/USD/USDT/EUR) | نرخ تومان | دسته | توضیح | تاریخ میلادی اختیاری","expense":"شناسه حساب | مبلغ | ارز | نرخ تومان | دسته | توضیح | تاریخ اختیاری\nدسته‌ها: "+"، ".join(CATS),"transfer":"شناسه مبدا | شناسه مقصد | مبلغ تومان","addaccount":"نام حساب | موجودی اولیه تومان (صفر مجاز)","newbiz":"نام کسب‌وکار","search":"عبارت جستجو","reverse":"شناسه کامل تراکنش","addserver":"نام سرور | کشور | ارائه‌دهنده | هزینه تمدید تومان | تاریخ تمدید YYYY-MM-DD","addgoal":"نام هدف | مبلغ هدف تومان | مبلغ ذخیره‌شده | تاریخ هدف YYYY-MM-DD","adddebt":"بدهی یا طلب | نام | مبلغ تومان | سررسید YYYY-MM-DD"}
    action=a[2:]
    if action in prompts:
        c.user_data["finance_action"]=action
        await m.reply_text(prompts[action]+"\n"+("\n".join(f"{i}: {n}" for i,n,_ in accounts(bid)) if action in ("income","expense","transfer") else ""))
async def message(u,c):
    action=c.user_data.get("finance_action")
    if not action: return False
    m=u.message; uid=u.effective_user.id; bid,name=active(uid,c)
    try:
        if action.startswith("wizard_"):
            w=c.user_data.get("finance_wizard")
            if not w or w["bid"]!=bid: raise ValueError()
            if action=="wizard_amount":
                w["original"]=str(num(m.text))
                if w["currency"] in ("USD","USDT","EUR"):
                    c.user_data["finance_action"]="wizard_rate"; await m.reply_text("نرخ واقعی هر واحد ارز به تومان؟"); return True
                w["amount"],w["original"],w["rate"]=convert(w["original"],w["currency"],"1")
            elif action=="wizard_rate":
                w["amount"],w["original"],w["rate"]=convert(w["original"],w["currency"],m.text)
            elif action=="wizard_note":
                if not m.text or len(m.text)>500: raise ValueError()
                e=(uuid.uuid4().hex,bid,today().isoformat(),w["kind"],w["acc"] if w["kind"]=="expense" else None,w["acc"] if w["kind"]=="income" else None,w["amount"],w["currency"],w["original"],w["rate"],w["category"],m.text,None)
                c.user_data["finance_pending"]=(bid,[e]); c.user_data.pop("finance_action",None); c.user_data.pop("finance_wizard",None)
                await m.reply_text(f"تأیید ثبت در {name}: {fmt(e[6])}\\n{e[10]} | {e[11]}".replace("\\n","\n"),reply_markup=K([[B("تأیید",callback_data="f:confirm"),B("لغو",callback_data="f:menu")]])); return True
            cats=CATS if w["kind"]=="expense" else ["فروش","سایر درآمد"]
            c.user_data.pop("finance_action",None)
            await m.reply_text("دسته را انتخاب کن:",reply_markup=K([[B(x,callback_data=f"f:cat:{i}")] for i,x in enumerate(cats)])); return True
        p=[x.strip() for x in m.text.split("|")]
        if action in ("income","expense","transfer","reverse"):
            if action=="reverse":
                with db() as d: row=d.execute("SELECT * FROM entries WHERE bid=? AND id=? AND reversal IS NULL AND NOT EXISTS(SELECT 1 FROM entries r WHERE r.reversal=entries.id)",(bid,p[0])).fetchone()
                if not row: raise ValueError()
                e=(uuid.uuid4().hex,bid,today().isoformat(),row[3],row[5],row[4],*row[6:12],row[0])
            elif action=="transfer":
                src,dst=map(int,p[:2]); amount=money(p[2])
                if src==dst: raise ValueError()
                e=(uuid.uuid4().hex,bid,today().isoformat(),action,src,dst,amount,"تومان",str(amount),"1","انتقال","",None)
            else:
                acc=int(p[0]); amount,original,rate=convert(p[1],p[2],p[3]); day=date.fromisoformat(p[6]) if len(p)>6 else today()
                if day>today(): raise ValueError()
                e=(uuid.uuid4().hex,bid,day.isoformat(),action,acc if action=="expense" else None,acc if action=="income" else None,amount,p[2],original,rate,p[4],p[5],None)
            c.user_data["finance_pending"]=(bid,[e]); await m.reply_text(f"تأیید ثبت در {name}: {action}\n{fmt(e[6])}\n{e[10]} | {e[11]}",reply_markup=K([[B("تأیید",callback_data="f:confirm"),B("لغو",callback_data="f:menu")]]))
        elif action=="search":
            with db() as d: rows=d.execute("SELECT id,day,kind,amount,note FROM entries WHERE bid=? AND (note LIKE ? OR category LIKE ?) ORDER BY day DESC LIMIT 15",(bid,"%"+p[0]+"%","%"+p[0]+"%")).fetchall()
            await m.reply_text(("\n".join(str(x) for x in rows) or "نتیجه‌ای نیست")[:3900])
        else:
            with db() as d:
                if action=="newbiz": d.execute("INSERT INTO businesses(uid,name) VALUES(?,?)",(uid,p[0]))
                elif action=="addaccount": d.execute("INSERT INTO accounts(bid,name,opening) VALUES(?,?,?)",(bid,p[0],0 if p[1]=="0" else money(p[1])))
                else:
                    kind=action[3:]
                    if kind=="server": n=p[0]; data={"country":p[1],"provider":p[2],"amount":money(p[3]),"due":date.fromisoformat(p[4]).isoformat()}
                    elif kind=="goal": n=p[0]; data={"target":money(p[1]),"saved":0 if p[2]=="0" else money(p[2]),"due":date.fromisoformat(p[3]).isoformat()}
                    elif kind=="debt": n=p[1]; data={"type":p[0],"amount":money(p[2]),"due":date.fromisoformat(p[3]).isoformat()}
                    else: raise ValueError()
                    d.execute("INSERT INTO items(bid,kind,name,data) VALUES(?,?,?,?)",(bid,kind,n,json.dumps(data,ensure_ascii=False)))
            await m.reply_text("ذخیره شد.",reply_markup=menu())
        c.user_data.pop("finance_action",None)
    except (ValueError,IndexError,AttributeError,ArithmeticError,sqlite3.Error): await m.reply_text("ورودی نامعتبر یا تکراری؛ دوباره تلاش کن یا /cancel.")
    return True
