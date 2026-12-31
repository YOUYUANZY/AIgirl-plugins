const byId = (id) => document.getElementById(id);
const pendingRequests = new Map();
const fields = {temperature: "温度", top_p: "Top P", frequency_penalty: "频率惩罚",
  presence_penalty: "存在惩罚", max_output_tokens: "输出上限（Token）"};
const roleNames = {system: "系统", user: "用户", assistant: "助手"};
const languages = {literal: "原文", st: "ST 宏", ejs: "EJS"};
const outputs = {text: "正文", messages: "消息列表"};
const slots = [
  {kind: "role"}, {kind: "materials", position: "before_history"}, {kind: "history"},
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
let baseline = "";
let savedDrafts = [];
let draftKey;
let previewPlan = null;
let retryApply = false;
let editScroll = 0;
let reloadContext = false;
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
    const sessionChanged = target.session_id !== msg.session_id;
    const changed = sessionChanged || target.role_id !== msg.role_id;
    if (changed && byId("insert-dialog").open) byId("insert-dialog").close();
    if (sessionChanged) {
      clearVariables();
      byId("sample").value = "";
      if (byId("confirm").open) byId("confirm").close("cancel");
    }
    if (changed) clearPreview();
    target = msg;
    if (!initialized || sessionChanged) {
      initialized = true;
      if (working) { reloadContext = true; targetSequence++; }
      else void run(openEditor);
    } else if (changed) void run(() => loadTarget(true));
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
  previewPlan = null;
  for (const sample of document.querySelectorAll(".source-sample")) sample.remove();
  byId("preview-costs")?.remove();
  byId("preview-list").replaceChildren();
  byId("outline").replaceChildren();
  byId("full-preview").hidden = true;
  byId("full-preview").open = false;
  byId("preview-error").textContent = "";
  byId("sample").removeAttribute("aria-invalid");
  byId("preview-hint").textContent = "查看带入内容与顺序";
  byId("preview-status").textContent = "";
  byId("budget-note").textContent = "";
  byId("model-limits").textContent = "";
  updateSummaries();
}
function clearVariables() {
  variableSnapshot = undefined;
  variableSession = undefined;
  byId("current-variables").value = "";
  byId("current-variables").disabled = true;
  byId("save-variables").disabled = true;
}

function snapshot() {
  // JSON 编辑到一半也要能恢复，不经过保存校验或预览编译。
  return {draft, variables: byId("variable-defaults").value,
    regex: byId("st-regex").value, completion: byId("st-completion").value};
}

function rememberDraft() {
  if (reloadContext) return;
  savedDrafts = savedDrafts.filter(item => item.key !== draftKey);
  if (dirty) savedDrafts.push({key: draftKey, session: target.session_id,
    id: selected?.id, revision: selected?.revision, baseline, ...snapshot()});
  void request("harness:page-state", {action: "set", state: savedDrafts.length ? {drafts: savedDrafts} : null})
    .catch(error => report("未能保留本窗口的草稿 · " + error.message, true));
}

