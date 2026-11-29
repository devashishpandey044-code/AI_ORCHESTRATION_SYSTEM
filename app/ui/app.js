"use strict";

const state = { token: null, enums: {} };
try {
  state.token = sessionStorage.getItem("lifeos_token");
} catch (err) {
  state.token = null;
}

const app = document.getElementById("app");
const nav = document.getElementById("nav");
const statusLine = document.getElementById("status");

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

// Builds elements with textContent only, so nothing the server sends is ever parsed as HTML.
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === false || value == null) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const kid of kids.flat()) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

function say(text, isError) {
  statusLine.textContent = text || "";
  statusLine.className = isError ? "error" : "";
}

function label(value) {
  return String(value).replace(/_/g, " ");
}

function pct(value) {
  return value == null ? "not enough data yet" : value + "%";
}

function isoToday() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, "0");
  return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
}

function detailText(data, status) {
  if (data && typeof data.detail === "string") return data.detail;
  if (data && Array.isArray(data.detail)) {
    return data.detail
      .map((d) => (d.loc ? d.loc.slice(1).join(".") + ": " : "") + d.msg)
      .join("; ");
  }
  return "Something went wrong (" + status + ").";
}

async function api(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["content-type"] = "application/json";
  if (state.token) headers.authorization = "Bearer " + state.token;
  const slow = setTimeout(() => {
    say("Working... the free server may be waking up, which can take a minute.");
  }, 4000);
  try {
    const res = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try {
      data = await res.json();
    } catch (err) {
      data = null;
    }
    if (res.status === 401 && state.token && !path.startsWith("/auth/login")) {
      signOut("Your session ended. Please sign in again.");
      throw new ApiError(401, "Signed out.");
    }
    if (!res.ok) throw new ApiError(res.status, detailText(data, res.status));
    return data;
  } finally {
    clearTimeout(slow);
    if (statusLine.textContent.startsWith("Working")) say("");
  }
}

// Runs one user action. Errors go to `where` when given, so they appear next to the button
// that caused them rather than at the top of a long page.
async function run(task, where) {
  say("");
  if (where) where.replaceChildren();
  try {
    await task();
  } catch (err) {
    if (err.status === 401) return;
    const message = err.message || String(err);
    if (where) where.replaceChildren(h("p", { class: "error", role: "alert" }, message));
    else say(message, true);
  }
}

// Disables a button while a slow call runs, so a model request is not sent twice.
async function busy(button, text, task) {
  const before = button.textContent;
  button.disabled = true;
  button.textContent = text;
  try {
    await task();
  } finally {
    if (button.isConnected) {
      button.disabled = false;
      button.textContent = before;
    }
  }
}

function setToken(token) {
  state.token = token;
  try {
    if (token) sessionStorage.setItem("lifeos_token", token);
    else sessionStorage.removeItem("lifeos_token");
  } catch (err) {
    // storage can be unavailable; the session then lasts until the page closes
  }
}

function signOut(message) {
  setToken(null);
  show("auth");
  say(message || "");
}

async function loadEnums() {
  try {
    const res = await fetch("/openapi.json");
    const schemas = (await res.json()).components.schemas;
    for (const name of ["TaskStatus", "BlockReason", "RoadblockType"]) {
      state.enums[name] = (schemas[name] && schemas[name].enum) || [];
    }
  } catch (err) {
    state.enums = {};
  }
}

function choices(name) {
  return state.enums[name] || [];
}

function selectOf(values, blank) {
  return h(
    "select",
    {},
    blank != null ? h("option", { value: "" }, blank) : null,
    values.map((v) => h("option", { value: v }, label(v))),
  );
}

function field(text, input) {
  return h("label", {}, text, input);
}

const TITLES = {
  intake: "About you",
  problems: "Problems",
  setup: "Setup",
  plan: "Today",
  practices: "Practices",
  progress: "Progress",
  checkin: "Check-in",
  review: "Weekly review",
  methods: "Methods",
};

function show(view) {
  app.replaceChildren();
  say("");
  if (view === "auth" || !state.token) {
    nav.hidden = true;
    renderAuth();
    return;
  }
  nav.hidden = false;
  nav.replaceChildren(
    ...Object.keys(TITLES).map((key) =>
      h("button", { class: key === view ? "tab active" : "tab", onclick: () => show(key) }, TITLES[key]),
    ),
    h("button", { class: "tab quiet", onclick: () => show("account") }, "Account"),
  );
  const views = {
    intake: viewIntake,
    problems: viewProblems,
    setup: viewSetup,
    plan: viewPlan,
    practices: viewPractices,
    progress: viewProgress,
    checkin: viewCheckin,
    review: viewReview,
    methods: viewMethods,
  };
  run(() => (views[view] || viewAccount)(app));
}

function renderAuth() {
  const loginEmail = h("input", { type: "email", required: true, autocomplete: "email" });
  const loginPassword = h("input", { type: "password", required: true, autocomplete: "current-password" });
  const newEmail = h("input", { type: "email", required: true, autocomplete: "email" });
  const newPassword = h("input", { type: "password", required: true, autocomplete: "new-password" });
  const consent = h("input", { type: "checkbox", required: true });

  const login = async (email, password) => {
    const token = await api("POST", "/auth/login", { email, password });
    setToken(token.access_token);
    await home();
  };

  app.append(
    h("p", {}, "Tell it your goals and what gets in the way. It plans a realistic day, " +
      "checks how the day went, and suggests methods that fit your pattern. " +
      "Use a throwaway email: this is an open demo."),
    h("form", { class: "card", onsubmit: (e) => {
      e.preventDefault();
      run(() => login(loginEmail.value, loginPassword.value));
    } },
      h("h2", {}, "Sign in"),
      field("Email", loginEmail),
      field("Password", loginPassword),
      h("button", { type: "submit" }, "Sign in"),
    ),
    h("form", { class: "card", onsubmit: (e) => {
      e.preventDefault();
      run(async () => {
        await api("POST", "/auth/register", {
          email: newEmail.value, password: newPassword.value, consent: consent.checked,
        });
        await login(newEmail.value, newPassword.value);
      });
    } },
      h("h2", {}, "Create an account"),
      field("Email", newEmail),
      field("Password", newPassword),
      h("label", { class: "check" }, consent,
        "I agree that this demo stores my plans and check-ins so it can work. " +
        "I can download my data from the Account page at any time."),
      h("button", { type: "submit" }, "Create account"),
    ),
  );
}

async function getOrNull(path) {
  try {
    return await api("GET", path);
  } catch (err) {
    if (err.status === 404) return null;
    throw err;
  }
}

