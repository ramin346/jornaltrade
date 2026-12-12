import sys, asyncio, subprocess, os, sqlite3, json, math, io, csv, logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from collections import Counter
from dotenv import load_dotenv
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters
import replay
import pro
import strategy
import finance
load_dotenv()
DB = os.getenv("DB_PATH", "journal.db")
TZ = ZoneInfo(os.getenv("TZ", "Asia/Tehran"))
def now(): return datetime.now(TZ)
def db():
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, uid INTEGER, created TEXT, mode TEXT, data TEXT, r REAL)")
    return c
def rows(uid, mode, days=0):
    with db() as c:
        return c.execute("SELECT id,created,data,r FROM trades WHERE uid=? AND mode=? AND created>=? ORDER BY created,id", (uid,mode,(now()-timedelta(days=days)).isoformat() if days else "")).fetchall()
def allowed(u):
    return u.effective_chat.type=="private" and str(u.effective_user.id)==os.getenv("OWNER_ID")
def menu():
    return K([[B("➕ ثبت معامله",callback_data="new"),B("📒 معاملات",callback_data="history:0")],[B("📊 آمار",callback_data="stats"),B("📈 نمودار",callback_data="chart")],[B("🧠 بررسی اشتباهات",callback_data="review"),B("📥 CSV",callback_data="export")],[B("🔄 واقعی / بک‌تست",callback_data="mode"),B("⬆️ آپدیت ربات",callback_data="update")],[B("🎮 بک‌تست بازار",callback_data="x:menu"),B("💾 مدیریت داده‌ها",callback_data="x:data")],[B("🛠 ابزارهای حرفه‌ای",callback_data="p:menu"),B("📚 استراتژی من",callback_data="s:menu")],[B("💰 مدیریت مالی",callback_data="f:menu")]])
FIELDS=[
("symbol","نماد معاملاتی؟",["XAUUSD","EURUSD","GBPUSD","BTCUSD"]),
("session","سشن؟",["Asia","London","New York"]),
("side","جهت معامله؟",["Buy","Sell"]),
("entry","قیمت ورود؟",[]),("sl","حد ضرر اولیه؟",[]),("tp","حد سود اولیه؟",[]),
("risk","ریسک اولیه به درصد؟",[]),
("setup","ستاپ یا دلیل ورود؟",[]),
("trend","ساختار یک ساعته؟",["صعودی","نزولی","رنج"]),
("zone","ناحیه ۱۵ دقیقه؟",["Premium","Discount","سایر"]),
("confirm","تأیید سه دقیقه؟",["CHoCH","BOS","سایر","بدون تأیید"]),
("emotion","احساس قبل از ورود؟",["آرام","عجله","FOMO","ترس","انتقام"]),
("before","عکس قبل معامله را ارسال کن یا رد کن.",["رد"]),
("exit","قیمت خروج؟",[]),
("r","نتیجه خالص بر حسب R (مثلا -1 یا 2.5)؟",[]),
("discipline","به قوانین پایبند بودی؟",["بله","خیر"]),
("mistake","اشتباه یا درس معامله؟",[]),
("after","عکس بعد معامله را ارسال کن یا رد کن.",["رد"])]
async def start(u,c):
    if not allowed(u):
        if u.effective_chat.type=="private": await u.effective_message.reply_text("شناسه شما: "+str(u.effective_user.id))
        return
    c.user_data.pop("draft",None)
    c.user_data.pop("extra",None)
    c.user_data.pop("pro",None)
    c.user_data.pop("finance_action",None)
    c.user_data.pop("finance_pending",None)
    await u.effective_message.reply_text("📓 Trade Journal | "+c.user_data.get("mode","real"),reply_markup=menu())
async def prompt(m,c):
    d=c.user_data["draft"]; i=d["step"]
    if i==len(FIELDS):
        v=d["data"]
        with db() as conn:
            conn.execute("INSERT INTO trades(uid,created,mode,data,r) VALUES(?,?,?,?,?)",(d["uid"],d["created"],d["mode"],json.dumps(v,ensure_ascii=False),v["r"]))
        c.user_data.pop("draft")
        await m.reply_text("✅ معامله ذخیره شد. R = "+str(v["r"]),reply_markup=menu()); return
    key,label,opts=FIELDS[i]
    buttons=[[B(x,callback_data=f"v:{i}:{j}") for j,x in enumerate(opts)]] if opts else []
    buttons.append([B("❌ لغو",callback_data="cancel")])
    await m.reply_text(f"{i+1}/{len(FIELDS)} | {label}",reply_markup=K(buttons))
async def accept(m,c,value,photo=False):
    d=c.user_data.get("draft")
    if not d: return
    key,_,opts=FIELDS[d["step"]]; v=d["data"]
    try:
        if key in ("before","after"):
            if not photo and value!="رد": raise ValueError()
        elif photo: raise ValueError()
        elif key in ("entry","sl","tp","risk","exit","r"):
            value=float(value)
            if not math.isfinite(value) or (key!="r" and value<=0) or (key=="risk" and value>100): raise ValueError()
            if key=="sl" and not (value<v["entry"] if v["side"]=="Buy" else value>v["entry"]): raise ValueError()
            if key=="tp" and not (value>v["entry"] if v["side"]=="Buy" else value<v["entry"]): raise ValueError()
        elif opts and key!="symbol" and value not in opts: raise ValueError()
        elif not value.strip() or len(value)>500: raise ValueError()
    except (ValueError,TypeError):
        await m.reply_text("ورودی نامعتبر است؛ دوباره تلاش کن."); return
    v[key]=value; d["step"]+=1
    await prompt(m,c)
