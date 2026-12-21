/** Explicit JSON host bridge for pinned ST algorithms; persistence remains in Python transactions. */
import seedrandom from "../deps/seedrandom.js";
import * as vars from "st-variables";
import { getStringHash, isFalseBoolean } from "st-utils";
import { parseMesExamples } from "st-examples";

/** Per-isolate active request state; switched only for synchronous evaluations. */
let active = null;
/** ST-compatible chat projection, containing only the current request's selected history. */
export let chat = [];
/** Local variable snapshot and deterministic chat identity for upstream algorithms. */
export let chat_metadata = {};
/** Global variable snapshot; no application settings object is exposed. */
export let extension_settings = { variables: { global: {} } };
/** Frozen API type: this product sends chat completions, not text completion templates. */
export const main_api = "openai";
/** Explicit example/instruct settings used by upstream example formatting. */
export const power_user = { context: { example_separator: "" }, instruct: { enabled: false } };
/** Upstream outlet lookup projection for the current world book scan. */
export let extension_prompts = {};
/** Current example parser participant names. */
export let name1 = "User", name2 = "Character", selected_group = null;
/** Current group names, supplied explicitly for standalone example conversion. */
let groupNames = [];
/** Text-completion ban accumulation is unused by the explicit chat completion API. */
export const textgenerationwebui_banned_in_macros = [];
/** Outlet IDs are a private in-memory lookup shared by the upstream handler and this bridge. */
export const inject_ids = { CUSTOM_WI_OUTLET: name => `aigirl-world-outlet:${name}` };

/** Convert value to macro text; retain JSON structures rather than implicit object coercion. */
export function string(value) {
  // This helper is also the existing EJS variable/output contract.
  return value == null ? "" : typeof value === "object" ? JSON.stringify(value) : String(value);
}

/** Return ST's boolean text truth for value; missing/empty values are false. */
export function truth(value) {
  // Reuse upstream boolean normalization; arbitrary nonempty text remains truthy.
  const text = string(value);
  return text !== "" && !isFalseBoolean(text);
}

/** Create an isolated state from context, variable dictionaries and optional deterministic seed. */
export function createState(context, variables, seed) {
  // Inputs are JSON snapshots; no engine state is shared across Python execution requests.
  return { context: context || {}, variables: { local: Object.assign(Object.create(null), variables?.local || {}), global: Object.assign(Object.create(null), variables?.global || {}) }, diagnostics: [], random: seedrandom(seed == null ? undefined : String(seed)), seed };
}

/** Bind state to the upstream host getters; return the previously active state for nested restoration. */
export function activate(state) {
  // Upstream module live bindings always target this evaluation's independent in-memory dictionaries.
  const previous = active;
  active = state;
  const context = state?.context || {};
  chat_metadata = { variables: state?.variables.local || {}, main_chat: context.chat_id || "", pick_reroll_seed: context.pick_reroll_seed, lastInContextMessageId: context.first_included_message_id };
  extension_settings = { variables: { global: state?.variables.global || {} } };
  const history = context.macro_history || context.history || [];
  const current = context.macro_current_input || context.current_input;
  chat = (current ? [...history, current] : [...history]).map(item => ({ mes: item.content || "", is_user: item.role === "user", is_system: item.role === "system", send_date: item.created_at, swipes: item.swipes, swipe_id: item.swipe_id }));
  name1 = typeof context.user === "string" ? context.user : context.user?.name ?? context.user?.display_name ?? "User";
  name2 = typeof context.companion === "string" ? context.companion : context.character_card?.nickname || context.companion?.nickname || context.companion?.name || "Character";
  selected_group = null; groupNames = [];
  extension_prompts = Object.fromEntries(Object.entries(context.world_info?.outlets || context.outlets || context.world_info_outlets || {}).map(([key, value]) => [inject_ids.CUSTOM_WI_OUTLET(key), { value: Array.isArray(value) ? value.join("\n") : string(value) }]));
  return previous;
}