function noteList(title, items) {
  if (!items || !items.length) return null;
  return h("div", {}, h("h3", {}, title),
    h("ul", {}, items.map((i) => h("li", {}, i.message || i.reason || JSON.stringify(i)))));
}

function planCard(plan) {
  return h("section", { class: "card" },
    h("p", {}, h("strong", {}, label(plan.mode)), " - ", plan.reason),
    h("p", { class: "muted" }, plan.focus_minutes + " minutes of focus work planned."),
    h("div", { class: "timeline" }, plan.blocks.map((b) =>
      h("div", { class: "slot " + b.kind },
        h("span", { class: "time" }, b.start + " - " + b.end),
        h("div", { class: "what" }, h("span", { class: "dot" }), h("span", { class: "name" }, b.title))))),
    noteList("Could not fit", plan.unplaced),
    noteList("Dropped", plan.dropped),
    noteList("Shortened", plan.trimmed),
  );
}

function planForm(date) {
  const rows = h("div", {});
  const low = h("input", { type: "checkbox" });
  const addRow = () => {
    const title = h("input", { type: "text", placeholder: "Task, e.g. Revise DSA", required: true, maxlength: "120" });
    const minutes = h("input", { type: "number", min: "1", max: "600", value: "45", required: true });
    const effort = selectOf(["focus", "light"]);
    const row = h("div", { class: "row" }, title, minutes, effort,
      h("button", { type: "button", class: "quiet", onclick: () => row.remove() }, "Remove"));
    row.read = () => ({ title: title.value.trim(), minutes: Number(minutes.value), effort: effort.value });
    rows.append(row);
  };
  addRow();
  return h("form", { class: "card", onsubmit: (e) => {
    e.preventDefault();
    run(async () => {
      const tasks = [...rows.children].map((row, i) => ({ key: "t" + (i + 1), ...row.read() }));
      await api("POST", "/plans/" + date, { tasks, low_energy: low.checked });
      show("plan");
    });
  } },
    h("p", {}, "What do you want to get done today? Minutes are your honest estimate."),
    rows,
    h("button", { type: "button", class: "secondary", onclick: addRow }, "Add another task"),
    h("label", { class: "check" }, low, "I am low on energy today"),
    h("button", { type: "submit" }, "Make my plan"),
  );
}

async function viewPlan(box) {
  const date = isoToday();
  const plan = await getOrNull("/plans/" + date);
  box.append(h("h2", {}, "Today, " + date));
  if (!plan) {
    box.append(planForm(date));
    return;
  }
  box.append(planCard(plan), h("button", { class: "secondary", onclick: () => run(async () => {
    await api("DELETE", "/plans/" + date);
    show("plan");
  }) }, "Plan this day again"));
}

function reportCard(saved) {
  const r = saved.report;
  return h("section", { class: "card" },
    h("h3", {}, "Saved check-in"),
    h("p", {}, "Planned " + r.planned_minutes + " min, counted " + r.counted_minutes +
      " min. Adherence: " + pct(r.adherence_percent) + "."),
    r.overrun_minutes ? h("p", {}, "Over the estimate by " + r.overrun_minutes + " min.") : null,
    r.unreported.length ? h("p", { class: "muted" }, "Not reported: " + r.unreported.join(", ")) : null,
  );
}

async function viewCheckin(box) {
  const date = isoToday();
  box.append(h("h2", {}, "Check-in for " + date));
  const plan = await getOrNull("/plans/" + date);
  if (!plan) {
    box.append(h("p", { class: "muted" }, "Make today's plan first, then come back to say how it went."));
    return;
  }
  const saved = await getOrNull("/checkins/" + date);
  if (saved) box.append(reportCard(saved));
  const tasks = new Map();
  for (const b of plan.blocks) if (b.task_key) tasks.set(b.task_key, b.title);
  const rows = [...tasks].map(([key, title]) => {
    const status = selectOf(choices("TaskStatus"));
    const minutes = h("input", { type: "number", min: "0", max: "1000", value: "0", required: true });
    const reason = selectOf(choices("BlockReason"), "No reason");
    const el = h("div", { class: "row wide" }, h("span", {}, title), status, minutes, reason);
    el.read = () => ({ task: key, status: status.value, actual_minutes: Number(minutes.value),
      reason: reason.value || null });
    return el;
  });
  const energy = selectOf(["1", "2", "3", "4", "5"], "Skip");
  const note = h("input", { type: "text", maxlength: "300" });
  box.append(h("form", { class: "card", onsubmit: (e) => {
    e.preventDefault();
    run(async () => {
      await api("PUT", "/checkins/" + date, {
        outcomes: rows.map((r) => r.read()),
        energy: energy.value ? Number(energy.value) : null,
        note: note.value,
      });
      show("checkin");
    });
  } },
    h("p", { class: "muted" }, "For each task: what happened, minutes actually spent, and why if it slipped."),
    rows,
    field("Energy today (1 low, 5 high)", energy),
    field("Note (optional)", note),
    h("button", { type: "submit" }, saved ? "Update check-in" : "Save check-in"),
  ));
}

async function viewReview(box) {
  const w = await api("GET", "/reviews/weekly");
  box.append(h("h2", {}, "Week of " + w.start + " to " + w.end));
  if (!w.days_with_checkins) {
    box.append(h("p", { class: "muted" }, "No check-ins in this week yet. Plan a day and check in first."));
    return;
  }
  const stat = (name, value) => h("div", { class: "stat" }, h("b", {}, value), name);
  put(box,
    h("div", { class: "grid" },
      stat("days checked in", w.days_with_checkins),
      stat("planned minutes", w.planned_minutes),
      stat("counted minutes", w.counted_minutes),
      stat("adherence", pct(w.adherence_percent)),
      stat("actual vs estimate", pct(w.estimate_ratio_percent)),
      stat("not reported", pct(w.unreported_percent)),
    ),
    w.roadblocks.length ? h("section", { class: "card" }, h("h3", {}, "What got in the way"),
      h("ul", {}, w.roadblocks.map((r) =>
        h("li", {}, label(r.reason) + ": " + r.occurrences + " times over " + r.days_affected +
          " days, " + r.minutes_lost + " min lost (" + r.share_percent + "%)")))) : null,
    w.suggestions.length ? h("section", { class: "card" }, h("h3", {}, "What the rules suggest"),
      h("ul", {}, w.suggestions.map((s) => h("li", {}, s.message)))) : null,
  );
}

