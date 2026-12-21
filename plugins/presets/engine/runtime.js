/* 本地 V8 的 EJS、消息输出和 ST 正则入口；只往返 JSON，不执行持久化或模型调用。 */
(function () {
    'use strict';
    const M = globalThis.AIGirlMacros;
    // 同一组名称用于写入模板环境和生成编辑器目录。后缀是对象公开的常用子字段。
    const valueBindings = {
        companion:["当前伴侣",{id:"编号", name:"名称", description:"设定", system_prompt:"角色指令"}],
        user:["用户",{name:"名称"}], materials:["可读材料"], mode:["当前模式"], model:["当前模型"],
        timezone:["本地时区"], trigger:["触发方式"], local_now:["本地时间"], summaries:["摘要"],
        persona:["用户设定"], character_card:["角色卡"], profile:["档案"],
        time_context:["时间辅助字段",{last_user_at:"上一条用户消息时间",last_message_at:"上一条消息时间",
            since_last_user_seconds:"距上一条用户消息的秒数",since_last_message_seconds:"距上一条消息的秒数"}],
    };

    function contextValues(context) {
        return Object.fromEntries(Object.keys(valueBindings).map(key => [key, context[key]]));
    }

    /** 递归冻结 value 及嵌套输入；返回相同对象，防止模板误改来源历史。 */
    function freeze(value) {
        // 输入为无循环的 JSON；变量另存可写副本，不包含在只读上下文里。
        if (value && typeof value === 'object' && !Object.isFrozen(value)) {
            Object.values(value).forEach(freeze);
            Object.freeze(value);
        }
        return value;
    }

    /** 用 role/content/sourceIds 添加来源可追溯消息；state 与 messages 属于单次执行。 */
    function emitMessage(state, messages, role, content, sourceIds) {
        // 来源可以传消息对象；统一保留稳定 ID，当前输入标志从来源推导。
        if (!['system', 'user', 'assistant', 'tool'].includes(role)) throw new Error('消息角色必须是 system、user、assistant 或 tool。');
        const ids = [...new Set((sourceIds || []).map(item => String(typeof item === 'object' ? item.id : item)))];
        const current = state.context.current_input;
        messages.push({ role, content: M.string(content), source_ids: ids, current_input: !!current && ids.includes(String(current.id)) });
        return '';
    }

    /** 建立 EJS 作者上下文；state 可写变量副本、messages 为本轮消息输出，返回帮助函数。 */
    function templateContext(state, messages) {
        const context = freeze(state.context);
        const helpers = Object.create(null);
        // 帮助函数与原生宏使用同一变量存储；上下文资料保持只读。
        Object.assign(helpers, context, contextValues(context), {
            history: context.history || [], summaries: context.summaries || [], current_input: context.current_input || null,
            persona: context.persona || {}, user: context.user || {}, companion: context.companion || {},
            variables: state.variables, local: state.variables.local, global: state.variables.global,
            /** 按 role/content/source_ids 添加消息，返回空串供 EJS 文本插值调用。 */
            emit(role, content, source_ids = []) { return emitMessage(state, messages, role, content, source_ids); },
            /** 添加当前输入及其来源；无 current_input 时不添加消息，返回空串。 */
            emitCurrent() {
                const current = context.current_input;
                return current ? emitMessage(state, messages, current.role || 'user', current.content, [current.id]) : '';
            },
            /** 按 options 筛选历史并可包含当前输入；消息保留角色和来源，返回空串。 */
            emitHistory(options = {}) {
                // 默认等同 ST chatHistory：历史与本轮输入共同组成一次对话流。
                let items = [...(context.history || [])];
                if (options.include_current !== false && options.includeCurrent !== false && context.current_input) items.push(context.current_input);
                const modes = options.modes || (options.mode ? [options.mode] : null);
                const roles = options.roles || (options.role ? [options.role] : null);
                if (modes) items = items.filter(item => modes.includes(item.mode));
                if (roles) items = items.filter(item => roles.includes(item.role));
                if (typeof options.filter === 'function') items = items.filter(options.filter);
                // 最近 N 先在筛选后的时间正序上截取，再调整展示方向；倒序不能变成最早 N。
                if (options.limit != null) items = options.limit > 0 ? items.slice(-options.limit) : [];
                if (options.reverse) items.reverse();
                for (const item of items) emitMessage(state, messages, options.as_role || options.asRole || item.role, options.content === 'raw' ? item.raw : options.content === 'body' ? item.body : item.content, [item.id]);
                return '';
            },
            /** 按 options 筛选、限量、反转和包装摘要，保留摘要来源；返回空串，不自动排除原文。 */
            emitSummaries(options = {}) {
                // 素材状态由作者明确筛选；取最近N后再反转，不能修改被冻结的来源数组。
                let items = [...(context.summaries || [])];
                if (typeof options.filter === 'function') items = items.filter(options.filter);
                if (options.limit != null) items = options.limit > 0 ? items.slice(-options.limit) : [];
                if (options.reverse) items.reverse();
                for (const item of items) emitMessage(state, messages, options.role || 'system', M.string(options.prefix || '') + M.string(item.content) + M.string(options.suffix || ''), [item.id]);
                return '';
            },
            /** 显式求值 text 中的原生宏；返回展开文本并保留本次变量副作用。 */
            macros(text) { return M.expand(text, state); },
        });
        helpers.facts = factBindings(context.facts);
        // helper 沿 ST 变量助手的数值转换；需要严格布尔/原始类型时读取 variables.local/global。
        for (const scope of ['local', 'global']) {
            const prefix = scope === 'global' ? 'global' : '';
            helpers['get' + prefix + 'var'] = key => M.getVariable(state, scope, String(key));
            helpers['set' + prefix + 'var'] = (key, value = '') => M.setVariable(state, scope, String(key), value);
            helpers['add' + prefix + 'var'] = (key, value) => M.addVariable(state, scope, String(key), value);
            helpers['inc' + prefix + 'var'] = key => M.addVariable(state, scope, String(key), 1);
            helpers['dec' + prefix + 'var'] = key => M.addVariable(state, scope, String(key), -1);
            helpers['has' + prefix + 'var'] = key => Object.hasOwn(state.variables[scope], String(key));
            helpers['delete' + prefix + 'var'] = key => { delete state.variables[scope][String(key)]; return ''; };
        }
        return helpers;
    }

    function factBindings(values = {}) {
        return new Proxy(values, {get(target, key) {
            if (typeof key === 'string' && key.includes('.') && !Object.hasOwn(target, key))
                throw new Error('未声明事实 ' + key);
            return target[key];
        }});
    }

    function projectionContext(state, payload, annotations) {
        const data = freeze(state.context);
        const variables = freeze(state.variables);
        return {...data, ...contextValues(data), facts: factBindings(data.facts), local: variables.local, global: variables.global, variables,
            placements: freeze(payload.placements || []), step: freeze(payload.step || {}),
            annotate(target, side, text) { annotations.push({target, side, text}); return ''; },
            formatText(template, values) { return ejs.render(template, values); },
        };
    }

    function bindings(state) {
        const normal = templateContext(state, []);
        const project = projectionContext(state, {}, []);
        const examples = {emit: 'emit("system", "正文")', emitCurrent: 'emitCurrent()',
            emitHistory: 'emitHistory({limit: 3, include_current: false})', emitSummaries: 'emitSummaries()',
            macros: 'macros("{{user}}")', annotate: 'annotate(placements[0].id, "before", "标注")',
            formatText: 'formatText("<" + "%= value %" + ">", {value: "示例"})'};
        const items = [];
        for (const key of new Set([...Object.keys(normal), ...Object.keys(project)])) {
            if (typeof (normal[key] ?? project[key]) !== 'function') continue;
            const write = /^(set|add|inc|dec|delete)(global)?var$/.test(key);
            const args = /^(set|add)/.test(key) ? '"名称", 1' : '"名称"';
            items.push({name:key, example:examples[key] || key + '(' + args + ')',
                output:key.startsWith('emit') ? 'messages' : null, project:Object.hasOwn(project,key),
                normal:Object.hasOwn(normal,key), statement:write || key.startsWith('emit') || key === 'annotate',
                type:write ? '写入变量' : key.startsWith('emit') ? '输出消息' : key === 'annotate' ? '添加标注' : '函数'});
        }
        const values = {variables:"变量", local:"伴侣变量", global:"全局变量", placements:"本步保留位置", step:"本步消息来源"};
        for (const [key,[title,children]] of Object.entries(valueBindings)) {
            values[key] = title;
            for (const [field,label] of Object.entries(children || {})) values[key + "." + field] = title + " · " + label;
        }
        return {helpers:items, macros:STCompat.macroBindings(), values};
    }

    function freezeClock(iso) {
        const NativeDate = Date;
        const instant = NativeDate.parse(iso);
        function SnapshotDate(...args) {
            if (!new.target) return new NativeDate(instant).toString();
            return Reflect.construct(NativeDate, args.length ? args : [instant], new.target);
        }
        SnapshotDate.prototype = NativeDate.prototype;
        SnapshotDate.prototype.constructor = SnapshotDate;
        Object.assign(SnapshotDate, {now: () => instant, parse: NativeDate.parse, UTC: NativeDate.UTC});
        globalThis.Date = SnapshotDate;
    }

    /** Apply payload's regex rules to state; return text while retaining the caller's variables and diagnostics. */
    function regex(payload, state) {
        // The original pinned ST selector/replacer is shared with the world-book execution boundary.
        return STCompat.applyRegex(payload, state);
    }

    /** Execute payload's ordered items in one isolate; return per-item results and the final variable snapshot. */
    function regexBatch(payload) {
        // Context and rule sets cross the JSON boundary once; only explicit variable writes flow between items.
        const items = [], diagnostics = [], steps = [];
        let variables = payload.variables || {};
        for (const [index, item] of (payload.items || []).entries()) {
            const key = item.rules_key || 'preset';
            if (!Object.hasOwn(payload.rule_sets || {}, key)) throw new Error('未知正则来源组：' + key);
            const result = evaluate({ action: 'regex', payload: { ...item, context: payload.context || {}, variables,
                rules: payload.rule_sets[key] } });
            variables = result.variables;
            items.push({ ...result, ...(item.key !== undefined ? { key: item.key } : {}) });
            const owner = { item_index: index, ...(item.key !== undefined ? { key: item.key } : {}) };
            diagnostics.push(...result.diagnostics.map(value => ({ ...value, ...owner })));
            steps.push(...result.steps.map(value => ({ ...value, ...owner })));
            // Do not advance later variable effects after the first failing item; the Python transaction owns rollback.
            if (result.error || result.diagnostics.some(value => value.code === 'invalid_regex')) {
                return { items, variables, diagnostics, steps, ...(result.error ? { error: result.error } : {}) };
            }
        }
        return { items, variables, diagnostics, steps };
    }

    /** 执行 JSON request 的 action/payload；返回文本、消息、变量副本和位置诊断。 */
    function evaluate(request) {
        const payload = request.payload || {};
        if (request.action === 'regex_batch') return regexBatch(payload);
        const state = request.action === 'project'
            ? {context:payload.context, variables:payload.variables || {local:{},global:{}},
               random:new Math.seedrandom(payload.seed), diagnostics:[]}
            : M.createState(payload.context, payload.variables, payload.seed);
        state.steps = [];
        const messages = [];
        /** Complete card example blocks; independent of real history and current-input source IDs. */
        let blocks;
        let text = '';
        try {
            // 预算试算与预览复用 seed，EJS 的 Math.random 也遵循同一随机初态。
            Math.random = state.random;
            // 三个入口共享同一变量和诊断契约，持久写回完全由 Python 事务控制。
            if (request.action === 'catalog') return bindings(state);
            if (request.action === 'project') {
                const annotations = [];
                delete Math.seedrandom;
                freezeClock(state.context.now);
                const rendered = ejs.render(payload.template, projectionContext(state, payload, annotations), {filename:'preset.ejs'});
                if (rendered.trim()) throw new Error('随消息模板请用 annotate 指定文字的位置');
                return {annotations};
            }
            if (request.action === 'expand') text = M.expand(payload.text, state);
            else if (request.action === 'regex') text = regex(payload, state);
            else if (request.action === 'examples') {
                // The original ST parser keeps examples separate from real history, including optional API name fields.
                blocks = STCompat.parseExamples(payload.text, {
                    userName: payload.user_name ?? payload.userName ?? state.context.user?.display_name ?? state.context.user?.name ?? 'User',
                    charName: payload.char_name ?? payload.charName ?? state.context.companion?.name ?? 'Character',
                });
                messages.push(...blocks.flat());
            }
            else if (request.action === 'render') {
                const source = payload.skip_macros ? String(payload.template ?? '') : M.expand(payload.template, state);
                text = payload.language === 'ejs' ? ejs.render(source, templateContext(state, messages), { filename: payload.filename || 'preset.ejs', compileDebug: true }) : source;
                // EJS 结果中的宏保持字面值，作者可用 macros() 明确执行第二阶段。
            } else throw new Error('未知预设执行动作：' + request.action);
            return { text, messages, ...(blocks ? { blocks } : {}), variables: state.variables, diagnostics: state.diagnostics, steps: state.steps };
        } catch (error) {
            // EJS 自带模板行号及上下文；解析具体行数供编辑器定位。
            const message = String(error.message || error);
            const line = /preset\.ejs:(\d+)/.exec(message) || /:(\d+)\n/.exec(message);
            const diagnostic = { code: 'preset_script_error', message, ...(line ? { line: Number(line[1]) } : {}) };
            const fact = /未声明事实 ([a-z][a-z0-9_]*\.[a-z][a-z0-9_]*)\s*$/.exec(message);
            if (fact) diagnostic.fact = fact[1];
            return { text, messages, variables: state.variables, diagnostics: [...state.diagnostics, diagnostic], steps: state.steps, error: diagnostic };
        }
    }

    globalThis.AIGirlPreset = { evaluate };
})();
