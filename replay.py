import asyncio, io, json, gzip, math, lzma, struct, urllib.request, urllib.error, sqlite3, random
from datetime import datetime, timedelta, timezone
from telegram import InlineKeyboardButton as B, InlineKeyboardMarkup as K
SYMBOLS={"XAUUSD":1000,"EURUSD":100000,"GBPUSD":100000,"USDJPY":1000}
def core():
    import bot
    return bot
def conn():
    c=core().db()
    c.execute("CREATE TABLE IF NOT EXISTS candles(symbol TEXT,t INTEGER,o REAL,h REAL,l REAL,c REAL,PRIMARY KEY(symbol,t))")
    c.execute("CREATE TABLE IF NOT EXISTS replay(uid INTEGER PRIMARY KEY,data TEXT)")
    return c
def parse_date(value):
    value=value.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789")).replace("/","-")
    for fmt in ("%Y-%m-%d","%d-%m-%Y"):
        try: return datetime.strptime(value,fmt).replace(tzinfo=timezone.utc)
        except ValueError: pass
    raise ValueError("Invalid date")
def download(symbol,start,end):
    day=start; count=0
    while day<=end:
        url=f"https://datafeed.dukascopy.com/datafeed/{symbol}/{day.year}/{day.month-1:02}/{day.day:02}/BID_candles_min_1.bi5"
        try:
            with urllib.request.urlopen(url,timeout=25) as f: raw=f.read(2000000)
        except urllib.error.HTTPError as e:
            if e.code==404 and day.weekday()>=5: day+=timedelta(days=1); continue
            raise
        if raw:
            data=lzma.decompress(raw); scale=SYMBOLS[symbol]; base=int(day.timestamp())
            records=[]
            for sec,o,cl,lo,hi,vol in struct.iter_unpack(">5If",data):
                if sec>=86400 or not lo<=min(o,cl)<=max(o,cl)<=hi: raise ValueError("Invalid feed")
                records.append((symbol,base+sec,o/scale,hi/scale,lo/scale,cl/scale))
            with conn() as c: c.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?)",records)
            count+=len(records)
        day+=timedelta(days=1)
    return count
def load(uid):
    with conn() as c: r=c.execute("SELECT data FROM replay WHERE uid=?",(uid,)).fetchone()
    return json.loads(r[0]) if r else None
def save(uid,s):
    with conn() as c: c.execute("INSERT OR REPLACE INTO replay VALUES(?,?)",(uid,json.dumps(s)))
def keyboard():
    return K([[B("1H",callback_data="x:tf:60"),B("15M",callback_data="x:tf:15"),B("3M",callback_data="x:tf:3")],[B("▶️ کندل بعدی",callback_data="x:next:1"),B("⏩ پنج کندل",callback_data="x:next:5")],[B("BUY",callback_data="x:buy"),B("SELL",callback_data="x:sell"),B("بستن",callback_data="x:close")],[B("خانه",callback_data="home")]])
def chart(s):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    tf=s["tf"]*60; end=s["t"]//tf*tf
    with conn() as c: rows=c.execute("SELECT t,o,h,l,c FROM candles WHERE symbol=? AND t>=? AND t<? ORDER BY t",(s["symbol"],end-100*tf,end)).fetchall()
    bars={}
    for t,o,h,l,cl in rows:
        k=t//tf*tf
        if k not in bars: bars[k]=[o,h,l,cl]
        else:
            b=bars[k]; b[1]=max(b[1],h); b[2]=min(b[2],l); b[3]=cl
    fig,ax=plt.subplots(figsize=(10,5)); fig.patch.set_facecolor("#131722"); ax.set_facecolor("#131722")
    for i,(o,h,l,cl) in enumerate(bars.values()):
        color="#26a69a" if cl>=o else "#ef5350"
        ax.vlines(i,l,h,color=color); ax.add_patch(Rectangle((i-.32,min(o,cl)),.64,max(abs(cl-o),1e-8),color=color))
    if s.get("position"):
        for key,color in [("entry","white"),("sl","red"),("tp","green")]: ax.axhline(s["position"][key],color=color,linestyle="--")
    ax.autoscale_view(); ax.tick_params(colors="white"); ax.set_title(s["symbol"]+" | "+str(s["tf"])+"m | "+datetime.fromtimestamp(end,timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),color="white")
    buf=io.BytesIO(); fig.savefig(buf,format="png",bbox_inches="tight"); plt.close(fig); buf.seek(0); return buf
