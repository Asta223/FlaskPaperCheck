# 第三方组件合规审计清单

> 审计目的：确认系统用于**商业接单**时是否存在不允许商用或有传染性协议的组件。
> 审计时间：2026-11-30。审计范围：`requirements.txt`、实际 venv 环境、前端 `static/vendor`、git 交付清单、全部源码 import。

## 一、结论（TL;DR）

| 检查项 | 结论 |
|---|---|
| 是否引入 GLM / 智谱 / 大模型组件 | **否**。无 `zhipu` / `chatglm` / `openai` / `langchain` 等包，源码与 git 清单均无相关引用 |
| 是否存在禁止商用的组件 | **否**。全部交付依赖为 MIT / BSD / Apache / CC0 / ZPL 等宽松协议，明确允许商用闭源 |
| 是否存在传染性协议（GPL/AGPL/LGPL 动态链接） | **否**。清理后无任何 GPL/AGPL/LGPL 包 |
| 前端资源 | Bootstrap 5.3.0 + Bootstrap Icons，MIT 协议，本地托管无 CDN 外链 |
| 已清理项 | 旧论文查重系统遗留 ML 技术栈（43 个包，含 LGPL-2.1 的 gensim），源码早已不引用 |

**商用接单法律口径**：MIT / BSD / Apache-2.0 / ZPL / CC0 均为宽松许可（permissive），允许闭源商用、允许打包销售，仅要求在分发时保留原版权与许可声明（本项目通过保留 vendor 头文件与 `requirements.txt` 满足）。**不要求**你开源本系统代码。

## 二、实际交付依赖清单（清理后）

### 2.1 直接依赖（requirements.txt，14 项）

| 包 | 版本 | 许可证 | 商用风险 |
|---|---|---|---|
| Flask | 2.2.5 | BSD-3-Clause | 无 |
| Flask-SQLAlchemy | 3.0.5 | BSD | 无 |
| Flask-Login | 0.6.3 | MIT | 无 |
| Flask-WTF | 1.1.1 | BSD-3-Clause | 无 |
| Flask-Migrate | 4.0.4 | MIT | 无 |
| PyMySQL | 1.0.2 | MIT | 无 |
| waitress | 3.0.2 | ZPL 2.1 | 无（Zope 宽松许可）|
| email-validator | 2.1.0 | CC0（放弃版权）| 无 |
| python-docx | 0.8.11 | MIT | 无 |
| openpyxl | 3.1.5 | MIT | 无 |
| xlrd | 2.0.1 | BSD | 无 |
| xlwt | 1.3.0 | BSD | 无（仅测试用）|
| segno | 1.6.6 | BSD-3-Clause | 无（标签二维码 SVG，纯 Python）|
| python-barcode | 0.16.1 | MIT | 无（标签 CODE128 条码 SVG）|

### 2.2 关键传递依赖（pip 自动安装）

| 包 | 版本 | 许可证 | 说明 |
|---|---|---|---|
| SQLAlchemy | 2.0.47 | MIT | ORM 核心 |
| alembic | 1.18.4 | MIT | 迁移工具（元数据未写 License 字段，实际为 MIT）|
| Jinja2 | 3.1.6 | BSD | 模板引擎 |
| Werkzeug | 2.3.3 | BSD-3-Clause | WSGI 基础 |
| click / itsdangerous / MarkupSafe / blinker | — | BSD / MIT | Flask 依赖链 |
| Mako | 1.3.10 | MIT | alembic 依赖 |
| greenlet | 3.3.2 | MIT | SQLAlchemy 依赖 |
| WTForms | 3.2.1 | BSD | 表单校验 |
| pytest | 9.1.1 | MIT | 仅测试 |
| pillow / et_xmlfile | — | MIT / HPND | openpyxl 图片/Excel 支持 |

### 2.3 前端资源（本地托管，无 CDN）

| 资源 | 版本 | 许可证 | 商用风险 |
|---|---|---|---|
| Bootstrap CSS/JS | 5.3.0 | MIT | 无 |
| Bootstrap Icons（CSS + woff/woff2 字体）| 1.x | MIT（字体 SIL OFL 1.1）| 无 |

文件位置：`app/static/vendor/` 与 `app/static/vendor/fonts/`。均为本地文件，不依赖任何外部 CDN，无运行时数据外传风险。

## 三、已清理的历史遗留组件

项目由「论文查重系统」改造而来，venv 中长期残留旧业务的技术栈。这些包**不在 `requirements.txt`、不被源码 import、不进入 git 交付清单**，但为避免审计歧义与传染性协议风险，已全部卸载：

| 组件 | 原版本 | 协议 | 清理原因 |
|---|---|---|---|
| gensim | 4.4.0 | **LGPL-2.1** | 弱传染性协议；旧查重语义模型依赖，已不用 |
| torch | 2.10.0 | BSD-3 | 深度学习框架，体积巨大，已不用 |
| transformers | 5.2.0 | Apache-2.0 | 大模型加载框架，已不用 |
| sentence-transformers | 5.2.3 | Apache-2.0 | 句向量模型，已不用 |
| huggingface_hub / hf-xet / safetensors / tokenizers | — | Apache / MIT | 模型下载与序列化，已不用 |
| numpy / scipy / scikit-learn / matplotlib | — | BSD / Apache / PSF | 数值计算与绘图，已不用 |
| nltk / jieba / networkx / sympy 等 | — | Apache / MIT / BSD | NLP 与数学工具，已不用 |
| pdfkit / PyPDF2 / reportlab | — | MIT / BSD | PDF 解析生成，已不用 |
| typer / rich / shellingham 等 | — | MIT | 命令行工具链，已不用 |

合计卸载 **43 个包**，清理后全量测试 **512 passed** 不变，证明与业务功能完全无关。

## 四、合规维护约定

1. **新增依赖前必须过审**：仅允许引入 MIT / BSD / Apache-2.0 / ISC / CC0 / ZPL 等宽松协议包；禁止引入 GPL / AGPL / SSPL 等传染性或商用限制协议。
2. **禁止大模型 SDK 入列**：如未来确需 AI 能力（如智能摘要），须单独评估模型权重的商用许可，不得直接引入 `torch` / `transformers` / 闭源大模型 SDK。
3. **前端保持本地托管**：不得改为 CDN 外链，避免第三方数据外传与可用性风险。
4. **本清单随依赖变更同步更新**：每次改动 `requirements.txt` 或前端 vendor，必须同步修订本文档与 README 的组件合规段落。

## 五、审计方法（可复现）

```bash
# 查看实际安装的全部包及版本
venv/Scripts/pip.exe list --format=freeze

# 提取许可证元数据
venv/Scripts/python.exe -c "import importlib.metadata as md; \
  [print(d.metadata['Name'], d.version, d.metadata.get('License')) for d in md.distributions()]"

# 扫描源码真实第三方 import（排除 app 本地模块）
venv/Scripts/python.exe -c "import ast, pathlib, collections; ..."

# 确认无外部 CDN
grep -rhnE '(src|href)=\"https?://' app/templates/
```
