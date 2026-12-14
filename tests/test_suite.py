"""NoteDrop AI 完整自动化回归测试套件（零外部网络依赖，安全隔离临时目录）。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from PIL import Image

from classifier import NoteClassifier, sanitize_filename, sanitize_folder_name
from extractor import extract_images_b64, extract_text, is_image_file
from feishu_sync import SyncResult
from models import ClassifyResult, ConfirmDecision, PreparedFile
from organizer import NoteOrganizer
from platform_utils import SingleInstanceLock, expand_path
from sync_queue import AsyncFeishuQueue


SAMPLE_CONFIG = {
    "profile": {"user_role": "大学生"},
    "allowed_extensions": [".pdf", ".doc", ".docx", ".ppt", ".pptx", ".md", ".txt", ".png", ".jpg", ".jpeg", ".webp"],
    "ignore_prefixes": ["~$", "."],
    "ignore_suffixes": [".tmp", ".crdownload", ".part"],
    "settle_seconds": 0.2,
    "ui": {
        "confirm_popup": False,
        "auto_confirm_seconds": 5,
        "require_manual_confirm_for_new_course": True,
        "auto_rename": True,
    },
    "ai": {
        "enabled": False,
        "provider": "rules_only",
        "model": "qwen2.5:3b",
        "vision_model": "qwen2.5vl:3b",
        "allow_new_course": True,
    },
    "feishu": {"enabled": False, "root_folder_name": "学习笔记"},
    "confidence_threshold": 3,
    "subdir_rules": {
        "homework": {"keywords": ["作业", "实验报告", "report", "lab"]},
        "exam_notes": {"keywords": ["考前", "冲刺", "复习", "笔记", "速查"]},
        "slides": {"keywords": ["课件", "讲义", "第1章", "ppt"]},
        "drafts": {"keywords": ["草稿", "初稿"]},
    },
    "courses": [
        {
            "folder": "01-高等数学",
            "description": "微积分与微分方程",
            "subdirs": {
                "exam_notes": "01-考前冲刺与笔记",
                "slides": "02-课件",
                "homework": "03-作业与练习",
                "drafts": "99-历史草稿版本",
                "default": "01-考前冲刺与笔记",
            },
            "filename_keywords": ["高数", "高等数学", "微积分"],
            "content_keywords": ["泰勒公式", "定积分", "中值定理"],
        },
        {
            "folder": "02-计算机与编程",
            "description": "Python、数据结构与算法",
            "subdirs": {
                "exam_notes": "01-考前冲刺与笔记",
                "slides": "02-课件",
                "homework": "03-实验与作业",
                "drafts": "99-历史草稿版本",
                "default": "01-考前冲刺与笔记",
            },
            "filename_keywords": ["Python", "数据结构", "算法"],
            "content_keywords": ["二叉树", "动态规划", "时间复杂度"],
        },
    ],
}


class TestSanitizeAndUtils(unittest.TestCase):
    def test_sanitize_filename_edge_cases(self) -> None:
        self.assertEqual(sanitize_filename("a:b*c?d<e>f|g.pdf", ".pdf"), "a_b_c_d_e_f_g.pdf")
        self.assertEqual(sanitize_filename("   ...  ", ".md"), "未命名文档.md")
        self.assertEqual(sanitize_filename("重命名不带后缀", ".docx"), "重命名不带后缀.docx")
        self.assertEqual(sanitize_filename("错误后缀.txt", ".pdf"), "错误后缀.pdf")
        long_out = sanitize_filename("超" * 120 + ".pdf", ".pdf")
        self.assertLessEqual(len(Path(long_out).stem), 72)
        self.assertTrue(long_out.endswith(".pdf"))

    def test_sanitize_folder_name(self) -> None:
        self.assertEqual(sanitize_folder_name("01-高等数学/微积分:上"), "01-高等数学-微积分-上")

    def test_expand_path(self) -> None:
        p = expand_path("~/StudyNotes")
        self.assertTrue(p.is_absolute())

    def test_single_instance_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lock_name = f"NoteDropTestLock_{os.getpid()}_{int(time.time() * 1000)}"
            l1 = SingleInstanceLock(lock_name, Path(td))
            l2 = SingleInstanceLock(lock_name, Path(td))
            self.assertTrue(l1.acquire())
            self.assertFalse(l2.acquire())
            l1.release()
            self.assertTrue(l2.acquire())
            l2.release()


class TestExtractor(unittest.TestCase):
    def test_gbk_and_utf8_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p_gbk = Path(td) / "gbk.md"
            p_gbk.write_bytes("# 高等数学泰勒公式总结\n余项估计".encode("gb18030"))
            self.assertIn("泰勒公式", extract_text(p_gbk))

            p_utf8 = Path(td) / "utf8.md"
            p_utf8.write_text("# 数据结构动态规划笔记", encoding="utf-8")
            self.assertIn("动态规划", extract_text(p_utf8))

    def test_corrupt_pdf_safe_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "corrupt.pdf"
            bad.write_text("not a pdf", encoding="utf-8")
            self.assertEqual(extract_text(bad), "")
            self.assertEqual(extract_images_b64(bad), [])

    def test_4k_rgba_image_downscale_to_b64(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            img_p = Path(td) / "shot.png"
            Image.new("RGBA", (3200, 1800), (15, 23, 42, 180)).save(img_p)
            self.assertTrue(is_image_file(img_p))
            imgs = extract_images_b64(img_p, max_side=1280)
            self.assertEqual(len(imgs), 1)
            self.assertGreater(len(imgs[0]), 100)


class TestClassifier(unittest.TestCase):
    def _make_cfg(self, target_root: Path) -> dict:
        cfg = json.loads(json.dumps(SAMPLE_CONFIG))
        cfg["target_root"] = str(target_root)
        return cfg

    def test_rules_fallback_and_homework_separation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cls = NoteClassifier(self._make_cfg(tdp / "notes"))

            f_exam = tdp / "高数考前速查笔记.md"
            f_exam.write_text("泰勒公式与中值定理", encoding="utf-8")
            r1 = cls.classify(f_exam)
            self.assertEqual(r1.course, "01-高等数学")
            self.assertEqual(r1.subdir, "01-考前冲刺与笔记")

            f_hw = tdp / "数据结构实验报告.md"
            f_hw.write_text("二叉树遍历与时间复杂度", encoding="utf-8")
            r2 = cls.classify(f_hw)
            self.assertEqual(r2.course, "02-计算机与编程")
            self.assertEqual(r2.subdir, "03-实验与作业")

    def test_postprocess_normalizes_missing_prefix_and_guards_homework(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cls = NoteClassifier(self._make_cfg(tdp / "notes"))
            catalog = cls.list_existing_courses()
            f = tdp / "test.docx"
            f.write_text("x", encoding="utf-8")

            # 模型漏写 01- 前缀，且试图把作业塞进考前冲刺与笔记 -> 应被自动纠正！
            res = cls._postprocess_ai_json(
                {
                    "course": "高等数学",
                    "is_new_course": True,
                    "subdir": "01-考前冲刺与笔记",
                    "doc_type": "作业与实验报告",
                    "suggested_filename": "微积分作业1",
                    "confidence": 0.92,
                    "reason": "高数作业",
                },
                f,
                catalog,
                "AI",
            )
            self.assertEqual(res.course, "01-高等数学")
            self.assertFalse(res.is_new_course)
            self.assertEqual(res.subdir, "03-作业与练习")
            self.assertEqual(res.suggested_filename, "微积分作业1.docx")

    def test_openai_compatible_provider_mock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cfg = self._make_cfg(tdp / "notes")
            cfg["ai"]["enabled"] = True
            cfg["ai"]["provider"] = "openai_compatible"
            cfg["ai"]["api_key"] = "sk-test-dummy"
            cls = NoteClassifier(cfg)

            f = tdp / "new_doc.md"
            f.write_text("# 量子力学复习\n薛定谔方程", encoding="utf-8")

            fake_resp = MagicMock()
            fake_resp.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "course": "04-量子力学",
                                    "is_new_course": True,
                                    "subdir": "01-考前冲刺与笔记",
                                    "doc_type": "考前冲刺笔记",
                                    "suggested_filename": "量子力学复习笔记.md",
                                    "confidence": 0.95,
                                    "reason": "全新学科量子力学",
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }
            with patch("classifier.requests.post", return_value=fake_resp):
                res = cls.classify(f)
            self.assertTrue(res.used_ai)
            self.assertTrue(res.is_new_course)
            self.assertEqual(res.course, "04-量子力学")
            self.assertEqual(res.suggested_filename, "量子力学复习笔记.md")


class TestOrganizerAndAsyncQueue(unittest.TestCase):
    def test_zero_byte_skip_dedupe_and_undo_to_original_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            cfg = json.loads(json.dumps(SAMPLE_CONFIG))
            cfg["target_root"] = str(tdp / "notes")
            cfg["inbox_dir"] = str(tdp / "notes" / ".inbox")
            cfg["settle_seconds"] = 0.2
            org = NoteOrganizer(cfg, tdp / "state")

            # 0 字节文件不死等
            empty = tdp / "empty.pdf"
            empty.write_bytes(b"")
            t0 = time.time()
            self.assertFalse(org.wait_until_settled(empty, max_wait=5.0))
            self.assertLess(time.time() - t0, 2.5)

            # 从“桌面”模拟目录拖入归档，再撤销应退回原目录
            fake_desktop = tdp / "desktop"
            fake_desktop.mkdir()
            src = fake_desktop / "高数笔记.md"
            src.write_text("泰勒公式复习", encoding="utf-8")
            md5 = org.compute_md5(src)
            cls = org.classifier.classify(src)
            dec = ConfirmDecision(True, cls.course, cls.subdir, "高数泰勒公式速记.md", False)
            rec = org.commit_prepared(PreparedFile(src, md5, cls), dec, async_feishu=False)
            self.assertEqual(rec.status, "archived")
            self.assertTrue(Path(rec.dest_path).exists())
            self.assertFalse(src.exists())

            # 重复检测
            dup = fake_desktop / "高数笔记_副本.md"
            dup.write_text("泰勒公式复习", encoding="utf-8")
            dup_rec = org._handle_duplicate_if_needed(dup, org.compute_md5(dup))
            self.assertIsNotNone(dup_rec)
            self.assertEqual(dup_rec.status, "duplicate")

            # 撤销最近一次（先撤销 dup，再撤销高数笔记 -> 原路退回 fake_desktop）
            ok1, _ = org.undo_last()
            self.assertTrue(ok1)
            ok2, msg2 = org.undo_last()
            self.assertTrue(ok2)
            self.assertTrue((fake_desktop / "高数笔记.md").exists(), msg2)

    def test_custom_target_root_with_spaces_and_auto_inbox(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            custom_root = Path(td) / "My Custom 资料库"
            cfg = json.loads(json.dumps(SAMPLE_CONFIG))
            cfg["target_root"] = str(custom_root)
            cfg["inbox_dir"] = ""
            org = NoteOrganizer(cfg, Path(td) / "state")
            self.assertEqual(org.target_root, custom_root.resolve())
            self.assertEqual(org.inbox_dir, (custom_root / ".inbox").resolve())
            self.assertTrue(org.target_root.exists())
            self.assertTrue(org.inbox_dir.exists())

            f = org.inbox_dir / "高数笔记.md"
            f.write_text("泰勒公式与中值定理", encoding="utf-8")
            recs = org.scan_inbox_headless(async_feishu=False)
            self.assertEqual(len(recs), 1)
            self.assertTrue(Path(recs[0].dest_path).exists())
            self.assertIn("My Custom 资料库", recs[0].dest_path)

    def test_async_queue_retry_and_cancel_on_undo(self) -> None:
        class FlakySyncer:
            def __init__(self) -> None:
                self.calls = 0

            def sync_file(self, lp: Path, rd: str, md5: str) -> SyncResult:
                self.calls += 1
                if self.calls == 1:
                    return SyncResult(False, "error", message="network down")
                return SyncResult(True, "docx_import", "tok", "https://example/doc", "ok")

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            f1 = tdp / "a.md"
            f1.write_text("abc", encoding="utf-8")
            f2 = tdp / "b.md"
            f2.write_text("def", encoding="utf-8")

            q = AsyncFeishuQueue(FlakySyncer(), tdp / "state")
            q.enqueue(f2, "01-A", "m2")
            # 模拟文件2在上传前被撤销，应从队列取消，不报 failed
            self.assertEqual(q.cancel_by_path(str(f2)), 1)

            q.start()
            q.enqueue(f1, "01-A", "m1")
            time.sleep(0.35)
            st1 = q.get_stats()
            self.assertEqual(st1["retrying"], 1)
            self.assertEqual(st1["failed"], 0)

            self.assertEqual(q.retry_all_failed_now(), 1)
            time.sleep(0.35)
            st2 = q.get_stats()
            self.assertEqual(st2["done"], 1)
            self.assertEqual(st2["pending"], 0)
            self.assertEqual(st2["failed"], 0)
            q.stop()


class TestQtUIHeadless(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication

        cls.qapp = QApplication.instance() or QApplication([])

    def test_dialogs_and_wizard_headless(self) -> None:
        from ui_qt import BatchConfirmDialog, SetupWizardDialog, SingleConfirmDialog, StatusDialog

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            f1 = tdp / "a.md"
            f1.write_text("x", encoding="utf-8")
            f2 = tdp / "b.pdf"
            f2.write_bytes(b"123")
            catalog = {
                "01-高等数学": ["01-考前冲刺与笔记", "03-作业与练习"],
                "02-计算机与编程": ["01-考前冲刺与笔记", "03-实验与作业"],
            }
            c1 = ClassifyResult("01-高等数学", "01-考前冲刺与笔记", "01-高等数学/01-考前冲刺与笔记", "考前冲刺笔记", "高数重点.md", 0.95, "AI: 匹配")
            c2 = ClassifyResult("03-量子力学", "01-考前冲刺与笔记", "03-量子力学/01-考前冲刺与笔记", "考前冲刺笔记", "量子力学.pdf", 0.9, "AI: 新课", is_new_course=True)

            # 单文件弹窗：reject 后 timer 立即停止
            sd = SingleConfirmDialog(f1, c1, catalog, auto_confirm_seconds=5)
            sd.reject()
            self.assertFalse(sd._timer.isActive())

            # 批量总览表：改课程时子目录实时联动
            bd = BatchConfirmDialog([(f1, c1), (f2, c2)], catalog)
            bd.ed_course.setCurrentText("02-计算机与编程")
            sub_opts = [bd.ed_subdir.itemText(i) for i in range(bd.ed_subdir.count())]
            self.assertIn("03-实验与作业", sub_opts)
            bd._checkboxes[1].setChecked(False)
            decs = bd.get_decisions(True)
            self.assertTrue(decs[0][1].confirmed)
            self.assertEqual(decs[0][1].course, "02-计算机与编程")
            self.assertFalse(decs[1][1].confirmed)

            # 状态面板
            st = StatusDialog(str(tdp), str(tdp), 10, True, "OK", "待机", True, "用户", {"pending": 0, "uploading": 0, "retrying": 0, "failed": 0, "done": 1})
            self.assertGreaterEqual(st.width(), 480)

            # 首次配置向导 & 重开向导修改路径/模式
            wiz = SetupWizardDialog(["qwen2.5:3b"])
            wiz.dir_ed.setText(str(tdp / "自定义 资料库"))
            wiz.provider_cb.setCurrentIndex(1)
            ov = wiz.build_overrides()
            self.assertEqual(ov["ai"]["provider"], "openai_compatible")
            self.assertEqual(ov["inbox_dir"], "")
            self.assertTrue(ov["target_root"].endswith("自定义 资料库"))
            self.assertFalse(ov["feishu"]["enabled"])

            wiz2 = SetupWizardDialog(["qwen2.5:3b"], current_config=ov)
            self.assertEqual(wiz2.dir_ed.text(), ov["target_root"])
            self.assertEqual(wiz2.provider_cb.currentIndex(), 1)
            wiz2.provider_cb.setCurrentIndex(2)
            ov2 = wiz2.build_overrides()
            self.assertEqual(ov2["ai"]["provider"], "rules_only")
            self.assertFalse(ov2["ai"]["enabled"])


if __name__ == "__main__":
    unittest.main()