def finish(uid,s,price,reason):
    p=s["position"]; r=(price-p["entry"])*(1 if p["side"]=="Buy" else -1)/abs(p["entry"]-p["sl"])
    v={k:"ثبت نشده" for k,_,_ in core().FIELDS}
    v.update(p,symbol=s["symbol"],exit=price,r=r,session="Unknown",discipline="ثبت نشده",before="رد",after="رد",mistake=reason,setup="Replay")
    with conn() as c:
        c.execute("INSERT INTO trades(uid,created,mode,data,r) VALUES(?,?,?,?,?)",(uid,datetime.fromtimestamp(s["t"],timezone.utc).astimezone(core().TZ).isoformat(),"backtest",json.dumps(v,ensure_ascii=False),r))
        s["position"]=None
        c.execute("INSERT OR REPLACE INTO replay VALUES(?,?)",(uid,json.dumps(s)))
    return f"{reason}: {r:+.2f}R"
def backup(uid):
    with conn() as c:
        obj={"version":1,"trades":c.execute("SELECT created,mode,data,r FROM trades WHERE uid=?",(uid,)).fetchall(),"candles":c.execute("SELECT * FROM candles").fetchall(),"replay":load(uid)}
    return gzip.compress(json.dumps(obj,ensure_ascii=False,allow_nan=False).encode())
def restore(uid,raw):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f: data=f.read(150_000_001)
    if len(data)>150_000_000: raise ValueError("large")
    obj=json.loads(data)
    if obj["version"]!=1: raise ValueError("version")
    trades=[]
    for t,mode,d,r in obj["trades"]:
        datetime.fromisoformat(t); v=json.loads(d)
        if mode not in ("real","backtest") or not math.isfinite(r) or not all(k in v for k,_,_ in core().FIELDS): raise ValueError("trade")
        if not all(math.isfinite(float(v[k])) for k in ("entry","sl","tp","exit","r")) or v["entry"]==v["sl"]: raise ValueError("prices")
        trades.append((uid,t,mode,d,r))
    candles=[]
    for symbol,t,o,h,l,cl in obj["candles"]:
        if symbol not in SYMBOLS or not isinstance(t,int) or not all(math.isfinite(x) for x in (o,h,l,cl)) or not 0<l<=min(o,cl)<=max(o,cl)<=h: raise ValueError("candle")
        candles.append((symbol,t,o,h,l,cl))
    s=obj.get("replay")
    if s is not None and (s["symbol"] not in SYMBOLS or s["tf"] not in (3,15,60) or not isinstance(s["t"],int)): raise ValueError("replay")
    with conn() as c:
        c.execute("DELETE FROM trades WHERE uid=?",(uid,))
        c.executemany("INSERT INTO trades(uid,created,mode,data,r) VALUES(?,?,?,?,?)",trades)
        c.execute("DELETE FROM candles"); c.executemany("INSERT INTO candles VALUES(?,?,?,?,?,?)",candles)
        c.execute("DELETE FROM replay WHERE uid=?",(uid,))
        if s: c.execute("INSERT INTO replay VALUES(?,?)",(uid,json.dumps(s)))
async def show(m,s):
    await m.reply_photo(await asyncio.to_thread(chart,s),caption="Replay | "+s["symbol"],reply_markup=keyboard())
