# NoteDrop AI (`ai-notes-auto-sorter`) — 零散笔记与文件桌面 AI 自动归类工具

<p align="center">
  <strong>告别桌面杂乱与文件传输助手：面向零散记录党的桌面 AI 笔记自动分类与归档工具（通吃 PDF / Word / 截图，本地归类 + 可选飞书多端直读）</strong>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" />
  <img alt="PyQt6" src="https://img.shields.io/badge/UI-PyQt6%20Dark%20Glass-41CD52?logo=qt&logoColor=white" />
  <img alt="Local AI" src="https://img.shields.io/badge/AI-Ollama%20%7C%20OpenAI%20Compatible-000000" />
  <img alt="Feishu Sync" src="https://img.shields.io/badge/Sync-Feishu%20Online%20Docs-3370FF" />
  <img alt="License MIT" src="https://img.shields.io/badge/License-MIT-green" />
</p>

---

## 界面预览

<table>
  <tr>
    <td align="center" width="52%">
      <img src="docs/assets/widget.png" alt="深色毛玻璃桌面投递小组件" width="320" /><br />
      <sub><b>桌面深色毛玻璃投递箱</b>（置顶/普通一键切换）</sub>
    </td>
    <td align="center" width="48%">
      <img src="docs/assets/tray_menu.png" alt="右键与托盘菜单" width="210" /><br />
      <sub><b>托盘与右键快捷控制菜单</b></sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="docs/assets/setup_wizard.png" alt="首次配置向导" width="440" /><br />
      <sub><b>图形配置向导</b>（自由定制存放目录与 AI 引擎）</sub>
    </td>
    <td align="center">
      <img src="docs/assets/status_panel.png" alt="运行状态仪表盘" width="440" /><br />
      <sub><b>实时状态仪表盘</b>（本地索引 / 模型显存 / 飞书异步队列）</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/batch_confirm.png" alt="批量分析总览确认表" width="880" /><br />
  <sub><b>批量总览确认表</b>（多文件自动提炼清晰标题、分类与子目录联动微调、新主题高亮保护）</sub>
</p>

---

## 为什么做这个工具？

如果你习惯随手记点零散东西、存一堆资料，却懒得每次手动建文件夹和改名字——桌面和下载目录里堆满了 **PDF / PPT 资料、AI 整理导出的 Word 文档、零散笔记和随手截图**，平时靠 QQ/微信文件传输助手发给手机平板，真要找的时候却翻半天。

**NoteDrop AI（`ai-notes-auto-sorter`）不是又一个需要精心维护双链的重型笔记软件，而是一个极轻的桌面 AI 投递收口箱**：把零散文件往桌角一拖，AI 自动读懂正文或图片内容，3 秒完成**大体自动归类 + 清晰重命名 + 去重归档**；开启可选的飞书联动后，Word/MD 还会自动转为飞书在线文档，手机/iPad 随时直读与全文搜索。

| 对比项 | Obsidian 等 Markdown 笔记软件 | **NoteDrop AI** |
|---|---|---|
| **核心定位** | 深度写作与双链知识库编辑器 | **桌面智能投递收口器 + 飞书多端直读桥梁** |
| **擅长格式** | 主攻 `.md`，Word/PPT 无法原生阅读和检索正文 | **通吃 PDF / Word / PPT / MD / 扫描件 / 截图** |
| **多端同步** | Windows + 安卓 + iPad 需付费 Sync 或折腾 WebDAV/Git | 借壳**飞书免费云空间**，Word/MD 自动转在线文档，手机/iPad 零配置直读与全文搜索 |
| **与 Obsidian 关系** | 互补：把 `target_root` 设为 Obsidian Vault 并关闭飞书，即可作为 Obsidian 的多模态投递入口 | — |

---

## 核心特性

- **深色毛玻璃桌面小组件（PyQt6）**
  - 常驻桌面角落，支持直接拖入**单文件、多文件或小文件夹（单批上限 50 份）**，也可点击投递区手动选择。
  - 拖拽悬停即时高亮科技蓝微光并显示文件数量；不支持的格式弹出橙色友好提示。
  - 顶部一键切换 **「置顶 / 普通」**（Windows 原生无闪烁 `SetWindowPos` 切换并自动记忆位置与层级），可随时收起到右下角托盘。
- **多模态真理解（文字 + 扫描版 PDF + 截图）**
  - 自动提取 PDF 前几页、Word 封面表格与正文、PPTX 幻灯片文字、Markdown/TXT（兼容 UTF-8 / GBK）。
  - 遇到 **图片截图（`.png/.jpg/.webp`）** 或 **少文字扫描版 PDF（< 80 字）**，自动切换本地视觉模型识图分类。
