# 大模型生成文档评估系统

基于 **PySide6** 的 Windows 桌面软件：支持直接输入文本或上传 TXT / DOCX / PDF 文档，从内置主流模型预设中选择模型并填写对应 API Key，从 6 个维度自动评分（0~10），加权汇总为 0~100 总分，并在软件内展示评分环、维度卡片、评分依据与改进建议。

---

## 一、功能特性

| 功能 | 说明 |
|---|---|
| 蓝白简约桌面界面 | 无边框窗口 + 自绘蓝色标题栏（最小化 / 关闭），左上角切换输入方式，左下角齿轮进入内嵌设置页 |
| 文本输入 | 直接粘贴或输入文档正文，实时字数统计 |
| 上传文件 | 拖拽或选择 TXT / DOCX / PDF（≤10MB），仅校验格式与大小并直接从原路径读取；PDF 自动整理断行/断词并清理私有区字符 |
| 长文分段评估 | 超过 24,000 字自动按段落/句子切分为多段，逐段评估后综合汇总（最多 24 段，约 57.6 万字）；仅超上限才截断，结果页明确显示完整分段或截断覆盖率提示 |
| 在线模型评估 | 下拉选择内置主流模型预设（14 项），接口地址与模型 ID 自动匹配，只需填写对应 API Key；最新接入项用于评估；静态提示词置于 system 消息前缀以提升服务商前缀缓存命中率，并在结果页展示缓存命中率 |
| 六维度评分 | 内容完整性、逻辑结构、语言表达、事实准确性、原创性与深度、格式规范 |
| 结果展示 | 总分圆环、等级与总评、六维度得分/权重/评语/证据指标、优势与待改进维度、改进建议；附长文覆盖/截断提示与提示词缓存命中统计 |
| API 隐私保护 | 配置仅保存在本机 `%APPDATA%\DocEvaluator\config.json`；API Key 经 Windows DPAPI 加密存储，界面只显示掩码、不写日志 |
| 轻量启动器 | `文档评估系统.exe` 约 22KB，调用同目录 `launcher.py` 直接启动桌面软件；发布包**不包含任何 `.venv`**（避免绑定制作者电脑路径）；自动识别本机 Python 3.10+，按固定版本在单一 `.venv_auto` 目录安装并校验（不生成备份副本），按副本独立记录锁与日志，启动失败弹窗显示原因 |

---

## 二、快速开始

### 桌面版（推荐）

1. **直接给其他电脑/用户使用**：把整个 `llm_doc_evaluator` 文件夹拷给对方后双击 `文档评估系统.exe` 即可。发布目录**不携带 `.venv`**（不会再有指向制作者电脑的 Python 路径），需要本机装有 **64 位 Python 3.10+**，首次启动会自动在本机创建固定环境：
   - 检测到本机 Python 3.10+（推荐 64 位 3.13）：在软件目录固定的 `.venv_auto` 创建环境并安装 `requirements*.txt` 中的**固定版本**依赖（首次需联网，可能等待几分钟）；校验全部固定版本与 `ui.app` 可导入后直接使用，只保留 `.venv_auto` 一个环境目录，不生成备份或其他额外环境副本；
   - 若电脑没有可用的 Python 3.10+：会弹窗提示安装 64 位 Python 后重试；
   - 若仍启动失败：会弹窗显示具体错误（不再静默无反应），诊断日志位于 `%LOCALAPPDATA%\DocEvaluator\launcher-<副本id>.log`。
   - 依赖安装时若遇到文件被占用（杀毒扫描、残留进程等）或网络短暂波动，会自动等待后重试 4 次；同一副本安装期间重复双击会提示「已在运行或正在准备运行环境，请勿重复打开」并退出。
2. 也可手动安装依赖（仅用于开发者本机源码调试，exe 启动时不读取任何 `.venv`）：

```bash
cd llm_doc_evaluator
pip install -r requirements.txt -r requirements-ui.txt
```

