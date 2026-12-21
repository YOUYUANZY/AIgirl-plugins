const byId = (id) => document.getElementById(id);
const pendingRequests = new Map();
const fields = {temperature: "温度", top_p: "Top P", frequency_penalty: "频率惩罚",
  presence_penalty: "存在惩罚", max_output_tokens: "输出上限（Token）"};
const roleNames = {system: "系统", user: "用户", assistant: "助手"};
const languages = {literal: "原文", st: "ST 宏", ejs: "EJS"};
const outputs = {text: "正文", messages: "消息列表"};
const slots = [
  {kind: "role"}, {kind: "materials", position: "before_history"}, {kind: "history", recent: null},
  {kind: "materials", position: "before_current_input"}, {kind: "input"},
];
let sequence = 0;
let targetSequence = 0;
let target = {session_id: null, session_name: null, role_id: "native"};
let library = {presets: [], references: []};
let binding;
let sources = [];
let catalog = {facts: [], materials: [], generation: null};
let editRevision = 0;
let selected;
let draft;
let dirty = false;
let initialized = false;
let working = false;
let choices = [];
let variableSnapshot;
let variableSession;
let importIssues = [];
const expandedEditors = new WeakSet();

function request(type, payload = {}) {
  const request_id = String(++sequence);
  return new Promise((resolve, reject) => {
    pendingRequests.set(request_id, {type: `${type}-result`, resolve, reject});
    parent.postMessage({type, request_id, ...payload}, "*");
  });
}

window.addEventListener("message", (event) => {
  if (event.source !== parent) return;
  const msg = event.data;
  if (msg?.type === "harness:context") {
    if (byId("insert-dialog").open && (target.session_id !== msg.session_id || target.role_id !== msg.role_id))
      byId("insert-dialog").close();
    if (target.session_id !== msg.session_id) clearVariables();
    if (target.session_id !== msg.session_id || target.role_id !== msg.role_id) clearPreview();
    target = msg;
    if (!initialized) {
      initialized = true;
      void run(openEditor);
    } else void loadTarget();
    return;
  }
  const pending = pendingRequests.get(msg?.request_id);
  if (!pending || pending.type !== msg.type) return;
  pendingRequests.delete(msg.request_id);
  if (msg.error) pending.reject(new Error(msg.error));
  else pending.resolve(msg.data);
});

function node(tag, content, className) {
  const item = document.createElement(tag);
  if (content != null) item.textContent = content;
  if (className) item.className = className;
  return item;
}

function button(text, action) {
  const item = node("button", text);
  item.type = "button";
  item.addEventListener("click", action);
  return item;
}

function label(title, control) {
  const item = node("label", title);
  item.append(control);
  return item;
}

function report(message, error = false) {
  const notice = byId("notice");
  notice.textContent = message;
  notice.dataset.error = String(error);
}

function clearPreview() {
  byId("preview-costs")?.remove();
  byId("preview-list").replaceChildren();
  byId("preview-status").textContent = "";
  byId("model-limits").textContent = "";
}

function clearVariables() {
  variableSnapshot = undefined;
  variableSession = undefined;
  byId("current-variables").value = "";
  byId("current-variables").disabled = true;
  byId("save-variables").disabled = true;
}

function rememberDraft() {
  // JSON 编辑到一半也要能恢复，不经过保存校验或预览编译。
  const state = dirty ? {
    id: selected?.id, revision: selected?.revision, draft,
    variables: byId("variable-defaults").value,
    regex: byId("st-regex").value, completion: byId("st-completion").value,
  } : null;
  void request("harness:page-state", {action: "set", state})
    .catch(error => report("未能保留本窗口的草稿 · " + error.message, true));
}

function changeDraft() {
  editRevision++;
  dirty = true;
  rememberDraft();
  clearPreview();
  controls();
}

function picker(values, value, change) {
  const select = node("select");
  select.replaceChildren(...Object.entries(values).map(([key, title]) => new Option(title, key)));
  select.value = value;
  select.onchange = () => { change(select.value); changeDraft(); };
  return select;
}

