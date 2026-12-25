const el = id => document.getElementById(id);
const selection = el("voice");
const pending = new Map();
let sequence = 0;
let session;
let companion;
let generation = 0;
let busy = false;
let library;
let referenceUrl;
let sampleId;

function request(type, fields = {}) {
  const id = String(++sequence);
  return new Promise((resolve, reject) => {
    pending.set(id, { type, resolve, reject });
    parent.postMessage({ type, request_id: id, ...fields }, "*");
  });
}

function command(name, args) {
  return request("harness:command", { command: name, session_id: session, arguments: args });
}

function clearPlayer(id) {
  const player = el(id);
  player.pause();
  player.removeAttribute("src");
  player.load();
  player.hidden = true;
}

function cloud(id) {
  return id.startsWith("cloud:");
}

function profile(kind, id = el(kind + "-model").value) {
  return library.catalog[kind].find(item => item.id === id);
}

function modelTitle(item) {
  return [item.title, item.model].filter(Boolean).join(" · ");
}

function modelMenu(kind, selected) {
  const menu = el(kind + "-model");
  menu.replaceChildren();
  if (!profile(kind, selected)) menu.add(new Option("原模型已移走", selected));
  for (const remote of [false, true]) {
    const group = document.createElement("optgroup");
    group.label = remote ? "云端 · 可能收费" : "本机";
    for (const item of library.catalog[kind]) {
      if (cloud(item.id) === remote) {
        group.append(new Option(modelTitle(item) + (item.issue ? "（待配置）" : ""), item.id));
      }
    }
    if (group.childElementCount) menu.append(group);
  }
  menu.value = selected;
}

function saved(kind, id) {
  if (kind === "asr" && cloud(id)) return library.cloud_recognition[id];
  const active = kind === "asr" ? library.recognition : library.synthesis;
  return active?.model === id ? active.options : null;
}

function renderFields(kind, draft) {
  const item = profile(kind);
  const container = el(kind + "-fields");
  container.replaceChildren();
  el(kind + "-hint").textContent = item?.target ? "云端 · " + item.target : item?.hint || "";
  if (!item) return;
  const values = draft ?? saved(kind, item.id) ?? {};
  for (const field of item.fields) {
    const label = document.createElement("label");
    label.textContent = field.label + (field.required ? "（必填）" : "");
    const input = document.createElement(field.type === "select" ? "select" : "input");
    input.name = field.key;
    input.id = kind + "-" + field.key;
    input.required = Boolean(field.required) || field.type === "number";
    const value = values[field.key] ?? field.default;
    if (field.type === "select") {
      for (const option of field.options) input.add(new Option(option.label, option.value));
    } else {
      input.type = field.type;
      for (const attr of ["min", "max", "step", "maxlength"]) {
        if (field[attr] != null) input.setAttribute(attr, field[attr]);
      }
    }
    if (field.type === "checkbox") {
      input.checked = value;
      label.className = "check";
      label.prepend(input);
    } else {
      input.value = value;
      if (field.type === "text") label.className = "long";
      label.append(input);
    }
    container.append(label);
  }
}

function options(kind) {
  const result = {};
  for (const input of el(kind + "-fields").querySelectorAll("input, select")) {
    result[input.name] = input.type === "checkbox" ? input.checked :
      input.type === "number" ? input.valueAsNumber : input.value.trim();
  }
  return result;
}

function unchanged(item, draft, previous) {
  return previous && item.fields.every(field => draft[field.key] === (previous[field.key] ?? field.default));
}

function synthesis() {
  const item = profile("tts");
  return {model: item.id, voice: item.reference ? selection.value : null, options: options("tts"),
          ...(cloud(item.id) ? {target: item.target} : {})};
}

function matches(settings, item, draft) {
  return settings && settings.model === draft.model && settings.voice === draft.voice &&
    settings.target === draft.target && unchanged(item, draft.options, settings.options);
}