function methodCard(m, matchedRoadblock) {
  const start = h("button", { class: "secondary", onclick: (e) => run(async () => {
    await api("POST", "/methods/experiments", { method_slug: m.slug, roadblock: matchedRoadblock });
    e.target.disabled = true;
    e.target.textContent = "Started. Check in for a few days, then rate it.";
  }) }, "Try this for a week");
  return h("section", { class: "card" },
    h("h3", {}, m.title, " ", h("span", { class: "badge" }, "evidence: " + label(m.evidence_level))),
    h("p", {}, m.summary),
    m.steps ? h("ol", {}, m.steps.map((s) => h("li", {}, s))) : null,
    m.reasons && m.reasons.length ? h("p", { class: "muted" }, "Why it fits: " + m.reasons.join(" ")) : null,
    m.contraindications && m.contraindications.length
      ? h("p", { class: "muted" }, "Skip it if: " + m.contraindications.join("; ")) : null,
    m.evidence_note ? h("p", { class: "muted" }, m.evidence_note) : null,
    m.sources_reviewed === false ? h("p", { class: "muted" }, "Sources not yet independently verified.") : null,
    matchedRoadblock ? start : null,
  );
}

async function viewMethods(box) {
  const out = h("div", {});
  const boxes = choices("RoadblockType").map((name) => {
    const input = h("input", { type: "checkbox", value: name });
    return h("label", { class: "check" }, input, label(name));
  });
  const situation = h("input", { type: "text", maxlength: "300", placeholder: "Optional: what is going on?" });
  box.append(h("h2", {}, "Methods that fit"),
    h("form", { class: "card", onsubmit: (e) => {
      e.preventDefault();
      run(async () => {
        const picked = boxes.map((b) => b.firstChild).filter((i) => i.checked).map((i) => i.value);
        const body = { roadblocks: picked };
        if (situation.value.trim()) body.situation = situation.value.trim();
        const res = await api("POST", "/methods/suggest", body);
        const parts = [
          res.safety ? h("p", { class: "callout" }, res.safety.message || JSON.stringify(res.safety)) : null,
          res.care_note ? h("p", { class: "callout" }, res.care_note) : null,
          res.notes.map((n) => h("p", { class: "muted" }, n)),
          res.suggestions.map((m) => methodCard(m, m.matched_roadblocks[0])),
          res.already_trying.length ? h("p", { class: "muted" }, "Already trying: " + res.already_trying.join(", ")) : null,
        ];
        out.replaceChildren(...parts.flat().filter(Boolean));
      });
    } },
      h("p", {}, "What is getting in the way?"), boxes, field("Situation", situation),
      h("button", { type: "submit" }, "Suggest methods")),
    out);
}

async function viewAccount(box) {
  const me = await api("GET", "/auth/me");
  box.append(h("h2", {}, "Account"), h("p", {}, "Signed in as " + me.email + "."),
    h("button", { class: "secondary", onclick: () => run(async () => {
      const data = await api("GET", "/auth/me/export");
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const link = h("a", { href: URL.createObjectURL(blob), download: "my-lifeos-data.json" });
      document.body.append(link);
      link.click();
      link.remove();
    }) }, "Download my data"),
    " ", h("button", { class: "quiet", onclick: () => signOut("") }, "Sign out"));
}

// ---- Shared pieces for the intake, problems and setup screens ----

