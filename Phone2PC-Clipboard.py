# -*- coding: utf-8 -*-
"""
Phone → PC Clipboard (Full)
功能：
- 手机端网页：发送文本→电脑剪贴板；查看最近10条；点击“复制”=复制到手机并同步到电脑
- 电脑 GUI（仅一个窗口，无控制台）：单击历史即复制；复制 URL 按钮；“手机扫码”弹出二维码；清空/刷新
- 持久化：history.json 保存最近10条
- 图标：支持 v.ico（窗口与任务栏）；PyInstaller 打包兼容
依赖：
  pip install flask pyperclip qrcode[pil] pillow
打包（仅 GUI 且带图标）见文末
"""
import os, sys, json, threading, socket, time, logging
from collections import deque
from typing import List, Dict

# ---------- 控制台：默认隐藏，仅 Windows 有效；调试时用 --console 保留 ----------
HIDE_CONSOLE = "--console" not in sys.argv
if os.name == "nt" and HIDE_CONSOLE:
    try:
        import ctypes
        ctypes.windll.kernel32.FreeConsole()
    except Exception:
        pass

# ---------- 日志 ----------
LOG_FILE = "app.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8")] + ([] if HIDE_CONSOLE else [logging.StreamHandler(sys.stdout)])
)
log = logging.getLogger("phone2pc")

# ---------- 依赖 ----------
from flask import Flask, request, jsonify, render_template_string
import pyperclip
import qrcode
from PIL import Image, ImageTk

# Tk 可选
HAS_TK = True
try:
    import tkinter as tk
    from tkinter import ttk, messagebox
    from tkinter import font as tkfont
except Exception:
    HAS_TK = False
    log.warning("Tkinter 不可用，GUI 将禁用。")

# ---------- 常量 ----------
MAX_HISTORY = 10
PORT = 5000
HISTORY_FILE = "history.json"

# ---------- 工具 ----------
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
            log.warning("读取历史失败：%s", e)
    return deque(maxlen=MAX_HISTORY)

def save_history(hist: deque):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(list(hist), f, ensure_ascii=False, indent=2)
    except Exception as e:
        log.warning("写入历史失败：%s", e)

history_lock = threading.Lock()
history = load_history()

def add_history_item(text: str):
    with history_lock:
        history.appendleft({"text": text, "ts": int(time.time())})
        save_history(history)

def get_history_list() -> List[Dict]:
    with history_lock:
        return list(history)

def resource_path(rel: str) -> str:
    """兼容 PyInstaller 打包路径"""
    if hasattr(sys, "_MEIPASS"):
        return os.path.join(sys._MEIPASS, rel)
    return os.path.abspath(rel)

# ---------- Flask（手机网页） ----------
HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>手机 → 电脑剪贴板</title>
<style>
body{font-family:system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial;max-width:820px;margin:0 auto;padding:24px;line-height:1.5}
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
<p class="muted">把文字发到同一 Wi-Fi 的电脑；点历史中的“复制”会先复制到手机剪贴板，并同步到电脑剪贴板。</p>

<div class="card">
  <form action="/send" method="POST">
    <label for="text">要发送的文本 / Text</label>
    <textarea id="text" name="text" placeholder="在这里粘贴或输入文本…"></textarea>
    <div class="row">
      <button class="primary" type="submit">发送并复制到电脑</button>
      <button type="button" onclick="document.getElementById('text').value=''">清空</button>
      <button type="button" onclick="copyUrl()">复制登录地址</button>
    </div>
  </form>
  {% if msg %}<div class="msg">{{ msg }}</div>{% endif %}
  {% if last %}<div class="preview">{{ last }}</div>{% endif %}
</div>

<div class="history">
  <h3>🕘 最近 10 条（点击复制并发送到电脑）</h3>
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
    ta.select(); try{ document.execCommand('copy'); } catch(_){} document.body.removeChild(ta);
  }
}
async function copyAndSend(t){
  await copyText(t);
  try{
    await fetch("/api/send",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:t})});
    alert("已复制到手机，并同步到电脑剪贴板");
  }catch(e){ alert("已复制到手机，但发送到电脑失败"); }
}
function copyUrl(){
  const url = "http://{{ host_ip }}:{{ port }}";
  copyAndSend(url);
}
</script>

