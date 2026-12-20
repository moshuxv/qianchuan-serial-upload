/**
 * 千川串行上传助手 v9（主世界注入，MAIN world）
 *
 * 千川真实机制（实测）：
 * 1. 点"点击上传"时千川创建【脱离 DOM 的 input[type=file]】(connected=false) 并 click()
 *    → change 不冒泡到 document，必须主世界 patch HTMLInputElement.prototype.click
 * 2. 上传完成无"上传成功"文案，可靠信号 = 底部"已选择N/100"计数递增 + "确定"按钮变可用
 * 3. 点"确定"后抽屉关闭，但计数元素残留在 DOM（隐藏），必须做可见性检查
 * 4. 上传进行中，"点击上传"区域不响应点击（千川限制）
 *
 * v9 新增：抗崩溃的周期刷新
 * - 千川页面自己会累积内存（缩略图 blob、detached DOM、视频解码缓冲），连续传几十个后
 *   渲染进程 OOM → 整个标签页崩溃、白屏、后续什么都加载不出来。
 * - 现在每成功入库 N 个（默认 5，可点面板切换 3/5/8/10/关），在两个文件的间隙自动
 *   location.reload()，队列已存 IndexedDB，刷新后自动续传，等于把页面内存清零重来。
 * - 双保险：performance.memory 每 4 秒采样，JS 堆超过阈值（默认 1000MB）也主动刷新，
 *   连续 2 次采样命中才触发，避免单次毛刺误刷。
 * - 刷新次数不计入"卡住刷新"计数器（STALL_KEY），不会误触发暂停保护。
 *
 * v8 修复/变更：
 * - 【修复卡死循环】视频传完但因尺寸/规范被拒时：以前错误文案只在"包含文件名的最小元素"里找，
 *   经常匹配不到 → 60 秒后误判"卡住" → 刷新 → 重传 → 再被拒 → 无限循环直到崩溃。
 *   现在：①失败检测改为"抽屉全文包含文件名 + 失败关键词"；②"确定"按钮持续禁用 + 无上传流量
 *   也判为失败（服务端拒收时文案可能变化）；③校验类失败【不重试】（重传必然再失败），
 *   直接清行、记失败、继续下一个
 * - 队列里所有行（含上传中）都有"移除"；移除上传中的 = 放弃当前文件，插件自动尝试清行并继续下一个
 * - 界面按 Material Design 3 重做；按钮精简：暂停/继续合一、去掉全部停止、去掉"＋添加视频"、
 *   去掉"立即点确定"勾选（确定永远自动点）
 *
 * v7：预估剩余时间（百分比推进推算速度，字节兜底，60 秒刷新）
 * v6：面板队列 / waitingInput try-finally 兜底 / 卡住判定 = 抽屉签名 + 真实流量探针
 */
