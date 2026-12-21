/** Public synchronous surface of the pinned ST algorithms used by local presets and world books. */
import { MacroEngine } from "../upstream/public/scripts/macros/engine/MacroEngine.js";
import { MacroRegistry } from "../upstream/public/scripts/macros/engine/MacroRegistry.js";
import { registerCoreMacros } from "../upstream/public/scripts/macros/definitions/core-macros.js";
import { registerEnvMacros } from "../upstream/public/scripts/macros/definitions/env-macros.js";
import { registerVariableMacros } from "../upstream/public/scripts/macros/definitions/variable-macros.js";
import { registerChatMacros } from "../upstream/public/scripts/macros/definitions/chat-macros.js";
import { registerTimeMacros } from "../upstream/public/scripts/macros/definitions/time-macros.js";
import * as host from "./host.js";
import { parseMesExamples, parseExampleIntoIndividual, setOpenAIMessageExamples } from "st-examples";
import { convertWorldInfoToCharacterBook } from "st-book";
import { applyRegex as executeRegex } from "./regex.js";

// Use original registration functions; each host-bound dependency is explicit and synchronous.
registerCoreMacros(); registerEnvMacros(); registerVariableMacros(); registerChatMacros(); registerTimeMacros();

/** Expand text in state using the original engine; options supplies optional name, dynamic macros and per-value postprocessing. */
function expand(text, state, options = {}) {
  const previous = host.activate(state);
  try {
    // ST's lexer deliberately treats non-ASCII macro names as text; retain output while preserving editor diagnostics.
    const source = String(text ?? "");
    for (const match of source.matchAll(/(?<!\\)\{\{\s*([^\x00-\x7F{}\s][^{}:\s]*)[^{}]*\}\}/g)) host.diagnose(state, "unsupported_macro", `未支持的宏：${match[1]}。`, { macro: match[1], offset: match.index });
    // Regex escaping belongs to each substituted macro value, retaining the original surrounding expression syntax.
    const environment = host.environment(source, state);
    if (options.postProcessFn) environment.functions.postProcess = options.postProcessFn;
    if (options.name2Override !== undefined) environment.names.char = options.name2Override;
    if (options.dynamicMacros) Object.assign(environment.dynamicMacros, options.dynamicMacros);
    return MacroEngine.evaluate(source, environment);
  }
  finally { if (previous) host.activate(previous); }
}

/** Apply payload's pinned native regex functions to the supplied state; return text without creating another macro state. */
function applyRegex(payload, state) {
  // World books and presets use the same pure boundary and retain the caller's current variable/random stream.
  return executeRegex(payload, state, expand);
}

/** Parse card example text using explicit participant options; return upstream's array of complete message blocks. */
function parseExamples(text, options = {}) {
  const previous = host.exampleContext(options);
  try { return setOpenAIMessageExamples(parseMesExamples(String(text || ""), false)); }
  finally { host.restoreExampleContext(previous); }
}

// Keep the existing AIGirlMacros wrapper separate so callers load one stable compatibility surface.
export default { expand, applyRegex, parseExamples, parseExampleIntoIndividual, convertWorldInfoToCharacterBook,
  createState: host.createState, string: host.string, truth: host.truth, getVariable: host.getVariable, setVariable: host.setVariable, addVariable: host.addVariable, diagnose: host.diagnose,
  registeredMacros: () => MacroRegistry.getAllMacros().map(item => item.name),
  macroBindings: () => MacroRegistry.getAllMacros({excludeHiddenAliases:true}).map(item => ({
    name: item.name, type: item.returnType || "文本", description: item.description,
    writes: /^(set|add|inc|dec|delete|flush)(global)?var$/i.test(item.aliasOf || item.name),
    example: item.exampleUsage?.[0] || "{{" + item.name + (item.unnamedArgDefs || []).slice(0, item.minArgs).map(arg => "::" + arg.name).join("") + "}}"
  })) };
