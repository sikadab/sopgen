# sopgen — 护理操作培训视频自动解析生成操作标准与评分标准

sopgen 把护理操作培训视频（钉钉 e护助手课程直播采集、钉钉课程回放录制、本地视频文件、已有帧目录均可）自动解析成两份文档：

1. **操作标准**（SOP）：操作目的、适用范围、用物准备、按视频时间点排列的操作流程、注意事项、关键要点、并发症预防、考核评分要点。
2. **操作评分标准（考生练习版）**：分阶段评分表（操作前准备 20 / 评估与核对 20 / 操作过程 40 / 操作后处理 20，合计 100），含视频时间点、扣分细则、练习方法与空白评分记录表。

每份文档同时输出 Markdown（.md）与 Word（.docx）。

## 仓库与网页版入口

- 在线版（免安装，任何浏览器打开即用）：https://sikadab.github.io/sopgen/
  - 纯浏览器静态版（GitHub Pages）：视频只在本机浏览器内抽帧解析，不上传服务器；使用 Tesseract.js OCR 与 docx.js 导出，首次打开需加载约 10 MB OCR 模型。
  - 功能：上传视频 → 生成 SOP / 评分表 / 质量报告 → 在线预览 → 下载 Word 或 Markdown；支持内置“静脉采血技术”模板和通用草稿；单文件上限 300 MB。
  - 限制：静态版不包含本机路径读取、钉钉窗口采集、钉钉课程录屏与系统声音录制；这些需要 Windows 本机完整版。
- GitHub 仓库：https://github.com/sikadab/sopgen
- 本机 / 局域网完整版（Windows OCR / ffmpeg / 钉钉采集 / 录屏）：克隆后执行 `start_web.cmd`，或 `python -m sopgen web --port 8787 --open`，打开 http://127.0.0.1:8787 。
- 自建公网入口（公开模式）：`python -m sopgen web --host 0.0.0.0 --port 8787 --public`，仅开放“上传视频”解析（关闭本机路径、钉钉采集、钉钉课程录制、运行记录、环境自检；单文件上限 300MB、最多 2 个任务并发），适合通过 cloudflared 隧道或反向代理给公网使用。
- 静态站源码在 `docs/`，由 `.github/workflows/pages.yml` 自动部署到 GitHub Pages（推送 main 时触发）。

## 环境与依赖

- Python 3.12（当前开发环境：`C:/Users/86185/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe`）
- 已安装依赖：Pillow、numpy、python-docx、winocr（Windows OCR，需要系统中文 OCR 语言包）
- 可选依赖：`imageio-ffmpeg`（方式二视频输入必需；本机开发环境已放在 `vendor/` 下直接可用，但从 GitHub 克隆后该目录被忽略，需执行 `pip install -e ".[video]"`，或自备 ffmpeg 并通过 `FFMPEG_PATH`/PATH 提供）；`faster-whisper`（语音转写，未安装时跳过）
- 钉钉采集模式还需要：钉钉 Windows 客户端已登录、窗口未最小化；`vendor/naudio/NAudio.dll` 用于 WASAPI 回环录音（该 496KB 文件已随仓库保留）
- 钉钉课程录制还需要：Windows 桌面会话未锁屏/休眠，PowerShell 7（`pwsh`）与支持 `ddagrab`（Desktop Duplication）的 ffmpeg（当前 vendor 中 ffmpeg 已支持，也可通过 FFMPEG_PATH/PATH 提供）

在 Windows 上执行命令前建议设置 `PYTHONUTF8=1`，避免中文输出乱码。

运行环境自检：

```bash
python -m sopgen doctor          # 或 --json
```

会逐项检查 Python 与 python-docx/Pillow/numpy/winocr、ffmpeg、faster-whisper（可选）、pwsh、NAudio.dll 以及当前是否检测到可见的钉钉主窗口；核心依赖缺失时退出码为 1。`--op` 可写作 `--type`，`--frames` 可写作 `--frames-dir`。

## 输入方式

### 方式一：钉钉客户端实时采集（capture）

1. 在钉钉客户端打开 e护助手 → 培训教学 → 护士在线培训 → 点开具体操作视频并播放。
2. 先采集画面与系统声音：

```bash
python -m sopgen collect --out D:/AI/sopgen/out/my_cap --seconds 900 --interval-ms 1850
```

3. 采集结束后对采集目录运行解析：

```bash
python -m sopgen run --capture D:/AI/sopgen/out/my_cap --out D:/AI/sopgen/out/my_run
```