function sampleMatches(sample) {
  const item = library && profile("tts");
  return item && matches(sample, item, synthesis()) && sample.text === el("phrase").value.trim();
}

for (const [kind, section] of [["tts","synthesis"], ["asr","recognition"]]) {
  el(kind+"-jump").onclick = () => {
    el(section+"-section").scrollIntoView({block:"start"});
    el(kind+"-model").focus({preventScroll:true});
  };
  el(kind+"-folder").onclick = () => {
    el(kind).open = true;
    el(kind).scrollIntoView({block:"start"});
    el(kind).querySelector("summary").focus({preventScroll:true});
  };
}
el("clone-link").onclick = () => {
  el("add").open = true;
  el("add").scrollIntoView({block:"start"});
  el("file").focus({preventScroll:true});
};

function setupIssue(kind,item) {
  const remote = item && cloud(item.id);
  const details = el(kind+"-help");
  const reason = item?.issue?.reason || "";
  if (el(kind+"-detail").textContent !== reason) details.open = false;
  el(kind+"-detail").textContent = reason;
  details.hidden = !reason;
  el(kind+"-folder").hidden = remote;
  if (!item) return "原模型已移走，请换一个模型或重新检查。";
  if (!item.issue) return "";
  if (remote) return "云端服务待配置";
  return kind === "tts" ? "本机合成缺少文件或运行环境" : "本机转写缺少模型文件";
}

function update() {
  for (const control of document.querySelectorAll("main input, main select, main textarea, main button")) {
    control.disabled = !library || busy;
  }
  el("refresh").disabled = busy;
  if (!library) return;
  const item = profile("tts");
  const remote = cloud(el("tts-model").value);
  const missing = item?.reference && !library.voices.some(v => v.id === selection.value && v.ready);
  el("reference-choice").hidden = !item?.reference;
  selection.disabled = busy || !library.voices.some(voice => voice.ready);
  el("clone-link").hidden = !missing;
  el("resources").textContent = [setupIssue("tts",item), missing && "待选择参考音色"].filter(Boolean).join(" · ");
  const applied = item && matches(library.synthesis, item, synthesis());
  el("save").disabled = !session || busy || missing || !item || (item.id !== "auto" && !!item.issue) || applied;
  el("save").textContent = item?.id === "auto" && item.issue ? "仅保存音色" : "应用给" + companion;
  el("apply-note").textContent = !session ? "请选择伴侣" :
    applied ? item.issue || missing ? "已保存，暂时无法合成" : "已应用给" + companion :
    remote ? "保存时不调用。伴侣每次生成语音都会发送原话和参数，可能收费。" :
    item?.id === "auto" && item.issue ? "补齐模型后才能合成。" : "只影响" + companion + "，保存时不调用模型。";
  el("audition").hidden = !item;
  el("generate").disabled = busy || !item || missing || !!item?.issue || !el("phrase").value.trim();
  el("audition-note").textContent = remote ? "仅试听这段文字，确认后最多请求一次，可能收费。" :
    missing || item?.issue ? "模型和音色就绪后可试听" : "可在本机试听一次，不会更改伴侣设置。";
  const sample = library.audition;
  const replayable = sampleMatches(sample);
  el("replay").hidden = !replayable || sampleId === sample.id;
  if (sampleId && (!replayable || sampleId !== sample.id)) {
    clearPlayer("player");
    sampleId = null;
  }
  const asr = profile("asr");
  const upload = cloud(el("asr-model").value);
  el("asr-issue").textContent = setupIssue("asr",asr);
  el("save-asr").textContent = upload ? "保存云端参数" : "保存本机转写";
  el("save-asr").disabled = busy || !asr || (asr.id !== "auto" && !!asr.issue) ||
    unchanged(asr, options("asr"), saved("asr", asr.id));
  el("asr-note").textContent = upload ? "仅保存此服务的参数。上传前在聊天麦克风旁选择服务并授权，可能收费。克隆仍用本机。" :
    "所有伴侣共用本机转写。聊天录音转成文字后填入草稿，由你发送。";
}
function renderModel(id, model) {
  const row = el(id);
  row.querySelector(".model-name").textContent = model.selected || "未找到完整模型";
  row.querySelector(".model-state").textContent = model.issue ? "缺少文件" : "文件齐全";
  row.classList.toggle("missing", Boolean(model.issue));
  const info = row.querySelector(".model-info");
  info.replaceChildren();
  const line = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    info.append(node);
  };
  if (model.issue) line("strong", model.issue.reason);
  if (model.issue) line("p", "各模型的文件和环境要求见语音插件目录的 README.md。");
  line("p", "模型目录");
  line("code", model.directory);
  if (model.path && model.path !== model.directory) {
    line("p", "当前路径");
    line("code", model.path);
  }
  const others = model.candidates.filter(name => name !== model.selected);
  if (others.length) line("p", "其他候选 · " + others.join("、"));
}

