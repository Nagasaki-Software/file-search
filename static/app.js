"use strict";
const $ = (id) => document.getElementById(id);
const DEFAULTS = { q: "", ext: "", type: "", share: "", date: "", from: "", to: "", dup: false,
  fshare: "", fdir: "", sub: false, same: "", sort: "name", desc: false };
const state = { ...DEFAULTS, items: [], gen: 0, sel: -1, seq: 0, total: 0 };
const DATE_CHOICES = [
  { value: "", label: "すべて" }, { value: "today", label: "今日" }, { value: "7d", label: "1週間以内" },
  { value: "30d", label: "1か月以内" }, { value: "1y", label: "1年以内" }, { value: "older", label: "1年より前" },
  { value: "range", label: "期間を指定" },
];
const EXPORT_LIMIT = 100000;
const ICON_TEXT = { folder: "", pdf: "PDF", image: "IMG", video: "MOV", audio: "SND", text: "TXT",
  word: "W", excel: "X", powerpoint: "P", archive: "ZIP", cad: "CAD", other: "…" };
let searchTimer = null;
let statusTimer = null;
let lastBuilt;
let pvToken = 0;
const PREVIEW_AUTO_LIMIT = 20 * 1024 * 1024; // これより大きい画像・PDF は、ボタンを押したときだけ読む
const PREVIEW_DELAY = 250; // ↑↓キーで移ったとき、止まってから読むまでの待ち（押しっぱなしで読みに行かない）
let pvTimer = 0;

