// 分组下显示的是插件提供的来源。用户单独控制它时才创建预设里的独立引用。
const summaries = new Map();
const summaryIcons = {role:"book-heart", text:"notebook-pen", history:"scroll-text", materials:"boxes",
  input:"arrow-up", source:"puzzle", projection:"sliders-horizontal"};
let dragging;

function blockName(block) {
  if (block.kind === "source") {
    const name = sources.find(source => source.id === block.source)?.title ?? block.source;
    return block.item_id ? name + " · " + block.item_id : name;
  }
  return block.title || slotName(block);
}

function groupedSources(group) {
  return sources.filter(source => source.position === group.position &&
    !draft.blocks.some(item => item.source === source.id && !item.item_id));
}

function materialRows(block) {
  return previewPlan.messages.filter(item => item.source === block.source &&
    (block.item_id ? item.item_id === block.item_id || item.status === "pending" :
      !draft.blocks.some(other => other.source === block.source && other.item_id && other.item_id === item.item_id)));
}

function excerpt(item) {
  if (item.status === "pending") return "仅正式聊天生成";
  if (item.text == null) return "正文不可预览";
  // 摘要只取一行，原始标签和调用回执保留在完整请求中。
  const text = item.copy_text ?? item.text.replace(/^<(?:system_card|material|preset|role|annotation)\b[^>]*>\s*/, "")
    .replace(/\s*<\/(?:system_card|material|preset|role|annotation)>$/, "");
  return text.trim().replace(/\s+/g, " ").slice(0, 180);
}

function summaryText(block, parent) {
  if (parent?.enabled === false) return "分组已关闭";
  if (block.enabled === false) return "已停用";
  switch (block.kind) {
    case "text": case "projection": return block.text.trim() || "点击填写正文";
    case "history": return draft.context_window_tokens == null
      ? "总 Token 上限跟随模型" : "预设总上限 · " + draft.context_window_tokens + " Token";
    case "input": return "当前消息或主动联系事件";
    case "role": return "当前角色自带的指令";
    case "materials": return summaries.get(block).row.querySelector(".group-sources") ? "" : "当前没有随组带入的来源";
    case "source": {
      const source = sources.find(item => item.id === block.source);
      if (!source) return "当前不可用";
      if (previewPlan) {
        const rows = materialRows(block);
        if (!rows.length) return "本次预览未带入";
        const notes = rows.filter(item => item.kind === "text");
        if (notes.length) {
          const current = rows.find(item => item.kind === "material");
          return (current ? excerpt(current) + " · " : "") + "历史标注 " + notes.length + " 处";
        }
        return rows.map(excerpt).join(" · ");
      }
      if (!source.readable) return "正文不可预览";
      if (!source.preview) return "仅正式聊天生成";
      return source.help?.description ?? "展开查看来源";
    }
    default: return "";
  }
}

function updateSummaries() {
  for (const [block, {label, parent}] of summaries) {
    label.textContent = summaryText(block, parent);
  }
}

function showOutline(plan) {
  byId("preview-hint").textContent = (dirty || !selected ? "草稿" : "预设") + " · 按请求顺序";
  byId("full-preview").hidden = false;
  const list = byId("outline");
  // 聚合连续历史，避免用大量记录挤掉后面的插件内容。
  let history, count;
  for (const [index, item] of plan.messages.entries()) {
    const isHistory = item.kind === "history";
    if (isHistory && history) {
      history.textContent = "聊天历史 · " + (++count) + " 条";
      continue;
    }
    const row = node("li");
    const label = node("strong", item.title || roleNames[item.role] || "消息");
    const link = button("", () => {
      byId("full-preview").open = true;
      byId("preview-list").children[index].scrollIntoView({block: "center"});
    });
    if (isHistory) {
      history = label;
      count = 1;
      label.textContent = "聊天历史 · 1 条";
    } else history = null;
    if (item.source) row.className = "plugin-item";
    link.append(label, node("span", excerpt(item), "muted"));
    row.append(link);
    list.append(row);
  }
  const missing = node("li", "未带入", "missing muted");
  for (const [block, {parent, row}] of summaries) {
    if (block.kind !== "source") continue;
    if (parent?.enabled !== false && block.enabled !== false && materialRows(block).length) continue;
    const reason = parent?.enabled === false ? slotName(parent) + "已关闭" : block.enabled === false ? "已停用" :
      sources.some(source => source.id === block.source) ? "本次预览无内容" : "来源不可用";
    const link = button("", () => {
      const toggle = row.querySelector(".entry-toggle");
      if (!expandedEditors.has(block)) toggle.click();
      revealBlock(block);
    });
    link.setAttribute("aria-label", "定位" + blockName(block) + " · " + reason);
    link.append(node("strong", blockName(block)), node("small", reason));
    missing.append(link);
  }
  if (missing.childElementCount) list.append(missing);
}

