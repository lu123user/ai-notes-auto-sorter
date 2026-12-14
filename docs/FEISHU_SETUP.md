# 飞书云空间联动配置指南（2 分钟完成）

开启飞书联动后，NoteDrop AI 会在本地 0.1 秒归档完成后，通过后台持久化异步队列自动将笔记同步到你的飞书云空间：

- **Word (`.docx`/`.doc`) / Markdown (`.md`) / TXT** → 自动转换为**飞书在线文档**（手机、iPad 自动排版适配，全文可搜）。
- **PDF / PPT / 图片截图** → 保留原文件上传到飞书对应课程目录（方便在线预览或导入 iPad 笔记软件手写批注）。
- **断网自动重试**：无网络或临时波动时自动进入后台退避队列，联网后自动续传。

---

## 配置步骤

### 1. 安装官方 `lark-cli`

需要先安装 [Node.js](https://nodejs.org/)（18+），然后全局安装飞书官方 CLI：

```bash
npm install -g @larksuite/cli
lark-cli --version
```

### 2. 初始化个人应用配置（扫码即可）

```bash
lark-cli config init --new
```

终端会打印授权链接和二维码，用手机飞书扫码确认即可自动完成应用配置（无需手动去后台复制 App Secret）。

### 3. 授权飞书云空间（Drive）用户权限

```bash
lark-cli auth login --domain drive
```

再次用飞书扫码并点击「同意授权」，成功后执行检查：

```bash
lark-cli auth status --verify
```

看到 `User identity: ready` 且 `tokenStatus: valid` 即表示配置成功！

### 4. 在 `config.yaml` 中启用飞书联动

打开项目目录下的 `config.yaml`，将 `feishu.enabled` 改为 `true`：

```yaml
feishu:
  enabled: true
  root_folder_name: "NoteDrop资料库" # 将在你的飞书「我的空间」根目录自动创建该文件夹（可自由改名）
```

保存后，右键桌面小组件 → 点击 **「重载配置」**（或重启小组件），再点 **「检查 AI 模型与飞书状态」** 确认飞书状态为绿色 `✓` 即可！

---

## 常见问题

- **为什么不能用应用（bot）身份同步？**
  Bot 身份看不到你的个人云盘根目录，创建的文档默认归属应用而非个人。NoteDrop AI 全程显式使用 `--as user` 用户身份同步到你自己的云空间。
- **7 天没用导致飞书登录态过期怎么办？**
  本地归档不受任何影响，未上传的文件会安全保留在 `state/feishu_queue.json` 队列中。只需重新跑一次 `lark-cli auth login --domain drive` 扫码续期，再右键小组件点 **「立即重试失败的飞书任务」** 即可全部补传。
- **想把本地已有的存量笔记一次性同步到飞书？**
  右键小组件或托盘图标 → 点击 **「补传存量笔记到飞书队列」**，程序会自动跳过已同步的相同文件并逐一在后台上传。