const fmtNum = (n) => n.toLocaleString("ja-JP");
function fmtDate(sec) {
  const d = new Date(sec * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function fmtSize(b) {
  if (b < 1024) return `${b} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = b / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v < 10 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}
function statusMessage(code) {
  if (code === 404) return "ファイルが見つかりません（一覧の作成後に移動・削除された可能性があります）。";
  if (code === 409) return "一覧が更新されました。もう一度検索してください。";
  if (code === 415) return "この種類はプレビューできません。";
  return "ファイルを開けませんでした。";
}

// ---- 検索の条件と URL ----
function queryParams() {
  const p = new URLSearchParams();
  for (const k of Object.keys(DEFAULTS)) {
    const v = state[k];
    if (v === DEFAULTS[k]) continue;
    if (k === "desc") p.set("order", "desc");
    else if (typeof v === "boolean") p.set(k, "1");
    else p.set(k, v);
  }
  if (state.date !== "range") { p.delete("from"); p.delete("to"); }
  return p;
}
function readUrl() {
  const p = new URLSearchParams(location.search);
  for (const k of Object.keys(DEFAULTS)) {
    if (k === "desc") state.desc = p.get("order") === "desc";
    else if (typeof DEFAULTS[k] === "boolean") state[k] = p.get(k) === "1";
    else if (p.has(k)) state[k] = p.get(k);
  }
  state.fdir = state.fdir.replace(/^\\+|\\+$/g, ""); // サーバーと同じく前後の \ を外す
  // 知らない値はサーバーが無視するので、画面も既定に戻してボタンの表示をそろえる
  if (!DATE_CHOICES.some((c) => c.value === state.date)) state.date = "";
  if (!["name", "path", "mtime", "size"].includes(state.sort)) state.sort = "name";
}
function syncInputs() {
  $("q").value = state.q;
  $("ext").value = state.ext;
  $("from").value = state.from;
  $("to").value = state.to;
  for (const [id, key] of [["types", "type"], ["shares", "share"], ["dates", "date"]])
    for (const b of $(id).children) b.classList.toggle("on", b.dataset.value === state[key]);
}
const joinDir = (a, b) => (a ? `${a}\\${b}` : b);
function closeButton(label, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "x";
  b.textContent = "×";
  b.setAttribute("aria-label", label);
  b.addEventListener("click", onClick);
  return b;
}
function openFolder(share, dir) {
  // 中のフォルダが隠れないよう、種類・拡張子・「同じ名前があるものだけ」も外す（更新日は残す）
  Object.assign(state, { fshare: share, fdir: dir, same: "", q: "", type: "", ext: "", dup: false });
  syncInputs();
  search();
}
// 更新日の入力欄・切り替えボタン・表の上の帯（フォルダの場所／同じ名前）を今の条件に合わせる
function renderMode() {
  $("range").hidden = state.date !== "range";
  $("dup").setAttribute("aria-pressed", String(state.dup));
  const m = $("mode");
  m.replaceChildren();
  if (state.same) {
    const label = document.createElement("span");
    label.textContent = `「${state.same}」と同じ名前のファイル`;
    m.append(label, closeButton("同じ名前の表示をやめる", () => { state.same = ""; search(); }));
  } else if (state.fshare) {
    const crumbs = document.createElement("nav");
    crumbs.className = "crumbs";
    crumbs.setAttribute("aria-label", "今いる場所");
    const parts = state.fdir ? state.fdir.split("\\") : [];
    const levels = [[state.fshare, ""], ...parts.map((p, i) => [p, parts.slice(0, i + 1).join("\\")])];
    levels.forEach(([label, dir], i) => {
      if (i) crumbs.append(" › ");
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      if (i === levels.length - 1) b.setAttribute("aria-current", "location");
      b.addEventListener("click", () => openFolder(state.fshare, dir));
      crumbs.append(b);
    });
    const sub = document.createElement("label");
    sub.className = "sub";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = state.sub;
    cb.addEventListener("change", () => { state.sub = cb.checked; search(); });
    sub.append(cb, "下の階層も含める");
    m.append(crumbs, sub, closeButton("フォルダの表示をやめる", () => {
      Object.assign(state, { fshare: "", fdir: "", sub: false });
      search();
    }));
  }
  m.hidden = !m.childElementCount;
}

// ---- 検索 ----
function scheduleSearch() { clearTimeout(searchTimer); searchTimer = setTimeout(search, 200); }

async function search() {
  const seq = ++state.seq;
  const qs = queryParams().toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname); // 「戻る」の記録は増やさない
  renderMode();
  let data;
  try {
    const r = await fetch("/api/search?" + qs);
    data = await r.json();
  } catch (e) {
    $("count").textContent = "サーバーに接続できません。";
    return;
  }
  if (seq !== state.seq) return; // 後から出した検索の結果が先に来ていたら、古いほうは捨てる
  state.items = data.items;
  state.gen = data.gen;
  state.total = data.total;
  state.sel = -1;
  $("count").textContent = data.total > data.items.length
    ? `${fmtNum(data.total)}件中 ${fmtNum(data.items.length)}件を表示`
    : `${fmtNum(data.total)}件`;
  $("warn").textContent = data.warning || "";
  renderRows();
  clearPreview();
}

function cell(content, cls) {
  const td = document.createElement("td");
  if (cls) td.className = cls;
  if (typeof content === "string") td.textContent = content; else td.append(content);
  return td;
}
function iconEl(icon) {
  const s = document.createElement("span");
  s.className = `ic ic-${icon}`;
  s.textContent = ICON_TEXT[icon] ?? "";
  return s;
}
function nameCell(it) {
  const s = document.createElement("span");
  s.textContent = it.name;
  if (!it.is_dir && it.same_count >= 2) {
    const b = document.createElement("span");
    b.className = "dup-badge";
    b.textContent = `同名${it.same_count}`;
    s.append(b);
  }
  return s;
}
function renderRows() {
  const frag = document.createDocumentFragment();
  state.items.forEach((it, idx) => {
    const tr = document.createElement("tr");
    tr.dataset.idx = idx;
    tr.title = it.path;
    tr.append(
      cell(iconEl(it.icon), "c-icon"), cell(nameCell(it), "c-name"), cell(it.folder, "c-folder"),
      cell(it.share, "c-share"), cell(fmtDate(it.mtime), "c-date"),
      cell(it.is_dir ? "—" : fmtSize(it.size), "c-size"));
    frag.append(tr);
  });
  $("rows").replaceChildren(frag);
  $("results").querySelector(".table-wrap").scrollTop = 0;
}

function select(idx, delay = 0) {
  if (idx < 0 || idx >= state.items.length) return;
  const rows = $("rows").children;
  if (state.sel >= 0 && rows[state.sel]) rows[state.sel].classList.remove("sel");
  state.sel = idx;
  rows[idx].classList.add("sel");
  rows[idx].scrollIntoView({ block: "nearest" });
  remember(state.q);
  schedulePreview(state.items[idx], delay);
}

// ---- プレビュー ----
function stopMedia() {
  // 表示中の動画・音声・画像・PDF の読み込みを打ち切る（ファイルを開いたままにしない）
  for (const el of $("pv-body").querySelectorAll("video, audio, img, iframe")) {
    if (el.pause) el.pause();
    el.removeAttribute("src");
    if (el.load) el.load();
  }
}
function schedulePreview(it, delay) {
  clearTimeout(pvTimer);
  pvToken++; // 前の読み込みの結果は捨てる
  stopMedia();
  if (!delay) { showPreview(it); return; }
  showHeader(it);
  showMessage("…");
  pvTimer = setTimeout(() => showPreview(it), delay);
}
function clearPreview() {
  clearTimeout(pvTimer);
  stopMedia();
  pvToken++;
  const body = $("pv-body");
  body.className = "pv-msg";
  body.textContent = "ファイルをクリックすると、ここに中身を表示します";
  $("pv-info").replaceChildren();
  $("pv-actions").hidden = true;
}
function showMessage(text) {
  const body = $("pv-body");
  body.className = "pv-msg";
  body.textContent = text;
}
function showInfo(it) {
  const rows = [["名前", it.name], ["場所", it.folder], ["更新日時", fmtDate(it.mtime)],
    ["サイズ", it.is_dir ? "—" : fmtSize(it.size)]];
  const frag = document.createDocumentFragment();
  for (const [k, v] of rows) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    frag.append(dt, dd);
  }
  $("pv-info").replaceChildren(frag);
}

function showHeader(it) {
  showInfo(it);
  $("pv-actions").hidden = false;
  const of = $("open-folder");
  of.hidden = false;
  of.textContent = it.is_dir ? "このフォルダを開く" : "入っているフォルダを開く";
  const sn = $("same-name");
  sn.hidden = !(it.same_count >= 2);
  sn.textContent = `同じ名前のファイルを探す（${it.same_count}件）`;
  const url = `/api/file/${state.gen}/${it.id}`;
  const tab = $("open-tab");
  tab.hidden = !it.preview;
  tab.href = it.preview ? (it.preview === "text" ? `/api/text/${state.gen}/${it.id}?plain=1` : url) : "#";
}
function mediaEl(it, url) {
  let el;
  if (it.preview === "image") {
    el = document.createElement("img");
    el.alt = it.name;
    el.addEventListener("error", () => { if (el.isConnected && el.getAttribute("src")) showMessage("ファイルを開けませんでした。"); });
  } else if (it.preview === "pdf") {
    el = document.createElement("iframe");
    el.title = it.name;
  } else {
    el = document.createElement(it.preview);
    el.controls = true;
    el.preload = "none"; // 再生ボタンを押すまでファイルを読まない
  }
  el.src = url;
  return el;
}

async function showPreview(it) {
  const token = ++pvToken;
  stopMedia();
  const body = $("pv-body");
  body.className = "";
  body.replaceChildren();
  showHeader(it);
  if (!it.preview) {
    showMessage(it.is_dir ? "フォルダはプレビューできません。" : "この種類はプレビューできません。");
    return;
  }
  if (it.preview === "text") {
    let r;
    try { r = await fetch(`/api/text/${state.gen}/${it.id}`); } catch (e) { r = { ok: false, status: 0 }; }
    if (token !== pvToken) return;
    if (!r.ok) { showMessage(statusMessage(r.status)); return; }
    const d = await r.json();
    if (token !== pvToken) return;
    const pre = document.createElement("pre");
    pre.textContent = d.text + (d.truncated ? "\n\n（ここから先は省略しました）" : "");
    body.append(pre);
    return;
  }
  // 画像・PDF・動画・音声は、ファイルを開かずに大きさと有無だけ確かめてから表示する
  let r;
  try { r = await fetch(`/api/check/${state.gen}/${it.id}`); } catch (e) { r = { ok: false, status: 0 }; }
  if (token !== pvToken) return;
  if (!r.ok) { showMessage(statusMessage(r.status)); return; }
  const { size } = await r.json();
  if (token !== pvToken) return;
  const url = `/api/file/${state.gen}/${it.id}`;
  if ((it.preview === "image" || it.preview === "pdf") && size > PREVIEW_AUTO_LIMIT) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "pv-load";
    b.textContent = `大きいファイルです（${fmtSize(size)}）。表示する`;
    b.addEventListener("click", () => {
      if (token !== pvToken) return;
      body.className = "";
      body.replaceChildren(mediaEl(it, url));
    });
    body.className = "pv-msg";
    body.replaceChildren(b);
    return;
  }
  body.append(mediaEl(it, url));
}

// ---- コピー ----
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 1800);
}
async function copyText(text) {
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) { /* 下の方法で試す */ }
  }
  if (!ok) { // http:// では上の方法が使えないので、昔からある方法でコピーする
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.append(ta);
    ta.select();
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
  }
  toast(ok ? "コピーしました" : "コピーできませんでした。パスを選んで Ctrl+C でコピーしてください");
}

// ---- 最近の検索（このブラウザに最新10件を覚える） ----
const HISTORY_KEY = "history";
let hlIndex = -1;
function loadHistory() {
  try { return JSON.parse(localStorage.getItem(HISTORY_KEY)) || []; } catch (e) { return []; }
}
function saveHistory(list) {
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list)); } catch (e) { /* 覚えられなくても検索はできる */ }
}
function remember(q) {
  q = q.trim();
  if (q) saveHistory([q, ...loadHistory().filter((x) => x !== q)].slice(0, 10));
}
function hideHistory() {
  $("history").hidden = true;
  hlIndex = -1;
  $("q").removeAttribute("aria-activedescendant");
}
function showHistory() {
  const list = loadHistory();
  const ul = $("history");
  ul.replaceChildren();
  if ($("q").value || !list.length) { hideHistory(); return; }
  list.forEach((q, i) => {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.id = `history-${i}`;
    const pick = document.createElement("button");
    pick.type = "button";
    pick.className = "h-pick";
    pick.tabIndex = -1;
    pick.textContent = q;
    pick.addEventListener("mousedown", (e) => { e.preventDefault(); useHistory(q); }); // 検索欄からフォーカスを外さない
    const del = document.createElement("button");
    del.type = "button";
    del.className = "h-del";
    del.tabIndex = -1;
    del.textContent = "×";
    del.setAttribute("aria-label", `「${q}」を履歴から消す`);
    del.addEventListener("mousedown", (e) => {
      e.preventDefault();
      saveHistory(loadHistory().filter((x) => x !== q));
      showHistory();
    });
    li.append(pick, del);
    ul.append(li);
  });
  hlIndex = -1;
  ul.hidden = false;
}
function useHistory(q) {
  $("q").value = q;
  state.q = q;
  hideHistory();
  remember(q);
  search();
}
function moveHistory(step) {
  const items = $("history").children;
  if (!items.length) return;
  if (hlIndex >= 0) items[hlIndex].classList.remove("hl");
  hlIndex = (hlIndex + step + items.length) % items.length;
  items[hlIndex].classList.add("hl");
  $("q").setAttribute("aria-activedescendant", items[hlIndex].id);
}

// ---- 絞り込みボタン・並べ替え ----
function makeChips(el, list, key) {
  el.replaceChildren();
  for (const o of list) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = o.label;
    b.dataset.value = o.value;
    b.classList.toggle("on", state[key] === o.value);
    b.addEventListener("click", () => {
      state[key] = o.value;
      for (const c of el.children) c.classList.toggle("on", c === b);
      search();
    });
    el.append(b);
  }
}
function markSort() {
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.classList.toggle("asc", th.dataset.sort === state.sort && !state.desc);
    th.classList.toggle("desc", th.dataset.sort === state.sort && state.desc);
  });
}

// ---- 画面下の帯 ----
function scheduleStatus(ms) { clearTimeout(statusTimer); statusTimer = setTimeout(loadStatus, ms); }
async function loadStatus(first) {
  let s;
  try { s = await (await fetch("/api/status")).json(); }
  catch (e) { $("status").textContent = "サーバーに接続できません。"; scheduleStatus(10000); return; }
  if (first === true) {
    makeChips($("types"), [{ value: "", label: "すべて" }, ...s.types.map((t) => ({ value: t.key, label: t.label }))], "type");
    makeChips($("shares"), [{ value: "", label: "すべて" }, ...s.shares.map((n) => ({ value: n, label: n }))], "share");
    // URL に設定に無い種類・共有名があれば「すべて」に戻す（サーバー側の扱いと画面の表示をそろえる）
    let fixed = false;
    if (state.type && !s.types.some((t) => t.key === state.type)) { state.type = ""; fixed = true; }
    if (state.share && !s.shares.includes(state.share)) { state.share = ""; fixed = true; }
    if (state.fshare && !s.shares.includes(state.fshare)) {
      Object.assign(state, { fshare: "", fdir: "", sub: false });
      fixed = true;
    }
    if (fixed) { syncInputs(); search(); }
  }
  const parts = [];
  if (s.notice) parts.push(s.notice);
  parts.push(s.built_at ? `最終更新：${fmtDate(Date.parse(s.built_at) / 1000)}（${fmtNum(s.count)}件）` : "一覧はまだありません");
  if (s.running) parts.push(`作り直し中…（${fmtNum(s.progress)}件読み込み済み）`);
  for (const n of s.failed_shares) parts.push(`${n}：読めませんでした（前回分を表示中）`);
  if (s.skipped_count) parts.push(`読めなかったフォルダ・ファイル ${fmtNum(s.skipped_count)}件`);
  if (s.last_error) parts.push("前回の作り直しに失敗しました（記録は logs フォルダ）");
  $("status").textContent = parts.join("　／　");
  $("reindex").disabled = s.running;
  $("reindex").hidden = !s.can_reindex;
  $("auto-note").hidden = !!s.can_reindex;
  $("auto-note").textContent = `一覧は毎晩 ${s.reindex_time} に自動で作り直します`;
  if (lastBuilt !== undefined && s.built_at !== lastBuilt) search(); // 一覧が新しくなったら検索し直す
  lastBuilt = s.built_at;
  scheduleStatus(s.running ? 3000 : 60000);
}

// ---- 操作のつなぎ込み ----
for (const [id, key] of [["q", "q"], ["ext", "ext"]]) {
  $(id).addEventListener("input", (e) => {
    if (e.isComposing) return; // 日本語の変換中は検索しない
    state[key] = $(id).value;
    scheduleSearch();
  });
  $(id).addEventListener("compositionend", () => { state[key] = $(id).value; scheduleSearch(); });
}
$("q").addEventListener("focus", showHistory);
$("q").addEventListener("click", showHistory);
$("q").addEventListener("blur", hideHistory);
$("q").addEventListener("input", () => { if ($("q").value) hideHistory(); else showHistory(); });
$("q").addEventListener("keydown", (e) => {
  if (e.isComposing) return; // 日本語の変換中は何もしない
  const open = !$("history").hidden;
  if (open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    e.stopPropagation(); // ふだんの↑↓（結果の行を移る）を働かせない
    moveHistory(e.key === "ArrowDown" ? 1 : -1);
    return;
  }
  if (open && e.key === "Escape") { hideHistory(); return; }
  if (e.key === "Enter") {
    if (open && hlIndex >= 0) { e.preventDefault(); useHistory(loadHistory()[hlIndex]); return; }
    remember($("q").value);
  }
});
$("rows").addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (tr) select(Number(tr.dataset.idx));
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  if (e.target.matches && e.target.matches('input[type="date"]')) return; // 日付欄では↑↓で日付を変える
  if (!state.items.length) return;
  e.preventDefault();
  const next = state.sel < 0 ? 0 : state.sel + (e.key === "ArrowDown" ? 1 : -1);
  select(Math.min(state.items.length - 1, Math.max(0, next)), PREVIEW_DELAY);
});
document.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
  if (state.sort === th.dataset.sort) state.desc = !state.desc;
  else { state.sort = th.dataset.sort; state.desc = false; }
  markSort();
  search();
}));
$("copy-path").addEventListener("click", () => { if (state.sel >= 0) copyText(state.items[state.sel].path); });
$("copy-folder").addEventListener("click", () => { if (state.sel >= 0) copyText(state.items[state.sel].folder); });
$("open-folder").addEventListener("click", () => {
  const it = state.items[state.sel];
  if (it) openFolder(it.share, it.is_dir ? joinDir(it.rel_dir, it.name) : it.rel_dir);
});
$("same-name").addEventListener("click", () => {
  const it = state.items[state.sel];
  if (!it) return;
  Object.assign(state, { same: it.name, q: "", ext: "", type: "", share: "", date: "", from: "", to: "",
    dup: false, fshare: "", fdir: "", sub: false });
  syncInputs();
  search();
});
$("rows").addEventListener("dblclick", (e) => {
  const tr = e.target.closest("tr");
  const it = tr && state.items[Number(tr.dataset.idx)];
  if (it && it.is_dir) openFolder(it.share, joinDir(it.rel_dir, it.name));
});
$("dup").addEventListener("click", () => { state.dup = !state.dup; search(); });
for (const id of ["from", "to"]) $(id).addEventListener("change", () => { state[id] = $(id).value; search(); });
$("copy-url").addEventListener("click", () => copyText(location.href));
$("export").addEventListener("click", () => {
  if (state.total > EXPORT_LIMIT) toast("上位10万件だけを書き出します");
  location.href = "/api/export.csv?" + queryParams();
});
$("reindex").addEventListener("click", async () => {
  if (!confirm("一覧の作り直しを始めますか？\n共有フォルダ全体を読むので、終わるまでファイルサーバに負担がかかります。急ぎでなければ、夜中の自動の作り直しを待ってください。")) return;
  $("reindex").disabled = true;
  try {
    const r = await fetch("/api/reindex", { method: "POST", headers: { "X-File-Search": "1" } });
    if (r.status === 403) toast("一覧の作り直しは、サーバPCの画面（localhost）からだけ行えます");
    else toast((await r.json()).started ? "一覧の作り直しを始めました" : "すでに作り直し中です");
  } catch (e) { toast("サーバーに接続できません"); }
  loadStatus();
});

// ---- 明るさ（ライト／ダーク）。選んだものはこのブラウザに覚えさせる ----
function applyTheme(theme) {
  if (theme === "dark") document.documentElement.dataset.theme = "dark";
  else delete document.documentElement.dataset.theme;
  document.querySelectorAll(".theme button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.theme === theme)));
}
document.querySelectorAll(".theme button").forEach((b) => b.addEventListener("click", () => {
  applyTheme(b.dataset.theme);
  try { localStorage.setItem("theme", b.dataset.theme); } catch (e) { /* 覚えられなくても切り替えはできる */ }
}));
applyTheme(document.documentElement.dataset.theme === "dark" ? "dark" : "light");

readUrl(); // 共有された URL の条件から始める（loadStatus で作る絞り込みボタンにも反映される）
makeChips($("dates"), DATE_CHOICES, "date");
syncInputs();
markSort();
loadStatus(true);
search();
