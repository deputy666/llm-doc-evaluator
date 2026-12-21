# 大模型生成文档评估系统

> 软件开发课程设计 · 题目6 · 指导老师：李超

一个可对大模型生成的文档进行**多维度自动评分**的 Web 应用。支持 TXT / DOCX / PDF 上传或直接输入文本，从 6 个维度打分（0~10），加权汇总为 0~100 总分，并生成带雷达图的可视化评估报告。

---

## 一、功能特性

| 功能 | 说明 |
|---|---|
| 多格式文档导入 | 支持 `.txt` / `.docx` / `.pdf`，以及直接粘贴文本 |
| 六维度自动评分 | 内容完整性、逻辑结构、语言表达、事实准确性、原创性与深度、格式规范 |
| 加权总分 | `总分 = Σ(维度分 × 权重) × 10`，落在 0~100 |
| 分级评语 | 优秀 / 良好 / 中等 / 及格 / 待改进，自动生成总体评语与改进建议 |
| 可视化报告 | 雷达图 + 评分明细表 + 评分依据"证据芯片" |
| 一键导出 | 导出独立 HTML 报告（无外部依赖，浏览器打开后可直接"打印为 PDF"） |
| 双评估引擎 | 默认内置启发式引擎（离线可用）；可切换 OpenAI 兼容大模型 API |
| JSON API | `/api/evaluate` 便于集成与自动化测试 |

---

## 二、快速开始

### 🖥️ 桌面版启动器（轻量 exe，需本机 Python 环境）

`文档评估系统.exe` 只有约 18KB，是原生 C 写成的启动器，**不内嵌源码和依赖**，只负责查找 Python 并调用同目录下的 `launcher.py`。使用前提：

1. 已安装 Python 3，并在 `llm_doc_evaluator` 目录执行过 `pip install -r requirements.txt`（或在目录内创建 `.venv` 虚拟环境并安装依赖）；
2. 保持 `文档评估系统.exe` 与 `launcher.py`、`app.py` 等文件在同一目录，不能只拷贝 exe。

双击 exe 会启动本地服务并自动打开浏览器；关闭弹出的黑色控制台窗口即可退出。查找 Python 的顺序：环境变量 `DOC_EVAL_PYTHON` → `.venv\Scripts\python.exe` → `python\python.exe` → PATH 中的 `python.exe` / `py.exe`。

如需重新编译启动器（MinGW-w64）：

```bash
gcc -Os -s -municode -mconsole -o 文档评估系统.exe launcher.c -luser32
```

### 🎨 PySide6 桌面 UI 样板（独立界面，未接入评估功能）

`ui_sample.py` 是按蓝白简约风制作的 PySide6 界面样板（见 AGENTS/PRD.md F-008）：无系统窗口边框，顶部自绘蓝色标题栏（仅最小化/关闭，可按住拖动）；左上角切换「文本输入 / 上传文件」，左下角齿轮在当前窗口内切换为设置页（不弹独立窗口，模型选择、API 接入/删除为内存演示，可返回评估）。**未接入 `core/` 评估逻辑**，不改动现有 Web 版与启动器。

```bash
pip install -r requirements-ui.txt
python ui_sample.py                       # 启动界面样板
python ui_sample.py --preview             # 导出预览图到 docs/ui_preview/
```

### 💻 源码版（开发者）

#### 1. 安装依赖

```bash
cd llm_doc_evaluator
pip install -r requirements.txt
```

#### 2. 启动系统

```bash
python app.py
```

浏览器打开：**http://127.0.0.1:5000**

### 3. 使用流程

1. 选择"文件上传"或"直接输入文本"；
2. （可选）勾选"启用大模型评估"并填写 API 地址、Key、模型名；
3. 点击"开始评估"，查看评估报告；
4. 点击"导出报告"保存 HTML 报告，可在浏览器中打印为 PDF。

---

## 三、评估体系

