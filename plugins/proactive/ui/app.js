"use strict";

const $ = id => document.getElementById(id);
const titles = {daily:"平时也可以来找我", appointment:"聊天里约好联系"};
const caps = {attempts:"尝试", contacts:"联系", media:"媒体"};
const label = (id, value) => { $(id).textContent = value; };
const number = id => $(id).value ? Number($(id).value) : null;
const iso = id => $(id).value ? new Date($(id).value).toISOString() : null;
const local = value => new Date(value).toLocaleString("zh-CN", {
  month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit", timeZoneName:"short"
});
function field(value) {
  if (!value) return "";
  const d = new Date(value);
  return new Date(d.getTime() - d.getTimezoneOffset()*60000).toISOString().slice(0,16);
}

let session, role, generation = 0, view, editing, selected, busy = false;
let drafts = {};
const preferences = $("preferences");
const fields = ["minimum", "maximum", "unanswered", "start", "end", "quiet"];
function notice(message, error=false) {
  label("notice", message);
  $("notice").classList.toggle("error", error);
}
function add(parent, tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}
function request(type, body={}) {
  return HarnessPage.request("harness:" + type, {session_id:session, ...body}, {timeout:120000});
}
const command = (command, args={}, extra={}) => request("command", {command, arguments:args, ...extra});
const control = (action, job, options={}) => request("event-turn", {
  action, jobs:job ? [job] : [], ...options
});

async function action(callback, message) {
  if (busy || !session) return;
  const version = generation;
  const current = () => version === generation;
  busy = true;
  document.querySelectorAll("button").forEach(button => button.disabled = true);
  notice("");
  try {
    await callback(current);
    if (current() && message) {
      await refresh();
      if (current()) notice(message);
    }
  } catch (error) {
    if (current()) {
      document.querySelectorAll("dialog[open]").forEach(dialog => dialog.close());
      notice(error.message, true);
    }
  } finally {
    if (current()) {
      busy = false;
      document.querySelectorAll("button").forEach(button => button.disabled = false);
    }
  }
}

function showMode() {
  const automatic = $("preferences").elements.mode.value === "auto";
  $("manual").hidden = automatic;
  $("minimum").required = !automatic;
  $("automatic").hidden = !automatic;
  for (const item of $("manual").querySelectorAll("input,select")) item.disabled = automatic;
}

function storedFields(settings) {
  return {
    mode: settings.minimum ? "manual" : "auto",
    minimum: String(settings.minimum ?? ""), maximum: String(settings.maximum ?? ""),
    unanswered: settings.unanswered, start: settings.quiet_start ?? "", end: settings.quiet_end ?? "",
    quiet: field(settings.quiet_until)
  };
}

function rememberPreferences() {
  const version = generation;
  const state = Object.keys(drafts).length ? drafts : null;
  void request("page-state", {action:"set", state}).catch(error => {
    if (version === generation) label("preferencesError", "当前草稿未能留在窗口中 · " + error.message);
  });
}

function changedElsewhere() {
  return drafts[session] && drafts[session].revision !== view.settings.revision;
}

function preferenceStatus() {
  const saved = storedFields(view.settings);
  const values = {mode: preferences.elements.mode.value};
  for (const key of fields) {
    const control = $(key);
    values[key] = control.type === "number" && control.value ? String(control.valueAsNumber) : control.value;
  }
  const modeChanged = values.mode !== saved.mode;
  const interval = saved.mode === "auto" ? "伴侣自己决定" :
    saved.minimum + (saved.maximum ? " 至 " + saved.maximum : "") + " 分钟 · " + $("unanswered").querySelector('[value="'+saved.unanswered+'"]').text;
  label("savedMode", modeChanged ? "当前 " + interval : "");
  let changed = modeChanged;
  for (const key of fields) {
    const control = $(key);
    control.parentElement.querySelector("[data-saved]")?.remove();
    if (control.disabled || (modeChanged && $("manual").contains(control))) continue;
    if (values[key] === saved[key] && !control.validity.badInput) continue;
    changed = true;
    const value = key === "unanswered" ? control.querySelector('[value="'+saved[key]+'"]').text :
      key === "quiet" ? saved.quiet.replace("T"," ") :
      control.type === "number" && saved[key] ? saved[key] + " 分钟" : saved[key];
    add(control.parentElement, "small", "当前 " + (value || "未设置")).dataset.saved = "";
  }
  if (changed) drafts[session] = {revision:drafts[session]?.revision ?? view.settings.revision, values};
  else delete drafts[session];
  $("save").hidden = $("discard").hidden = !changed;
  label("save", changedElsewhere() ? "覆盖已存设置…" : "保存设置");
  label("preferencesState", changed ? "未保存 · 仅本窗口" : "节奏与免打扰已保存");
  $("preferencesState").classList.toggle("changed", changed);
  label("preferencesError", changedElsewhere() ? "已存设置有变化，请核对当前值。" : "");
  $("maximum").setCustomValidity(values.maximum && Number(values.maximum) < Number(values.minimum) ?
    "至多间隔不能小于至少间隔" : "");
  $("start").required = Boolean(values.end);
  $("end").required = Boolean(values.start);
  $("end").setCustomValidity(values.end && values.start === values.end ? "请选择不同的起止时间" : "");
}

