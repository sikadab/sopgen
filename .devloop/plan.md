# 计划

## 任务拆解

| # | 任务 | 产出 | 状态 |
|---|---|---|---|
| 1 | 项目骨架与依赖：vendor ffmpeg(imageio-ffmpeg)、NAudio.dll、目录结构 | sopgen/、vendor/、requirements.txt | done |
| 2 | 媒体与输入：文件抽帧/抽音频/元信息、已有帧目录读取、时间戳 index | sopgen/media.py | done |
| 3 | 方式一采集：窗口查找/抓帧/回环录音 PowerShell 脚本与 Python 编排 | sopgen/collect/、collect.py | done |
| 4 | OCR+清洗+时间轴：winocr 行/框/颜色、时钟OCR、噪声过滤、分段线性校准 | sopgen/ocr.py, clean.py, timeline.py | done |
| 5 | 结构化：标签步骤切分、PPT 聚合与分类、元信息、profile 时间槽匹配 | sopgen/structure.py | done |
| 6 | 文档生成：Markdown 模板渲染、通用草稿、评分表、docx 转换、profile | sopgen/render/、profiles/ | done |
| 7 | 质量报告与校验：review.json、占位符/分值/单调/docx 校验 | sopgen/review.py, validate.py | done |
| 8 | CLI 与 doctor；README 与示例 | sopgen/cli.py、README.md | done |
| 9 | 测试：单元测试 + 端到端（file 模式 + frames3 模式） | tests/、out/ | done |
| 10 | 独立验证与 devloop 复盘交付 | 交付/、verify-log.md、retro.md、issues.md | done |
| 11 | 网页版：本地 HTTP 服务 + 前端工作台（上传/本地路径/钉钉采集/示例成果/运行记录/环境自检） | sopgen/webapp.py、sopgen/webui.html、start_web.cmd、README 网页版章节 | done |

## 验证命令

- 静态检查：`python -m compileall sopgen`；`python -m sopgen doctor --json`
- 单元测试：`python -m unittest discover -s tests -v`
- 端到端（视频文件）：`python -m sopgen run --video out/_synth/test.mp4 --out out/_synth/run --overwrite --json`
- 端到端（采集帧目录）：`python -m sopgen run --frames-dir D:/AI/venipuncture/frames3 --out out/test_frames --overwrite --json`
- 方式一采集冒烟：`python -m sopgen collect --out out/_collect_smoke --seconds 4 --interval-ms 1200 --json`
- 方式一解析冒烟：`python -m sopgen run --capture out/_collect_smoke --out out/_capture_run --overwrite --json`

## 风险与依赖

- ffmpeg 通过 vendor/imageio-ffmpeg 内置二进制；若缺失可改用系统 ffmpeg（--ffmpeg 或 FFMPEG_PATH）。
- Windows OCR 为逐帧同步调用，561 帧约需数分钟；OCR 缓存带 size:mtime 签名避免重复耗时。
- frames3 时钟仅部分帧可读、曾 2 倍速并卡顿，采用分段线性校准；校准误差进入质量报告。
- 钉钉窗口句柄动态变化，按进程名/标题枚举并允许 --hwnd 覆盖。
- OCR 形近字/漏字：内置修正 + 多帧频率聚合 + 缺口报告，不伪造内容。
- 已知缺口：皮肤消毒与标本送检在画面中无文字标签，时间点渲染为“—”；用物清单使用模板兜底并标注。

状态：done