> 依赖版本全部固定（`==`）：`fonttools==4.69.1`、`lxml==6.2.1`、`pypdf==7.4.2`、`python-docx==1.2.0`、`typing_extensions==4.16.0`、`PySide6-Essentials==6.12.1`、`shiboken6==6.12.1`。`launcher.py` 使用环境前会核对已安装版本，必须全部一致且可导入 `ui.app`，否则在固定目录 `.venv_auto` 重建。

3. 双击 `文档评估系统.exe`（与 `launcher.py`、`ui/`、`core/` 等保持在同一目录）。
4. 首次使用：点击左下角齿轮 → 在「接入模型 API」中下拉选择模型（接口地址自动匹配）→ 只填写该服务商的 **API Key**（唯一带 `YOUR_API_KEY` 提示的输入框）→ 点击「接入 API」→「返回评估」。
5. 输入文本或上传文件，点击「开始评估」，等待结果页展示。

也可直接运行：

```bash
python -m ui.app                      # 启动桌面界面（等价于 python launcher.py）
python launcher.py
python -m ui.app --preview            # 导出预览图到 docs/ui_preview/
```

如需重新编译启动器（MinGW-w64）：

```bash
gcc -Os -s -municode -mwindows -o 文档评估系统.exe launcher.c -luser32
```

启动器为 GUI 子系统（无黑框控制台），子进程统一用 `CREATE_NO_WINDOW` 隐藏控制台。**发布目录不含 `.venv`，启动器也不读取或复用 `.venv`**；只使用固定目录 `.venv_auto`。**不再调用 `.venv_auto` 的 `Scripts\python.exe`（或 `pythonw.exe`）转发器**：改为直接启动 `pyvenv.cfg` 指向的本机基准 `python.exe`，并通过环境变量 `__PYVENV_LAUNCHER__` 指向虚拟环境入口来激活虚拟环境。这样即使部分电脑（如 Python 3.12）的 venv 转发器静默失败，界面仍能正常启动。查找 Python 的顺序：

1. 环境变量 `DOC_EVAL_PYTHON` 指定的有效解释器；
2. 项目内 `.venv_auto`：读取 `pyvenv.cfg` 的 `home`，确认基准 Python 在本机存在后才使用；
3. 同目录 `python\python.exe` / `pythonw.exe`；
4. PATH 中的 `python.exe` / `pythonw.exe` / `py.exe` / `pyw.exe`（跳过应用商店占位程序）；
5. 本机常见安装目录与用户级工具 Python：`%LOCALAPPDATA%\Programs\Python\Python3*`、`Program Files\Python3*`、`C:\Python3*`、`%USERPROFILE%\Python3*`、`%USERPROFILE%\.workbuddy\binaries\python\versions\*`、uv（`%LOCALAPPDATA%\uv\python\*` / `%APPDATA%\uv\python\*` / `%USERPROFILE%\.local\share\uv\python\*`）、conda（miniconda3 / anaconda3），以及 `CODEBUDDY_SHELL_PREPEND_PATH` / `WORKBUDDY_EXTRA_PATHS` 环境变量列出的路径。

`launcher.py` 负责进一步自适配：自动发现当前、PATH、py 启动器、注册表和常见目录中的本机 Python（要求 64 位 Python 3.10+）；复用 `.venv_auto` 前校验 `requirements*.txt` 固定版本与 `ui.app` 导入，缺失/不一致时执行 `python -m venv --clear .venv_auto` 清空重建并安装固定版本依赖（`pip --no-input --retries 5 --timeout 60`，文件占用/网络错误最多重试 4 次），校验通过后直接使用；只保留 `.venv_auto` 一个本地环境目录，不生成备份、临时副本或其他额外版本。启动失败（依赖缺失、环境准备失败、界面导入异常）会弹窗显示原因并记录到 `%LOCALAPPDATA%\DocEvaluator\launcher-<副本id>.log`，不会静默失败。锁、日志与错误文件按软件副本（项目路径 FNV 哈希）分别命名为 `launcher-<id>.lock`、`launcher-<id>.log`、`launcher_error-<id>.txt`，同一副本重复启动会弹窗提示等待，不同副本互不影响。