function render(data, preferred) {
  const tts = library ? el("tts-model").value : data.synthesis?.model ?? "auto";
  const asr = library ? el("asr-model").value : data.recognition.model;
  const ttsDraft = library && options("tts");
  const asrDraft = library && options("asr");
  const voiceId = preferred ?? (library ? selection.value : data.synthesis?.voice);
  library = data;
  renderModel("asr", data.models.asr);
  renderModel("tts", data.models.tts);
  el("transcript").required = Boolean(data.models.asr.issue);
  el("transcript-hint").textContent = data.models.asr.issue ? "本机转写暂不可用，请填写原文" : "留空时本机转写，长录音会分段处理";
  selection.replaceChildren();
  if (!data.voices.length) selection.add(new Option("还没有音色", ""));
  for (const [custom, title] of [[false, "内置音色"], [true, "克隆音色"]]) {
    const group = document.createElement("optgroup");
    group.label = title;
    for (const voice of data.voices.filter(item => item.custom === custom)) {
      const option = new Option(voice.title + (voice.ready ? "" : "（录音缺失）"), voice.id);
      option.disabled = !voice.ready;
      group.append(option);
    }
    if (group.childElementCount) selection.append(group);
  }
  selection.value = voiceId ?? data.voices.find(voice => voice.ready)?.id ?? "";
  const chosen = preferred && !profile("tts", tts)?.reference ? "auto" : tts;
  modelMenu("tts", chosen);
  modelMenu("asr", asr);
  renderFields("tts", chosen === tts ? ttsDraft : null);
  renderFields("asr", asrDraft);
  const describe = (kind, id) => {
    const entry = profile(kind, id);
    return entry ? modelTitle(entry) : "原模型已移走";
  };
  const active = data.synthesis;
  const voice = data.voices.find(v => v.id === active?.voice);
  const title = active && [describe("tts", active.model), active.voice && (voice?.title || "录音缺失"),
                          active.target].filter(Boolean).join(" · ");
  el("current").textContent = session ? title ? "已选 · " + title : "语音已关闭" : "选择伴侣后可应用语音设置";
  el("disable").hidden = !active;
  const chosenTts = active && profile("tts",active.model);
  const readyTts = chosenTts && !chosenTts.issue && (!chosenTts.reference || voice?.ready);
  el("tts-title").textContent = companion + "发语音";
  el("tts-state").textContent = !session ? "请选择伴侣" : !active ? "未开启" :
    !readyTts ? "已选 · 待配置" : cloud(active.model) ? "已选云端 · 可试听" : "已选本机 · 可试听";
  el("tts-state").classList.toggle("ready",Boolean(readyTts));
  const chosenAsr = profile("asr",data.recognition.model);
  const readyAsr = chosenAsr && !chosenAsr.issue;
  el("asr-state").textContent = readyAsr ? "本机文件齐全" : "本机待配置";
  el("asr-state").classList.toggle("ready",Boolean(readyAsr));
  el("asr-current").textContent = "当前本机 · " + describe("asr", data.recognition.model);
  el("phrase").maxLength = data.max_text_chars;
  if (!el("phrase").value) el("phrase").value = data.preview_text;
  el("file").accept = data.reference.formats.map(ext => "." + ext).join(",");
  el("limits").textContent = data.reference.min_seconds + "–" + data.reference.max_seconds + " 秒 · 最多 " +
    (data.reference.max_bytes / 1048576) + " MiB · " + data.reference.formats.join(" / ").toUpperCase();
  update();
}
async function run(message, action) {
  const version = generation;
  busy = true;
  update();
  el("status").textContent = message;
  try {
    const done = await action(() => version === generation);
    if (version === generation) el("status").textContent = done || "";
  } catch (error) {
    if (version === generation) el("status").textContent = error.message;
  } finally {
    if (version === generation) {
      busy = false;
      update();
    }
  }
}

