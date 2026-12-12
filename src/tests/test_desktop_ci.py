"""Regressions for the native build matrix, including mixed and embedded changes."""

import unittest

from tools.plan_desktop_ci import build_matrix, FULL


def pull_request(*paths):
    matrix = build_matrix("pull_request", {}, "refs/pull/1/merge", paths)
    return {row["platform"]: set(row["tasks"]) for row in matrix["include"]}


class DesktopCI(unittest.TestCase):
    def test_docs_and_launcher(self):
        self.assertEqual(pull_request("README.md", "docs/site/index.html"), {})
        self.assertEqual(pull_request("src/desktop/launcher/strings.js"), {"linux": {"check-desktop"}})

    def test_embedded_inputs_check_both_native_consumers(self):
        for path in ("src/web/app.js", "pyproject.toml", "skills/acemusic/references/cli.md"):
            with self.subTest(path=path):
                tasks = pull_request(path)
                self.assertEqual(set(tasks), {"linux", "macos", "windows"})
                self.assertTrue(all(row == {"check-cli", "check-desktop"} for row in tasks.values()))

    def test_installers_alone_and_in_a_mixed_change(self):
        self.assertEqual(pull_request("src/tools/install.ps1"), {"windows": {"test-installer"}})
        tasks = pull_request("src/tools/install.sh", "src/desktop/src-tauri/src/main.rs")
        self.assertEqual(tasks["linux"], {"check-desktop", "test-installer"})
        self.assertEqual(tasks["macos"], tasks["linux"])
        self.assertEqual(tasks["windows"], {"check-desktop"})

    def test_build_changes_exercise_packaging(self):
        self.assertTrue(
            all("package-desktop" in tasks for tasks in pull_request("src/tools/build_desktop.py").values())
        )
        self.assertTrue(all(tasks == FULL for tasks in pull_request(".github/workflows/desktop.yml").values()))

    def test_platform_specific_changes(self):
        tasks = pull_request("src/crates/acemusic/src/daemon/windows_job.rs")
        self.assertEqual(tasks, {"windows": {"check-cli", "check-desktop"}})
        tasks = pull_request("src/desktop/src-tauri/tauri.linux.conf.json")
        self.assertEqual(tasks, {"linux": {"check-desktop", "package-desktop"}})

    def test_manual_cli_has_no_desktop_steps(self):
        event = {"inputs": {"platform": "windows", "product": "cli"}}
        rows = build_matrix("workflow_dispatch", event, "refs/heads/main")["include"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["platform"], "windows")
        self.assertEqual(rows[0]["tasks"], ["package-cli"])

    def test_manual_trial_and_tag_formats(self):
        event = {"inputs": {"platform": "windows", "product": "desktop"}}
        trial = build_matrix("workflow_dispatch", event, "refs/heads/main")["include"][0]
        self.assertEqual(trial["bundles"], "nsis")
        self.assertFalse(trial["offline"])
        event["inputs"].update(offline_webview="true", full_formats="true")
        offline = build_matrix("workflow_dispatch", event, "refs/heads/main")["include"][0]
        self.assertTrue(offline["offline"])
        self.assertEqual(offline["bundles"], "nsis,msi")
        rows = build_matrix("push", {}, "refs/tags/v1")["include"]
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(set(row["tasks"]) == FULL for row in rows))
        self.assertTrue(next(row["offline"] for row in rows if row["platform"] == "windows"))