function cap(text) {
  const s = label(text);
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// The support response the server sends instead of saving when the crisis check fires.
function safetyCard(safety, unsaved) {
  const resources = (safety.resources || [])
    .map((r) => (typeof r === "string" ? r
      : Object.values(r || {}).filter((v) => typeof v === "string" && v).join(" - ")))
    .filter(Boolean);
  return h("section", { class: "callout safety", role: "alert" },
    h("p", {}, safety.message || "This looks like something to talk to a person about."),
    resources.length ? h("ul", {}, resources.map((r) => h("li", {}, r))) : null,
    h("p", { class: "muted" }, unsaved));
}

// A note mentions the item it is about, so it is shown beside that item. The rest stay general.
function sortNotes(notes, texts) {
  const byItem = texts.map(() => []);
  const rest = [];
  for (const note of notes || []) {
    const lower = note.toLowerCase();
    const i = texts.findIndex((t) => t && lower.includes(t.toLowerCase()));
    if (i >= 0) byItem[i].push(note);
    else rest.push(note);
  }
  return { byItem, rest };
}

// Like box.append, but takes nested arrays and skips empty parts, as h() does for children.
function put(box, ...parts) {
  box.append(...parts.flat(3).filter((p) => p != null && p !== false));
}

function notesBlock(notes) {
  if (!notes.length) return null;
  return h("ul", { class: "notes" }, notes.map((n) => h("li", {}, n)));
}

// ---- About you: the intake questions ----

const GROUPS = {
  fixed_reality: "Your fixed week",
  energy: "Your energy",
  direction: "Where you are heading",
  history: "What you have tried",
  constraints: "Dates and limits",
  capacity: "What you can really do",
};

function inputFor(q, value) {
  let el;
  if (q.kind === "text") el = h("textarea", { rows: "3", maxlength: String(q.max_length) });
  else if (q.kind === "time") el = h("input", { type: "time" });
  else if (q.kind === "int") {
    el = h("input", { type: "number", min: String(q.min_value), max: String(q.max_value),
      step: "1", inputmode: "numeric" });
  } else el = selectOf(q.choices, "Choose one");
  el.id = "q-" + q.key;
  el.value = value || "";
  return el;
}

function questionRow(q, value, onSaved) {
  const input = inputFor(q, value);
  const mark = h("span", { class: "mark muted", "aria-live": "polite" }, value ? "Saved" : "");
  const alert = h("div", {});
  let last = value || "";
  const setMark = (text, bad) => {
    mark.textContent = text;
    mark.className = bad ? "mark error" : "mark muted";
  };
  input.addEventListener("change", async () => {
    const next = input.value.trim();
    if (next === last) return;
    if (!next) {
      setMark("A blank answer is not saved. Your earlier answer still stands.", true);
      return;
    }
    setMark("Saving...");
    let res;
    try {
      res = await api("PUT", "/intake/answers/" + q.key, { value: next });
    } catch (err) {
      if (err.status !== 401) setMark(err.message, true);
      return;
    }
    if (res.safety) {
      alert.replaceChildren(safetyCard(res.safety, "This answer was not saved."));
      setMark("Not saved", true);
      return;
    }
    alert.replaceChildren();
    last = res.answer.value;
    setMark("Saved");
    await onSaved();
  });
  return h("div", { class: "question" },
    h("label", { for: input.id }, q.prompt, " ",
      q.required ? null : h("span", { class: "badge" }, "optional")),
    q.help_text ? h("p", { class: "muted help" }, q.help_text) : null,
    input, mark, alert);
}

async function viewIntake(box) {
  const [qs, answers, progress] = await Promise.all([
    api("GET", "/intake/questions"),
    api("GET", "/intake/answers"),
    api("GET", "/intake/progress"),
  ]);
  const values = Object.fromEntries(answers.map((a) => [a.question_key, a.value]));
  const meter = h("progress", { max: "1", value: "0" });
  const meterText = h("p", { class: "muted" });
  const next = h("button", { onclick: () => show("problems") }, "Next: what gets in the way");
  const paint = (p) => {
    const done = p.required_total - p.missing_required.length;
    meter.max = p.required_total;
    meter.value = done;
    meterText.textContent = p.complete
      ? "All required questions answered. You can change any answer later."
      : done + " of " + p.required_total + " required questions answered.";
    next.disabled = !p.complete;
  };
  paint(progress);
  const refresh = async () => paint(await api("GET", "/intake/progress"));

  box.append(h("h2", {}, "About you"),
    h("p", {}, "These answers shape every plan. Each one saves when you leave its box. " +
      "Nothing here is sent to a model until you ask for a draft on the Setup page."),
    h("div", { class: "progress" }, meter, meterText));
  const groups = [...new Set(qs.map((q) => q.group))];
  for (const group of groups) {
    box.append(h("section", { class: "card" }, h("h3", {}, GROUPS[group] || cap(group)),
      qs.filter((q) => q.group === group).map((q) => questionRow(q, values[q.key], refresh))));
  }
  box.append(next);
}

// ---- Problems: what gets in the way ----

const STATUS_LABEL = {
  stated: "not sorted yet",
  active: "working on it",
  resolved: "solved",
  dismissed: "dismissed",
  out_of_scope: "outside this app",
};

const OUT_OF_SCOPE_NOTE = "This is outside what a planner should advise on, so no practice " +
  "will be suggested for it. It stays on your list and you decide what happens to it. If it " +
  "is weighing on you, someone you trust or a professional will help more than an app can.";

const REASONS = {
  classified: (o) => "Sorted as " + label(o.roadblock_type) + ". The quote the model gave " +
    "was checked against your words before this was saved.",
  scope_floor: () => OUT_OF_SCOPE_NOTE,
  model_out_of_scope: () => OUT_OF_SCOPE_NOTE,
  no_type: () => "None of the problem types fit, so nothing was decided. Try deleting it and " +
    "describing what happens and when.",
  low_confidence: () => "The model was not sure enough, so nothing was decided. Try deleting " +
    "it and adding detail.",
  ungrounded: () => "The model's reading did not quote your words, so the code threw it away. " +
    "Nothing was decided.",
};

// What the last "Sort it" said about each problem, kept while the page is open.
const sortNotesById = new Map();

function severityPicker(blank) {
  const names = { 1: "1 (mild)", 5: "5 (severe)" };
  return h("select", {}, h("option", { value: "" }, blank),
    [1, 2, 3, 4, 5].map((n) => h("option", { value: String(n) }, names[n] || String(n))));
}

function obstacleCard(o, held) {
  const err = h("div", {});
  const actions = h("div", { class: "actions" });
  const act = (text, cls, task) => {
    const b = h("button", { class: cls }, text);
    b.addEventListener("click", () => run(() => busy(b, text, task), err));
    return b;
  };
  const setStatus = (status) => async () => {
    await api("PATCH", "/obstacles/" + o.id, { status });
    show("problems");
  };

  if (o.status === "stated") {
    const sort = h("button", {}, "Sort it");
    sort.addEventListener("click", () => run(() => busy(sort, "Sorting...", async () => {
      const res = await api("POST", "/obstacles/" + o.id + "/classify");
      const explain = REASONS[res.reason];
      sortNotesById.set(o.id, explain ? explain(res.obstacle) : label(res.reason));
      show("problems");
    }), err));
    actions.append(sort, act("Not really a problem", "quiet", setStatus("dismissed")));
  }
  if (o.status === "active") {
    actions.append(act("Solved", "secondary", setStatus("resolved")),
      act("Not really a problem", "quiet", setStatus("dismissed")));
  }
  if ((o.status === "resolved" || o.status === "dismissed") && o.roadblock_type) {
    actions.append(act("Reopen", "quiet", setStatus("active")));
  }
  // Two taps instead of a browser confirm dialog.
  const del = h("button", { class: "quiet" }, "Delete");
  del.addEventListener("click", () => {
    if (!del.dataset.armed) {
      del.dataset.armed = "1";
      del.textContent = "Tap again to delete";
      return;
    }
    run(async () => {
      await api("DELETE", "/obstacles/" + o.id);
      sortNotesById.delete(o.id);
      show("problems");
    }, err);
  });
  actions.append(del);

  let severity = o.severity ? h("span", { class: "badge" }, "severity " + o.severity) : null;
  if (o.status !== "out_of_scope") {
    const pick = severityPicker("How bad?");
    pick.value = o.severity ? String(o.severity) : "";
    pick.setAttribute("aria-label", "How bad is this problem");
    pick.addEventListener("change", () => run(async () => {
      if (!pick.value) return;
      await api("PATCH", "/obstacles/" + o.id, { severity: Number(pick.value) });
    }, err));
    severity = pick;
  }

  const note = sortNotesById.get(o.id) || (o.status === "out_of_scope" ? OUT_OF_SCOPE_NOTE : null);
  let practice = null;
  if (o.status === "active") {
    const current = held && held.get(o.id);
    practice = current
      ? h("p", { class: "note" }, "Practice: ", h("strong", {}, current.practice ? current.practice.title
        : current.practice_slug), " (" + current.status + ") ",
        h("button", { class: "link", onclick: () => show("practices") }, "Open practices"))
      : practicePicker(o);
  }
  return h("section", { class: "card obstacle " + o.status },
    h("p", { class: "said" }, o.text),
    h("div", { class: "meta" },
      h("span", { class: "badge status " + o.status }, STATUS_LABEL[o.status] || label(o.status)),
      o.roadblock_type ? h("span", { class: "badge type" }, label(o.roadblock_type)) : null,
      severity),
    note ? h("p", { class: o.status === "out_of_scope" ? "callout" : "note" }, note) : null,
    practice, actions, err);
}

async function viewProblems(box) {
  const [items, answers, assigned] = await Promise.all([
    api("GET", "/obstacles"),
    api("GET", "/intake/answers"),
    api("GET", "/assignments"),
  ]);
  const held = new Map(assigned.filter((a) => a.status === "active" || a.status === "paused")
    .map((a) => [a.obstacle_id, a]));
  const card = (o) => obstacleCard(o, held);
  const seed = (answers.find((a) => a.question_key === "biggest_obstacle") || {}).value;
  const out = h("div", {});
  const add = async (text, severity) => {
    const res = await api("POST", "/obstacles", { text, severity: severity ? Number(severity) : null });
    if (res.safety) {
      out.replaceChildren(safetyCard(res.safety, "This problem was not saved."));
      return;
    }
    show("problems");
  };

  const text = h("textarea", { rows: "2", minlength: "3", maxlength: "500", required: true,
    placeholder: "e.g. I pick up my phone every few minutes when I study" });
  const severity = severityPicker("How bad? (optional)");
  const open = items.filter((o) => o.status === "stated" || o.status === "active");
  const closed = items.filter((o) => !open.includes(o));

  put(box, h("h2", {}, "What gets in the way"),
    h("p", {}, "List what keeps getting in your way, in your own words. “Sort it” asks the " +
      "model what kind of problem it is, and the code checks that answer against what you wrote " +
      "before anything changes."));
  if (!items.length && seed) {
    const use = h("button", { class: "secondary" }, "Add it to the list");
    use.addEventListener("click", () => run(() => busy(use, "Adding...", () => add(seed, "")), out));
    put(box, h("section", { class: "card" },
      h("p", { class: "muted" }, "You said this gets in the way most:"),
      h("p", { class: "said" }, seed), use));
  }
  put(box,
    h("form", { class: "card", onsubmit: (e) => {
      e.preventDefault();
      run(() => add(text.value.trim(), severity.value), out);
    } },
      field("A problem, in your words", text),
      h("div", { class: "actions" }, severity, h("button", { type: "submit" }, "Add problem"))),
    out,
    h("h3", {}, "Open"),
    open.length ? open.map(card)
      : h("p", { class: "muted" }, items.length ? "Nothing open right now." : "Nothing on the list yet."),
    closed.length ? [h("h3", {}, "Closed"), closed.map(card)] : null,
    h("button", { onclick: () => show("setup") }, "Next: check your setup"));
}

// ---- Setup: proposals the user confirms one by one ----

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const KIND_LABEL = {
  sleep: "sleep",
  capacity_limit: "daily focus limit",
  fixed_commitment: "fixed commitment",
};

function constraintCard(c, notes) {
  const card = h("section", { class: "card proposal" });
  const err = h("div", {});
  const title = h("input", { type: "text", maxlength: "200" });
  title.value = c.title;
  const days = DAY_NAMES.map((name, i) => {
    const box = h("input", { type: "checkbox", value: String(i) });
    box.checked = (c.days_of_week || []).includes(i);
    return h("label", { class: "day" }, box, name);
  });
  const timed = c.kind !== "capacity_limit";
  const time = (v) => {
    const el = h("input", { type: "time" });
    el.value = (v || "").slice(0, 5);
    return el;
  };
  const start = timed ? time(c.start_time) : null;
  const end = timed ? time(c.end_time) : null;
  const minutes = timed ? null : h("input", { type: "number", min: "1", max: "1440" });
  if (minutes) minutes.value = String(c.max_minutes_per_day || "");

  const read = () => ({
    title: title.value.trim(),
    kind: c.kind,
    days_of_week: days.map((d) => d.firstChild).filter((b) => b.checked).map((b) => Number(b.value)),
    start_time: timed ? start.value || null : null,
    end_time: timed ? end.value || null : null,
    max_minutes_per_day: timed ? null : Number(minutes.value),
    is_hard: c.is_hard !== false,
    active: true,
  });
  const save = h("button", {}, "Save this");
  save.addEventListener("click", () => run(() => busy(save, "Saving...", async () => {
    const body = read();
    await api("POST", "/constraints", body);
    card.classList.add("done");
    card.replaceChildren(h("p", {}, h("strong", {}, "Saved: "), body.title,
      h("span", { class: "muted" }, " - plans will now work around it.")));
  }), err));
  const skip = h("button", { class: "quiet", onclick: () => {
    card.classList.add("done");
    card.replaceChildren(h("p", { class: "muted" }, "Skipped " + c.title + ". Nothing was saved."));
  } }, "Skip");

  put(card,
    h("div", { class: "meta" }, h("span", { class: "badge" }, KIND_LABEL[c.kind] || label(c.kind))),
    field("Name", title),
    h("fieldset", { class: "days" }, h("legend", {}, "Days"), days),
    timed ? h("div", { class: "times" }, field("From", start), field("To", end))
      : h("div", { class: "times" }, field("Minutes per day, at most", minutes)),
    notes && notes.length ? notesBlock(notes) : null,
    h("div", { class: "actions" }, save, skip), err);
  return card;
}

function constraintList(constraints, notes) {
  const sorted = sortNotes(notes, constraints.map((c) => c.title));
  return [notesBlock(sorted.rest), constraints.map((c, i) => constraintCard(c, sorted.byItem[i]))];
}

const PROVENANCE = { stated: "your words", inferred: "a guess" };

function isItem(x) {
  return x && typeof x === "object" && typeof x.text === "string";
}

function profileItem(item, notes, onRemove) {
  const text = h("input", { type: "text", maxlength: "300" });
  text.value = item.text;
  text.addEventListener("input", () => { item.text = text.value; });
  const row = h("li", { class: "item " + (item.provenance || "") });
  const remove = h("button", { class: "quiet", onclick: () => {
    onRemove();
    row.remove();
  } }, "Remove");
  put(row,
    h("div", { class: "item-head" }, text,
      h("span", { class: "badge " + (item.provenance || "") },
        PROVENANCE[item.provenance] || label(item.provenance || "")), remove),
    item.evidence ? h("p", { class: "quote" }, "You wrote: “" + item.evidence + "”") : null,
    notes.length ? notesBlock(notes) : null);
  return row;
}

function profileCard(data, notes) {
  const draft = JSON.parse(JSON.stringify(data));
  const card = h("section", { class: "card proposal" });
  const err = h("div", {});
  const lists = Object.entries(draft).filter(([, v]) => Array.isArray(v) && v.length && v.every(isItem));
  const texts = lists.flatMap(([, v]) => v.map((x) => x.text));
  const sorted = sortNotes(notes, texts);
  let n = 0;

  const parts = [];
  for (const [key, value] of Object.entries(draft)) {
    if (typeof value !== "string") continue;
    const input = h("textarea", { rows: "2", maxlength: "2000" });
    input.value = value;
    input.addEventListener("input", () => { draft[key] = input.value; });
    parts.push(field(cap(key), input));
  }
  for (const [key, value] of lists) {
    parts.push(h("h3", {}, cap(key)), h("ul", { class: "items" }, value.map((item) =>
      profileItem(item, sorted.byItem[n++], () => {
        draft[key] = draft[key].filter((x) => x !== item);
      }))));
  }

  const save = h("button", {}, "Save my profile");
  save.addEventListener("click", () => run(() => busy(save, "Saving...", async () => {
    for (const [key] of lists) draft[key] = draft[key].filter((x) => x.text.trim());
    await api("POST", "/onboarding/confirm", { data: draft });
    card.classList.add("done");
    card.replaceChildren(h("p", {}, h("strong", {}, "Profile saved. "),
      h("span", { class: "muted" }, "Suggestions now start from it. You can draft it again any time.")));
  }), err));

  put(card,
    h("p", { class: "muted" }, "“Your words” items quote what you wrote; the code checked " +
      "each quote. “A guess” items are the model reading between the lines: keep, edit " +
      "or remove them."),
    notesBlock(sorted.rest), parts, h("div", { class: "actions" }, save), err);
  return card;
}

async function viewSetup(box) {
  const [fromAnswers, answers] = await Promise.all([
    api("GET", "/intake/constraints"),
    api("GET", "/intake/answers"),
  ]);
  const weekly = (answers.find((a) => a.question_key === "weekly_fixed") || {}).value;

  put(box, h("h2", {}, "Your setup"),
    h("p", {}, "Everything here is a proposal. Nothing is saved until you press Save on it, " +
      "and you can change any field first."));

  // 1. Sleep and the focus limit: worked out by code alone, no model.
  put(box, h("h3", {}, "Sleep and focus limit"),
    h("p", { class: "muted" }, "Worked out from your answers by plain rules. No model involved."),
    fromAnswers.constraints.length ? constraintList(fromAnswers.constraints, fromAnswers.notes)
      : h("p", { class: "muted" }, "Answer the sleep and focus questions in About you first."));

  // 2. The weekly timetable: the model reads it, the code checks every time and day.
  const tableOut = h("div", {});
  const read = h("button", { class: "secondary" }, "Read my timetable");
  read.addEventListener("click", () => run(() => busy(read, "Reading...", async () => {
    const res = await api("POST", "/intake/timetable/propose");
    if (res.safety) {
      tableOut.replaceChildren(safetyCard(res.safety, "Nothing was read or saved."));
      return;
    }
    tableOut.replaceChildren();
    put(tableOut, res.constraints.length ? null
      : h("p", { class: "muted" }, "Nothing in your answer had a time the code could confirm."),
    constraintList(res.constraints, res.notes));
  }), tableOut));
  put(box, h("h3", {}, "Fixed week"),
    h("p", { class: "muted" }, "The model reads your timetable. The code drops any time or day " +
      "that is not in your own words."),
    weekly ? h("p", { class: "quote" }, "You wrote: “" + weekly + "”")
      : h("p", { class: "muted" }, "Answer “What is already fixed in a normal week?” first."),
    weekly ? read : null, tableOut);

  // 3. The Life Model: drafted by the model, every quote checked, confirmed by the user.
  const profileOut = h("div", {});
  const draft = h("button", { class: "secondary" }, "Draft my profile");
  draft.addEventListener("click", () => run(() => busy(draft, "Drafting...", async () => {
    const res = await api("POST", "/intake/life-model/propose");
    if (res.safety) {
      profileOut.replaceChildren(safetyCard(res.safety, "Nothing was read or saved."));
      return;
    }
    profileOut.replaceChildren(profileCard(res.proposal || {}, res.notes || []));
  }), profileOut));
  put(box, h("h3", {}, "Your profile"),
    h("p", { class: "muted" }, "Goals, priorities and concerns, drafted from your written answers."),
    draft, profileOut,
    h("p", {}, h("button", { onclick: () => show("plan") }, "Done: plan my day")));
}

// ---- Practices: picking one for a problem, then doing it day by day ----

const SLOT_LABEL = {
  morning: "morning",
  before_focus: "before focus work",
  after_focus: "after focus work",
  evening: "evening",
  anytime: "any time",
};

function practiceMeta(p) {
  return h("div", { class: "meta" },
    h("span", { class: "badge" }, p.minutes + " min"),
    h("span", { class: "badge" }, SLOT_LABEL[p.slot] || label(p.slot)),
    p.cadence !== "daily" ? h("span", { class: "badge" }, label(p.cadence)) : null,
    p.level === 2 ? h("span", { class: "badge type" }, "step-up") : null,
    p.counts_as_focus ? h("span", { class: "badge" }, "counts as focus") : null,
    h("span", { class: "badge evidence" }, label(p.evidence_level) + " evidence"));
}

function practiceCaveats(p) {
  return [
    p.escalation_note ? h("p", { class: "callout" }, p.escalation_note) : null,
    p.contraindications && p.contraindications.length
      ? h("details", {}, h("summary", {}, "Skip it if"),
        h("ul", {}, p.contraindications.map((c) => h("li", {}, c))))
      : null,
  ];
}

// The practices that fit an active problem, shown on demand inside its card.
function practicePicker(o) {
  const box = h("div", { class: "picker" });
  const err = h("div", {});
  const open = h("button", { class: "secondary" }, "Pick a practice");
  open.addEventListener("click", () => run(() => busy(open, "Loading...", async () => {
    const options = await api("GET", "/obstacles/" + o.id + "/practices");
    renderOptions(options, null);
  }), err));

  const start = (slug, button) => run(() => busy(button, "Starting...", async () => {
    await api("POST", "/assignments", { obstacle_id: o.id, practice_slug: slug });
    show("practices");
  }), err);

  const renderOptions = (options, suggestion) => {
    const pickedSlug = suggestion && suggestion.practice ? suggestion.practice.slug : null;
    const ordered = [...options].sort((a, b) =>
      (b.practice.slug === pickedSlug) - (a.practice.slug === pickedSlug));
    const anyAllowed = options.some((x) => x.allowed);
    const suggest = h("button", { class: "secondary" }, "Suggest one");
    suggest.addEventListener("click", () => run(() => busy(suggest, "Thinking...", async () => {
      const res = await api("POST", "/obstacles/" + o.id + "/practices/suggest");
      renderOptions(res.options, res);
    }), err));
    box.replaceChildren();
    put(box,
      suggestion ? h("div", { class: "suggestion" },
        h("p", {}, suggestion.practice ? [h("strong", {}, "Suggested: "), suggestion.practice.title]
          : h("strong", {}, "Nothing to suggest right now.")),
        h("p", { class: "muted" }, suggestion.message),
        suggestion.evidence ? h("p", { class: "quote" }, "You wrote: “" + suggestion.evidence + "”")
          : null) : null,
      options.length
        ? h("ul", { class: "options" }, ordered.map(({ practice: p, allowed, message }) => {
          const go = h("button", {}, "Start");
          go.addEventListener("click", () => start(p.slug, go));
          return h("li", { class: "option" + (allowed ? "" : " closed") +
            (p.slug === pickedSlug ? " picked" : "") },
            h("div", { class: "option-head" }, h("strong", {}, p.title), allowed ? go : null),
            h("p", {}, p.action),
            practiceMeta(p),
            allowed ? null : h("p", { class: "muted" }, message));
        }))
        : h("p", { class: "muted" }, "No practice fits this problem."),
      anyAllowed && !suggestion ? h("div", { class: "actions" }, suggest) : null);
  };

  put(box, h("div", { class: "actions" }, open));
  return h("div", {}, box, err);
}

function dayStrip(days) {
  const today = isoToday();
  return h("div", { class: "strip", role: "img",
    "aria-label": days.filter((d) => d.status === "done").length + " done in the last " +
      days.length + " days" },
  days.map((d) => {
    const kind = !d.due ? "off" : d.status || (d.day === today ? "open" : "missed");
    return h("span", { class: "cell " + kind, title: d.day + ": " + (d.due ? kind : "not due") });
  }));
}

function practiceCard(row, dueToday) {
  const card = h("section", { class: "card practice " + row.status });
  const p = row.practice;
  const today = isoToday();
  const err = h("div", {});

  const setStatus = (status, button) => run(() => busy(button, "Saving...", async () => {
    await api("PATCH", "/assignments/" + row.id, { status });
    show("practices");
  }), err);

  const render = (progress) => {
    const last = progress && progress.days.length ? progress.days[progress.days.length - 1] : null;
    const loggedToday = last && last.day === today ? last.status : null;
    const actions = h("div", { class: "actions" });
    const out = h("div", {});

    if (dueToday && row.status === "active") {
      const log = (status, reason, button) => run(() => busy(button, "Saving...", async () => {
        const res = await api("PUT", "/assignments/" + row.id + "/logs/" + today,
          { status, reason: reason || null });
        if (res.safety) {
          out.replaceChildren(safetyCard(res.safety, "This was not saved."));
          return;
        }
        load();
      }), err);
      const done = h("button", {}, loggedToday === "done" ? "Done ✓" : "Done");
      done.addEventListener("click", () => log("done", null, done));
      const skip = h("button", { class: "quiet" }, loggedToday === "skipped" ? "Skipped" : "Skip");
      skip.addEventListener("click", () => {
        const why = h("input", { type: "text", maxlength: "200",
          placeholder: "Why? (optional, only you see it)" });
        const save = h("button", { class: "quiet" }, "Save skip");
        save.addEventListener("click", () => log("skipped", why.value.trim(), save));
        out.replaceChildren(h("div", { class: "actions" }, why, save));
        why.focus();
      });
      actions.append(done, skip);
      if (loggedToday) {
        const undo = h("button", { class: "link" }, "Undo today");
        undo.addEventListener("click", () => run(async () => {
          await api("DELETE", "/assignments/" + row.id + "/logs/" + today);
          load();
        }, err));
        actions.append(undo);
      }
    }
    if (row.status === "active") {
      const pause = h("button", { class: "quiet" }, "Pause");
      pause.addEventListener("click", () => setStatus("paused", pause));
      actions.append(pause);
    }
    if (row.status === "paused") {
      const resume = h("button", { class: "secondary" }, "Resume");
      resume.addEventListener("click", () => setStatus("active", resume));
      actions.append(resume);
    }
    if (row.status === "active" || row.status === "paused") {
      const drop = h("button", { class: "quiet" }, "Drop");
      drop.addEventListener("click", () => {
        if (!drop.dataset.armed) {
          drop.dataset.armed = "1";
          drop.textContent = "Tap again to drop";
          return;
        }
        setStatus("dropped", drop);
      });
      actions.append(drop);
    }

    let stats = null;
    if (progress) {
      const streak = progress.streak === 1 ? "1 day" : progress.streak + " days";
      stats = h("div", { class: "progress-block" },
        dayStrip(progress.days),
        h("p", { class: "muted" }, "Streak " + streak +
          (progress.grace_used ? " (one missed day forgiven)" : "") + " · done " +
          progress.done_in_window + " of " + progress.due_in_window + " due days recently"),
        progress.ready && row.status === "active" ? h("div", { class: "callout ready" },
          h("p", {}, progress.message),
          (() => {
            const b = h("button", {}, "Mark complete");
            b.addEventListener("click", () => setStatus("completed", b));
            return b;
          })()) : null);
    }

    card.replaceChildren();
    put(card,
      h("div", { class: "option-head" }, h("h3", {}, p ? p.title : row.practice_slug),
        dueToday && row.status === "active"
          ? h("span", { class: "badge " + (loggedToday ? "status active" : "status stated") },
            loggedToday ? "today: " + loggedToday : "due today") : null),
      p ? [h("p", {}, p.action), h("p", { class: "muted" }, "Done when: " + p.done_when),
        practiceMeta(p), practiceCaveats(p)] : null,
      stats, actions, out, err);
  };

  const load = () => run(async () => {
    render(await api("GET", "/assignments/" + row.id + "/progress?today=" + today));
  }, err);
  render(null);
  load();
  return card;
}

async function viewPractices(box) {
  const today = isoToday();
  const [rows, due] = await Promise.all([
    api("GET", "/assignments"),
    api("GET", "/assignments/due" + "?day=" + today),
  ]);
  const dueIds = new Set(due.map((d) => d.assignment.id));
  const active = rows.filter((r) => r.status === "active");
  const paused = rows.filter((r) => r.status === "paused");
  const finished = rows.filter((r) => r.status === "completed" || r.status === "dropped");
  const dueNow = active.filter((r) => dueIds.has(r.id));
  const notDue = active.filter((r) => !dueIds.has(r.id));

  put(box, h("h2", {}, "Practices"),
    h("p", {}, "Small daily actions for the problems you sorted. At most two run at once, so " +
      "each one has room to stick. Due practices also appear in today's plan."));
  if (!rows.length) {
    put(box, h("section", { class: "card" },
      h("p", {}, "No practices yet. Sort a problem, then pick a practice for it."),
      h("button", { onclick: () => show("problems") }, "Go to problems")));
    return;
  }
  put(box,
    h("h3", {}, "Due today"),
    dueNow.length ? dueNow.map((r) => practiceCard(r, true))
      : h("p", { class: "muted" }, "Nothing due today."),
    notDue.length ? [h("h3", {}, "Not due today"), notDue.map((r) => practiceCard(r, false))] : null,
    paused.length ? [h("h3", {}, "Paused"), paused.map((r) => practiceCard(r, false))] : null,
    finished.length ? [h("h3", {}, "Finished"), h("ul", { class: "finished" }, finished.map((r) =>
      h("li", {}, h("strong", {}, r.practice ? r.practice.title : r.practice_slug), " — " +
        r.status + (r.ended_on ? " " + r.ended_on : "")))) ] : null);
}

// ---- Progress: the motivation charts, drawn as plain elements sized by code ----

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function shortDate(iso) {
  const [, m, d] = iso.split("-").map(Number);
  return d + " " + MONTHS[m - 1];
}

function percent(rate) {
  return rate == null ? "–" : Math.round(rate * 100) + "%";
}

function tile(value, text, extra) {
  return h("div", { class: "tile" }, h("strong", {}, value), h("span", {}, text),
    extra ? h("span", { class: "muted" }, extra) : null);
}

function heatLevel(cell) {
  if (!cell || cell.due === 0) return "none";
  const rate = cell.done / cell.due;
  if (rate === 0) return "l0";
  if (rate < 0.5) return "l1";
  if (rate < 1) return "l2";
  return "l3";
}

// Columns are weeks, rows are Monday to Sunday, like a contribution graph.
function heatmap(days) {
  const weeks = [];
  for (let i = 0; i < days.length; i += 7) weeks.push(days.slice(i, i + 7));
  const grid = h("div", { class: "heat", role: "img",
    "aria-label": days.filter((d) => d.due && d.done === d.due).length +
      " days with every due practice done" });
  grid.append(h("div", { class: "heat-days" },
    ["M", "", "W", "", "F", "", "S"].map((d) => h("span", {}, d))));
  for (const week of weeks) {
    grid.append(h("div", { class: "heat-week" }, week.map((c) =>
      h("span", { class: "heat-cell " + heatLevel(c),
        title: shortDate(c.day) + ": " + (c.due ? c.done + " of " + c.due + " done" : "nothing due") }))));
  }
  return h("div", {}, grid,
    h("div", { class: "legend" }, h("span", { class: "muted" }, "less"),
      ["l0", "l1", "l2", "l3"].map((l) => h("span", { class: "heat-cell " + l })),
      h("span", { class: "muted" }, "more")));
}

function bars(weeks, small) {
  const chart = h("div", { class: small ? "bars small" : "bars", role: "img",
    "aria-label": "Weekly done rate: " + weeks.map((w) => percent(w.rate)).join(", ") });
  weeks.forEach((w, i) => {
    const fill = h("span", { class: "bar-fill" + (w.rate == null ? " empty" : "") });
    // Sizing through the style object is allowed by the page's content-security policy.
    fill.style.height = (w.rate == null ? 0 : Math.max(w.rate * 100, 2)) + "%";
    chart.append(h("div", { class: "bar", title: shortDate(w.week_start) + ": " +
      (w.due ? w.done + " of " + w.due + " done" : "nothing due") },
    h("div", { class: "bar-track" }, fill),
    small ? null : h("span", { class: "bar-label" + (i % 2 ? " odd" : "") },
      shortDate(w.week_start))));
  });
  return chart;
}

async function viewProgress(box) {
  const s = await api("GET", "/stats/practices" + "?today=" + isoToday() + "&weeks=12");
  put(box, h("h2", {}, "Progress"),
    h("p", {}, "How your practices are going, counted only on the days each one was due."));
  if (!s.practices.length) {
    put(box, h("section", { class: "card" },
      h("p", {}, "Nothing to show yet. Start a practice and log a few days, and your " +
        "progress appears here."),
      h("button", { onclick: () => show("practices") }, "Go to practices")));
    return;
  }
  const sum = s.summary;
  const change = sum.this_week.rate != null && sum.last_week.rate != null
    ? Math.round((sum.this_week.rate - sum.last_week.rate) * 100) : null;
  put(box,
    h("div", { class: "tiles" },
      tile(percent(sum.this_week.rate), "done this week",
        change == null ? null : (change >= 0 ? "+" : "") + change + " vs last week"),
      tile(String(sum.full_days_streak), sum.full_days_streak === 1 ? "full day in a row"
        : "full days in a row", "every due practice done"),
      tile(String(sum.completed), sum.completed === 1 ? "practice stuck" : "practices stuck"),
      tile(String(sum.done_total), "done in total",
        sum.best_week ? "best week " + percent(sum.best_week.rate) : null)),
    h("section", { class: "card" }, h("h3", {}, "Consistency, last 12 weeks"), heatmap(s.days)),
    h("section", { class: "card" }, h("h3", {}, "Done rate by week"), bars(s.weeks, false)),
    h("h3", {}, "By practice"),
    s.practices.map((p) => h("section", { class: "card practice-stat" },
      h("div", { class: "option-head" }, h("strong", {}, p.title),
        h("span", { class: "badge" + (p.status === "completed" ? " status active" : "") },
          label(p.status))),
      bars(p.weeks, true),
      h("p", { class: "muted" }, "Done " + p.done_total + " of " + p.due_total + " due days" +
        (p.streak ? " · streak " + p.streak : "")))),
    h("h3", {}, "By problem"),
    s.problems.map((pr) => {
      const mine = s.practices.filter((p) => pr.assignment_ids.includes(p.assignment_id));
      return h("section", { class: "card" },
        h("p", { class: "said" }, pr.text || "A problem you have since deleted"),
        h("p", { class: "muted" }, mine.length + (mine.length === 1 ? " practice" : " practices") +
          " tried · " + pr.completed + " stuck · done " + pr.done_total + " of " +
          pr.due_total + " due days"),
        h("ul", { class: "finished" }, mine.map((p) => h("li", {}, p.title + " — " +
          label(p.status)))));
    }));
}

// New accounts land on the intake; anyone who has finished it lands on today's plan.
async function home() {
  let complete = true;
  try {
    complete = (await api("GET", "/intake/progress")).complete;
  } catch (err) {
    if (err.status === 401) return;
  }
  show(complete ? "plan" : "intake");
}

loadEnums().then(() => (state.token ? home() : show("auth")));