function changeDraft() {
  editRevision++;
  dirty = stale() || baseline !== JSON.stringify(snapshot());
  report("");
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

function blockHelp(block) {
  switch (block.kind) {
    case "role":
      return ["放入当前角色自带的指令。角色没有额外设定时，这里可以为空。设置里的即时聊天系统卡由宿主另行加入。",
        "<role>你是热爱摄影的林夏。</role>"];
    case "materials":
      return block.position === "before_history"
        ? ["收集插件指定放在历史前的材料，如技能和常驻记忆。已单独列出的来源或条目由自己的开关控制，不会重复加入。",
          '<material source="skills.guides" title="技能">询问往事时先查原话。</material>']
        : ["收集插件指定放在本轮输入前的材料，如现实时间。只有本轮有内容时才会出现。上下移动可改变它在请求中的位置。",
          '<material source="real_time.local_time" title="现实时间">现实时间 2026-12-24 14:30+08:00 星期四</material>'];
    case "history":
      return ["按时间顺序放入以往的用户和伴侣消息。总 Token 预算不足时先移出较早的整组对话。展开此项可设置总上限。关闭此项不会删除聊天记录。",
        "用户　明天一起去看展吧。\n伴侣　好呀，我想看摄影展。"];
    case "input":
      return ["普通聊天放入对方这次发来的消息，预览时使用样例消息。主动联系时放入宿主事件。此项必须保留一次，不能关闭或移除。",
        "用户　那我们几点出门？"];
    case "source":
      return ["单独列出后，位置和开关由这项控制。关闭时，通用材料条目也不会补回它。没有内容时跳过。",
        "想把这项放在历史后面，可以拖到「历史」下方，或展开后选择位置。"];
    case "text":
      return ["按所选消息角色和模板语法加入预设内容。系统条目的标题会标明这段指令的用途，可在「预览请求」核对。",
        '<preset title="聊天语气">闲聊时多用短句。</preset>'];
    case "timeline":
    case "projection":
      return ["每个模型步骤按实际保留的消息执行随消息模板，在指定消息前后添加标注。标注不会写进原聊天记录。",
        '<annotation title="时间">2026-12-24 14:30</annotation>'];
  }
}

function helpButton(block, index) {
  const wrap = node("div", null, "block-help");
  const help = blockHelp(block);
  if (!help) return wrap;
  const [description, example] = help;
  const tip = node("div", null, "block-tip");
  tip.id = "block-tip-" + index;
  tip.popover = "auto";
  tip.setAttribute("role", "tooltip");
  tip.append(node("p", description), node("strong", "示例"), node("p", example, "block-example"));

  let pinned = false;
  const trigger = button("?", () => {
    if (pinned) tip.hidePopover();
    else { pinned = true; show(); }
  });
  trigger.setAttribute("aria-label", slotName(block) + "说明");
  trigger.setAttribute("aria-describedby", tip.id);
  trigger.setAttribute("aria-expanded", "false");
  function show() {
    if (tip.matches(":popover-open")) return;
    tip.showPopover();
    const rect = trigger.getBoundingClientRect();
    const rightLimit = document.documentElement.clientWidth - tip.offsetWidth - 8;
    const bottomLimit = innerHeight - tip.offsetHeight - 8;
    if (rect.right <= rightLimit) {
      tip.style.left = rect.right + "px";
      tip.style.top = Math.max(8, Math.min(bottomLimit, rect.top - 12)) + "px";
    } else {
      tip.style.left = Math.max(8, Math.min(rect.left, rightLimit)) + "px";
      tip.style.top = (rect.bottom <= bottomLimit ? rect.bottom : rect.top - tip.offsetHeight) + "px";
    }
    trigger.setAttribute("aria-expanded", "true");
  }
  tip.ontoggle = () => {
    if (!tip.matches(":popover-open")) {
      pinned = false;
      trigger.setAttribute("aria-expanded", "false");
    }
  };
  wrap.onpointerenter = event => { if (event.pointerType === "mouse") show(); };
  wrap.onpointerleave = () => { if (!pinned) tip.hidePopover(); };
  trigger.onfocus = () => { if (trigger.matches(":focus-visible")) show(); };
  trigger.onblur = () => tip.hidePopover();
  wrap.append(trigger, tip);
  return wrap;
}

function dismissHelp(event) {
  const tip = document.querySelector(".block-tip:popover-open");
  if (!tip) return;
  const trigger = tip.previousElementSibling;
  if (event.type === "scroll" && trigger.matches(":focus-visible")) {
    const rect = trigger.getBoundingClientRect();
    if (rect.top >= byId("toolbar").getBoundingClientRect().bottom && rect.bottom <= innerHeight) {
      tip.style.top = Math.max(8, Math.min(innerHeight - tip.offsetHeight - 8, rect.top - 12)) + "px";
      return;
    }
  }
  tip.hidePopover();
}
window.addEventListener("scroll", dismissHelp);
window.addEventListener("resize", dismissHelp);

async function previewSource(source, itemId, guide) {
  const context = targetSequence;
  const text = byId("sample").value;
  const block = {kind: "source", source: source.id, item_id: itemId};
  // 单独取样也能查看未添加或关闭的来源，不执行编辑中的模板。
  const history = source.history_projection && !itemId ? [{kind: "history"}] : [];
  const draft = {name: "单独预览材料", blocks: [...history, block, {kind: "input"}]};
  const result = node("div", null, "source-sample");
  result.setAttribute("role", "status");
  const contents = node("div", "读取中…", "source-text");
  const header = node("div", null, "source-heading");
  header.append(node("strong", (target.session_name || "当前伴侣") + " · 单项样本"), button("收起", () => result.remove()));
  result.append(header, contents);
  guide.querySelector(".source-sample")?.remove();
  guide.querySelector(".source-heading").after(result);
  try {
    const plan = await request("harness:turn-preview", {session_id: target.session_id,
      text: text.trim() ? text : "样例消息", assembly: {policy: "preset", option: "draft", draft}});
    if (context !== targetSequence || !result.isConnected) return;
    const rows = plan.materials.filter(item => item.source === source.id &&
      (itemId == null || item.item_id === itemId || item.status === "pending"));
    if (history.length) {
      const notes = plan.messages.filter(item => item.source === source.id && item.kind === "text");
      rows.unshift(...notes.map(item => ({text: excerpt(item)})));
    }
    contents.replaceChildren(...rows.map(item => {
      const body = item.status === "pending" ? "仅在正式聊天时生成" : item.text ?? "来源不允许预览正文";
      const row = node("div");
      if (item.item_id) row.append(node("small", item.item_id, "muted"));
      row.append(node("p", body));
      return row;
    }));
    if (!rows.length) contents.textContent = "本轮无材料";
  } catch (error) {
    if (context === targetSequence && result.isConnected) contents.textContent = "取样失败 · " + error.message;
  }
}

function sourceGuide(source, itemId) {
  const guide = node("div", null, "source-guide");
  const slot = slotName({kind: "materials", position: source.position});
  const header = node("div", null, "source-heading");
  header.append(node("strong", "默认位置 · " + slot));
  const restriction = !source.readable ? "来源不允许预览正文" : !source.preview ? "仅在正式聊天时生成" :
    !target.session_id ? "选择伴侣后可取样" : "";
  if (restriction) header.append(node("span", restriction, "muted"));
  else header.append(button("单独取样", () => previewSource(source, itemId, guide)));
  guide.append(header, node("p", source.help?.description ?? "此插件未提供材料说明。"));
  if (source.help?.usage) guide.append(node("p", source.help.usage));
  if (source.help?.example) {
    const example = node("div", null, "source-example");
    example.append(node("strong", "示例"), node("p", source.help.example));
    guide.append(example);
  }
  return guide;
}

function showChoiceSource() {
  const block = choices[byId("block-choice").value]?.block;
  const source = sources.find(item => item.id === block?.source);
  const panel = byId("choice-source");
  panel.replaceChildren();
  if (source) {
    const guide = sourceGuide(source);
    guide.append(node("p", "单独添加后可调整位置和开关，原位置不会重复带入。", "muted"));
    panel.append(guide);
  }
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
  select.replaceChildren(...choices.map((entry, index) => new Option(entry.title, String(index))));
  for (const slot of slots.filter(block => block.kind === "materials")) {
    const group = node("optgroup");
    group.label = slot.position === "before_history" ? "插件材料 · 默认在历史前" : "插件材料 · 默认在本轮输入前";
    for (const source of sources) {
      if (source.position !== slot.position ||
          added.some(block => block.kind === "source" && block.source === source.id && !block.item_id)) continue;
      const title = `${source.title}（${source.id}）`;
      group.append(new Option(title, String(choices.length)));
      choices.push({title, block: {kind: "source", source: source.id}});
    }
    if (group.childElementCount) select.append(group);
  }
  const found = choices.findIndex((entry) => entry.title === previous);
  if (found >= 0) select.value = String(found);
  showChoiceSource();
}

function insert(block) {
  const index = draft.blocks.findIndex((item) => item.kind === "input");
  const added = {enabled: true, ...structuredClone(block)};
  draft.blocks.splice(index < 0 ? draft.blocks.length : index, 0, added);
  expandedEditors.add(added);
  changeDraft();
  setAdding(false);
  editScroll = 0;
  renderBlocks();
  revealBlock(added);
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
  retryApply = false;
  draftKey = restored?.key ?? crypto.randomUUID();
  draft = structuredClone(source ?? record?.preset ?? {name: "新预设", generation: {},
    blocks: [{kind: "text", title: "提示词", role: "system", text: "", enabled: true}, ...slots]});
  draft.generation ??= {};
  draft.context_window_tokens ??= null;
  draft.reply_delivery ??= "auto";
  for (const field of Object.keys(fields)) draft.generation[field] ??= null;
  for (const block of draft.blocks) block.enabled ??= true;
  importIssues = draft.st_document?.extensions?.import_issues ?? [];
  dirty = Boolean(restored);
  byId("start").hidden = true;
  byId("editor").hidden = false;
  byId("name").value = draft.name;
  byId("reply-delivery").value = draft.reply_delivery ?? "auto";
  byId("window-limit").value = draft.context_window_tokens ?? "";
  byId("st-settings").hidden = !draft.st_document;
  byId("st-completion").value = restored?.completion ?? JSON.stringify(draft.st_document?.extensions?.st_chat_completion ?? {}, null, 2);
  byId("st-regex").value = restored?.regex ?? JSON.stringify(draft.st_document?.regex_scripts ?? [], null, 2);
  byId("variable-defaults").value = restored?.variables ?? JSON.stringify(draft.variables ?? draft.st_document?.variables ??
    {local: {}, global: {}}, null, 2);
  baseline = restored?.baseline ?? JSON.stringify(snapshot());
  if (restored && !stale() && baseline === JSON.stringify(snapshot())) forgetCurrent();
  const name = byId("name-label");
  const advanced = byId("preset-settings");
  advanced.open = Boolean(record && record.preset.name !== draft.name);
  if (record) advanced.querySelector(".preset-fields").prepend(name);
  else byId("add-controls").before(name);
  setAdding(false);
  showView(false);
  report("");
  clearPreview();
  renderGeneration();
  renderBlocks();
  renderStLayout();
  renderLibrary();
  renderResume();
}

function activePreset() {
  if (binding?.policy === "presets.preset") return library.presets.find(item => item.id === binding.option);
}

function stale() {
  return Boolean(selected && library.presets.find(item => item.id === selected.id)?.revision !== selected.revision);
}

function importDraft(preset) {
  loadDraft(null, preset);
  baseline = "";
  changeDraft();
}

function removeLegacyHistoryLimits(preset) {
  delete preset.history_window;
  for (const block of preset.blocks) if (block.kind === "history") delete block.recent;
}

function restoreDraft(state) {
  // 窗口中的旧草稿不经过导入接口。同步清理比较基准，避免撤回编辑后仍提示未保存。
  removeLegacyHistoryLimits(state.draft);
  if (state.baseline) {
    const original = JSON.parse(state.baseline);
    removeLegacyHistoryLimits(original.draft);
    state.baseline = JSON.stringify(original);
  }
  const current = library.presets.find(item => item.id === state.id);
  const original = state.id ? {id: state.id, revision: state.revision, preset: current?.preset ?? state.draft} : null;
  loadDraft(original, state.draft, state);
}

function selectPreset(record) {
  const pending = record && savedDrafts.find(item => item.session === target.session_id && item.id === record.id);
  if (pending) restoreDraft(pending);
  else if (record) loadDraft(record);
  else {
    selected = draft = draftKey = null;
    dirty = false;
    byId("editor").hidden = true;
    byId("start").hidden = false;
    byId("starter-list").replaceChildren(...library.presets.map(record => {
      const users = references(record).map(item => item.name);
      const use = button(record.preset.name, () => selectPreset(record));
      use.append(node("small", (users.length ? users.join("、") + "正在用" : "未应用") + "　›", "muted"));
      return use;
    }));
    renderLibrary();
    renderResume();
  }
}

function renderResume() {
  const others = savedDrafts.filter(item => item.key !== draftKey && item.session === target.session_id);
  byId("resume").replaceChildren(...others.map(item =>
    button("继续编辑 · " + (item.draft.name || "未命名草稿"), () => restoreDraft(item))));
}

async function openEditor() {
  report("");
  selected = draft = draftKey = null;
  dirty = false;
  savedDrafts = [];
  summaries.clear();
  library = {presets: [], references: []};
  byId("editor").hidden = byId("start").hidden = true;
  byId("resume").replaceChildren();
  byId("presets").replaceChildren();
  try {
    const [state, data] = await Promise.all([request("harness:page-state", {action: "get"}), request("harness:page-data")]);
    if (reloadContext || !await loadTarget()) return;
    library = data;
    savedDrafts = state?.drafts ?? [];
    selectPreset(activePreset());
  } catch (error) { report(error.message, true); }
  finally {
    if (!reloadContext && !draft && byId("start").hidden) {
      byId("notice").append(button("重新读取", () => void run(openEditor)));
    }
  }
}

function renderLibrary() {
  const picker = byId("presets");
  const initial = new Option(draft ? draft.name || "新草稿" : "选择已有预设", "");
  initial.disabled = true;
  const found = selected && library.presets.some(record => record.id === selected.id);
  picker.replaceChildren(...(!found ? [initial] : []),
    ...library.presets.map(record => new Option(record.preset.name, record.id)));
  picker.value = found ? selected.id : "";
  controls();
}

function references(record = selected) {
  return library.references.filter(item => item.option === record?.id);
}

function controls() {
  const refs = references();
  const shared = refs.some(item => item.id !== target.session_id);
  const conflict = stale();
  const copy = shared || conflict;
  const active = Boolean(selected && selected.id === activePreset()?.id);
  const name = target.session_name || "当前伴侣";
  const canSave = Boolean(draft && (dirty || !selected));
  const combined = canSave && target.session_id && (!active || copy);
  const apply = selected && !dirty && !active && binding;
  if (!selected && draft && byId("presets").options.length) byId("presets").options[0].textContent = draft.name || "新草稿";
  byId("active").textContent = !target.session_id ? "未选择伴侣" :
    !binding ? name + (working ? " · 读取中…" : " · 暂时无法核对编排") :
    name + (active && dirty && !conflict ? "仍用上次保存版" : "正在用") + " · " +
    (binding.status === "unavailable" ? "编排不可用" : activePreset()?.preset.name ?? binding.title ?? "基础编排");
  byId("references").textContent = conflict ? "原件已更新或删除 · 草稿可另存" :
    shared ? "这份预设由" + refs.map(item => item.name).join("、") + "使用" : "";
  byId("state").textContent = dirty ? "未保存 · 仅本窗口" : selected ? "已保存" : draft ? "新草稿" : "";
  byId("state").classList.toggle("unsaved", dirty);
  byId("state").classList.toggle("saved", !dirty && Boolean(selected));
  byId("save").textContent = copy ? "仅存副本" : combined ? "仅保存" : active ? "保存修改" : "保存预设";
  byId("save").classList.toggle("primary", !combined);
  byId("save").hidden = !canSave;
  byId("save").disabled = working || !canSave;
  byId("save-apply").hidden = !combined;
  byId("save-apply").disabled = working;
  byId("save-apply").textContent = copy ? "为" + name + "另存并应用" : "保存并应用给" + name;
  byId("save-shared").hidden = !shared || !dirty || conflict;
  byId("apply").hidden = !apply;
  byId("apply").disabled = working || !apply;
  byId("apply").textContent = (retryApply ? "重试应用给" : "应用给") + name;
  byId("discard").hidden = !dirty;
  byId("delete").disabled = working || !selected || dirty;
  for (const id of ["new","new-st","import","presets","options","start-new"]) {
    byId(id).disabled = working || (!draft && byId("start").hidden);
  }
  byId("start").inert = byId("resume").inert = working;
  byId("new-daily").disabled = byId("start-daily").disabled = working || !library.daily_instructions?.length;
  byId("duplicate").disabled = working || !draft;
  byId("export").disabled = working || !selected || dirty;
  byId("export-st").hidden = !draft?.st_document;
  byId("export-st").disabled = working || !draft;
  byId("read-variables").disabled = working || !target.session_id;
  byId("save-variables").disabled = working || !variableSnapshot;
  byId("preview").disabled = working || !draft || !target.session_id;
  byId("sample").readOnly = working;
  byId("fields").inert = working;
  byId("preview-list").inert = working;
  document.querySelector(".switch-view").hidden = !draft;
}
async function loadTarget(changed = false) {
  const session_id = target.session_id;
  const version = ++targetSequence;
  binding = null;
  sources = [];
  catalog = {facts: [], materials: [], generation: null};
  if (changed && draft) renderBlocks();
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
  finally {
    working = false;
    if (reloadContext) { reloadContext = false; void run(openEditor); }
    else controls();
  }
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
  return !dirty || await confirm("放弃「" + (draft.name || "未命名草稿") + "」的修改？",
    "只丢弃当前窗口里的这份草稿，已保存的预设不变。", "放弃修改");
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
      title: item.title, role: item.role, text: item.copy_text ?? item.text, copied_from: item.source})));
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
  byId("budget-note").textContent = "Token 总上限 " + (budget.window_tokens ?? "未知") +
    " · 预计输入 " + budget.estimated_input_tokens + " · 预留输出 " + (budget.reserved_output_tokens ?? "未知") +
    (budget.over_by ? " · 超出 " + budget.over_by + " Token" : "");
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
  byId("preview-status").textContent += " · 工具预计占用 " + budget.estimated_tool_tokens + " Token" +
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

