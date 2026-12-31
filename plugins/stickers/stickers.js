"use strict";
const $ = id => document.getElementById(id);
const waiting = new Map();
let context = {}, library = {items:[], lores:[]}, managed = false, current = null, queue = [];
let selectedLore = null, selectedTags = new Set(), selected = new Set();
let tab = "all", importing = false, organizing = false, uploading = false;
let category = "";
let loadState = "idle", loadError = "", revision = 0, visibleItems = [];
// 只在这次打开的页面里保留改动。重新读取图库时，未改的字段仍跟随已存值。
const drafts = new Map(), editingLore = new Map();
const sections = {
  selection: {panel:"selection-fields", button:"save-selection",
    fields:["candidate-suggestions","candidate-count","candidate-vision","candidate-order","word-weight","pair-weight"]},
  picture: {panel:"editor", button:"save-item",
    fields:["name","description","item-category","tags","favorite","requires-lore","audience"]},
  lore: {panel:"lore-editor", button:"save-lore",
    fields:["lore-name","meaning","lore-audience","aliases","example","avoid","reading","cite"]},
};
function readField(id) {
  const field = $(id);
  if (field.classList.contains("choices")) return field.hidden ? null : values(id);
  return field.type === "checkbox" ? field.checked : field.value;
}
function updateEdits(group) {
  const {fields, key, saved, button} = sections[group];
  const pending = {};
  for (const id of fields) {
    const value = readField(id);
    if (JSON.stringify(value) !== JSON.stringify(saved[id])) pending[id] = value;
  }
  const dirty = Boolean(Object.keys(pending).length);
  if (dirty) drafts.set(key, pending);
  else drafts.delete(key);
  $(group+"-state").textContent = dirty ? "未保存 · 仅本页" : "";
  $("discard-"+group).hidden = !dirty;
  $(button).disabled = !dirty;
  if (group === "selection" && dirty) {
    const hints = [];
    if ("candidate-suggestions" in pending) hints.push("表情线索当前" + (saved["candidate-suggestions"] ? "开启" : "关闭"));
    if ("candidate-count" in pending) hints.push("当前 " + saved["candidate-count"] + " 张");
    if ("candidate-vision" in pending) hints.push($("candidate-vision").querySelector('[value="'+saved["candidate-vision"]+'"]').textContent);
    if (hints.length) $("selection-state").textContent += " · " + hints.join("、");
  }
}
function bindEdits(group, key) {
  const section = sections[group];
  section.key = key;
  section.saved = Object.fromEntries(section.fields.map(id => [id, readField(id)]));
  for (const [id,value] of Object.entries(drafts.get(key) || {})) {
    const field = $(id);
    if (Array.isArray(value)) {
      if (field.hidden) $("convert-scope").click();
      scope(id,value);
      field.dataset.edited = "true";
    } else if (field.type === "checkbox") field.checked = value;
    else field.value = value;
  }
  updateEdits(group);
}
for (const [group,section] of Object.entries(sections)) {
  const edited = event => {
    if (!section.fields.some(id => $(id).contains(event.target))) return;
    status("");
    updateEdits(group);
  };
  $(section.panel).addEventListener("input", edited);
  $(section.panel).addEventListener("change", edited);
  $("discard-"+group).onclick = async () => {
    if (!await ask("放弃这一项的修改？其他未保存内容会保留。")) return;
    drafts.delete(section.key);
    if (group === "selection") displaySelection(library.selection);
    else detail(library.items.find(item => item.id === current));
    status("");
  };
}
function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function status(text, error = false) {
  $("notice").textContent = text;
  $("notice").dataset.error = String(error);
}
function on(id, fn) {
  $(id).onclick = async () => {
    try { await fn(); }
    catch (error) {
      const group = Object.keys(sections).find(name => sections[name].button === id);
      if (group) $(group+"-state").textContent = "未保存 · " + error.message;
      else status(error.message, true);
    }
  };
}
function request(type, data = {}) {
  const id = crypto.randomUUID();
  return new Promise((resolve, reject) => {
    waiting.set(id, {resolve, reject});
    parent.postMessage({type:"harness:"+type, request_id:id, session_id:context.session_id, ...data},"*");
  });
}