### 模型与 API 配置（主流模型预设，自动匹配地址）

- 设置页不再手填模型名称与 API 地址，改为下拉选择内置主流模型预设；接口地址与请求体 `model` ID 由 `core/config.py` 的 `MODEL_PRESETS` 自动匹配并只读展示，用户只需填写该服务商的 **API Key**：

| 服务商 | 可选模型（下拉展示名） | 请求模型 ID | 自动匹配 API 地址 |
|---|---|---|---|
| DeepSeek | DeepSeek 4.1 Flash / DeepSeek V4 Pro | `deepseek-flash` / `deepseek-v4-pro` | `https://api.deepseek.com` |
| 通义千问 | 通义千问 Plus / Max / Flash | `qwen-plus` / `qwen-max` / `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Kimi | Kimi K3.1 Pro / K3.1 Pro 高速版 | `kimi-k3.1-pro` / `kimi-k3.1-pro-highspeed` | `https://api.moonshot.cn/v1` |
| 智谱 GLM | GLM-5.3 / GLM-4.7 | `glm-5.3` / `glm-4.7` | `https://open.bigmodel.cn/api/paas/v4` |
| 豆包（火山方舟） | 豆包 Seed 2.2 Turbo / Seed 2.1 Pro | `doubao-seed-2-2-turbo-261215` / `doubao-seed-2-1-pro-260915` | `https://ark.cn-beijing.volces.com/api/v3` |
| OpenAI | GPT-6.2 Sol / GPT-6.3 Astra / GPT-5.6 Luna | `gpt-6.2-sol` / `gpt-6.3-astra` / `gpt-5.6-luna` | `https://api.openai.com/v1` |

- 请求地址为自动地址 + `/chat/completions`；预设核对日期 2026-12-21，服务商调整接口或模型后只需更新 `MODEL_PRESETS`。
- 添加后显示在「已接入模型 API」列表；设置页不设「默认评估模型」选择栏，最新接入的模型标记「使用中」并直接用于评估，删除后回退前一个模型。
- 旧配置迁移：若旧本地配置里的模型展示名能匹配预设（如 `DeepSeek 4.1Flash`），启动时自动改为 `deepseek-flash` + `https://api.deepseek.com` 并保留原加密 Key；不匹配任何预设的旧条目会被跳过，需重新下拉选择并填写 Key。
- 尚未评估时，工作区右侧不显示「评估维度」卡；首次评估成功后显示。
- **长文分段评估**：单次请求最多送入 24,000 字符；超出时按段落/句子边界切分，逐段评估后再做一次全文综合汇总，保证全文覆盖。最多评估 24 段（约 57.6 万字）；只有超过该上限才会截断，并在结果中保留 `truncated=True` 与覆盖比例，界面以警示色显示「仅评估前 X 字（约 Y%）」。完整分段时显示「长文已分段完整评估……无截断」。
- **提示词缓存**：角色、维度标准、评分原则、PDF 提取痕迹说明与输出格式全部固定在 system 提示词中，动态文档内容只放在 user 消息末尾，多次调用（包括同一长文的各分段）共享稳定前缀；解析 DeepSeek 的 `prompt_cache_hit_tokens` / OpenAI 的 `prompt_tokens_details.cached_tokens` 并在结果页展示缓存命中率。
- **PDF 提取处理**：合并被版面拆开的英文断词与句子、清理私有区字符；大体积正常 PDF 若触发 pypdf 单流 token 安全预算会放宽限额重试一次；系统提示词要求区分原文缺陷与 PDF 提取痕迹，避免仅因提取断行扣减语言表达/格式规范分。
- 未接入模型时点击「开始评估」会提示先选择模型并填写 API Key；网络、鉴权或返回格式异常时抛出错误并在界面显示「评估失败」，**不会回退本地评分**（软件只通过大模型评估，已删除本地启发式引擎）。
- 评估时文档正文会发送至所选预设对应的服务商 API 地址。

