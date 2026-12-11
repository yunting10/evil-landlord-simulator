// 惡房東模擬器：看屋報告（頁內切換顯示，原生 JS）。資料由後端 scoring.report_data 產生，這裡只負責排版；一律用 textContent。
(() => {
"use strict";

const DECISIONS = { accept: "決定租", decline: "婉拒", none: "沒做決定" };

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function section(title) {
  const box = el("div", "report-section");
  box.appendChild(el("h3", "", title));
  return box;
}

function riskItem(item) {
  const li = el("li", "risk-item " + (item.kind === "risk" ? "is-risk" : "is-ok"));
  const head = el("div", "risk-head");
  head.append(el("span", "risk-mark " + (item.kind === "risk" ? "is-risk" : "is-ok"), item.kind === "risk" ? "有問題" : "沒問題"),
              el("strong", "", item.name),
              el("span", "risk-points", `${item.points}/3`));
  const checks = el("div", "risk-checks");
  Object.entries(item.checks).forEach(([name, ok]) => {
    if (!ok && item.covered.includes(name)) {
      checks.appendChild(el("span", "check covered", `${name} ✓（已由實際確認涵蓋）`));
    } else {
      checks.appendChild(el("span", "check " + (ok ? "yes" : "no"), `${name} ${ok ? "✓" : "✗"}`));
    }
  });
  li.append(head, checks, el("div", "risk-verdict", `判定：${item.verdict}`));
  item.clues.forEach((c) => li.appendChild(el("div", "risk-clue", `你看到：${c}`)));
  li.appendChild(el("div", "risk-truth", `這次的真相：${item.truth}`));
  item.rules.forEach((r) => li.appendChild(el("div", "risk-rule", `相關規定：${r}`)));
  return li;
}

function houseCard(h, open) {
  const card = el("details", "report-card");
  card.open = open;
  const summary = el("summary");
  summary.append(el("span", "", `第 ${h.house_no} 間｜${h.building}`),
                 el("span", "pill decision-" + h.decision, DECISIONS[h.decision] || ""),
                 el("span", "pill", `${h.score} 分・${h.grade}`));
  const body = el("div", "report-body");

  const review = el("div", "review tone-" + h.review.tone, h.review.text);
  const meta = el("p", "report-meta",
    `房東：${h.persona}｜看屋時段：${h.slot || "沒有去現場看"}｜提問 ${h.questions} 次｜` +
    `觀察 ${h.observed} 個地方｜問學長姐 ${h.help_count} 次｜得分 ${h.points}/${h.total}`);
  body.append(review, meta, el("p", "report-scope" + (h.score === 100 ? " perfect" : ""), h.scope_note));
  if (h.price) {
    body.appendChild(el("p", "report-price", `價格：${h.price.text}`));
    if (h.price.note) body.appendChild(el("p", "report-price-note", h.price.note));
  }

  const items = section("逐項結果（每類 3 分：問到／追問／實際確認）");
  const list = el("ul", "risk-list");
  h.items.forEach((item) => list.appendChild(riskItem(item)));
  items.appendChild(list);
  body.appendChild(items);

  if (h.herrings.length) {
    const box = section("看起來可疑、其實沒事的地方");
    const ul = el("ul");
    h.herrings.forEach((x) => ul.appendChild(el("li", "", `${x.text}（${x.note}）`)));
    box.appendChild(ul);
    body.appendChild(box);
  }
  if (h.tips.length) {
    const box = section("下次可以注意");
    const ul = el("ul");
    h.tips.forEach((x) => ul.appendChild(el("li", "", `${x.name}：${x.tip}`)));
    box.appendChild(ul);
    body.appendChild(box);
  }
  body.appendChild(el("p", "report-note", "「有問題」＝這次真的有問題的項目，「沒問題」＝這次其實沒問題的項目。" + h.disclaimer));
  if (h.wiki_note) body.appendChild(el("p", "report-note", h.wiki_note));
  card.append(summary, body);
  return card;
}

async function loadReport() {
  const res = await fetch("/api/report");
  const data = await res.json();
  const houses = data.houses || [];
  document.getElementById("report-empty").hidden = houses.length > 0;
  document.getElementById("report-summary").textContent = houses.length ? `（這一輪看了 ${houses.length} 間）` : "";
  const feedback = data.feedback || [];
  document.getElementById("feedback").hidden = !feedback.length;
  document.getElementById("feedback-list").replaceChildren(...feedback.map((line) => el("li", "", line)));
  const box = document.getElementById("report-houses");
  box.replaceChildren(...houses.map((h, i) => houseCard(h, i === houses.length - 1)));   // 預設展開最新一間
}

window.loadReport = loadReport;
})();