async def message(u,c):
    if not allowed(u): return
    m=u.message
    if await finance.message(u,c): return
    if await pro.message(u,c): return
    if await replay.message(u,c): return
    if m.document: return
    await accept(m,c,m.photo[-1].file_id if m.photo else m.text, bool(m.photo))
def stats(rs):
    if not rs: return "معامله‌ای ثبت نشده."
    rr=[r[3] for r in rs]; vs=[json.loads(r[2]) for r in rs]
    wins=sum(x>0 for x in rr); losses=sum(x<0 for x in rr)
    return f"تعداد: {len(rr)} | برد: {wins} | باخت: {losses} | سربه‌سر: {len(rr)-wins-losses}\nوین‌ریت: {wins/len(rr):.1%}\nخالص: {sum(rr):+.2f}R\nمیانگین: {sum(rr)/len(rr):+.2f}R\nپایبندی: {sum(v['discipline']=='بله' for v in vs)/len(vs):.1%}"
async def callback(u,c):
    q=u.callback_query
    if not allowed(u): await q.answer("دسترسی ندارید"); return
    await q.answer(); m=q.message; a=q.data; uid=u.effective_user.id; mode=c.user_data.get("mode","real")
    c.user_data.pop("pro",None)
    c.user_data.pop("finance_action",None)
    if a!="f:confirm": c.user_data.pop("finance_pending",None)
    if a.startswith("f:"):
        c.user_data.pop("draft",None)
        c.user_data.pop("extra",None)
        await finance.callback(u,c,a); return
    if a.startswith("s:"):
        c.user_data.pop("draft",None)
        c.user_data.pop("extra",None)
        await strategy.callback(u,c,a); return
    if a.startswith("p:"):
        c.user_data.pop("draft",None)
        c.user_data.pop("extra",None)
        await pro.callback(u,c,a); return
    if a.startswith("x:"):
        c.user_data.pop("draft",None)
        c.user_data.pop("extra",None)
        try: await replay.callback(u,c,a)
        except Exception: await m.reply_text("خطا در عملیات بک‌تست یا داده‌ها.")
        return
    c.user_data.pop("extra",None)
    if a.startswith("v:"):
        _,i,j=a.split(":"); d=c.user_data.get("draft")
        if d and d["step"]==int(i): await accept(m,c,FIELDS[int(i)][2][int(j)])
        return
    if a=="cancel": c.user_data.pop("draft",None)
    elif a=="update":
        await m.reply_text("نسخه جدید از GitHub دریافت شود؟",reply_markup=K([[B("تأیید",callback_data="update_yes"),B("لغو",callback_data="home")]])); return
    elif a=="update_yes":
        if c.bot_data.get("updating"): return
        c.bot_data["updating"]=True
        await m.reply_text("در حال بررسی آپدیت...")
        try:
            root=os.path.dirname(os.path.abspath(__file__))
            def run(*args):
                return subprocess.check_output(args,cwd=root,stderr=subprocess.STDOUT,text=True,timeout=180).strip()
            old=await asyncio.to_thread(run,"git","rev-parse","HEAD")
            await asyncio.to_thread(run,"git","pull","--ff-only","origin","main")
            new=await asyncio.to_thread(run,"git","rev-parse","HEAD")
            if old==new:
                await m.reply_text("✅ آخرین نسخه نصب است.",reply_markup=menu()); return
            await asyncio.to_thread(run,sys.executable,"-m","pip","install","-r","requirements.txt")
            await asyncio.to_thread(run,sys.executable,"-m","py_compile","bot.py","replay.py","pro.py","strategy.py","finance.py")
            await m.reply_text("✅ آپدیت نصب شد؛ ربات در حال راه‌اندازی مجدد است.")
            os.chdir(root)
            os.execv(sys.executable,[sys.executable,os.path.join(root,"bot.py")])
        except (subprocess.SubprocessError,OSError):
            await m.reply_text("❌ آپدیت کامل نشد. وضعیت Git و وابستگی‌ها را روی سرور بررسی کنید.",reply_markup=menu())
        finally:
            c.bot_data["updating"]=False
        return
    elif a=="mode":
        c.user_data["mode"]="backtest" if mode=="real" else "real"
        c.user_data.pop("draft",None)
        await m.reply_text("حالت: "+c.user_data["mode"],reply_markup=menu()); return
    elif a=="new":
        warnings=pro.warnings(uid,mode)
        if warnings: await m.reply_text("⚠️ "+ "، ".join(warnings))
        profile=pro.settings(uid)
        checked=c.user_data.pop("checks",[])
        c.user_data["draft"]={"step":0,"data":{"account":profile["active"],"checklist":[{"rule":v,"passed":i in checked} for i,v in enumerate(profile["check"])]},"uid":uid,"mode":mode,"created":now().isoformat()}
        await prompt(m,c); return
    elif a=="stats":
        await m.reply_text("📊 "+mode+"\n\n"+ "\n\n".join(label+"\n"+stats(rows(uid,mode,days)) for label,days in [("۲۴ ساعت",1),("۷ روز",7),("۳۰ روز",30),("کل",0)]),reply_markup=menu()); return
    elif a.startswith("history:"):
        page=max(0,int(a.split(":")[1])); rs=rows(uid,mode)[::-1]; subset=rs[page*10:page*10+10]
        keys=[[B(f"#{i} | {json.loads(v)['symbol']} | {r:+.2f}R",callback_data=f"detail:{i}")] for i,t,v,r in subset]
        nav=[]
        if page: nav.append(B("قبلی",callback_data=f"history:{page-1}"))
        if len(rs)>(page+1)*10: nav.append(B("بعدی",callback_data=f"history:{page+1}"))
        if nav: keys.append(nav)
        keys.append([B("خانه",callback_data="home")])
        await m.reply_text("📒 معاملات "+mode,reply_markup=K(keys)); return
    elif a.startswith("detail:"):
        found=next((x for x in rows(uid,mode) if x[0]==int(a.split(":")[1])),None)
        if found:
            i,t,data,r=found; v=json.loads(data)
            rr=abs(v["tp"]-v["entry"])/abs(v["entry"]-v["sl"])
            await m.reply_text(f"#{i} | {t[:16]}\nRR هدف: {rr:.2f}\n"+"\n".join(f"{label}: {v[key]}" for key,label,_ in FIELDS if key not in ("before","after")),reply_markup=K([[B("حذف معامله",callback_data=f"askdel:{i}")],[B("خانه",callback_data="home")]]))
            for key in ("before","after"):
                if v[key]!="رد": await m.reply_photo(v[key],caption=key)
        return
    elif a.startswith("askdel:"):
        await m.reply_text("حذف قطعی؟",reply_markup=K([[B("بله",callback_data="delete:"+a.split(":")[1]),B("خیر",callback_data="home")]])); return
    elif a.startswith("delete:"):
        with db() as conn: conn.execute("DELETE FROM trades WHERE id=? AND uid=? AND mode=?",(int(a.split(":")[1]),uid,mode))
    elif a=="review":
        rs=rows(uid,mode); vs=[json.loads(x[2]) for x in rs]
        counts=Counter(v["emotion"] for v in vs if v["discipline"]=="خیر")
        sessions={}
        for x,v in zip(rs,vs): sessions.setdefault(v["session"],[]).append(x[3])
        report="🧠 احساسات هنگام نقض قوانین:\n"+("\n".join(f"{k}: {n}" for k,n in counts.most_common()) or "موردی نیست")
        report+="\n\nعملکرد سشن‌ها:\n"+"\n".join(f"{k}: {len(v)} معامله، {sum(v):+.2f}R، برد {sum(x>0 for x in v)/len(v):.0%}" for k,v in sessions.items())
        await m.reply_text(report,reply_markup=menu()); return
    elif a=="chart":
        rs=rows(uid,mode)
        if not rs: await m.reply_text("داده‌ای نیست."); return
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from itertools import accumulate
        fig,ax=plt.subplots(); ax.plot([0]+list(accumulate(x[3] for x in rs)),marker=".")
        ax.axhline(0,color="gray"); ax.set(xlabel="Trade",ylabel="Cumulative R",title=mode); ax.grid(alpha=.3)
        buf=io.BytesIO(); fig.savefig(buf,format="png",bbox_inches="tight"); plt.close(fig); buf.seek(0)
        await m.reply_photo(buf,reply_markup=menu()); return
    elif a=="export":
        s=io.StringIO(); w=csv.writer(s); w.writerow(["id","date","mode"]+[f[0] for f in FIELDS])
        for i,t,data,r in rows(uid,mode):
            v=json.loads(data)
            def safe(x): return "'"+x if isinstance(x,str) and x.startswith(("=","+","-","@","\t","\r")) else x
            w.writerow([i,t,mode]+[safe(v[f[0]]) for f in FIELDS])
        await m.reply_document(io.BytesIO(s.getvalue().encode("utf-8-sig")),filename="journal.csv",reply_markup=menu()); return
    await m.reply_text("📓 Trade Journal",reply_markup=menu())
def main():
    logging.basicConfig(level=logging.WARNING)
    if not os.getenv("BOT_TOKEN"): raise SystemExit("Set BOT_TOKEN in .env")
    app=Application.builder().token(os.environ["BOT_TOKEN"]).build()
    app.add_handler(CommandHandler(["start","cancel"],start))
    app.add_handler(CallbackQueryHandler(callback))
    app.add_handler(MessageHandler((filters.TEXT & ~filters.COMMAND)|filters.PHOTO|filters.Document.ALL,message))
    app.run_polling()
if __name__=="__main__": main()