function displayPreferences() {
  const draft = drafts[session];
  const values = draft?.values ?? storedFields(view.settings);
  preferences.inert = false;
  preferences.elements.mode.value = values.mode;
  for (const key of fields) $(key).value = values[key];
  showMode();
  preferenceStatus();
  if (draft && !drafts[session]) rememberPreferences();
}

function editPreferences() {
  showMode();
  preferenceStatus();
  rememberPreferences();
}

function savePreferences() {
  const {values} = drafts[session];
  const {settings} = view;
  const manual = values.mode === "manual";
  action(async current => {
    preferences.inert = true;
    label("preferencesState", "保存中…");
    label("preferencesError", "");
    try {
      await command("configure", {
        revision:settings.revision, minimum:manual ? Number(values.minimum) : null,
        maximum:manual && values.maximum ? Number(values.maximum) : null, unanswered:manual ? values.unanswered : "normal",
        quiet_start:values.start || null, quiet_end:values.end || null,
        quiet_until:values.quiet === field(settings.quiet_until) ? settings.quiet_until : iso("quiet")
      });
    } catch (error) {
      if (!current()) return;
      preferences.inert = false;
      preferenceStatus();
      label("preferencesError", error.message);
      if (error.code === "proactive_conflict") await refresh();
      return;
    }
    if (!current()) return;
    delete drafts[session];
    rememberPreferences();
    try { await refresh(); }
    catch {
      if (!current()) return;
      $("save").hidden = $("discard").hidden = true;
      label("preferencesState", "节奏与免打扰已保存");
      label("preferencesError", "页面暂未更新，请刷新后继续编辑。");
    }
  });
}

function resolveDraft(title, text, callback) {
  label("resolveTitle", title);
  label("resolveAction", text);
  $("resolveAction").onclick = () => {
    $("resolve").close();
    callback();
  };
  $("resolve").showModal();
}

function jobStatus(job) {
  const grant = view.grants[job], enabled = grant?.enabled;
  $(job+"Off").hidden = !enabled;
  label(job+"Open", grant?.reason ? "重新授权" : enabled ? "查看授权" : "预览并开启");
  $(job).className = !enabled ? "" : grant.reason || grant.paused ? "paused" : "authorized";
  if (!enabled) return label(job, job === "daily" ?
    "未授权 · 开启后，没什么特别的事也可以主动来聊。" : "未授权 · 开启后可以在这里添加约定，或在聊天里约时间。");
  const info = [grant.reason ? "配置已变化，请重新授权" : grant.paused ? "已暂停" : "已开启"];
  if (job === "daily" && !grant.paused && !grant.reason) {
    const next = view.daily;
    if (view.daily_recovery) {
      info.push("上次日常联系时模型连接失败，未发送消息");
      $(job).className = "paused";
    } else if (next?.kind === "wait") info.push("等你先聊");
    else if (next?.next) info.push("下次预计 " + local(next.next));
    else if (next?.at) info.push("免打扰后重新计算");
    else info.push("暂无下次安排");
  } else if (job === "appointment") {
    const count = view.appointments.filter(row => row.active).length;
    info.push(count ? count + " 项已确认约定" : "暂无已确认约定");
  }
  for (const [key, name] of Object.entries(caps)) {
    if (grant.limits?.[key] != null) info.push("每日" + name + "上限 " + grant.limits[key]);
  }
  label(job, info.join(" · "));
}