function editor(value, change, rows = 3) {
  const input = node("textarea");
  input.rows = rows;
  input.spellcheck = false;
  input.value = value;
  input.oninput = () => { change(input.value); changeDraft(); };
  return input;
}

function slotName(block) {
  if (block.kind === "materials") return block.position === "before_history" ? "前置材料" : "发送前材料";
  return {projection: block.title || "随消息编排", timeline: "时间", text: "提示词", history: "历史", role: "角色指令", input: "本轮输入", source: "材料来源"}[block.kind];
}

function renderChoices() {
  if (!draft) return;
  const select = byId("block-choice");
  const previous = select.options[select.selectedIndex]?.textContent;
  const added = draft.blocks;
  choices = [{title: "文本条目", block: {kind: "text", title: "提示词", role: "system", text: "", language: "st"}},
    {title: "随消息编排", block: {kind: "projection", title: "随消息编排", text: ""}},
    {title: "时间分段示例", block: library.projection}];
  for (const block of slots) {
    if (block.kind === "input" || added.some((item) => item.kind === block.kind && item.position === block.position)) continue;
    choices.push({title: slotName(block), block});
  }
  for (const source of sources) {
    if (added.some((block) => block.kind === "source" && block.source === source.id && !block.item_id)) continue;
    choices.push({title: `${source.title}（${source.id}）`, block: {kind: "source", source: source.id}});
  }
  select.replaceChildren(...choices.map((entry, index) => new Option(entry.title, String(index))));
  const found = choices.findIndex((entry) => entry.title === previous);
  if (found >= 0) select.value = String(found);
}

function insert(block) {
  const index = draft.blocks.findIndex((item) => item.kind === "input");
  const added = {enabled: true, ...structuredClone(block)};
  draft.blocks.splice(index < 0 ? draft.blocks.length : index, 0, added);
  expandedEditors.add(added);
  changeDraft();
  renderBlocks();
}

function entryEditor(row, actions, body, record) {
  const editor = body.querySelector("expand-field");
  const direct = editor?.cloneNode(false);
  if (direct) {
    direct.field = editor.field;
    direct.action = editor.action;
    direct.setAttribute("caption", "展开正文");
    actions.prepend(direct);
  }
  const toggle = button("", () => {
    if (expandedEditors.has(record)) expandedEditors.delete(record);
    else expandedEditors.add(record);
    update();
  });
  function update() {
    const open = expandedEditors.has(record);
    if (direct) direct.hidden = open;
    toggle.textContent = open ? "收起" : direct ? "条目设置" : "编辑";
    toggle.setAttribute("aria-expanded", String(open));
    body.hidden = !open;
  }
  update();
  body.addEventListener("invalid", () => {
    expandedEditors.add(record);
    update();
  }, true);
  actions.prepend(toggle);
  row.append(body);
}

