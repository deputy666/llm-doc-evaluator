# -*- coding: utf-8 -*-
"""
core/config.py
系统全局配置：评估维度、权重、评分等级、上传限制、大模型接口默认参数。

说明：
    - DIMENSIONS 定义了 6 个评估维度，每个维度 0~10 分，权重之和为 1.0。
    - 原始加权总分 = Σ(维度分 × 权重) × 10；对外总分再经 SCORE_SCALE / SCORE_OFFSET 标定，落 0~100。
    - 如需调整评价标准，只需修改本文件，评估引擎会自动读取。
"""

import os
import re

# ---------------------------------------------------------------------------
# 评估维度定义
# ---------------------------------------------------------------------------
DIMENSIONS = [
    {
        "key": "content_completeness",
        "name": "内容完整性",
        "weight": 0.24,
        "desc": "主题覆盖是否全面、论述是否充分、是否有足够的细节与例证支撑。",
        "criteria": [
            "是否围绕主题展开，没有明显偏题或缺失核心内容",
            "段落数量与篇幅是否充足，论述是否具体",
            "是否包含数据、案例、举例等支撑性细节",
        ],
    },
    {
        "key": "logical_structure",
        "name": "逻辑结构",
        "weight": 0.10,
        "desc": "文章层次是否清晰、段落组织是否合理、是否有引言与总结。",
        "criteria": [
            "是否有清晰的标题或小节划分",
            "是否有开头引入与结尾总结，前后呼应",
            "段落之间是否有过渡与衔接",
        ],
    },
    {
        "key": "language_expression",
        "name": "语言表达",
        "weight": 0.10,
        "desc": "语句是否通顺、用词是否准确、表达是否自然流畅、可读性如何。",
        "criteria": [
            "句子长度是否适中且富有变化",
            "标点使用是否规范，用词是否丰富多样",
            "是否存在重复啰嗦或表达生硬的问题",
        ],
    },
    {
        "key": "factual_accuracy",
        "name": "事实准确性",
        "weight": 0.20,
        "desc": "是否有数据支撑、引用是否规范、论述是否自洽一致。",
        "criteria": [
            "是否包含具体数据、年份、数字等可核查信息",
            "是否有引用标注或参考文献线索",
            "表述是否严谨，避免过度绝对化",
        ],
    },
    {
        "key": "originality_depth",
        "name": "原创性与深度",
        "weight": 0.26,
        "desc": "词汇是否丰富、观点是否有深度、是否体现独立思考与洞察。",
        "criteria": [
            "用词是否丰富，是否避免高频词堆砌",
            "是否体现分析、对比、因果等深层思考",
            "是否有独到观点或结论升华",
        ],
    },
    {
        "key": "format_compliance",
        "name": "格式规范",
        "weight": 0.10,
        "desc": "标题层级、列表格式、排版是否整洁规范。",
        "criteria": [
            "是否有清晰的标题与层级标识",
            "列表、编号是否规范统一",
            "排版是否整洁，无杂乱字符或异常空白",
        ],
    },
]

# 权重校验：所有维度权重之和必须为 1.0
WEIGHT_SUM = round(sum(d["weight"] for d in DIMENSIONS), 6)
if WEIGHT_SUM != 1.0:
    raise ValueError(f"评估维度权重之和必须为 1.0，当前为 {WEIGHT_SUM}")

# ---------------------------------------------------------------------------
# 总分标定（0~100）
# 原始加权总分 = Σ(维度分 × 权重) × 10；
# 对外总分 = clamp(原始加权总分 × SCORE_SCALE + SCORE_OFFSET, 0, 100)。
# 说明：实测大模型维度分集中在 7.7~9.1，仅靠权重无法达到优秀区间，因此增加
# 可配置的线性标定；设为 SCORE_SCALE=1.0、SCORE_OFFSET=0 即关闭标定。
# 当前参数依据 2026-12-21「文本测试」6 篇 PDF 基准结果标定：
# 中文文献综述 90 分，5 篇英文 Nature 论文 96~100 分（要求 95~100）。
# ---------------------------------------------------------------------------
SCORE_SCALE = 0.9
SCORE_OFFSET = 18.6

# ---------------------------------------------------------------------------
# 评分等级（用于生成总体评语）
# ---------------------------------------------------------------------------
GRADE_BANDS = [
    (90, 100, "优秀", "文档质量很高，各维度表现均衡且突出，可直接投入使用。"),
    (80, 90, "良好", "文档整体质量较好，仅个别维度有提升空间，稍作润色即可。"),
    (70, 80, "中等", "文档基本达到要求，但在结构、深度或表达方面仍有明显改进空间。"),
    (60, 70, "及格", "文档勉强达标，存在较多需要修改的问题，建议系统性重写部分内容。"),
    (0, 60, "待改进", "文档质量较低，主题、结构或表达存在明显缺陷，需要大幅修改。"),
]

# ---------------------------------------------------------------------------
# 文件上传配置
# ---------------------------------------------------------------------------
ALLOWED_EXTENSIONS = {"txt", "docx", "pdf"}
MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 单次上传最大 10MB
MAX_TEXT_LENGTH = 200000  # 直接输入文本最大字符数

