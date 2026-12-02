# 发布到 GitHub（仓库维护者操作手册）

本文档给仓库拥有者使用：把本地仓库推到 GitHub，并完成 Topic、About、Social Preview、Release 等
"可发现性"设置。仓库内的代码、README、截图都已就绪，且已做过隐私清扫。

## 1. 创建空仓库并推送

在 GitHub 网页新建仓库（不要勾选 README / .gitignore / License），然后在本地：

```powershell
cd <repo>
git remote add origin https://github.com/<owner>/asr-transcriber.git
git branch -M main
git push -u origin main
```

- 如果使用 SSH：`git remote add origin git@github.com:<owner>/asr-transcriber.git`。
- 本机没有保存凭据时，`push` 会要求输入用户名与 Personal Access Token（不是账号密码）。
- 推送后 CI（`.github/workflows/ci.yml`）会自动跑 lint + 单元测试 + 导入冒烟。

## 2. About（搜索权重最高的位置）

在仓库首页右侧 **About → 齿轮** 填写：

> **Description**（英文一句话，覆盖关键词）：
>
> `Offline Windows desktop app for audio/video transcription: Qwen3-ASR & faster-whisper, engine-agnostic pipeline, forced alignment, SRT export.`

- **Website**：可留空，或填 Release 页面地址。
- 勾选 **Releases**、**Packages** 视情况。

## 3. Topics（6–10 个）

在 About 面板的 Topics 中粘贴：

```
asr
speech-recognition
speech-to-text
whisper
qwen
pyqt
desktop-app
offline
chinese
subtitle-generator
```

语义分工：领域（asr / speech-recognition / speech-to-text / subtitle-generator）、技术栈
（whisper / qwen / pyqt / desktop-app）、特性（offline / chinese）。可按需替换为 `qt`、`forced-alignment`。

## 4. Social Preview

仓库 **Settings → General → Social preview** 上传：

```
docs/screenshots/social-preview.png   （1280×640）
```

这张图是链接被分享到 Twitter/X、Slack、微信等平台时的卡片图，使用真实主界面 + 一句中文定位。

## 5. 创建 v0.1.0 Release

### 方式 A：网页

1. 打开 `https://github.com/<owner>/asr-transcriber/releases/new`。
2. Tag：`v0.1.0`，Target：`main`。
3. 标题：`ASR Transcriber v0.1.0 — 首个可用版本`。
4. 说明：粘贴 `docs/RELEASE_v0.1.0.md` 的正文。
5. 上传资产：`dist/asr-transcriber-0.1.0-source.zip`（由 `git archive` 生成，不含 venv/模型/依赖）。
6. 勾选 "Set as the latest release"，发布。

### 方式 B：GitHub CLI（已安装并登录时）

```powershell
gh release create v0.1.0 dist/asr-transcriber-0.1.0-source.zip `
  --title "ASR Transcriber v0.1.0" `
  --notes-file docs/RELEASE_v0.1.0.md
```

### 生成源码包

```powershell
git archive --format=zip --prefix=asr-transcriber-0.1.0/ -o dist/asr-transcriber-0.1.0-source.zip HEAD
```

源码包内附 `启动 ASR Transcriber.bat`，用户解压后双击即可；首次运行会自建 `.venv` 并下载依赖与模型
（约 9 GB），因此 Release 说明里必须写清"首次启动较久"。

## 6. 可发现性检查清单

- [ ] About 描述已填英文关键词句
- [ ] Topics 已填 10 个（领域/技术栈/特性混合）
- [ ] Social Preview 已上传 1280×640 图
- [ ] README 顶部语言导航、徽章、截图正常显示
- [ ] Release v0.1.0 已发布并附带源码包
- [ ] CI 绿灯
- [ ] 仓库 License 识别为 MIT

## 7. 隐私清扫记录

发布前对工作区与**全部 git 历史**做了重写（`git filter-branch` + 备份引用清理 + `gc --prune=now`），
处理过的痕迹类别：

| 类别 | 处理 |
|---|---|
| 本机盘符路径（`E:\`、`D:\`） | 测试报告改为仓库相对路径（`docs/testing/…`）；README 命令示例改为 `path\to\…` |
| 用户目录（`C:\Users\<name>`） | 改为 `%USERPROFILE%` / `%APPDATA%`；界面截图经短路径省略用户名 |
| 主机名 / 机器名 | 未出现在仓库与历史中（日志目录未提交） |
| 真实姓名 / 邮箱 | 提交身份为仓库本地 `ASR Transcriber Developer <dev@asr-transcriber.local>`，不含个人邮箱 |
| API key / token / 密码 | 全仓库扫描无命中；`.gitignore` 排除本地配置与日志 |
| 依赖/模型缓存路径 | 全部来自 `ASR_TRANSCRIBER_HOME`/`MODEL_DIR`/`OUTPUT_DIR` 或运行时推导，无硬编码 |
| 截图中的路径 | 输出目录显示为 `…\Documents\ASR 转录结果`，不暴露用户名 |
| 测试音视频 | 使用 TTS 合成语料，不含真人声音 |

复核命令：

```powershell
git grep -n -I -E "C:\\\\Users|D:\\\\|E:\\\\|23593|token|api[_-]?key" -- .
git log --all -p | Select-String -Pattern "23593|C:\\\\Users|E:\\\\asr-transcriber"
```