function showEmoji(show) {
  $("emoji-picker").hidden = !show;
  $("stickers").hidden = show;
  $("show-emoji").setAttribute("aria-pressed", String(show));
  $("show-stickers").setAttribute("aria-pressed", String(!show));
}

on("show-emoji", () => showEmoji(true));
on("show-stickers", async () => {
  showEmoji(false);
  if (loadState === "idle") await refresh();
});

setupEmojiPicker(text => request("draft-insert", {text}));
async function command(args, message = false) {
  const result = await request("command", {command:message ? "message" : context.session_id ? "edit" : "manage",
    arguments:args, ...(message ? {message_id:context.message_id} : {})});
  return result.result;
}
function split(text) { return [...new Set(text.split(/[,，、\n]/).map(v=>v.trim()).filter(Boolean))]; }
function values(id) {
  return Array.from($(id).querySelectorAll("input:checked"), checkbox => checkbox.value);
}
function option(text,value) { const node=el("option",text); node.value=value; return node; }
function scope(id, chosen) {
  const box = $(id);
  const options = [{id: "*", name: "所有伴侣"}, ...(context.image_companions || [])];
  box.replaceChildren(...options.map(item => {
    const label = el("label");
    const check = el("input");
    check.type = "checkbox";
    check.value = item.id;
    check.checked = chosen.includes(item.id) && (item.id === "*" || !chosen.includes("*"));
    check.onchange = () => {
      if (!check.checked) return;
      for (const other of box.querySelectorAll("input")) {
        if (other !== check && (item.id === "*" || other.value === "*")) other.checked = false;
      }
    };
    label.append(check, document.createTextNode(item.name));
    return label;
  }));
}
function imageExclusions(item) {
  const saved = item.audience;
  const legacy = Array.isArray(saved) && saved.length > 0 && !saved.includes("*");
  const excluded = legacy
    ? (context.image_companions || []).filter(person => !saved.includes(person.id)).map(person => person.id)
    : saved.excluded || [];
  scope("audience", excluded);
  const box = $("audience"), convert = $("convert-scope");
  box.hidden = legacy;
  box.dataset.edited = "false";
  box.onchange = () => { box.dataset.edited = "true"; };
  convert.hidden = !legacy;
  $("scope-hint").textContent = legacy
    ? "沿用旧设置，仅允许：" + saved.map(id => context.image_companions?.find(person => person.id === id)?.name || id).join("、")
    : "未勾选的伴侣都可以发，包括以后新增的伴侣。";
  convert.onclick = () => {
    box.hidden = false;
    convert.hidden = true;
    box.dataset.edited = "true";
    $("scope-hint").textContent = "保存后按下方名单排除，以后新增的伴侣也可以发。";
    updateEdits("picture");
  };
}
on("confirm-cancel",()=> $("confirm").close("cancel"));
on("confirm-ok",()=> $("confirm").close("ok"));
function ask(text) {
  $("confirm-text").textContent=text;
  const dialog=$("confirm"); dialog.returnValue="cancel"; dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener("close",()=>resolve(dialog.returnValue==="ok"),{once:true}));
}
const thumb = id => "/native/plugins/stickers/images/"+encodeURIComponent(id)+"/thumbnail";
async function refresh() {
  const requestRevision = ++revision;
  loadState = "loading";
  render();
  try {
    const result = await request("page-data");
    if (requestRevision !== revision) return false;
    library = result;
    for (const id of ["import-category", "bulk-category", "item-category"]) {
      const select = $(id), previous = select.value;
      select.replaceChildren(option("按标签归类", ""), ...result.categories.map(name => option(name, name)));
      select.value = previous;
    }
    selected = new Set([...selected].filter(id => library.items.some(item => item.id === id)));
    loadState = "ready";
    $("enabled").checked = result.enabled;
    displaySelection(result.selection);
  } catch (error) {
    if (requestRevision !== revision) return false;
    loadState = "error";
    loadError = error.message;
  }
  render();
  return loadState === "ready";
}