- **可自定义层级隔离 + 自动清晰命名**
  - 支持在 `config.yaml` 中自由配置一级主题目录与二级子目录规则（`config.example.yaml` 内置 **技术研发 / 专业课程 / 扁平阅读** 3 套即用模板，并附带 **科研论文 / 职场项目** 注释预设），自动将笔记、资料、报告、草稿按用途隔离，避免混放。
  - 自动识别模糊或无意义文件名（如 `新建文档.docx`、`未命名.pdf`、`微信图片_xxxx.png`、`扫描件.pdf`），按正文/图片内容提炼清晰中文标题；原本语义清晰的文件名保持不动。
- **单文件 5 秒轻确认 + 批量总览表**
  - **1 份文件**：右下角弹出轻确认卡片，5 秒无操作自动归档（鼠标移入或编辑立刻暂停）。
  - **≥ 2 份文件**：实时进度条分析后弹出 **批量总览确认表**，一次性勾选、改分类目录（自动联动子目录）、改文件名或还原原名。
  - **新分类 / 低置信度保护**：检测到未收录的新主题或乱码/低置信度文件时，强制暂停等待手动确认，确认新建目录后自动写入 `config.yaml` 持续生效。
- **0.1 秒本地归档 + 持久化异步飞书队列（可选）**
  - 确认后本地 **< 0.1 秒**完成归档并立即释放窗口；飞书同步由独立后台线程串行执行，支持 **断网指数退避自动重试（30s→60s→180s→300s→600s）** 与重启断点续传。
  - `.docx / .doc / .md / .txt` 自动转为**飞书在线文档**；`.pdf / .ppt / .pptx / 图片` 保留原文件上传方便预览和 iPad 手写批注。
- **安全与超低资源占用**
  - MD5 自动去重（重复文件安全移入 `_重复跳过`，**永不删除原文件**）；支持一键 **原路撤销** 并自动取消队列中未上传的飞书任务。
  - 全部重型解析库延迟加载 + 闲时事件驱动零轮询：实测常驻内存仅 **~65 MB**，闲时 **0% CPU**，本地模型 2 分钟不用自动卸载 **0 显存占用**。

---

## 工作流程

```mermaid
flowchart LR
    A["拖拽文件 / 小文件夹 / 点击选文件"] --> B["PyQt6 深色毛玻璃桌面小组件"]
    B --> C["延迟加载内容提取器\nPyMuPDF / python-docx / PPTX / Pillow"]
    C -->|"文字文档"| D["文本模型\nOllama / OpenAI 兼容 / 纯规则"]
    C -->|"图片 / 扫描版 PDF"| E["视觉模型\nqwen2.5vl 等"]
    D --> F{"确认交互"}
    E --> F
    F -->|"单文件"| G["5秒轻确认卡片\n(新课/低置信度强制手动)"]
    F -->|"多文件 ≥2"| H["批量总览确认表\n(勾选 / 课程子目录联动微调)"]
    G --> I["0.1秒本地归档\nMD5去重 + 原路撤销日志"]
    H --> I
    I --> J["持久化异步飞书队列\n断网自动重试"]
    J -->|"Word / MD / TXT"| K["飞书在线文档\n手机/iPad 自适应直读"]
    J -->|"PDF / PPT / 图片"| L["飞书云空间原文件\n在线预览 / iPad 批注"]
```

---

## 🤖 给 AI Agent 的一键部署指令（最省事）

如果你正在使用 **Antigravity / Cursor / Claude Code / Windsurf / Codex** 等 AI 编程助手，直接把下面这段指令复制发给它，它会自动完成**克隆、虚拟环境安装、按你电脑配置选模型、自定义存放路径、体检并启动**：