采集脚本会自动查找当前可见、面积最大的钉钉窗口（进程名含 ding），使用 PrintWindow 抓取窗口画面；若最小化会自动恢复显示。`index.csv` 记录帧序号、采集毫秒时间与文件名；`audio.wav` 为系统回环录音（无声播放时可能只有 wav 头）。

### 方式二：本地视频文件（video）

```bash
python -m sopgen run --video D:/path/to/video.mp4 --out D:/AI/sopgen/out/my_run --overwrite
```

会自动用 ffmpeg 探测时长、按 `--interval`（默认 0.85 秒）抽帧并抽取 16k 单声道音频。

### 方式三：已有帧目录（frames）

帧目录需要 `f_0000.jpg` 之类图片和 `index.csv`（列为 `idx,ms,file`）：

```bash
python -m sopgen run --frames D:/AI/venipuncture/frames3 --out D:/AI/sopgen/out/test_frames --overwrite
```

### 方式四：钉钉课程回放录制（record）

适合“电脑钉钉里能播放课程回放，但页面没有下载按钮”的情况（例如培训学习/考试系统里的课程）。仅本地/局域网网页工作台提供，不绕过登录、权限或 DRM。

1. 打开网页工作台，切到 **钉钉课程录制** 页签，填写操作名（可配合模板/日期，可选是否录系统声音）。
2. 点击 **开始录制**，3 秒倒计时后切回钉钉播放课程。录制的是**主显示器整个屏幕** + 系统声音回环，请保持课程窗口可见，不要最小化/锁屏；建议关闭钉钉提示音和其他播放器，避免录进杂音。
3. 播放结束后回到网页，点击 **停止录制并解析**。服务端会用 ffmpeg 封装出 `course.mp4`，并自动送入现有解析流水线，完成后在页面下载两份文档。

录制最长 2 小时，实时进行（播放多久就录多久）；停止后自动解析。底层：ffmpeg `ddagrab` 抓主屏（10 fps）+ PowerShell/NAudio WASAPI 回环录音，合并为 H.264/AAC MP4。画面全黑（DRM 保护、硬件叠加或锁屏）会明确报错。对应接口：`POST /api/jobs/record`（body：`op_type`/`profile`/`date`/`audio`）与 `POST /api/jobs/<id>/stop`；录制任务产物在任务输出目录的 `course.mp4`、`recording.json` 及 `raw/`/`fused/`/`docs/`/`review/`。`--public` 公开模式下禁用该接口和页面入口。

## 网页版（本地网站）

不想敲命令行时，可以用浏览器工作台。双击 `start_web.cmd`，或执行：

    python -m sopgen web --port 8787 --open

启动后终端会打印本机地址 `http://127.0.0.1:8787` 和局域网地址；同一 Wi-Fi 下的手机 / 电脑可用局域网地址访问（需 Windows 防火墙放行端口）。页面提供：

- **上传视频**：把视频传到本机服务后解析。
- **本地路径**：填写本机视频文件、帧目录或采集目录路径，不复制文件。
- **钉钉采集**：设置采集时长与抓帧间隔，点击开始后切回钉钉播放视频，采集结束自动解析。
- **钉钉课程录制**：只录钉钉窗口所在的主屏与系统声音，适合钉钉课程回放没有下载按钮的情况；停止后自动生成 MP4 并解析（最长 2 小时，仅本地/局域网模式提供）。
- **示例成果 / 运行记录**：浏览交付版和已有解析结果，在线预览 Markdown、下载 Word。
- **环境自检**：与 `sopgen doctor` 相同的检查项。

网页版默认监听 `0.0.0.0:8787`，本机/局域网模式没有登录鉴权，请只在可信网络使用。要给公网用户使用，加上 `--public`：

    python -m sopgen web --host 0.0.0.0 --port 8787 --public

公开模式隐藏本机路径、钉钉采集、钉钉课程录制、运行记录与环境自检入口，仅保留上传视频解析；上传接口限制单个文件 300MB，最多 2 个解析任务并发（超出返回 429）。公网访问需要一个公网可达的入口，可将 8787 端口通过 cloudflared 等隧道或 Nginx/Caddy 反向代理暴露；GitHub Pages 无法运行 Python 后端。任务在后台线程运行，页面轮询进度；端口被占用时用 `--port 8788`。新增文件：`sopgen/webapp.py`（HTTP 服务）、`sopgen/webui.html`（单页界面）、`start_web.cmd`（启动脚本）。

## 模板匹配与自动识别

