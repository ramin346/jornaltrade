import json, math
from datetime import datetime
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
def core():
    import bot
    return bot
def settings(uid):
    with core().db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS profiles(uid INTEGER PRIMARY KEY,data TEXT)")
        row=db.execute("SELECT data FROM profiles WHERE uid=?",(uid,)).fetchone()
    return json.loads(row[0]) if row else {"active":"default","accounts":{"default":{"name":"اصلی","balance":10000,"risk":1,"daily":3,"streak":3,"maxtrades":5}},"check":["ساختار H1 مشخص است","ناحیه M15 مشخص است","تأیید M3 دارم","حد ضرر مشخص است","ورود احساسی نیست"]}
def save(uid,p):
    with core().db() as db:
        db.execute("CREATE TABLE IF NOT EXISTS profiles(uid INTEGER PRIMARY KEY,data TEXT)")
        db.execute("INSERT OR REPLACE INTO profiles VALUES(?,?)",(uid,json.dumps(p,ensure_ascii=False)))
def account(uid):
    p=settings(uid); return p["active"],p["accounts"][p["active"]]
def selected(uid,rs):
    aid,_=account(uid)
    return [r for r in rs if json.loads(r[2]).get("account","default")==aid]
def metrics(uid,mode):
    aid,a=account(uid); rs=selected(uid,core().rows(uid,mode)); balance=a["balance"]; peak=balance; dd=0; streak=0; today=0; n=0; sessions={}; days={}
    for _,t,d,r in rs:
        v=json.loads(d); risk=float(v.get("risk",0)); pnl=balance*r*risk/100; balance+=pnl; peak=max(peak,balance); dd=max(dd,(peak-balance)/peak*100); streak=streak+1 if r<0 else 0
        date=datetime.fromisoformat(t).astimezone(core().TZ).date()
        if date==core().now().date(): today+=pnl; n+=1
        sessions.setdefault(v.get("session","Unknown"),[]).append(r); days[date]=days.get(date,0)+r
    rr=[r[3] for r in rs]; gain=sum(x for x in rr if x>0); loss=-sum(x for x in rr if x<0)
    return a,rs,balance,dd,streak,today,n,gain,loss,sessions,days
def warnings(uid,mode):
    a,rs,b,dd,streak,today,n,*_=metrics(uid,mode)
    out=[]
    if today<=-a["balance"]*a["daily"]/100: out.append("سقف ضرر روزانه ثبت‌شده")
    if streak>=a["streak"]: out.append("ضرر متوالی")
    if n>=a["maxtrades"]: out.append("سقف تعداد معاملات روزانه")
    return out
def menu():
    return K([[B("حساب‌ها",callback_data="p:accounts"),B("داشبورد",callback_data="p:dash")],[B("محاسبه لات",callback_data="p:calc"),B("قوانین ریسک",callback_data="p:risk")],[B("چک‌لیست",callback_data="p:check"),B("ویرایش چک‌لیست",callback_data="p:edit")],[B("خانه",callback_data="home")]])
