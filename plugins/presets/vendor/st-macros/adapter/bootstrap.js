/* Each isolate loads the ST grammar on its first macro operation. */
import * as host from "./host.js";

const runtime = () => require("./index.js").default;
const api = {
  version: "1.19.0", commit: "7e8663cd9c184a550b37238218bdd32c6efc68e9",
  createState: host.createState, string: host.string, truth: host.truth,
  getVariable: host.getVariable, setVariable: host.setVariable, addVariable: host.addVariable, diagnose: host.diagnose,
  expand(text, state, options) {
    // Braces, non-EJS tags and ST's private control marker can invoke upstream pre/post processing.
    const source = String(text ?? "");
    if (/[{}\x00]|<(?!%)/.test(source) || options) return runtime().expand(source, state, options);
    const previous = host.activate(state);
    if (previous) host.activate(previous);
    return source;
  },
};
for (const key of ["registeredMacros", "macroBindings", "parseExamples", "parseExampleIntoIndividual", "convertWorldInfoToCharacterBook", "applyRegex"]) {
  api[key] = (...args) => runtime()[key](...args);
}
globalThis.STCompat = api;
