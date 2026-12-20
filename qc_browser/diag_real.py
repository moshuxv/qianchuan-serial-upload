# -*- coding: utf-8 -*-
"""决定性实验：chrome.debugger 限速在【唯一调试客户端】场景是否生效

阶段 1（playwright）：清状态 + cfg.speedLimitKBs=100 + 把测试文件写进 IDB 队列 → 完全退出
阶段 2（subprocess）：命令行直接启动 Chromium（扩展 attach 是唯一 CDP client，等价真实环境）
                      → 插件 initResume 自动续传 → 上传
阶段 3（playwright）：读插件持久化日志 qcsu_plog，用 [上传中]→[已点确定] 的时间差判断限速
"""
import os, json, time, base64, subprocess, sys, traceback
from playwright.sync_api import sync_playwright

URL = ("https://qianchuan.jinritemai.com/tools/creative-management/video-library"
       "?aavid=1878397020984457&x_tt_random=1794387224240")
BASE = os.path.dirname(os.path.abspath(__file__))
USER_DATA = os.path.join(BASE, "browser_profile")
EXT = os.path.join(os.path.dirname(BASE), "qianchuan-serial-upload")
F = os.path.join(BASE, "ok_test3.mp4")
CHROME = r"C:\Users\Administrator\AppData\Local\ms-playwright\chromium-1234\chrome-win64\chrome.exe"
WAIT_S = 240

def log(m): print(m, flush=True)

with sync_playwright() as pw:
    # ---------- 阶段 1：预置状态 ----------
    ctx = pw.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.evaluate("""() => {
      localStorage.removeItem('qcsu_uploaded_v6');
      localStorage.removeItem('qcsu_stall_v6');
      localStorage.removeItem('qcsu_cycle_note_v9');
      localStorage.removeItem('qcsu_plog');
      localStorage.setItem('qcsu_cfg_v6', JSON.stringify(
        {enabled: true, retryMax: 2, refreshEvery: 0, heapLimitMB: 0, speedLimitKBs: 100}));
      return new Promise(res => {
        const rq = indexedDB.deleteDatabase('qcsu');
        rq.onsuccess = rq.onerror = rq.onblocked = () => res(1);
      });
    }""")
    b64 = base64.b64encode(open(F, "rb").read()).decode()
    size = page.evaluate("""async (b64) => {
      const bin = atob(b64);
      const arr = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
      const f = new File([arr], 'lim_test.mp4', { type: 'video/mp4', lastModified: Date.now() });
      const rq = indexedDB.open('qcsu', 1);
      rq.onupgradeneeded = () => { if (!rq.result.objectStoreNames.contains('queue')) rq.result.createObjectStore('queue'); };
      await new Promise((res, rej) => { rq.onsuccess = res; rq.onerror = () => rej(rq.error); });
      const db = rq.result;
      await new Promise((res, rej) => {
        const tx = db.transaction('queue', 'readwrite');
        tx.objectStore('queue').clear();
        tx.objectStore('queue').put(f, 0);
        tx.oncomplete = res; tx.onerror = () => rej(tx.error);
      });
      db.close();
      return f.size;
    }""", b64)
    log(f"PHASE1 queue_seeded size={size} cfg=100KB/s")
    ctx.close()
    time.sleep(3)

    # ---------- 阶段 2：独立启动 Chromium（无 playwright 驱动） ----------
    args = [CHROME,
            f"--user-data-dir={USER_DATA}",
            f"--load-extension={EXT}",
            "--disable-features=DisableLoadExtensionCommandLineSwitch",
            "--disable-background-timer-throttling",
            "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding",
            "--start-maximized",
            "--no-first-run", "--no-default-browser-check",
            URL]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log(f"PHASE2 chrome started pid={proc.pid}, waiting {WAIT_S}s for auto-resume upload...")
    t0 = time.time()
    while time.time() - t0 < WAIT_S:
        time.sleep(5)
        poll = subprocess.run(
            ["tasklist", "/FI", f"PID eq {proc.pid}"],
            capture_output=True, text=True, encoding="gbk", errors="replace")
        if proc.poll() is not None or str(proc.pid) not in (poll.stdout or ""):
            log("PHASE2 chrome exited early")
            break
    subprocess.run(["taskkill", "/PID", str(proc.pid)],
                   capture_output=True, encoding="gbk", errors="replace")  # 优雅关闭，让 localStorage 落盘
    time.sleep(6)
    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                   capture_output=True, encoding="gbk", errors="replace")
    time.sleep(3)

    # ---------- 阶段 3：读持久化日志 ----------
    ctx2 = pw.chromium.launch_persistent_context(
        USER_DATA, headless=False, viewport={"width": 1500, "height": 950},
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
              "--disable-features=DisableLoadExtensionCommandLineSwitch"])
    p2 = ctx2.pages[0] if ctx2.pages else ctx2.new_page()
    p2.goto(URL, wait_until="domcontentloaded", timeout=60000)
    time.sleep(3)
    plog = p2.evaluate("()=>{try{return JSON.parse(localStorage.getItem('qcsu_plog')||'[]')}catch(e){return []}}")
    ctx2.close()

up_ts = ok_ts = None
for line in plog or []:
    if "上传中：lim_test.mp4" in line:
        up_ts = line[1:9]
    if "已点\"确定\"" in line or '已点"确定"' in line:
        ok_ts = line[1:9]
    if "限速" in line:
        log("PLOG " + line)
log("PLOG_ALL " + json.dumps(plog or [], ensure_ascii=False))
if up_ts and ok_ts:
    def sec(t):
        h, m, s = t.split(":")
        return int(h) * 3600 + int(m) * 60 + int(s)
    dur = sec(ok_ts) - sec(up_ts)
    if dur < 0:
        dur += 86400
    log(f"UPLOAD_DURATION {dur}s -> {'LIMITED (chrome.debugger WORKS)' if dur >= 25 else 'NOT LIMITED'}")
else:
    log(f"NO_UPLOAD_FOUND up={up_ts} ok={ok_ts}")
log("E2E_REAL_DONE")