async def callback(u,c,a):
    m=u.callback_query.message; uid=u.effective_user.id
    if a=="x:data":
        await m.reply_text("مدیریت داده‌ها",reply_markup=K([[B("📥 دانلود بکاپ",callback_data="x:backup"),B("📤 آپلود بکاپ",callback_data="x:restore")],[B("خانه",callback_data="home")]])); return
    if a=="x:backup":
        raw=await asyncio.to_thread(backup,uid)
        if len(raw)>19_000_000: await m.reply_text("بکاپ بزرگ‌تر از حد بازیابی تلگرام است؛ فایل دیتابیس را از SSH منتقل کنید."); return
        await m.reply_document(io.BytesIO(raw),filename="journal-backup.json.gz"); return
    if a=="x:restore":
        c.user_data["extra"]="restore"; await m.reply_text("⚠️ بازیابی تمام داده‌های فعلی را جایگزین می‌کند. ابتدا بکاپ بگیرید. برای تأیید فایل journal-backup.json.gz را ارسال کنید یا /cancel بزنید."); return
    if a=="x:menu":
        await m.reply_text("بک‌تست بازار",reply_markup=K([[B("دانلود داده بازار",callback_data="x:download"),B("شروع تاریخ دلخواه",callback_data="x:start")],[B("ادامه",callback_data="x:resume"),B("تاریخ تصادفی",callback_data="x:random")],[B("خانه",callback_data="home")]])); return
    if a=="x:download":
        await m.reply_text("نماد معاملاتی را انتخاب کن:",reply_markup=K([[B(symbol,callback_data="x:dl:"+symbol)] for symbol in SYMBOLS]+[[B("بازگشت",callback_data="x:menu")]])); return
    if a.startswith("x:dl:"):
        symbol=a.split(":")[-1]
        if symbol not in SYMBOLS: return
        c.user_data["extra"]="download20"
        c.user_data["download_symbol"]=symbol
        await m.reply_text("تاریخ شروع "+symbol+" را وارد کن (مثال: \u200e2025-11-01\u200e یا \u200e01-11-2025\u200e). تاریخ پایان خودکار تعیین می‌شود: ۲۰ روز تقویمی شامل روز شروع."); return
    if a in ("x:start",):
        c.user_data["extra"]=a[2:]; await m.reply_text("نماد و تاریخ UTC را وارد کن: "+("XAUUSD 2025-11-01 2025-11-07 (حداکثر ۳۱ روز در هر درخواست)" if a.endswith("download") else "XAUUSD 2025-11-05")); return
    s=load(uid)
    if a=="x:random":
        if s and s.get("position"): await m.reply_text("ابتدا معامله باز را ببند."); return
        with conn() as db: choices=db.execute("SELECT symbol,t FROM candles WHERE t%3600=0 ORDER BY RANDOM() LIMIT 1").fetchone()
        if not choices: await m.reply_text("ابتدا داده دانلود کن."); return
        s={"symbol":choices[0],"t":choices[1],"tf":3,"position":None}; save(uid,s)
    if not s: await m.reply_text("ابتدا بک‌تست را شروع کن."); return
    if a.startswith("x:tf:"): s["tf"]=int(a.split(":")[-1])
    elif a in ("x:buy","x:sell"):
        if s.get("position"): await m.reply_text("معامله باز داری."); return
        c.user_data["extra"]=a[2:]; await m.reply_text("SL TP risk% را با فاصله وارد کن؛ ورود در قیمت آخرین دقیقه مشاهده‌شده."); return
    elif a=="x:close":
        if s.get("position"):
            with conn() as db: row=db.execute("SELECT c FROM candles WHERE symbol=? AND t<? ORDER BY t DESC LIMIT 1",(s["symbol"],s["t"])).fetchone()
            if row: await m.reply_text(finish(uid,s,row[0],"Manual close"))
    elif a.startswith("x:next:"):
        tf=s["tf"]*60; steps=int(a.split(":")[-1])
        with conn() as db: future=db.execute("SELECT t,o,h,l,c FROM candles WHERE symbol=? AND t>=? ORDER BY t LIMIT ?",(s["symbol"],s["t"],tf//60*steps+tf//60)).fetchall()
        if not future: await m.reply_text("داده بعدی موجود نیست."); return
        buckets=list(dict.fromkeys(row[0]//tf for row in future))[:steps]
        for t,o,h,l,cl in future:
            if t//tf not in buckets: break
            s["t"]=t+60; p=s.get("position")
            if p:
                buy=p["side"]=="Buy"; sl=l<=p["sl"] if buy else h>=p["sl"]; tp=h>=p["tp"] if buy else l<=p["tp"]
                if sl or tp:
                    price=(min(o,p["sl"]) if buy else max(o,p["sl"])) if sl else p["tp"]
                    await m.reply_text(finish(uid,s,price,"SL" if sl else "TP"))
        s["t"]=(buckets[-1]+1)*tf
    save(uid,s); await show(m,s)
async def message(u,c):
    action=c.user_data.get("extra")
    if not action: return False
    m=u.message; uid=u.effective_user.id
    try:
        if action=="restore":
            if not m.document or m.document.file_size>19_000_000: raise ValueError("file")
            raw=await (await m.document.get_file()).download_as_bytearray()
            await asyncio.to_thread(restore,uid,bytes(raw)); await m.reply_text("✅ بازیابی انجام شد.",reply_markup=core().menu())
        elif action=="download20":
            symbol=c.user_data["download_symbol"]
            start=parse_date(m.text)
            end=start+timedelta(days=19)
            if end.date()>=datetime.now(timezone.utc).date():
                await m.reply_text("بازه ۲۰ روزه باید کاملاً در گذشته باشد؛ تاریخ شروع قدیمی‌تری وارد کن."); return True
            await m.reply_text(f"در حال دانلود {symbol} از {start.date()} تا {end.date()} (۲۰ روز تقویمی)...")
            n=await asyncio.to_thread(download,symbol,start,end)
            await m.reply_text(f"✅ {n} کندل ذخیره شد.",reply_markup=core().menu())
        elif action in ("download","start"):
            parts=m.text.split(); symbol=parts[0].upper()
            if symbol not in SYMBOLS: raise ValueError("symbol")
            start=parse_date(parts[1])
            if action=="download":
                end=parse_date(parts[2])
                if not 0<=(end-start).days<=30 or end.date()>=datetime.now(timezone.utc).date(): raise ValueError("date")
                await m.reply_text("در حال دانلود؛ ممکن است چند دقیقه طول بکشد.")
                n=await asyncio.to_thread(download,symbol,start,end); await m.reply_text(f"✅ {n} کندل ذخیره شد.",reply_markup=core().menu())
            else:
                old=load(uid)
                if old and old.get("position"): raise ValueError("open position")
                with conn() as db: row=db.execute("SELECT t FROM candles WHERE symbol=? AND t>=? ORDER BY t LIMIT 1",(symbol,int(start.timestamp()))).fetchone()
                if not row: raise ValueError("no data")
                s={"symbol":symbol,"t":row[0],"tf":3,"position":None}; save(uid,s); await show(m,s)
        else:
            sl,tp,risk=map(float,m.text.split()); s=load(uid)
            if not s or s.get("position"): raise ValueError("position")
            with conn() as db: row=db.execute("SELECT c FROM candles WHERE symbol=? AND t<? ORDER BY t DESC LIMIT 1",(s["symbol"],s["t"])).fetchone()
            if not row: raise ValueError("price")
            entry=row[0]; buy=action=="buy"
            if not all(math.isfinite(x) for x in (sl,tp,risk)) or not 0<risk<=100 or not (0<sl<entry<tp if buy else 0<tp<entry<sl): raise ValueError("levels")
            s["position"]={"entry":entry,"sl":sl,"tp":tp,"risk":risk,"side":"Buy" if buy else "Sell"}; save(uid,s); await show(m,s)
        c.user_data.pop("extra",None)
    except Exception as exc:
        import logging
        logging.exception("Replay operation failed")
        await m.reply_text("❌ عملیات ناموفق: "+type(exc).__name__+" | /cancel برای لغو.")
    return True