/** Record local variable writes in the returned state; Python owns the eventual database commit. */
export function markLocalVariableWrite() {
  // Upstream debounced browser persistence is replaced by the existing explicit variable write set.
  if (active) active.local_changed = true;
}

/** Record global variable writes in the returned state; no settings file is touched. */
export function markGlobalVariableWrite() {
  // Global and local changes are committed together only at the caller's established transaction boundary.
  if (active) active.global_changed = true;
}

/** Return the fixed local profile locale for upstream timestamp formatting. */
export function getCurrentLocale() { return active?.context.locale || "zh-cn"; }

/** Return a Moment instance for value; omitted value uses the request's frozen time and zone. */
export function moment(value, ...args) {
  // The existing Moment vendor is loaded before this bundle; no wall-clock lookup enters replayed candidates.
  const raw = globalThis.moment;
  return (value === undefined ? raw.parseZone(active?.context.local_now || active?.context.now || new Date().toISOString()) : raw(value, ...args)).locale(getCurrentLocale());
}
// Preserve Moment's static duration/validation APIs used by unchanged upstream functions.
moment.duration = (...args) => globalThis.moment.duration(...args).locale(getCurrentLocale());
moment.invalid = (...args) => globalThis.moment.invalid(...args);
moment.ISO_8601 = globalThis.moment.ISO_8601;

/** Return the request's current input text for the upstream input macro. */
export function currentInput() { return active?.context.current_input?.content ?? active?.context.input ?? ""; }
/** Return the explicit first displayed message index; unavailable UI state stays unknown rather than querying a DOM. */
export function firstDisplayedMessageId() { return active?.context.first_displayed_message_id ?? Number.NaN; }
/** Return one draw from the request's deterministic random stream for upstream random-list selection. */
export function requestRandom() { return active.random(); }
/** Return the exact configured input budget, or empty when no budget was chosen. */
export function getMaxPromptTokens() { return active?.context.max_input_tokens ?? ""; }
/** Return the explicitly configured context budget, preserving unknown values as empty. */
export function getMaxContextTokens() { return active?.context.max_context_tokens ?? ""; }
/** Return the explicitly configured output token budget. */
export function getMaxResponseTokens() { return active?.context.max_output_tokens ?? ""; }
/** Return the current stable chat identity used by upstream pick seeding. */
export function getCurrentChatId() { return active?.context.chat_id || ""; }
/** Report this desktop host as nonmobile for upstream environment macros. */
export function isMobile() { return false; }
/** Return a copy of the explicit example group names; ordinary product chats are single companion. */
export function getGroupNames() { return [...groupNames]; }

/** Supply explicit names/options for a standalone example parse; return prior state/options for restoration. */
export function exampleContext(options = {}) {
  // This only affects the synchronous pure parser and never changes the selected application companion.
  const previous = { name1, name2, selected_group, groupNames };
  name1 = options.userName || "User"; name2 = options.charName || "Character";
  selected_group = options.selectedGroup || null; groupNames = [...(options.groupNames || [])];
  return previous;
}

/** Restore options saved by exampleContext; no request or persistent data is changed. */
export function restoreExampleContext(previous) {
  // Restore names even when the caller's parser fails.
  ({ name1, name2, selected_group, groupNames } = previous);
}

/** Expand text through the active project's macro wrapper when upstream example separators request it. */
export function substituteParams(text) { return globalThis.AIGirlMacros ? globalThis.AIGirlMacros.expand(text, active) : text; }
/** Reject text-completion instruct formatting, which cannot be selected by this chat-completion product. */
export function formatInstructModeExamples() { throw new Error("Text-completion instruct formatting is unavailable in the chat-completion API."); }

/** Return upstream variable methods bound to the current request's local/global snapshots. */
export function getVariableContext() {
  // Each method delegates actual numeric/index/append semantics to the original ST helper functions.
  return { variables: variableScopes };
}

