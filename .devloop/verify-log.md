# 验证日志

> 每轮验证追加一条：时间 / 阶段 / 命令 / 结果 / 备注。

## 2026-12-22 00:34 — Build/Verify 收尾

- 命令：`PYTHONUTF8=1 python -m compileall sopgen`
  结果：compile True（全部模块通过）。
- 命令：`python -m unittest discover -s tests -v`
  结果：Ran 11 tests in 0.807s, OK（清洗、时间轴、结构抽取、模板/通用渲染与校验、帧目录集成）。
- 命令：`python -m sopgen run --frames-dir D:/AI/venipuncture/frames3 --out out/test_frames --overwrite --json`
  结果：exit 0；profile=静脉采血技术；561 帧、OCR 561/0；slots 32/34；missing=[disinfect,send_specimen]；fallbacks=[用物清单]；calibrated=true、clock_anchors=104；validation_ok=true、errors=[]；warn=4。
  证据：out/test_frames/docs/ 下操作标准 48 段 5 表、评分标准 62 段 7 表（python-docx 重新打开核对）；review/解析质量报告.md；meta.json。
- 命令：`python -m sopgen run --video out/_synth/test.mp4 --out out/_synth/run --overwrite --json`
  结果：exit 0；8 秒合成视频，9 帧，通用草稿，validation_ok=true（含空步骤占位表），无伪造单项分值。
- 命令：`python -m sopgen collect --out out/_collect_smoke --seconds 4 --interval-ms 1200 --json`
  结果：ok=true，frames=3，window hwnd=198384；audio_bytes=58（仅 wav 头，回环无采样，环境无音频输出）。
- 命令：`python -m sopgen run --capture out/_collect_smoke --out out/_capture_run --overwrite --json`
  结果：exit 0，3 帧，通用草稿，validation_ok=true。
- 命令：`python -m sopgen doctor --json`
  结果：ok=true；python-docx/Pillow/numpy/winocr/ffmpeg/pwsh/NAudio/DingTalk 窗口均正常；faster-whisper 可选缺失（跳过 ASR）。
- 交付：D:/AI/sopgen/交付/ 已放置 4 个最终文档 + 解析质量报告.md（与 out/test_frames 一致）。
- 独立验证：已委派 verifier 子代理执行只读验收，结论“独立验证通过”。11/11 测试通过（1.291s）；交付 5 文件齐全；操作标准 docx 5 表 48 段，评分标准 docx 7 表 62 段；评分标准四阶段 20+20+40+20=100；三份 md 无 {{...}} 残留；操作标准 33 步中仅皮肤消毒、标本送检为“—”，其余时间点单调；doctor ok=true；通用草稿 validation_ok=true 且单项分值均留空、无伪造。
- 独立验证提出的 3 条非阻塞观察及处理：①评分标准标题“考生阅读与练习版”与文件名不一致 → 已改为“考生练习版”并重跑 E2E 刷新交付；②通用草稿无步骤表时单调校验跳过 → 校验放宽设计，保留；③质量报告 fallback_materials 告警重复 → 已合并为单条（warn 由 4 降为 3）。重跑 unittest 11 tests OK；frames3 E2E 仍 validation_ok=true、slots 32/34。

## 2026-12-23 — 网页版（本地网站）交付

- 新增：D:/AI/sopgen/sopgen/webapp.py（Python 标准库 ThreadingHTTPServer，接口：/、/api/info、/api/profiles、/api/samples、/api/sample-file、/api/history、/api/history-file、/api/doctor、POST /api/jobs/local、/api/jobs/upload、/api/jobs/capture、/api/job/<id>、/api/job/<id>/file）；D:/AI/sopgen/sopgen/webui.html（单页工作台，中文界面，三输入 tab、示例成果、运行记录、使用说明/环境自检、文档预览与下载）；D:/AI/sopgen/start_web.cmd 一键启动；CLI 新增 web 子命令（--host/--port/--open）。
- 命令：PYTHONUTF8=1 PYTHONPATH=vendor python -m unittest discover -s tests -v
  结果：Ran 15 tests in 2.949s, OK（新增 WebTests 5 项：端点/URL/本地任务流程/非法输入）。
- 实测（服务 job bash-9a4725f97c8543bc，0.0.0.0:8787）：浏览器打开 http://127.0.0.1:8787 正常渲染，控制台 0 error/0 warning；修复 .app 横向溢出后 scrollWidth==clientWidth==1029。
- 实测示例成果：4 张交付卡片 + 解析质量报告，预览 modal 正文 3797 字符，下载链接带正确 query（单个 ?）。
- 实测上传：POST /api/jobs/upload?filename=test.mp4 → 200 {ok,job_id=239127ae42,bytes=78021}；任务 status=done、OCR 9/9、校验通过；下载 docx 200、38,714 字节。
- 实测本地路径 UI：frames 类型 + 2 帧目录 → 状态“已完成”，结果区 4 文档按钮、指标“机器校验通过”、内联预览 1124 字符；运行记录清理测试残留后显示 1 条真实记录。
- 清理：删除 out/_synth、_capture_run、_collect_smoke、_cap_dbg、_web_frames、web_uploads、out/web 下 3 个测试任务目录与根目录临时脚本；保留 out/test_frames 与 交付/。
- doctor：ok=true，python-docx/Pillow/numpy/winocr/ffmpeg/pwsh/NAudio 正常；faster-whisper 可选未装跳过；钉钉主窗口当前不可见（需打开钉钉再采集）。

状态：passed
