from __future__ import annotations

import asyncio
import base64
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

from fastapi import BackgroundTasks
from proxy_state_support import (
    ROOT,
    FakeComfyUIClient,
    ProxyStateTestCase,
    proxy,
)

import tela
from workflows import WorkflowManager


class FakeTelaClient:
    clients: list[FakeTelaClient] = []
    preflight_error: Exception | None = None
    generate_error: Exception | None = None
    edit_error: Exception | None = None
    download_error: Exception | None = None
    generate_started: asyncio.Event | None = None
    block_generate: asyncio.Event | None = None
    generate_calls: list[dict] = []
    edit_calls: list[dict] = []
    download_calls: list[str] = []
    close_calls: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.clients = []
        cls.preflight_error = None
        cls.generate_error = None
        cls.edit_error = None
        cls.download_error = None
        cls.generate_started = None
        cls.block_generate = None
        cls.generate_calls = []
        cls.edit_calls = []
        cls.download_calls = []
        cls.close_calls = []

    def __init__(self, base_url: str, settings: dict, output_dir: Path):
        self.base_url = base_url
        self.settings = settings
        self.output_dir = output_dir
        self.closed = False
        type(self).clients.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.aclose()

    async def aclose(self) -> None:
        self.closed = True
        type(self).close_calls.append(self.base_url)

    async def preflight(self) -> None:
        if type(self).preflight_error is not None:
            raise type(self).preflight_error

    async def generate(
        self,
        *,
        prompt: str,
        width: int,
        height: int,
        seed: int,
        deadline: float,
    ) -> tela.TelaImage:
        type(self).generate_calls.append(
            {
                "prompt": prompt,
                "width": width,
                "height": height,
                "seed": seed,
                "deadline": deadline,
            }
        )
        if type(self).generate_started is not None:
            type(self).generate_started.set()
        if type(self).block_generate is not None:
            await type(self).block_generate.wait()
        if type(self).generate_error is not None:
            raise type(self).generate_error
        return tela.TelaImage(
            "img-fake", f"{self.base_url}/v1/images/img-fake/content", "64x48"
        )

    async def edit(
        self, *, body: dict, deadline: float
    ) -> tela.TelaImage:
        type(self).edit_calls.append({"body": body, "deadline": deadline})
        if type(self).edit_error is not None:
            raise type(self).edit_error
        return tela.TelaImage(
            "img-edit-fake", f"{self.base_url}/v1/images/img-edit-fake/content", "64x48"
        )

    async def download(
        self, image: tela.TelaImage, deadline: float
    ) -> tela.TelaOutputFile:
        type(self).download_calls.append(image.image_id)
        if type(self).download_error is not None:
            raise type(self).download_error
        path = self.output_dir / f".tela-{uuid.uuid4().hex}.png"
        path.write_bytes(b"tela-generated-content")
        return tela.TelaOutputFile(path=path, filename="tela-img-fake.png")