function selectionSummary() {
  const count = selected.size;
  $("selection-count").textContent = count ? "已选 " + count + " 张" : "选择要整理的表情";
  $("bulk-fields").hidden = !count;
  const allSelected = visibleItems.length && visibleItems.every(item => selected.has(item.id));
  $("select-all").textContent = allSelected ? "取消选择当前结果" : "选中当前结果";
  $("select-all").disabled = !visibleItems.length;
}

function render() {
  const ready = loadState === "ready";
  const item = library.items.find(p => p.id === current);
  if (ready && !item) current = null;
  const inDetail = ready && Boolean(item);
  const managing = managed && !inDetail;
  $("heading").textContent = managed ? "表情库" : "表情";
  $("count").textContent = ready && !inDetail ? library.items.length + " 张" : "";
  $("browse").hidden = inDetail;
  $("detail").hidden = !inDetail;
  $("manage").hidden = context.image_mode === "manage" || inDetail;
  $("manage").textContent = managed ? "返回选图" : "管理表情";
  $("organize").hidden = !managing || !ready || !library.items.length;
  $("organize").textContent = organizing ? "完成整理" : "整理";
  $("organize").setAttribute("aria-expanded", String(organizing));
  $("import-toggle").hidden = !managing;
  $("import-toggle").textContent = importing ? "收起导入" : "导入表情";
  $("import-toggle").setAttribute("aria-expanded", String(importing));
  $("tools").hidden = inDetail || !importing;
  $("preferences").hidden = !managing || !context.session_id || !ready;
  $("enabled-label").textContent = "允许" + (context.session_name || "当前伴侣") + "主动发表情";
  $("message-actions").hidden = context.image_mode !== "message";
  $("bulk-panel").hidden = !managing || !organizing || !ready;
  if (inDetail) { detail(item); return; }

  const grid = $("grid"), stateBox = $("library-state");
  grid.replaceChildren();
  grid.hidden = true;
  stateBox.hidden = false;
  $("retry").hidden = loadState !== "error";
  const emptyLibrary = ready && !library.items.length;
  $("first-import").hidden = !emptyLibrary || importing || managed || context.image_mode !== "picker";
  $("category-panel").hidden = !ready || emptyLibrary;
  document.querySelector(".filters").hidden = !ready || emptyLibrary;
  if (!ready) {
    $("state-text").textContent = loadState === "error" ? loadError : "正在读取图库…";
    return;
  }
  for (const button of $("tabs").children) {
    button.setAttribute("aria-pressed", String(button.dataset.tab === tab));
  }
  const tags = [...new Set(library.items.flatMap(i => i.tags))].sort();
  $("categories").replaceChildren(...["", ...library.categories].map(name => {
    const button = el("button", name || "全部心情");
    button.setAttribute("aria-pressed", String(category === name));
    button.onclick = () => { category = name; render(); };
    return button;
  }));
  selectedTags = new Set([...selectedTags].filter(tag => tags.includes(tag)));
  $("tag-panel").hidden = !tags.length;
  $("tag-summary").textContent = selectedTags.size ? "细分标签（已选 " + selectedTags.size + "）" : "细分标签";
  $("tag-list").replaceChildren(...tags.map(t => option(t,t)));
  $("filters").replaceChildren(...tags.map(tag => {
    const button = el("button", tag);
    button.setAttribute("aria-pressed", String(selectedTags.has(tag)));
    button.onclick = () => {
      if (selectedTags.has(tag)) selectedTags.delete(tag); else selectedTags.add(tag);
      render();
    };
    return button;
  }));
  const q = $("search").value.trim().toLowerCase();
  $("clear-filters").hidden = !(category || q || selectedTags.size || tab !== "all");
  visibleItems = library.items.filter(i => {
    const terms = [i.name, i.description, i.category, ...i.tags, ...i.lores.flatMap(l => [l.name, ...l.aliases, l.meaning, l.reading])];
    return (!category || i.category === category) && (tab !== "recent" || i.recent) && (tab !== "fav" || i.favorite)
      && [...selectedTags].every(t => i.tags.includes(t)) && terms.some(t => t.toLowerCase().includes(q));
  }).sort((a,b) => b.recent - a.recent || b.favorite - a.favorite);
  selectionSummary();
  if (!visibleItems.length) {
    let empty = "没有符合当前筛选条件的表情";
    if (!library.items.length) {
      empty = "图库里还没有表情";
      stateBox.hidden = importing;
    }
    else if (!category && !q && !selectedTags.size && tab === "fav") empty = "还没有收藏的表情";
    else if (!category && !q && !selectedTags.size && tab === "recent") empty = "还没有发送过表情";
    $("state-text").textContent = empty;
    return;
  }
  stateBox.hidden = true;
  grid.hidden = false;
  for (const item of visibleItems) {
    const tile = el("div");
    tile.className = "tile";
    const b = el("button"), img = el("img");
    img.src = thumb(item.id); img.alt = item.description || item.name; img.loading = "lazy";
    b.append(img, el("span",item.name)); b.title = item.description || item.name;
    tile.append(b);
    if (drafts.has("picture:"+item.id) || [...drafts.keys()].some(key => key.startsWith("lore:"+item.id+":"))) {
      tile.append(el("small","未保存"));
    }
    if (managing && organizing) {
      const check = el("input");
      check.type = "checkbox"; check.checked = selected.has(item.id);
      check.setAttribute("aria-label", "选择 " + item.name);
      tile.classList.toggle("selected",check.checked);
      check.onchange = () => {
        if (check.checked) selected.add(item.id); else selected.delete(item.id);
        tile.classList.toggle("selected",check.checked);
        selectionSummary();
      };
      b.onclick = () => check.click();
      tile.append(check);
    } else {
      b.onclick = () => {
        if (!managed && context.image_mode === "picker") choose(item,null); else openItem(item.id);
      };
      if (!managed && context.image_mode === "picker" && item.lores.length) {
        const lore = el("button","选梗");
        lore.className = "pick-lore"; lore.onclick = () => openItem(item.id); tile.append(lore);
      }
    }
    grid.append(tile);
  }
}
function openItem(id) { current=id; selectedLore=context.draft_image?.id===id ? context.draft_image.lore : null; render(); }
function choose(item,lore) {
  request("image-choose",{id:item.id,name:item.name,lore}).catch(e=>status(e.message));
}
function people(ids) {
  if (ids.includes("*")) return "所有伴侣";
  return ids.map(id => context.image_companions?.find(person => person.id === id)?.name || "原伴侣").join("、");
}
function displayScopes(item) {
  const saved = item.audience;
  const exclude = saved.excluded ?? [];
  let senders = "所有伴侣";
  if (Array.isArray(saved) && saved.length) senders = people(saved);
  else if (exclude.includes("*")) senders = "仅自己手动发";
  else if (exclude.length) senders = "除" + people(exclude) + "以外的伴侣";
  $("picture-scope").textContent = senders + (item.requires_lore && !exclude.includes("*") ? " · 要知道梗" : "");
  const lore = item.lores.find(row => row.id === selectedLore) ?? (item.lores.length === 1 ? item.lores[0] : null);
  $("known-scope").hidden = !item.lores.length;
  $("meaning-scope").textContent = lore ? people(lore.audience) :
    item.lores.map(row => row.name + " · " + people(row.audience)).join(" / ");
}
function detail(item) {
  $("item-title").textContent=item.name;
  $("preview").src=thumb(item.id); $("preview").alt=item.description||item.name;
  $("readings").replaceChildren();
  if (!item.lores.some(row => row.id === selectedLore)) selectedLore = null;
  displayScopes(item);
  for (const l of [{id:null,name:"按当前聊天理解"},...item.lores]) {
    const label=el("label"),radio=el("input"); radio.type="radio";radio.name="meaning";radio.checked=(selectedLore??null)===l.id;
    radio.onchange=()=>{selectedLore=l.id; displayScopes(item);};
    const text = el("span",l.name);
    if (l.meaning) text.append(el("small",l.meaning));
    if (l.reading) text.append(el("small",l.reading));
    label.append(radio,text);
    if (l.source_message && l.origin===context.session_id) {
      const source=el("button","查看出处"); source.onclick=()=>parent.postMessage({type:"harness:locate",session_id:l.origin,message_id:l.source_message},"*");
      text.append(source);
    }
    $("readings").append(label);
  }
  $("choose").hidden=context.image_mode==="manage"; on("choose",()=>choose(item,selectedLore));
  $("name").value=item.name; $("description").value=item.description; $("tags").value=item.tags.join("，");
  $("favorite").checked=item.favorite; $("requires-lore").checked=item.requires_lore;
  $("item-category").value = item.manual_category || "";
  imageExclusions(item);
  bindEdits("picture", "picture:"+current);
  $("existing").replaceChildren(option("新建梗",""),...library.lores.map(l=>option(l.name,l.id)));
  const last = editingLore.get(current);
  if (last && library.lores.some(row => row.id === last)) $("existing").value = last;
  $("lore-editor").hidden=!context.session_id;
  $("cite-box").hidden=context.image_mode!=="message";
  loadLore();
}
function loadLore() {
  editingLore.set(current,$("existing").value);
  const l=library.lores.find(l=>l.id===$("existing").value);
  const item=library.items.find(p=>p.id===current);
  $("lore-name").value=l?.name??""; $("meaning").value=l?.meaning??""; $("example").value=l?.example??"";
  $("avoid").value=l?.avoid??""; $("aliases").value=l?.aliases.join("，")??"";
  scope("lore-audience",l?.audience??[context.session_id]);
  $("reading").value=item?.lores.find(row=>row.id===l?.id)?.reading??"";
  $("reuse").hidden=!l; $("unlink").hidden=!item?.lores.some(row=>row.id===l?.id);
  $("cite").checked = false;
  bindEdits("lore", "lore:"+current+":"+$("existing").value);
}
function addFiles(files) {
  if (!files.length || uploading) return;
  showEmoji(false);
  for (const file of files) queue.push({file,url:URL.createObjectURL(file),state:"待导入"});
  current = null;
  importing = true;
  organizing = false;
  status("");
  renderQueue();
  render();
}
function renderQueue() {
  $("queue").replaceChildren(...queue.map(entry => {
    const row = el("div"), img = el("img");
    img.src = entry.url; img.alt = "";
    row.append(img, el("span",entry.file.name), el("small",entry.state));
    return row;
  }));
  $("import-actions").hidden = !queue.length;
  $("upload").disabled = uploading || !queue.some(e => !e.done);
  $("clear-queue").disabled = uploading;
}
function clearQueue() {
  for (const entry of queue) URL.revokeObjectURL(entry.url);
  queue = [];
  $("import-tags").value = "";
  $("import-category").value = "";
  renderQueue();
}
on("clear-queue",()=>{ clearQueue(); if (!managed) { importing=false; render(); } });
on("first-import",() => $("files").click());
on("pick-files",() => $("files").click());
on("retry",refresh);
on("import-toggle",() => {
  importing = !importing; organizing = false; render();
  if (importing) $("pick-files").focus();
});
on("organize",() => {
  organizing = !organizing; importing = false; selected.clear(); render();
});
on("select-all",() => {
  const remove = visibleItems.every(item => selected.has(item.id));
  for (const item of visibleItems) {
    if (remove) selected.delete(item.id); else selected.add(item.id);
  }
  render();
});
$("files").onchange = e => { addFiles(e.target.files); e.target.value = ""; };
function canImport() {
  return managed || (context.image_mode === "picker" && !library.items.length && loadState === "ready");
}
document.addEventListener("dragover",e => {
  if (canImport() && e.dataTransfer.types.includes("Files")) e.preventDefault();
});
document.addEventListener("drop",e => {
  if (!canImport() || !e.dataTransfer.files.length) return;
  e.preventDefault(); addFiles(e.dataTransfer.files);
});
document.addEventListener("paste",e => {
  const files = [...e.clipboardData.items].filter(i => i.kind === "file").map(i => i.getAsFile()).filter(Boolean);
  if (canImport() && files.length) { e.preventDefault(); addFiles(files); }
});
on("upload",async () => {
  if (uploading) return;
  uploading = true;
  const session = context.session_id, batch = queue;
  const tags = split($("import-tags").value);
  const importCategory = $("import-category").value;
  let added = 0, duplicates = 0, failed = 0;
  renderQueue();
  try {
    for (const entry of batch.filter(r => !r.done)) {
      if (batch !== queue || session !== context.session_id) return;
      try {
        const result = entry.importResult ??= await request("image-import",{file:entry.file,filename:entry.file.name});
        if (batch !== queue || session !== context.session_id) return;
        const setCategory = !result.duplicate && importCategory;
        if (tags.length || setCategory) await command({action:"bulk",ids:[result.id],add:tags,
          ...(setCategory ? {category:importCategory} : {})});
        entry.state = result.duplicate ? "已在库中" : "已导入";
        entry.done = true;
        if (result.duplicate) duplicates++; else added++;
      } catch (error) {
        failed++;
        entry.state = entry.importResult ? "图片已入库，标签或分类保存失败 · " + error.message : error.message;
      }
      renderQueue();
    }
    if (batch !== queue || session !== context.session_id) return;
    if (added || duplicates || batch.some(entry => entry.importResult)) resetFilters();
    const summary = [added && "已导入 " + added + " 张", duplicates && duplicates + " 张已在库中",
      failed && failed + " 张未完成，可在下方查看原因并重试"].filter(Boolean).join("，");
    const refreshed = await refresh();
    if (batch === queue && session === context.session_id) {
      status(summary + (refreshed ? "" : "。图库暂未刷新。"), Boolean(failed) || !refreshed);
    }
    if (refreshed && batch === queue && batch.every(entry => entry.done)) {
      clearQueue(); importing = false; render();
    }
  } finally {
    uploading = false;
    renderQueue();
  }
});
on("manage",() => { managed = !managed;current = null;importing = organizing = false;render(); });
on("back",() => { current = null;render(); });
$("search").oninput = render;
function resetFilters() {
  tab = "all"; category = ""; selectedTags.clear(); $("search").value = ""; $("tag-panel").open = false;
}
on("clear-filters", () => { resetFilters(); render(); });
$("tabs").onclick = e => {
  if (!e.target.dataset.tab) return;
  tab = e.target.dataset.tab;
  render();
};
$("existing").onchange = loadLore;
async function save(args, message, fromMessage = false) {
  const session = context.session_id;
  const group = sections[args.action];
  const key = group?.key;
  if (group) {
    $(group.panel).inert = true;
    $(args.action+"-state").textContent = "保存中…";
  }
  try { await command(args, fromMessage); }
  finally { if (group) $(group.panel).inert = false; }
  if (session !== context.session_id) return;
  if (key && !args.reuse) drafts.delete(key);
  if (args.action === "remove") {
    drafts.delete("picture:"+args.id);
    for (const id of drafts.keys()) if (id.startsWith("lore:"+args.id+":")) drafts.delete(id);
    editingLore.delete(args.id);
  }
  status(message);
  if (!await refresh() && session === context.session_id) status(message + "，图库暂未刷新。", true);
}
on("save-item",()=>save({action:"picture",id:current,name:$("name").value,description:$("description").value,
  tags:split($("tags").value),category:$("item-category").value || null,...($("audience").dataset.edited === "true" ? {excluded:values("audience")} : {}),
  favorite:$("favorite").checked,requires_lore:$("requires-lore").checked}, "表情资料已保存"));
