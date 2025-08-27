# -*- coding: utf-8 -*-
"""
GUI-only: Phone → PC clipboard (last 10)
- Only one GUI window (no console by default; add --console to keep console)
- EXE icon + window icon (v.ico) work in both dev and PyInstaller bundle
- Phone history "复制" also sends to PC clipboard
Run:
  python phone2pc_gui_only.py           # hides console by default (Windows)
  python phone2pc_gui_only.py --console # show console for debug
Build EXE: run build_gui_only.bat
"""
import os, sys, json, threading, socket, time, logging
from collections import deque
from typing import List, Dict

# ---------- Console control (Windows) ----------
HIDE_CONSOLE = "--console" not in sys.argv
if os.name == "nt" and HIDE_CONSOLE:
    try:
        import ctypes
        ctypes.windll.kernel32.FreeConsole()
    except Exception:
        pass

# ---------- Logging ----------
LOG_FILE = "app.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")] + ([] if HIDE_CONSOLE else [logging.StreamHandler(sys.stdout)])
)
log = logging.getLogger("phone2pc")

# ---------- Third-party ----------
try:
    from flask import Flask, request, jsonify, render_template_string
except Exception as e:
    log.exception("Flask import failed. Install with: pip install flask"); raise

try:
    import pyperclip
except Exception as e:
    log.exception("pyperclip import failed. Install with: pip install pyperclip"); raise

# Tkinter optional; headless fallback
HAS_TK = True
try:
    import tkinter as tk
    from tkinter import ttk, messagebox
    from tkinter import font as tkfont
except Exception:
    HAS_TK = False
    log.warning("Tkinter is not available. GUI will be disabled.")

MAX_HISTORY = 10
PORT = 5000
HISTORY_FILE = "history.json"

def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"

def load_history() -> deque:
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return deque(data[-MAX_HISTORY:], maxlen=MAX_HISTORY)
        except Exception as e:
            log.warning("Failed to read history.json: %s", e)
    return deque(maxlen=MAX_HISTORY)

def save_history(hist: deque):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(list(hist), f, ensure_ascii=False, indent=2)
    except Exception as e:
        log.warning("Failed to write history.json: %s", e)

history_lock = threading.Lock()
history = load_history()

def add_history_item(text: str):
    with history_lock:
        history.appendleft({"text": text, "ts": int(time.time())})
        save_history(history)

def get_history_list() -> List[Dict]:
    with history_lock:
        return list(history)

HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>手机 → 电脑剪贴板</title>
  <style>
    body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial;
         max-width:820px;margin:0 auto;padding:24px;line-height:1.5}
    .card{border:1px solid #ddd;border-radius:14px;padding:16px;box-shadow:0 4px 16px rgba(0,0,0,.05)}
    textarea{width:100%;min-height:140px;font-size:18px;padding:12px;border-radius:12px;border:1px solid #ccc;box-sizing:border-box}
    button{padding:14px 20px;border-radius:12px;border:0;cursor:pointer;font-size:18px}
    .primary{background:#2b6cb0;color:#fff}
    .muted{color:#666;font-size:15px}
    .msg{margin:12px 0 0 0;font-weight:600}
    .preview{white-space:pre-wrap;background:#fafafa;border:1px dashed #ddd;padding:12px;border-radius:12px;margin-top:8px;font-size:16px}
    .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px}
    .history{margin-top:16px}
    .item{display:flex;align-items:center;gap:10px;margin:8px 0;padding:10px;border:1px dashed #ddd;border-radius:12px}
    .txt{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:16px}
  </style>
</head>
<body>
  <h2>📲 手机 → 💻 电脑剪贴板</h2>
  <p class="muted">把文字发到同一 Wi‑Fi 的电脑；手机“复制”同时会发送并复制到电脑剪贴板。</p>

  <div class="card">
    <form action="/send" method="POST">
      <label for="text">要发送的文本 / Text</label>
      <textarea id="text" name="text" placeholder="在这里粘贴或输入文本…"></textarea>
      <div class="row">
        <button class="primary" type="submit">发送并复制到电脑</button>
        <button type="button" onclick="document.getElementById('text').value='';">清空</button>
        <button type="button" onclick="copyUrl()">复制登录地址</button>
      </div>
    </form>
    {% if msg %}<div class="msg">{{ msg }}</div>{% endif %}
    {% if last %}<div class="preview">{{ last }}</div>{% endif %}
  </div>

  <div class="history">
    <h3>🕘 最近 10 条（点击复制并发送到电脑） / Recent 10 (tap to copy & send to PC)</h3>
    <div id="hist">
      {% for it in items %}
      <div class="item">
        <div class="txt" title="{{ it.text }}">{{ it.text }}</div>
        <button onclick='copyAndSend({{ it.text|tojson }})'>复制</button>
      </div>
      {% endfor %}
    </div>
  </div>

  <script>
    async function copyText(t){
      try{ await navigator.clipboard.writeText(t); }
      catch(e){
        const ta=document.createElement('textarea'); ta.value=t; document.body.appendChild(ta);
        ta.select(); try{ document.execCommand('copy'); } catch(e2){} document.body.removeChild(ta);
      }
    }
    async function copyAndSend(t){
      await copyText(t);
      try{
        await fetch("/api/send", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({text: t}) });
        alert("已复制到手机，并同步到电脑剪贴板 / Copied & sent to PC");
      }catch(e){ alert("已复制到手机，但发送到电脑失败 / Copied, but send failed"); }
    }
    function copyUrl(){
      const url = "http://{{ host_ip }}:{{ port }}";
      copyAndSend(url);
    }
  </script>

  <p class="muted">提示：手机与电脑需在同一 Wi‑Fi；电脑需保持该窗口/服务运行。访问地址：<b>http://{{ host_ip }}:{{ port }}</b></p>
</body>
</html>"""

from flask import Flask, request, jsonify, render_template_string
flask_app = Flask(__name__)

@flask_app.route("/", methods=["GET"])
def index():
    return render_template_string(HTML, host_ip=get_lan_ip(), port=PORT, items=get_history_list())

@flask_app.route("/send", methods=["POST"])
def send():
    text = (request.form.get("text") or "").strip()
    if not text:
        return render_template_string(HTML, host_ip=get_lan_ip(), port=PORT, items=get_history_list(), msg="❗未收到文本 / No text received")
    pyperclip.copy(text)
    add_history_item(text)
    return render_template_string(HTML, host_ip=get_lan_ip(), port=PORT, items=get_history_list(), msg="✅ 已复制到电脑剪贴板 / Copied to PC clipboard", last=text)

@flask_app.route("/api/send", methods=["POST"])
def api_send():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False, "msg": "No text received"}), 400
    pyperclip.copy(text)
    add_history_item(text)
    return jsonify({"ok": True, "msg": "Copied", "len": len(text)})

@flask_app.route("/api/history", methods=["GET"])
def api_history():
    return jsonify({"ok": True, "items": get_history_list()})

def run_flask():
    try:
        import logging as _lw
        _lw.getLogger("werkzeug").setLevel(_lw.WARNING)
        log.info("Starting Flask server on 0.0.0.0:%s ...", PORT)
        flask_app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)
    except Exception as e:
        log.exception("Flask server crashed")

# ---------- GUI ----------
def resource_path(rel: str) -> str:
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, rel)
    return os.path.abspath(rel)

def run_gui():
    if not HAS_TK:
        return
    try:
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("phone2pc.clipboard.gui_only")
        except Exception:
            pass

        root = tk.Tk()
        root.title("手机→电脑剪贴板（含历史） Phone→PC Clipboard")
        root.geometry("780x600")

        # font size
        try:
            default_font = tkfont.nametofont("TkDefaultFont"); default_font.configure(size=11)
        except Exception:
            pass

        # icon
        try:
            ico_file = resource_path("v.ico")
            if os.path.exists(ico_file):
                root.iconbitmap(ico_file)
        except Exception:
            pass

        style = ttk.Style()
        try:
            style.configure("Big.TButton", padding=(14, 10))
        except Exception:
            pass

        url = f"http://{get_lan_ip()}:{PORT}"
        status_var = tk.StringVar(value="Ready.")

        def copy_url():
            pyperclip.copy(url)
            status_var.set("已复制 URL 到剪贴板 / URL copied")

        def refresh(lb):
            lb.delete(0, tk.END)
            for it in get_history_list():
                t = (it.get("text") or "").replace("\r"," ").replace("\n"," ")
                if len(t) > 140: t = t[:140] + " …"
                lb.insert(tk.END, t)
            status_var.set("历史记录已刷新 / History refreshed")

        def clear_hist(lb):
            if messagebox.askyesno("确认", "是否清空历史记录？\nAre you sure to clear history?"):
                with history_lock:
                    history.clear()
                    save_history(history)
                refresh(lb)

        def on_select_copy(event, lb):
            sel = lb.curselection()
            if not sel:
                status_var.set("未选择条目 / No item selected"); return
            idx = sel[0]
            items = get_history_list()
            if idx < 0 or idx >= len(items):
                status_var.set("索引无效 / Invalid index"); return
            pyperclip.copy(items[idx].get("text") or "")
            status_var.set("已复制所选文本 / Selected text copied")

        top = ttk.Frame(root); top.pack(fill="x", padx=12, pady=12)
        ttk.Label(top, text="手机访问地址（点击复制） / Phone URL (click to copy):").pack(anchor="w")
        ttk.Button(top, text=url, command=copy_url, style="Big.TButton").pack(anchor="w", pady=6)

        mid = ttk.Frame(root); mid.pack(fill="both", expand=True, padx=12, pady=8)
        ttk.Label(mid, text="最近 10 条（单击条目即复制 / Single-click to copy）:").pack(anchor="w")
        lb = tk.Listbox(mid, activestyle="dotbox", height=12)
        lb.pack(fill="both", expand=True, padx=0, pady=8)
        lb.bind("<<ListboxSelect>>", lambda e: on_select_copy(e, lb))

        btn = ttk.Frame(root); btn.pack(fill="x", padx=12, pady=8)
        ttk.Button(btn, text="复制所选 / Copy Selected", command=lambda: on_select_copy(None, lb), style="Big.TButton").pack(side="left")
        ttk.Button(btn, text="刷新 / Refresh", command=lambda: refresh(lb), style="Big.TButton").pack(side="left", padx=10)
        ttk.Button(btn, text="清空历史 / Clear History", command=lambda: clear_hist(lb), style="Big.TButton").pack(side="left")

        ttk.Label(root, textvariable=status_var, anchor="w").pack(fill="x", padx=12, pady=8)

        def refresh_loop():
            try: refresh(lb)
            finally: root.after(3000, refresh_loop)
        refresh_loop()
        root.mainloop()
    except Exception as e:
        log.exception("GUI crashed")

if __name__ == "__main__":
    try:
        t = threading.Thread(target=run_flask, daemon=True); t.start()
        url = f"http://{get_lan_ip()}:{PORT}"
        log.info("Phone URL: %s", url)
        if HAS_TK:
            run_gui()
        else:
            while True: time.sleep(1)
    except Exception as e:
        log.exception("Fatal error in main"); raise