async def callback(u,c,a):
    uid=u.effective_user.id; m=u.callback_query.message; p=settings(uid); aid,acc=account(uid); mode=c.user_data.get("mode","real")
    if a=="p:menu": await m.reply_text("ابزارهای حرفه‌ای",reply_markup=menu())
    elif a=="p:accounts":
        await m.reply_text("حساب فعال: "+acc["name"],reply_markup=K([[B(v["name"],callback_data="p:use:"+k)] for k,v in p["accounts"].items()]+[[B("حساب جدید",callback_data="p:add")],[B("بازگشت",callback_data="p:menu")]]))
    elif a.startswith("p:use:"):
        key=a.split(":")[-1]
        if key in p["accounts"]: p["active"]=key; save(uid,p)
        await m.reply_text("حساب انتخاب شد.",reply_markup=menu())
    elif a=="p:dash":
        a,rs,b,dd,streak,today,n,gain,loss,sessions,days=metrics(uid,mode)
        pf=f"{gain/loss:.2f}" if loss else ("∞" if gain else "—")
        report=f"{a['name']} | {mode}\n"+core().stats(rs)+f"\nموجودی تخمینی: {b:.2f}\nافت سرمایه بسته‌شده: {dd:.2f}%\nProfit Factor (R): {pf}\nضرر متوالی: {streak}\nنتیجه امروز: {today:+.2f}\n"
        if sessions: report+="بهترین سشن (R): "+max(sessions,key=lambda k:sum(sessions[k]))+"\n"
        if days: report+="بهترین روز: "+str(max(days,key=days.get))+"\n"
        report+="هشدار: "+("، ".join(warnings(uid,mode)) or "موردی نیست")
        await m.reply_text(report,reply_markup=menu())
    elif a in ("p:add","p:risk","p:calc","p:edit"):
        c.user_data["pro"]=a[2:]
        prompts={"add":"نام حساب و موجودی اولیه را با | جدا کن: Demo|10000","risk":"ریسک هر معامله٪، سقف ضرر روزانه٪، ضرر متوالی، تعداد معاملات روزانه؛ مثال: 1 3 3 5","calc":"ورود، حد ضرر، ارزش تغییر یک واحد قیمت برای یک لات به ارز حساب؛ مثال طلا با قرارداد 100 اونس: 2300 2295 100","edit":"هر قانون چک‌لیست را در یک خط بفرست (حداکثر ۱۲ قانون)."}
        await m.reply_text(prompts[a[2:]])
    elif a=="p:check":
        c.user_data["checks"]=[]; await checklist(m,c,p)
    elif a.startswith("p:tick:"):
        i=int(a.split(":")[-1]); checked=c.user_data.setdefault("checks",[])
        if 0<=i<len(p["check"]):
            if i in checked: checked.remove(i)
            else: checked.append(i)
        await checklist(m,c,p)
async def checklist(m,c,p):
    checked=c.user_data.get("checks",[])
    await m.reply_text(f"چک‌لیست: {len(checked)}/{len(p['check'])}",reply_markup=K([[B(("✅ " if i in checked else "⬜ ")+v,callback_data=f"p:tick:{i}")] for i,v in enumerate(p["check"])]+[[B("ثبت معامله",callback_data="new"),B("بازگشت",callback_data="p:menu")]]))
async def message(u,c):
    action=c.user_data.get("pro")
    if not action: return False
    m=u.message; uid=u.effective_user.id; p=settings(uid); aid,a=account(uid)
    try:
        if action=="add":
            name,b=m.text.split("|"); b=float(b)
            if not name.strip() or len(name)>40 or not math.isfinite(b) or b<=0 or len(p["accounts"])>=30: raise ValueError()
            import uuid
            key=uuid.uuid4().hex[:12]; p["accounts"][key]={**a,"name":name.strip(),"balance":b}; p["active"]=key
        elif action=="risk":
            risk,daily,streak,n=map(float,m.text.split())
            if not 0<risk<=100 or not 0<daily<=100 or not 1<=streak<=100 or not 1<=n<=100 or streak%1 or n%1: raise ValueError()
            a.update(risk=risk,daily=daily,streak=int(streak),maxtrades=int(n))
        elif action=="edit":
            lines=[x.strip() for x in m.text.splitlines() if x.strip()]
            if not 1<=len(lines)<=12 or any(len(x)>70 for x in lines): raise ValueError()
            p["check"]=lines; c.user_data.pop("checks",None)
        elif action=="calc":
            entry,sl,value=map(float,m.text.split()); b=metrics(uid,c.user_data.get("mode","real"))[2]
            if not all(math.isfinite(x) and x>0 for x in (entry,sl,value,b)) or entry==sl: raise ValueError()
            risk=b*a["risk"]/100; lots=risk/(abs(entry-sl)*value)
            await m.reply_text(f"ریسک پولی: {risk:.2f}\nحجم خام: {lots:.4f} لات\nطبق حداقل حجم و گام لات بروکر رو به پایین گرد کن.",reply_markup=menu()); c.user_data.pop("pro",None); return True
        save(uid,p); c.user_data.pop("pro",None); await m.reply_text("ذخیره شد.",reply_markup=menu())
    except (ValueError,TypeError,AttributeError): await m.reply_text("ورودی نامعتبر. دوباره تلاش کن یا /cancel.")
    return True
