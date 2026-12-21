/* ST 1.19.0 upstream engine bridge; load vendor/st-macros/st-macros.bundle.js before this file. */
(function () {
    'use strict';
    // Keep existing EJS, regex and Python callers on one contract while upstream owns parsing and macro execution.
    if (!globalThis.STCompat) throw new Error('固定 ST 宏运行资源未加载。');
    const { createState, expand, string, truth, getVariable, setVariable, addVariable, diagnose } = STCompat;
    globalThis.AIGirlMacros = { createState, expand, string, truth, getVariable, setVariable, addVariable, diagnose };
})();