/** Map a scope prefix to upstream methods; return a stable adapter whose data target remains request-local. */
function variableScope(prefix) {
  // Registration captures methods once, while upstream helpers read live bindings on each invocation.
  return { get: vars[`get${prefix}Variable`], set: vars[`set${prefix}Variable`], add: vars[`add${prefix}Variable`], inc: vars[`increment${prefix}Variable`], dec: vars[`decrement${prefix}Variable`], has: vars[`exists${prefix}Variable`], del: vars[`delete${prefix}Variable`] };
}
const variableScopes = { local: variableScope("Local"), global: variableScope("Global") };

/** Run the upstream getter for state/scope/key; restore any surrounding nested state afterwards. */
export function getVariable(state, scope, key) {
  const previous = activate(state);
  try { return variableScopes[scope].get(key); } finally { if (previous) activate(previous); }
}
/** Run the upstream setter for state/scope/key/value and return value; no persistence occurs. */
export function setVariable(state, scope, key, value) {
  const previous = activate(state);
  try { return variableScopes[scope].set(key, value); } finally { if (previous) activate(previous); }
}
/** Run the upstream append/add helper for state/scope/key/value and return its new value. */
export function addVariable(state, scope, key, value) {
  const previous = activate(state);
  try { return variableScopes[scope].add(key, value); } finally { if (previous) activate(previous); }
}

/** Append one local diagnostic to state; return empty text for the existing EJS/regex contract. */
export function diagnose(state, code, message, detail = {}) {
  // Exact source positions survive into the editor's entry and line mapping.
  state?.diagnostics.push({ code, message, ...detail });
  return "";
}

/** Record an upstream unknown macro call without changing its preserved output. */
export function diagnoseUnknown(call) {
  diagnose(active, "unsupported_macro", `未支持的宏：${call.name}。`, { macro: call.name, offset: call.globalOffset ?? call.range?.startOffset ?? 0 });
}

/** Record an upstream warning/error payload as a safe structured diagnostic. */
export function reportDiagnostic(code, details) {
  const call = details.call;
  diagnose(active, code, details.message || String(details.error?.message || "ST 宏执行失败。"), { ...(call ? { macro: call.name, offset: call.globalOffset ?? call.range?.startOffset ?? 0 } : {}), ...(details.offset != null ? { offset: details.offset } : {}) });
}

/** Build the upstream MacroEnv from this request's structured sources and current text. */
export function environment(text, state) {
  // Card fields remain independent of ordinary native instructions; the caller supplies the effective card snapshot.
  const c = state.context, companion = c.companion || {}, card = c.character_card || companion, persona = c.persona || {}, user = c.user || {};
  /** One-shot original substitution matches upstream MacroEnvBuilder; inserted text is not evaluated twice. */
  let originalSubstituted = false;
  return { content: text, contentHash: getStringHash(text), names: { user: name1, char: name2, group: name2, groupNotMuted: name2, notChar: name1 },
    character: { description: card.description ?? companion.description ?? companion.character_description ?? persona.identity ?? "", personality: card.personality ?? companion.personality ?? persona.personality ?? "", scenario: card.scenario ?? companion.scenario ?? persona.scenario ?? "", persona: typeof user === "string" ? "" : user.description ?? user.persona_description ?? "", charPrompt: card.system_prompt ?? companion.card_system_prompt ?? "", charInstruction: card.post_history_instructions ?? companion.post_history_instructions ?? "", mesExamplesRaw: card.mes_example ?? companion.mes_example ?? companion.mesExamples ?? "", charDepthPrompt: card.extensions?.depth_prompt?.prompt ?? companion.depth_prompt ?? "", creatorNotes: card.creator_notes ?? companion.creator_notes ?? "", version: card.character_version ?? companion.character_version ?? "", firstMessage: card.first_mes ?? companion.first_message ?? companion.first_mes ?? "", alternateGreetings: card.alternate_greetings ?? companion.alternate_greetings ?? [] },
    system: { model: c.model || "" }, functions: { original: () => {
      // Upstream consumes the raw original slot once; nested variable macros remain text unless explicitly reevaluated.
      if (originalSubstituted) return "";
      originalSubstituted = true;
      return c.original ?? "";
    }, postProcess: value => value }, dynamicMacros: { mode: c.mode || "" }, extra: {} };
}

export { parseMesExamples, getStringHash };