```text
请帮我一键部署并配置开源项目 NoteDrop AI（仓库地址：https://github.com/lu123user/ai-notes-auto-sorter.git）：

1. 先向我确认 3 件事（若我未指定则按默认执行）：
   - 项目代码存放位置（默认 ~/ai-notes-auto-sorter）
   - 本地归档资料库存放目录 target_root（例如 D:\NoteDrop 或 ~/NoteDrop）
   - AI 模式选择（请先检测我的显卡/内存给建议：8GB+ 独显用本地 Ollama qwen2.5:7b + qwen2.5vl:3b；中配用 qwen2.5:3b；轻薄本无独显用 DeepSeek/OpenAI 兼容 API 或纯本地规则 rules_only），以及是否需要开启飞书云空间联动。

2. 克隆仓库并安装独立环境：
   - Windows 运行 setup_windows.bat（或用 .venv 安装 requirements.txt）；
   - macOS / Linux 运行 chmod +x setup.sh && ./setup.sh。
   - 若选本地 Ollama 模式，检测并拉取对应模型（Windows 注意尽量避免模型占满 C 盘，可设置用户环境变量 OLLAMA_MODELS 指向其他盘）。

3. 生成本地配置 config.yaml（不要修改 config.example.yaml，不要提交个人配置）：
   - 基于 config.example.yaml 生成 config.yaml，写入我指定的 target_root、inbox_dir: ""（自动跟随 target_root/.inbox）、选定的 ai 配置与 feishu.enabled。
   - 如我需要飞书同步，按 docs/FEISHU_SETUP.md 引导我完成 lark-cli 扫码授权并验证 user ready。

4. 校验并启动：
   - 运行 .venv 中的 Python 执行 `python app.py --doctor` 与 `python -m unittest discover -s tests -v`，确认全部通过；
   - 启动桌面小组件（Windows 用 start_silent.vbs，macOS/Linux 用 ./.venv/bin/python app.py），并询问我是否运行 create_desktop_shortcut.ps1 创建桌面快捷方式。
```

---

## 手动 3 分钟快速部署

### 环境要求
- **系统**：Windows 10 / 11（完整体验），兼容 macOS / Linux
- **Python**：`3.10` ~ `3.14`

### 第一步：克隆并一键安装依赖

```bash
git clone https://github.com/lu123user/ai-notes-auto-sorter.git
cd ai-notes-auto-sorter
```

- **Windows**：双击运行 `setup_windows.bat`（自动创建 `.venv`、安装 `requirements.txt` 并执行 `--doctor` 自检）。
- **macOS / Linux**：
  ```bash
  chmod +x setup.sh && ./setup.sh
  ```

### 第二步：按电脑配置选择 AI 引擎（三选一）

无需高端显卡，按自己电脑配置选择最顺手的模式：

| 你的电脑配置 | 推荐模式 | 推荐配置 | 特点 |
|---|---|---|---|
| **8GB+ 独立显卡**（如 RTX 3060 / 4060） | 本地 Ollama（免费离线） | 文本 `qwen2.5:7b` + 视觉 `qwen2.5vl:3b` | 100% GPU 加速，2~4 秒/份，2 分钟自动卸载 0 显存 |
| **4~6GB 显存 或 16GB 内存无独显** | 本地 Ollama（免费离线） | 文本 `qwen2.5:3b` + 视觉 `qwen2.5vl:3b` | 轻量流畅，中英文分类与起名准确度高 |
| **8GB 内存轻薄本 / 核显办公本** | 云端 `openai_compatible` | DeepSeek (`deepseek-chat`) / 阿里百炼 / SiliconFlow | **本地 0 显存 0 算力**，极速响应，极低成本 |
| **极简离线零依赖** | `rules_only` | 纯本地关键词规则 | 毫秒级响应，0 显存 0 API |