async function refresh() {
  const version = generation;
  if (!view) {
    const state = await request("page-state", {action:"get"});
    if (version !== generation) return;
    drafts = state ?? {};
  }
  const data = await request("page-data");
  if (version !== generation || data.session_id !== session) return;
  view = data;
  const {defaults, grants} = view;
  Object.keys(titles).forEach(jobStatus);
  $("pause").hidden = !Object.keys(grants).length;
  label("pause", Object.values(grants).some(g => g.paused && !g.reason) ? "恢复全部" : "全部暂停");
  const allowed = grants.appointment?.enabled && !grants.appointment.reason;
  $("schedule").hidden = !allowed && !view.appointments.length;
  $("new").hidden = !allowed;
  $("cancel_daily").hidden = !view.daily?.at;
  $("reschedule_daily").hidden = $("recoveryNote").hidden = !view.daily_recovery;
  label("automatic", "日常联系开启时，伴侣会在普通聊天结束约 " + defaults.initial_min + " 至 " +
    defaults.initial_max + " 分钟后考虑是否来聊，之后按交流情况调整。");
  displayPreferences();
  const list = $("appointments");
  list.replaceChildren();
  if (allowed && !view.appointments.length) add(list, "p", "添加一个时间，或在聊天里说「半小时后来找我」。");
  for (const a of view.appointments) {
    const row = add(list,"div","","row");
    const info = add(row,"div");
    add(info,"strong",(a.active ? "" : "需重新确认 · ") + local(a.at) + " 至 " + local(a.until));
    if (a.quote) add(info,"p",a.quote);
    if (a.active && a.quiet_conflict) add(info,"p","与免打扰时段重叠，可能错过。");
    const buttons = add(row,"div","","actions");
    if (allowed) add(buttons,"button",a.active ? "改约" : "重新确认").onclick = () => edit(a);
    add(buttons,"button","取消").onclick = () => action(() =>
      command("cancel",{id:a.id, revision:a.revision}),"已取消这项约定");
  }
  const recent = $("recent");
  recent.replaceChildren();
  if (view.changing) add(recent,"p","正在核对上次修改");
  if (view.pending) add(recent,"p","正在核对是否发出 · " + view.pending);
  if (!view.pending && !view.recent.length) add(recent,"p","还没有主动联系记录。");
  for (const row of view.recent) {
    add(recent,"div",local(row.at) + " · " + row.label);
    if (row.operation) {
      const details = add(recent, "details");
      add(details, "summary", "操作编号");
      add(details, "small", row.operation);
    }
  }
  document.querySelector("main").hidden = false;
}

function edit(item) {
  editing = item;
  label("editTitle", item ? "重新约时间" : "添加约定");
  label("source", item?.quote || "");
  label("duration","未填截止时间时，约定在开始后 " + view.defaults.appointment_minutes + " 分钟内有效。");
  $("at").value = field(item?.at);
  $("until").value = field(item?.until);
  $("note").value = item?.note || "";
  $("edit").showModal();
}

async function preview(job, current) {
  const {scope,preview} = await control("preview",job);
  if (!current()) return;
  selected = job;
  label("grantTitle", titles[job]);
  const model = scope.model, limits = preview.limits;
  label("model", [scope.role, model.name, model.base_url, "至多 " + limits.steps.max + " 步",
    "输入预算 " + (limits.model.input_token_budget ?? "未知"),
    "输出上限 " + (limits.model.max_output_tokens ?? "未知") + " Token"].filter(Boolean).join(" · "));
  const previous = view.grants[job];
  label("warning", !previous ? "" : job === "daily" ?
    "重新启用将替换本项授权，并重新计算下次联系时间。" :
    "重新启用将替换本项授权，已有约定需要逐一重新确认。");
  for (const key in caps) $(key).value = previous?.limits?.[key] ?? "";
  const tools = $("tools");
  tools.replaceChildren();
  for (const name of scope.tools) {
    const row = add(tools,"label");
    const check = add(row,"input");
    check.type = "checkbox";
    check.value = name;
    check.checked = !previous?.tools || previous.tools.includes(name);
    check.disabled = ["send_text","stay_silent"].includes(name);
    const tool = preview.tools.find(tool => tool.tool_id === name);
    const caption = add(row, "span", tool?.description || name);
    if (tool?.description) add(caption, "small", name);
    for (const target of scope.external[name] || []) add(row,"small",target);
  }
  const messages = $("messages");
  messages.replaceChildren();
  add(messages,"p","这是当前聊天的预览。到期时会更新历史、时间和本次联系缘由，工具按最终授权提供。");
  for (const row of preview.messages) {
    add(messages,"h2",row.title || row.role);
    add(messages,"p",row.text ?? "本项到执行时确定");
  }
  $("preview").showModal();
}

