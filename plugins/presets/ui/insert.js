/* 当前编辑位置的能力来自宿主目录与该预设运行器的实际语言绑定。 */
function renderGeneration() {
  byId("generation").replaceChildren(...Object.entries(fields).flatMap(([key, title]) => {
    const supported = !catalog.generation || catalog.generation.includes(key);
    if (!supported && draft.generation[key] == null) return [];
    const input = numberInput(draft.generation[key], key === "max_output_tokens", value => {
      draft.generation[key] = value;
      changeDraft();
      if (!supported && value == null) renderGeneration();
    });
    return [label(title + (supported ? "" : "（当前模型不支持）"), input)];
  }));
}

function templateField(title, input, language, output, owner) {
  const wrapper = node("div");
  const heading = node("div", null, "insert-heading");
  input.id = "template-" + (++sequence);
  const caption = node("label", title);
  caption.htmlFor = input.id;
  const insertButton = button("插入", () => openInsert(input, language, output, owner));
  const expand = node("expand-field");
  expand.field = input;
  expand.action = insertButton;
  expand.setAttribute("label", title);
  expand.setAttribute("heading", [owner.title || owner.name, title].filter(Boolean).join(" · "));
  const actions = node("div", null, "actions");
  actions.append(insertButton, expand);
  heading.append(caption, actions);
  wrapper.append(heading, input);
  return wrapper;
}

function fieldItems(fact) {
  const native = ["host.now", "host.history", "host.current_input"].includes(fact.id);
  const base = native ? fact.id.slice(5) : 'facts[' + JSON.stringify(fact.id) + '].value';
  const read = {id:fact.id, version:fact.version};
  const result = [];
  const property = key => '[' + JSON.stringify(key) + ']';
  // 路径中的数组在对应层映射，父元素可空。单层字段和嵌套数组使用同一表达式生成规则。
  function expression(schema, path, root) {
    if (schema.items && path.length) return root + '?.slice(-3).map(item => ' + expression(schema.items, path, 'item') + ')';
    if (!path.length) return schema.items ? root + '?.slice(-3)' : root;
    const [key,...tail] = path;
    const binding = fact.id === "host.current_input" && root === base && ["seq","id"].includes(key) ? "published_" + key : key;
    return expression(schema.properties[key], tail, root + '?.' + property(binding));
  }
  function walk(schema, path, title) {
    const query = {...read};
    if (fact.schema.items) query.slice = {start:-3};
    if (path.length) query.field = path;
    const expressionText = expression(fact.schema,path,base);
    result.push({title, name:[fact.id,...path].join("."), type:[schema.type].flat().join(" | "),
      read:query, dependency:native ? null : read, expression:expressionText,
      structured:Boolean(schema.properties || schema.items), source:fact.id});
    let element = schema;
    while (element.items) element = element.items;
    for (const [key, child] of Object.entries(element.properties || {})) {
      walk(child, [...path,key], title + " · " + (child.title || key));
    }
  }
  walk(fact.schema, [], fact.title);
  return result;
}