### 本地存储与隐私保护

- 配置文件默认路径：`%APPDATA%\DocEvaluator\config.json`（可用环境变量 `DOC_EVAL_CONFIG_DIR` 覆盖，便于测试或便携使用）。
- API Key 经 Windows DPAPI（`CryptProtectData`，绑定当前 Windows 用户）加密为 `api_key_enc` 后写入，配置文件中**不含明文 Key**；界面仅显示 `••••••••••••`，不写入日志或报告。
- 模型名称与 API 地址以明文保存在该本地配置文件中；配置不联网上传。
- 写入采用临时文件 + 原子替换；文件损坏时按空配置处理，无法解密（如换了 Windows 用户/电脑）的条目读取时跳过。

---

## 三、评估体系

| 维度 | 权重 | 核心考察点 |
|---|---|---|
| 内容完整性 | 24% | 篇幅、段落数、数据/案例支撑 |
| 逻辑结构 | 10% | 标题层级、引言/总结、过渡衔接 |
| 语言表达 | 10% | 句长变化、用词多样性、标点规范、重复度 |
| 事实准确性 | 20% | 数据、引用标注、表述严谨性 |
| 原创性与深度 | 26% | 词汇丰富度、分析词命中、结论升华 |
| 格式规范 | 10% | 标题/列表、异常字符、空行控制 |

---

## 四、目录结构

```
llm_doc_evaluator/
├── ui/                                 # 【界面层】全部 UI 代码
│   ├── __init__.py
│   └── app.py                          # PySide6 主窗口、页面、控件、样式、预览导出
├── core/                               # 【功能层】大模型调用与其他功能
│   ├── __init__.py
│   ├── evaluator.py                    # 大模型调用与评分：静态提示词/前缀缓存、长文分段与汇总、缓存用量统计
│   ├── document_parser.py              # TXT/DOCX/PDF 解析、PDF 断行整理与大文件重试
│   ├── uploads.py                      # 上传文件校验（格式与大小，不复制落盘）
│   ├── model_store.py                  # 本地模型配置存储（DPAPI 加密 API Key、原子写入）
│   ├── config.py                       # 评估维度、权重、上传限制、长文分段预算、14 项主流模型预设 MODEL_PRESETS
│   ├── models.py                       # 数据结构（dataclass）
│   └── report.py                       # 独立 HTML 报告与雷达图渲染（保留能力）
├── launcher.py                         # 启动入口：自动识别本机 Python、修复/准备环境、用基准 Python 激活 venv 并启动 ui.app
├── launcher.c                          # 轻量 exe 启动器源码（自动探测本机 Python 后调用 launcher.py，失败弹窗）
├── 文档评估系统.exe                     # 编译产物（约 22KB）
├── requirements.txt                    # 核心依赖（全部 == 固定版本：fonttools/lxml/pypdf/python-docx/typing_extensions）
├── requirements-ui.txt                 # 界面依赖（固定版本：PySide6-Essentials / shiboken6）
├── prompts/
│   └── evaluation_prompt.md            # 大模型提示词留档
└── docs/
    └── 实验报告.docx                    # 实验报告
```

---

## 五、安全提示

- 本地配置只保存于本机 `%APPDATA%\DocEvaluator\config.json`，API Key 已通过 Windows DPAPI 加密；配置文件不进入 Git 仓库。
- 请勿在截图、录屏或代码中粘贴真实 Key；如需分享配置，请删除本机配置文件。
- 上传文件不会被复制或保存到软件目录，评估时直接从你选择的原路径读取，移除选择也不会删除原文件。