function renderBlocks() {
  const items = [];
  for (const [index, block] of draft.blocks.entries()) {
    const row = node("li", null, "entry");
    const heading = node("div", null, "entry-top");
    const title = block.kind === "source" ? sources.find((source) => source.id === block.source)?.title ?? block.source : slotName(block);
    const checked = node("input");
    checked.type = "checkbox";
    checked.checked = block.enabled !== false;
    checked.disabled = block.kind === "input";
    checked.onchange = () => { block.enabled = checked.checked; changeDraft(); };
    const name = node("span", block.kind === "text" ? block.title || title : title);
    const check = label("", checked);
    check.append(name);
    check.className = "check";
    check.prepend(checked);
    const actions = node("div", null, "actions");
    const move = (distance) => {
      draft.blocks.splice(index, 1);
      draft.blocks.splice(index + distance, 0, block);
      changeDraft();
      renderBlocks();
      byId("blocks").children[index + distance].querySelector("button:not(:disabled)")?.focus();
    };
    const up = button("上移", () => move(-1));
    const down = button("下移", () => move(1));
    up.disabled = index === 0;
    down.disabled = index === draft.blocks.length - 1;
    actions.append(up, down);
    if (block.kind !== "input") actions.append(button("移除", () => {
      draft.blocks.splice(index, 1);
      changeDraft();
      renderBlocks();
    }));
    heading.append(check, actions);
    row.append(heading);
    const body = node("div", null, "entry-body");
    if (block.kind === "text") {
      const group = node("div", null, "entry-fields");
      const titleInput = node("input");
      titleInput.value = block.title;
      titleInput.required = true;
      titleInput.oninput = () => { block.title = titleInput.value; name.textContent = block.title || title; changeDraft(); };
      const roles = node("select");
      for (const [value, name] of Object.entries(roleNames)) roles.add(new Option(name, value));
      roles.value = block.role;
      roles.onchange = () => { block.role = roles.value; changeDraft(); };
      const style = picker(languages, block.language ?? "literal", value => {
        block.language = value;
        if (value !== "ejs") block.output = "text";
        renderBlocks();
      });
      group.append(label("条目名称", titleInput), label("消息角色", roles), label("模板语法", style));
      if (block.language === "ejs") group.append(label("输出", picker(outputs, block.output ?? "text", value => { block.output = value; renderBlocks(); })));
      const text = node("textarea");
      text.rows = 3;
      text.value = block.text;
      text.oninput = () => { block.text = text.value; changeDraft(); };
      body.append(group, templateField("条目正文", text, block.language ?? "literal", block.output ?? "text", block));
      if (block.copied_from) body.append(node("p", `副本来源 · ${block.copied_from}`, "muted"));
    } else if (block.kind === "projection") {
      const titleInput = node("input");
      titleInput.required = true;
      titleInput.value = block.title;
      titleInput.oninput = () => { block.title = titleInput.value; name.textContent = block.title; changeDraft(); };
      body.append(label("条目名称", titleInput), templateField("随消息模板（EJS）",
        editor(block.text, value => { block.text = value; }, 7), "ejs", "projection", block));
    } else if (block.kind === "history" && block.recent != null) {
      const recent = numberInput(block.recent, true, (value) => { block.recent = value; changeDraft(); });
      recent.placeholder = "全部";
      body.append(label("最近历史条数", recent));
    } else if (block.kind === "source") {
      const available = sources.some((source) => source.id === block.source);
      body.append(node("p", [block.source, block.item_id, target.session_id && !available ? "当前不可用" : ""]
        .filter(Boolean).join(" · "), "muted"));
    }
    if (body.querySelector("input,select,textarea")) entryEditor(row, actions, body, block);
    else if (body.childElementCount) row.append(body);
    items.push(row);
  }
  byId("blocks").replaceChildren(...items);
  renderChoices();
}

