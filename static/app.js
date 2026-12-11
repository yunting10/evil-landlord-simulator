// 惡房東模擬器：主頁前端（原生 JS，不用框架）。只負責顯示與送出動作，遊戲規則都在後端。
"use strict";

const $ = (id) => document.getElementById(id);
let busy = false;
let view = null;   // 最近一次的公開狀態
let sceneTab = "room";
const shownLayers = new Set();   // 已經出現過的狀態圖層（新出現的才播放淡入）
const OVERLAY_DIR = "/static/scenes/a/overlays/";
const soundOpenUntil = new Map();   // 聲音氣泡 id → 文字展開到什麼時候（新聽到的展開幾秒後縮成小圖示）
let unheardSound = false;           // 在別的分頁時聽到聲音：房間分頁加上提示
const SOUND_OPEN_MS = 7000;
const SHARE_MARK = "分享物件：";
const CHAT_MARK = "對話截圖：";

// ---------- API ----------
async function api(method, path, body) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const res = await fetch(path, options);
  let data = {};
  try { data = await res.json(); } catch (e) { /* 非 JSON 回應 */ }
  return { ok: res.ok, data };
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;   // 一律當純文字，不插入 HTML
  return node;
}

// 簡單線條圖示（取代 emoji）：每個圖示是幾條 SVG 路徑，用 currentColor 跟著文字顏色
const ICONS = {
  house: ["M3 11l9-7 9 7", "M5 9.5V20h14V9.5", "M10 20v-5h4v5"],
  person: ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"],
  pin: ["M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z", "M12 12.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4z"],
  clock: ["M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z", "M12 7v5l3.2 2"],
  sun: ["M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"],
  rain: ["M7 15.5a4 4 0 0 1-.4-8A6 6 0 0 1 17.8 9 3.3 3.3 0 0 1 17.5 15.5z", "M8.5 18.5l-1 2.5M12.5 18.5l-1 2.5M16.5 18.5l-1 2.5"],
  share: ["M12 15V3.5", "M7.5 8l4.5-4.5L16.5 8", "M5 12.5V20h14v-7.5"],
};
function icon(name, className = "ico") {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", className);
  svg.setAttribute("aria-hidden", "true");
  (ICONS[name] || []).forEach((d) => {
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", d);
    svg.appendChild(p);
  });
  return svg;
}
// HTML 裡的 <span data-icon="house"></span> 換成圖示
document.querySelectorAll("[data-icon]").forEach((node) => node.replaceChildren(icon(node.dataset.icon)));

// ---------- 對話 ----------
// 傳給學長姐的物件小卡（像貼連結的預覽）或和房東的對話截圖；第一行是卡片，最後一行是提問
function sharedBubble(text) {
  const lines = text.split("\n");
  const ask = lines.pop();
  const box = el("div", "bubble shared");
  const card = el("div", "share-card");
  if (text.startsWith(SHARE_MARK)) {
    const [title, ...facts] = lines[0].slice(SHARE_MARK.length).split("；");
    card.append(el("div", "share-card-kicker", "分享物件"), el("div", "share-card-title", title),
                el("div", "share-card-facts", facts.join("・")));
  } else {
    card.classList.add("chat-shot");
    card.appendChild(el("div", "share-card-kicker", "和房東的對話（截圖）"));
    lines[0] = lines[0].slice(CHAT_MARK.length);
    lines.forEach((line) => {
      const mine = line.startsWith("我：");
      card.appendChild(el("div", "shot-line " + (mine ? "mine" : "theirs"), line.replace(/^(我|房東)：/, "")));
    });
  }
  box.append(card, el("div", "shared-ask", ask));
  return box;
}
function bubble(container, msg, who) {
  if (msg.role === "observe") {
    const row = el("div", "msg observe");
    const heard = msg.text.startsWith("突然聽到") || msg.text.startsWith("安靜待一分鐘");
    row.appendChild(el("div", "bubble", msg.text));
    container.appendChild(row);
    return;
  }
  const row = el("div", "msg " + (msg.role === "user" ? "me" : who));
  if (msg.role === "user" && (msg.text.startsWith(SHARE_MARK) || msg.text.startsWith(CHAT_MARK))) {
    row.appendChild(sharedBubble(msg.text));   // 分享的物件小卡或對話截圖，下面接一句有禮貌的提問
    container.appendChild(row);
    return;
  }
  row.appendChild(el("div", "bubble", msg.text));
  container.appendChild(row);
}