on("remove",async()=>{if(await ask("从图库移除这张表情？已发送的聊天图片保留。")) await save({action:"remove",id:current}, "表情已从图库移除");});
const priorityNames = {less: "少发反馈", match: "文字相关度", rotation: "轮换"};
for (const first of Object.keys(priorityNames)) {
  for (const second of Object.keys(priorityNames).filter(key => key !== first)) {
    const third = Object.keys(priorityNames).find(key => key !== first && key !== second);
    const order = [first, second, third];
    $("candidate-order").append(option(order.map(key => priorityNames[key]).join(" → "), order.join(",")));
  }
}
function displaySelection(settings, draft = false) {
  $("candidate-suggestions").checked = settings.suggestions;
  $("candidate-count").value = settings.count;
  $("candidate-vision").value = settings.vision;
  $("candidate-order").value = settings.order.join(",");
  $("word-weight").value = settings.word_weight;
  $("pair-weight").value = settings.pair_weight;
  if (draft) updateEdits("selection");
  else bindEdits("selection","selection");
}
on("selection-defaults", () => {
  status("");
  displaySelection(library.selection_defaults, true);
});
on("save-selection", async () => {
  const button = $("save-selection");
  button.disabled = true;
  try {
    const numbers = ["candidate-count", "word-weight", "pair-weight"].map(id => $(id).valueAsNumber);
    if (!numbers.every(value => Number.isSafeInteger(value) && value > 0)) throw new Error("请填写浏览器可准确表示的正整数");
    const [count, word_weight, pair_weight] = numbers;
    await save({action:"selection", selection:{count, word_weight, pair_weight, vision:$("candidate-vision").value,
      suggestions:$("candidate-suggestions").checked, order:$("candidate-order").value.split(",")}},
      "挑选设置已保存，下次聊天时生效");
  } finally { button.disabled = !drafts.has("selection"); }
});
on("enabled",async()=> {
  const session = context.session_id;
  const enabled = $("enabled").checked;
  $("enabled").disabled = true;
  $("enabled-state").textContent = "保存中…";
  try {
    await command({action:"enabled",value:enabled});
    if (session !== context.session_id) return;
    library.enabled = enabled;
    $("enabled-state").textContent = enabled ? "已开启 · 立即生效" : "已关闭 · 立即生效";
  } catch (error) {
    if (session !== context.session_id) return;
    $("enabled").checked = library.enabled;
    $("enabled-state").textContent = error.message;
  } finally { $("enabled").disabled = false; }
});
function bulk(args){if(!selected.size) throw new Error("请先勾选表情");return save({action:"bulk",ids:[...selected],...args}, "已更新 " + selected.size + " 张表情");}
on("add-tags",()=>bulk({add:split($("bulk-tags").value)}));
on("remove-tags",()=>bulk({remove:split($("bulk-tags").value)}));
on("apply-scope",()=>bulk({excluded:values("bulk-audience")}));
on("apply-category",()=>bulk({category:$("bulk-category").value || null}));
on("rename-tag",async()=>{if(await ask("将全部表情上的「"+$("old-tag").value+"」改为「"+($("new-tag").value||"移除")+"」？")) {
  selectedTags.clear();await save({action:"rename_tag",old:$("old-tag").value,new:$("new-tag").value}, "图库标签已更新");}});