function renderStLayout() {
  const panel = byId("st-layout");
  const document = draft.st_document;
  panel.hidden = !document;
  panel.replaceChildren();
  if (!document) return;
  const profile = draft.st_profile ?? "scene";
  const layout = document.profiles[profile];
  const list = node("ol");
  panel.append(node("h2", "ST 布局"),
    label("当前布局", picker({scene: "ST 聊天补全布局", wechat: "微信布局"}, profile, value => {
      draft.st_profile = value;
      renderStLayout();
    })), list);
  for (const [index, slot] of layout.entries.entries()) {
    const entry = document.entries.find(item => item.id === slot.id);
    if (!entry) continue;
    const row = node("li", null, "entry");
    const title = node("input");
    title.value = entry.name;
    title.required = true;
    const name = node("span", entry.name || slot.id);
    title.oninput = () => { entry.name = title.value; name.textContent = entry.name || slot.id; changeDraft(); };
    const enabled = node("input");
    enabled.type = "checkbox";
    enabled.checked = slot.enabled;
    enabled.onchange = () => { slot.enabled = enabled.checked; changeDraft(); };
    const controls = node("div", null, "entry-fields");
    controls.append(label("条目名称", title),
      label("角色", picker(roleNames, slot.role, value => { slot.role = value; })),
      label("语法", picker({st: languages.st, ejs: languages.ejs}, entry.language, value => {
        entry.language = value;
        if (value === "st") entry.output = "text";
        renderStLayout();
      })),
      label("位置", picker({relative: "按排列顺序", in_chat: "历史深度"}, slot.position, value => {
        slot.position = value;
        renderStLayout();
      })));
    if (entry.language === "ejs") controls.append(label("输出", picker(outputs, entry.output, value => { entry.output = value; renderStLayout(); })));
    if (slot.position === "in_chat") {
      const depth = numberInput(slot.depth, true, value => { slot.depth = value ?? 0; changeDraft(); });
      depth.min = "0";
      controls.append(label("深度", depth), label("同深度顺序", numberInput(slot.order, false, value => {
        slot.order = value ?? 100;
        changeDraft();
      })));
    }
    const actions = node("div", null, "actions");
    for (const [label, offset] of [["上移", -1], ["下移", 1]]) {
      const move = button(label, () => {
        layout.entries.splice(index, 1);
        layout.entries.splice(index + offset, 0, slot);
        changeDraft();
        renderStLayout();
      });
      move.disabled = index + offset < 0 || index + offset >= layout.entries.length;
      actions.append(move);
    }
    actions.append(button("移出布局", () => {
      layout.entries.splice(index, 1);
      if (layout.depth_reference_id === slot.id) layout.depth_reference_id = null;
      changeDraft();
      renderStLayout();
    }));
    const heading = node("div", null, "entry-top");
    const check = label("", enabled);
    check.className = "check";
    check.append(name);
    heading.append(check, actions);
    row.append(heading);
    const body = node("div", null, "entry-body");
    body.append(controls, templateField("模板正文", editor(entry.content, value => { entry.content = value; }, 4), entry.language, entry.output, entry));
    entryEditor(row, actions, body, slot);
    list.append(row);
  }
  const input = picker({"": "无", ...Object.fromEntries(layout.entries.map(slot => [slot.id, slot.id]))},
    layout.depth_reference_id ?? "", value => { layout.depth_reference_id = value || null; });
  const unused = document.entries.filter(entry => !layout.entries.some(slot => slot.id === entry.id));
  const attach = picker(Object.fromEntries(unused.map(entry => [entry.id, entry.name])), unused[0]?.id, () => {});
  const append = id => {
    const slot = {id, enabled: true, role: "system", position: "relative", depth: 0, order: 100, triggers: []};
    layout.entries.push(slot);
    expandedEditors.add(slot);
    changeDraft();
    renderStLayout();
  };
  const reuse = button("加入布局", () => { if (attach.value) append(attach.value); });
  reuse.disabled = !unused.length;
  panel.append(label("历史深度参照", input),
    label("未加入的条目", attach), reuse,
    button("新建布局条目", () => {
      const id = "entry-" + (++sequence) + "-" + Date.now();
      document.entries.push({id, name: "新条目", language: "st", output: "text", content: "", metadata: {}});
      append(id);
    }));
  if (importIssues.length) {
    const details = node("details");
    details.append(node("summary", "导入报告"), ...importIssues.map(issue => node("p", issue.message)));
    panel.append(details);
  }
}

function numberInput(value, integer, change) {
  const input = node("input");
  input.type = "number";
  input.step = integer ? "1" : "any";
  if (integer) input.min = "1";
  input.value = value ?? "";
  input.oninput = () => change(input.value === "" ? null : input.valueAsNumber);
  return input;
}