- **使用本地 Ollama**：安装 [Ollama](https://ollama.com/download) 后拉取模型（Windows 推荐设置用户环境变量 `OLLAMA_MODELS=D:\OllamaModels` 避免占 C 盘）：
  ```bash
  ollama pull qwen2.5:7b      # 轻薄本可改为 ollama pull qwen2.5:3b
  ollama pull qwen2.5vl:3b    # 如不需要图片/扫描版PDF识图可跳过
  ```
- **使用云端 OpenAI 兼容 API**：设置系统环境变量（如 `DEEPSEEK_API_KEY`），在首次向导中选云端模式即可，密钥无需写入配置文件。

### 第三步：启动小组件 & 首次向导

- **Windows 无黑框启动**：双击 `start_silent.vbs`
  - 在桌面创建蓝色笔记本快捷方式：运行 `create_desktop_shortcut.ps1`
  - 开启 / 取消开机自启：运行 `install_startup.ps1`（取消加 `-Remove`）
- **macOS / Linux / 调试启动**：`./.venv/bin/python app.py`（或 `python app.py`）

首次运行无 `config.yaml` 时会自动弹出 **图形配置向导**：可自由选择/浏览任意本地存放目录（如 `D:\MyDocs`、`~/Documents/NoteDrop`）、AI 引擎与飞书开关，保存后生成本地 `config.yaml` 并弹出桌面小组件。后续也可随时右键小组件 → **「更改存放目录 / AI 设置」**（或运行 `python app.py --setup`）无缝切换路径并热生效。

### 第四步（可选）：自定义分类目录 & 开启飞书同步

- **自由定制目录结构**：编辑 `config.yaml` 的 `courses` 字段即可适配任意场景（支持分层目录，也支持把 `subdirs` 留空做扁平归档）：
  ```yaml
  courses:
    - folder: "01-技术与编程"
      description: "编程语言、系统架构、大模型与技术笔记"
      subdirs:
        exam_notes: "01-笔记与总结"
        slides: "02-文档与资料"
        homework: "03-实践与报告"
        drafts: "99-历史草稿"
        default: "01-笔记与总结"
  ```
- **开启飞书多端同步**：希望归档后的文件自动同步到手机/iPad 并把 Word/Markdown 转为飞书在线文档？按 2 分钟图文指南配置即可：👉 [docs/FEISHU_SETUP.md](docs/FEISHU_SETUP.md)。

---

## 日常操作与命令行速查

### 桌面小组件 & 托盘操作
- **拖入文件 / 小文件夹**：自动进入单文件轻确认或批量总览确认。
- **顶部按钮**：`置顶/普通`（切换窗口层级） · `📂`（打开本地笔记库） · `—`（收起到托盘，单击托盘图标唤出）。
- **右键菜单**：打开本地资料库 / 检查 AI 与飞书状态 / 撤销上一次归档 / 补传存量文件到飞书队列 / 立即重试失败飞书任务 / 更改存放目录与 AI 设置 / 编辑 `config.yaml` / 重载配置 / 查看日志。

### 命令行工具
```bash
python app.py --doctor         # 完整环境自检（不提前生成 config.yaml，支持零配置体检）
python app.py --setup          # 打开图形配置向导，随时更换存放目录 / AI 模式 / 飞书开关
python app.py --status         # 快速查看本地指纹库、AI 状态与飞书队列统计
python app.py --once           # 无界面批量归档 .inbox 目录中的积压文件
python app.py --sync-existing  # 将本地资料库存量文件补传到飞书
python app.py --undo           # 撤销最近一次归档并原路退回原目录
```

---

## 项目结构

```text
ai-notes-auto-sorter/
├── app.py                        # 主程序入口（PyQt6 桌面小组件、托盘、批次调度、CLI 命令）
├── ui_qt.py                      # 深色毛玻璃 UI（桌面投递卡片、轻确认、批量总览表、状态面板、首次向导）
├── classifier.py                 # 多模态分类引擎（Ollama / OpenAI 兼容 API / 规则兜底 + 防混放归一化）
├── extractor.py                  # 延迟加载多格式提取器（PDF / Word 封面表格 / PPTX / MD / 图片缩放）
├── organizer.py                  # 本地归档核心（防抖、MD5 去重、原路撤销、新课持久化）
├── sync_queue.py                 # 持久化异步飞书队列（独立线程串行 + 指数退避重试 + 撤销联动取消）
├── feishu_sync.py                # 飞书 CLI 封装（目录幂等映射、Word/MD 转在线文档、原文件上传）
├── platform_utils.py             # 跨平台抽象（路径展开、单实例锁、原生桌面通知、文件管理器打开）
├── models.py                     # 共享数据模型
├── config.example.yaml           # 通用配置模板（实际个人配置保存在被 .gitignore 忽略的 config.yaml）
├── docs/FEISHU_SETUP.md          # 飞书云空间联动 2 分钟配置指南
├── tests/test_suite.py           # 零外部依赖自动化单元测试套件
├── setup_windows.bat / setup.sh  # 一键安装部署脚本
├── start_silent.vbs              # Windows 无黑框动态启动器（自动优先 .venv）
└── create_desktop_shortcut.ps1   # 一键生成桌面蓝色图标快捷方式（install_startup.ps1 为开机自启）
```

---

## 实测性能与隐私安全

在典型 Windows 11 笔记本环境（Python 3.14 + PyQt6 + 本地 Ollama）实测：
- **常驻内存**：~**65 MB**（私有物理内存，仅为 Electron 应用的 ~1/6）
- **闲时占用**：**0% CPU**（队列为空自动停表），**0 MB 显存**（Ollama `keep_alive: "2m"` 自动释放）
- **分类耗时**：文字文档 **2~4 秒/份**，扫描版 PDF/图片 **1.8~3.5 秒/份**，确认后本地落盘 **< 0.1 秒**
- **隐私保护**：本地 Ollama 模式数据 100% 不出本机；`.gitignore` 默认严格隔离 `config.yaml`、`.env` 和 `state/` 目录（不含任何个人路径、密钥或历史记录）。

## 运行测试

```bash
python -m unittest discover -s tests -v
```

## License

[MIT License](LICENSE)