function showView(preview) {
  byId("editor").classList.toggle("show-preview", preview);
  byId("edit-tab").setAttribute("aria-pressed", String(!preview));
  byId("preview-tab").setAttribute("aria-pressed", String(preview));
}
for (const id of ["edit-tab", "preview-tab"]) byId(id).onclick = () => {
  const preview = id === "preview-tab";
  if (preview === byId("editor").classList.contains("show-preview")) return;
  if (preview) editScroll = scrollY;
  showView(preview);
  window.scrollTo(0, preview ? 0 : editScroll);
};
function setAdding(open) {
  byId("add").setAttribute("aria-expanded", String(open));
  byId("add").textContent = open ? "收起" : "＋ 添加条目";
  byId("add-controls").hidden = !open;
}
byId("add").onclick = () => setAdding(byId("add-controls").hidden);
byId("start-new").onclick = () => byId("new").click();
byId("start-daily").onclick = () => byId("new-daily").click();
const menu = byId("library-actions");
menu.addEventListener("click", e => { if (e.target.closest("button,input")) menu.hidePopover(); });
menu.addEventListener("toggle", () => {
  if (!menu.matches(":popover-open")) return;
  const anchor = byId("options").getBoundingClientRect();
  menu.style.right = Math.max(8, innerWidth - anchor.right) + "px";
  menu.style.top = Math.max(8, Math.min(anchor.bottom + 6, innerHeight - menu.offsetHeight - 8)) + "px";
});
new ResizeObserver(() => {
  document.documentElement.style.setProperty("--toolbar-height", byId("toolbar").offsetHeight + "px");
}).observe(byId("toolbar"));
byId("fields").addEventListener("submit", event => event.preventDefault());
byId("fields").addEventListener("invalid", event => {
  showView(false);
  for (let parent = event.target.parentElement; parent; parent = parent.parentElement) {
    if (parent.tagName === "DETAILS") parent.open = true;
  }
}, true);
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
byId("block-choice").onchange = showChoiceSource;
byId("add-block").onclick = () => insert(choices[byId("block-choice").value].block);
byId("presets").onchange = () => {
  const record = library.presets.find(({id}) => id === byId("presets").value);
  if (record) selectPreset(record);
};
function forgetCurrent() {
  dirty = false;
  rememberDraft();
}
byId("discard").onclick = () => void run(async () => {
  if (!await discard()) return;
  await readLibrary();
  forgetCurrent();
  selectPreset(library.presets.find(record => record.id === selected?.id) ?? activePreset());
  report("已放弃修改");
});
byId("new").onclick = () => loadDraft();
byId("new-daily").onclick = () => loadDraft(null, {name: "日常相处", blocks: [...library.daily_instructions, ...slots]});
byId("new-st").onclick = () => void run(async () => {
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
  importDraft({...readDraftVariables(), name: `${draft.name} 副本`});
  report("已创建副本草稿");
});
async function applyPreset(record, session_id, justSaved = false) {
  report((justSaved ? "已保存 · " : "") + "正在应用…");
  let failure;
  try {
    await request("harness:turn-policy", {action: "set", session_id, policy: "preset", option: record.id});
  } catch (error) { failure = error; }
  if (reloadContext) return;
  await verifyApplication(record, failure);
}

