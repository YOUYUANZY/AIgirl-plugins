/** Build the pinned upstream ST parser and handlers for the existing local V8 runtime. */
import { readFile, writeFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const ts = require("typescript");
const { build } = require("esbuild");

const base = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../vendor/st-macros");
const upstream = path.join(base, "upstream");
const commit = "7e8663cd9c184a550b37238218bdd32c6efc68e9";
const check = process.argv.includes("--check");

/** Return a stable relative inventory below directory; files are read only, with no links followed. */
async function inventory(directory, prefix = "") {
  // Vendor inputs are explicit regular files, never the surrounding runtime or user data.
  const files = [];
  for (const item of await readdir(directory, { withFileTypes: true })) {
    const relative = path.posix.join(prefix, item.name);
    if (item.isDirectory()) files.push(...await inventory(path.join(directory, item.name), relative));
    else if (item.isFile()) files.push(relative);
    else throw new Error(`Unsupported vendor input: ${relative}`);
  }
  return files.sort();
}

/** Extract top-level named functions from the exact upstream file; return ESM with original bodies and comments. */
async function functions(file, names) {
  // TypeScript's parser locates whole functions; no brace-regex rewriting can truncate template literals.
  const source = await readFile(path.join(upstream, file), "utf8");
  const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  return names.map(name => {
    const node = ast.statements.find(item => ts.isFunctionDeclaration(item) && item.name?.text === name);
    if (!node) throw new Error(`Pinned upstream function missing: ${file}::${name}`);
    return source.slice(node.getFullStart(), node.end).replace(/\bexport\s+(?=function)/, "").trim();
  }).join("\n\n");
}

/** Replace one pinned text fragment; reject source drift instead of silently emitting a partial adapter. */
function replaceOne(source, original, replacement) {
  // A changed upstream boundary must be reviewed before regenerated runtime code can be shipped.
  if (source.split(original).length !== 2) throw new Error(`Upstream adapter boundary changed: ${original}`);
  return source.replace(original, replacement);
}

/** Create virtual pure modules from upstream functions, redirecting only persistence and application context. */
async function fragments() {
  // Keep algorithms upstream-owned while replacing the host's storage and UI boundaries explicitly.
  const utils = await functions("public/scripts/utils.js", ["getStringHash", "isTrueBoolean", "isFalseBoolean", "convertValueType", "timestampToMoment", "parseTimestamp", "regexFromString"]);
  const variableNames = ["getLocalVariable", "setLocalVariable", "getGlobalVariable", "setGlobalVariable", "addLocalVariable", "addGlobalVariable", "incrementLocalVariable", "incrementGlobalVariable", "decrementLocalVariable", "decrementGlobalVariable", "existsLocalVariable", "existsGlobalVariable", "deleteLocalVariable", "deleteGlobalVariable"];
  const variables = await functions("public/scripts/variables.js", variableNames);
  const examples = await functions("public/scripts/openai.js", ["parseExampleIntoIndividual", "setOpenAIMessageExamples"]);
  const exampleBlocks = await functions("public/script.js", ["parseMesExamples"]);
  const book = await functions("src/endpoints/characters.js", ["convertWorldInfoToCharacterBook"]);
  const regex = await functions("public/scripts/extensions/regex/engine.js", ["sanitizeRegexMacro", "getRegexedString", "runRegexScript", "filterString"]);
  return {
    "utils": `import {moment,getCurrentLocale} from 'st-host'; const dateCache=new Map();\n${utils.replace("value instanceof SlashCommandClosure || ", "")}\nexport {getStringHash,isTrueBoolean,isFalseBoolean,convertValueType,timestampToMoment,regexFromString};`,
    "variables": `import {chat_metadata,extension_settings,markLocalVariableWrite,markGlobalVariableWrite} from 'st-host'; import {convertValueType} from 'st-utils';\n${variables.replaceAll("saveMetadataDebounced();", "markLocalVariableWrite();").replaceAll("saveSettingsDebounced();", "markGlobalVariableWrite();")}\nexport {${variableNames.join(",")}};`,
    "examples": `import {name1,name2,selected_group,getGroupNames,power_user,main_api,substituteParams} from 'st-host';\n${exampleBlocks}\n${examples}\nexport {parseMesExamples,parseExampleIntoIndividual,setOpenAIMessageExamples};`,
    "book": `${book}\nexport {convertWorldInfoToCharacterBook};`,
    "regex": `/** Bind whole upstream regex functions to one explicit execution; dependencies supplies only local data and macro calls. */
export function createRegexExecutor(dependencies) {
  // Storage discovery stays outside the original stage and replacement algorithms.
  const {substituteParams,substituteParamsExtended,RegexProvider,getRegexScripts,extension_settings,console}=dependencies;
  const substitute_find_regex={NONE:0,RAW:1,ESCAPED:2};
${regex}
  // Observe the real invocation without modifying the upstream function bodies.
  runRegexScript=dependencies.observe(runRegexScript);
  return getRegexedString;
}`,
  };
}

// Freeze every upstream/dependency byte separately from editable host adapters and generated output.
const sourceFiles = [...(await inventory(upstream)).map(file => `upstream/${file}`), ...(await inventory(path.join(base, "deps"))).map(file => `deps/${file}`)];
const manifest = { version: "1.19.0", commit, files: {} };
for (const file of sourceFiles) manifest.files[file] = createHash("sha256").update(await readFile(path.join(base, file))).digest("hex");
const manifestText = JSON.stringify(manifest, null, 2) + "\n";
if (process.argv.includes("--record-sources")) await writeFile(path.join(base, "sources.json"), manifestText);
else if (await readFile(path.join(base, "sources.json"), "utf8") !== manifestText) throw new Error("Pinned ST source hashes changed; review before --record-sources.");

const pure = await fragments();
const host = path.join(base, "adapter/host.js");
const virtualNames = { "st-host": host, "st-utils": "utils", "st-variables": "variables", "st-examples": "examples", "st-book": "book", "st-regex": "regex" };
const output = await build({
  absWorkingDir: base,
  entryPoints: [path.join(base, "adapter/bootstrap.js")], bundle: true, write: false, format: "iife", platform: "neutral", target: "es2022", charset: "utf8",
  legalComments: "inline", external: ["crypto"], logLevel: "silent",
  plugins: [{ name: "st-host-boundaries", setup(builder) {
    // Browser and filesystem entrypoints are replaced with specific local data adapters, never global fake DOMs.
    builder.onResolve({ filter: /^st-/ }, args => {
      const target = virtualNames[args.path];
      if (!target) throw new Error(`Unknown ST host module ${args.path}`);
      return path.isAbsolute(target) ? { path: target } : { path: target, namespace: "st-pure" };
    });
    builder.onLoad({ filter: /.*/, namespace: "st-pure" }, args => ({ contents: pure[args.path], loader: "js", resolveDir: base }));
    builder.onResolve({ filter: /(?:^|\/)(?:lib|script|utils|MacroDiagnostics|RossAscends-mods|power-user|instruct-mode|textgen-settings|constants)\.js$/ }, args => {
      const filename = path.basename(args.path);
      if (filename === "utils.js") return { path: "utils", namespace: "st-pure" };
      if (filename === "lib.js") return { path: path.join(base, "adapter/libraries.js") };
      if (filename === "MacroDiagnostics.js") return { path: path.join(base, "adapter/diagnostics.js") };
      return { path: host };
    });
    builder.onLoad({ filter: /(?:MacroCstWalker|MacroEngine|core-macros|variable-macros|chat-macros)\.js$/ }, async args => {
      let source = (await readFile(args.path, "utf8")).replace(/\r\n/g, "\n");
      if (source.includes("SillyTavern.getContext()")) source = `import {getVariableContext} from 'st-host';\n` + source.replaceAll("SillyTavern.getContext()", "getVariableContext()");
      if (args.path.endsWith("core-macros.js")) {
        source = `import {currentInput,requestRandom} from 'st-host';\n` + source;
        source = replaceOne(source, "(/** @type {HTMLTextAreaElement} */(document.querySelector('#send_textarea')))?.value ?? ''", "currentInput()");
        source = replaceOne(source, "seedrandom('added entropy.', { entropy: true })", "requestRandom");
      }
      if (args.path.endsWith("MacroEngine.js")) source = `import {diagnoseUnknown} from 'st-host';\n` + replaceOne(source, "return raw; // Unknown macro: keep macro syntax, but nested macros inside rawInner are already resolved.", "diagnoseUnknown(call); return raw; // Preserve upstream output and add local source diagnostics.");
      if (args.path.endsWith("chat-macros.js")) source = `import {firstDisplayedMessageId} from 'st-host';\n` + replaceOne(source, "const mesElement = document.querySelector('#chat .mes');\n    const mesId = Number(mesElement?.getAttribute('mesid'));", "const mesId = firstDisplayedMessageId();");
      return { contents: source, loader: "js", resolveDir: path.dirname(args.path) };
    });
  } }],
});
const bundle = `/* SillyTavern 1.19.0 ${commit}; AGPL-3.0, sources and dependency licenses adjacent. Generated by plugins/presets/tools/build-st-macros.mjs. */\n` + output.outputFiles[0].text;
if (check) {
  if (await readFile(path.join(base, "st-macros.bundle.js"), "utf8") !== bundle) throw new Error("ST macro bundle is stale; run node plugins/presets/tools/build-st-macros.mjs.");
} else await writeFile(path.join(base, "st-macros.bundle.js"), bundle);
console.log(`ST 1.19.0 macro sources verified; bundle ${check ? "matches" : "generated"} (${Buffer.byteLength(bundle)} bytes).`);
