const el = id => document.getElementById(id);
const form = document.querySelector("form");
const {request} = HarnessPage;
let view, tokens, revision;

function fill(settings) {
  for (const [id, value] of Object.entries(settings)) {
    if (el(id).type === "checkbox") el(id).checked = value;
    else el(id).value = value;
  }
}

function read() {
  const settings = {};
  for (const id of Object.keys(view.settings)) {
    const input = el(id);
    settings[id] = input.type === "checkbox" ? input.checked : input.value;
  }
  return settings;
}

function preview(name, values) {
  const format = values[name + "_format"];
  const output = el(name + "_preview");
  const keys = format.match(tokens) || [];
  const unsupported = [...format.replace(tokens, "")].some(char => !view.separators.includes(char));
  const invalid = unsupported || !view.required.every(key => keys.includes(key)) || new Set(keys).size !== keys.length;
  const enabled = values[name + "_enabled"];
  el(name + "_format").setAttribute("aria-invalid", String(invalid));
  output.classList.toggle("invalid", invalid);
  output.classList.toggle("off", !enabled);
  const time = format.replace(tokens, key => view.sample[key]);
  if (unsupported) output.textContent = "请检查格式，含不支持的字符";
  else if (invalid) output.textContent = "请检查格式，日期和时分必填，字段不能重复";
  else output.textContent = enabled ? view[name].replace("{time}", time) : "已关闭";
  return !invalid;
}

function remember(draft) {
  request("harness:page-state", {action:"set", state:draft}).catch(error => {
    el("error").textContent = "无法保留未保存的修改。" + error.message;
  });
}

function update() {
  const values = read();
  const minutes = Number(values.minimum_gap_minutes);
  const intervalValid = el("minimum_gap_minutes").validity.valid && Number.isSafeInteger(minutes);
  el("minimum_gap_minutes").setAttribute("aria-invalid", String(!intervalValid));
  el("range").textContent = intervalValid ? "从上一条消息算起。填 0 表示逐条提示。" : "请输入不小于 0 的整数。";
  const currentValid = preview("current", values);
  const historyValid = preview("history", values);
  if (!currentValid || !historyValid) document.querySelector("details").open = true;
  const dirty = Object.keys(values).some(key => String(view.settings[key]) !== String(values[key]));
  const conflict = dirty && revision !== view.revision;
  if (!dirty) revision = view.revision;
  el("save").disabled = !dirty || !intervalValid || !currentValid || !historyValid || conflict;
  el("discard").hidden = !dirty;
  el("reset").disabled = conflict;
  el("status").textContent = dirty ? "未保存" : view.revision ? "已保存" : "使用默认设置";
  el("status").classList.toggle("changed", dirty);
  el("error").textContent = conflict ? "已存设置有变化，请放弃修改后重新编辑。" : "";
  remember(dirty ? {revision, values} : null);
}

async function load() {
  el("reload").hidden = true;
  el("error").textContent = "";
  el("loading").hidden = false;
  form.inert = true;
  try {
    const draft = await request("harness:page-state", {action:"get"});
    view = await request("harness:page-data");
    tokens = new RegExp(Object.keys(view.sample).join("|"), "g");
    revision = draft ? draft.revision : view.revision;
    fill(draft ? draft.values : view.settings);
    update();
    form.hidden = false;
  } catch (error) {
    el("error").textContent = error.message;
    el("reload").hidden = false;
  } finally {
    el("loading").hidden = true;
    form.inert = false;
  }
}

async function save() {
  if (el("save").disabled || form.inert) return;
  const settings = read();
  settings.minimum_gap_minutes = Number(settings.minimum_gap_minutes);
  form.inert = true;
  el("status").textContent = "正在保存…";
  try {
    const {result} = await request("harness:command", {command:"configure", arguments:{settings, revision}});
    Object.assign(view, result);
    fill(view.settings);
    update();
  } catch (error) {
    if (error.code === "real_time_conflict") {
      await load();
    } else {
      el("status").textContent = "未保存";
      el("error").textContent = error.message;
    }
  } finally {
    form.inert = false;
  }
}

form.addEventListener("input", update);
el("save").onclick = save;
el("discard").onclick = () => { fill(view.settings); update(); };
el("reset").onclick = () => { fill(view.defaults); update(); };
el("reload").onclick = load;
window.addEventListener("message", function ready(event) {
  if (event.source !== parent || event.data?.type !== "harness:context") return;
  window.removeEventListener("message", ready);
  load();
});
parent.postMessage({type:"harness:ready"}, "*");
