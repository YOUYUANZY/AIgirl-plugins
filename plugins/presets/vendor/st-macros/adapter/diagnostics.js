/** Translate ST diagnostics into editor data, without browser popups or account storage. */
import { reportDiagnostic } from "./host.js";

/** Build the upstream tagged runtime error from options; no UI or persistent side effects occur. */
export function createMacroRuntimeError({ message, call, def, macroName }) {
  // Keep the tag expected by the original engine's error boundary.
  return Object.assign(new Error(message), { name: "MacroRuntimeError", isMacroRuntimeError: true, macroName: macroName || call?.name || def?.name, macroRange: call?.range });
}
/** Record details from an upstream runtime warning; preserve any macro source position. */
export function logMacroRuntimeWarning(details) { reportDiagnostic("st_macro_warning", details); }
/** Record details from an upstream internal failure; preserve the original source attribution. */
export function logMacroInternalError(details) { reportDiagnostic("st_macro_error", details); }
/** Record macro registration warnings in the active request, when any. */
export function logMacroRegisterWarning(details) { reportDiagnostic("st_macro_registration_warning", details); }
/** Reject registration failures so a broken shipped upstream bundle cannot silently start. */
export function logMacroRegisterError(details) { throw new Error(details.message || "ST macro registration failed."); }
/** Record a general upstream error, keeping third-party internals out of serialized editor output. */
export function logMacroGeneralError(details) { reportDiagnostic("st_macro_error", details); }
/** Translate lexer/parser errors from details into location-bearing warnings; no text is rewritten. */
export function logMacroSyntaxWarning({ phase, errors }) {
  // Prefer the actual lexer offset or parser token offset over guessed line numbers.
  for (const error of errors || []) reportDiagnostic("st_macro_syntax_warning", { message: `${phase}: ${error.message}`, offset: error.offset ?? error.token?.startOffset ?? 0 });
}