function revealBlock(block) {
  showView(false);
  const row = summaries.get(block)?.row;
  if (!row) return;
  row.scrollIntoView({block:"nearest"});
  const field = row.querySelector(".entry-body textarea:not([hidden])");
  (field?.getClientRects().length ? field : row.querySelector(".entry-toggle")).focus({preventScroll:true});
}

function refreshOrder(block) {
  const hadPreview = Boolean(previewPlan);
  changeDraft();
  renderBlocks();
  if (hadPreview) byId("preview-hint").textContent = "编排已更改，请重新预览";
  if (block) revealBlock(block);
}

function groupOptions(block, group) {
  const panel = node("div", null, "group-options");
  const members = groupedSources(group).map(source => source.title);
  panel.append(node("strong", slotName(group) + "已关闭"),
    node("p", "开启整组将一起启用 · " + members.join("、"), "muted"));
  const actions = node("div", null, "actions");
  const only = button("只加这一项", () => {
    draft.blocks.splice(draft.blocks.indexOf(group) + 1, 0, block);
    refreshOrder(block);
  });
  only.className = "primary";
  actions.append(only, button("开启整组", () => {
    group.enabled = true;
    refreshOrder(group);
  }));
  panel.append(actions);
  return panel;
}

function moveBlock(block, before) {
  if (block === before) return;
  const blocks = draft.blocks;
  const index = blocks.indexOf(block);
  if (index >= 0) blocks.splice(index, 1);
  blocks.splice(before ? blocks.indexOf(before) : blocks.length, 0, block);
  refreshOrder(block);
}

function dragHandle(row, block) {
  const handle = node("span", "", "grip");
  handle.draggable = true;
  handle.setAttribute("aria-hidden", "true");
  handle.ondragstart = event => {
    dragging = block;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", blockName(block));
  };
  handle.ondragend = () => { dragging = null; row.removeAttribute("data-drop"); };
  // 组内来源没有独立下标，落在来源上时以所属组为锚点。
  if (summaries.get(block).parent) return handle;
  row.ondragover = event => {
    if (!dragging || dragging === block) return;
    event.stopPropagation();
    event.preventDefault();
    const rect = row.getBoundingClientRect();
    row.dataset.drop = event.clientY < rect.top + rect.height / 2 ? "before" : "after";
  };
  row.ondragleave = event => { if (!row.contains(event.relatedTarget)) row.removeAttribute("data-drop"); };
  row.ondrop = event => {
    if (!dragging || !row.dataset.drop) return;
    event.preventDefault();
    const next = row.dataset.drop === "before" ? block : draft.blocks[draft.blocks.indexOf(block) + 1];
    row.removeAttribute("data-drop");
    const moved = dragging;
    dragging = null;
    moveBlock(moved, next);
  };
  return handle;
}

function positionTools(block, parent, source) {
  const actions = node("div", null, "actions positions");
  const select = node("select");
  select.setAttribute("aria-label", "调整" + blockName(block) + "的位置");
  select.add(new Option(parent ? "随分组 · 移动到…" : "移动到…", ""));
  for (const [index, candidate] of draft.blocks.entries()) {
    if (candidate !== block) select.add(new Option(blockName(candidate) + "之前", String(index)));
  }
  select.add(new Option("最末尾", "end"));
  select.onchange = () => { if (select.value) moveBlock(block, draft.blocks[select.value]); };
  actions.append(select);
  if (parent) return actions;
  const remove = () => {
    draft.blocks.splice(draft.blocks.indexOf(block), 1);
    refreshOrder();
  };
  if (block.kind === "source") {
    const whole = block.item_id && draft.blocks.find(item => item.source === block.source && !item.item_id);
    const group = whole || draft.blocks.find(item => item.kind === "materials" && item.position === source?.position);
    const returns = source && group && group.enabled !== false;
    const caption = !source ? "移除不可用引用" : !returns ? "恢复默认位置（不带入）" :
      block.enabled === false ? "启用并恢复默认位置" : "恢复默认位置";
    actions.append(button(caption, remove));
  } else if (block.kind !== "input") {
    const drop = button("移除", remove);
    drop.className = "danger";
    actions.append(drop);
  }
  return actions;
}