class TelaEligibilityAndParametersTests(unittest.TestCase):
    def test_route_key_only_accepts_plain_single_image_t2i(self) -> None:
        def route(payload: dict, **overrides):
            values = {
                "enabled": True,
                "kind": "image",
                "provider": "minimax",
                "payload": payload,
                "vibe_dag_id": None,
                "workflow_provider": None,
                "is_t2i": True,
            }
            values.update(overrides)
            return tela.t2i_route_key(**values)

        self.assertEqual(route({"prompt": "cat"}), "image.t2i")
        self.assertEqual(route({"prompt": "cat", "n": None}), "image.t2i")
        self.assertEqual(route({"prompt": "cat", "n": 1}), "image.t2i")
        self.assertIsNone(route({"prompt": "cat"}, enabled=False))
        self.assertIsNone(route({"prompt": "cat"}, kind="video"))
        self.assertIsNone(route({"prompt": "cat"}, provider="openai"))
        self.assertIsNone(route({"prompt": "cat"}, workflow_provider="h3"))
        self.assertIsNone(route({"prompt": "cat"}, vibe_dag_id="multi-shot"))
        self.assertIsNone(route({"prompt": "cat"}, is_t2i=False))
        self.assertIsNone(route({"prompt": " "}))
        for marker in (
            "_storyboard",
            "erase_mask",
            "inpaint_canvas",
            "panorama_reference",
        ):
            with self.subTest(marker=marker):
                self.assertIsNone(route({"prompt": "cat", marker: {}}))
        for n in (0, 2, 4, "1"):
            with self.subTest(n=n):
                self.assertIsNone(route({"prompt": "cat", "n": n}))

    def test_reference_payload_is_not_t2i(self) -> None:
        manager = proxy.manager
        self.assertTrue(manager.is_text_to_image({"prompt": "cat"}))
        self.assertFalse(
            manager.is_text_to_image(
                {"prompt": "cat", "reference_images": ["https://example.test/a.png"]}
            )
        )

    def test_edit_route_key_requires_opt_in_and_plain_image_edit(self) -> None:
        def route(payload: dict, **overrides):
            values = {
                "enabled": True,
                "image_edit_enabled": True,
                "kind": "image",
                "provider": "minimax",
                "payload": payload,
                "vibe_dag_id": None,
                "workflow_provider": None,
                "is_t2i": False,
                "reference_count": 1,
            }
            values.update(overrides)
            return tela.edit_route_key(**values)

        self.assertEqual(route({"prompt": "cat"}), "image.edit")
        self.assertEqual(route({"prompt": "cat", "n": None}), "image.edit")
        self.assertEqual(route({"prompt": "cat", "n": 1}), "image.edit")
        self.assertIsNone(route({"prompt": "cat"}, enabled=False))
        self.assertIsNone(route({"prompt": "cat"}, image_edit_enabled=False))
        self.assertIsNone(route({"prompt": "cat"}, kind="video"))
        self.assertIsNone(route({"prompt": "cat"}, provider="openai"))
        self.assertIsNone(route({"prompt": "cat"}, workflow_provider="qwen"))
        self.assertIsNone(route({"prompt": "cat"}, vibe_dag_id="multi-shot"))
        self.assertIsNone(route({"prompt": "cat"}, is_t2i=True))
        self.assertIsNone(route({"prompt": "cat"}, reference_count=0))
        self.assertIsNone(route({"prompt": "cat"}, reference_count=17))
        self.assertIsNone(route({"prompt": " "}))
        for marker in (
            "_storyboard",
            "erase_mask",
            "inpaint_canvas",
            "panorama_reference",
            "mask",
            "mask_image",
            "org_input",
        ):
            with self.subTest(marker=marker):
                self.assertIsNone(route({"prompt": "cat", marker: {}}))
        for n in (0, 2, 4, "1"):
            with self.subTest(n=n):
                self.assertIsNone(route({"prompt": "cat", "n": n}))

    def test_edit_dimension_mapping_preserves_free_size_and_rejects_unknowns(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")
        reference = "https://example.test/reference.png"

        def parameters(payload: dict):
            spec = manager.spec_for("image", "minimax", payload)
            return manager.tela_edit_parameters(spec, payload)

        free_payload = {
            "prompt": "edit cat",
            "reference_images": [reference],
            "seed": 7,
        }
        self.assertEqual(parameters(free_payload), (None, None, 7))
        self.assertEqual(
            free_payload,
            {"prompt": "edit cat", "reference_images": [reference], "seed": 7},
        )

        explicit_payload = {
            "prompt": "edit cat",
            "reference_images": [reference],
            "ratio": "16:9",
            "resolution": "1K",
            "seed": 0,
        }
        self.assertEqual(parameters(explicit_payload), (1536, 864, 0))

        size_payload = {
            "prompt": "edit cat",
            "reference_images": [reference],
            "size": "1024x768",
            "seed": 9,
        }
        self.assertEqual(parameters(size_payload), (1024, 768, 9))

        for extra in (
            {"resolution": "1K"},
            {"megapixels": 2},
            {"width": 1024},
            {"size": "bad"},
            {"ratio": "bad", "resolution": "1K"},
        ):
            with self.subTest(extra=extra):
                payload = {
                    "prompt": "edit cat",
                    "reference_images": [reference],
                    "seed": 3,
                    **extra,
                }
                self.assertIsNone(parameters(payload))

    def test_production_dimension_mapping_and_seed_semantics(self) -> None:
        manager = WorkflowManager(ROOT / "config.yaml")

        def parameters(payload: dict) -> tuple[int, int, int]:
            spec = manager.spec_for("image", "minimax", payload)
            result = manager.tela_t2i_parameters(spec, payload)
            self.assertIsNotNone(result)
            return result

        width, height, seed = parameters({"prompt": "cat"})
        self.assertEqual((width, height), (2560, 1440))
        self.assertIsInstance(seed, int)

        width, height, seed = parameters(
            {"prompt": "cat", "ratio": "1:1", "resolution": "2K", "seed": 0}
        )
        self.assertEqual((width, height, seed), (1984, 1984, 0))

        width, height, seed = parameters(
            {"prompt": "cat", "aspect_ratio": "9:16", "seed": 17}
        )
        self.assertEqual((width, height, seed), (864, 1536, 17))

        cases = [
            ({"size": "1024x768"}, (1024, 768)),
            ({"width": 1024, "height": 768}, (1024, 768)),
            ({"ratio": "16:9", "resolution": "1K"}, (1536, 864)),
            ({"ratio": "16:9", "resolution": "4K"}, (5408, 3040)),
            ({"ratio": "3:1", "resolution": "2K"}, (3456, 1152)),
            ({"ratio": "1:1", "megapixels": 2}, (1408, 1408)),
            (
                {"ratio": "1:1", "aspect_ratio": "16:9", "resolution": "1K"},
                (992, 992),
            ),
        ]
        for dimensions, expected in cases:
            with self.subTest(dimensions=dimensions):
                case_payload = {"prompt": "cat", "seed": 7, **dimensions}
                spec = manager.spec_for("image", "minimax", case_payload)
                self.assertEqual(
                    manager.tela_t2i_parameters(spec, case_payload),
                    (*expected, 7),
                )

        for invalid in ({"ratio": "bad"}, {"width": 1024}):
            with self.subTest(invalid=invalid):
                invalid_payload = {"prompt": "cat", **invalid}
                spec = manager.spec_for("image", "minimax", invalid_payload)
                self.assertIsNone(
                    manager.tela_t2i_parameters(spec, invalid_payload)
                )

        rendered_payload = {
            "prompt": "cat",
            "ratio": "3:1",
            "resolution": "2K",
            "seed": 7,
        }
        spec = manager.spec_for("image", "minimax", rendered_payload)
        workflow = asyncio.run(manager.render(spec, rendered_payload, None))
        width_node, width_input = spec["ratio_dimensions"]["width_binding"].split(
            ".inputs."
        )
        height_node, height_input = spec["ratio_dimensions"][
            "height_binding"
        ].split(".inputs.")
        self.assertEqual(workflow[width_node]["inputs"][width_input], 3456)
        self.assertEqual(workflow[height_node]["inputs"][height_input], 1152)

        payload = {"prompt": "cat", "seed": 3}
        parameters(payload)
        self.assertEqual(payload, {"prompt": "cat", "seed": 3})


class ProxyTelaTests(ProxyStateTestCase):
    def setUp(self) -> None:
        super().setUp()
        FakeTelaClient.reset()

    def enable_tela(self, **settings) -> None:
        config = {
            "enabled": True,
            "base_urls": ["http://tela.test"],
            "model": "h3-image",
            "api_key": "tela-secret",
            "preflight_cache_seconds": 30,
        }
        config.update(settings)
        proxy.tela_pool = tela.TelaPool(config)

    async def test_health_reports_cached_tela_nodes_without_network(self) -> None:
        self.enable_tela(
            base_urls=[
                "http://tela-a.test:8765",
                "http://tela-b.test:8766",
                "http://tela-c.test:8767",
            ]
        )
        pool = proxy.tela_pool
        pool.try_acquire("http://tela-a.test:8765")
        pool.cache_preflight("http://tela-a.test:8765", None)
        pool.cache_preflight("http://tela-b.test:8766", "model missing")

        with patch.object(tela.TelaClient, "preflight", new=AsyncMock()) as preflight:
            health = await proxy.health()

        preflight.assert_not_awaited()
        self.assertEqual(
            health["tela"],
            {
                "enabled": True,
                "image_edit_enabled": False,
                "instances": {
                    "http://tela-a.test:8765": {
                        "active": 1,
                        "capacity": 1,
                        "preflight": "passed",
                        "error": None,
                    },
                    "http://tela-b.test:8766": {
                        "active": 0,
                        "capacity": 1,
                        "preflight": "failed",
                        "error": "model missing",
                    },
                    "http://tela-c.test:8767": {
                        "active": 0,
                        "capacity": 1,
                        "preflight": "unknown",
                        "error": None,
                    },
                },
            },
        )

        pool.enabled = False
        disabled = await proxy.health()
        self.assertFalse(disabled["tela"]["enabled"])

    def spec_for_scheduler(self):
        original = proxy.manager.spec_for

        def spec_for(kind: str, mode: str, payload: dict):
            spec = original(kind, mode, payload)
            if kind == "image":
                return {
                    **spec,
                    "ratio_dimensions": {
                        "default_megapixels": 1,
                        "width_binding": "1.inputs.width",
                        "height_binding": "1.inputs.height",
                    },
                }
            return spec

        return patch.object(proxy.manager, "spec_for", side_effect=spec_for)

    async def schedule(self, payload: dict, background: BackgroundTasks | None = None):
        background = background or BackgroundTasks()
        result = proxy.schedule_generation("image", "minimax", payload, background)
        self.assertIsInstance(result, dict)
        self.assertIn("task_id", result)
        return result, background

    async def test_disabled_tela_has_no_client_or_network_and_uses_comfyui(self) -> None:
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertIsNone(proxy.store.task_executor(task.id))

    async def test_success_persists_tela_executor_without_changing_task_identity(self) -> None:
        payload = {"prompt": "cat", "ratio": "1:1", "seed": 0}
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(payload)
            await background()

        task_id = result["task_id"]
        task = proxy.store.get(task_id)
        self.assertTrue(task_id.startswith("comfy_"))
        self.assertEqual(task.provider, "minimax")
        self.assertEqual(task.status, "success")
        self.assertEqual(task.provider_task_id, "img-fake")
        self.assertEqual(task.instance_url, "http://tela.test")
        self.assertEqual(proxy.store.task_executor(task_id), "tela")
        self.assertEqual(FakeTelaClient.generate_calls[0]["width"], 992)
        self.assertEqual(FakeTelaClient.generate_calls[0]["height"], 992)
        self.assertEqual(FakeTelaClient.generate_calls[0]["seed"], 0)
        self.assertNotIn("route_key", task.params)
        self.assertNotIn("route_key", payload)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)
        self.assertTrue(FakeTelaClient.clients[0].closed)

        query = await proxy.query_image_task("minimax", task_id, None)
        self.assertEqual(query["status"], "success")
        path = urlsplit(query["image_url"]).path
        status, body, _ = await self.asgi_call(
            proxy.app, [b""], path, method="GET"
        )
        self.assertEqual(status, 200)
        self.assertEqual(body, b"tela-generated-content")

    async def test_edit_success_prepares_images_in_order_and_persists_executor(self) -> None:
        references = [
            "https://example.test/first.png",
            "https://example.test/second.png",
        ]
        payload = {
            "prompt": "edit these images",
            "reference_images": references,
            "ratio": "16:9",
            "resolution": "1K",
            "seed": 0,
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(image_edit_enabled=True)
            result, background = await self.schedule(payload)
            await background()

        task_id = result["task_id"]
        task = proxy.store.get(task_id)
        self.assertEqual(task.status, "success")
        self.assertEqual(task.provider_task_id, "img-edit-fake")
        self.assertEqual(task.instance_url, "http://tela.test")
        self.assertEqual(proxy.store.task_executor(task_id), "tela")
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, references)
        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        body = FakeTelaClient.edit_calls[0]["body"]
        encoded = base64.b64encode(FakeComfyUIClient.image_bytes).decode("ascii")
        self.assertEqual(
            body,
            {
                "model": "h3-image",
                "prompt": "edit these images",
                "images": [
                    f"data:image/png;base64,{encoded}",
                    f"data:image/png;base64,{encoded}",
                ],
                "seed": 0,
                "response_format": "url",
                "output_format": "png",
                "size": "1536x864",
            },
        )
        self.assertNotIn("route_key", task.params)
        self.assertNotIn("route_key", payload)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_edit_disabled_keeps_comfyui_without_tela_client_or_download(self) -> None:
        payload = {
            "prompt": "edit cat",
            "reference_images": ["https://example.test/a.png"],
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(FakeComfyUIClient.fetch_image_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_edit_reference_preparation_failure_falls_back_before_commit(self) -> None:
        async def fail_fetch(self, source):
            raise proxy.ComfyUIError("reference download failed")

        payload = {
            "prompt": "edit cat",
            "reference_images": ["https://example.test/a.png"],
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch.object(
                FakeComfyUIClient,
                "fetch_image_with_media_type",
                fail_fetch,
            ),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela(image_edit_enabled=True)
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_edit_body_validation_failure_falls_back_before_commit(self) -> None:
        payload = {
            "prompt": "edit cat",
            "reference_images": ["https://example.test/a.png"],
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch(
                "tela.build_edit_body",
                side_effect=tela.TelaError("request too large"),
            ),
        ):
            self.enable_tela(image_edit_enabled=True)
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(FakeTelaClient.edit_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_edit_generation_failure_after_commit_is_not_retried_on_comfyui(self) -> None:
        FakeTelaClient.edit_error = tela.TelaSubmissionUnknown("response lost")
        payload = {
            "prompt": "edit cat",
            "reference_images": ["https://example.test/a.png"],
        }
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela(image_edit_enabled=True)
            result, background = await self.schedule(payload)
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.edit_calls), 1)
        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_existing_active_task_is_reused_without_recomputing_route(self) -> None:
        payload = {"prompt": "same cat"}
        first_background = BackgroundTasks()
        second_background = BackgroundTasks()
        with (
            self.spec_for_scheduler(),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            first, first_background = await self.schedule(payload, first_background)
            second, second_background = await self.schedule(payload, second_background)
            self.assertEqual(second["task_id"], first["task_id"])
            self.assertEqual(second_background.tasks, [])
            self.assertEqual(
                first_background.tasks[0].kwargs["route_key"], "image.t2i"
            )
            await first_background()

    async def test_preflight_failure_releases_slot_and_falls_back_to_comfyui(self) -> None:
        FakeTelaClient.preflight_error = tela.TelaPreflightError("model missing")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(task.instance_url, "http://comfy-0.test")
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)
        self.assertTrue(FakeTelaClient.clients[0].closed)

    async def test_full_tela_node_skips_directly_to_comfyui(self) -> None:
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            base_url = proxy.tela_pool.urls[0]
            self.assertTrue(proxy.tela_pool.try_acquire(base_url))
            self.addCleanup(proxy.tela_pool.release, base_url)
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(FakeTelaClient.clients, [])
        self.assertIsNone(proxy.store.task_executor(task.id))
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_invalid_dimensions_fall_back_before_tela_submission(self) -> None:
        with (
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
        ):
            self.enable_tela()
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "success")
        self.assertEqual(FakeTelaClient.generate_calls, [])
        self.assertEqual(len(FakeComfyUIClient.submit_calls), 1)

    async def test_generate_failure_is_not_retried_on_comfyui(self) -> None:
        FakeTelaClient.generate_error = tela.TelaSubmissionUnknown("response lost")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela()
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.generate_calls), 1)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_download_failure_is_not_retried_on_comfyui(self) -> None:
        FakeTelaClient.download_error = tela.TelaError("download failed")
        with (
            self.spec_for_scheduler(),
            patch("proxy.ComfyUIClient", FakeComfyUIClient),
            patch("proxy.tela.TelaClient", FakeTelaClient),
            patch.object(proxy, "_schedule_recovery") as schedule_recovery,
        ):
            self.enable_tela()
            result, background = await self.schedule({"prompt": "cat"})
            await background()

        task = proxy.store.get(result["task_id"])
        self.assertEqual(task.status, "failed")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        self.assertEqual(len(FakeTelaClient.generate_calls), 1)
        self.assertEqual(len(FakeTelaClient.download_calls), 1)
        self.assertEqual(FakeComfyUIClient.submit_calls, [])
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_cancellation_after_commit_fails_tela_task_without_recovery(self) -> None:
        FakeTelaClient.generate_started = asyncio.Event()
        FakeTelaClient.block_generate = asyncio.Event()
        with patch("proxy.tela.TelaClient", FakeTelaClient):
            self.enable_tela()
            task, _ = proxy.store.get_or_create(
                "image", "minimax", "tela-cancel-fingerprint", max_active=10
            )
            spec = proxy.manager.spec_for("image", "minimax", {"prompt": "cat"})
            spec = {
                **spec,
                "ratio_dimensions": {
                    "default_megapixels": 1,
                    "width_binding": "1.inputs.width",
                    "height_binding": "1.inputs.height",
                },
            }
            worker = asyncio.create_task(
                proxy.process_task(
                    task.id,
                    "image",
                    "minimax",
                    {"prompt": "cat"},
                    spec,
                    route_key="image.t2i",
                )
            )
            await asyncio.wait_for(FakeTelaClient.generate_started.wait(), timeout=1)
            with patch.object(proxy, "_schedule_recovery") as schedule_recovery:
                worker.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await worker

        cancelled = proxy.store.get(task.id)
        self.assertEqual(cancelled.status, "failed")
        self.assertEqual(proxy.store.task_executor(task.id), "tela")
        schedule_recovery.assert_not_called()
        self.assertEqual(proxy.tela_pool.active_counts()["http://tela.test"], 0)

    async def test_recovery_uses_executor_history_even_after_tela_disabled(self) -> None:
        for status in ("submitting", "running", "unknown"):
            with self.subTest(status=status):
                proxy.tela_pool = tela.TelaPool({})
                task, _ = proxy.store.get_or_create(
                    "image",
                    "minimax",
                    f"tela-recovery-{status}",
                    max_active=10,
                )
                proxy.store.mark_tela_submitting(task.id, "http://tela.test")
                if status == "running":
                    proxy.store.mark_running(task.id, "img-old", "http://tela.test")
                elif status == "unknown":
                    proxy.store.mark_unknown(task.id, "unknown")

                with (
                    patch("proxy.ComfyUIClient", FakeComfyUIClient),
                    patch.object(proxy, "_probe_recovery_prompt", AsyncMock()) as probe,
                ):
                    await proxy.recover_task(task.id)

                recovered = proxy.store.get(task.id)
                self.assertEqual(recovered.status, "failed")
                self.assertIn("不可自动恢复", recovered.error)
                self.assertEqual(proxy.store.task_executor(task.id), "tela")
                probe.assert_not_awaited()
                self.assertEqual(FakeComfyUIClient.submit_calls, [])


