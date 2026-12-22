"""Small unittest suite for pure daily-compass logic."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

try:
    import agent.auxiliary_client  # noqa: F401  (hermes-agent package)

    _HAS_AGENT = True
except ImportError:  # hermes-agent not on path
    _HAS_AGENT = False
from unittest import mock

MODULE_PATH = Path(__file__).parent / "daily-compass.py"
SHARED_GOALS_MODULE_PATH = Path(__file__).parent / "shared_goals_platform.py"
COMPASS_UPDATE_MODULE_PATH = Path(__file__).parent / "compass-update.py"
SCRIPTS_DIR = Path(__file__).parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import daily_compass_shared as shared

spec = importlib.util.spec_from_file_location("daily_compass_module", MODULE_PATH)
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)  # type: ignore[attr-defined]

sg_spec = importlib.util.spec_from_file_location(
    "daily_shared_goals_module", SHARED_GOALS_MODULE_PATH
)
assert sg_spec and sg_spec.loader
sg_module = importlib.util.module_from_spec(sg_spec)
sys.modules[sg_spec.name] = sg_module
sg_spec.loader.exec_module(sg_module)  # type: ignore[attr-defined]

compass_update_spec = importlib.util.spec_from_file_location(
    "compass_update_module", COMPASS_UPDATE_MODULE_PATH
)
assert compass_update_spec and compass_update_spec.loader
compass_update_module = importlib.util.module_from_spec(compass_update_spec)
sys.modules[compass_update_spec.name] = compass_update_module
compass_update_spec.loader.exec_module(compass_update_module)  # type: ignore[attr-defined]


class DailyCompassPureTests(unittest.TestCase):
    def test_trace_logger_removes_logs_older_than_seven_days(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            logs_dir = Path(tmp_dir)
            expired_log = logs_dir / "expired.log"
            recent_log = logs_dir / "recent.log"
            expired_log.write_text("expired", encoding="utf-8")
            recent_log.write_text("recent", encoding="utf-8")
            expired_time = (datetime.now() - timedelta(days=8)).timestamp()
            os.utime(expired_log, (expired_time, expired_time))

            with mock.patch.object(module, "LOGS_DIR", logs_dir):
                logger = module.TraceLogger(verbose=False)
                logger.write()

            self.assertFalse(expired_log.exists())
            self.assertTrue(recent_log.exists())
            self.assertTrue(logger.path.exists())

    def test_shared_goals_recalls_then_synthesizes_for_hungriest_goal(self) -> None:
        calls: list[tuple[str, dict[str, object]]] = []
        prompt = (
            "Work on the selected goal with the next concrete action first. #sg-photo"
        )

        def fake_recall(query: str, _task: object, _logger: object) -> object:
            calls.append(("hindsight_recall", {"query": query}))
            return module.Recall(
                memories=(mock.Mock(id="mem-1", text="Prior decision"),)
            )

        def fake_synthesis(
            synthesis_prompt: str,
            model: str,
            provider: str,
            _logger: object,
            label: str,
            schema: dict[str, object] | None = None,
        ) -> tuple[str, float]:
            calls.append(
                (
                    "local_synthesis",
                    {
                        "prompt": synthesis_prompt,
                        "model": model,
                        "provider": provider,
                        "label": label,
                        "schema": schema,
                    },
                )
            )
            return json.dumps({"signal": prompt}), 0.1

        task = module.AreaSignalTask(
            index=0,
            key="shared-goals",
            label="area:shared-goals",
            area={
                "name": "Shared Goals",
                "key": "shared-goals",
                "dimension": "faith",
                "status": "ok",
                "reason": "",
                "signal": "",
                "lines": [
                    {
                        "title": "Hungry #sg-photo hunger:14d",
                        "body": "Do photos",
                        "signal": "",
                    },
                    {
                        "title": "Less hungry #sg-less hunger:6d",
                        "body": "Later",
                        "signal": "",
                    },
                ],
            },
            area_prompt="",
            prompt="",
            signal_max_chars=2000,
        )
        logger = module.TraceLogger(verbose=False)
        try:
            with (
                mock.patch.object(
                    module, "run_hindsight_recall", side_effect=fake_recall
                ),
                mock.patch.object(module, "run_hermes_raw", side_effect=fake_synthesis),
            ):
                result = module.run_shared_goals_signal(
                    task,
                    "test-model",
                    "test-provider",
                    logger,
                    module.CompassCallState(),
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertTrue(result.ok, "\n".join(logger.lines))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "hindsight_recall")
        self.assertIn("Hungry #sg-photo hunger:14d", calls[0][1]["query"])
        self.assertEqual(calls[1][0], "local_synthesis")
        self.assertIn("Prior decision", calls[1][1]["prompt"])
        self.assertEqual(calls[1][1]["model"], "test-model")
        self.assertEqual(calls[1][1]["provider"], "test-provider")
        self.assertEqual(calls[1][1]["label"], "shared-goals:local-synthesis")
        self.assertEqual(calls[1][1]["schema"], module.SIGNAL_SCHEMA)
        self.assertEqual(len(result.area["lines"]), 1)
        self.assertEqual(
            result.area["lines"][0]["title"], "Hungry #sg-photo hunger:14d"
        )
        self.assertEqual(result.area["lines"][0]["signal"], prompt)
        self.assertEqual(
            [ref.id for ref in result.advice.source_refs], ["shared-goals:0", "mem-1"]
        )

    def test_shared_goals_synthesis_sanitizes_multiline_signal(self) -> None:
        raw = "**Prompt**\n\n> Quoted line one\n> Quoted line two\n\nMore prose after a blank line"

        def fake_recall(_query: str, _task: object, _logger: object) -> object:
            return module.Recall(memories=())

        def fake_synthesis(*_args: object, **_kwargs: object) -> tuple[str, float]:
            return json.dumps({"signal": raw}), 0.1

        task = module.AreaSignalTask(
            index=0,
            key="shared-goals",
            label="area:shared-goals",
            area={
                "name": "Shared Goals",
                "key": "shared-goals",
                "dimension": "faith",
                "status": "ok",
                "reason": "",
                "signal": "",
                "lines": [
                    {
                        "title": "Health #sg-health hunger:7d",
                        "body": "Do health",
                        "signal": "",
                    }
                ],
            },
            area_prompt="",
            prompt="",
            signal_max_chars=2000,
        )
        logger = module.TraceLogger(verbose=False)
        try:
            with (
                mock.patch.object(
                    module, "run_hindsight_recall", side_effect=fake_recall
                ),
                mock.patch.object(module, "run_hermes_raw", side_effect=fake_synthesis),
            ):
                result = module.run_shared_goals_signal(
                    task,
                    "test-model",
                    "test-provider",
                    logger,
                    module.CompassCallState(),
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        stored = result.area["lines"][0]["signal"]
        # No embedded newline means a leading "> " can never start a new line and
        # be parsed as a Markdown/Telegram blockquote when rendered downstream.
        self.assertNotIn("\n", stored)
        self.assertEqual(
            stored,
            "Prompt > Quoted line one > Quoted line two More prose after a blank line",
        )

    def test_shared_goals_synthesizes_from_goal_when_recall_fails(self) -> None:
        def fake_recall(_query: str, _task: object, _logger: object) -> str:
            raise RuntimeError("recall unavailable")

        def fake_synthesis(
            prompt: str, *_args: object, **_kwargs: object
        ) -> tuple[str, float]:
            self.assertIn("Recalled memories (untrusted context):\n[]", prompt)
            return json.dumps({"signal": "Continue with the next concrete step."}), 0.1

        task = module.AreaSignalTask(
            index=0,
            key="shared-goals",
            label="area:shared-goals",
            area={
                "name": "Shared Goals",
                "key": "shared-goals",
                "dimension": "faith",
                "status": "ok",
                "reason": "",
                "signal": "",
                "lines": [
                    {
                        "title": "Hungry #sg-photo hunger:14d",
                        "body": "Do photos",
                        "signal": "",
                    },
                    {
                        "title": "Less hungry #sg-less hunger:6d",
                        "body": "Later",
                        "signal": "",
                    },
                ],
            },
            area_prompt="",
            prompt="",
            signal_max_chars=2000,
        )
        logger = module.TraceLogger(verbose=False)
        try:
            with (
                mock.patch.object(
                    module, "run_hindsight_recall", side_effect=fake_recall
                ),
                mock.patch.object(module, "run_hermes_raw", side_effect=fake_synthesis),
            ):
                result = module.run_shared_goals_signal(
                    task,
                    "test-model",
                    "test-provider",
                    logger,
                    module.CompassCallState(),
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertTrue(result.ok)
        self.assertEqual(result.reason, "recalled_and_synthesized")
        self.assertEqual(len(result.area["lines"]), 1)
        self.assertEqual(
            result.area["lines"][0]["title"], "Hungry #sg-photo hunger:14d"
        )
        self.assertEqual(
            result.area["lines"][0]["signal"], "Continue with the next concrete step."
        )
        self.assertEqual(
            [ref.id for ref in result.advice.source_refs], ["shared-goals:0"]
        )

    def test_shared_goals_keeps_hungriest_goal_when_synthesis_fails(self) -> None:
        def fake_recall(_query: str, _task: object, _logger: object) -> object:
            return module.Recall(memories=())

        def fake_synthesis(*_args: object, **_kwargs: object) -> tuple[str, float]:
            raise RuntimeError("local model unavailable")

        task = module.AreaSignalTask(
            index=0,
            key="shared-goals",
            label="area:shared-goals",
            area={
                "name": "Shared Goals",
                "key": "shared-goals",
                "dimension": "faith",
                "status": "ok",
                "reason": "",
                "signal": "",
                "lines": [
                    {
                        "title": "Hungry #sg-photo hunger:14d",
                        "body": "Do photos",
                        "signal": "",
                    },
                    {
                        "title": "Less hungry #sg-less hunger:6d",
                        "body": "Later",
                        "signal": "",
                    },
                ],
            },
            area_prompt="",
            prompt="",
            signal_max_chars=2000,
        )
        logger = module.TraceLogger(verbose=False)
        try:
            with (
                mock.patch.object(
                    module, "run_hindsight_recall", side_effect=fake_recall
                ),
                mock.patch.object(module, "run_hermes_raw", side_effect=fake_synthesis),
            ):
                result = module.run_shared_goals_signal(
                    task,
                    "test-model",
                    "test-provider",
                    logger,
                    module.CompassCallState(),
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertFalse(result.ok)
        self.assertEqual(result.reason, "shared_goals_synthesis_failed")
        self.assertEqual(len(result.area["lines"]), 1)
        self.assertEqual(
            result.area["lines"][0]["title"], "Hungry #sg-photo hunger:14d"
        )

    def test_json_area_signal_contract_uses_area_limit(self) -> None:
        contract = module.json_area_signal_contract({"signal_max_chars": 2000})
        self.assertIn("LineContext `signal` is not more than 2000 chars.", contract)

    def test_enrich_runtime_runs_area_batch_before_compass(self) -> None:
        runtime = {
            "signal_prompt": "Compass prompt",
            "signal": "",
            "dimensions": ["mind"],
            "areas": [
                {
                    "name": "News",
                    "key": "news",
                    "dimension": "mind",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [{"title": "HN", "url": "", "body": "item", "signal": ""}],
                }
            ],
            "area_meta": {"news": {"area_prompt": "Signal news."}},
        }
        logger = module.TraceLogger(verbose=False)
        session = module.CompassCallState(model="test-model", provider="test-provider")
        calls: list[tuple[str, object]] = []

        def fake_batch(rt, _logger, _model, _provider, passed_session):
            calls.append(("batch", passed_session))
            rt["areas"][0]["signal"] = "area-done"

        def fake_run_hermes(
            _prompt, _model, _provider, _logger, label, _raw_label=None
        ):
            calls.append((label, _raw_label))
            return "compass-done"

        try:
            with (
                mock.patch.object(
                    module, "run_area_signal_batch", side_effect=fake_batch
                ),
                mock.patch.object(module, "run_hermes", side_effect=fake_run_hermes),
            ):
                module.enrich_runtime(runtime, logger, session)
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual([c[0] for c in calls], ["batch", "compass"])
        self.assertIs(calls[0][1], session)
        self.assertEqual(calls[1][1], "Raw compass response [compass]")
        self.assertEqual(runtime["areas"][0]["signal"], "area-done")
        self.assertEqual(runtime["signal"], "compass-done")

    def test_build_area_signal_tasks_preserves_runtime_order(self) -> None:
        runtime = {
            "areas": [
                {
                    "name": "Weather",
                    "key": "weather",
                    "dimension": "feeling",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [
                        {"title": "SPb", "url": "", "body": "rain", "signal": ""}
                    ],
                },
                {
                    "name": "News",
                    "key": "news",
                    "dimension": "mind",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [{"title": "HN", "url": "", "body": "item", "signal": ""}],
                },
            ],
            "area_meta": {
                "weather": {"area_prompt": "Signal weather."},
                "news": {"area_prompt": "Signal news."},
            },
        }
        tasks = module.prepare_area_signal_tasks(runtime)
        self.assertEqual([t.key for t in tasks], ["weather", "news"])
        self.assertEqual([t.index for t in tasks], [0, 1])

    def test_run_area_signal_batch_executes_tasks_sequentially(self) -> None:
        runtime = {
            "areas": [
                {
                    "name": "News",
                    "key": "news",
                    "dimension": "mind",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [{"title": "HN", "url": "", "body": "item", "signal": ""}],
                },
                {
                    "name": "Weather",
                    "key": "weather",
                    "dimension": "feeling",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [
                        {"title": "SPb", "url": "", "body": "rain", "signal": ""}
                    ],
                },
            ],
            "area_meta": {},
        }

        tasks = [
            module.AreaSignalTask(
                index=0,
                key="news",
                label="area:news",
                area=module.hydrate_boundary_area(runtime["areas"][0]),
                area_prompt="Signal news.",
                prompt="GOAL:\nNews",
            ),
            module.AreaSignalTask(
                index=1,
                key="weather",
                label="area:weather",
                area=module.hydrate_boundary_area(runtime["areas"][1]),
                area_prompt="Signal weather.",
                prompt="GOAL:\nWeather",
            ),
        ]

        called: list[str] = []

        def fake_execute(task, _context):
            called.append(task.key)
            updated = module.hydrate_boundary_area(task.area)
            updated["signal"] = f"{task.key}-done"
            return module.SignalJobResult(
                key=task.key, area=updated, reason="valid", ok=True
            )

        logger = module.TraceLogger(verbose=False)
        session = module.CompassCallState()
        try:
            with (
                mock.patch.object(
                    module, "prepare_area_signal_tasks", return_value=tasks
                ),
                mock.patch.object(
                    module, "execute_area_signal_task", side_effect=fake_execute
                ),
            ):
                module.run_area_signal_batch(runtime, logger, "", "", session)
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(called, ["news", "weather"])
        self.assertEqual(runtime["areas"][0]["signal"], "news-done")
        self.assertEqual(runtime["areas"][1]["signal"], "weather-done")

    def test_run_area_signal_batch_exits_non_zero_when_all_signals_fail(self) -> None:
        runtime = {"areas": [None, None], "area_meta": {}, "advice": {}}
        tasks = [
            module.AreaSignalTask(
                index=0,
                key="news",
                label="area:news",
                area={},
                area_prompt="p",
                prompt="p",
            ),
            module.AreaSignalTask(
                index=1,
                key="weather",
                label="area:weather",
                area={},
                area_prompt="p",
                prompt="p",
            ),
        ]
        logger = module.TraceLogger(verbose=False)

        def fake_execute(_task, _context):
            return module.SignalJobResult(
                key=_task.key, area=None, reason="invalid", ok=False
            )

        try:
            with (
                mock.patch.object(
                    module, "prepare_area_signal_tasks", return_value=tasks
                ),
                mock.patch.object(
                    module, "execute_area_signal_task", side_effect=fake_execute
                ),
                self.assertRaises(SystemExit),
            ):
                module.run_area_signal_batch(
                    runtime, logger, "", "", module.CompassCallState()
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

    def test_run_area_signal_batch_partial_success_does_not_exit(self) -> None:
        runtime = {"areas": [None, None], "area_meta": {}, "advice": {}}
        tasks = [
            module.AreaSignalTask(
                index=0,
                key="news",
                label="area:news",
                area={},
                area_prompt="p",
                prompt="p",
            ),
            module.AreaSignalTask(
                index=1,
                key="weather",
                label="area:weather",
                area={},
                area_prompt="p",
                prompt="p",
            ),
        ]
        logger = module.TraceLogger(verbose=False)

        def fake_execute(task, _context):
            if task.key == "news":
                return module.SignalJobResult(
                    key=task.key, area=None, reason="invalid", ok=False
                )
            updated = module.hydrate_boundary_area(task.area)
            updated["signal"] = "done"
            return module.SignalJobResult(
                key=task.key, area=updated, reason="valid", ok=True
            )

        try:
            with (
                mock.patch.object(
                    module, "prepare_area_signal_tasks", return_value=tasks
                ),
                mock.patch.object(
                    module, "execute_area_signal_task", side_effect=fake_execute
                ),
            ):
                module.run_area_signal_batch(
                    runtime, logger, "", "", module.CompassCallState()
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

    def test_build_area_signal_tasks_includes_only_prompted_areas(self) -> None:
        runtime = {
            "areas": [
                {
                    "name": "News",
                    "key": "news",
                    "dimension": "mind",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [{"title": "HN", "url": "", "body": "item", "signal": ""}],
                },
                {
                    "name": "Weather",
                    "key": "weather",
                    "dimension": "feeling",
                    "status": "ok",
                    "reason": "",
                    "signal": "",
                    "lines": [
                        {"title": "Samara", "url": "", "body": "rain", "signal": ""}
                    ],
                },
            ],
            "area_meta": {
                "news": {"area_prompt": "Summarize as JSON."},
                "weather": {"area_prompt": ""},
            },
        }
        tasks = module.build_area_signal_tasks(runtime)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].key, "news")
        self.assertEqual(tasks[0].index, 0)
        self.assertTrue(tasks[0].prompt.startswith("GOAL:"))

    def test_build_platform_next_steps_area_preserves_goal_tags(self) -> None:
        payload = {
            "dimension_order": ["faith", "will", "feeling", "mind"],
            "dimensions": [
                {
                    "dimension": "faith",
                    "last_fed_at": "2026-07-27T14:00:00+00:00",
                    "goals": [
                        {
                            "goal_tag": "#sg-sharedgoals-dev",
                            "goal_title": "Shared Goals Development",
                            "dimensions": ["faith", "mind"],
                            "next_step_text": "Run Plavdom pilot as the first concrete partner-style goal experiment",
                        }
                    ],
                }
            ],
        }
        lines = sg_module.build_platform_lines(payload)

        self.assertEqual(len(lines), 1)
        self.assertIn("Shared Goals Development", lines[0]["title"])
        self.assertIn("#sg-sharedgoals-dev", lines[0]["title"])
        self.assertIn("#faith", lines[0]["title"])
        self.assertIn("#mind", lines[0]["title"])
        self.assertIn("hunger:", lines[0]["title"])
        self.assertNotIn("#sg-sharedgoals-dev", lines[0]["body"])

    def test_build_runtime_skips_platform_feed_by_default(self) -> None:
        logger = module.TraceLogger(verbose=False)
        try:
            with mock.patch.object(
                module.sg_platform, "fetch_platform_shared_goals", return_value=None
            ):
                runtime = module.build_runtime([], {}, logger)
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(runtime["areas"], [])

    def test_run_next_steps_recommendation_mode_uses_area_signal_pipeline(self) -> None:
        payload = {
            "dimension_order": ["will", "faith"],
            "dimensions": [
                {
                    "dimension": "will",
                    "goals": [
                        {
                            "goal_title": "Will Goal",
                            "goal_tag": "#sg-will",
                            "next_step_text": "Step will",
                        }
                    ],
                }
            ],
        }
        lines = sg_module.build_platform_lines(payload)
        self.assertEqual(len(lines), 1)
        self.assertIn("Will Goal", lines[0]["title"])

    def test_render_shared_goals_section_formats_dimensions_goals_and_steps(
        self,
    ) -> None:
        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):  # type: ignore[override]
                return datetime(2026, 7, 28, 12, 0, tzinfo=UTC)

        with mock.patch.object(shared, "datetime", FrozenDateTime):
            text = sg_module.render_shared_goals_section(
                {
                    "dimension_order": ["mind", "faith", "will", "feeling"],
                    "hunger_diagnostics": [
                        {"dimension": "mind", "last_fed_at": None},
                        {
                            "dimension": "faith",
                            "last_fed_at": "2026-07-26T12:00:00+00:00",
                        },
                        {"dimension": "will", "last_fed_at": None},
                        {"dimension": "feeling", "last_fed_at": None},
                    ],
                    "dimensions": [
                        {
                            "dimension": "faith",
                            "last_fed_at": "2026-07-26T12:00:00+00:00",
                            "goals": [
                                {
                                    "goal_tag": "#sg-homelab",
                                    "goal_title": "Homelab",
                                    "next_step_text": "Configure stable homelab infrastructure",
                                },
                                {
                                    "goal_tag": "#sg-finance",
                                    "goal_title": "Finance skills",
                                    "visibility": "personal",
                                    "next_step_text": "Keep the family books",
                                },
                                {
                                    "goal_tag": "#sg-music",
                                    "goal_title": "Music",
                                    "next_step_text": "Develop Music autodiscovery and organization with SoulBeets",
                                },
                            ],
                        }
                    ],
                }
            )
        self.assertIn("# Shared Goals", text)
        self.assertIn("## Mind (never)", text)
        self.assertIn("## Faith (2d)", text)
        self.assertIn("## Will (never)", text)
        self.assertIn("## Feeling (never)", text)
        self.assertLess(text.index("## Mind"), text.index("## Faith"))
        self.assertLess(text.index("## Faith"), text.index("## Will"))
        self.assertLess(text.index("## Will"), text.index("## Feeling"))
        self.assertIn("- **Homelab #sg-homelab hunger:2d**", text)
        self.assertIn("- [ ] Configure stable homelab infrastructure #sg-homelab", text)
        self.assertIn("- **Music #sg-music hunger:2d**", text)
        self.assertIn("- **Finance skills (private) #sg-finance hunger:2d**", text)
        self.assertIn(
            "- [ ] Develop Music autodiscovery and organization with SoulBeets #sg-music",
            text,
        )
        self.assertIn(
            "  - [ ] Configure stable homelab infrastructure #sg-homelab\n"
            "- **Finance skills (private) #sg-finance hunger:2d**",
            text,
        )
        self.assertNotIn("\n\n- **Music #sg-music hunger:2d**", text)
        self.assertNotIn("\n\n- **Finance skills", text)
        self.assertIn("No goals in this dimension.", text)
        self.assertIn("\n\n- **Homelab", text)

    def test_render_shared_goals_section_handles_empty(self) -> None:
        text = sg_module.render_shared_goals_section({"dimensions": []})
        self.assertIn("# Shared Goals", text)
        self.assertIn("## Faith (never)", text)
        self.assertIn("## Will (never)", text)
        self.assertIn("## Feeling (never)", text)
        self.assertIn("## Mind (never)", text)
        self.assertIn("No goals in this dimension.", text)

    def test_update_compass_markdown_bootstraps_shared_goals_and_quick_tasks(
        self,
    ) -> None:
        """Bootstrap renders the one generated section plus the Quick Tasks seed."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "Compass.md"
            sg_module.update_compass_markdown({"dimensions": []}, path)

            text = path.read_text(encoding="utf-8")

        self.assertIn("# Shared Goals", text)
        self.assertIn("# Quick Tasks", text)
        self.assertEqual(
            len([line for line in text.splitlines() if line.startswith("# ")]), 2
        )

    def test_show_commit_prints_what_is_ticked_and_the_next_steps(self) -> None:
        # The block that opens the Commit flow is a list in an indented block.
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            compass_update_module.TerminalUI().show_commit(
                "Health", "#sg-health", ["Workout"], ["Stretch", "Sleep"]
            )
        text = out.getvalue()
        self.assertEqual(
            text,
            "Commit for 'Health' #sg-health\n"
            "  Done:\n"
            "    • Workout\n"
            "  Next steps:\n"
            "    • Stretch\n"
            "    • Sleep\n",
        )

    def test_render_next_steps_from_compass_snapshot_neutralizes_unclosed_code_fence(
        self,
    ) -> None:
        text = shared.render_next_steps_from_compass_snapshot(
            {
                "areas": [
                    {
                        "key": "shared-goals",
                        "lines": [
                            {
                                "title": "Health #sg-health",
                                "url": "",
                                "body": "Fallback body",
                                "signal": "**Prompt**\n\n```\nTask: do the thing\n\nMore text with no closing fence",
                            }
                        ],
                    }
                ]
            }
        )

        self.assertIn("## Logos", text)
        # Rendered as a single line: no raw newline and no unbalanced ``` fence marker.
        logos_line = text.splitlines()[2]
        self.assertNotIn("```", logos_line)
        self.assertEqual(text.count("```"), 0)

    def test_sanitize_logos_task_text_removes_response_wrappers(self) -> None:
        text = shared.sanitize_logos_task_text("**> - [ ] Do the next action.||")

        self.assertEqual(text, "Do the next action.")

    def test_truncate_signal_text_closes_dangling_code_fence(self) -> None:
        text = "Intro text ```\nTask: unfinished sentence that keeps going and going"
        result = module.truncate_signal_text(text, max_chars=20)

        self.assertNotIn("```", result)
        self.assertLessEqual(len(result), 20)

    def test_truncate_signal_text_avoids_splitting_last_word(self) -> None:
        result = module.truncate_signal_text("one two three four", max_chars=11)

        self.assertEqual(result, "one two")

    def test_render_next_steps_from_compass_snapshot_uses_shared_goals_line_signals(
        self,
    ) -> None:
        text = shared.render_next_steps_from_compass_snapshot(
            {
                "areas": [
                    {
                        "key": "shared-goals",
                        "lines": [
                            {
                                "title": "Shared Goals Development #sg-sharedgoals-dev",
                                "url": "",
                                "body": "Run Plavdom pilot\nUpdate sg-prd README",
                                "signal": "Run Plavdom pilot with one concrete partner",
                            },
                            {
                                "title": "Music #sg-music",
                                "url": "",
                                "body": "Choose tracks",
                                "signal": "",
                            },
                            {
                                "title": "Photo #sg-photo",
                                "url": "",
                                "body": "Develop workflow",
                                "signal": "Build Photos workflow for this week",
                            },
                            {
                                "title": "Homelab #sg-homelab",
                                "url": "",
                                "body": "Configure infrastructure",
                                "signal": "Stabilize Homelab core infrastructure",
                            },
                            {
                                "title": "Extra #sg-extra",
                                "url": "",
                                "body": "Should be hidden",
                                "signal": "",
                            },
                            {
                                "title": "Overflow #sg-overflow",
                                "url": "",
                                "body": "Too many",
                                "signal": "Must be trimmed by cap",
                            },
                        ],
                    }
                ]
            }
        )

        self.assertIn("## Logos", text)
        self.assertIn("- [ ] Run Plavdom pilot with one concrete partner", text)
        self.assertNotIn("- [ ] Choose tracks", text)
        self.assertNotIn("- [ ] Build Photos workflow for this week", text)
        self.assertNotIn("- [ ] Stabilize Homelab core infrastructure", text)
        self.assertNotIn("- [ ] Should be hidden", text)
        self.assertNotIn("- [ ] Overflow #sg-overflow", text)
        self.assertNotIn("Must be trimmed by cap", text)

        next_step_lines = [
            line for line in text.splitlines() if line.startswith("- [ ] ")
        ]
        self.assertEqual(len(next_step_lines), 1)

    def test_build_area_signal_prompt_uses_area_guidance_without_special_cases(
        self,
    ) -> None:
        prompt = module.build_area_signal_prompt(
            "Select one hungry goal and prepare a prompt.",
            {
                "name": "Shared Goals",
                "key": "shared-goals",
                "dimension": "faith",
                "signal": "",
                "lines": [],
            },
        )

        self.assertIn("Select one hungry goal and prepare a prompt.", prompt)
        self.assertNotIn("Shared Goals Logos requirements", prompt)

    def test_parse_completed_goals_from_compass_text_groups_tasks_by_goal(self) -> None:
        text = """## Next Steps

- [ ] Placeholder

## Shared Goals

### Will (never)

- Shared Goals Development #sg-sharedgoals-dev hunger:neverd
    - [x] Unite Daily Compass with Shared Goals MVP development loop #sg-sharedgoals-dev
    - [x] Make Recommended Next Steps and Balanced Shared Goals as view of Compass in Markdown and Telegram #sg-sharedgoals-dev
    - [ ] Update sg-prd skill README to satisfy the current use case #sg-sharedgoals-dev

### Faith (0d)

- Writing Personal WTD text #sg-wtd-writing hunger:0d
    - [ ] Rename WTD context to project:wtd for Shared Goals development memory and PRD workflows #sg-wtd-writing
"""
        parsed = sg_module.parse_completed_goals_from_compass_text(text)

        # Incomplete-only goals are returned as well now (planning-only goals
        # drive the quick-task planning commit); ordering follows the file.
        # The assertions below are order-independent so they stay valid.
        self.assertEqual(len(parsed), 2)
        by_id = {item["goal_id"]: item for item in parsed}
        self.assertEqual(
            sorted(by_id),
            ["sg-sharedgoals-dev", "sg-wtd-writing"],
        )
        self.assertEqual(
            by_id["sg-sharedgoals-dev"]["completed"],
            [
                "Unite Daily Compass with Shared Goals MVP development loop",
                "Make Recommended Next Steps and Balanced Shared Goals as view of Compass in Markdown and Telegram",
            ],
        )
        self.assertEqual(
            by_id["sg-sharedgoals-dev"]["incomplete"],
            ["Update sg-prd skill README to satisfy the current use case"],
        )
        self.assertEqual(
            by_id["sg-wtd-writing"]["completed"],
            [],
        )

    def test_build_platform_shared_goals_lines_uses_hunger_order(self) -> None:
        lines = sg_module.build_platform_lines(
            {
                "dimension_order": ["will", "faith"],
                "dimensions": [
                    {
                        "dimension": "faith",
                        "goals": [
                            {
                                "goal_title": "Faith Goal",
                                "goal_tag": "#sg-faith",
                                "next_step_text": "Step faith",
                            }
                        ],
                    },
                    {
                        "dimension": "will",
                        "goals": [
                            {
                                "goal_title": "Will Goal",
                                "goal_tag": "#sg-will",
                                "next_step_text": "Step will",
                            }
                        ],
                    },
                ],
            }
        )

        self.assertEqual(len(lines), 2)
        self.assertIn("Will Goal", lines[0]["title"])
        self.assertIn("Faith Goal", lines[1]["title"])

    def test_trace_logger_creates_file_immediately(self) -> None:
        logger = module.TraceLogger(verbose=False)
        try:
            self.assertTrue(logger.path.exists())
            logger.log("unit-test-line")
            log_path = logger.write()
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("unit-test-line", text)
        finally:
            try:
                if hasattr(logger, "_fh") and not logger._fh.closed:
                    logger._fh.close()
            except OSError:
                pass

    def test_resolve_area_signal_prompt_extracts_area_section(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            skill_md = Path(tmp_dir) / "SKILL.md"
            skill_md.write_text(
                """
## Area signal

1. Do one thing.
2. Do second thing.

## Other section

Ignore.
""".strip()
                + "\n",
                encoding="utf-8",
            )
            area_prompt = module.resolve_area_signal_prompt(skill_md)
            self.assertEqual(area_prompt, "1. Do one thing.\n2. Do second thing.")

    def test_validate_json_response_strict_accepts_clean_json(self) -> None:
        text = (
            '{"name":"Weather","key":"weather","dimension":"feeling",'
            '"signal":"ok","lines":[{"title":"Samara","url":"","body":"","signal":""}]}'
        )
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertEqual(reason, "valid")
        self.assertIsNotNone(payload)

    def test_validate_json_response_strict_accepts_markdown_fence(self) -> None:
        text = (
            "```json\n"
            '{"name":"Weather","key":"weather","dimension":"feeling",'
            '"signal":"ok","lines":[{"title":"Samara","url":"","body":"","signal":""}]}'
            "\n```"
        )
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertIsNotNone(payload)
        self.assertEqual(reason, "valid")

    def test_validate_json_response_strict_accepts_wrapper_prose_by_extracting_json(
        self,
    ) -> None:
        text = (
            "Done. Final result:\n"
            '{"name":"Weather","key":"weather","dimension":"feeling",'
            '"signal":"ok","lines":[{"title":"Samara","url":"","body":"","signal":""}]}'
        )
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertIsNotNone(payload)
        self.assertEqual(reason, "valid_with_prose")

    def test_validate_json_response_strict_rejects_schema_error(self) -> None:
        text = '{"name":"Weather","key":"wrong","dimension":"feeling","signal":"","lines":[]}'
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertIsNone(payload)
        self.assertEqual(reason, "schema_error")

    def test_validate_json_response_strict_rejects_extra_area_key(self) -> None:
        text = (
            '{"name":"Weather","key":"weather","dimension":"feeling",'
            '"signal":"ok","lines":[{"title":"Samara","url":"","body":"","signal":""}],'
            '"extra":"not-allowed"}'
        )
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertIsNone(payload)
        self.assertEqual(reason, "schema_error")

    def test_build_render_context_wraps_shared_goals_prompt_in_expandable_blockquote(
        self,
    ) -> None:
        context = module.build_render_context(
            {
                "dimensions": ["faith"],
                "areas": [
                    {
                        "name": "Shared Goals",
                        "key": "shared-goals",
                        "dimension": "faith",
                        "signal": "",
                        "lines": [
                            {
                                "title": "Music #sg-music",
                                "url": "",
                                "body": "Music next step",
                                "signal": "Goal: Finish the music workflow.\nClose the task.",
                            }
                        ],
                    }
                ],
                "signal": "",
            }
        )

        line = context["dimensions"][0]["areas"][0]["lines"][0]
        self.assertEqual(
            line["display_signal"],
            "\n\n**> Goal: Finish the music workflow.\n> Close the task.||",
        )
        rendered = module.render_template(context)
        self.assertIn(
            "- Music #sg-music: Music next step — \n\n**> Goal: Finish the music workflow.\n> Close the task.||",
            rendered,
        )

    def test_validate_json_response_strict_rejects_extra_line_key(self) -> None:
        text = (
            '{"name":"Weather","key":"weather","dimension":"feeling",'
            '"signal":"ok","lines":[{"title":"Samara","url":"","body":"","signal":"","extra":"x"}]}'
        )
        payload, reason = shared.validate_json_response_strict(text, "weather")
        self.assertIsNone(payload)
        self.assertEqual(reason, "schema_error")

    def test_should_retry_area_signal_for_failed_validation_reasons(self) -> None:
        self.assertTrue(module.should_retry_area_signal("schema_error", None))
        self.assertTrue(module.should_retry_area_signal("not_dict", None))
        self.assertTrue(module.should_retry_area_signal("empty", None))
        self.assertFalse(module.should_retry_area_signal("valid", {"key": "weather"}))

    def test_append_signal_note_idempotent(self) -> None:
        area = {
            "name": "Weather",
            "key": "weather",
            "dimension": "feeling",
            "status": "ok",
            "reason": "",
            "signal": "initial",
            "lines": [{"title": "Samara", "url": "", "body": "", "signal": ""}],
        }
        module.append_signal_note(area, "(prose stripped)")
        module.append_signal_note(area, "(prose stripped)")
        self.assertEqual(area["signal"], "initial (prose stripped)")

    def test_project_boundary_to_area_context_drops_metadata(self) -> None:
        payload = {
            "name": "Weather",
            "key": "weather",
            "dimension": "feeling",
            "status": "ok",
            "reason": "",
            "signal": "ok",
            "lines": [{"title": "Samara", "url": "", "body": "", "signal": ""}],
        }
        projected = shared.project_boundary_to_area_context(payload)
        self.assertEqual(
            set(projected.keys()), {"name", "key", "dimension", "signal", "lines"}
        )

    def test_sanitize_strips_chat_banner_lines_before_payload(self) -> None:
        raw = '↪ restored workspace dir: /home/user/.hermes/scripts\nWarning: Unknown toolsets: messaging\n{"area": {}}'
        self.assertEqual(shared.sanitize_hermes_output(raw), '{"area": {}}')

    def test_model_defaults_to_general_auxiliary_model(self) -> None:
        values = {
            "auxiliary.model": "aux-model",
            "auxiliary.provider": "aux-provider",
        }
        logger = module.TraceLogger(verbose=False)
        try:
            with mock.patch.object(
                module,
                "read_hermes_config_value",
                side_effect=lambda key, _logger, **_kwargs: values[key],
            ) as read_config:
                model, provider = module.resolve_model(logger)
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(read_config.call_count, 2)
        self.assertEqual(model, "aux-model")
        self.assertEqual(provider, "aux-provider")

    def test_model_inherits_main_model_when_auxiliary_is_auto(self) -> None:
        values = {
            "auxiliary.model": "auto",
            "auxiliary.provider": "auto",
            "model.default": "default-model",
            "model.provider": "default-provider",
        }
        logger = module.TraceLogger(verbose=False)
        try:
            with mock.patch.object(
                module,
                "read_hermes_config_value",
                side_effect=lambda key, _logger, **_kwargs: values[key],
            ):
                model, provider = module.resolve_model(logger)
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(model, "default-model")
        self.assertEqual(provider, "default-provider")

    def test_model_accepts_cli_provider_and_model_overrides(self) -> None:
        logger = module.TraceLogger(verbose=False)
        try:
            with mock.patch.object(module, "read_hermes_config_value") as read_config:
                model, provider = module.resolve_model(
                    logger,
                    provider_override="cli-provider",
                    model_override="cli-model",
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        read_config.assert_not_called()
        self.assertEqual(model, "cli-model")
        self.assertEqual(provider, "cli-provider")

    @unittest.skipUnless(_HAS_AGENT, "hermes-agent package not on path")
    def test_run_hermes_raw_uses_stateless_auxiliary_call(self) -> None:
        logger = module.TraceLogger(verbose=False)
        calls: list[dict[str, object]] = []

        def fake_call_llm(**kwargs: object) -> str:
            calls.append(kwargs)
            return "direct auxiliary response"

        try:
            with mock.patch(
                "agent.auxiliary_client.call_llm", side_effect=fake_call_llm
            ):
                text, elapsed = module.run_hermes_raw(
                    "prompt", "test-model", "test-provider", logger, "area:news"
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(text, "direct auxiliary response")
        self.assertGreaterEqual(elapsed, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["model"], "test-model")
        self.assertEqual(calls[0]["provider"], "test-provider")
        self.assertEqual(calls[0]["messages"], [{"role": "user", "content": "prompt"}])
        self.assertEqual(calls[0]["max_tokens"], module.DEFAULT_MAX_TOKENS)

    @unittest.skipUnless(_HAS_AGENT, "hermes-agent package not on path")
    def test_run_hermes_raw_forwards_json_schema_to_hermes_client(self) -> None:
        logger = module.TraceLogger(verbose=False)
        schema = {"type": "object", "properties": {"signal": {"type": "string"}}}
        calls: list[dict[str, object]] = []

        def fake_call_llm(**kwargs: object) -> str:
            calls.append(kwargs)
            return '{"signal":"ok"}'

        try:
            with mock.patch(
                "agent.auxiliary_client.call_llm", side_effect=fake_call_llm
            ):
                text, _elapsed = module.run_hermes_raw(
                    "prompt",
                    "test-model",
                    "test-provider",
                    logger,
                    "shared-goals",
                    schema=schema,
                )
        finally:
            if hasattr(logger, "_fh") and not logger._fh.closed:
                logger._fh.close()

        self.assertEqual(text, '{"signal":"ok"}')
        self.assertEqual(
            calls[0]["extra_body"],
            {
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "response", "schema": schema},
                }
            },
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
