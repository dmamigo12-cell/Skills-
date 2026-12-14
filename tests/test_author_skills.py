"""Synthetic fixtures only. Run from the repository root with unittest discover."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.sync_author_skills import CHECK, EDIT, PACKAGES, ROOT, SHARED, WRITE, install, sync

sys.path.insert(0, str(ROOT / WRITE / "scripts"))
from analyze_style import measure, paragraphs, sentences
from style_check import check


def sample(count):
    return " ".join(["слово"] * count) + "."


def run_cli(directory, script, *args):
    return subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(script), *args],
        cwd=directory, capture_output=True, encoding="utf-8", timeout=15,
    )


class StyleTests(unittest.TestCase):
    def test_exact_threshold(self):
        for size in (1, 299, 300, 301):
            result = check(sample(size))
            self.assertEqual(result["metrics"]["words"], size)
            signals = result["review_signals"]
            self.assertEqual(any("Short sample" in s for s in signals), size < 300)
            self.assertEqual(any("outside orientation" in s for s in signals), size >= 300)

    def test_short_samples_keep_local_signals(self):
        result = check("Свойства LMS-компенсатора важны; это всего лишь пример.")
        m = result["metrics"]
        self.assertIn("sentence_sd", m)
        self.assertTrue(m["semicolon_sentence_review_matches"])
        self.assertTrue(m["rhetoric_review_matches"])
        self.assertEqual(m["hyphenated_phrase_review_matches"], ["LMS-компенсатора"])
        self.assertFalse(any("outside orientation" in s for s in result["review_signals"]))

    def test_reference_needs_two_long_samples(self):
        for first, second in [(299, 300), (300, 299), (299, 299), (0, 300), (300, 0)]:
            with self.subTest(first=first, second=second):
                result = check(sample(first), sample(second))
                self.assertEqual(result["comparison"]["status"], "insufficient_data")
                self.assertNotIn("project_numeric_criteria_met", result["comparison"])
                self.assertFalse(any("outside orientation" in s for s in result["review_signals"]))
                self.assertEqual(result["reference_metrics"]["words"], second)
        prose = sample(140) + " " + sample(160)
        self.assertTrue(check(prose, prose)["comparison"]["project_numeric_criteria_met"])
        self.assertFalse(check(sample(300), prose)["comparison"]["project_numeric_criteria_met"])
        self.assertEqual(check(prose, sample(300))["comparison"]["status"], "constant_reference")

    def test_no_prose(self):
        cases = [
            "", "  \n", "# Заголовок", "$x=2$ (1.8)", "$$x=2$$",
            r"\[x=\text{значение}\]", r"\begin{equation}x=\text{число}\end{equation}",
            "<table><tr><td>Название</td></tr></table>",
            "| Условие | Результат |\n| --- | --- |\n| Режим | Первый |",
            "Условие | Результат\n--- | ---\nРежим | Первый",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                result = check(raw, raw)
                self.assertEqual(result["metrics"]["words"], 0)
                self.assertEqual(result["comparison"]["status"], "insufficient_data")
                self.assertNotIn("project_numeric_criteria_met", result["comparison"])

    def test_dashes_and_designations(self):
        for term in ("RSMA–SCMA–OFDM", "SDMA–OFDM", "PD-NOMA", "Max-Log-MPA"):
            result = check(f"Применяется метод {term}.")
            self.assertEqual(result["metrics"]["dash_count"], 0)
            self.assertFalse(any("Review dashes" in s for s in result["review_signals"]))
        for mark in ("—", "–", "-"):
            result = check(f"SDMA–OFDM {mark} обозначение метода.")
            self.assertEqual(result["metrics"]["dash_count"], 1)
            self.assertTrue(any("Review dashes" in s for s in result["review_signals"]))

    def test_prose_and_markup(self):
        condition = "Если x < 3, то вычисляется значение y > 1."
        self.assertEqual(paragraphs(condition), [condition])
        self.assertEqual(measure("Порог равен 0.95.")["words"], 3)
        self.assertEqual(measure("Порог равен $0.95$.")["words"], 3)
        self.assertEqual(measure("Рисунок 2.3 показывает результат.")["sentences"], 1)
        self.assertEqual(measure("Рисунок 2.3 – Схема")["sentences"], 0)
        self.assertEqual(len(sentences("В работе К. Шеннона задано 1.5. Далее приведена оценка.")), 2)
        self.assertEqual(len(sentences("Сложность зависит от K. Далее рассмотрим код.")), 2)
        self.assertFalse(check("В формуле $a;b$ есть знак.")["metrics"]["semicolon_sentence_review_matches"])


class PackageTests(unittest.TestCase):
    def test_packages_and_internal_links(self):
        sync(ROOT)
        for skill, manifest in PACKAGES.items():
            package = ROOT / skill
            actual = {f.relative_to(package).as_posix() for f in package.rglob("*")
                      if f.is_file() and f.suffix in {".md", ".py", ".yaml"}}
            self.assertEqual(actual, set(manifest))
            for name in manifest:
                path = package / name
                self.assertFalse(path.is_symlink())
                if path.suffix == ".md":
                    for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                        if "://" not in link:
                            dest = (path.parent / link.split("#")[0]).resolve()
                            self.assertIn(dest.relative_to(package).as_posix(), manifest)

    def test_rules_and_examples_are_packaged(self):
        for skill in (WRITE, EDIT):
            def read(name):
                return (ROOT / skill / name).read_text(encoding="utf-8")
            self.assertIn("references/author-rules.md", read("SKILL.md"))
            self.assertNotIn("ai-text-check", read("SKILL.md"))
            rules = read("references/author-rules.md")
            for marker in ("примем", "сравним", "оценим", "рассмотрим", "настоящем времени",
                           "рецензентам", "первом вводе", "точку с запятой", "formatting.md"):
                self.assertIn(marker, rules)
            fmt = read("references/formatting.md")
            for marker in ("1024-QAM", "0.00089595", "8.96", "seed", "2.10", "U+2013",
                           "без курсива", "после номера", "Перед каждым рисунком", "где"):
                self.assertIn(marker, fmt)
            self.assertEqual(len(re.findall(r"^## T\d\d\.", read("references/discourse-traits.md"), re.M)), 13)
            self.assertIn("вероятность блоковой ошибки", read("references/terminology.md"))

    def test_sync_detects_and_repairs_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            install(ROOT, root, (WRITE, EDIT))
            stale = root / EDIT / SHARED[0]
            stale.write_text("test", encoding="utf-8")
            with self.assertRaises(SystemExit):
                sync(root)
            self.assertEqual(stale.read_text(encoding="utf-8"), "test")
            sync(root, update=True)
            sync(root)
            self.assertEqual(stale.read_bytes(), (root / WRITE / SHARED[0]).read_bytes())

    def test_standalone_install_and_run(self):
        for skill in (WRITE, EDIT, CHECK):
            with self.subTest(skill=skill), tempfile.TemporaryDirectory() as tmp:
                dest = Path(tmp)
                install(ROOT, dest, (skill,))
                self.assertEqual(list(dest.iterdir()), [dest / skill])
                copy = dest / skill
                extra = copy / "SKILL (2).md"
                extra.write_text("keep", encoding="utf-8")
                install(ROOT, dest, (skill,))
                self.assertEqual(extra.read_text(encoding="utf-8"), "keep")
                for name in PACKAGES[skill]:
                    self.assertEqual((copy / name).read_bytes(), (ROOT / skill / name).read_bytes())
                if skill == CHECK:
                    continue
                text = dest / "test.md"
                text.write_text("Передача начинается.", encoding="utf-8")
                output = dest / "out" / "report.json"
                result = run_cli(dest, copy / "scripts/style_check.py", text, "--output", output)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["metrics"]["words"], 2)

    def test_output_must_not_overwrite_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            scripts = ROOT / WRITE / "scripts"
            for name in ("source.md", "ref.md"):
                (directory / name).write_text("Пример текста.", encoding="utf-8")
            for script, args in [("style_check.py", ["source.md", "--reference", "ref.md"]),
                                 ("analyze_style.py", ["source.md", "ref.md"])]:
                for target in ("./source.md", str(directory / "ref.md")):
                    result = run_cli(directory, scripts / script, *args, "--output", target)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("--output", result.stderr)
                    self.assertEqual(Path(directory, target).read_text(encoding="utf-8"), "Пример текста.")

    def test_hardlinked_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.txt"
            src.write_text("Исходник.", encoding="utf-8")
            other = src.with_name("out.json")
            try:
                os.link(src, other)
            except OSError:
                self.skipTest("Filesystem does not support hard links")
            result = run_cli(tmp, ROOT / EDIT / "scripts/style_check.py", src, "--output", other)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(src.read_text(encoding="utf-8"), "Исходник.")


if __name__ == "__main__":
    unittest.main()
