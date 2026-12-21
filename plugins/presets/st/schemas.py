"""共享预设文档、模式编排及可空生成参数的公开契约。"""

from __future__ import annotations

from math import isfinite
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from harness_host.sdk import FactDependency


class STChatCompletionSettings(BaseModel):
    """ST 1.19.0 聊天补全的八项正文编排设置；仅情境编译读取此运行块。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    wi_format: str = Field(default="{0}", description="世界书前后块的包装模板，{0}表示完整块。")
    scenario_format: str = Field(default="{{scenario}}", description="非空角色场景的ST宏包装模板。")
    personality_format: str = Field(default="{{personality}}", description="非空角色性格的ST宏包装模板。")
    new_chat_prompt: str = Field(default="[Start a new Chat]", description="历史块开头的system边界，空字符串不输出。")
    new_example_chat_prompt: str = Field(default="[Example Chat]", description="每个示例对话块前的system边界。")
    names_behavior: int = Field(default=0, strict=True, ge=-1, le=2, description="-1不添加、0普通单聊、1API名称或2正文名称前缀；布尔值不属于枚举。")
    squash_system_messages: bool = Field(default=False, description="最终合并相邻无名称system，保留历史和示例边界。")
    send_if_empty: str = Field(default="", description="历史末项为assistant时追加的合成user正文，不创建空白发送操作。")


class PresetEntry(BaseModel):
    """公共模板定义；只保存作者内容，不混入模式的排列与启停。"""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, description="预设内稳定且唯一的模板标识。")
    name: str = Field(min_length=1, description="编辑器显示与搜索使用的名称。")
    language: Literal["st", "ejs"] = Field(default="st", description="原生ST宏文本或EJS高级模板。")
    output: Literal["text", "messages"] = Field(default="text", description="正文输出或emit收集的结构化消息。")
    content: str = Field(default="", description="作者可编辑的完整模板；不设置字符上限。")
    facts: list[FactDependency] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict, description="表单编辑信息、导入marker及原始属性。")


class EntryPlacement(BaseModel):
    """一个模式对公共条目的引用与注入位置。"""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, description="引用的公共模板标识。")
    enabled: bool = Field(default=True, description="当前模式是否运行此条目。")
    role: Literal["system", "user", "assistant"] = Field(default="system", description="文本模板输出的消息角色。")
    position: Literal["relative", "in_chat"] = Field(default="relative", description="列表顺序或相对主历史消息深度注入。")
    depth: int = Field(default=0, ge=0, description="0在当前输入后；不设置人为深度上限。")
    order: int = Field(default=100, description="同深度条目的注入次序，保留ST原值。")
    triggers: list[str] = Field(default_factory=list, description="允许的生成触发类型；空数组适用所有触发。")


class PresetProfile(BaseModel):
    """微信或情境的排列、模型参数和可选上下文预算。"""

    model_config = ConfigDict(extra="forbid")
    entries: list[EntryPlacement] = Field(default_factory=list, description="按显示和原生宏求值顺序排列的引用。")
    generation: dict[str, Any] = Field(default_factory=dict, description="可空采样参数；max_output_tokens为内部输出上限键。")
    max_input_tokens: int | None = Field(default=None, gt=0, description="显式本地输入软预算；超额提示并继续，空时不设置提醒阈值。")
    max_context_tokens: int | None = Field(default=None, gt=0, description="ST导入的总上下文；与独立输入预算分别保存。")
    depth_reference_id: str | None = Field(default=None, description="为深度注入提供锚点的结构化历史模板。")
    model_route: dict[Literal["connection_id", "model_id"], str] | None = Field(default=None, description="预设模式显式连接与模型；空值继承全局chat路由。")

    @model_validator(mode="after")
    def check_generation(self) -> PresetProfile:
        """检查当前参数的结构与有限数值，返回实例；不引入模型无依据的上限。"""
        # JSON数值必须有限，输出预算只要求正整数；其他约束留给实际服务商。
        for key, value in self.generation.items():
            if isinstance(value, float) and not isfinite(value):
                raise ValueError(f"生成参数{key}必须为有限数值。")
            if key in {"max_output_tokens", "max_tokens", "max_completion_tokens"} and value is not None:
                if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                    raise ValueError(f"{key}须为空或正整数。")
        if self.model_route is not None and (set(self.model_route) != {"connection_id", "model_id"} or not all(self.model_route.values())):
            raise ValueError("模型选择须同时包含非空connection_id与model_id。")
        return self


class PresetInput(BaseModel):
    """可独立导入导出的完整共享预设；旧应用格式不做兼容转换。"""

    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[2] = Field(default=2, description="本应用共享预设文档版本。")
    name: str = Field(min_length=1, description="共享预设名称，不限制字符数量。")
    entries: list[PresetEntry] = Field(default_factory=list, description="公共模板定义，可保留未引用条目。")
    profiles: dict[Literal["wechat", "scene"], PresetProfile] = Field(description="两模式各自的引用和参数。")
    regex_scripts: list[dict[str, Any]] = Field(default_factory=list, description="按ST结构保存的JavaScript正则规则。")
    variables: dict[str, dict[str, Any]] = Field(default_factory=lambda: {"local": {}, "global": {}}, description="预设作者的缺省变量；不覆盖已有持久值。")
    extensions: dict[str, Any] = Field(default_factory=dict, description="原始导入文件、未知扩展与来源诊断信息。")
    revision: int | None = Field(default=None, ge=1, description="完整保存时用于检测并发修改的修订号。")

    @model_validator(mode="after")
    def check_document(self) -> PresetInput:
        """校验当前文档引用闭合，返回实例；重复身份或缺失模式抛ValueError。"""
        # 应用运行设置只在入口校验并补固定原生默认，未知扩展仍原样保留。
        if "st_chat_completion" in self.extensions:
            self.extensions["st_chat_completion"] = STChatCompletionSettings.model_validate(self.extensions["st_chat_completion"]).model_dump()
        # 引用必须明确存在；未使用的定义合法，不限制数量和正文长度。
        identifiers = [entry.id for entry in self.entries]
        for entry in self.entries:
            # 编译器只解释已知原生提示属性，原件的其它附加内容不需要新增结构。
            if "st_prompt" in entry.metadata and not isinstance(entry.metadata["st_prompt"], dict):
                raise ValueError("st_prompt须为原生提示属性对象。")
            # 来源身份仅控制确定随机流和卡槽，不能与现有固定槽产生矛盾。
            origin, slot = entry.metadata.get("aigirl_origin_id"), entry.metadata.get("aigirl_slot")
            if "aigirl_origin_id" in entry.metadata and (not isinstance(origin, str) or not origin):
                raise ValueError("aigirl_origin_id须为非空字符串。")
            if "aigirl_slot" in entry.metadata and (not isinstance(slot, str) or slot not in {"main", "responsibility", "jailbreak"}):
                raise ValueError("aigirl_slot不是受支持的卡槽。")
            identity = origin or entry.id
            if slot is not None and identity in {"main", "responsibility", "jailbreak"} and slot != identity:
                raise ValueError("卡槽与原求值身份冲突。")
            if slot is not None and entry.id in {"main", "responsibility", "jailbreak"} and slot != entry.id:
                raise ValueError("卡槽与条目标识冲突。")
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("公共条目标识不能重复。")
        if set(self.profiles) != {"wechat", "scene"}:
            raise ValueError("预设须同时包含微信与情境编排。")
        for mode, profile in self.profiles.items():
            references = [entry.id for entry in profile.entries]
            if len(references) != len(set(references)):
                raise ValueError(f"{mode}编排不能重复引用同一标识；需要重复时复制独立条目。")
            if set(references) - set(identifiers):
                raise ValueError(f"{mode}编排引用了不存在的公共条目。")
            if profile.depth_reference_id is not None and profile.depth_reference_id not in references:
                raise ValueError(f"{mode}深度参照必须属于当前编排。")
        if set(self.variables) - {"local", "global"}:
            raise ValueError("变量只分local与global作用域。")
        return self
