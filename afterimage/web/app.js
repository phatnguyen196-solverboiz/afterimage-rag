"use strict";

const byId = (id) => document.getElementById(id);
const nav = byId("scenarios");
const notice = byId("notice");
const report = byId("report");
let request = 0;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

async function getJSON(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error("The local server could not complete the request.");
  return response.json();
}

function metric(label, value, total, detail) {
  const block = element("div", "metric");
  const bar = element("progress");
  bar.max = Math.max(total, 1);
  bar.value = value;
  bar.setAttribute("aria-label", label);
  block.append(
    element("span", "metric-name", label),
    element("strong", "", `${value} / ${total}`),
    bar,
    element("span", "metric-detail", detail),
  );
  return block;
}

function version(label, text, source, retrieved) {
  const block = element("div", "version");
  block.append(element("span", "version-label", label), element("p", "", text));
  if (source) {
    const revision = element("code", "", `${source.id} · ${source.revision.slice(0, 10)}`);
    revision.title = source.revision;
    block.append(revision);
  }
  if (retrieved?.length) {
    const ranks = retrieved.map(({ id, score }) => `${id} (${score})`).join(", ");
    block.append(element("p", "evidence", `Retrieval: ${ranks}`));
  }
  return block;
}

function revisions(changes) {
  const blocks = changes.map(({ id, operation, before, after }) => {
    const block = element("article", "revision-list");
    const versions = element("div", "versions");
    versions.append(
      version("Before", before?.excerpt ?? "Section absent.", before),
      version("After", after?.excerpt ?? "Section absent.", after),
    );
    block.append(element("h4", "revision-name", `${before?.title ?? after?.title ?? id} · ${operation}`), versions);
    return block;
  });
  byId("source-changes").replaceChildren(...blocks);
}

function answerCard(check, sections) {
  const details = element("details", "answer");
  const status = check.before.text !== check.after.text
    ? "Updated"
    : check.replay_reason ? "Evidence changed" : "Reused";
  const pill = element("span", "state", status);
  pill.dataset.kind = status;
  const title = element("summary");
  title.append(element("span", "", check.question), pill);
  const body = element("div", "answer-body");
  const why = check.replay_reason || "All cached evidence remains valid.";
  const panel = element("div", "versions");
  for (const key of ["before", "after"]) {
    const answer = check[key];
    panel.append(version(key, answer.text, sections[key][answer.citation?.id], answer.retrieved));
  }
  body.append(element("p", "reason", why), panel);
  details.append(title, body);
  return details;
}

function display(payload) {
  byId("report-title").textContent = payload.title;
  byId("report-description").textContent = payload.description;
  const { metrics } = payload;
  const parity = byId("parity");
  parity.dataset.pass = String(metrics.oracle_matches === metrics.queries);
  parity.textContent = `${metrics.oracle_matches}/${metrics.queries} match full replay`;
  byId("metrics").replaceChildren(
    metric("Answers replayed", metrics.targeted.renders, metrics.full.renders, "targeted / full"),
    metric("Passages scored", metrics.targeted.scores, metrics.full.scores, "targeted / full"),
    metric("Gold evidence checks", metrics.expected_matches, metrics.queries, "matched / labeled"),
  );
  revisions(payload.changes);
  const ordered = [...payload.checks].sort((a, b) => Boolean(b.replay_reason) - Boolean(a.replay_reason));
  const cards = ordered.map((check) => answerCard(check, payload.sections));
  if (ordered[0]?.replay_reason) cards[0].open = true;
  const list = byId("answers");
  list.classList.add("answers");
  list.replaceChildren(...cards);
}

async function select(scenario, button) {
  const pending = ++request;
  notice.textContent = "Running targeted and full replay…";
  for (const item of nav.children) item.removeAttribute("aria-current");
  button.setAttribute("aria-current", "true");
  try {
    const payload = await getJSON(`/api/replay?scenario=${encodeURIComponent(scenario)}`);
    if (pending !== request) return;
    display(payload);
    notice.textContent = "";
    report.hidden = false;
  } catch (error) {
    if (pending !== request) return;
    report.hidden = true;
    notice.textContent = error.message;
  }
}

async function start() {
  notice.textContent = "Loading scenarios…";
  try {
    const scenarios = await getJSON("/api/scenarios");
    for (const scenario of scenarios) {
      const button = element("button", "scenario", scenario.title);
      button.type = "button";
      button.addEventListener("click", () => select(scenario.id, button));
      nav.append(button);
    }
    if (scenarios.length) {
      await select(scenarios[0].id, nav.firstElementChild);
    } else {
      notice.textContent = "No scenarios are available.";
    }
  } catch (error) {
    notice.textContent = error.message;
  }
}

start();