function loadDraft(record, source, restored) {
  editRevision++;
  selected = record;
  draft = structuredClone(source ?? record?.preset ?? {name: "新预设", generation: {},
    blocks: [{kind: "text", title: "提示词", role: "system", text: "", enabled: true}, ...slots]});
  draft.generation ??= {};
  importIssues = draft.st_document?.extensions?.import_issues ?? [];
  dirty = !record || Boolean(restored);
  byId("editor").hidden = false;
  byId("name").value = draft.name;
  byId("reply-delivery").value = draft.reply_delivery ?? "auto";
  byId("window-limit").value = draft.context_window_tokens ?? "";
  byId("st-settings").hidden = !draft.st_document;
  byId("st-completion").value = JSON.stringify(draft.st_document?.extensions?.st_chat_completion ?? {}, null, 2);
  byId("st-regex").value = JSON.stringify(draft.st_document?.regex_scripts ?? [], null, 2);
  byId("variable-defaults").value = JSON.stringify(draft.variables ?? draft.st_document?.variables ??
    {local: {}, global: {}}, null, 2);
  if (restored) {
    byId("variable-defaults").value = restored.variables;
    byId("st-regex").value = restored.regex;
    byId("st-completion").value = restored.completion;
  } else rememberDraft();
  clearPreview();
  renderGeneration();
  renderBlocks();
  renderStLayout();
  renderLibrary();
}

function activePreset() {
  const bound = binding?.policy === "presets.preset" && library.presets.find(item => item.id === binding.option);
  return bound || library.presets[0];
}

async function openEditor() {
  const [state] = await Promise.all([request("harness:page-state", {action: "get"}), readLibrary(), loadTarget()]);
  if (!state) {
    loadDraft(activePreset());
    return;
  }
  const current = library.presets.find(item => item.id === state.id);
  const base = state.id ? {id: state.id, revision: state.revision, preset: state.draft} : null;
  loadDraft(base, state.draft, state);
  if (base && current?.revision !== base.revision) {
    report("原预设已更新或删除。草稿仍在，可复制为新预设，或放弃修改并重新载入。", true);
  } else report("已恢复本窗口的未保存草稿");
}

function renderLibrary() {
  const picker = byId("presets");
  picker.replaceChildren(new Option("未保存草稿", ""), ...library.presets.map((record) => new Option(record.preset.name, record.id)));
  picker.options[0].disabled = true;
  picker.value = selected?.id ?? "";
  controls();
}

function controls() {
  const users = library.references.filter((item) => item.option === selected?.id).map((item) => item.name);
  byId("references").textContent = selected
    ? [`修订 ${selected.revision}`, ...users, ...(dirty ? ["未保存 · 仅本窗口"] : [])].join(" · ")
    : "未保存草稿 · 仅本窗口";
  byId("discard").hidden = !dirty;
  byId("discard").disabled = working;
  byId("active").textContent = !target.session_id ? "选择伴侣后可预览或应用。" :
    `${target.session_name}当前编排 · ${binding?.title ?? (binding?.status === "unavailable" ? "不可用" : "基础编排")}`;
  byId("save").disabled = working || !dirty;
  byId("apply").disabled = working || !selected || dirty || !target.session_id ||
    (binding?.policy === "presets.preset" && binding.option === selected?.id);
  byId("delete").disabled = working || !selected || dirty;
  byId("duplicate").disabled = working || !draft;
  byId("export").disabled = working || !selected || dirty;
  byId("export-st").hidden = !draft?.st_document;
  byId("export-st").disabled = working;
  byId("read-variables").disabled = working || !target.session_id;
  byId("save-variables").disabled = working || !variableSnapshot;
  byId("preview").disabled = working || !draft || !target.session_id;
  byId("sample").disabled = working;
  byId("fields").inert = working;
  byId("preview-list").inert = working;
}

async function loadTarget() {
  const session_id = target.session_id;
  const version = ++targetSequence;
  binding = null;
  sources = [];
  catalog = {facts: [], materials: [], generation: null};
  controls();
  try {
    const result = await Promise.all([session_id ? request("harness:turn-policy", {session_id, action:"get"}) : null,
      request("harness:turn-policy", {session_id, action:"catalog"})]);
    if (version !== targetSequence) return;
    [binding, catalog] = result;
    sources = catalog.materials;
    if (draft) { renderBlocks(); renderStLayout(); renderGeneration(); }
    controls();
    return true;
  } catch (error) {
    if (version === targetSequence) report(error.message, true);
    return false;
  }
}

async function readLibrary() {
  library = await request("harness:page-data");
  renderLibrary();
}

