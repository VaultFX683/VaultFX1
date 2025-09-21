# app.py -- VaultFX Flask site (Telegram polling + push endpoint)
import os, time, json, threading, re
from pathlib import Path
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory
import requests, pytz

TIMEZONE = pytz.timezone("Europe/London")

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "8154310867:AAGlD5SaOGX8IepVpNv8HoxFC5GTggoray0")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "-1002947350301")
API_KEY = os.environ.get("API_KEY", "VAULTFX_SHARED_KEY")

TG_POLL_INTERVAL = 2.0

BASE = Path(__file__).parent
DATA_FILE = BASE / "signals.json"
USERS_FILE = BASE / "users.json"
WEB_ROOT = BASE / "web"

if not DATA_FILE.exists():
    DATA_FILE.write_text("[]", encoding="utf-8")
if not USERS_FILE.exists():
    USERS_FILE.write_text(json.dumps({"1149820": "Gold101@"}, indent=2), encoding="utf-8")

def read_signals():
    try: return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except: return []

def write_signals(signals): DATA_FILE.write_text(json.dumps(signals, indent=2), encoding="utf-8")

def append_signal(sig):
    signals = read_signals()
    new_id = max([s.get("id",0) for s in signals]+[0])+1
    sig["id"] = new_id
    sig.setdefault("timestamp", datetime.now(TIMEZONE).strftime("%Y-%m-%d %H:%M:%S"))
    signals.insert(0,sig)
    signals=signals[:200]
    write_signals(signals)
    return sig

TG_BASE = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}"
last_update_id=None

SIG_REGEX = re.compile(r'\b(BUY|SELL)\b.*?([\d\.,]+).*?SL[:\s]?([\d\.,]+).*?TP1[:\s]?([\d\.,]+)', flags=re.I)

def parse_message_for_signal(txt):
    if not txt: return None
    txt=txt.replace(',','')
    m=SIG_REGEX.search(txt)
    if m:
        d=m.group(1).upper(); entry=float(m.group(2)); sl=float(m.group(3)); tp1=float(m.group(4))
        tp2,tp3=None,None
        t2=re.search(r'TP2[:\s]?([\d\.,]+)',txt,re.I); t3=re.search(r'TP3[:\s]?([\d\.,]+)',txt,re.I)
        if t2: tp2=float(t2.group(1))
        if t3: tp3=float(t3.group(1))
        return {"symbol":"XAUUSD","signal":d,"entry_price":entry,"sl":sl,"tp1":tp1,"tp2":tp2,"tp3":tp3,"status":"watch"}
    m2=re.search(r'\b(BUY|SELL)\b',txt,re.I)
    if m2:
        d=m2.group(1).upper()
        nums=re.findall(r'([\d\.,]{4,})',txt)
        entry=float(nums[0]) if nums else None
        return {"symbol":"XAUUSD","signal":d,"price":entry,"status":"watch"}
    return None

def poll_loop():
    global last_update_id
    while True:
        try:
            params={}
            if last_update_id: params["offset"]=last_update_id+1
            r=requests.get(f"{TG_BASE}/getUpdates",params=params,timeout=10).json()
            if r.get("ok"):
                for upd in r["result"]:
                    last_update_id=upd["update_id"]
                    msg=upd.get("message") or upd.get("channel_post"); 
                    if not msg: continue
                    if str(msg["chat"]["id"])!=str(TELEGRAM_CHAT_ID): continue
                    txt=msg.get("text") or msg.get("caption") or ""
                    parsed=parse_message_for_signal(txt)
                    if parsed: append_signal({**parsed,"source":"telegram"})
            time.sleep(TG_POLL_INTERVAL)
        except: time.sleep(2)

app=Flask(__name__, static_folder=str(WEB_ROOT), static_url_path="")

@app.route("/api/signals")
def api_signals(): return jsonify({"ok":True,"signals":read_signals()})

@app.route("/api/push",methods=["POST"])
def api_push():
    if request.headers.get("X-VaultFX-Key")!=API_KEY:
        return jsonify({"ok":False,"error":"bad key"}),401
    data=request.get_json(force=True)
    sig={"symbol":data.get("symbol","XAUUSD"),"signal":data.get("signal"),
         "entry_price":data.get("entry_price"),"sl":data.get("sl"),
         "tp1":data.get("tp1"),"tp2":data.get("tp2"),"status":data.get("status","watch"),"source":"push"}
    res=append_signal(sig)
    return jsonify({"ok":True,"signal_id":res["id"]})

@app.route("/",defaults={"path":""})
@app.route("/<path:path>")
def web(path):
    if path=="" or not (WEB_ROOT/path).exists(): return send_from_directory(str(WEB_ROOT),"index.html")
    return send_from_directory(str(WEB_ROOT),path)

if __name__=="__main__":
    threading.Thread(target=poll_loop,daemon=True).start()
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)))
