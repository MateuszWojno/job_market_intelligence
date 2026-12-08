import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from nfj import storage

spec = importlib.util.spec_from_file_location(
    "collect_weekly", Path(__file__).resolve().parents[1] / "tools" / "collect_weekly.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def record(name):
    return {"job_id": name, "url": name, "scraped_at": "2026-10-25 10:00:00"}


class WeeklyCollectionTests(unittest.TestCase):
    def setUp(self):
        self.preparation = patch.object(module, "execute_preparation").start()
        # Never change the real Windows sleep settings from tests.
        self.execution_state = patch.object(module, "_set_execution_state", return_value=1).start()
        self.addCleanup(patch.stopall)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / "jobs.csv"
        self.urls = self.root / "urls.csv"
        self.artifacts = self.root / "artifacts"
        self.paths = (self.output, self.urls, self.artifacts)
        pd.DataFrame([record("old")]).to_csv(self.output, index=False)

    def collect(self, urls):
        def fake(**kwargs):
            self.assertTrue(kwargs["headless"])
            self.assertGreaterEqual(kwargs["delay"], 3)
            frame = pd.DataFrame({"url": urls})
            frame.to_csv(kwargs["output_path"], index=False)
            return frame, pd.DataFrame({"category": ["data"]})

        return fake

    def summary(self):
        return json.loads(next(self.artifacts.glob("runs/*/summary.json")).read_text())

    def test_success_preserves_old_and_adds_new(self):
        with (
            patch.object(module, "collect_job_urls", self.collect(["old", "new"])),
            patch.object(
                module, "scrape_jobs", return_value=pd.DataFrame([record("old"), record("new")])
            ),
        ):
            self.assertEqual(module.run_collection(*self.paths), 0)
        self.assertEqual(pd.read_csv(self.output)["job_id"].tolist(), ["old", "new"])
        self.assertEqual(self.summary()["new_records"], 1)
        self.assertEqual(self.summary()["status"], "complete")
        self.preparation.assert_called_once()

    def test_partial_run_reports_missing_urls(self):
        with (
            patch.object(module, "collect_job_urls", self.collect(["old", "new", "failed"])),
            patch.object(
                module, "scrape_jobs", return_value=pd.DataFrame([record("old"), record("new")])
            ),
        ):
            self.assertEqual(module.run_collection(*self.paths), 2)
        self.assertEqual(self.summary()["status"], "partial")
        self.preparation.assert_not_called()
        self.assertEqual(self.summary()["urls_without_record"], 1)

    def test_invalid_results_leave_original_unchanged(self):
        original = self.output.read_bytes()
        with (
            patch.object(module, "collect_job_urls", self.collect(["old", "new"])),
            patch.object(
                module, "scrape_jobs", return_value=pd.DataFrame([record("old"), record("old")])
            ),
        ):
            self.assertEqual(module.run_collection(*self.paths), 1)
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(self.summary()["status"], "failed")

    def test_no_new_urls_skips_details(self):
        with (
            patch.object(module, "collect_job_urls", self.collect(["old"])),
            patch.object(module, "scrape_jobs") as scrape,
        ):
            self.assertEqual(module.run_collection(*self.paths), 0)
            scrape.assert_not_called()
        self.assertEqual(self.summary()["new_records"], 0)

    def test_collection_failure_leaves_original_unchanged(self):
        original = self.output.read_bytes()
        with patch.object(
            module, "collect_job_urls", side_effect=RuntimeError("Network unavailable")
        ):
            self.assertEqual(module.run_collection(*self.paths), 1)
        self.assertEqual(self.output.read_bytes(), original)

    def test_visible_browser_used_for_listing_and_details(self):
        with (
            patch.object(
                module,
                "collect_job_urls",
                return_value=(pd.DataFrame({"url": ["old", "new"]}), pd.DataFrame()),
            ) as collect,
            patch.object(
                module, "scrape_jobs", return_value=pd.DataFrame([record("old"), record("new")])
            ) as scrape,
        ):
            self.assertEqual(module.run_collection(*self.paths, headless=False), 0)
        self.assertFalse(collect.call_args.kwargs["headless"])
        self.assertFalse(scrape.call_args.kwargs["headless"])

    def test_failed_atomic_replace_preserves_original(self):
        original = self.output.read_bytes()
        with patch.object(storage.os, "replace", side_effect=OSError("File locked")):
            with self.assertRaises(OSError):
                storage.atomic_csv(pd.DataFrame([record("new")]), self.output)
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_save_results_retains_latest_duplicate(self):
        storage.save_results([record("old"), record("new"), record("old")], self.output)
        self.assertEqual(pd.read_csv(self.output)["job_id"].tolist(), ["new", "old"])

    def test_lock_blocks_second_collector_and_releases(self):
        lock = self.artifacts / "collection.lock"
        with module.collection_lock(lock):
            with self.assertRaises(RuntimeError):
                with module.collection_lock(lock):
                    self.fail("Concurrent lock was acquired")
        with module.collection_lock(lock):
            pass

    def test_preparation_failure_marks_run_failed_and_keeps_raw(self):
        self.preparation.side_effect = RuntimeError("Notebook cell failed")
        with patch.object(module, "collect_job_urls", self.collect(["old"])):
            self.assertEqual(module.run_collection(*self.paths), 1)
        self.assertEqual(self.summary()["preparation_status"], "failed")
        self.assertEqual(self.summary()["status"], "failed")
        self.assertEqual(len(pd.read_csv(self.output)), 1)

    def test_collection_keeps_windows_awake_until_the_end(self):
        with (
            patch.object(module, "_on_windows", return_value=True),
            patch.object(module, "collect_job_urls", self.collect(["old"])),
        ):
            self.assertEqual(module.run_collection(*self.paths), 0)
        awake = module.ES_CONTINUOUS | module.ES_SYSTEM_REQUIRED
        self.assertEqual(
            [call.args[0] for call in self.execution_state.call_args_list],
            [awake, module.ES_CONTINUOUS],
        )

    def test_resume_scrapes_the_saved_list_not_the_shared_url_file(self):
        resume = self.root / "saved_urls.csv"
        pd.DataFrame({"url": ["old", "new"]}).to_csv(resume, index=False)
        # A later URL collection has overwritten the shared file meanwhile.
        pd.DataFrame({"url": ["other"]}).to_csv(self.urls, index=False)

        def fake_scrape(**kwargs):
            self.assertEqual(pd.read_csv(kwargs["urls_path"])["url"].tolist(), ["old", "new"])
            return pd.DataFrame([record("old"), record("new")])

        with (
            patch.object(module, "collect_job_urls") as collect,
            patch.object(module, "scrape_jobs", side_effect=fake_scrape),
        ):
            self.assertEqual(module.run_collection(*self.paths, resume_urls_path=resume), 0)
        collect.assert_not_called()
        self.assertEqual(pd.read_csv(self.output)["job_id"].tolist(), ["old", "new"])


class KeepAwakeTests(unittest.TestCase):
    def test_sleep_is_allowed_again_after_an_error(self):
        with (
            patch.object(module, "_on_windows", return_value=True),
            patch.object(module, "_set_execution_state", return_value=1) as state,
        ):
            with self.assertRaises(ValueError):
                with module.keep_awake():
                    raise ValueError("collection failed")
        self.assertEqual(state.call_args_list[-1].args[0], module.ES_CONTINUOUS)

    def test_rejected_request_is_logged_and_collection_continues(self):
        with (
            patch.object(module, "_on_windows", return_value=True),
            patch.object(module, "_set_execution_state", return_value=0),
            self.assertLogs(module.LOGGER, level="WARNING"),
        ):
            with module.keep_awake():
                pass

    def test_does_nothing_outside_windows(self):
        with (
            patch.object(module, "_on_windows", return_value=False),
            patch.object(module, "_set_execution_state") as state,
        ):
            with module.keep_awake():
                pass
        state.assert_not_called()