async function run(action) {
  if (working) return;
  working = true;
  controls();
  try { await action(); } catch (error) { report(error.message, true); }
  finally { working = false; controls(); }
}

function confirm(title, text, action = "继续") {
  const dialog = byId("confirm");
  byId("confirm-title").textContent = title;
  byId("confirm-text").textContent = text;
  byId("continue").textContent = action;
  dialog.returnValue = "cancel";
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "accept"), {once: true}));
}

async function discard() {
  return !dirty || await confirm("丢弃未保存的草稿？", "切换后会打开另一份预设。", "丢弃草稿");
}

function renderPreview(plan) {
  const items = [];
  for (const item of plan.messages) {
    const row = node("li", null, "preview-row");
    row.append(node("h3", [roleNames[item.role], item.title, item.item_id].filter(Boolean).join(" · ")));
    const text = item.status === "pending" ? "待执行材料" : item.text ?? "来源限制了正文的预览";
    const body = node("p", text, "preview-text");
    if (text.length > 600 || text.split("\n").length > 8) {
      const expand = node("expand-field");
      expand.field = body;
      expand.setAttribute("label", item.title || "预览正文");
      row.classList.add("long-preview");
      row.append(expand);
    }
    row.append(body);
    const actions = node("div", null, "actions");
    if (item.copyable && item.text) actions.append(button("复制为文本条目", () => insert({kind: "text",
      title: item.title, role: item.role, text: item.text, copied_from: item.source})));
    if (item.item_id && item.source && !draft.blocks.some((block) => block.kind === "source" &&
        block.source === item.source && block.item_id === item.item_id)) {
      actions.append(button("单独引用", () => insert({kind: "source", source: item.source, item_id: item.item_id})));
    }
    if (actions.childElementCount) row.append(actions);
    items.push(row);
  }
  byId("preview-list").replaceChildren(...items);
  const missing = plan.missing_sources.map((source) => sources.find((item) => item.id === source)?.title ?? source);
  const diagnostics = (plan.diagnostics ?? []).map(item => item.code === "variable_change"
    ? `${item.scope}.${item.name} ${item.deleted ? "将删除" : "将更新"}`
    : item.message ?? item.code);
  byId("preview-status").textContent = `历史 ${plan.history_ids.length} 条 · ${plan.messages.length} 项` +
    (missing.length ? ` · 本轮无材料：${missing.join("、")}` : "") +
    (diagnostics.length ? ` · ${diagnostics.join(" · ")}` : "");
  const budget = plan.context_budget;
  byId("preview-costs")?.remove();
  const breakdown = document.createElement("details");
  breakdown.id = "preview-costs";
  const heading = document.createElement("summary");
  heading.textContent = "查看 Token 估算明细";
  breakdown.append(heading);
  for (const [title, count] of Object.entries(budget.message_tokens_by_title ?? {})) {
    const line = document.createElement("div"); line.textContent = title + " · " + count + " Token"; breakdown.append(line);
  }
  for (const [name, count] of Object.entries(budget.tool_tokens_by_name ?? {})) {
    const line = document.createElement("div"); line.textContent = "工具 " + name + "（单项估算） · " + count + " Token"; breakdown.append(line);
  }
  byId("preview-status").after(breakdown);
  const firstAt = budget.first_history_at ? new Date(budget.first_history_at).toLocaleString() : budget.first_history_id;
  byId("preview-status").textContent += " · 窗口 " + (budget.window_tokens ?? "未知") +
    " · 预计输入 " + budget.estimated_input_tokens + " Token（含工具 " + budget.estimated_tool_tokens + "）" +
    " · 预留输出 " + (budget.reserved_output_tokens ?? "未知") +
    (budget.over_by ? " · 超出 " + budget.over_by + " Token" : "") +
    (firstAt ? " · 最早保留 " + firstAt : "") +
    (budget.unknown_tool_schemas?.length ? " · 部分工具参数在正式调用时计入" : "");
  if (plan.reply_delivery) byId("preview-status").textContent += plan.reply_delivery === "tools" ? " · 通过工具发送" : " · 允许正文直接发送";
  const limits = plan.limits.model;
  const generation = plan.limits.generation;
  const descriptions = Object.entries(generation.values).map(([key, value]) =>
    `${fields[key]} ${value}（${generation.sources[key] === "policy" ? "预设" : "模型"}）`);
  byId("model-limits").textContent = [`模型 ${plan.model.id}${plan.model.available ? "" : "（不可用）"}`,
    `上下文 ${limits.context_window_tokens ?? "未知"}`, ...descriptions].join(" · ");
}