on("save-lore",async()=>{
  const existing=library.lores.find(l=>l.id===$("existing").value);
  const args={action:"lore",id:current,lore:existing?.id,name:$("lore-name").value,meaning:$("meaning").value,
    audience:values("lore-audience"),aliases:split($("aliases").value),reading:$("reading").value,example:$("example").value,
    avoid:$("avoid").value,cite:$("cite").checked};
  if (!args.name.trim() || !args.meaning.trim() || !args.audience.length) throw new Error("请填写梗名、背景并选择知情范围");
  const before=existing?.audience??[context.session_id];
  if (args.audience.some(s=>!before.includes(s)) && !before.includes("*")) {
    const names=args.audience.map(id=>id==="*"?"所有伴侣":context.image_companions.find(s=>s.id===id)?.name??id);
    const readings=library.items.flatMap(item=>{
      const reading=item.id===current ? args.reading : item.lores.find(l=>l.id===existing?.id)?.reading;
      return reading ? [item.name+"："+reading] : [];
    });
    const shared=[args.name,...args.aliases,args.meaning,args.example,args.avoid,...readings].filter(Boolean);
    if(!await ask("将对"+names.join("、")+"分享以下用法\n"+shared.join("\n"))) return;
  }
  const cite=context.image_mode==="message" && args.cite;
  if (cite) args.media=context.image_part.media_id;
  await save(args, "梗已保存", cite);
});
on("reuse",()=>save({action:"lore",id:current,lore:$("existing").value,reading:$("reading").value,reuse:true}, "已关联已有的梗"));
on("unlink",()=>save({action:"unlink",id:current,lore:$("existing").value}, "已解除这张图与梗的关联"));
on("collect",async()=>{const r=await command({action:"collect",media:context.image_part.media_id},true);
  const message = r.duplicate ? "这张图已在图库中" : "已存为表情";
  const refreshed = await refresh();
  if (refreshed) openItem(r.id);
  status(message + (refreshed ? "" : "，图库暂未刷新。"), !refreshed);
});
for(const [id,action] of [["once","once"],["less","less"]]) on(id,async()=>{
  if(action==="less") await command({action:"collect",media:context.image_part.media_id},true);
  await command({action,media:context.image_part.media_id},true);status(action==="once"?"已记录这次语境反馈":"已降低这位伴侣对此图的推荐顺序");
});
window.addEventListener("message",async e=>{
  if(e.source!==parent) return;
  const msg=e.data;
  if(msg.type==="harness:context") {
    const changed=context.session_id!==msg.session_id;
    const picker = msg.image_mode === "picker";
    $("picker-tabs").hidden = !picker;
    document.body.classList.toggle("picker", picker);
    if (changed || !picker) showEmoji(picker && !msg.draft_image);
    context=msg;managed=msg.image_mode==="manage"; current=null;selected.clear();selectedTags.clear();
    resetFilters();
    if(changed) {
      loadState = "idle";
      drafts.clear();
      editingLore.clear();
      $("enabled-state").textContent = "立即生效";
      clearQueue(); current=null; importing=organizing=false; tab="all"; $("search").value=""; library={items:[],lores:[]}; status("");
    }
    scope("bulk-audience",[]);
    if (picker && !$("emoji-picker").hidden && loadState === "idle") return;
    if(msg.image_part){$("published").src="/native/media/"+msg.image_part.media_id;$("published").alt=msg.image_part.content;}
    try {
      if (!await refresh()) return;
      const id=msg.image_part?.image_ref?.owner==="stickers" ? msg.image_part.image_ref.id : msg.draft_image?.id;
      if(id && library.items.some(i=>i.id===id))openItem(id);
    } catch(error){status(error.message, true);}
  } else if(waiting.has(msg.request_id)){
    const job=waiting.get(msg.request_id);waiting.delete(msg.request_id);
    if(msg.error)job.reject(new Error(msg.error));else job.resolve(msg.data);
  }
});
parent.postMessage({type:"harness:ready"},"*");