window.addEventListener("message", ({source, data}) => {
  if (source !== parent || !data) return;
  if (data.type === "harness:context") {
    if (generation && session === data.session_id) return;
    dismiss();
    session = data.session_id;
    companion = data.session_name || "当前伴侣";
    generation++;
    el("clone").reset();
    resetReference();
    el("phrase").value = "";
    clearPlayer("player");
    sampleId = null;
    library = null;
    run("正在读取语音设置…", async current => {
      const data = await request("harness:page-data");
      if (current()) render(data);
    });
    return;
  }
  const call = pending.get(data.request_id);
  if (!call || data.type !== call.type + "-result") return;
  pending.delete(data.request_id);
  if (data.error) call.reject(new Error(data.error));
  else call.resolve(data.data);
});

el("refresh").onclick = () => run("正在检查资源…", async current => {
  const data = await request("harness:page-data");
  if (current()) render(data);
});
for (const form of document.forms) form.onsubmit = event => event.preventDefault();
for (const [kind, form] of [["asr", "recognition"], ["tts", "synthesis"]]) {
  el(form).oninput = event => {
    if (event.target === el(kind + "-model")) renderFields(kind);
    el("status").textContent = "";
    update();
  };
}
el("phrase").oninput = update;

function save(name, args, message) {
  run("正在保存…", async current => {
    await command(name, args);
    if (!current()) return;
    try {
      const data = await request("harness:page-data");
      if (current()) render(data);
    } catch { return message + "。页面暂未刷新，请重新检查。"; }
    return message;
  });
}

el("disable").onclick = () => save("select", {voice: null}, "已关闭当前伴侣的语音");
el("save-asr").onclick = () => {
  if (!el("recognition").reportValidity()) return;
  const model = el("asr-model").value;
  save("recognition", {model, options: options("asr")}, cloud(model) ? "已保存云端参数" : "已保存本机转写设置");
};

const dialog = el("cloud-dialog");
function dismiss() {
  el("cloud-confirm").onclick = null;
  dialog.close();
}
dialog.oncancel = dismiss;
el("cloud-cancel").onclick = dismiss;

function withConsent(preview, action) {
  if (!el("synthesis").reportValidity() || (preview && !el("audition").reportValidity())) return;
  const args = synthesis();
  if (preview) args.text = el("phrase").value.trim();
  if (!cloud(args.model)) return action(args);
  const item = profile("tts");
  el("cloud-title").textContent = preview ? "确认本次云端试听" : "为当前伴侣启用云端语音";
  el("cloud-destination").textContent = modelTitle(item) + " · " + args.target;
  el("cloud-note").textContent = (preview ?
    "只发送下方试听文字和语音参数，最多请求一次，可能收费。试听不会更改伴侣设置。" :
    "现在仅保存设置。此后当前伴侣可多次生成语音，每段都会发送待合成的原话和语音参数，最多请求一次，可能收费。关闭伴侣语音或改用本机即可停止。") +
    "不会上传参考录音。";
  el("cloud-phrase").textContent = args.text || "";
  el("cloud-options").textContent = item.fields.map(field => {
    const value = args.options[field.key];
    let title = field.options?.find(option => option.value === value)?.label ?? value;
    if (typeof title === "boolean") title = title ? "开" : "关";
    return field.label + " " + (title === "" ? "未填" : title);
  }).join(" · ");
  el("cloud-confirm").textContent = preview ? "发送并试听" : "确认应用";
  el("cloud-confirm").onclick = () => {
    dismiss();
    action({...args, confirmed: true});
  };
  dialog.showModal();
}

