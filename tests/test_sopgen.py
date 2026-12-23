import json
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from sopgen.clean import GENERIC_FIXES, LineClassifier, normalize_display
from sopgen.timeline import parse_clock, calibrate, clock_text_from_entry
from sopgen.structure import match_slots, extract_materials, extract_notes, extract_case
from sopgen.review import Review
from sopgen.render.profile_render import render_profile, fmt_time
from sopgen.render.generic import render_generic
from sopgen.validate import validate_outputs
from sopgen.pipeline import run_pipeline


class CleanTests(unittest.TestCase):
    def test_normalize_fixes(self):
        self.assertIn("采血", normalize_display("采皿", GENERIC_FIXES))
        self.assertIn("注意事项", normalize_display("注事顶", GENERIC_FIXES))
        self.assertIn("签署", normalize_display("签薯", GENERIC_FIXES))

    def test_classifier_pink_label_and_long_slide(self):
        clf = LineClassifier({})
        frame = {"file": "x.jpg", "width": 1280, "height": 800, "clock_raw": "",
                 "lines": [
                     {"text": "规范洗手", "x": 900, "y": 280, "w": 90, "h": 20, "pink": 0.6},
                     {"text": "操作前应严格执行查对制度并做好解释，避免差错。",
                      "x": 300, "y": 300, "w": 600, "h": 24, "pink": 0.0},
                     {"text": "壁和9852", "x": 20, "y": 20, "w": 80, "h": 18, "pink": 0.0},
                 ]}
        out = clf.classify_frame(frame)
        kinds = {l["text"]: l["kind"] for l in out["lines"]}
        self.assertEqual(kinds.get("规范洗手"), "label")
        self.assertNotEqual(kinds.get("操作前应严格执行查对制度并做好解释，避免差错。"), "label")
        self.assertEqual(kinds.get("壁和9852"), "noise")


class TimelineTests(unittest.TestCase):
    def test_parse_clock_variants(self):
        self.assertEqual(parse_clock("00：02/13：16"), (2, 796))
        self.assertEqual(parse_clock("358/13：16"), (238, 796))
        self.assertEqual(parse_clock("0伊45/13：16"), (45, 796))
        self.assertEqual(parse_clock("13：16"), (796, None))

    def test_calibrate_pause_and_extrapolate(self):
        frames = [{"idx": i, "file": f"f_{i}.jpg", "ms": i * 1000} for i in range(10)]
        clocks = {0: "00:05/01:00", 1: "00:05/01:00", 2: "00:05/01:00",
                  5: "00:08/01:00", 8: "00:14/01:00"}
        tl, info = calibrate(frames, clocks, total_hint=60)
        self.assertTrue(info["calibrated"])
        by_idx = {t["idx"]: t["video_sec"] for t in tl}
        # paused at 5s for idx 0..2
        self.assertAlmostEqual(by_idx[0], 5.0, delta=0.2)
        self.assertAlmostEqual(by_idx[2], 5.0, delta=0.2)
        # monotonic
        vals = [by_idx[i] for i in range(10)]
        self.assertEqual(vals, sorted(vals))
        self.assertLessEqual(vals[-1], 60.0)

    def test_clock_text_prefers_bottom_clock(self):
        entry = {"clock_raw": "回邮箱更多13：16002：/", "width": 1280, "height": 800,
                 "lines": [{"text": "00：45/13：16", "x": 180, "y": 760, "w": 200, "h": 30}]}
        self.assertEqual(clock_text_from_entry(entry), "00：45/13：16")