(() => {
  'use strict';
  if (window.__QCSU6__) return;
  window.__QCSU6__ = true;

  // ---------------- 配置 ----------------
  const CFG_KEY = 'qcsu_cfg_v6';
  const UP_KEY = 'qcsu_uploaded_v6';
  const STALL_KEY = 'qcsu_stall_v6';
  const CYCLE_NOTE_KEY = 'qcsu_cycle_note_v9';   // 记录"上次是插件主动刷新"，供续传时提示
  const STALL_MS = 60000;      // 60 秒完全没动静才算卡住
  const NET_ACTIVE_MS = 45000; // 最近 45 秒内还有上传字节在动 → 视为正常
  const TICK_MS = 5000;        // 进度采样间隔
  const MAX_RELOADS = 4;
  const MAX_FILE_MS = 30 * 60 * 1000; // 单文件兜底上限（30 分钟，正常传不完也算卡住）
  const HEAP_POLL_MS = 4000;   // 内存采样间隔（每 4 秒）
  // refreshEvery: 每成功入库 N 个后刷新页面（0 = 关闭）；heapLimitMB: JS 堆上限（0 = 关闭）
  const DEFAULTS = { enabled: true, retryMax: 2, refreshEvery: 5, heapLimitMB: 1000 };
  let cfg = { ...DEFAULTS };
  try { Object.assign(cfg, JSON.parse(localStorage.getItem(CFG_KEY) || '{}')); } catch (e) { }
  const saveCfg = () => { try { localStorage.setItem(CFG_KEY, JSON.stringify(cfg)); } catch (e) { } };

  // ---------------- 已上传指纹（防重复） ----------------
  let uploaded = new Set();
  try { uploaded = new Set(JSON.parse(localStorage.getItem(UP_KEY) || '[]')); } catch (e) { }
  const fkey = (f) => `${f.name}|${f.size}|${f.lastModified || 0}`;
  function uploadedAdd(f) {
    uploaded.add(fkey(f));
    if (uploaded.size > 800) uploaded = new Set([...uploaded].slice(-500));
    try { localStorage.setItem(UP_KEY, JSON.stringify([...uploaded])); } catch (e) { }
  }
  const uploadedHas = (f) => uploaded.has(fkey(f));

  // ---------------- 上传流量探针（判断"是否真的还在传" + 估算速度兜底） ----------------
  const net = { ts: 0 };
  const markNet = () => { net.ts = Date.now(); };

  const bytesStat = { total: 0, samples: [] };
  function addBytes(n) {
    if (!(n > 0)) return;
    bytesStat.total += n;
    const now = Date.now();
    const s = bytesStat.samples;
    if (!s.length || now - s[s.length - 1].ts > 1000) s.push({ ts: now, total: bytesStat.total });
    else s[s.length - 1].total = bytesStat.total;
    const cut = now - 200000;
    while (s.length && s[0].ts < cut) s.shift();
    if (s.length > 300) s.splice(0, s.length - 300);
  }

  try {
    const origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function () {
      try {
        if (this.upload) {
          let lastLoaded = 0;
          this.upload.addEventListener('progress', (e) => {
            if (!e || !e.lengthComputable) return;
            const loaded = e.loaded || 0;
            const delta = loaded >= lastLoaded ? loaded - lastLoaded : loaded;
            lastLoaded = loaded;
            if (loaded > 0) markNet();
            if (delta > 0) addBytes(delta);
          });
        }
      } catch (e) { }
      return origSend.apply(this, arguments);
    };
  } catch (e) { }
  try {
    const origFetch = window.fetch;
    if (origFetch) {
      window.fetch = function (input, init) {
        try {
          const body = init && init.body;
          const isUpload = body && (body instanceof Blob || body instanceof FormData || body instanceof ArrayBuffer);
          if (isUpload) markNet();
        } catch (e) { }
        return origFetch.apply(this, arguments);
      };
    }
  } catch (e) { }

  // ---------------- IndexedDB 队列持久化 ----------------
  const DB_NAME = 'qcsu', STORE = 'queue';
  function idbOpen() {
    return new Promise((res, rej) => {
      const rq = indexedDB.open(DB_NAME, 1);
      rq.onupgradeneeded = () => { rq.result.createObjectStore(STORE); };
      rq.onsuccess = () => res(rq.result);
      rq.onerror = () => rej(rq.error);
    });
  }
  async function idbSaveQueue(files) {
    const db = await idbOpen();
    await new Promise((res, rej) => {
      const tx = db.transaction(STORE, 'readwrite');
      const st = tx.objectStore(STORE);
      st.clear();
      files.forEach((f, i) => st.put(f, i));
      tx.oncomplete = res; tx.onerror = () => rej(tx.error);
    });
    db.close();
  }
  async function idbLoadQueue() {
    const db = await idbOpen();
    const files = await new Promise((res, rej) => {
      const rq = db.transaction(STORE).objectStore(STORE).getAll();
      rq.onsuccess = () => res(rq.result || []);
      rq.onerror = () => rej(rq.error);
    });
    db.close();
    return files;
  }
  const idbClearQueue = () => idbSaveQueue([]);

  // ---------------- 状态 ----------------
  const state = {
    queue: [],
    running: false,
    stopped: false,
    reloading: false,
    reloadKind: '',        // 'cycle'（主动刷新释放内存）| 'stall'（卡住刷新）
    currentName: '',
    okCount: 0,
    failNames: [],
    waitingInput: null,
    pluginClick: false,   // 插件自己点"点击上传"时为 true（区分用户点击）
    currentAborted: false, // 用户移除了上传中的文件
  };
  const logs = [];
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  // v9.1：日志与进度跨刷新持久化（同源 localStorage）
  // 刷新页面后日志、成功/失败计数都还在，用户不会觉得"进度丢了"
  const LOG_KEY = 'qcsu_log_v91';
  const PROG_KEY = 'qcsu_prog_v91';
  try { logs.push(...JSON.parse(localStorage.getItem(LOG_KEY) || '[]')); } catch (e) { }
  try {
    const p = JSON.parse(localStorage.getItem(PROG_KEY) || 'null');
    if (p && Date.now() - p.ts < 43200000) {  // 12 小时内视为同一场任务
      state.okCount = p.okCount || 0;
      state.failNames = Array.isArray(p.failNames) ? p.failNames.slice(0, 10) : [];
    }
  } catch (e) { }
  function saveProg() {
    try {
      localStorage.setItem(PROG_KEY, JSON.stringify({
        ts: Date.now(), okCount: state.okCount, failNames: state.failNames,
      }));
    } catch (e) { }
  }

  // 用户手势识别（isTrusted）——用户点击永远优先弹我们自己的选择框
  let lastGestureTs = 0;
  ['pointerdown', 'click'].forEach((t) =>
    document.addEventListener(t, (e) => { if (e.isTrusted) lastGestureTs = Date.now(); }, true));
  const userClicking = () => Date.now() - lastGestureTs < 800 && !state.pluginClick;

  // ---------------- 千川页面探针 ----------------
  function getCount() {
    const el = document.querySelector('.oc-create-material-submit-bar-count');
    if (!el) return null;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return null;
    const m = (el.textContent || '').match(/已选择\s*(\d+)\s*\/\s*(\d+)/);
    return m ? { n: +m[1], max: +m[2] } : null;
  }

  function getConfirmBtn() {
    const all = Array.from(document.querySelectorAll('button'))
      .filter((b) => (b.textContent || '').replace(/\s+/g, '') === '确定')
      .filter((b) => b.getBoundingClientRect().width > 0);
    return all.length ? all[all.length - 1] : null;
  }

  const isBtnUsable = (b) => b && !b.disabled && !String(b.className).includes('disabled');

  function findButtonByText(text) {
    const all = Array.from(document.querySelectorAll('button'))
      .filter((b) => (b.textContent || '').replace(/\s+/g, '') === text)
      .filter((b) => b.getBoundingClientRect().width > 0);
    return all.length ? all[all.length - 1] : null;
  }

  function findClickUploadZone() {
    let best = null, bestLen = Infinity;
    for (const el of document.querySelectorAll('div,span,p')) {
      if (el.closest('#qcsu-panel')) continue;
      const t = (el.textContent || '').trim();
      const r = el.getBoundingClientRect();
      if (t.includes('点击上传') && t.length < bestLen
        && r.width > 0 && r.height > 0 && el.offsetParent !== null) {
        best = el; bestLen = t.length;
      }
    }
    return best;
  }

  // 上传抽屉根容器（排除我们自己的面板）
  function drawerRoot() {
    const bar = document.querySelector('.oc-create-material-submit-bar-count');
    if (!bar) return null;
    let el = bar;
    for (let i = 0; i < 6 && el && el.parentElement && el.parentElement !== document.body; i++) {
      el = el.parentElement;
    }
    return el;
  }

  // 进度签名：抽屉内所有百分比 + 进度条宽度 + 文本长度（能感知"确实还在动"）
  function progressSig() {
    const root = drawerRoot();
    if (!root) return 'nodrawer';
    const txt = root.innerText || '';
    const pcts = (txt.match(/(\d+)\s*%/g) || []).join(',');
    let widths = 0, cnt = 0;
    for (const el of root.querySelectorAll('div,span,i,em')) {
      const st = el.style;
      if (!st) continue;
      const w = parseFloat(st.width);
      if (!isNaN(w) && w > 0 && w <= 100) { widths += w; cnt++; }
      const tr = st.transform;
      if (tr && /scale/.test(tr)) {
        const m = tr.match(/([0-9.]+)/);
        if (m) { widths += parseFloat(m[1]) * 100; cnt++; }
      }
    }
    return `t${txt.length}|p${pcts}|w${Math.round(widths)}|n${cnt}`;
  }

  // ---------------- 剩余时间估算 ----------------
  const perf = { baseBytes: 0, fileStartTs: 0, pctSamples: [] };

  // 抽屉里当前最大百分比（千川上传行会显示 "37%"）
  function curPct() {
    const root = drawerRoot();
    if (!root) return null;
    const txt = root.innerText || '';
    const ms = txt.match(/(\d{1,3})\s*%/g);
    if (!ms) return null;
    let max = -1;
    for (const m of ms) {
      const v = parseInt(m, 10);
      if (v >= 0 && v <= 100) max = Math.max(max, v);
    }
    return max >= 0 ? max : null;
  }

  function remainingBytes() {
    const cur = state.queue[0];
    let rest = 0;
    for (let i = 1; i < state.queue.length; i++) rest += (state.queue[i].size || 0);
    if (!state.running || !cur) return rest;
    const size = cur.size || 0;
    if (!size) return rest;
    const pct = curPct();
    let done;
    if (pct != null) done = size * pct / 100;
    else done = bytesStat.total - perf.baseBytes;
    done = Math.min(Math.max(0, done), size);
    return rest + (size - done);
  }

  function speedBps() {
    const now = Date.now();
    const cur = state.queue[0];
    const size = (cur && cur.size) || 0;

    // 1) 百分比推算（最贴合"这一个文件"的真实速率）
    const p = perf.pctSamples;
    if (size && p.length >= 2) {
      const first = p[0], last = p[p.length - 1];
      const dt = (last.ts - first.ts) / 1000;
      const dp = last.pct - first.pct;
      if (dt >= 4 && dp >= 2) return (size * dp / 100) / dt;
    }

    // 2) 字节流量兜底（只取当前文件开始之后的样本）
    const s = bytesStat.samples.filter((x) => x.ts >= perf.fileStartTs);
    if (s.length >= 2) {
      const first = s[0], last = s[s.length - 1];
      const dt = (last.ts - first.ts) / 1000;
      const db = last.total - first.total;
      if (dt >= 6 && db > 0 && now - last.ts < 90000) return db / dt;
    }
    return 0;
  }

  function fmtDur(sec) {
    sec = Math.max(0, Math.round(sec));
    if (sec < 60) return sec + ' 秒';
    const m = Math.floor(sec / 60), s = sec % 60;
    if (m < 60) return s ? `${m} 分 ${s} 秒` : `${m} 分钟`;
    const h = Math.floor(m / 60);
    return `${h} 小时 ${m % 60} 分`;
  }

  const ETA_REFRESH_MS = 60000;
  let etaLastRender = 0;
  function renderEta(force) {
    const el = document.getElementById('qcsu-eta');
    if (!el) return;
    if (!state.running || !state.queue.length) {
      el.textContent = ''; el.dataset.ready = ''; etaLastRender = 0;
      return;
    }

    const now = Date.now();
    const sp = speedBps();
    const firstEstimate = !!sp && !el.dataset.ready;
    if (!force && !firstEstimate && now - etaLastRender < ETA_REFRESH_MS) return;
    etaLastRender = now;

    const left = remainingBytes();
    const n = state.queue.length;
    if (left <= 0) { el.textContent = '⏳ 预估剩余：即将完成…'; return; }
    if (!sp) {
      el.dataset.ready = '';
      el.textContent = `⏳ 预估剩余：测算中…（剩 ${n} 个 · ${fmtSize(left)}）`;
      el.title = '需要约 6 秒的上传数据才能算出速度';
      return;
    }
    el.dataset.ready = '1';
    const sec = left / sp + n * 6;
    el.textContent = `⏳ 预估剩余：约 ${fmtDur(sec)}（剩 ${n} 个 · ${fmtSize(left)} · ${fmtSize(sp)}/s）`;
    el.title = '按最近上传速度估算（含每个文件点确定的开销），每分钟更新一次';
  }

  // ---------------- 失败检测（v8 核心修复） ----------------
  const FAIL_RE = /不符合规范|上传失败|请检查后重新上传|校验失败|格式错误|文件损坏|无法上传|转码失败/;

  // 页面里"包含文件名 且 含失败关键词"的最小元素（v7 只查 findRow 最小元素，错误文案常常不在里面）
  function failRow(name) {
    let best = null, bestLen = Infinity;
    for (const el of document.querySelectorAll('div,li,tr,td,span')) {
      if (el.closest('#qcsu-panel')) continue;
      const t = el.textContent || '';
      if (t.includes(name) && FAIL_RE.test(t) && t.length < bestLen && t.length < 600) {
        best = el; bestLen = t.length;
      }
    }
    return best;
  }

  // v8 修复误判：从文件名元素向上找失败关键词，但一旦容器里出现【其他文件名】就停——
  // 否则抽屉里残留的上一条失败行会把好文件也判成失败（实测 ok_test 被 8 秒误杀）
  function failNear(name) {
    let node = failRow(name) || findRow(name);
    if (!node) return false;
    for (let i = 0; i < 5 && node; i++) {
      const t = node.innerText || '';
      const hasOther = state.queue.some((f) => f.name !== name && t.includes(f.name));
      if (hasOther) break;
      if (FAIL_RE.test(t)) return true;
      node = node.parentElement;
    }
    return false;
  }

  // ---------------- 接管千川的文件选择 click ----------------
  const origClick = HTMLInputElement.prototype.click;
  HTMLInputElement.prototype.click = function () {
    const isFile = this.type === 'file';
    const accept = (this.accept || '').toLowerCase();
    const videoish = isFile && (!accept || accept.includes('video') || accept.includes('mp4') || accept.includes('quicktime'));
    if (isFile && videoish && !this.__qcsuOwn && cfg.enabled) {
      if (!userClicking() && (state.pluginClick || state.waitingInput)) {
        if (state.waitingInput) {
          const w = state.waitingInput;
          state.waitingInput = null;
          w.resolve(this);
        } else {
          state.siteInput = this;
        }
        return;
      }
      if (state.waitingInput) {
        const w = state.waitingInput;
        state.waitingInput = null;
        try { w.reject(new Error('用户手动选择')); } catch (e) { }
      }
      ensurePanel();
      openOwnPicker();
      return;
    }
    return origClick.apply(this, arguments);
  };

  // 我们自己的多选文件框
  function openOwnPicker() {
    const inp = document.createElement('input');
    inp.type = 'file';
    inp.multiple = true;
    inp.accept = 'video/mp4,video/quicktime,video/*';
    inp.__qcsuOwn = true;
    inp.style.cssText = 'position:fixed;left:-9999px;top:0;width:1px;height:1px;opacity:0;';
    document.body.appendChild(inp);
    inp.addEventListener('change', async () => {
      const files = Array.from(inp.files || []);
      inp.remove();
      if (!files.length) { log('ℹ️ 未选择文件'); return; }
      const fresh = [], skipped = [];
      for (const f of files) {
        if (uploadedHas(f) || state.queue.some((q) => fkey(q) === fkey(f))) skipped.push(f);
        else fresh.push(f);
      }
      if (skipped.length) log(`⏭️ ${skipped.length} 个文件已上传过/已在队列中，跳过`);
      if (!fresh.length) { log('✅ 没有需要新增的文件'); updatePanel(); return; }
      state.queue.push(...fresh);
      state.stopped = false;
      updateToggleBtn();
      ensurePanel();
      log(`📦 入队 ${fresh.length} 个视频（队列共 ${state.queue.length} 个）`);
      updatePanel();
      try { await idbSaveQueue(state.queue); } catch (e) { }
      kick();
    }, { once: true });
    origClick.call(inp);
  }

  function kick() {
    if (!state.running && !state.stopped && state.queue.length) setTimeout(runQueue, 200);
  }

  // ---------------- 主流程 ----------------
  // processOne 返回：'ok' | 'fail'（校验拒绝，不重试）| 'stalled' | 'aborted' | 'error'
  async function runQueue() {
    if (state.running || state.stopped) return;
    state.running = true;
    try {
      while (state.queue.length && !state.stopped && !state.reloading) {
        const file = state.queue[0];
        if (uploadedHas(file)) {
          state.queue.shift();
          log(`⏭️ ${file.name} 已成功上传过，跳过`);
          updatePanel();
          try { await idbSaveQueue(state.queue); } catch (e) { }
          continue;
        }
        state.currentName = file.name;
        updatePanel();

        let res = 'error', attempts = 0;
        while (attempts <= cfg.retryMax) {
          state.currentAborted = false;
          try {
            res = await processOne(file, attempts);
          } catch (err) {
            if (state.currentAborted) { res = 'aborted'; }
            else { log('❌ ' + (err && err.message || err)); res = 'error'; }
          }
          if (state.reloading) return;
          if (state.currentAborted) res = 'aborted';
          // 校验拒绝/被移除：重试无意义，直接跳出；stalled 由 handleStall 处理（刷新或停止）
          if (res === 'ok' || res === 'fail' || res === 'aborted' || res === 'stalled') break;
          attempts++;
          if (attempts <= cfg.retryMax) {
            log(`🔁 第 ${attempts}/${cfg.retryMax} 次重试：${file.name}`);
            await sleep(3000);
          }
        }
        if (state.stopped || state.reloading) return;

        state.queue.shift();
        if (res === 'ok') {
          state.okCount++;
          uploadedAdd(file);
          localStorage.setItem(STALL_KEY, '0');
          log(`✅ 完成：${file.name}（剩 ${state.queue.length} 个）`);
        } else if (res === 'aborted') {
          log(`🗑️ 已移除：${file.name}（剩余队列继续）`);
        } else if (res === 'fail') {
          state.failNames.push(file.name);
          log(`❌ ${file.name} 未通过千川校验（尺寸/规范问题，重传也会失败，已跳过）`);
        } else {
          state.failNames.push(file.name);
          log(`❌ 放弃：${file.name}（请手动重传）`);
        }
        state.currentAborted = false;
        updatePanel();
        try { await idbSaveQueue(state.queue); } catch (e) { }

        // v9：文件已入库、队列已落盘 → 现在才是安全刷新点（不打断上传）
        if (res === 'ok' && (await maybeCycleReload())) return;

        await sleep(800);
      }
      if (!state.stopped && !state.reloading && !state.queue.length) {
        log(`🎉 队列处理完毕，本次成功 ${state.okCount} 个`);
        await idbClearQueue();
      }
    } finally {
      state.running = false;
      state.currentName = '';
      updatePanel();
    }
  }

  async function processOne(file, attempt) {
    const input = await ensureDrawerAndInput();
    const before = (getCount() || { n: 0 }).n;
    perf.baseBytes = bytesStat.total;
    perf.fileStartTs = Date.now();
    perf.pctSamples = [];
    renderEta(true);
    const dt = new DataTransfer();
    dt.items.add(file);
    try {
      input.files = dt.files;
    } catch (e) {
      throw new Error('无法写入上传控件：' + e.message);
    }
    markNet();
    input.dispatchEvent(new Event('change', { bubbles: true }));
    log(`⬆️ 上传中：${file.name}${attempt ? `（重试${attempt}）` : ''}`);

    const res = await watchProgress(file, before);
    if (res === 'ok') {
      // 竞态保护：上传完成的同一瞬间用户点了"移除"，则不再点确定（文件不入库）
      if (state.currentAborted) { await cleanupRow(file.name); return 'aborted'; }
      await clickConfirm();
      return 'ok';
    }
    if (res === 'stalled') { await handleStall(); return 'stalled'; }
    if (res === 'aborted') { await cleanupRow(file.name); return 'aborted'; }
    // fail：清掉失败行，避免残留行干扰后续判断
    await cleanupRow(file.name);
    return 'fail';
  }

  // 盯进度。返回 'ok' | 'fail' | 'stalled' | 'aborted'
  async function watchProgress(file, beforeCount) {
    const startTs = Date.now();
    let lastSig = progressSig();
    let lastChange = Date.now();
    while (true) {
      await sleep(TICK_MS);
      if (state.currentAborted) return 'aborted';

      const c = getCount();
      if (c && c.n > beforeCount) return 'ok';

      // v8：失败检测 = 文件名附近（向上找但不越行）+ 60 秒"确定持续禁用"兜底
      if (failNear(file.name)) return 'fail';

      const now = Date.now();
      const sig = progressSig();
      if (sig !== lastSig) { lastSig = sig; lastChange = now; }
      if (now - net.ts < NET_ACTIVE_MS) lastChange = now; // 还有上传字节在动 → 不算卡住

      const pct = curPct();
      if (pct != null) {
        perf.pctSamples.push({ ts: now, pct });
        if (perf.pctSamples.length > 400) perf.pctSamples.shift();
      }

      if (now - startTs >= MAX_FILE_MS) {
        log('⏱️ 单文件超过 30 分钟仍未完成，按卡住处理');
        return 'stalled';
      }
      if (now - lastChange >= STALL_MS) {
        // 关键区分：抽屉还开着 + "确定"一直禁用 + 计数没变 = 文件被千川拒收（刷新重传也一样失败）
        const drawerOpen = !!getCount();
        const confirmDisabled = (() => {
          const b = getConfirmBtn();
          return b ? !isBtnUsable(b) : false;
        })();
        if (drawerOpen && confirmDisabled) {
          log('🚫 检测到上传完成但被千川拒绝（确定按钮持续不可用）');
          return 'fail';
        }
        return 'stalled';
      }
      updateProgLine(now - lastChange, now - net.ts);
      renderEta();
    }
  }

  async function handleStall() {
    const n = (+localStorage.getItem(STALL_KEY) || 0) + 1;
    localStorage.setItem(STALL_KEY, String(n));
    if (n > MAX_RELOADS) {
      log(`⚠️ 连续刷新 ${MAX_RELOADS} 次仍未成功，已暂停。检查网络后点"继续"`);
      state.stopped = true;
      updateToggleBtn();
      updatePanel();
      try { await idbSaveQueue(state.queue); } catch (e) { }
      return;
    }
    log(`🔄 60 秒完全没动静（第 ${n} 次），保存队列并刷新页面重传…`);
    try { await idbSaveQueue(state.queue); } catch (e) { }
    state.reloading = true;
    state.reloadKind = 'stall';
    updatePanel();
    location.reload();
  }

  // ---------------- v9：周期刷新（防浏览器崩溃） ----------------
  // 千川页面跑久了内存会一路涨（缩略图 blob / detached DOM / 解码缓冲），
  // 连续传几十个后渲染进程 OOM，整页白屏且什么都加载不出来。
  // 对策：每成功入库 N 个，在两个文件的间隙主动刷新，用 IndexedDB 队列续传。
  const heapState = { mb: 0, hits: 0, limitHit: false };
  function heapMB() {
    try {
      const m = performance.memory;
      if (!m) return 0;
      const v = m.usedJSHeapSize || 0;
      return v > 0 ? v / 1048576 : 0;
    } catch (e) { return 0; }
  }
  setInterval(() => {
    const mb = heapMB();
    heapState.mb = mb;
    const limit = Math.max(0, +cfg.heapLimitMB || 0);
    if (limit > 0 && mb > limit) {
      heapState.hits++;
      // 连续 2 次采样都超限才认账，避免 GC 前的瞬时毛刺误刷
      if (heapState.hits >= 2) heapState.limitHit = true;
    } else {
      heapState.hits = 0;
    }
  }, HEAP_POLL_MS);

  // 只在"两个文件之间"调用（当前文件已入库、队列已保存），不会打断正在传的文件
  async function cycleReload(reason) {
    if (state.reloading) return true;
    if (!state.queue.length) return false;   // 队列空了没必要刷
    state.reloading = true;
    state.reloadKind = 'cycle';
    state.currentName = '';
    updatePanel();
    log(`♻️ ${reason}，刷新页面释放内存，稍后自动续传（剩 ${state.queue.length} 个）`);
    try { await idbSaveQueue(state.queue); } catch (e) { }
    try { localStorage.setItem(STALL_KEY, '0'); } catch (e) { }  // 主动刷新不算"卡住"
    try {
      localStorage.setItem(CYCLE_NOTE_KEY, JSON.stringify({
        ts: Date.now(), reason, left: state.queue.length, ok: state.okCount,
      }));
    } catch (e) { }
    // 等 1.5 秒让用户看到面板提示（真的刷新很快，不留痕迹会以为崩了）
    await sleep(1500);
    location.reload();
    return true;
  }

  // 手动立即刷新：队列、日志、成功/失败计数都已落盘，刷新后无缝续传
  async function manualReload() {
    if (state.reloading) return;
    state.reloading = true;
    state.reloadKind = 'cycle';
    updatePanel();
    log('♻️ 手动刷新页面，释放内存…');
    try { await idbSaveQueue(state.queue); } catch (e) { }
    try { localStorage.setItem(STALL_KEY, '0'); } catch (e) { }
    try {
      localStorage.setItem(CYCLE_NOTE_KEY, JSON.stringify({
        ts: Date.now(), reason: '手动刷新', left: state.queue.length, ok: state.okCount,
      }));
    } catch (e) { }
    await sleep(600);
    location.reload();
  }

  async function maybeCycleReload() {
    if (state.reloading || state.stopped || !state.queue.length) return false;
    const every = Math.max(0, +cfg.refreshEvery || 0);

    // 1) 内存水位兜底（优先，说明页面已经胀得厉害了）
    if (heapState.limitHit) {
      heapState.limitHit = false;
      heapState.hits = 0;
      return await cycleReload(`页面内存已到 ${Math.round(heapState.mb)}MB`);
    }
    // 2) 按数量：每成功 N 个刷一次
    if (every > 0 && state.okCount > 0 && state.okCount % every === 0) {
      return await cycleReload(`已连续传完 ${every} 个`);
    }
    return false;
  }

  // 清理千川列表里的行（失败行 / 被移除文件的上传行），尽力而为
  // v8：从命中元素向上找带"删除/取消"按钮的容器（失败文案元素本身往往没有按钮）
  async function cleanupRow(name) {
    try {
      let node = failRow(name) || findRow(name);
      if (!node) return;
      for (let i = 0; i < 6 && node; i++) {
        const del = Array.from(node.querySelectorAll('button,span,a'))
          .find((b) => ['删除', '取消'].includes((b.textContent || '').replace(/\s+/g, '')));
        if (del) {
          del.dispatchEvent(new MouseEvent('mouseover', { bubbles: true }));
          await sleep(400);
          del.click();
          await sleep(1500);
          const ok = Array.from(document.querySelectorAll('button'))
            .filter((b) => ['确认', '确定'].includes((b.textContent || '').replace(/\s+/g, '')))
            .filter((b) => b.getBoundingClientRect().width > 0)[0];
          if (ok) { ok.click(); await sleep(1000); }
          log('🧹 已清理对应行');
          return;
        }
        // 走到包含其他文件名的容器就停，避免误删别的行
        const t = node.innerText || '';
        if (state.queue.some((f) => f.name !== name && t.includes(f.name))) break;
        node = node.parentElement;
      }
      log('ℹ️ 没找到可点的"删除/取消"按钮，请手动清理');
    } catch (e) { }
  }

  function findRow(name) {
    let best = null, bestLen = Infinity;
    for (const el of document.querySelectorAll('div,li,tr,td,span')) {
      if (el.closest('#qcsu-panel')) continue;
      const t = el.textContent || '';
      if (t.includes(name) && t.length < bestLen && t.length < 400) {
        best = el; bestLen = t.length;
      }
    }
    return best;
  }

  // 确保抽屉打开 + 拿一个新 input（waitingInput 必须 try/finally 兜底）
  async function ensureDrawerAndInput() {
    if (state.currentAborted) throw new Error('已移除');
    if (!getCount()) {
      const btn = findButtonByText('上传视频');
      if (!btn) throw new Error('找不到"上传视频"按钮，请手动打开上传弹窗后点"继续"');
      btn.click();
      log('📂 已打开上传弹窗');
      const start = Date.now();
      while (!getCount()) {
        if (state.currentAborted) throw new Error('已移除');
        if (Date.now() - start > 30000) throw new Error('上传弹窗未打开');
        await sleep(800);
        if (state.stopped) throw new Error('已暂停');
      }
    }

    const zone = findClickUploadZone();
    if (!zone) throw new Error('找不到"点击上传"区域');
    if (state.waitingInput) state.waitingInput = null;

    const p = new Promise((resolve, reject) => { state.waitingInput = { resolve, reject }; });
    try {
      state.pluginClick = true;
      try { zone.click(); } finally { state.pluginClick = false; }
      return await Promise.race([
        p,
        sleep(15000).then(() => { throw new Error('等待上传控件超时'); }),
      ]);
    } finally {
      state.waitingInput = null; // 绝不留悬空等待（v5 就是这里泄漏导致后续点击全被吞）
    }
  }

  async function clickConfirm() {
    let btn = null;
    for (let i = 0; i < 15; i++) {
      await sleep(1000);
      if (state.currentAborted) throw new Error('已移除');
      const b = getConfirmBtn();
      if (isBtnUsable(b)) { btn = b; break; }
    }
    if (!btn) throw new Error('"确定"按钮不可用，请手动检查列表');
    btn.click();
    log('🤖 已点"确定"，提交入库');
    for (let i = 0; i < 20; i++) {
      await sleep(1000);
      const c = getCount();
      if (!c || c.n === 0) return;
    }
    log('⚠️ 点"确定"后弹窗未自动关闭，请看一眼页面');
  }

  // ---------------- 刷新后自动续传 ----------------
  async function initResume() {
    // v9：上次如果是插件主动刷新，明确告知用户（否则用户会以为页面崩了）
    try {
      const raw = localStorage.getItem(CYCLE_NOTE_KEY);
      if (raw) {
        localStorage.removeItem(CYCLE_NOTE_KEY);
        const note = JSON.parse(raw);
        if (note && Date.now() - note.ts < 600000) {
          ensurePanel();
          log(`♻️ 上次因「${note.reason}」自动刷新（已入库 ${note.ok} 个，剩 ${note.left} 个），现在继续`);
        }
      }
    } catch (e) { }
    try {
      const files = await idbLoadQueue();
      if (!files || !files.length) return;
      const fresh = [], skipped = [];
      const seenKeys = new Set();
      for (const f of files) {
        if (uploadedHas(f) || seenKeys.has(fkey(f))) { skipped.push(f); continue; }
        seenKeys.add(fkey(f));
        fresh.push(f);
      }
      if (skipped.length) log(`⏭️ ${skipped.length} 个文件此前已上传/重复，跳过`);
      if (!fresh.length) {
        await idbClearQueue();
        log('✅ 队列中的文件均已上传过，无需续传');
        return;
      }
      state.queue = fresh;
      ensurePanel();
      log(`🔄 检测到未完成队列（${fresh.length} 个），页面就绪后自动续传`);
      updatePanel();
      // 刷新续传要快：先立刻试一次，之后每 2.5 秒重试（最多等 5 分钟，容器慢时更宽容）
      const start = Date.now();
      let timer = null;
      const tick = () => {
        if (state.stopped) return true;
        if (findButtonByText('上传视频') || getCount()) {
          log('▶️ 自动续传开始');
          runQueue();
          return true;
        }
        if (Date.now() - start > 300000) {
          log('⚠️ 等了 5 分钟没等到视频库页面，请打开视频库后点"继续"');
          return true;
        }
        return false;
      };
      if (!tick()) timer = setInterval(() => { if (tick()) clearInterval(timer); }, 2500);
    } catch (e) {
      log('续传初始化失败：' + (e && e.message || e));
    }
  }

  // ---------------- 面板 ----------------
  function log(msg) {
    const t = new Date().toTimeString().slice(0, 8);
    logs.push(`[${t}] ${msg}`);
    if (logs.length > 80) logs.shift();
    try { localStorage.setItem(LOG_KEY, JSON.stringify(logs)); } catch (e) { }
    renderLog();
  }

  const fmtSize = (b) => (b >= 1048576 ? (b / 1048576).toFixed(1) + 'MB' : Math.max(1, Math.round(b / 1024)) + 'KB');

  function ensurePanel() {
    if (document.getElementById('qcsu-panel')) return;
    if (!document.body) {
      document.addEventListener('DOMContentLoaded', ensurePanel, { once: true });
      return;
    }
    buildPanel();
  }

  const ICON_MIN = '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6 1.41-1.41z"/></svg>';
  const ICON_UPLOAD = '<svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor"><path d="M9 16h6v-6h4l-7-7-7 7h4v6zm-4 2h14v2H5v-2z"/></svg>';
  const ICON_CLOSE = '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>';

  function buildPanel() {
    if (document.getElementById('qcsu-panel')) return;
    const wrap = document.createElement('div');
    wrap.innerHTML = `
      <div id="qcsu-ball" title="千川串行上传助手">${ICON_UPLOAD}</div>
      <div id="qcsu-panel" role="dialog" aria-label="千川串行上传助手">
        <div class="qcsu-head">
          <span class="qcsu-title">千川串行上传助手</span>
          <span class="qcsu-ver">v9.1</span>
          <button class="qcsu-iconbtn" id="qcsu-min" title="收起">${ICON_MIN}</button>
        </div>
        <div class="qcsu-card">
          <div id="qcsu-state" class="qcsu-state">待机</div>
          <div class="qcsu-meta">
            <div id="qcsu-queue" class="qcsu-meta-row">已成功 0 · 队列 0 · 失败 0</div>
            <div id="qcsu-prog" class="qcsu-meta-row"></div>
            <div class="qcsu-eta-row">
              <div id="qcsu-eta" class="qcsu-eta"></div>
              <button id="qcsu-refresh-now" class="qcsu-refresh-btn" title="立即刷新页面释放内存：已入库的视频不受影响，未传完的视频刷新后自动续传">立即刷新</button>
            </div>
          </div>
        </div>
        <div class="qcsu-actions">
          <button class="qcsu-btn qcsu-btn-filled" id="qcsu-toggle">暂停</button>
          <button class="qcsu-btn qcsu-btn-tonal" id="qcsu-clear">清空队列</button>
        </div>
        <div class="qcsu-qhead">
          <span class="qcsu-qtitle">上传队列</span>
          <span id="qcsu-qsum" class="qcsu-qsum">0 个</span>
        </div>
        <div id="qcsu-qlist" class="qcsu-qlist"></div>
        <div id="qcsu-log"></div>
        <div class="qcsu-fails" id="qcsu-fails"></div>
      </div>`;
    document.body.appendChild(wrap);

    document.getElementById('qcsu-min').addEventListener('click', () => {
      document.getElementById('qcsu-panel').style.display = 'none';
      const b = document.getElementById('qcsu-ball');
      if (b) b.style.display = 'flex';
    });
    const ballEl = document.getElementById('qcsu-ball');
    if (ballEl) ballEl.addEventListener('click', () => {
      document.getElementById('qcsu-panel').style.display = 'block';
      ballEl.style.display = 'none';
    });
    // 暂停 / 继续（同一个按钮）
    document.getElementById('qcsu-toggle').addEventListener('click', () => {
      if (state.stopped) {
        state.stopped = false;
        localStorage.setItem(STALL_KEY, '0');
        log('▶️ 继续');
        updateToggleBtn();
        updatePanel();
        kick();
      } else {
        // 暂停 = 当前这个传完并入库后，不再开始下一个
        state.stopped = true;
        log('⏸ 已暂停（当前文件会传完入库，之后不再开始下一个）');
        updateToggleBtn();
        updatePanel();
      }
    });
    document.getElementById('qcsu-clear').addEventListener('click', async () => {
      const n = state.queue.length;
      state.queue = state.running ? state.queue.slice(0, 1) : [];
      try { await idbSaveQueue(state.queue); } catch (e) { }
      log(`🧹 已清空待传（${n - state.queue.length} 个）`);
      updatePanel();
    });
    // 手动立即刷新：保存队列/日志/进度后刷新页面（每 5 个的自动刷新不受影响，继续在后台生效）
    document.getElementById('qcsu-refresh-now').addEventListener('click', () => manualReload());
    updateToggleBtn();
    updatePanel();
    renderLog();
  }

  function updateToggleBtn() {
    const b = document.getElementById('qcsu-toggle');
    if (!b) return;
    b.textContent = state.stopped ? '继续' : '暂停';
    b.classList.toggle('qcsu-btn-tonal', state.stopped);
    b.classList.toggle('qcsu-btn-filled', !state.stopped);
  }

  function updatePanel() {
    const st = document.getElementById('qcsu-state');
    if (!st) return;
    let s = '待机';
    if (state.reloading) s = state.reloadKind === 'cycle' ? '♻️ 正在刷新页面（释放内存，稍后自动续传）' : '刷新重传中…';
    else if (state.running) s = `上传中：${state.currentName}`;
    else if (state.stopped) s = '已暂停';
    else if (state.queue.length) s = '准备开始…';
    st.textContent = s;
    const q = document.getElementById('qcsu-queue');
    if (q) q.textContent = `已成功 ${state.okCount} · 队列 ${state.queue.length} · 失败 ${state.failNames.length}`;
    const f = document.getElementById('qcsu-fails');
    if (f) f.textContent = state.failNames.length ? '失败：' + state.failNames.join('、') : '';
    saveProg();
    renderEta();
    renderQueue();
  }

  function updateProgLine(silentSec, netSec) {
    const el = document.getElementById('qcsu-prog');
    if (!el) return;
    el.textContent = `进度 ${silentSec > 3000 ? Math.round(silentSec / 1000) + 's 无变化' : '正常'}`
      + ` · 网络 ${netSec > 3000 ? Math.round(netSec / 1000) + 's 前' : '有流量'}`;
  }

  function renderQueue() {
    const box = document.getElementById('qcsu-qlist');
    if (!box) return;
    box.innerHTML = '';
    const sum = document.getElementById('qcsu-qsum');
    if (sum) sum.textContent = `${state.queue.length} 个`;
    if (!state.queue.length) {
      const d = document.createElement('div');
      d.className = 'qcsu-qempty';
      d.textContent = '队列为空 — 在上传弹窗里点"点击上传"选择文件';
      box.appendChild(d);
      return;
    }
    state.queue.forEach((f, i) => {
      const isCur = i === 0 && state.running;
      const row = document.createElement('div');
      row.className = 'qcsu-qrow' + (isCur ? ' qcsu-qcur' : '');

      const idx = document.createElement('span');
      idx.className = 'qcsu-qidx';
      idx.textContent = String(i + 1);

      const main = document.createElement('div');
      main.className = 'qcsu-qmain';
      const nm = document.createElement('span');
      nm.className = 'qcsu-qname';
      nm.textContent = f.name;
      nm.title = f.name;
      const sz = document.createElement('span');
      sz.className = 'qcsu-qsize';
      sz.textContent = fmtSize(f.size);
      main.append(nm, sz);

      const stt = document.createElement('span');
      stt.className = 'qcsu-qst' + (isCur ? ' qcsu-qst-on' : '');
      stt.textContent = isCur ? '上传中' : '待传';

      // v8：所有行（含上传中）都有移除按钮
      const rm = document.createElement('button');
      rm.className = 'qcsu-qrm';
      rm.title = '移除';
      rm.innerHTML = ICON_CLOSE;
      rm.addEventListener('click', async () => {
        if (isCur) {
          // 移除正在上传的：放弃当前文件，插件尽力清行后继续下一个
          state.currentAborted = true;
          log(`🗑️ 正在移除上传中的 ${f.name}…`);
        } else {
          state.queue.splice(i, 1);
          try { await idbSaveQueue(state.queue); } catch (e) { }
          log(`🗑️ 已移除：${f.name}`);
          renderQueue();
        }
      });

      row.append(idx, main, stt, rm);
      box.appendChild(row);
    });
  }

  function renderLog() {
    const el = document.getElementById('qcsu-log');
    if (!el) return;
    el.textContent = logs.slice(-10).join('\n');
    el.scrollTop = el.scrollHeight;
  }

  // 调试钩子
  try {
    window.__qcsuDebug = () => ({
      bytesTotal: bytesStat.total,
      byteSamples: bytesStat.samples.length,
      pct: curPct(),
      pctSamples: perf.pctSamples.length,
      speedKBs: Math.round(speedBps() / 1024),
      leftKB: Math.round(remainingBytes() / 1024),
      eta: (document.getElementById('qcsu-eta') || {}).textContent,
      netAgoMs: net.ts ? Date.now() - net.ts : -1,
      running: state.running, stopped: state.stopped,
      queue: state.queue.map((f) => f.name),
      currentAborted: state.currentAborted,
      okCount: state.okCount,
      heapMB: Math.round(heapMB()),
      heapLimitMB: cfg.heapLimitMB,
      refreshEvery: cfg.refreshEvery,
      reloading: state.reloading,
      reloadKind: state.reloadKind,
    });
  } catch (e) { }

  setInterval(() => { try { renderEta(); } catch (e) { } }, ETA_REFRESH_MS);

  initResume();
})();