el("save").onclick = () => withConsent(false, args => save("select", args,
  profile("tts").issue ? "音色已保存 · 补齐模型后才能合成" : "已应用给" + companion));

async function playSample(sample, current) {
  const audio = await request("harness:page-data", {resource: sample.id});
  if (!current() || library?.audition?.id !== sample.id || !sampleMatches(sample)) return;
  el("player").src = "data:audio/wav;base64," + audio.wav;
  el("player").hidden = false;
  sampleId = sample.id;
  update();
  try { await el("player").play(); }
  catch { return "试听已就绪，点击播放"; }
  return "试听已就绪";
}
el("replay").onclick = () => run("正在读取试听…", current => playSample(library.audition, current));

el("generate").onclick = () => withConsent(true, args => {
  run(cloud(args.model) ? "正在请求云端试听…" : "正在本机合成试听…", async current => {
    const response = await command("audition", args);
    if (!current()) return;
    let data;
    try { data = await request("harness:page-data"); }
    catch { return "试听已生成，页面暂未刷新。重新打开语音页后可点「播放上次试听」。"; }
    if (!current()) return;
    render(data);
    if (data.audition?.id !== response.result.audition_id) return "当前显示的是后来生成的试听。";
    try { return await playSample(data.audition, current); }
    catch { return "试听已生成，音频加载失败。可点「播放上次试听」重试。"; }
  });
});

function resetReference() {
  clearPlayer("reference-player");
  if (referenceUrl) URL.revokeObjectURL(referenceUrl);
  referenceUrl = null;
}
el("file").onchange = () => {
  resetReference();
  const file = el("file").files[0];
  if (!file || !library) return;
  el("file").setCustomValidity("");
  const extension = file.name.split(".").pop().toLowerCase();
  if (file.size > library.reference.max_bytes || !library.reference.formats.includes(extension)) {
    el("file").setCustomValidity("请选择符合大小和格式要求的参考录音");
    el("file").reportValidity();
    return;
  }
  referenceUrl = URL.createObjectURL(file);
  el("reference-player").src = referenceUrl;
  el("reference-player").hidden = false;
  if (!el("title").value) el("title").value = file.name.replace(/\.[^.]+$/, "").slice(0, 80);
};

function fileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("无法读取所选文件"));
    reader.onload = () => resolve(reader.result.split(",")[1]);
    reader.readAsDataURL(file);
  });
}
el("create").onclick = () => {
  const file = el("file").files[0];
  const transcript = el("transcript").value.trim();
  if (!transcript) el("transcript").value = "";
  if (!el("clone").reportValidity()) return;
  run(transcript ? "正在创建音色…" : "正在本机识别原文并创建音色…", async current => {
    const audio = await fileBase64(file);
    if (!current()) return;
    const response = await command("clone", {title: el("title").value.trim(), transcript,
      format: file.name.split(".").pop().toLowerCase(), audio});
    if (!current()) return;
    el("clone").reset();
    resetReference();
    el("add").open = false;
    const message = "音色已创建 · " + response.result.title;
    try {
      const data = await request("harness:page-data");
      if (!current()) return;
      render(data, response.result.voice);
      el("phrase").focus();
      return message + "。尚未切换" + companion + "的声音。";
    } catch { return message + "。音色列表暂未刷新，可重新打开语音页。"; }
  });
};
window.addEventListener("pagehide", resetReference);
el("phrase").onkeydown = event => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    el("generate").click();
  }
};
parent.postMessage({type: "harness:ready"}, "*");