<p class="muted">提示：手机与电脑需在同一 Wi-Fi；电脑需保持该窗口/服务运行。访问地址：<b>http://{{ host_ip }}:{{ port }}</b></p>
</body>
</html>
"""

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
    return render_template_string(HTML, host_ip=get_lan_ip(), port=PORT, items=get_history_list(), msg="✅ 已复制到电脑剪贴板", last=text)

@flask_app.route("/api/send", methods=["POST"])
def api_send():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"ok": False, "msg": "No text received"}), 400
    pyperclip.copy(text)
    add_history_item(text)
    return jsonify({"ok": True, "msg": "Copied"})

@flask_app.route("/api/history", methods=["GET"])
def api_history():
    return jsonify({"ok": True, "items": get_history_list()})

def run_flask():
    import logging as _lw
    _lw.getLogger("werkzeug").setLevel(_lw.WARNING)
    log.info("Flask @ 0.0.0.0:%s", PORT)
    flask_app.run(host="0.0.0.0", port=PORT, debug=False, use_reloader=False)

# ---------- GUI ----------
def make_qr_image(data: str, box_size: int = 10, border: int = 2) -> Image.Image:
    qr = qrcode.QRCode(
        version=None, error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size, border=border
    )
    qr.add_data(data); qr.make(fit=True)
    return qr.make_image(fill_color="black", back_color="white").convert("RGBA")

def run_gui():
    if not HAS_TK:
        return
    try:
        # 让任务栏使用本程序图标而不是 python 图标
        if os.name == "nt":
            import ctypes
            try:
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("phone2pc.clipboard.full")
            except Exception:
                pass

        root = tk.Tk()
        root.title("VRChat 打字助手 · 手机→电脑剪贴板（含历史/扫码）")
        root.geometry("840x660")

        # 字体大小（不改字体族，避免解析错误）
        try:
            default_font = tkfont.nametofont("TkDefaultFont")
            default_font.configure(size=11)
        except Exception:
            pass

        # 窗口图标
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

        # 顶部：URL 按钮 + 手机扫码
        top = ttk.Frame(root); top.pack(fill="x", padx=12, pady=12)
        ttk.Label(top, text="手机访问地址（点击复制 / 或扫码）:").grid(row=0, column=0, sticky="w")
        ttk.Button(top, text=url, command=lambda:(pyperclip.copy(url), status_var.set("已复制 URL 到剪贴板")), style="Big.TButton").grid(row=1, column=0, sticky="w", pady=6)
        def open_qr():
            win = tk.Toplevel(root)
            win.title("手机扫码登录 / Scan with Phone")
            try:
                if os.path.exists(ico_file): win.iconbitmap(ico_file)
            except Exception:
                pass
            cur_url = f"http://{get_lan_ip()}:{PORT}"
            pil = make_qr_image(cur_url, box_size=10, border=2).resize((360,360), Image.NEAREST)
            imgtk = ImageTk.PhotoImage(pil)
            ttk.Label(win, text=cur_url).pack(pady=(10,4))
            lbl = ttk.Label(win, image=imgtk); lbl.image = imgtk; lbl.pack(padx=12, pady=12)
            row = ttk.Frame(win); row.pack(pady=(0,12))
            def refresh_qr():
                nu = f"http://{get_lan_ip()}:{PORT}"
                p = make_qr_image(nu, 10, 2).resize((360,360), Image.NEAREST)
                img2 = ImageTk.PhotoImage(p)
                lbl.configure(image=img2); lbl.image = img2
            def save_qr():
                try:
                    path = os.path.join(os.getcwd(), "phone_url_qr.png")
                    pil.save(path)
                    messagebox.showinfo("已保存", f"二维码已保存到：\n{path}")
                except Exception as e:
                    messagebox.showerror("保存失败", str(e))
            ttk.Button(row, text="刷新二维码", command=refresh_qr).pack(side="left", padx=6)
            ttk.Button(row, text="保存二维码", command=save_qr).pack(side="left", padx=6)
        ttk.Button(top, text="手机扫码", command=open_qr, style="Big.TButton").grid(row=1, column=1, sticky="w", padx=8)

        # 中部：历史列表（单击复制）
        mid = ttk.Frame(root); mid.pack(fill="both", expand=True, padx=12, pady=8)
        ttk.Label(mid, text="最近 10 条（单击条目即复制）:").pack(anchor="w")
        lb = tk.Listbox(mid, activestyle="dotbox", height=14)
        lb.pack(fill="both", expand=True, padx=0, pady=8)
        def refresh_list():
            lb.delete(0, tk.END)
            for it in get_history_list():
                t = (it.get("text") or "").replace("\r"," ").replace("\n"," ")
                if len(t) > 140: t = t[:140] + " …"
                lb.insert(tk.END, t)
            status_var.set("历史记录已刷新")
        def copy_selected(event=None):
            sel = lb.curselection()
            if not sel:
                status_var.set("未选择条目"); return
            idx = sel[0]; items = get_history_list()
            if idx < 0 or idx >= len(items):
                status_var.set("索引无效"); return
            pyperclip.copy(items[idx].get("text") or "")
            status_var.set("已复制所选文本")
        lb.bind("<<ListboxSelect>>", copy_selected)

        # 按钮行
        btn = ttk.Frame(root); btn.pack(fill="x", padx=12, pady=8)
        ttk.Button(btn, text="复制所选", command=copy_selected, style="Big.TButton").pack(side="left")
        ttk.Button(btn, text="刷新", command=refresh_list, style="Big.TButton").pack(side="left", padx=10)
        def clear_hist():
            if messagebox.askyesno("确认", "是否清空历史记录？"):
                with history_lock:
                    history.clear(); save_history(history)
                refresh_list()
        ttk.Button(btn, text="清空历史", command=clear_hist, style="Big.TButton").pack(side="left")

        ttk.Label(root, textvariable=status_var, anchor="w").pack(fill="x", padx=12, pady=8)

        def loop():
            try: refresh_list()
            finally: root.after(3000, loop)
        loop()

        root.mainloop()
    except Exception as e:
        log.exception("GUI crashed")

# ---------- 主程序 ----------
def main():
    threading.Thread(target=run_flask, daemon=True).start()
    if HAS_TK:
        run_gui()
    else:
        # 没有 Tk 时保持后台服务
        while True: time.sleep(1)

if __name__ == "__main__":
    main()