async function verifyApplication(record, failure) {
  // 保存和应用是两个提交。即使响应丢失也先核对绑定，重试只做第二步。
  if (!await loadTarget()) {
    report("预设已保存，暂时无法核对应用结果。", true);
    byId("notice").append(button("重新读取", () => void run(() => verifyApplication(record, failure))));
    return;
  }
  if (activePreset()?.id !== record.id) {
    retryApply = true;
    report("已保存 · 尚未应用。" + (failure?.message ?? "请重试应用。"), true);
    return;
  }
  report("");
  try { await readLibrary(); }
  catch { report("已应用，暂时无法刷新使用者。", true); }
}

function savePreset(mode) {
  if (!byId("fields").reportValidity()) return;
  void run(async () => {
    const session = target.session_id;
    const preset = readDraftVariables();
    const old = selected;
    let copy = false;
    if (old) {
      const wasStale = stale();
      const previouslyShared = references().some(item => item.id !== session);
      await readLibrary();
      if (reloadContext) return;
      const users = references();
      const shared = users.some(item => item.id !== session);
      if (stale()) {
        if (!wasStale || mode === "shared") return;
        copy = true;
      } else if (mode === "shared") {
        if (!await confirm("更新共享原件？",
          "正在使用「" + old.preset.name + "」的伴侣：" + (users.map(item => item.name).join("、") || "无") +
          "。下一次聊天读取新内容。", "更新原件")) return;
      } else if (shared !== previouslyShared) {
        report("使用这份预设的伴侣已变化，请核对后再保存。", true);
        return;
      } else copy = shared;
    }
    if (reloadContext) return;
    if (copy && preset.name === old.preset.name) {
      const base = preset.name + " · " + (target.session_name || "副本");
      preset.name = base;
      for (let n = 2; library.presets.some(item => item.preset.name === preset.name); n++) preset.name = base + " " + n;
    }
    report("正在保存…");
    const {result} = await command("save", {id: copy ? undefined : old?.id,
      revision: copy ? undefined : old?.revision, preset});
    if (reloadContext) return;
    const saved = {id: result.id, revision: result.revision, preset};
    forgetCurrent();
    library.presets = [...library.presets.filter(item => item.id !== saved.id), saved];
    loadDraft(saved);
    if (mode === "apply") await applyPreset(saved, session, true);
    else {
      try { await readLibrary(); }
      catch { report("预设已保存，暂时无法刷新预设库。", true); }
    }
  });
}
byId("save").onclick = () => savePreset("only");
byId("save-apply").onclick = () => savePreset("apply");
byId("save-shared").onclick = () => savePreset("shared");
byId("apply").onclick = () => void run(() => applyPreset(selected, target.session_id));
byId("delete").onclick = () => void run(async () => {
  const title = selected.preset.name;
  if (!await confirm(`删除「${title}」？`, "已发布的聊天保留，模型调用 0 次。", "删除预设")) return;
  await command("delete", {id: selected.id, revision: selected.revision});
  library.presets = library.presets.filter(({id}) => id !== selected.id);
  selectPreset(activePreset());
  report("预设已删除");
});
byId("preview").onclick = () => {
  if (!byId("fields").reportValidity()) return;
  const sample = byId("sample");
  const text = sample.value;
  clearPreview();
  if (!text.trim()) {
    byId("preview-error").textContent = "请填写样例消息";
    sample.setAttribute("aria-invalid", "true");
    sample.focus();
    return;
  }
  void run(async () => {
    const captured = targetSequence;
    byId("preview-hint").textContent = "正在预览…";
    try {
      const plan = await request("harness:turn-preview", {session_id: target.session_id, text,
        assembly: {policy: "preset", option: selected?.id ?? "draft", draft: readDraftVariables()}});
      if (captured !== targetSequence) return;
      renderPreview(plan);
      previewPlan = plan;
      showOutline(plan);
      updateSummaries();
    } catch (error) {
      byId("preview-hint").textContent = "";
      byId("preview-error").textContent = error.message;
    }
  });
};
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
    if (imported?.format !== "harness-preset") {
      const {result} = await command("import_st", {document: imported});
      importDraft(result.preset);
      importIssues = result.issues;
      renderStLayout();
      report("已载入 ST 预设草稿，保存后可应用");
      return;
    }
    const preset = imported.preset;
    if (imported.version !== 1 || typeof preset?.name !== "string" || !Array.isArray(preset.blocks) ||
        preset.blocks.some((block) => !block || !slotName(block))) throw new Error("Harness 预设 JSON 格式无效");
    const {result} = await command("import_preset", {preset});
    importDraft(result);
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