function renderChat(container, messages, who) {
  container.replaceChildren();
  messages.forEach((m) => bubble(container, m, who));
  container.scrollTop = container.scrollHeight;
}

function typing(container, text) {
  const row = el("div", "msg typing", text);
  container.appendChild(row);
  container.scrollTop = container.scrollHeight;
  return row;
}

// ---------- 物件卡 ----------
function renderListing(l, houseNo) {
  $("listing-no").textContent = `第 ${houseNo} 間`;
  $("listing-title").textContent = l.title;
  $("listing-area").replaceChildren(icon("pin"), document.createTextNode(l.area));
  $("listing-rent").textContent = l.rent.toLocaleString("zh-TW");
  $("listing-deposit").textContent = l.deposit;
  $("listing-kind").textContent = l.kind;
  $("listing-size").textContent = l.size;
  $("listing-floor").textContent = l.floor;
  $("listing-type").textContent = l.type;
  $("listing-equipment").textContent = l.equipment.join("、");
  $("listing-includes").textContent = l.includes.join("、") || "—";
  $("listing-extras").textContent = l.extras.join("、") || "—";
  const tags = $("listing-tags");
  tags.replaceChildren(...l.tags.map((t) => el("li", "", t)));
  $("topbar-house").textContent = `第 ${houseNo} 間・${l.name}・${l.rent.toLocaleString("zh-TW")} 元`;
  $("chat-sub").textContent = l.name;
}

function renderPrev(last) {
  const card = $("prev-card");
  if (!last) { card.hidden = true; return; }
  const text = el("span", "", `上一間（第 ${last.house_no} 間・${last.name}）：${last.summary}`);
  const link = el("a", "", "看完整報告 →");
  link.href = "#report";
  card.replaceChildren(text, link);
  card.hidden = false;
}

// ---------- 看屋 ----------
function renderSlots(v) {
  const box = $("slot-cards");
  box.replaceChildren();
  v.slots.forEach((label, index) => {
    const card = el("button", "slot-card");
    card.type = "button";
    const rainy = label.includes("雨");
    const [when, weather] = label.replace("）", "").split("（");   // 「週三傍晚 6:30（晴）」→ 時間、天氣
    const text = el("span", "slot-text");
    text.append(el("strong", "", when), el("span", "slot-weather", weather || ""));
    card.append(icon(rainy ? "rain" : "sun", "ico slot-icon"), text);
    card.addEventListener("click", () => act("/api/game/slot", { index }, {}));
    box.appendChild(card);
  });
}

// 動作的提示文字：可以做「名稱・N 分」；做過「已看過」；時間不夠「時間不夠（需要 N 分）」
function actionHint(a) {
  if (a.done) return `${a.label}・已看過`;
  if (!a.available) return `${a.label}・時間不夠（需要 ${a.minutes} 分）`;
  return `${a.label}・${a.minutes} 分`;
}

function observe(a) {
  if (a && a.available && !busy) act("/api/game/observe", { action: a.id }, {});
}

// 場景上方工具列的短名稱（完整名稱放在 title 與 aria-label）
const SHORT = { listen: "安靜聽聲音", read_contract: "看合約範本", electric_bill: "看電費單" };

// 動作按鈕（場景上方的工具列、手機的「這裡可以看」、街景的下樓按鈕共用）
function actionButton(a, className, short) {
  const name = short && SHORT[a.id] ? SHORT[a.id] : a.label;
  const text = a.done ? `${name}・已看過` : !a.available ? `${name}・時間不夠` : `${name}・${a.minutes} 分`;
  const b = el("button", className + (a.done ? " done" : ""), text);
  b.type = "button";
  b.title = actionHint(a);
  b.setAttribute("aria-label", actionHint(a));
  b.setAttribute("aria-disabled", String(!a.available));
  b.addEventListener("click", () => observe(a));
  return b;
}

