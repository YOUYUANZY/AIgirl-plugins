# 固定 SillyTavern 宏与角色卡转换资源

来源：[SillyTavern 1.19.0](https://github.com/SillyTavern/SillyTavern/tree/7e8663cd9c184a550b37238218bdd32c6efc68e9)，commit `7e8663cd9c184a550b37238218bdd32c6efc68e9`。`upstream/` 保留原文件；`sources.json` 逐文件校验其 SHA-256。许可全文为 `upstream/LICENSE`（AGPL-3.0）。此目录属于提示词兼容运行资源，不保存用户角色卡、世界书或变量。

运行时加载顺序：既有 EJS、Moment → `st-macros.bundle.js` → `engine/macros.js` → 既有模板运行器。原宏 lexer、parser、registry、CST walker、flags、engine 和 core/env/variable/chat/time 注册函数进入 bundle；原浏览器 `MacroEnvBuilder` 和弹窗诊断入口不加载。`engine/macros.js` 只保留 AIGirlMacros 调用契约，解析与求值由上游代码完成。

在项目根目录执行下列命令。构建需要 Node.js、TypeScript 和 esbuild。

```powershell
node plugins/presets/tools/build-st-macros.mjs
node plugins/presets/tools/build-st-macros.mjs --check
node plugins/presets/tools/check-st-macros.mjs
```

生成使用项目已有 esbuild/TypeScript，不下载依赖或启动 Node 后端。`--record-sources` 仅用于经过审查的来源更新；普通生成和检查都会拒绝来源哈希变化。bundle 采用固定资源和确定输出，不包含构建时间。

第三方固定依赖：Chevrotain 11.2.0（`deps/CHEVROTAIN-LICENSE`，Apache-2.0）、seedrandom 3.0.5（`deps/SEEDRANDOM-LICENSE` 保留含完整 MIT 许可的原 README）、droll 0.2.1（`deps/DROLL-LICENSE`）。版本与上游 lockfile 对齐；文件来自对应固定版本 npm 发布物的 jsDelivr 镜像。既有 Moment 2.30.1 继续复用，许可见父目录。

## 适配边界

- `adapter/host.js` 把本次 JSON 来源转换为 MacroEnv 和 ST 消息读取形状；local/global 字典仍为独立草稿，原变量 getter/setter/add/index 算法写入内存，由既有 Python 事务提交。
- 构建时将两个 `SillyTavern.getContext()` 调用改接变量桥；输入框和首条显示消息改读显式上下文。没有提供 document/window/jQuery、浏览器存储或假事件总线。
- 原随机选项 handler 使用请求随机流，保证预算试算重放；原 pick、列表拆分、骰子算法保留。Moment 无参调用使用请求冻结的时间、偏移和语言。
- 未知宏保留上游输出，并增加项目的位置诊断；上游按普通文本保留的非 ASCII 宏名仅补诊断，不自行解析执行。
- text completion、群聊页面、slash commands、事件监听与 instruct 模板不在此聊天补全运行环境内；调用到不可用的 instruct 格式器会显式失败。角色卡作者说明等字段不会自动加入提示词，只有明确宏或条目读取才输出。

## 同步调用

`globalThis.STCompat` 提供：

- `createState(context, variables, seed)`、`expand(text, state)`、`string/truth/getVariable/setVariable/addVariable/diagnose`：保持既有 AIGirlMacros/EJS 使用方式。
- `parseExamples(text, {userName, charName, groupNames?, selectedGroup?})`：复用原 `parseMesExamples`、`setOpenAIMessageExamples`、`parseExampleIntoIndividual`，返回二维示例块；消息包含 `role/content/name`。示例的两个说话方均为 system，name 为 example_user/example_assistant；不伪造真实历史 ID。
- `convertWorldInfoToCharacterBook(name, entries)`：复用上游纯函数，将独立书的 uid→条目对象转换为角色卡内嵌 `{name,entries:[]}`；原未知 extensions 及已定义选项保留。
- `applyRegex(payload, state)`：复用固定原 `getRegexedString/runRegexScript/filterString/sanitizeRegexMacro/regexFromString` 声明；来源发现由调用方完成，正文、宏变量和随机流沿用传入状态。实际替换回调提供匹配统计，无效表达式保留 `invalid_regex` 诊断。

`action="regex_batch"` 在一次隔离执行中按顺序处理同阶段文字项。共享上下文和命名规则组只传一次，各项保留独立 seed 与步骤归属，变量逐项累计。预设编译通过这条边界处理发送正则。

既有运行器新增 `action="examples"`，payload 为 `text/user_name/char_name`，返回 `blocks` 二维数组和 `messages` 扁平数组。转换不会写变量、消息、费用或运行记录。与上游调用顺序一致，调用方先在明确宏阶段展开样例里的 `{{user}}`、`{{char}}` 等标记，再传入实际参与者名字进行解析；纯解析器不会隐式执行第二次变量副作用。

专项检查直接执行固定原示例/书转换函数进行对照，并运行完整 bundle 的嵌套条件、变量隔离、冻结随机/时间、EJS 和错误定位；自动检查不访问网络或调用模型。

生成入口 adapter/bootstrap.js 先安装宿主值和变量函数。宏语法、旧式标签、控制字符、显式展开选项以及宏目录等操作首次使用时加载完整适配器。两条路径共用同一份宿主状态和固定的上游算法。
