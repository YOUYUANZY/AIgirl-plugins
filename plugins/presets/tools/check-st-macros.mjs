/** Exercise pinned upstream ST functions against their local host bridge, without network or persistence. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const ts = require("typescript");

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const vendor = path.join(root, "vendor/st-macros");

/** Extract the named top-level upstream function; return original code with its export keyword removed. */
async function originalFunction(file, name) {
  // Direct upstream execution is independent of the generator's host substitutions.
  const source = await readFile(path.join(vendor, "upstream", file), "utf8");
  const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  const node = ast.statements.find(item => ts.isFunctionDeclaration(item) && item.name?.text === name);
  assert.ok(node, `Pinned function ${name} must exist`);
  return source.slice(node.getStart(ast), node.end).replace(/^export\s+/, "");
}

/** Read one JSON-valued expression in context; return its isolated plain Node value. */
function value(context, expression) {
  // JSON normalization prevents cross-context object prototypes from obscuring compatibility failures.
  return JSON.parse(vm.runInContext(`JSON.stringify(${expression})`, context));
}

// The shipped resource order matches the native V8 loader; tests introduce no browser/Node globals inside it.
const context = vm.createContext({});
for (const file of ["vendor/ejs-3.1.10.min.js", "vendor/moment-2.30.1.min.js", "vendor/st-macros/st-macros.bundle.js", "engine/macros.js", "engine/runtime.js"]) {
  vm.runInContext(await readFile(path.join(root, file), "utf8"), context, { filename: file });
}
assert.ok(value(context, "STCompat.registeredMacros()").includes("setvar"));
assert.equal(value(context, "STCompat.version"), "1.19.0");

// Actual upstream parser, lazy variable effects, source warnings and request-local dictionaries remain observable.
const evaluate = request => value(context, `AIGirlPreset.evaluate(${JSON.stringify(request)})`);
const cardFields = evaluate({ action: "expand", payload: { text: "{{charPrompt}}/{{charInstruction}}/{{original}}/{{outlet::place}}/{{firstDisplayedMessageId}}", context: { companion: { name: "Alice", system_prompt: "native instruction" }, character_card: { system_prompt: "card prompt", post_history_instructions: "card tail" }, original: "original slot", world_info: { outlets: { place: "world text" } }, first_displayed_message_id: 3 } } });
assert.equal(cardFields.text, "card prompt/card tail/original slot/world text/3");
assert.deepEqual(cardFields.diagnostics, []);
const originalSlot = evaluate({ action: "expand", payload: { text: "{{original}}|{{original}}", context: { original: "base{{incvar::visits}}" } } });
assert.equal(originalSlot.text, "base{{incvar::visits}}|");
assert.deepEqual(originalSlot.variables.local, {});
const lazy = evaluate({ action: "expand", payload: { text: "{{setvar::n::1}}{{if false}}{{incvar::n}}{{else}}{{incvar::n}}{{/if}}/{{getvar::n}}/{{.n ?? {{incvar::n}}}}", seed: "same" } });
assert.equal(lazy.text, "2/2/2");
assert.equal(lazy.variables.local.n, 2);
assert.equal(evaluate({ action: "expand", payload: { text: "{{getvar::n}}" } }).text, "");
const unknown = evaluate({ action: "expand", payload: { text: "a\n{{notRegistered}}" } });
assert.equal(unknown.text, "a\n{{notRegistered}}");
assert.equal(unknown.diagnostics[0].offset, 2);
const options = { context: { now: "2026-10-21T12:34:00+08:00", locale: "en", companion: { name: "Alice" }, user: { display_name: "User" } }, seed: "same" };
const randomText = "{{random::A::B::C}}/{{pick::red::blue}}/{{roll::1d6}}/{{isodate}}/{{isotime}}";
const randomFirst = evaluate({ action: "expand", payload: { ...options, text: randomText } });
assert.equal(randomFirst.text, evaluate({ action: "expand", payload: { ...options, text: randomText } }).text);
assert.match(randomFirst.text, /^[ABC]\/(red|blue)\/[1-6]\/2026-10-21\/12:34$/);
const ejs = evaluate({ action: "render", payload: { ...options, language: "ejs", template: "{{setvar::x::2}}<% addvar('x',3); %><%- getvar('x') %>/<%- macros('{{char}}') %>" } });
assert.equal(ejs.text, "5/Alice");
assert.equal(ejs.variables.local.x, 5);

// Compare complete example blocks to the exact original functions, including header and newline behavior.
const exampleSource = await originalFunction("public/scripts/openai.js", "parseExampleIntoIndividual");
const original = vm.createContext({});
vm.runInContext("const name1='User',name2='Alice',selected_group=null; function getGroupNames(){return [];}", original);
vm.runInContext(exampleSource, original);
const examples = ["User: Hello\nAlice: Hi\nsecond line", "<START>\r\nUser: One\r\nAlice: Two\r\n<START>\r\nAlice: Three", ""];
for (const text of examples) {
  const result = evaluate({ action: "examples", payload: { text, user_name: "User", char_name: "Alice" } });
  const blocks = text ? (text.startsWith("<START>") ? text : "<START>\n" + text.trim()).split(/<START>/gi).slice(1).map(block => `<START>\n${block.trim()}\n`) : [];
  const expected = blocks.map(block => value(original, `parseExampleIntoIndividual(${JSON.stringify(block.replace(/<START>/i, "{Example Dialogue:}").replace(/\r/gm, ""))},true)`));
  assert.deepEqual(result.blocks, expected);
  assert.deepEqual(result.messages, expected.flat());
  assert.ok(result.messages.every(item => item.role === "system" && ["example_user", "example_assistant"].includes(item.name)));
}

// Round-trip conversion retains original ST extension precedence and less common entry controls.
vm.runInContext(await originalFunction("src/endpoints/characters.js", "convertWorldInfoToCharacterBook"), original);
const entries = { 7: { uid: 7, key: ["place"], keysecondary: ["other"], content: "Description", position: 4, order: 17, disable: false, probability: 50, sticky: 2, triggers: ["normal"], extensions: { custom: { keep: true }, position: 99 } } };
const input = JSON.stringify(entries);
assert.deepEqual(value(context, `STCompat.convertWorldInfoToCharacterBook('Book',${input})`), value(original, `convertWorldInfoToCharacterBook('Book',${input})`));
console.log("ST upstream macro, isolated variables, frozen randomness/time, EJS, example parsing and book conversion checks passed; model calls 0.");