function renderNotebook(v) {
  document.querySelectorAll("[data-notebook]").forEach((list) => {
    list.replaceChildren(...v.notebook.map((n) => el("li", "", n)));
    if (!v.notebook.length) list.appendChild(el("li", "empty", "還沒有記下任何東西。"));
  });
}

function renderScene(scene, v) {
  $("scene").hidden = !scene;
  if (!scene) { sceneTab = "room"; shownLayers.clear(); return; }
  const actions = {};
  v.actions.forEach((a) => { actions[a.id] = a; });
  const viewing = v.phase === "viewing";
  const tabs = $("scene-tabs");
  tabs.replaceChildren(...scene.tabs.map((t) => {
    const b = el("button", "scene-tab" + (t.id === sceneTab ? " active" : ""), t.label);
    b.type = "button";
    b.dataset.tab = t.id;
    b.setAttribute("role", "tab");
    b.setAttribute("aria-selected", String(t.id === sceneTab));
    b.addEventListener("click", () => { sceneTab = t.id; renderScene(scene, v); });
    return b;
  }));
  const src = scene.images[sceneTab];
  const label = scene.tabs.find((t) => t.id === sceneTab).label;
  $("scene-img").hidden = !src;
  $("scene-empty").hidden = Boolean(src);
  if (src && $("scene-img").getAttribute("src") !== src) $("scene-img").src = src;
  $("scene-img").alt = `看屋場景：${label}（示意圖）`;

  // 狀態圖層：只有做過的動作才會有（後端決定），疊在固定錨點上
  const layers = (scene.overlays || []).filter((o) => o.scene === sceneTab && o.layer !== "clean" && src);
  $("overlays").replaceChildren(...layers.map((o) => {
    const img = el("img", "overlay");
    const id = `${o.action}:${o.layer}:${o.x}:${o.y}`;
    if (!shownLayers.has(id)) { img.classList.add("fresh"); shownLayers.add(id); }
    img.src = OVERLAY_DIR + o.layer + ".svg";
    img.alt = "";
    Object.assign(img.style, { left: `${o.x}%`, top: `${o.y}%`, width: `${o.w}%`, height: `${o.h}%` });
    return img;
  }));
  // 時段與天氣效果（公開資訊）：傍晚轉暗、早上偏暖、雨天窗外有雨絲
  const t = scene.time || {};
  const tod = $("tod");
  tod.className = "tod" + (src ? ` period-${t.period} tab-${sceneTab}` : "") + (src && t.rain ? " rain" : "");
  const w = t.window;
  if (w) Object.assign($("tod-window").style, { left: `${w.x}%`, top: `${w.y}%`, width: `${w.w}%`, height: `${w.h}%` });

  // 熱區：平常看不到，滑鼠移上去（或用 Tab 選到）才顯示框線與文字
  const spots = viewing && src ? scene.hotspots.filter((h) => h.scene === sceneTab && actions[h.id]) : [];   // 街景沒下樓前沒有圖，也沒有熱區
  $("hotspots").replaceChildren(...spots.map((h) => {
    const a = actions[h.id];
    const b = el("button", "hotspot" + (a.done ? " done" : "") + (a.available ? "" : " unavailable"));
    b.type = "button";
    Object.assign(b.style, { left: `${h.x}%`, top: `${h.y}%`, width: `${h.w}%`, height: `${h.h}%` });
    b.setAttribute("aria-label", actionHint(a));
    b.setAttribute("aria-disabled", String(!a.available));
    b.appendChild(el("span", "hotspot-label", actionHint(a)));
    if (h.y > 70) b.classList.add("label-above");
    b.addEventListener("click", () => observe(a));
    return b;
  }));
  renderSounds(scene);
  // 不綁在圖上的動作：聽聲音、看文件（場景上方）
  const tools = viewing ? scene.tools.filter((id) => actions[id]).map((id) => actions[id]) : [];
  $("scene-tools").replaceChildren(...tools.map((a) => actionButton(a, "tool-btn", true)));
  // 街景：還沒下樓時，在畫面中放下樓按鈕
  const down = actions[scene.downstairs_action];
  $("downstairs").replaceChildren(...(viewing && down && !src ? [actionButton(down, "tool-btn")] : []));
  if (!src && !viewing) $("downstairs").replaceChildren(el("span", "", "看屋已經結束了。"));
  // 觸控裝置沒有滑鼠移上去：在場景下方列出這個分頁可以看的地方（CSS 用 hover: none 決定要不要顯示）
  $("scene-touch").replaceChildren(...spots.map((h) => actionButton(actions[h.id], "touch-btn")));
  $("scene-hint").hidden = !viewing || !spots.length;
}

