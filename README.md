# 大模型生成文档评估系统

> 软件开发课程设计 · 题目6 · 指导老师：李超

基于 **PySide6** 的 Windows 桌面软件：支持直接输入文本或上传 TXT / DOCX / PDF 文档，从内置主流模型预设中选择模型并填写对应 API Key，从 6 个维度自动评分（0~10），加权汇总为 0~100 总分，并在软件内展示评分环、维度卡片、评分依据与改进建议。

> 原 Flask 网页版（`app.py`、`templates/`、`static/`）已移除，软件不再启动本地 `127.0.0.1` 网页。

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
| 轻量启动器 | `文档评估系统.exe` 约 20KB，调用同目录 `launcher.py` 直接启动桌面软件；**自动识别运行电脑的本机 Python 环境**（自动修复跨电脑复制后 `.venv` 失效的路径，必要时自动准备依赖环境） |

---

## 二、快速开始

### 桌面版（推荐）

1. **直接给其他电脑/用户使用**：把整个 `llm_doc_evaluator` 文件夹拷给对方后双击 `文档评估系统.exe` 即可，无需手动改路径。启动器会自动识别对方电脑的 Python 环境：
   - 若对方装有 **64 位 Python 3.13**：自动重写 `.venv\pyvenv.cfg` 指向本机 Python，直接复用随软件附带的内置依赖包，无需联网；
   - 若只有其他 Python 3.9+（64 位）：自动用本机 Python 创建 `.venv_auto` 并按 `requirements*.txt` 安装依赖（首次需联网，可能等待几分钟）；
   - 若电脑完全没有 Python：会弹窗提示安装 64 位 Python（推荐 3.13）后重试。
2. 也可手动安装依赖（开发者 / 已装 Python 环境）：

```bash
cd llm_doc_evaluator
pip install -r requirements.txt -r requirements-ui.txt
```

> 当前 `.venv` 约 116MB：卸载了已不用的 Flask 系依赖，移除了 QML / Quick / Designer / SQL / 打印 / OpenGL / 翻译 / 元数据等未使用的 Qt 组件，仅保留 QtCore / QtGui / QtWidgets 与必要插件；新增 `fonttools`（约 21MB）以解析 PDF 内嵌 CFF/Type1 字体、消除 pypdf 告警。`.venv\pyvenv.cfg` 记录了创建时作者的 Python 路径，换电脑后由 `launcher.py` 自动改写为本机路径（原路径失效时不会强行使用 `.venv`，而是回退本机 Python 并自动修复/准备环境）。

3. 双击 `文档评估系统.exe`（与 `launcher.py`、`ui/`、`core/` 等保持在同一目录）。
3. 首次使用：点击左下角齿轮 → 在「接入模型 API」中下拉选择模型（接口地址自动匹配）→ 只填写该服务商的 **API Key**（唯一带 `YOUR_API_KEY` 提示的输入框）→ 点击「接入 API」→「返回评估」。
4. 输入文本或上传文件，点击「开始评估」，等待结果页展示。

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

启动器为 GUI 子系统（无黑框控制台），优先以 `pythonw.exe` 与 `CREATE_NO_WINDOW` 启动界面；启动失败才弹窗提示。查找 Python 的顺序：

1. 环境变量 `DOC_EVAL_PYTHON` 指定的有效解释器；
2. 项目内 `.venv` / `.venv_auto`：先校验 `pyvenv.cfg` 的 `home` 在本机确实存在才使用（跨电脑复制后旧路径失效会自动跳过）；
3. 同目录 `python\pythonw.exe` / `python.exe`；
4. PATH 中的 `pythonw.exe` / `python.exe` / `pyw.exe` / `py.exe`（跳过应用商店占位程序）；
5. 本机常见安装目录（`%LOCALAPPDATA%\Programs\Python\Python3*`、`Program Files\Python3*` 等）。

`launcher.py` 负责进一步自适配：自动发现当前、PATH、py 启动器、注册表和常见目录中的本机 Python，按 `.venv` 所需版本匹配后重写 `pyvenv.cfg` 复用内置 `site-packages`；若版本不匹配则用本机 Python 新建 `.venv_auto` 并安装依赖；均不可用时明确提示安装 64 位 Python。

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

> 权重调整说明：依据 2026-12-21「文本测试」6 篇 PDF 实测结果，提高了内容完整性、事实准确性与原创性深度的权重，降低了逻辑/语言/格式权重（也减少 PDF 提取痕迹对总分的影响）。由于大模型维度分集中在 7.7~9.2，单靠权重无法达到 90+，另在 `core/config.py` 增加可配置的线性总分标定：
> `对外总分 = clamp(原始加权总分 × SCORE_SCALE + SCORE_OFFSET, 0, 100)`，当前 `SCORE_SCALE = 0.9`、`SCORE_OFFSET = 18.6`（设为 1.0 / 0 即关闭）。实测结果：中文文献综述 90.0 分，5 篇英文论文 96.2~99.4 分。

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
├── launcher.py                         # 启动入口：自动识别本机 Python、修复/准备环境并启动 ui.app
├── launcher.c                          # 轻量 exe 启动器源码（自动探测本机 Python 后调用 launcher.py）
├── 文档评估系统.exe                     # 编译产物（约 20KB）
├── requirements.txt                    # 核心依赖（python-docx、pypdf、fonttools）
├── requirements-ui.txt                 # 界面依赖（PySide6-Essentials）
├── prompts/
│   └── evaluation_prompt.md            # 大模型提示词留档（课程设计提交物）
└── docs/
    └── 实验报告.docx                    # 实验报告（提交物）
```

---

## 五、测试与示例文件说明

为精简软件发布目录，`tests/`（单元测试）、`sample/`（示例文档）与 `docs/ui_preview/`（预览截图）已从软件目录移除，不影响程序正常运行。清理前最后一次全量测试为 45 项，全部通过（`test_core` 20 项、`test_ui_app` 14 项、`test_model_store` 5 项、`test_launcher` 6 项）；如需回归测试或示例文件，可从 Git 历史恢复对应文件。

---

## 六、安全提示

- 本地配置只保存于本机 `%APPDATA%\DocEvaluator\config.json`，API Key 已通过 Windows DPAPI 加密；配置文件不进入 Git 仓库。
- 请勿在截图、录屏或代码中粘贴真实 Key；如需分享配置，请删除本机配置文件。
- 上传文件不会被复制或保存到软件目录，评估时直接从你选择的原路径读取，移除选择也不会删除原文件。

---

## 七、课程设计提交物对照

| 提交物要求 | 对应文件 |
|---|---|
| 软件安装、运行等使用和功能录屏（带语音讲解） | 运行 `文档评估系统.exe` 或 `python -m ui.app` 演示 |
| 带有注解的代码（不含中间代码和二进制代码） | 全部 `.py` 与 `launcher.c` 源码，关键处含中文注释 |
| 若用大模型辅助，提交所有提示词和重要交互过程 | `prompts/evaluation_prompt.md` |
| 实验报告 | `docs/实验报告.docx` |
