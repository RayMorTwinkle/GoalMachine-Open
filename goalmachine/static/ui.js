"use strict";
const el = (id) => document.getElementById(id);
const dateFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "short",
});
const formatTime = (stamp) => dateFormat.format(new Date(stamp * 1000));
let state,
  editing = null,
  previousGoal = null,
  draftId = null,
  noticeTimer;

function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function notify(message) {
  clearTimeout(noticeTimer);
  el("notice").textContent = message;
  noticeTimer = setTimeout(() => {
    el("notice").textContent = "";
  }, 7000);
}
function gate(open) {
  el("gate").hidden = open;
  el("workspace").hidden = el("logout").hidden = !open;
  if (!open) {
    state = null;
    for (const id of [
      "capture-form",
      "draft",
      "board-form",
      "chat-form",
      "login",
    ])
      el(id).reset();
    for (const id of [
      "goals",
      "inbox",
      "messages",
      "layers",
      "diary",
      "calls",
      "runtime-info",
    ])
      el(id).replaceChildren();
    editing = null;
    el("draft").hidden = true;
  }
}
async function api(path, body) {
  const opts =
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        };
  const res = await fetch(path, opts);
  if (res.status === 401) gate(false);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Could not finish the request.");
  return data;
}
function submit(id, callback) {
  const form = el(id);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const btn = event.submitter || form.querySelector("button");
    btn.disabled = true;
    try {
      await callback();
    } catch (error) {
      notify(error.message);
    } finally {
      btn.disabled = false;
    }
  });
}
function actionButton(label, callback) {
  const button = element("button", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await callback();
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });
  return button;
}
function showRows(id, list, render, empty) {
  el(id).replaceChildren(
    ...(list.length ? list.map(render) : [element("p", empty, "empty")]),
  );
}
function localInput(stamp) {
  if (stamp == null) return "";
  const date = new Date(stamp * 1000);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
function draft(goal) {
  editing = goal.id ?? null;
  previousGoal = editing ? goal : null;
  draftId = editing ? null : crypto.randomUUID();
  el("draft-title").textContent = editing ? "Edit goal" : "Review draft";
  el("draft-reason").textContent =
    goal.reason || "Edit the title, deadline or repeat interval.";
  el("goal-title").value = goal.title;
  el("due").value = localInput(goal.due);
  el("repeat").value = goal.recurrence || "once";
  el("draft").hidden = false;
  el("goal-title").focus();
}
function selectView(view) {
  for (const section of document.querySelectorAll(".view"))
    section.hidden = section.id !== view;
  for (const button of document.querySelectorAll("[data-view]")) {
    if (button.dataset.view === view)
      button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
}
function goalRows() {
  const filter = el("filter").value;
  showRows(
    "goals",
    state.goals.filter((g) => filter === "all" || g.status === filter),
    (goal) => {
      const row = element("div", undefined, "row");
      row.append(
        element("strong", goal.title),
        element(
          "time",
          [
            goal.due != null ? formatTime(goal.due) : "No deadline",
            goal.recurrence !== "once" && goal.recurrence,
            goal.status,
          ]
            .filter(Boolean)
            .join(" · "),
        ),
      );
      const controls = element("div", undefined, "actions");
      if (goal.status === "active")
        controls.append(actionButton("Edit", () => draft(goal)));
      const actions =
        goal.status === "active"
          ? [
              ["done", "Complete"],
              ["snooze", "Snooze 1h"],
              ["pause", "Pause"],
              ["skip", "Skip"],
            ]
          : goal.status === "paused"
            ? [["resume", "Resume"]]
            : [];
      for (const [action, label] of actions)
        controls.append(
          actionButton(label, async () => {
            await api("/api/action", { id: goal.id, action, previous: goal });
            if (editing === goal.id) el("draft").hidden = true;
            await refresh();
            notify(label + " saved.");
          }),
        );
      row.append(controls);
      return row;
    },
    "No goals in this view.",
  );
}
function inbox(items) {
  showRows(
    "inbox",
    items,
    (item) => {
      const row = element("div", undefined, "row");
      row.append(
        element("time", formatTime(item.stamp)),
        element("p", item.body),
      );
      return row;
    },
    "Reminders will appear here when a deadline approaches.",
  );
}
function detail(title, body) {
  const d = element("details");
  d.append(element("summary", title), element("pre", body));
  return d;
}
function diary() {
  const groups = new Map();
  for (const item of state.events) {
    const day = new Date(item.stamp * 1000).toLocaleDateString(undefined, {
      dateStyle: "full",
    });
    if (!groups.has(day)) groups.set(day, []);
    groups
      .get(day)
      .push(
        new Date(item.stamp * 1000).toLocaleTimeString(undefined, {
          hour: "2-digit",
          minute: "2-digit",
        }) +
          " · " +
          item.body,
      );
  }
  showRows(
    "diary",
    [...groups],
    ([day, entries], index) => {
      const d = detail(day + " · " + entries.length, entries.join("\n"));
      d.open = index === 0;
      return d;
    },
    "Your first goal will start today's diary.",
  );
}
async function refresh() {
  const next = await api("/api/state");
  const unsavedBoard = state && el("board").value !== state.board;
  // Preserve the editor's original revision across refreshes until saved.
  if (!unsavedBoard) {
    el("board").value = next.board;
    el("board").dataset.original = next.board;
  }
  state = next;
  gate(true);
  el("today").textContent = new Date()
    .toLocaleDateString(undefined, {
      weekday: "long",
      month: "long",
      day: "numeric",
    })
    .toLocaleUpperCase();
  el("active-count").textContent =
    state.goals.filter((g) => g.status === "active").length + " active";
  goalRows();
  inbox(state.inbox);
  diary();
  el("reminder-status").textContent = state.paused
    ? "Reminder delivery paused."
    : "10 min before · at deadline · 15 min overdue";
  el("model-option").disabled = !state.model;
  el("model-status").textContent = state.model
    ? "Send these context layers and your message to " + state.model + "."
    : "Set GOALMACHINE_BASE_URL and GOALMACHINE_MODEL, then restart to enable chat.";
  el("question").disabled = el("chat-form").querySelector("button").disabled =
    !state.model;
  showRows(
    "messages",
    state.messages,
    (m) => {
      const row = element("div", undefined, "row");
      row.append(
        element("strong", m.role === "user" ? "You" : "Agent"),
        element("p", m.body),
      );
      return row;
    },
    "No conversation yet.",
  );
  el("layers").replaceChildren(
    ...state.layers.map((layer) =>
      detail(
        layer.name +
          " · " +
          layer.bytes +
          "/" +
          layer.limit +
          " B" +
          (layer.trimmed ? " · trimmed" : ""),
        layer.body || "(empty)",
      ),
    ),
  );
  const info = [
    ["Storage", "SQLite on this device"],
    ["Notification adapter", state.adapter],
    ["Model", state.model || "Offline"],
    ["Reminder worker", state.paused ? "Paused" : "Running"],
  ];
  el("runtime-info").replaceChildren(
    ...info.flatMap(([k, v]) => [element("dt", k), element("dd", v)]),
  );
  el("pause-reminders").textContent = state.paused
    ? "Resume reminders"
    : "Pause reminders";
  showRows(
    "calls",
    state.calls,
    (call) => {
      const item = detail(
        formatTime(call.stamp) + " · " + call.task + " · " + call.outcome,
        "",
      );
      item.addEventListener("toggle", async () => {
        if (!item.open || item.dataset.loaded) return;
        try {
          const log = await api("/api/call/" + call.id);
          item.querySelector("pre").textContent = [
            call.model + " · " + call.elapsed_ms + " ms",
            call.usage,
            "Input",
            JSON.stringify(JSON.parse(log.prompt), null, 2),
            "Output",
            log.answer || "(empty)",
          ].join("\n");
          item.dataset.loaded = "yes";
        } catch (error) {
          notify(error.message);
        }
      });
      return item;
    },
    "No model calls recorded.",
  );
}
for (const button of document.querySelectorAll("[data-view]"))
  button.onclick = () => selectView(button.dataset.view);
el("filter").onchange = goalRows;
el("cancel").onclick = () => {
  el("draft").hidden = true;
  editing = null;
};
submit("login", async () => {
  await api("/api/login", { passphrase: el("password").value });
  el("password").value = "";
  await refresh();
});
submit("capture-form", async () => {
  draft(
    await api("/api/preview", {
      text: el("capture").value,
      mode: el("parse-mode").value,
    }),
  );
});
submit("draft", async () => {
  const due = el("due").value
    ? Math.floor(new Date(el("due").value).getTime() / 1000)
    : null;
  if (
    due !== null &&
    (!Number.isFinite(due) || localInput(due) !== el("due").value)
  )
    throw new Error("Choose a valid local time.");
  await api("/api/goal", {
    id: editing,
    previous: previousGoal,
    draft_id: draftId,
    title: el("goal-title").value,
    due,
    recurrence: el("repeat").value,
  });
  editing = null;
  el("draft").hidden = true;
  el("capture").value = "";
  await refresh();
  notify("Goal saved.");
});
submit("board-form", async () => {
  await api("/api/board", {
    body: el("board").value,
    previous: el("board").dataset.original,
  });
  state.board = el("board").value;
  await refresh();
  notify("Whiteboard saved.");
});
submit("chat-form", async () => {
  try {
    await api("/api/chat", { text: el("question").value });
    el("question").value = "";
  } finally {
    await refresh();
  }
});
el("pause-reminders").onclick = async () => {
  try {
    await api("/api/pause", { paused: !state.paused });
    await refresh();
  } catch (error) {
    notify(error.message);
  }
};
el("logout").onclick = async () => {
  try {
    await api("/api/logout", {});
    gate(false);
    selectView("desk");
  } catch (error) {
    notify(error.message);
  }
};
refresh().catch((error) => {
  gate(false);
  if (error.message !== "Sign in to open this workspace.")
    notify(error.message);
});
setInterval(async () => {
  if (!state || document.hidden || el("desk").hidden) return;
  try {
    const data = await api("/api/inbox");
    if (state) inbox(data.items);
  } catch (error) {
    if (state) notify(error.message);
  }
}, 10000);