class TelaTaskStoreTests(ProxyStateTestCase):
    def test_executor_record_survives_reopen_and_cascades_on_delete(self) -> None:
        task, _ = proxy.store.get_or_create(
            "image", "minimax", "tela-store-reopen", max_active=10
        )
        proxy.store.mark_tela_submitting(task.id, "http://tela.test")
        db_path = proxy.store.state_db
        output_dir = proxy.store.output_dir
        proxy.store.close()

        reopened = type(proxy.store)(output_dir, db_path)
        try:
            self.assertEqual(reopened.task_executor(task.id), "tela")
            with reopened._lock:
                reopened._conn.execute("DELETE FROM tasks WHERE id=?", (task.id,))
                reopened._conn.commit()
                count = reopened._conn.execute(
                    "SELECT COUNT(*) FROM task_executors WHERE task_id=?", (task.id,)
                ).fetchone()[0]
            self.assertEqual(count, 0)
        finally:
            reopened.close()
        proxy.store = type(proxy.store)(output_dir, db_path)

    def test_legacy_database_without_executor_table_is_upgraded(self) -> None:
        task, _ = proxy.store.get_or_create(
            "image", "minimax", "tela-legacy-db", max_active=10
        )
        with proxy.store._lock:
            proxy.store._conn.execute("DROP TABLE task_executors")
            proxy.store._conn.commit()
        db_path = proxy.store.state_db
        output_dir = proxy.store.output_dir
        proxy.store.close()

        reopened = type(proxy.store)(output_dir, db_path)
        try:
            self.assertIsNone(reopened.task_executor(task.id))
            self.assertIsNotNone(reopened.get(task.id))
        finally:
            reopened.close()
        proxy.store = type(proxy.store)(output_dir, db_path)

    def test_mark_submitting_rejects_terminal_task_after_cancellation(self) -> None:
        task, _ = proxy.store.get_or_create(
            "image", "minimax", "tela-terminal-race", max_active=10
        )
        proxy.store.fail(task.id, "cancelled")
        with self.assertRaisesRegex(RuntimeError, "任务已结束"):
            proxy.store.mark_tela_submitting(task.id, "http://tela.test")
        self.assertIsNone(proxy.store.task_executor(task.id))


if __name__ == "__main__":
    unittest.main()