function availableInsertions(language, output, owner) {
  const result = [];
  const syntax = (expression, statement) => statement ? '<% ' + expression + '; %>' : '<%= ' + expression + ' %>';
  if (language === "ejs") {
    for (const fact of catalog.facts) result.push(...fieldItems(fact));
    result.push(
      {title:"最后一条消息时间", expression:"history.at(-1)?.created_at ?? null", read:{id:"host.history",version:1,at:-1,field:"created_at"}},
      {title:"最近三条消息时间", name:"历史消息时间列表 · 可切片", expression:"history.slice(-3).map(m => m.created_at)", read:{id:"host.history",version:1,slice:{start:-3},field:"created_at"}}
    );
    for (const item of library.bindings.helpers) {
      if (output === "projection" ? !item.project : !item.normal || (item.output && item.output !== output)) continue;
      result.push({title:item.name, type:item.type, snippet:syntax(item.example,item.statement),
        binding:item.normal && output !== "projection" ? {helper:item.name} : null});
    }
    for (const [name,title] of Object.entries(library.bindings.values)) {
      if (name === "step" || name === "placements") { if (output !== "projection") continue; }
      result.push({title, name, expression:name, type:"只读上下文",
        binding:["placements","step"].includes(name) ? null : {path:name}});
    }
    if (output === "projection") {
      result.push({title:"逐条查看保留消息与时间", name:"placements · step.sources · created_at", type:"随消息编排",
        snippet:'<% for (const place of placements) {\n  for (const ref of place.source_refs) {\n    const message = step.sources[ref];\n    if (message?.created_at) annotate(place.id, "before", message.created_at);\n  }\n} %>'});
    }
    for (const scope of ["local","global"]) {
      let defaults;
      try { defaults = JSON.parse(byId("variable-defaults").value); } catch { defaults = {}; }
      for (const key of new Set([...Object.keys(defaults[scope] || {}), ...Object.keys(variableSnapshot?.[scope] || {})])) {
        result.push({title:(scope === "local" ? "当前伴侣变量" : "全局变量") + " · " + key,
          expression:scope + '[' + JSON.stringify(key) + ']', binding:{scope,key}});
      }
    }
  }
  if (language === "st" || (language === "ejs" && output !== "projection")) {
    for (const macro of library.bindings.macros) {
      result.push({title:macro.name, type:macro.writes ? "ST 宏 · 写入变量" : "ST 宏", snippet:macro.example,
        source:macro.description, binding:{macro:macro.name}});
    }
  }
  for (const source of sources) {
    result.push({title:source.title, type:"材料引用", name:source.id, material:source, source:source.id});
  }
  for (const dep of [...(draft.facts || []), ...(owner.facts || [])]) {
    if (!catalog.facts.some(f => f.id === dep.id && f.version === dep.version)) {
      result.push({title:dep.id, type:"依赖不可用", dependency:dep});
    }
  }
  return result;
}