// 聲音示意（規格 §5，不播放音效）：在聲音來源處顯示聲波與一句話；都在房間場景
function renderSounds(scene) {
  const sounds = scene.sounds || [];
  const now = Date.now();
  sounds.forEach((s) => {
    if (!soundOpenUntil.has(s.id)) {
      soundOpenUntil.set(s.id, now + SOUND_OPEN_MS);
      if (sceneTab !== "room") unheardSound = true;
    }
  });
  if (sceneTab === "room") unheardSound = false;
  const roomTab = document.querySelector('.scene-tab[data-tab="room"]');
  if (roomTab) roomTab.classList.toggle("has-sound", unheardSound);
  const shown = sceneTab === "room" && scene.images.room ? sounds : [];
  $("sounds").replaceChildren(...shown.map((s) => {
    const b = el("button", "sound " + s.source);
    b.type = "button";
    Object.assign(b.style, { left: `${s.x}%`, top: `${s.y}%` });
    if (s.x > 60) b.classList.add("text-left");
    if (s.y < 20) b.classList.add("text-below");
    const waves = el("span", "waves");
    for (let i = 0; i < 3; i += 1) waves.appendChild(el("i"));
    b.append(waves, el("span", "sound-text", s.text));
    b.setAttribute("aria-label", "聲音：" + s.text);
    const left = soundOpenUntil.get(s.id) - now;
    if (left > 0) {
      b.classList.add("open");
      setTimeout(() => b.classList.remove("open"), left);
    }
    return b;
  }));
}

// 看屋中切換成全畫面：場景在左，側欄用分頁切換房東／學長姐／筆記
function setSide(id) {
  document.querySelectorAll(".side-tab").forEach((t) => t.classList.toggle("active", t.dataset.side === id));
  ["pane-landlord", "pane-senior", "pane-listing"].forEach((p) => $(p).classList.toggle("side-active", p === id));
}

function setViewingScreen(on) {
  if (on && !document.body.classList.contains("viewing")) setSide("pane-landlord");
  document.body.classList.toggle("viewing", on);
}

function renderViewing(v, finished) {
  const phase = finished ? "settled" : v.phase;
  setViewingScreen(phase === "viewing");
  const onSite = phase === "viewing" || phase === "deciding";
  $("view-bar").hidden = !onSite;
  if (onSite) {
    const left = v.time_left;
    $("view-slot").replaceChildren(icon("clock"), document.createTextNode(v.slot));
    $("view-time").textContent = phase === "viewing" ? `剩 ${left} / ${v.time_total} 分鐘` : "看屋結束";
    $("timebar-fill").style.width = `${Math.max(0, (left / v.time_total) * 100)}%`;
    $("timebar").classList.toggle("low", left <= 5);
    $("timebar").setAttribute("aria-valuenow", String(left));
  }
  $("slots").hidden = phase !== "scheduling";
  if (phase === "scheduling") renderSlots(v);
  const viewing = phase === "viewing";
  $("view-panel").hidden = !viewing && phase !== "deciding";
  $("tab-listing").textContent = viewing ? "筆記" : "物件";
  renderNotebook(v);
  renderScene(viewing ? v.scene : null, v);
  $("decide").hidden = phase !== "deciding";
  $("schedule").hidden = phase !== "listing";
  $("end-viewing").hidden = !viewing;
  $("decline").hidden = phase === "deciding";
}