const command = (name, arguments_, session_id) => request("harness:command", {command: name, arguments: arguments_, session_id});
function readDraftVariables() {
  const preset = {...draft, variables: JSON.parse(byId("variable-defaults").value)};
  if (preset.st_document) {
    const doc = structuredClone(preset.st_document);
    doc.regex_scripts = JSON.parse(byId("st-regex").value);
    doc.extensions.st_chat_completion = JSON.parse(byId("st-completion").value);
    preset.st_document = doc;
  }
  return preset;
}

byId("fields").addEventListener("submit", (event) => event.preventDefault());
byId("name").oninput = () => { draft.name = byId("name").value; changeDraft(); };
byId("reply-delivery").onchange = event => {
  draft.reply_delivery = event.target.value;
  changeDraft();
};
byId("window-limit").oninput = event => {
  draft.context_window_tokens = event.target.value === "" ? null : event.target.valueAsNumber;
  changeDraft();
};
byId("variable-defaults").oninput = changeDraft;
byId("st-completion").oninput = changeDraft;
byId("st-regex").oninput = changeDraft;
byId("sample").oninput = clearPreview;
byId("add-block").onclick = () => insert(choices[Number(byId("block-choice").value)].block);
byId("presets").onchange = () => void run(async () => {
  const record = library.presets.find(({id}) => id === byId("presets").value);
  if (record && await discard()) { loadDraft(record); report(""); }
  else renderLibrary();
});
byId("discard").onclick = () => void run(async () => {
  if (!await discard()) return;
  await readLibrary();
  loadDraft(library.presets.find(record => record.id === selected?.id) ?? activePreset());
  report("已放弃修改");
});
byId("new").onclick = () => void run(async () => { if (await discard()) { loadDraft(); report(""); } });
byId("new-st").onclick = () => void run(async () => {
  if (!await discard()) return;
  const {result} = await command("import_st", {document: {
    name: "新 ST 预设",
    prompts: [{identifier: "main", name: "提示词", role: "system", content: ""},
      {identifier: "chatHistory", name: "聊天历史与本轮输入", marker: true}],
    prompt_order: [{character_id: 100001, order: [{identifier: "main", enabled: true},
      {identifier: "chatHistory", enabled: true}]}],
  }});
  loadDraft(null, result.preset);
  report("已创建 ST 预设草稿");
});
byId("duplicate").onclick = () => void run(async () => {
  loadDraft(null, {...readDraftVariables(), name: `${draft.name} 副本`});
  report("已创建副本草稿");
});
byId("save").onclick = () => byId("fields").reportValidity() && run(async () => {
  const preset = readDraftVariables();
  const {result, operation_id} = await command("save", {id: selected?.id, revision: selected?.revision, preset});
  const saved = {id: result.id, revision: result.revision, preset: structuredClone(preset)};
  library.presets = [...library.presets.filter(({id}) => id !== saved.id), saved];
  loadDraft(saved);
  try {
    await readLibrary();
    loadDraft(library.presets.find(({id}) => id === saved.id) ?? saved);
  } catch { report(`预设已保存，列表刷新失败。重新打开预设页可查看 · ${operation_id}`, true); return; }
  report(`预设已保存 · ${operation_id}`);
});
byId("apply").onclick = () => void run(async () => {
  const {session_id, session_name} = target;
  const result = await request("harness:turn-policy", {action: "set", session_id, policy: "preset", option: selected.id});
  try {
    const [, loaded] = await Promise.all([readLibrary(), loadTarget()]);
    if (!loaded) throw new Error("无法刷新当前伴侣的编排状态");
  }
  catch { report(`预设已应用到「${session_name}」，页面刷新失败 · ${result.operation_id}`, true); return; }
  report(`已应用到${session_name} · ${result.operation_id}`);
});
byId("delete").onclick = () => void run(async () => {
  const title = selected.preset.name;
  if (!await confirm(`删除「${title}」？`, "已发布的聊天保留，模型调用 0 次。", "删除预设")) return;
  await command("delete", {id: selected.id, revision: selected.revision});
  library.presets = library.presets.filter(({id}) => id !== selected.id);
  loadDraft(activePreset());
  report("预设已删除");
});
byId("preview").onclick = () => byId("fields").reportValidity() && run(async () => {
  const text = byId("sample").value;
  if (!text.trim()) { report("请填写样例消息", true); return; }
  const captured = targetSequence;
  const {session_id} = target;
  const plan = await request("harness:turn-preview", {session_id, text,
    assembly: {policy: "preset", option: selected?.id ?? "draft", draft: readDraftVariables()}});
  if (captured !== targetSequence) return;
  renderPreview(plan);
  report("预览已生成 · 模型调用 0 次");
});
async function exportJson(filename, content) {
  report("正在保存 " + filename + "…");
  const result = await request("harness:download-json", {filename, content});
  if (result?.status === "completed") {
    report(result.path ? "已保存到 " + result.path : "文件已保存 · " + filename);
  } else if (result?.status === "unconfirmed") {
    report("桌面尚未确认保存结果，请先在系统下载目录查找 · " + filename, true);
  } else {
    report("请在浏览器下载列表查看进度和位置 · " + filename);
  }
}

