# 预设运行器随包资源

这些浏览器脚本只在本机 V8 isolate 内加载，不访问文件、网络或数据库。

| 文件 | 固定来源 | SHA-256 | 许可 |
|---|---|---|---|
| ejs-3.1.10.min.js | https://cdn.jsdelivr.net/npm/ejs@3.1.10/ejs.min.js | 14c83c9d64fbfe35a8c0b74338534dc6d3bc01c64cd07ae2e2555eed69780ed3 | Apache-2.0，见 EJS-LICENSE |
| moment-2.30.1.min.js | https://cdn.jsdelivr.net/npm/moment@2.30.1/min/moment-with-locales.min.js | 69ad644b0ab4b3c39486a909655430e53a3436ef05b207b127e74da669d97325 | MIT，见 MOMENT-LICENSE |

预设加载固定的 SillyTavern 1.19.0 宏引擎、Moment 和 EJS。来源清单及许可证随包发布。 [ST 宏资源](st-macros/README.md)