// ---------- 封面：新的一輪才顯示（重新整理到一半的遊戲不會再跳出來） ----------
let coverDone = false;
function isFreshRound(data) {
  const phase = data.viewing ? data.viewing.phase : "listing";
  return data.house_no === 1 && !data.settled_count && phase === "listing" && !data.chat.some((b) => b.role === "user");
}
function render(data) {
  view = data;
  renderListing(data.listing, data.house_no);
  renderChat($("chat"), data.chat, "landlord");
  renderChat($("senior-chat"), data.senior, "senior");
  renderSeniorQuick(data.senior_quick || []);
  renderPrev(data.finished ? null : data.last_settled);
  renderViewing(data.viewing, data.finished);
  $("ended").hidden = !data.finished;
  $("mode").textContent = `目前模式：${data.mode}`;
  $("demo-badge").hidden = !data.demo;
  $("cover").hidden = coverDone || !isFreshRound(data);
  setStatus(data.error || data.status || "");
  setBusy(false);
}

function setStatus(text) {
  $("status").textContent = text;
}

function setBusy(on) {
  busy = on;
  const ended = view ? view.finished : false;
  ["send", "decline", "input", "senior-send", "senior-input", "schedule", "end-viewing", "accept", "decline-decide"]
    .forEach((id) => { $(id).disabled = on || ended; });
  $("share-listing").disabled = on || ended;
  document.querySelectorAll(".quick-btn").forEach((b) => { b.disabled = on || ended; });
  $("restart").disabled = on;
  document.querySelectorAll(".slot-card").forEach((b) => { b.disabled = on; });
  document.querySelectorAll(".hotspot, .tool-btn, .touch-btn").forEach((b) => { b.classList.toggle("busy", on); });
}

// ---------- 動作 ----------
async function act(path, body, opts) {
  if (busy) return;
  const { input, pane, typingText } = opts || {};
  setBusy(true);
  const hint = pane && typingText ? typing(pane, typingText) : null;
  try {
    const { ok, data } = await api("POST", path, body);
    if (hint) hint.remove();
    if (data && data.listing) render(data);
    else { setStatus((data && data.error) || "連線發生問題，請再試一次。"); setBusy(false); }
    if (ok && input) { input.value = ""; autosize(input); }
  } catch (e) {
    if (hint) hint.remove();
    setStatus("連不到伺服器，請確認 python web.py 還在執行。");
    setBusy(false);
  }
}

function sendLandlord() {
  const input = $("input");
  act("/api/game/message", { text: input.value }, { input, pane: $("chat"), typingText: "房東輸入中…" });
}

function sendSenior() {
  const input = $("senior-input");
  act("/api/senior", { text: input.value }, { input, pane: $("senior-chat"), typingText: "學長姐輸入中…" });
}

// ---------- 學長姐：快速提問與分享物件卡 ----------
function showSenior() {
  if (document.body.classList.contains("viewing")) setSide("pane-senior");
  const tab = document.querySelector('.tab[data-pane="pane-senior"]');
  if (tab && tab.offsetParent) tab.click();                    // 手機：切到學長姐分頁
  if ($("layout").classList.contains("senior-collapsed")) $("collapse").click();
}

function askSenior(kind) {
  showSenior();
  act("/api/senior/quick", { kind }, { pane: $("senior-chat"), typingText: "學長姐輸入中…" });
}

function renderSeniorQuick(options) {
  $("senior-quick").replaceChildren(...options.map((o) => {
    const b = el("button", "quick-btn", o.label);
    b.type = "button";
    b.disabled = busy || (view && view.finished);
    b.addEventListener("click", () => askSenior(o.id));
    return b;
  }));
}

function declineHouse() {
  const input = $("input");
  act("/api/game/decline", { text: input.value }, { input });
}

function autosize(node) {
  node.style.height = "auto";
  node.style.height = Math.min(node.scrollHeight, 120) + "px";
}