class StructureTests(unittest.TestCase):
    def test_match_slots_nth_exclude(self):
        events = [
            {"text": "扎止血带", "start": 10, "end": 12, "frames": [1]},
            {"text": "松解止血带", "start": 20, "end": 21, "frames": [2]},
            {"text": "快速洗手", "start": 30, "end": 31, "frames": [3]},
            {"text": "快速洗手", "start": 40, "end": 41, "frames": [4]},
        ]
        slots = {
            "tourniquet": {"patterns": ["扎止血"], "exclude": ["松解"]},
            "wash2": {"patterns": ["快速洗手"], "nth": 2},
        }
        out = match_slots(slots, events, [])
        self.assertEqual(out["tourniquet"]["start"], 10)
        self.assertEqual(out["wash2"]["start"], 40)

    def test_notes_and_case(self):
        slides = [{"category": "注意事项", "lines": [
            {"text": "1、采血后立即轻轻颠倒混匀。", "key": "1采血后立即轻轻颠倒混匀"},
            {"text": "2、血液标本应避免溶血与凝血。", "key": "2血液标本应避免溶血与凝血"},
            {"text": "3、操作前后按规范洗手。", "key": "3操作前后按规范洗手"},
        ]}, {"category": "案例", "lines": [
            {"text": "患者：29床张艳丽女42岁，因左乳癌化疗第四天，遵医嘱复查肝功能。", "key": "患者29床张艳丽女42岁因左乳癌化疗第四天遵医嘱复查肝功能"},
        ]}]
        notes = extract_notes(slides)
        self.assertEqual(len(notes), 3)
        case = extract_case(slides)
        self.assertIn("29床张艳丽", case)
        self.assertNotIn("壁和", case)

    def test_materials_filter(self):
        slides = [{"category": "用物准备", "lines": [
            {"text": "治疗车上层：清洁治疗盘、治疗巾1块、一次性使用静脉采血针2只", "key": "治疗车上层清洁治疗盘治疗巾1块一次性使用静脉采血针2只"},
            {"text": "治疗车下层：医疗废物桶、生活垃圾桶、利器盒", "key": "治疗车下层医疗废物桶生活垃圾桶利器盒"},
            {"text": "〈》乱码", "key": "乱码" },
        ]}]
        mat = extract_materials(slides)
        self.assertIn("上层", mat)
        self.assertTrue(any("清洁治疗盘" in x for x in mat["上层"]))


class RenderValidateTests(unittest.TestCase):
    def test_generic_empty_events_has_table(self):
        info = {"date": "2026年01月01日", "version": "0.1.0", "source_desc": "测试视频",
                "type": "测试操作", "duration_text": "0分08秒", "total_sec": 8,
                "frames": 2, "ocr_ok": 2, "ocr_failed": 0, "calibrated": False,
                "clock_anchors": 0, "max_anchor_gap_s": 0, "calib_desc": "采帧时间（未校准）"}
        rv = Review()
        rv.add("warn", "no_label_events", "未识别到标签")
        res = render_generic("测试操作", {"events": [], "slides": [], "meta": {}}, info, rv)
        self.assertIn("| 序号 | 时间点 | 画面标签/步骤 |", res["sop_md"])
        with tempfile.TemporaryDirectory() as td:
            from sopgen.render.docx_render import md_to_docx
            sop_md = Path(td) / "sop.md"; rub_md = Path(td) / "rub.md"
            sop_dx = Path(td) / "sop.docx"; rub_dx = Path(td) / "rub.docx"
            sop_md.write_text(res["sop_md"], encoding="utf-8")
            rub_md.write_text(res["rubric_md"], encoding="utf-8")
            md_to_docx(res["sop_md"], sop_dx)
            md_to_docx(res["rubric_md"], rub_dx)
            val = validate_outputs(res["sop_md"], res["rubric_md"], sop_dx, rub_dx)
            self.assertTrue(val["ok"], val)

    def test_profile_render_slots_and_missing(self):
        from sopgen.profiles import find_profile
        profile = find_profile("静脉采血技术")
        slots = {k: {"start": 10, "end": 12, "text": "x", "source": "label", "frames": [1]}
                 for k in profile["time_slots"]}
        del slots["disinfect"]
        extraction = {
            "events": [], "slides": [],
            "meta": {"operator": "张三", "patient": "李四", "teachers": "王五"},
            "materials": {"上层": ["清洁治疗盘", "治疗巾1块", "一次性使用静脉采血针2只（备用1只）", "止血带", "一次性负压采血管6个（备用3只）", "棉签", "吉尔碘", "医用胶带", "免洗手消毒液1瓶"], "下层": ["医疗废物桶", "生活垃圾桶", "止血带收纳盒", "利器盒"]},
            "notes": profile["fallbacks"]["notes"],
            "case": "患者：29床张艳丽女42岁。",
            "slots": slots,
        }
        info = {"date": "2026年01月01日", "version": "0.1.0", "source_desc": "测试",
                "source_path": "x", "type": profile["display_title"], "duration_text": "13分16秒",
                "total_sec": 796, "frames": 10, "ocr_ok": 10, "ocr_failed": 0,
                "calibrated": True, "clock_anchors": 5, "max_anchor_gap_s": 10,
                "calib_desc": "播放器时间码分段校准（锚点 5 个）",
                "slots_matched": len([v for v in slots.values() if v]), "slots_total": len(slots),
                "interval": 0.85, "input_type": "frames", "fmt_time": fmt_time}
        rv = Review()
        res = render_profile(profile, extraction, info, rv)
        self.assertIn("disinfect", res["missing_slots"])
        self.assertNotIn("{{", res["sop_md"])
        self.assertIn("13:16", res["sop_md"])
        self.assertTrue(res["rubric_md"].count("|") > 50)