# ---------------------------------------------------------------------------
# 大模型接口配置
# 不内置任何模型或服务商默认值：模型名称、API 地址与 API Key 全部由用户在
# 桌面软件设置页自行添加，并保存在本机（见 core/model_store.py）。
# LLM_CONFIG 仅保留请求参数默认值，供 evaluator 在配置缺失时兜底。
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# 主流模型预设（设置页下拉选择，自动匹配接口地址与 API 模型 ID）
# 用户只需选择模型并填写对应服务商的 API Key，避免手填名称/地址出错。
# 核对日期：2026-12-21（以各服务商当前官方文档为准）
# ---------------------------------------------------------------------------
MODEL_PRESETS = [
    {
        "key": "deepseek-flash",
        "provider": "DeepSeek",
        "label": "DeepSeek 4.1 Flash",
        "model": "deepseek-flash",
        "api_base": "https://api.deepseek.com",
        "aliases": ["DeepSeek 4.1Flash", "DeepSeekV4.1Flash", "DeepSeek V4.1 Flash"],
    },
    {
        "key": "deepseek-v4-pro",
        "provider": "DeepSeek",
        "label": "DeepSeek V4 Pro",
        "model": "deepseek-v4-pro",
        "api_base": "https://api.deepseek.com",
        "aliases": ["DeepSeek 4.1 Pro", "deepseek-v4-pro"],
    },
    {
        "key": "qwen-plus",
        "provider": "通义千问",
        "label": "通义千问 Plus",
        "model": "qwen-plus",
        "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "aliases": ["Qwen Plus", "千问 Plus"],
    },
    {
        "key": "qwen-max",
        "provider": "通义千问",
        "label": "通义千问 Max",
        "model": "qwen-max",
        "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "aliases": ["Qwen Max", "千问 Max"],
    },
    {
        "key": "qwen-flash",
        "provider": "通义千问",
        "label": "通义千问 Flash",
        "model": "qwen-flash",
        "api_base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "aliases": ["Qwen Flash", "千问 Flash"],
    },
    {
        "key": "kimi-k3.1-pro",
        "provider": "Kimi",
        "label": "Kimi K3.1 Pro",
        "model": "kimi-k3.1-pro",
        "api_base": "https://api.moonshot.cn/v1",
        "aliases": ["kimi-k3.1-pro"],
    },
    {
        "key": "kimi-k3.1-pro-highspeed",
        "provider": "Kimi",
        "label": "Kimi K3.1 Pro 高速版",
        "model": "kimi-k3.1-pro-highspeed",
        "api_base": "https://api.moonshot.cn/v1",
        "aliases": [],
    },
    {
        "key": "glm-5.3",
        "provider": "智谱 GLM",
        "label": "GLM-5.3",
        "model": "glm-5.3",
        "api_base": "https://open.bigmodel.cn/api/paas/v4",
        "aliases": ["智谱 GLM-5.3"],
    },
    {
        "key": "glm-4.7",
        "provider": "智谱 GLM",
        "label": "GLM-4.7",
        "model": "glm-4.7",
        "api_base": "https://open.bigmodel.cn/api/paas/v4",
        "aliases": ["智谱 GLM-4.7"],
    },
    {
        "key": "doubao-seed-2-2-turbo",
        "provider": "豆包（火山方舟）",
        "label": "豆包 Seed 2.2 Turbo",
        "model": "doubao-seed-2-2-turbo-261215",
        "api_base": "https://ark.cn-beijing.volces.com/api/v3",
        "aliases": ["Doubao Seed 2.2 Turbo"],
    },
    {
        "key": "doubao-seed-2-1-pro",
        "provider": "豆包（火山方舟）",
        "label": "豆包 Seed 2.1 Pro",
        "model": "doubao-seed-2-1-pro-260915",
        "api_base": "https://ark.cn-beijing.volces.com/api/v3",
        "aliases": ["Doubao Seed 2.1 Pro"],
    },
    {
        "key": "gpt-6.2-sol",
        "provider": "OpenAI",
        "label": "GPT-6.2 Sol",
        "model": "gpt-6.2-sol",
        "api_base": "https://api.openai.com/v1",
        "aliases": ["OpenAI GPT-6.2 Sol"],
    },
    {
        "key": "gpt-6.3-astra",
        "provider": "OpenAI",
        "label": "GPT-6.3 Astra",
        "model": "gpt-6.3-astra",
        "api_base": "https://api.openai.com/v1",
        "aliases": ["OpenAI GPT-6.3 Astra"],
    },
    {
        "key": "gpt-5.6-luna",
        "provider": "OpenAI",
        "label": "GPT-5.6 Luna",
        "model": "gpt-5.6-luna",
        "api_base": "https://api.openai.com/v1",
        "aliases": ["OpenAI GPT-5.6 Luna"],
    },
]


def _normalize_model_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def find_model_preset(name_or_id: str) -> dict | None:
    """按模型 ID / 展示名 / 别名匹配主流模型预设（用于旧配置迁移）。"""
    target = _normalize_model_name(name_or_id)
    if not target:
        return None
    for preset in MODEL_PRESETS:
        candidates = [preset["key"], preset["model"], preset["label"], *preset.get("aliases", [])]
        if any(_normalize_model_name(item) == target for item in candidates):
            return preset
    return None


LLM_CONFIG = {
    "enabled": False,
    "api_base": os.environ.get("LLM_API_BASE", ""),
    "api_key": os.environ.get("LLM_API_KEY", ""),
    "model": os.environ.get("LLM_MODEL", ""),
    "timeout": 60,
    "temperature": 0.2,
}

# ---------------------------------------------------------------------------
# 长文评估预算
# - 单次请求最多送入 PROMPT_CHUNK_CHARS 个字符；超出时自动分段评估并综合汇总，
#   避免只送文档开头而影响评分公正性。
# - 最多评估 MAX_PROMPT_CHUNKS 段（约 57.6 万字）；只有超过该上限才会截断，
#   且界面必须在结果中明确提示截断范围与覆盖比例。
# ---------------------------------------------------------------------------
PROMPT_CHUNK_CHARS = 24000
MAX_PROMPT_CHUNKS = 24