function arrangementRow(block, index, parent) {
  const row = node("li", null, parent ? "entry inherited" : "entry");
  const source = block.kind === "source" && sources.find(item => item.id === block.source);
  const title = blockName(block);
  const heading = node("div", null, "entry-top");
  const name = node("strong", title);
  if (source && !parent) name.append(node("small", "单独放置", "placement"));
  const summary = node("span", "", "excerpt muted");
  summaries.set(block, {label:summary, parent, row});
  const caption = node("span", null, "block-caption");
  caption.append(name, summary);
  const body = node("div", null, "entry-body");
  const toggle = button("", () => {
    if (body.hidden) expandedEditors.add(block);
    else expandedEditors.delete(block);
    expand();
  });
  toggle.className = "entry-toggle";
  const icon = node("span", null, "entry-icon " + summaryIcons[block.kind]);
  icon.setAttribute("aria-hidden", "true");
  toggle.append(icon, caption);
  const checked = node("input");
  checked.type = "checkbox";
  checked.setAttribute("aria-label", "带入" + title);
  checked.checked = block.enabled !== false && parent?.enabled !== false;
  checked.disabled = block.kind === "input" || parent?.enabled === false;
  checked.onchange = () => {
    block.enabled = checked.checked;
    if (parent) draft.blocks.splice(draft.blocks.indexOf(parent) + 1, 0, block);
    if (parent || block.kind === "materials" || block.kind === "source") refreshOrder(block);
    else changeDraft();
  };
  heading.append(dragHandle(row, block), toggle, helpButton(block, index), checked);
  row.append(heading);
  function expand() {
    body.hidden = !expandedEditors.has(block);
    toggle.setAttribute("aria-expanded", String(!body.hidden));
  }
  body.addEventListener("invalid", () => { expandedEditors.add(block); expand(); }, true);
  expand();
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
  } else if (block.kind === "history") {
    body.append(button("设置总 Token 上限", () => {
      byId("preset-settings").open = true;
      const limit = byId("window-limit");
      limit.scrollIntoView({block:"center"});
      limit.focus({preventScroll:true});
    }));
    if (sources.some(item => item.history_projection) || draft.history_projection != null) body.append(historyOptions());
  } else if (block.kind === "source") {
    if (parent?.enabled === false) body.append(groupOptions(block, parent));
    body.append(node("p", [block.source, block.item_id, !source ? "当前不可用" : ""]
      .filter(Boolean).join(" · "), "muted"));
    if (source) body.append(sourceGuide(source, block.item_id));
    if (source?.history_projection && !draft.blocks.some(item => item.kind === "history")) body.append(historyOptions());
  }
  body.append(positionTools(block, parent, source));
  row.append(body);
  if (block.kind === "materials") {
    const group = node("ol", null, "group-sources");
    for (const item of groupedSources(block)) {
      group.append(arrangementRow({kind:"source", source:item.id, enabled:true}, index + "-" + group.childElementCount, block));
    }
    if (group.childElementCount) row.append(group);
  }
  return row;
}

function historyOptions() {
  const states = {auto: "自动 · 有随消息模板时优先用模板", on: "始终带入 · 可与模板叠加", off: "不带入插件标注"};
  const choice = draft.history_projection == null ? "auto" : draft.history_projection ? "on" : "off";
  return label("插件历史标注", picker(states, choice, value => {
    draft.history_projection = value === "auto" ? null : value === "on";
  }));
}

function renderBlocks() {
  summaries.clear();
  byId("blocks").replaceChildren(...draft.blocks.map((block, i) => arrangementRow(block, i)));
  renderChoices();
  updateSummaries();
}