// Enter 送出、Shift+Enter 換行；中文輸入法選字中（isComposing）不送出
function bindEnter(node, fn) {
  node.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      fn();
    }
  });
  node.addEventListener("input", () => autosize(node));
}

$("composer").addEventListener("submit", (e) => { e.preventDefault(); sendLandlord(); });
$("senior-composer").addEventListener("submit", (e) => { e.preventDefault(); sendSenior(); });
bindEnter($("input"), sendLandlord);
bindEnter($("senior-input"), sendSenior);

$("schedule").addEventListener("click", () => act("/api/game/schedule", undefined, {}));
$("end-viewing").addEventListener("click", () => {
  if (confirm("確定看完了嗎？看屋只能一次，結束後就不能再做觀察動作了。")) act("/api/game/end-viewing", undefined, {});
});
$("decline").addEventListener("click", declineHouse);
$("decline-decide").addEventListener("click", declineHouse);
$("accept").addEventListener("click", () => {
  if (confirm("確定要租這間嗎？決定後這間就會結算。")) {
    const input = $("input");
    act("/api/game/accept", { text: input.value }, { input });
  }
});
$("restart").addEventListener("click", () => {
  if (confirm("重新開始會清除這一輪的所有紀錄（包含報告），確定嗎？")) {
    coverDone = false;   // 重新開始回到封面
    act("/api/game/new", undefined, { input: $("input") });
    $("senior-input").value = "";
  }
});

document.querySelectorAll(".side-tab").forEach((tab) => {
  tab.addEventListener("click", () => setSide(tab.dataset.side));
});

// ---------- 看屋報告：頁內切換（網址 #report），可用「← 回到看屋」或瀏覽器上一頁返回 ----------
let reportFromApp = false;
function route() {
  const report = location.hash === "#report";
  document.body.classList.toggle("show-report", report);
  ["tabs", "layout"].forEach((id) => { $(id).hidden = report; });
  $("report-view").hidden = !report;
  $("report-link").hidden = report;
  $("report-back").hidden = !report;
  if (report) {
    window.scrollTo(0, 0);
    window.loadReport().catch(() => setStatus("讀不到報告，請確認 python web.py 還在執行。"));
  }
}
function backToGame(e) {
  e.preventDefault();
  if (reportFromApp) history.back();
  else location.hash = "";
}
document.querySelectorAll("#report-back, [data-back]").forEach((a) => a.addEventListener("click", backToGame));
$("report-link").addEventListener("click", () => { reportFromApp = true; });
window.addEventListener("hashchange", () => {
  if (location.hash !== "#report") reportFromApp = false;
  route();
});
document.addEventListener("click", (e) => {      // 小卡與結算後的「看報告」連結
  const a = e.target.closest('a[href="#report"]');
  if (a) reportFromApp = true;
});
route();

$("share-listing").addEventListener("click", () => askSenior("share"));
$("cover-start").addEventListener("click", () => {
  coverDone = true;
  $("cover").hidden = true;
  $("input").focus();
});

// 學長姐面板收合（桌機）
$("collapse").addEventListener("click", () => {
  const collapsed = $("layout").classList.toggle("senior-collapsed");
  $("collapse").setAttribute("aria-expanded", String(!collapsed));
  $("collapse").textContent = collapsed ? "⟨" : "⟩";
});

// 手機分頁切換
document.querySelectorAll(".tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
    document.querySelectorAll(".pane").forEach((p) => p.classList.toggle("active", p.id === tab.dataset.pane));
  });
});

// 進站：取得（或建立）這個瀏覽器的遊戲
(async () => {
  try {
    let { data } = await api("GET", "/api/game/state");
    // 網址 ?demo=1 開啟、?demo=0 關閉示範模式；和目前模式不同時才重新開一局（重新整理不會洗掉進度）
    const want = new URLSearchParams(location.search).get("demo");
    if ((want === "1" || want === "0") && (want === "1") !== Boolean(data.demo)) {
      ({ data } = await api("POST", "/api/game/new", { demo: want === "1" }));
    }
    render(data);
  } catch (e) {
    setStatus("連不到伺服器，請確認 python web.py 還在執行。");
  }
})();