- 内置模板放在 `sopgen/profiles/<操作名>/`（`profile.json` + `sop.template.md` + `rubric.template.md`），目前内置 **静脉采血技术**（完整模板，时间槽 34 个）。
- 未指定 `--op` 时，sopgen 会用文件名/目录名或视频标题（如“静脉采血技术（考试版）”）自动匹配内置模板。
- 匹配不到内置模板时，生成**通用自动解析草稿**：步骤表来自画面操作标签，评分标准保留四阶段 20/20/40/20 的分值框架但各单项标准分与扣分细则留空，需人工补充。
- 用 `python -m sopgen profiles` 查看内置模板列表。

## 输出产物

```
<out>/
  docs/            操作标准与评分标准的 .md 和 .docx
  raw/             抽帧图片、index.csv、ocr.json（逐帧 OCR 缓存，带 size:mtime 签名）
  fused/           steps.json（步骤事件与时间槽匹配）、slides.json（PPT 文字块）
  review/          解析质量报告.md、review.json、validation.json
  meta.json        本次解析的输入信息、时间轴、模板匹配、缺口、验证状态
```

关键机制：

- **时间轴校准**：优先读取播放器时间码（底部时钟，如 `00：45/13：16`），按相同显示秒视为卡顿/暂停分组，组间分段线性插值，首尾按加权平均播放速度外推；没有时钟锚点时回退到采集/抽帧时间（按 1 倍速估算）并记录告警。
- **标签识别**：粉色操作提示标签优先；白底短标签结合位置与动作关键词；PPT 长句保留为文字块。OCR 结果通过多帧聚合与形近字修正表清洗。
- **缺口不伪造**：模板时间槽在视频中没有对应标签时渲染为“—”，并在 `review/解析质量报告.md` 与 `review/review.json` 列出；用物清单/注意事项覆盖率不足时使用模板兜底并明确标注“请核对”。
- **机器校验**：`sopgen/validate.py` 检查未替换占位符、评分表各阶段标称合计=100、表格含合计行 100、步骤时间单调递增、docx 可重新打开且表格数量达标；结果写入 `review/validation.json`。校验不通过时 CLI 返回码为 3。

## 常用参数

```bash
python -m sopgen run --help
# --video / --frames / --capture 三选一
# --op 操作名  --profile 模板名  --out 输出目录  --interval 抽帧间隔（秒）
# --ffmpeg ffmpeg 路径  --date 文档日期（YYYY年MM月DD日）  --lang OCR 语言
# --overwrite 覆盖已有输出目录  --no-audio 不抽音频  --json 输出 JSON 摘要
```

## 测试

```bash
cd /d/AI/sopgen
PYTHONUTF8=1 C:/Users/86185/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe -m unittest discover -s tests -v
```

测试覆盖：形近字清洗、标签分类、时钟解析与暂停校准、时间槽 nth/exclude 匹配、PPT 材料/注意事项/案例抽取、通用草稿与模板渲染、机器校验、帧目录端到端流程，以及网页服务的接口与文件 URL 生成、录制命令构造、录制停止与公开模式拦截。

## 已知限制

- OCR 依赖 Windows 中文 OCR，个别小字/装饰字会识别失败；没有画面文字标签的动作（如实际消毒操作、墙面小字“标本存放处”）不会凭空生成时间点，文档以“—”标注缺口。
- 采集模式抓的是当前桌面上的钉钉窗口画面，需要视频处于播放状态、窗口可见；录制系统声音依赖当前音频输出设备，静音播放时 audio.wav 可能为空。
- 钉钉课程录制录的是**主显示器整个桌面**（10 fps 录屏 + 系统声音回环），录制期间请不要操作/遮挡课程窗口或播放其他声音；只支持有声音输出的 Windows 桌面会话，空白静音时自动生成无声视频。课程若使用 DRM/独占硬件叠加导致画面全黑会报错，这种受保护内容请使用课程本身提供的合法下载/回放渠道。
- 语音转写（faster-whisper）为可选依赖，未安装时在 `meta.json` 的 asr_status 中说明跳过，不影响画面解析。
- 通用草稿的评分标准只给框架与视频步骤，不包含官方单项分值与扣分细则，需人工补充。

## 目录结构

```
sopgen/
  sopgen/
    cli.py, pipeline.py, collect.py, record.py, webapp.py, webui.html, menu.py
    ocr.py, timeline.py, clean.py, structure.py, media.py
    validate.py, review.py
    profiles.py, profiles/<操作名>/
    render/ (docx_render.py, profile_render.py, generic.py)
    collect/ (capture.ps1, record.ps1)
  tests/test_sopgen.py
  vendor/ (imageio-ffmpeg 解压目录、naudio/)
  out/ (各次运行产物)
  start_web.cmd, start_sopgen.cmd (启动脚本)
```