preferences.oninput = editPreferences;
$("save").onclick = () => {
  if (!preferences.reportValidity()) return;
  if (changedElsewhere()) resolveDraft("用草稿覆盖这位伴侣最新的联系节奏和免打扰设置？", "覆盖并保存", savePreferences);
  else savePreferences();
};
$("discard").onclick = () => {
  resolveDraft("放弃本次联系节奏和免打扰修改？", "放弃修改", () => {
    delete drafts[session];
    rememberPreferences();
    displayPreferences();
  });
};
$("booking").querySelector(".primary").onclick = () => {
  if (!$("booking").reportValidity()) return;
  const at = iso("at"), until = iso("until");
  const end = until || new Date(Date.parse(at)+view.defaults.appointment_minutes*60000);
  const args = {id:editing?.id ?? null, revision:editing?.revision ?? 0, at, until, note:$("note").value};
  $("edit").close();
  action(() => command("appointment",args, {confirm_basis:true,
    basis_summary:local(at)+" 至 "+local(end)+" · "+(args.note || "约好联系一次")}),"约定已保存");
};
$("authorization").querySelector(".primary").onclick = () => {
  if (!$("authorization").reportValidity()) return;
  const tools = Array.from($("tools").querySelectorAll("input:checked"), el => el.value);
  const limits = Object.fromEntries(Object.keys(caps).map(key => [key,number(key)]));
  $("preview").close();
  action(async current => {
    const result = await control("enable",selected,{limits,tools});
    if (current() && result.grants[selected]?.enabled) await command("bind");
  }, "授权已更新");
};
for (const job of Object.keys(titles)) {
  $(job+"Open").onclick = () => action(current => preview(job,current));
  $(job+"Off").onclick = () => action(async current => {
    await control("disable",job);
    if (current()) await command("bind");
  }, job === "daily" ? "已关闭日常联系" : "已关闭约定，旧约定再次执行前需重新确认");
}
document.querySelectorAll("[data-close]").forEach(button => button.onclick = () => button.closest("dialog").close());
$("new").onclick = () => edit(null);
$("clear").onclick = () => {
  for (const key of ["start","end","quiet"]) $(key).value = "";
  editPreferences();
};
$("cancel_daily").onclick = () => action(() => command("cancel_daily",{id:view.daily.id}),"已取消这次日常安排，等你先聊");
$("reschedule_daily").onclick = () => action(async current => {
  try {
    await command("reschedule_daily", view.daily_recovery);
  } catch (error) {
    if (current() && error.code === "proactive_conflict") await refresh();
    throw error;
  }
  if (!current()) return;
  $("reschedule_daily").hidden = $("recoveryNote").hidden = true;
  try {
    await refresh();
    if (current()) notice("已重新安排日常联系，本次未调用模型。");
  } catch {
    if (current()) notice("已重新安排日常联系，请刷新查看最新时间。");
  }
});
$("pause").onclick = () => action(() => control($("pause").textContent === "恢复全部" ? "resume" : "pause"),"已更新所有伴侣的暂停状态");
$("refresh").onclick = () => action(refresh);
window.addEventListener("message", ({source,data}) => {
  if (source !== parent || data?.type !== "harness:context") return;
  if (view && session === data.session_id && role === data.role_id) return;
  generation++;
  session = data.session_id;
  role = data.role_id;
  view = null;
  busy = false;
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  $("pause").hidden = true;
  document.querySelector("main").hidden = true;
  label("title",data.session_name ? data.session_name+"的主动会话" : "主动会话");
  if (session) action(refresh);
  else notice("请先在聊天里选择一位伴侣。");
});
parent.postMessage({type:"harness:ready"}, "*");
