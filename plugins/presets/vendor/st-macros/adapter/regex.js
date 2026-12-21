/** Bind pinned upstream regex algorithms to an explicit macro state without browser or storage globals. */
import { createRegexExecutor } from "st-regex";
import { regexFromString } from "st-utils";
import { diagnose, string } from "./host.js";

/** Execute payload's rules and stage against state using expand; return text, updating only its variables/diagnostics/steps. */
export function applyRegex(payload, state, expand) {
  // Existing native callers may omit optional ST fields; normalize their in-memory execution shape once.
  const rules = (payload.rules || []).map(rule => ({ trimStrings: [], replaceString: "", placement: [], ...rule }));
  let current = null;
  const provider = { instance: {
    /** Compile value with ST's parser; return a replacement observer or null, recording invalid expressions in state. */
    get(value) {
      // Count actual replacement callbacks, retaining the original upstream capture and macro processing sequence.
      const compiled = regexFromString(value);
      if (!compiled) {
        diagnose(state, "invalid_regex", "无效JavaScript正则。", { rule_id: current.rule.id || current.rule.scriptName || "" });
        return null;
      }
      current.compiled = true;
      return {
        /** Replace input using the original RegExp and replacement callback; return resulting text while counting real matches. */
        [Symbol.replace](input, replacement) {
          // Use the native algorithm directly; no preliminary matching pass or duplicate macro evaluation occurs.
          return RegExp.prototype[Symbol.replace].call(compiled, input, function countedReplacement(...captures) {
            current.matches++;
            return replacement(...captures);
          });
        },
      };
    },
  } };
  const getRegexedString = createRegexExecutor({
    RegexProvider: provider, extension_settings: { disabledExtensions: [] }, console: { warn() {}, debug() {} },
    /** Return this operation's already selected rules; no input and no storage lookup. */
    getRegexScripts() { return rules; },
    /** Expand text with optional name2Override in the current state; return substituted text and retain variable effects. */
    substituteParams(text, options = {}) { return expand(text, state, options); },
    /** Expand text with optional per-macro postProcessFn; additionalMacro is unused by the upstream regex callers. */
    substituteParamsExtended(text, additionalMacro = {}, postProcessFn) { return expand(text, state, { postProcessFn, dynamicMacros: additionalMacro }); },
    /** Wrap original's invocation to record its actual rule decision/result; return the same signature and text. */
    observe(original) {
      return function observedRule(rule, text, options) {
        // The upstream selector owns stage/depth/edit filtering; this wrapper observes only calls it actually makes.
        current = { rule, compiled: false, matches: 0 };
        const started = Date.now();
        const result = original(rule, text, options);
        if (current.compiled) {
          const scope = rule.scope ?? payload.scope;
          state.steps.push({ id: rule.id || "", rule_id: rule.id || "", name: rule.scriptName || rule.name || "",
            ...(scope != null ? { scope } : {}), ...(rule.source_index != null ? { source_index: rule.source_index } : {}),
            target: payload.target || ((payload.is_markdown ?? payload.isMarkdown) ? "display" : (payload.is_prompt ?? payload.isPrompt) ? "prompt" : payload.placement === 1 ? "input" : "raw_reply"),
            matches: current.matches, changed: result !== text, before_chars: text.length, after_chars: result.length,
            elapsed_ms: Math.max(0, Date.now() - started) });
        }
        return result;
      };
    },
  });
  // Pass the explicit placement and stage to the original selector; no global ST context is exposed.
  return getRegexedString(string(payload.text), payload.placement, { depth: payload.depth,
    isMarkdown: payload.is_markdown ?? payload.isMarkdown ?? false,
    isPrompt: payload.is_prompt ?? payload.isPrompt ?? false, isEdit: payload.is_edit ?? payload.isEdit ?? false });
}