class PipelineIntegrationTests(unittest.TestCase):
    def test_frames_input_generic(self):
        with tempfile.TemporaryDirectory() as td:
            fd = Path(td) / "frames"
            fd.mkdir()
            rows = ["idx,ms,file"]
            for i in range(2):
                im = Image.new("RGB", (640, 360), (30, 90, 160))
                d = ImageDraw.Draw(im)
                d.rectangle([40, 100, 600, 250], fill=(255, 255, 255))
                im.save(fd / ("f_%04d.jpg" % i))
                rows.append("%d,%d,f_%04d.jpg" % (i, i * 1000, i))
            (fd / "index.csv").write_text("\n".join(rows), encoding="utf-8")
            res = run_pipeline("frames", fd, out_dir=Path(td) / "out", op_type="测试操作",
                               interval=1.0, audio=False, overwrite=True)
            self.assertTrue(res["validation_ok"], res.get("errors"))
            self.assertEqual(res["profile"], None)
            for k in ("sop_md", "rubric_md", "sop_docx", "rubric_docx"):
                self.assertTrue(Path(res["docs"][k]).exists(), k)


class RecordTests(unittest.TestCase):
    def test_build_commands_and_elapsed(self):
        from sopgen.record import build_video_cmd, build_mux_cmd, fmt_elapsed
        cmd = " ".join(build_video_cmd("ffmpeg", "video.mkv", 10))
        self.assertIn("ddagrab=output_idx=0:framerate=10", cmd)
        self.assertIn("-an", cmd)
        self.assertEqual(fmt_elapsed(65), "01:05")
        self.assertEqual(fmt_elapsed(3665), "01:01:05")
        self.assertIn("aac", build_mux_cmd("ffmpeg", "v.mkv", "a.wav", "out.mp4"))
        self.assertIn("-an", build_mux_cmd("ffmpeg", "v.mkv", None, "out.mp4"))


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from http.server import ThreadingHTTPServer
        from sopgen.webapp import Handler
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.httpd.server_address[1]
        cls.base = "http://127.0.0.1:%d" % cls.port
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _get(self, path):
        from urllib.request import urlopen
        with urlopen(self.base + path, timeout=20) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()

    def _post_json(self, path, body):
        import urllib.error
        from urllib.request import Request, urlopen
        data = json.dumps(body).encode("utf-8")
        req = Request(self.base + path, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    def test_index_and_api_endpoints(self):
        status, ctype, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", ctype)
        self.assertIn("sopgen", body.decode("utf-8"))
        status, _, body = self._get("/api/info")
        info = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(info.get("ok"))
        self.assertEqual(info.get("name"), "sopgen")
        status, _, body = self._get("/api/profiles")
        profiles = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        self.assertTrue(any(p.get("display_title") == "静脉采血技术" for p in profiles))
        status, _, body = self._get("/api/samples")
        samples = json.loads(body.decode("utf-8"))
        self.assertEqual(status, 200)
        for s in samples:
            for f in s.get("files", []):
                self.assertEqual(f["url"].count("?"), 1, f["url"])
                self.assertIn("path=", f["url"])
        status, _, body = self._get("/api/history")
        self.assertEqual(status, 200)
        self.assertIsInstance(json.loads(body.decode("utf-8")), list)
        status, _, body = self._get("/api/doctor")
        self.assertEqual(status, 200)
        self.assertIn("checks", json.loads(body.decode("utf-8")))

    def test_file_item_urls(self):
        from sopgen.webapp import _file_item
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / "docs"
            docs.mkdir()
            md = docs / "操作标准.md"
            md.write_text("# 标题\n内容", encoding="utf-8")
            item = _file_item("", root, md, "操作标准", "sop_md", "md", url_base="/api/sample-file?set=delivery")
            self.assertEqual(item["url"].count("?"), 1)
            self.assertIn("set=delivery&path=", item["url"])
            self.assertEqual(item["download"], item["url"] + "&download=1")
            hist = _file_item("", root, md, "操作标准", "sop_md", "md", dir_rel="out/x")
            self.assertTrue(hist["url"].startswith("/api/history-file?dir=out%2Fx&path="))
            job = _file_item("abc123", root, md, "操作标准", "sop_md", "md")
            self.assertTrue(job["url"].startswith("/api/job/abc123/file?path="))

    def test_local_job_flow_and_file_download(self):
        with tempfile.TemporaryDirectory() as td:
            fd = Path(td) / "frames"
            fd.mkdir()
            rows = ["idx,ms,file"]
            for i in range(2):
                im = Image.new("RGB", (640, 360), (40, 80, 120))
                im.save(fd / ("f_%04d.jpg" % i))
                rows.append("%d,%d,f_%04d.jpg" % (i, i * 1000, i))
            (fd / "index.csv").write_text("\n".join(rows), encoding="utf-8")
            status, res = self._post_json("/api/jobs/local", {
                "input_type": "frames", "path": str(fd), "op_type": "网页测试操作", "interval": 1.0, "audio": False,
            })
            self.assertEqual(status, 200)
            self.assertTrue(res.get("ok"))
            job_id = res["job_id"]
            job = None
            for _ in range(120):
                _, _, body = self._get("/api/job/" + job_id)
                job = json.loads(body.decode("utf-8"))
                if job.get("status") in ("done", "error"):
                    break
                time.sleep(0.5)
            self.assertEqual(job.get("status"), "done", job)
            self.assertTrue(job.get("result", {}).get("validation_ok"))
            files = job.get("files", [])
            self.assertGreaterEqual(len(files), 4)
            sop_docx = next(f for f in files if f["key"] == "sop_docx")
            status, ctype, data = self._get(sop_docx["url"])
            self.assertEqual(status, 200)
            self.assertEqual(len(data), sop_docx["size"])
            self.assertIn("wordprocessingml", ctype)
            sop_md = next(f for f in files if f["key"] == "sop_md")
            status, ctype, data = self._get(sop_md["url"])
            self.assertEqual(status, 200)
            self.assertIn("自动解析草稿", data.decode("utf-8"))

    def test_local_job_bad_input(self):
        status, res = self._post_json("/api/jobs/local", {"input_type": "video", "path": "Z:/definitely/missing.mp4"})
        self.assertEqual(status, 400)
        self.assertFalse(res.get("ok"))
        status, res = self._post_json("/api/jobs/local", {"input_type": "bogus", "path": "x"})
        self.assertEqual(status, 400)

    def test_record_stop_flow(self):
        from sopgen import webapp
        job = webapp._new_job("record", "录制测试")
        ev = threading.Event()
        with webapp._jobs_lock:
            job["status"] = "running"
            job["stoppable"] = True
            job["stop_event"] = ev
        video_job = webapp._new_job("video", "视频测试")
        try:
            status, res = self._post_json("/api/jobs/%s/stop" % job["id"], {})
            self.assertEqual(status, 200, res)
            self.assertTrue(ev.is_set())
            self.assertTrue(job["stop_requested"])
            status, res = self._post_json("/api/jobs/%s/stop" % job["id"], {})
            self.assertEqual(status, 200, res)
            with webapp._jobs_lock:
                job["stoppable"] = False
            status, res = self._post_json("/api/jobs/%s/stop" % job["id"], {})
            self.assertEqual(status, 409, res)
            status, res = self._post_json("/api/jobs/%s/stop" % video_job["id"], {})
            self.assertEqual(status, 400, res)
            status, res = self._post_json("/api/jobs/nope/stop", {})
            self.assertEqual(status, 404, res)
            _, _, body = self._get("/api/job/" + job["id"])
            data = json.loads(body.decode("utf-8"))
            self.assertTrue(data.get("stop_requested"))
            self.assertFalse(data.get("stoppable"))
        finally:
            with webapp._jobs_lock:
                webapp._jobs.pop(job["id"], None)
                webapp._jobs.pop(video_job["id"], None)

    def test_public_mode_blocks_record(self):
        from sopgen import webapp
        old = webapp.PUBLIC_MODE
        webapp.PUBLIC_MODE = True
        try:
            _, _, body = self._get("/api/info")
            self.assertTrue(json.loads(body.decode("utf-8")).get("public_mode"))
            status, res = self._post_json("/api/jobs/record", {})
            self.assertEqual(status, 403, res)
            status, res = self._post_json("/api/jobs/abc/stop", {})
            self.assertEqual(status, 403, res)
        finally:
            webapp.PUBLIC_MODE = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