byId("export").onclick = () => void run(() => exportJson(`preset-${selected.id}.json`,
  {format: "harness-preset", version: 1, preset: selected.preset}));
byId("export-st").onclick = () => void run(async () => {
  report("正在生成 ST 预设和兼容性报告…");
  const {result} = await command("export_st", {preset: readDraftVariables()});
  await exportJson("sillytavern-preset.json", result);
});
byId("import").onchange = (event) => {
  const file = event.currentTarget.files[0];
  event.currentTarget.value = "";
  if (!file) return;
  void run(async () => {
    const text = await file.text();
    let imported;
    try { imported = JSON.parse(text); }
    catch { throw new Error("无法导入「" + file.name + "」。请检查文件是否包含有效的 JSON。"); }
    if (!await discard()) return;
    if (imported?.format !== "harness-preset") {
      const {result} = await command("import_st", {document: imported});
      loadDraft(null, result.preset);
      importIssues = result.issues;
      renderStLayout();
      report("已载入 ST 预设草稿，保存后可应用");
      return;
    }
    const preset = imported.preset;
    if (imported.version !== 1 || typeof preset?.name !== "string" || !Array.isArray(preset.blocks) ||
        preset.blocks.some((block) => !block || !slotName(block))) throw new Error("Harness 预设 JSON 格式无效");
    const {result} = await command("import_preset", {preset});
    loadDraft(null, result);
    report("已载入预设草稿，保存后可应用");
  });
};
byId("read-variables").onclick = () => void run(async () => {
  const session = target.session_id;
  const {result} = await command("variables", {}, session);
  if (session !== target.session_id) return;
  variableSession = session;
  variableSnapshot = result;
  byId("current-variables").disabled = false;
  byId("current-variables").value = JSON.stringify(result, null, 2);
  report("已读取当前伴侣和全局变量");
});
byId("save-variables").onclick = () => void run(async () => {
  const session = variableSession;
  const value = JSON.parse(byId("current-variables").value);
  const {result} = await command("set_variables", {expected: variableSnapshot, value}, session);
  if (session !== target.session_id) return;
  variableSnapshot = result;
  report("变量已保存");
});
byId("cancel").onclick = () => byId("confirm").close("cancel");
byId("continue").onclick = () => byId("confirm").close("accept");
parent.postMessage({type: "harness:ready"}, "*");