| 维度 | 权重 | 核心考察点 |
|---|---|---|
| 内容完整性 | 20% | 篇幅、段落数、数据/案例支撑 |
| 逻辑结构 | 15% | 标题层级、引言/总结、过渡衔接 |
| 语言表达 | 15% | 句长变化、用词多样性、标点规范、重复度 |
| 事实准确性 | 15% | 数据、引用标注、表述严谨性（启发式代理指标） |
| 原创性与深度 | 20% | 词汇丰富度、分析词命中、结论升华 |
| 格式规范 | 15% | 标题/列表、异常字符、空行控制 |

> **说明**：内置启发式引擎基于文本客观统计指标打分，适合演示与无网络环境；
> "事实准确性"属于代理指标，无法替代人工或大模型的真实核查。
> 若需更准确的语义评估，请启用大模型引擎。

---

## 四、目录结构

```
llm_doc_evaluator/
├── app.py                    # Flask 入口与路由
├── config.py                 # 评估维度、权重、上传限制、LLM 配置
├── launcher.py               # 桌面启动逻辑：启动服务并打开浏览器
├── launcher.c                # 轻量 exe 启动器源码（调用同目录 launcher.py）
├── requirements.txt          # Web 版依赖清单
├── requirements-ui.txt       # PySide6 UI 样板依赖（可选）
├── ui_sample.py              # PySide6 蓝白简约风 UI 样板（未接评估内核）
├── core/
│   ├── models.py             # 数据结构（dataclass）
│   ├── document_parser.py    # TXT/DOCX/PDF 解析与编码兼容
│   ├── analyzer.py           # 文本特征提取
│   ├── evaluator.py          # 启发式评分 + 大模型评分 + 结果组装
│   └── report.py             # 独立 HTML 报告与雷达图渲染
├── templates/
│   ├── index.html            # 首页
│   └── report.html           # 评估报告页
├── static/
│   ├── css/style.css         # 样式
│   └── js/app.js             # 交互脚本
├── prompts/
│   └── evaluation_prompt.md  # 大模型提示词留档（课程设计提交物）
├── tests/
│   ├── test_core.py          # 核心单元测试（12 项）
│   ├── test_launcher.py      # 启动器产物检查（3 项）
│   └── test_ui_sample.py     # UI 样板界面测试（8 项，缺 PySide6 时跳过）
├── sample/                   # 示例文档
└── docs/
    ├── 实验报告.docx          # 实验报告（提交物）
    └── ui_preview/           # UI 样板预览图（文本 / 上传 / 设置）
```

---

## 五、大模型模式（可选）

系统在 `core/evaluator.py` 的 `build_llm_prompt()` 中定义了结构化提示词，要求大模型返回严格 JSON。完整提示词见 `prompts/evaluation_prompt.md`。

- 兼容任何 OpenAI Chat Completions 格式的接口（OpenAI、DeepSeek、通义等）；
- 支持环境变量配置：`LLM_API_BASE`、`LLM_API_KEY`、`LLM_MODEL`；
- 大模型调用失败时**自动回退**到内置引擎，保证系统可用性。

---

## 六、测试

```bash
python -m unittest discover -s tests -v
```

当前包含 23 项单元测试（`test_core` 12 项 + `test_launcher` 3 项 + `test_ui_sample` 8 项），覆盖文档解析、编码兼容、评分区间、权重校验、优劣文档区分、报告生成、启动器 exe 体积与委托调用约定，以及 UI 样板的模式切换、输入状态、文件展示、内嵌设置页和无边框标题栏控件。未安装 PySide6 时 UI 测试自动跳过。

---

## 七、课程设计提交物对照

| 提交物要求 | 对应文件 |
|---|---|
| 软件安装、运行等使用和功能录屏（带语音讲解） | 由录制者使用本系统演示（见"使用流程"） |
| 带有注解的代码（不含中间代码和二进制代码） | 全部 `.py` 源码，关键处含中文注释 |
| 若用大模型辅助，提交所有提示词和重要交互过程 | `prompts/evaluation_prompt.md` |
| 实验报告 | `docs/实验报告.docx` |