function openInsert(input, language, output, owner) {
  const dialog = byId("insert-dialog"), search = byId("insert-search"), results = byId("insert-results");
  const apply = byId("insert-apply"), inspect = byId("insert-inspect"), value = byId("insert-value");
  const start = input.selectionStart, end = input.selectionEnd;
  const prefix = input.value.slice(0, start);
  const inScript = language === "ejs" && prefix.lastIndexOf("<%") > prefix.lastIndexOf("%>");
  const entries = availableInsertions(language, output, owner);
  let matches = [], selected, requestVersion = 0, snippet;
  function dependencyOwner(id) { return draft.facts?.some(d => d.id === id) ? draft : owner; }
  function dependencyMode(id) { return dependencyOwner(id).facts?.find(d => d.id === id); }
  function dependencyChange(source, required) {
    const record = dependencyOwner(source.id);
    record.facts = (record.facts || []).filter(d => d.id !== source.id);
    if (required !== null) record.facts.push({id:source.id, version:source.version, required});
    changeDraft();
  }
  function show() {
    requestVersion++;
    selected = matches[results.selectedIndex];
    const dep = selected?.dependency, saved = dep && dependencyMode(dep.id);
    let expression = selected?.expression;
    if (expression && selected.structured && !inScript) expression = "JSON.stringify(" + expression + ")";
    if (expression && saved?.required === false)
      expression = 'facts[' + JSON.stringify(dep.id) + '].status === "ready" ? (' + expression + ') : ""';
    snippet = selected?.snippet || (expression ? '<%= ' + expression + ' %>' : "");
    if (inScript && snippet.startsWith("<%") && snippet.endsWith("%>"))
      snippet = snippet.replace(/^<%[=-]?\s*/, "").replace(/\s*%>$/, "");
    byId("insert-source").textContent = selected ? [selected.source || selected.read?.id, selected.type].filter(Boolean).join(" · ")
      : library.bindings.error || "没有匹配项";
    byId("insert-example").textContent = snippet;
    const guide = byId("insert-source-guide");
    guide.replaceChildren();
    if (selected?.material) {
      guide.append(sourceGuide(selected.material),
        node("p", "「插入引用」会添加或启用独立条目，保留当前正文。", "muted"));
    }
    byId("insert-dependency").replaceChildren();
    if (dep) {
      const select = node("select");
      for (const [name,key] of [["未引用","none"],["必需依赖","required"],["可选依赖","optional"]]) select.add(new Option(name,key));
      select.value = saved ? (saved.required ? "required" : "optional") : "none";
      select.onchange = () => { dependencyChange(dep, select.value === "none" ? null : select.value === "required"); show(); };
      byId("insert-dependency").append(label(dependencyOwner(dep.id) === draft ? "预设依赖" : "条目依赖",select));
    }
    apply.textContent = selected?.material ? "插入引用" : "插入";
    apply.disabled = !selected || (!snippet && !selected.material);
    inspect.hidden = !selected?.read && !selected?.binding;
    inspect.disabled = !target.session_id;
    value.textContent = "";
  }
  function filter() {
    const query = search.value.trim().toLowerCase();
    matches = entries.filter(item => [item.title,item.name,item.type,item.expression,item.snippet].some(s => s?.toLowerCase().includes(query)));
    results.replaceChildren(...matches.map(item => new Option([item.title,item.type].filter(Boolean).join(" · "))));
    results.selectedIndex = matches.length ? 0 : -1;
    show();
  }
  inspect.onclick = async () => {
    const token = ++requestVersion, context = targetSequence, revision = editRevision;
    value.textContent = "读取中…";
    try {
      const assembly = {policy:"preset", option:selectedOption(), draft:readDraftVariables()};
      if (selected.read) assembly.inspect = selected.read;
      else assembly.inspect_binding = selected.binding;
      const result = await request("harness:turn-preview", {session_id:target.session_id,
        text:byId("sample").value.trim() || "样例消息", assembly});
      if (dialog.open && token === requestVersion && context === targetSequence && revision === editRevision) {
        const sample = result.sample;
        value.textContent = sample?.status === "ready" ? JSON.stringify(sample.value,null,2) +
          (sample.truncated ? " …（已截断）" : "") + (sample.count != null ? " · 共 " + sample.count + " 项" : "") :
          ({binding:"变量尚无取值", source:"来源当前不可用", version:"来源版本不符", fact_provider_failed:"来源读取失败"}[sample?.reason || sample?.code] || "当前不可用");
        if (sample?.status === "ready" && selected.read?.id === "host.history")
          value.textContent += "\n这里取样的是原始历史。按 Token 上限裁剪后保留的内容请看本轮预览。";
      }
    } catch (error) { if (dialog.open && token === requestVersion && context === targetSequence && revision === editRevision) value.textContent = error.message; }
  };
  function commit() {
    if (apply.disabled || !input.isConnected) return;
    dialog.close();
    if (selected.material) {
      const existing = draft.blocks.find(b => b.kind === "source" && b.source === selected.material.id && !b.item_id);
      if (existing) { existing.enabled = true; changeDraft(); renderBlocks(); }
      else insert({kind:"source",source:selected.material.id});
      return;
    }
    if (selected.dependency && dependencyMode(selected.dependency.id)?.version !== selected.dependency.version)
      dependencyChange(selected.dependency,true);
    input.setRangeText(snippet, start, end, "end");
    input.dispatchEvent(new Event("input", {bubbles:true}));
    input.focus();
  }
  apply.onclick = commit;
  results.onchange = show;
  results.ondblclick = commit;
  results.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); commit(); } };
  search.oninput = filter;
  search.onkeydown = e => {
    if (e.key === "ArrowDown") { e.preventDefault(); results.focus(); }
    if (e.key === "Enter") { e.preventDefault(); commit(); }
  };
  byId("insert-close").onclick = () => dialog.close();
  dialog.onclose = () => byId("insert-source-guide").replaceChildren();
  search.value = "";
  filter();
  dialog.showModal();
  search.focus();
}

function selectedOption() { return selected?.id ?? "draft"; }
